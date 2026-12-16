"""Email-safe HTML alternatives for monitoring messages."""
from html import escape
from urllib.parse import urlsplit


def site_row(result, filename):
    url = result["url"]
    safe = escape(url)
    link = safe
    if urlsplit(url).scheme in ("https", "http"):
        link = f'<a href="{safe}" style="color:#16395c;text-decoration:underline">{safe}</a>'
    errors = result["errors"]
    status = "Issue detected" if errors else "Operational"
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
        <td><span style="display:inline-block;background:{tint};color:{color};font-size:13px;font-weight:bold;border-radius:5px;padding:4px 9px">{status}</span></td>
        <td align="right" style="font-size:13px;color:#475970">Check &middot; {result['elapsed']:.2f} s</td>
      </tr></table>
      <div style="font-size:17px;font-weight:bold;margin:12px 0 4px;word-break:break-all">{link}</div>
      <div style="color:#53677d;font-size:13px">Checked {escape(result['timestamp'])}</div>
      {details}
    </td></tr>"""


def render_email(results, timestamp, *, alert=False, image_src=None):
    total = len(results)
    failed = sum(bool(r["errors"]) for r in results)
    image = ""
    if image_src:
        image = (f'<img src="{escape(image_src)}" alt="" width="96" height="84" '
                 'align="right" style="display:block;margin:0 0 8px 12px;border:0">')
    accent = "#ff997f" if failed else "#62e0bc"
    if alert:
        label = "Website alert"
        title = "A site needs attention"
        summary = "Review the errors below and check the affected site."
    else:
        label = "12-hour status report"
        title = f"{total - failed} of {total} sites operational"
        summary = (f"{failed} {'site needs' if failed == 1 else 'sites need'} attention."
                   if failed else "No issues detected during this check.")
    # Preserve attachment numbering even when displaying failed sites first.
    ordered = sorted(enumerate(results, 1), key=lambda pair: not pair[1]["errors"])
    rows = "".join(site_row(r, "website_screenshot.png" if alert else f"website_{i}_screenshot.png")
                   for i, r in ordered)
    footer = "Automated message from the Website Monitoring Bot."
    if not alert:
        footer += " Sites are checked every 20 minutes. Reports are sent twice daily."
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
{rows}
<tr><td style="padding:18px 6%;color:#53677d;font-size:12px">{footer}</td></tr>
</table></td></tr></table></body></html>"""
