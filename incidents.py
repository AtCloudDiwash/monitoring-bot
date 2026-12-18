"""Plan one alert digest for the run, independently of scheduled reports."""
from datetime import datetime
import re
from zoneinfo import ZoneInfo


REMINDER_SECONDS = 12 * 60 * 60
CENTRAL = ZoneInfo("America/Chicago")


def error_type(message):
    # Browser exceptions can include timing, URLs and variable call logs.
    if message.startswith("Browser error:"):
        code = re.search(r"net::(ERR_[A-Z_0-9]+)", message)
        if code:
            return code.group(1)
        return "Timeout" if "timeout" in message.lower() else "Browser error"
    return message


def format_time(epoch):
    return datetime.fromtimestamp(epoch, CENTRAL).strftime("%b %d, %Y at %I:%M %p %Z")


def plan(previous, results, now):
    """Return the next state and ordered alert rows. Only checked pages can recover."""
    active = dict(previous)
    open_rows, recovered = [], []
    due = False
    for row in results:
        url = row["url"]
        before = previous.get(url)
        if not row["errors"]:
            if before:
                del active[url]
                recovered.append(dict(row, status="Recovered", first_seen=before["first_seen"]))
            continue

        kinds = sorted({error_type(e) for e in row["errors"]})
        new = not before or bool(set(kinds).difference(before["errors"]))
        first = row["checked_at"] if new else before["first_seen"]
        last = None if new else before["last_alert"]
        if new or now - last >= REMINDER_SECONDS:
            due = True
        active[url] = dict(errors=kinds, first_seen=first, last_alert=last,
                           discovered=row["discovered"])
        open_rows.append(dict(row, first_seen=first, status="New" if new else "Ongoing"))

    if not due and not recovered:
        return active, []

    # A combined alert also reminds recipients about all other active outages.
    for row in open_rows:
        active[row["url"]]["last_alert"] = now
    open_rows.sort(key=lambda r: r["first_seen"], reverse=True)
    return active, open_rows + recovered


def heading(rows):
    new = sum(r["status"] == "New" for r in rows)
    recovered = sum(r["status"] == "Recovered" for r in rows)
    active = len(rows) - recovered
    if not active:
        return "Recovered", f"{recovered} {'page is' if recovered == 1 else 'pages are'} back online"
    label = "New issue" if new else "Status update" if recovered else "12-hour reminder"
    title = f"{active} {'page needs' if active == 1 else 'pages need'} attention"
    if recovered:
        title += f" · {recovered} recovered"
    return label, title
