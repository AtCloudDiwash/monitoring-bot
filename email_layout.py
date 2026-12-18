"""Email-safe HTML alternatives for monitoring messages."""
from html import escape
from incidents import format_time, heading
from urllib.parse import urlsplit


VERIFY_NOTE = (
    "The monitoring bot follows preset rules and can flag a page that still works. "
    "Please open each flagged page in your browser to confirm the issue."
)


def site_row(result, filename):
    url = result["url"]
    safe = escape(url)
    link = safe
    if urlsplit(url).scheme in ("https", "http"):
        link = f'<a href="{safe}" style="color:#16395c;text-decoration:underline">{safe}</a>'
    errors = result["errors"]
    status = result.get("status", "Issue detected" if errors else "Operational")
    first_seen = ""
    if "first_seen" in result:
        first_seen = f"First detected {format_time(result['first_seen'])}<br>"
    color, tint = ("#a52c24", "#fff0ed") if errors else ("#09654e", "#e2f6ed")
    details = ""
    if errors:
        items = "".join(f'<li style="margin:4px 0">{escape(str(error))}</li>' for error in errors)
        details = f"""
        <div style="background:{tint};border-left:3px solid #d65345;padding:12px 16px;margin-top:14px;color:#71261f">
          <b>Detected issues</b><ul style="padding-left:18px;margin:6px 0 0">{items}</ul>
        </div>"""
    if errors and result["screenshot"]:
        details += f'<div style="margin-top:12px;color:#475970;font-size:13px">Attached &middot; {escape(filename)}</div>'
    return f"""
    <tr><td style="padding:22px 6%;border-bottom:1px solid #dfe6ed;word-break:break-word;overflow-wrap:anywhere">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>
        <td><span style="display:inline-block;background:{tint};color:{color};font-size:13px;font-weight:bold;border-radius:5px;padding:4px 9px">{escape(status)}</span></td>
        <td align="right" style="font-size:13px;color:#475970">Check &middot; {result['elapsed']:.2f} s</td>
      </tr></table>
      <div style="font-size:17px;font-weight:bold;margin:12px 0 4px;word-break:break-all">{link}</div>
      <div style="color:#53677d;font-size:13px">{first_seen}Checked {escape(result['timestamp'])}</div>
      {details}
    </td></tr>"""


def site_groups(results):
    groups = {}
    for index, row in enumerate(results, 1):
        host = urlsplit(row["url"]).hostname or row["url"]
        name = {"ncs4.usm.edu": "USM", "web.cvent.com": "Cvent"}.get(host, host)
        groups.setdefault(name, []).append((index, row))
    return sorted(groups.items(), key=lambda item: not any(r["errors"] for _, r in item[1]))


def group_summary(pages):
    count = len(pages)
    issues = sum(bool(r["errors"]) for _, r in pages)
    checked = f"{count} {'page' if count == 1 else 'pages'} checked"
    note = next((r["coverage"] for _, r in pages if r.get("coverage")), "")
    status = (f"{issues} {'issue' if issues == 1 else 'issues'}" if issues
              else "Partial check" if note else "Operational")
    return checked, status, note


def grouped_rows(results):
    blocks = []
    for name, pages in site_groups(results):
        checked, status, note = group_summary(pages)
        errors = [(i, r) for i, r in pages if r["errors"]]
        color, tint = (("#a52c24", "#fff0ed") if errors else
                       ("#884809", "#fff2d8") if note else ("#09654e", "#e2f6ed"))
        blocks.append(f"""
        <tr><td style="padding:18px 6%;border-bottom:1px solid #dfe6ed">
          <table width="100%" role="presentation" cellspacing="0" cellpadding="0"><tr>
            <td style="color:#16395c;font-size:18px"><b>{escape(name)}</b><br>
              <span style="font-size:14px;color:#53677d">{checked}</span></td>
            <td align="right"><span style="display:inline-block;padding:5px 10px;border-radius:12px;
              font-size:13px;font-weight:bold;color:{color};background:{tint}">{escape(status)}</span></td>
          </tr></table>
          {f'<div style="font-size:13px;color:#884809;margin-top:8px">{escape(note)}</div>' if note else ""}
        </td></tr>""")
        blocks.extend(site_row(r, f"website_{i}_screenshot.png") for i, r in errors)
    return "".join(blocks)


def render_email(results, timestamp, *, alert=False, image_src=None):
    total = len(results)
    failed = sum(bool(r["errors"]) for r in results)
    partial = any(r.get("coverage") for r in results)
    image = ""
    if image_src:
        image = (f'<img src="{escape(image_src)}" alt="" width="96" height="84" '
                 'align="right" style="display:block;margin:0 0 8px 12px;border:0">')
    accent = "#ff997f" if failed else "#ffd485" if partial else "#62e0bc"
    if alert:
        label, title = heading(results)
        summary = "Latest failures first" if failed else "The affected pages passed their latest check."
        rows = "".join(site_row(row, f"website_{i}_screenshot.png")
                       for i, row in enumerate(results, 1))
    else:
        label = "12-hour status report"
        title = (f"{failed} {'page needs' if failed == 1 else 'pages need'} attention"
                 if failed else "Check incomplete" if partial else "All checked pages operational")
        summary = f"{total} {'page' if total == 1 else 'pages'} checked"
        if partial:
            summary += " &middot; Partial coverage"
        rows = grouped_rows(results)
    notice = ""
    if failed:
        notice = f"""<tr><td style="padding:14px 6%;background:#fff5df;color:#694614;font-size:14px">
          <b>Manual check recommended</b><br>{escape(VERIFY_NOTE)}
        </td></tr>"""
    footer = "Website Monitoring Bot"
    if not alert:
        footer += " &middot; Reports twice daily"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title></head>
<body style="margin:0;background:#edf2f6;font:15px/1.5 Arial,sans-serif;color:#172e46">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#edf2f6">
<tr><td align="center" style="padding:24px 10px">
<table role="presentation" width="600" cellspacing="0" cellpadding="0" bgcolor="#ffffff"
 style="width:100%;max-width:600px;text-align:left;border-radius:12px;font:15px/1.5 Arial,sans-serif">
<tr><td bgcolor="#102c46" style="border-radius:12px 12px 0 0;border-top:5px solid {accent};padding:25px 6%;color:white">
  {image}
  <div style="color:{accent};font-size:12px;letter-spacing:1.6px;font-weight:bold">{label.upper()}</div>
  <h1 style="font-size:26px;line-height:1.2;margin:12px 0 6px">{title}</h1>
  <div>{summary}</div>
  <div style="font-size:13px;color:#c3d4e4;margin-top:15px">{escape(timestamp)}</div>
</td></tr>
{notice}
{rows}
<tr><td style="padding:18px 6%;color:#53677d;font-size:12px">{footer}</td></tr>
</table></td></tr></table></body></html>"""
