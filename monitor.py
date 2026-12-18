
import os
import json
import time
import ssl
import smtplib
from datetime import datetime
from zoneinfo import ZoneInfo
from email.message import EmailMessage
from uuid import uuid4
from pathlib import Path
from email_layout import VERIFY_NOTE, render_email, site_groups, group_summary
from urllib.parse import urlsplit
from incident_store import IncidentStore
from incidents import format_time, heading, plan
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

load_dotenv()

TIMEZONE = ZoneInfo("America/Chicago")

ERROR_MESSAGES = [
    "error establishing a database connection",
    "internal server error",
    "service unavailable",
    "502 bad gateway",
    "504 gateway timeout",
    "there has been a critical error"
]


def get_timestamp():
    return datetime.now(TIMEZONE).strftime(
        "%B %d, %Y at %I:%M:%S %p %Z"
    )


def send_email(subject, body, attachments=None, *, results, timestamp, alert=False):
    sender = os.environ["EMAIL_SENDER"]
    password = os.environ["EMAIL_PASSWORD"]

    recipient_key = "EMAIL_ALERT_RECEIVERS" if alert else "EMAIL_REPORT_RECEIVERS"
    receivers = [
        email.strip()
        for email in os.environ[recipient_key].split(",")
        if email.strip()
    ]

    if not receivers:
        raise ValueError(f"No recipients configured in {recipient_key}")

    message = EmailMessage()

    message["Subject"] = subject
    message["From"] = sender
    message["To"] = ", ".join(receivers)

    message.set_content(body)
    name = "issue.gif" if any(r["errors"] or r.get("coverage") for r in results) else "healthy.gif"
    try:
        image = (Path(__file__).parent / "email_assets" / name).read_bytes()
    except OSError as exc:
        print(f"Sending without status animation: {exc}")
        image = None

    # Keep the HTML and its inline GIF together, separate from PNG attachments.
    cid = f"{uuid4().hex}@monitor.local"
    html = render_email(results, timestamp, alert=alert,
                        image_src=f"cid:{cid}" if image else None)
    message.add_alternative(html, subtype="html")
    if image:
        related = message.get_payload()[-1]
        related.add_related(
            image, maintype="image", subtype="gif", cid=f"<{cid}>",
            disposition="inline", filename=name, params={"name": name},
            headers=[f"Content-Location: {name}"]
        )
        related.set_param("type", "text/html")

    for filename, screenshot in attachments or []:
        if screenshot:
            message.add_attachment(
                screenshot,
                maintype="image",
                subtype="png",
                filename=filename
            )

    with smtplib.SMTP_SSL(
        "smtp.gmail.com",
        465,
        context=ssl.create_default_context(),
        timeout=30
    ) as server:

        server.login(sender, password)

        refused = server.send_message(
            message,
            to_addrs=receivers
        )

        if refused:
            raise RuntimeError(
                "Some email recipients were rejected"
            )

    print(f"Email sent to {len(receivers)} recipients.")


def send_incident_digest(rows):
    label, title = heading(rows)
    generated = get_timestamp()
    lines = [title, generated]
    if any(row["errors"] for row in rows):
        lines.extend(["", VERIFY_NOTE])
    attachments = []
    for i, row in enumerate(rows, 1):
        lines.extend([
            "", f"{row['status']} - {row['url']}",
            f"First detected: {format_time(row['first_seen'])}",
            f"Checked: {row['timestamp']}",
        ])
        lines.extend(f"- {error}" for error in row["errors"])
        if row["errors"] and row["screenshot"]:
            filename = f"website_{i}_screenshot.png"
            attachments.append((filename, row["screenshot"]))
            lines.append(f"Screenshot: {filename}")
    send_email(f"[{label}] {title}", "\n".join(lines), attachments,
               results=rows, timestamp=generated, alert=True)


def send_status_report(results):
    generated = get_timestamp()
    groups = site_groups(results)
    failed = sum(any(r["errors"] for _, r in pages) for _, pages in groups)
    partial = any(r.get("coverage") for r in results)
    if failed:
        affected = "1 site needs attention" if failed == 1 else f"{failed} sites need attention"
        subject = f"[{affected}] 12-hour report"
    elif partial:
        subject = "[Partial coverage] 12-hour report"
    else:
        subject = f"[12-HOUR REPORT] ALL WEBSITES OPERATIONAL ({len(groups)}/{len(groups)} Operational)"

    lines = [subject, generated]
    if failed:
        lines.extend(["", VERIFY_NOTE])
    attachments = []
    for name, pages in groups:
        checked, status, note = group_summary(pages)
        lines.extend(["", name, f"{checked} | {status}"])
        if note:
            lines.append(note)
        for index, result in pages:
            if not result["errors"]:
                continue
            lines.extend([result["url"], f"Checked {result['timestamp']} ({result['elapsed']:.2f} s)"])
            lines.extend(f"- {error}" for error in result["errors"])
            if result["screenshot"]:
                filename = f"website_{index}_screenshot.png"
                attachments.append((filename, result["screenshot"]))
                lines.append(f"Screenshot: {filename}")
    send_email(subject, "\n".join(lines), attachments,
               results=results, timestamp=generated)


def usm_menu(page):
    links = page.locator("nav a[href], [role=navigation] a[href], .menu a[href], .menu-item a[href]").evaluate_all(
        "(links) => links.map(a => a.href)"
    )
    urls = {}
    for link in links:
        parsed = urlsplit(link)
        if parsed.scheme != "https" or parsed.netloc != "ncs4.usm.edu":
            continue
        path = parsed.path.rstrip("/")
        if path == "/dhs-fema-portal":  # Temporarily skip the instructor portal.
            continue
        if not path or path.startswith(("/wp-", "/feed")) or "." in path.split("/")[-1]:
            continue
        urls.setdefault(path, parsed._replace(query="", fragment="").geturl())
    return list(urls.values())


