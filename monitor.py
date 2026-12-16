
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
from email_layout import render_email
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

    receivers = [
        email.strip()
        for email in os.environ["EMAIL_RECEIVER"].split(",")
        if email.strip()
    ]

    if not receivers:
        raise ValueError("No email recipients configured")

    message = EmailMessage()

    message["Subject"] = subject
    message["From"] = sender
    message["To"] = ", ".join(receivers)

    message.set_content(body)
    name = "issue.gif" if alert or any(r["errors"] for r in results) else "healthy.gif"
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


def send_alert(result):
    url = result["url"]
    errors = result["errors"]
    screenshot = result["screenshot"]
    elapsed = result["elapsed"]
    timestamp = result["timestamp"]

    details = "\n".join(
        f"- {error}" for error in errors
    )

    subject = f"[Website issue detected] {url}"

    body = (
        "WEBSITE MONITORING ALERT\n"
        "========================================\n\n"
        f"Website: {url}\n"
        f"Checked at: {timestamp}\n"
        "Status: Potential problem detected\n"
        f"Check duration: {elapsed:.2f} seconds\n\n"
        "Detected issues:\n"
        f"{details}\n\n"
        "The monitoring bot detected a persistent "
        "issue after retrying the website.\n\n"
        "Please investigate the issue.\n\n"
        "========================================\n"
        "This is an automated alert from the "
        "Website Monitoring Bot."
    )

    attachments = []

    if screenshot:
        attachments.append(
            ("website_screenshot.png", screenshot)
        )

    send_email(subject, body, attachments,
               results=[result], timestamp=timestamp, alert=True)


def send_status_report(results):
    generated = get_timestamp()
    total = len(results)

    failures = sum(
        1 for result in results
        if result["errors"]
    )

    operational = total - failures

    if failures:
        overall_status = "ISSUES DETECTED"
    else:
        overall_status = "ALL WEBSITES OPERATIONAL"

    if failures:
        affected = "1 site needs attention" if failures == 1 else f"{failures} sites need attention"
        subject = f"[{affected}] 12-hour report ({operational}/{total} Operational)"
    else:
        subject = (
            f"[12-HOUR REPORT] {overall_status} "
            f"({operational}/{total} Operational)"
        )

    lines = [
        "WEBSITE MONITORING - ROUTINE STATUS REPORT",
        "========================================",
        "",
        f"Report generated: {generated}",
        f"Overall status: {overall_status}",
        "",
        "MONITORING SUMMARY",
        "----------------------------------------",
        f"Total websites: {total}",
        f"Operational: {operational}",
        f"Issues detected: {failures}",
        "",
        "INDIVIDUAL WEBSITE STATUS",
        "========================================",
        ""
    ]

    attachments = []

    for index, result in enumerate(results, start=1):

        status = (
            "ISSUE DETECTED"
            if result["errors"]
            else "OPERATIONAL"
        )

        lines.extend([
            f"{index}. {result['url']}",
            f"Status: {status}",
            f"Checked at: {result['timestamp']}",
            f"Check duration: {result['elapsed']:.2f} seconds"
        ])

        if result["errors"]:

            lines.append("Detected issues:")

            for error in result["errors"]:
                lines.append(f"  - {error}")

        else:
            lines.append(
                "No configured errors were detected."
            )

        if result["screenshot"]:

            filename = f"website_{index}_screenshot.png"

            attachments.append(
                (filename, result["screenshot"])
            )

            lines.append(
                f"Screenshot: {filename}"
            )

        lines.extend([
            "",
            "----------------------------------------",
            ""
        ])

    lines.extend([
        "This report shows the current status of all "
        "configured websites at the time of checking.",
        "",
        "Regular monitoring runs every 20 minutes.",
        "Error alerts are sent when persistent issues "
        "are detected.",
        "",
        "Routine status reports are sent twice daily.",
        "",
        "This is an automated report from the "
        "Website Monitoring Bot."
    ])

    body = "\n".join(lines)

    send_email(
        subject,
        body,
        attachments,
        results=results, timestamp=generated
    )

    print("Consolidated status report sent successfully.")


def check_website(
    browser,
    url,
    test_mode=False
):
    page = browser.new_page(
        viewport={
            "width": 1440,
            "height": 900
        }
    )

    errors = []
    screenshot = None

    page.on(
        "pageerror",
        lambda error: errors.append(
            f"JavaScript error: {str(error)[:300]}"
        )
    )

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
                wait_until="load",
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

    elapsed = time.monotonic() - start

    print(
        f"{url}: checked in {elapsed:.1f} seconds"
    )

    # Capture screenshots for error alerts and reports.
    try:

        screenshot = page.screenshot(
            timeout=5000,
            full_page=True
        )

        print("Screenshot captured successfully.")

    except Exception:

        print("Screenshot could not be captured.")

    finally:

        page.close()

    return {
        "url": url,
        "errors": errors,
        "screenshot": screenshot,
        "elapsed": elapsed,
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
        print("Mode: Consolidated status report")
    else:
        print("Mode: Error alerts only")

    with open(
        "websites.json",
        encoding="utf-8"
    ) as file:

        websites = json.load(file)

    results = []
    failures = 0
    notification_failures = 0

    with sync_playwright() as playwright:

        browser = playwright.chromium.launch(
            headless=True
        )

        try:

            for url in websites:

                print(f"\nChecking {url}")

                result = check_website(
                    browser,
                    url,
                    test_mode
                )

                # Retry once before reporting a real error.
                if result["errors"] and not test_mode:

                    print(
                        "Issue detected. Retrying in "
                        "10 seconds..."
                    )

                    time.sleep(10)

                    result = check_website(
                        browser,
                        url,
                        test_mode
                    )

                results.append(result)

                if result["errors"]:

                    failures += 1

                    print("ISSUE:", url)

                    for error in result["errors"]:
                        print(f" - {error}")

                    # Regular monitoring:
                    # Send an immediate error alert.
                    if not send_report:

                        try:
                            send_alert(result)

                        except Exception as error:

                            notification_failures += 1

                            print(
                                f"Failed to send alert: "
                                f"{error}"
                            )

                    else:

                        print(
                            "Issue will be included in "
                            "the consolidated report."
                        )

                else:

                    print("SUCCESS:", url)

                    if not send_report:

                        print(
                            "Website operational. "
                            "No email sent."
                        )

        finally:

            browser.close()

    # Routine reporting:
    # Send one email covering all websites.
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
    print(f"Total websites: {len(websites)}")
    print(f"Operational: {len(websites) - failures}")
    print(f"Issues detected: {failures}")
    print(
        f"Notification failures: {notification_failures}"
    )

    if failures or notification_failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
