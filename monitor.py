import os
import json
import time
import ssl
import smtplib
from datetime import datetime
from zoneinfo import ZoneInfo
from email.message import EmailMessage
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


def send_alert(url, errors, screenshot=None, elapsed=None):
    sender = os.environ["EMAIL_SENDER"]
    password = os.environ["EMAIL_PASSWORD"]

    receivers = [
        email.strip()
        for email in os.environ["EMAIL_RECEIVER"].split(",")
        if email.strip()
    ]

    if not receivers:
        raise ValueError("No email recipients configured")

    timestamp = datetime.now(TIMEZONE).strftime(
        "%B %d, %Y at %I:%M:%S %p %Z"
    )

    if errors:
        status = "Potential problem detected"
        subject = f"Website Monitoring Alert - {url}"
        details = "\n".join(errors)
    else:
        status = "Operational"
        subject = f"Website Monitoring Report - {url}"
        details = (
            "Website loaded successfully.\n"
            "No configured errors were detected."
        )

    load_time = (
        f"{elapsed:.2f} seconds"
        if elapsed is not None
        else "Not available"
    )

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = ", ".join(receivers)

    message.set_content(
        f"Website: {url}\n"
        f"Checked at: {timestamp}\n"
        f"Status: {status}\n"
        f"Check duration: {load_time}\n\n"
        f"Details:\n{details}\n\n"
        "This is an automated report from the "
        "Website Monitoring Bot."
    )

    if screenshot:
        message.add_attachment(
            screenshot,
            maintype="image",
            subtype="png",
            filename="website_screenshot.png"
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


def check_website(
    browser,
    url,
    test_mode=False,
    send_report=False
):
    page = browser.new_page(
        viewport={"width": 1440, "height": 900}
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

    print(f"{url}: checked in {elapsed:.1f} seconds")

    # Always capture a screenshot
    try:
        screenshot = page.screenshot(
            timeout=5000,
            full_page=True
        )
        print("Screenshot captured successfully.")
    except Exception:
        print("Screenshot could not be captured.")

    page.close()

    return errors, screenshot, elapsed


def main():
    test_mode = (
        os.getenv("TEST_ALERT", "false").lower() == "true"
    )

    send_report = (
        os.getenv("SEND_REPORT", "false").lower() == "true"
    )

    print("Website Monitoring Bot started.")
    print(f"Simulation mode: {test_mode}")
    print(f"Send monitoring report: {send_report}")

    with open("websites.json") as file:
        websites = json.load(file)

    failures = 0

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True
        )

        for url in websites:
            print(f"\nChecking {url}")

            errors, screenshot, elapsed = check_website(
                browser,
                url,
                test_mode,
                send_report
            )

            # Retry once before reporting a real error.
            if errors and not test_mode:
                print("Issue detected. Retrying...")
                time.sleep(10)

                errors, screenshot, elapsed = check_website(
                    browser,
                    url,
                    test_mode,
                    send_report
                )

            now = datetime.now(TIMEZONE)

            # Quiet hours: 1 AM to 5 AM Central Time.
            quiet_hours = 1 <= now.hour < 5

            if errors:
                failures += 1

                print("ISSUE:", url)

                for error in errors:
                    print(f" - {error}")

                if not quiet_hours or send_report or test_mode:
                    send_alert(
                        url,
                        errors,
                        screenshot,
                        elapsed
                    )
                else:
                    print(
                        "Email suppressed during quiet hours."
                    )

            else:
                print("SUCCESS:", url)

                # Send a genuine success report when requested.
                if send_report:
                    send_alert(
                        url,
                        [],
                        screenshot,
                        elapsed
                    )

        browser.close()

    print("\nMonitoring completed.")
    print(f"Total websites: {len(websites)}")
    print(f"Operational: {len(websites) - failures}")
    print(f"Issues detected: {failures}")

    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