def check_website(browser, url, test_mode=False, *, discover=False):
    links = []
    page = browser.new_page(
        viewport={
            "width": 1440,
            "height": 900
        }
    )

    errors = []
    screenshot = None

    start = time.monotonic()

    try:
        if test_mode:

            page.set_content(
                "<h1>Simulated Internal Server Error</h1>"
            )

            errors.append(
                "Simulated failure for email testing"
            )

        else:

            response = page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=30000
            )

            if response is None:
                errors.append(
                    "No HTTP response received"
                )

            elif response.status >= 400:
                errors.append(
                    f"HTTP error: {response.status}"
                )

            page.wait_for_timeout(2000)

            body = page.locator("body").inner_text(
                timeout=5000
            ).strip().lower()

            if not body:
                errors.append(
                    "Website has no visible body text"
                )

            for error in ERROR_MESSAGES:

                if error in body:
                    errors.append(
                        f"Error message found: {error}"
                    )

    except Exception as error:

        errors.append(
            f"Browser error: {str(error)[:500]}"
        )

    if discover:
        try:
            links = usm_menu(page)
        except Exception as exc:
            print(f"USM menu unavailable: {exc}")

    elapsed = time.monotonic() - start

    print(
        f"{url}: checked in {elapsed:.1f} seconds"
    )

    try:
        if errors:
            screenshot = page.screenshot(timeout=5000, full_page=True)
            print("Screenshot captured successfully.")

    except Exception:

        print("Screenshot could not be captured.")

    finally:

        page.close()

    return {
        "url": url,
        "links": links,
        "errors": errors,
        "screenshot": screenshot,
        "elapsed": elapsed,
        "checked_at": int(time.time()),
        "timestamp": get_timestamp()
    }


def main():

    test_mode = (
        os.getenv("TEST_ALERT", "false").lower()
        == "true"
    )

    send_report = (
        os.getenv("SEND_REPORT", "false").lower()
        == "true"
    )

    print("Website Monitoring Bot started.")
    print(f"Started at: {get_timestamp()}")
    print(f"Simulation mode: {test_mode}")
    print(f"Send routine report: {send_report}")

    if send_report:
        print("Mode: Consolidated status report and error alerts")
    else:
        print("Mode: Error alerts only")

    with open(
        "websites.json",
        encoding="utf-8"
    ) as file:

        websites = json.load(file)

    store = IncidentStore(simulation=test_mode)
    notification_failures = 0
    try:
        previous = store.read()
    except Exception as error:
        # Keep checking sites and sending routine reports during a Git outage.
        # Do not overwrite state or mark a recovery without the previous file.
        print(f"Incident history unavailable: {error}")
        previous = None
        notification_failures += 1
    # Respect removals from websites.json. Keep monitoring failing menu pages
    # between full scans until a successful check confirms their recovery.
    tracked = {
        url: item for url, item in (previous or {}).items()
        if url in websites or (
            item["discovered"] and url.startswith("https://ncs4.usm.edu/")
            and url.rstrip("/") != "https://ncs4.usm.edu/dhs-fema-portal"
        )
    }
    results = []
    failures = 0

    with sync_playwright() as playwright:

        browser = playwright.chromium.launch(
            headless=True
        )

        try:

            # Check configured URLs first. Leave time for retries and email
            # delivery within the workflow's ten-minute limit.
            deadline = time.monotonic() + 390
            queue = list(dict.fromkeys([*websites, *tracked]))
            seen = {url.rstrip("/") for url in queue}
            configured = len(queue)
            usm = None
            for index, url in enumerate(queue):
                if index >= configured and time.monotonic() >= deadline:
                    usm["coverage"] = f"Time limit reached. {len(queue) - index} menu pages skipped."
                    break
                discover = (send_report and not test_mode
                            and url.rstrip("/") == "https://ncs4.usm.edu")
                print(f"Checking {url}")
                result = check_website(browser, url, test_mode, discover=discover)
                if result["errors"] and not test_mode:
                    time.sleep(10)
                    result = check_website(browser, url, test_mode, discover=discover)
                result["discovered"] = url not in websites
                results.append(result)
                if discover:
                    usm = result
                    if not result["links"]:
                        usm["coverage"] = "Could not discover USM menu pages."
                    for link in result["links"]:
                        if link.rstrip("/") not in seen:
                            queue.append(link)
                            seen.add(link.rstrip("/"))
                if result["errors"]:
                    failures += 1
                    print("ISSUE:", url, result["errors"])
                else:
                    print("SUCCESS:", url)

        finally:

            browser.close()

    # Save notification times only after the mail server accepts the digest.
    # Persist before the nonzero exit used to flag unhealthy pages in Actions.
    try:
        active, digest = plan(tracked, results, int(time.time()))
        if digest:
            send_incident_digest(digest)
        elif active:
            print("No new incident or reminder due.")
        if previous is not None and (active != previous or store.needs_initialization):
            store.save(active)
    except Exception as error:
        notification_failures += 1
        print(f"Incident notification or state update failed: {error}")

    if send_report:

        try:
            send_status_report(results)

        except Exception as error:

            notification_failures += 1

            print(
                f"Failed to send status report: {error}"
            )

    print("\nMonitoring completed.")
    print(f"Completed at: {get_timestamp()}")
    print(f"Pages checked: {len(results)}")
    print(f"Operational: {len(results) - failures}")
    print(f"Issues detected: {failures}")
    print(
        f"Notification failures: {notification_failures}"
    )

    if failures or notification_failures or any(r.get("coverage") for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
