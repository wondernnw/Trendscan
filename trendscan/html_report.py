"""Designed HTML for readers without the app: the report as a self-contained page (email attachment,
download) and the report email itself.

The report Markdown is the single source; this module only renders it. Text from feeds and Gemini is
escaped (no HTML or script can come through), and only http(s) links are kept.
"""

from __future__ import annotations

import html
import re
from datetime import date
from urllib.parse import urlsplit

import markdown as md_lib

FOLD = re.compile(r"<details>\s*<summary>(.*?)</summary>(.*?)</details>", re.S)
MODE_LABEL = {"scanning": "Quellenscanning", "scouting": "Trend Scouting"}
ACCENT = {"scanning": ("#1f5fae", "#e8f0fb", "#8fb6ea"), "scouting": ("#0f7b6c", "#e2f3f0", "#7cc9bd")}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", ""}


# ---------- Markdown -> safe HTML ----------

CODE = re.compile(r"(^```.*?^```[ \t]*$)", re.S | re.M)


def _to_html(text: str) -> str:
    """Markdown to HTML. Raw HTML in the text is shown as text, never executed. Code blocks (the Perplexity
    prompts) are escaped by Markdown itself, so "<" is only replaced outside of them."""
    text = "".join(part if part.startswith("```") else part.replace("<", "&lt;") for part in CODE.split(text))
    out = md_lib.markdown(text, extensions=["tables", "sane_lists", "fenced_code"], output_format="html")
    out = re.sub(r'<a href="(?!https?://|#)[^"]*"', '<a href="#"', out)          # only web links
    out = re.sub(r'<a href="([^"]+)">\[(\d+)\]</a>', r'<a class="cite" href="\1" title="Quelle \2">\2</a>', out)
    out = out.replace('<a href="http', '<a target="_blank" rel="noopener" href="http')
    return out


def _inline(text: str) -> str:
    return re.sub(r"^<p>|</p>$", "", _to_html(text).strip())


def _body_html(text: str) -> str:
    """Report body with its folded sections (<details> written by TrendScan) as real details."""
    parts, pos = [], 0
    for m in FOLD.finditer(text):
        parts.append(_to_html(text[pos:m.start()]))
        css = ' class="appendix"' if "Technischer Anhang" in m.group(1) else ""
        parts.append(f"<details{css}><summary>{_inline(m.group(1))}</summary>"
                     f'<div class="fold">{_to_html(m.group(2))}</div></details>')
        pos = m.end()
    parts.append(_to_html(text[pos:]))
    out = "\n".join(parts)
    out = out.replace("<p><strong>Auf einen Blick:</strong>", '<p class="glance"><strong>Auf einen Blick:</strong>')
    out = re.sub(r"(<h4>.*?</h4>\s*<ul>.*?</ul>)", r'<div class="card">\1</div>', out, flags=re.S)
    out = re.sub(r"(<table>.*?</table>)", r'<div class="table-wrap">\1</div>', out, flags=re.S)
    return out


def _split_header(text: str) -> tuple[str, str, str]:
    """('Technology Trend Scouting – Stichtag 24.11.2026', 'Zeitraum … · erstellt …', rest)."""
    m = re.match(r"#\s+(.+?)\n+(?:_(.+?)_\n+)?", text)
    if not m:
        return "", "", text
    return m.group(1).strip(), (m.group(2) or "").strip(), text[m.end():]


# ---------- the report page ----------

CSS = """
:root { --bg:#f4f6f9; --page:#ffffff; --text:#1d2633; --muted:#5d6878; --line:#e2e7ee; --zebra:#f8fafc;
        --accent:%(a)s; --soft:%(s)s; --band:%(a)s; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#12161c; --page:#1a2029; --text:#e4e8ee; --muted:#9aa5b4; --line:#2c3440; --zebra:#1f2631;
          --accent:%(d)s; --soft:#22303b; }
}
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--text);
       font:16px/1.6 -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
.top { background:var(--band); color:#fff; padding:28px 16px 64px; }
.top .inner, main, footer { max-width:880px; margin:0 auto; }
.brand { font-size:13px; letter-spacing:.08em; text-transform:uppercase; opacity:.85; }
.badge { display:inline-block; margin-left:8px; padding:2px 10px; border-radius:999px;
         background:rgba(255,255,255,.18); font-size:12px; letter-spacing:.04em; }
h1 { margin:10px 0 6px; font-size:28px; line-height:1.25; }
.meta { font-size:14px; opacity:.9; }
main { background:var(--page); margin-top:-40px; padding:8px 40px 32px; border-radius:14px;
       box-shadow:0 2px 12px rgba(15,30,60,.08); }
h2 { font-size:21px; margin:36px 0 12px; padding-left:12px; border-left:4px solid var(--accent); }
h3 { font-size:17px; margin:26px 0 8px; color:var(--accent); }
h4 { font-size:16px; margin:0 0 6px; }
p { margin:0 0 12px; }
a { color:var(--accent); text-decoration:none; }
a:hover { text-decoration:underline; }
ul, ol { padding-left:22px; margin:0 0 12px; }
li { margin:3px 0; }
em { color:var(--muted); }
hr { border:0; border-top:1px solid var(--line); margin:32px 0; }
.glance { background:var(--soft); border-radius:10px; padding:12px 16px; }
.card { border:1px solid var(--line); border-left:4px solid var(--accent); border-radius:10px;
        padding:14px 16px 6px; margin:12px 0; }
.card ul { list-style:none; padding-left:0; }
a.cite { display:inline-block; min-width:20px; padding:0 6px; border-radius:999px; background:var(--soft);
         font-size:12px; line-height:18px; text-align:center; vertical-align:1px; }
.table-wrap { overflow-x:auto; margin:8px 0 16px; }
table { border-collapse:collapse; width:100%%; font-size:14px; }
th, td { text-align:left; padding:7px 10px; border-bottom:1px solid var(--line); vertical-align:top; }
th { background:var(--soft); }
tr:nth-child(even) td { background:var(--zebra); }
details { border:1px solid var(--line); border-radius:10px; margin:10px 0; background:var(--page); }
details > summary { cursor:pointer; padding:10px 14px; font-weight:600; list-style:none; }
details > summary::-webkit-details-marker { display:none; }
details > summary::before { content:"▸"; display:inline-block; width:18px; color:var(--accent); }
details[open] > summary::before { content:"▾"; }
details > .fold { padding:0 16px 8px; border-top:1px solid var(--line); }
details.appendix { background:var(--zebra); font-size:14px; }
pre { white-space:pre-wrap; word-break:break-word; background:var(--zebra); border:1px solid var(--line);
      border-radius:8px; padding:12px 14px; font-size:12.5px; line-height:1.45; }
code { font-family:ui-monospace, Menlo, Consolas, monospace; }
footer { color:var(--muted); font-size:13px; padding:18px 16px 40px; text-align:center; }
@media (max-width:640px) { main { padding:4px 18px 24px; } h1 { font-size:23px; } }
@media print {
  :root { --bg:#fff; --page:#fff; --text:#1d2633; --muted:#5d6878; --line:#e2e7ee; --zebra:#f8fafc; }
  * { -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  body { background:#fff; } .top { padding:16px; } main { box-shadow:none; margin:0; padding:0 16px; }
  h2, h3 { break-after:avoid; }
  details { border:0; } details > summary::before { content:""; }
}
"""


def report_html(markdown_text: str, mode: str) -> str:
    """The saved report as one self-contained, designed HTML page (offline, light and dark, printable)."""
    title, meta, body = _split_header(markdown_text)
    a, s, d = ACCENT.get(mode, ACCENT["scanning"])
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title or 'TrendScan-Bericht')}</title>
<style>{CSS % {"a": a, "s": s, "d": d}}</style></head>
<body>
<header class="top"><div class="inner">
<div class="brand">TrendScan<span class="badge">{MODE_LABEL.get(mode, '')}</span></div>
<h1>{html.escape(title)}</h1>
<div class="meta">{_inline(meta) if meta else ''}</div>
</div></header>
<main>
{_body_html(body)}
</main>
<footer>Erstellt mit TrendScan · Einordnung und Zusammenfassung KI-gestützt (Gemini) · Aussagen vor einer
Weiterverwendung an der verlinkten Quelle prüfen.</footer>
<script>window.addEventListener("beforeprint", () => document.querySelectorAll("details").forEach(d => d.open = true));</script>
</body></html>
"""


# ---------- the email ----------

def shared_app_url(app_url: str | None) -> str | None:
    """The app address for colleagues, or None if it only works on this computer (localhost)."""
    if not app_url:
        return None
    host = (urlsplit(app_url).hostname or "").lower()
    return None if host in LOCAL_HOSTS or host.endswith(".localhost") else app_url


def first_section(markdown_text: str) -> str:
    """The text of section 1 (Kurzüberblick / Executive Summary) without its heading."""
    m = re.search(r"^## 1\..*?\n(.*?)(?=^## 2\.|\Z)", markdown_text, flags=re.M | re.S)
    return m.group(1).strip() if m else ""


def _email_inline_styles(fragment: str, accent: str, soft: str) -> str:
    """Email clients ignore <style>: every element gets its look inline."""
    fragment = fragment.replace('<p class="glance">',
                                f'<p style="margin:0 0 14px;padding:12px 14px;background:{soft};border-radius:8px;'
                                'font-size:14px;line-height:1.55">')
    fragment = fragment.replace("<p>", '<p style="margin:0 0 14px;line-height:1.6">')
    fragment = fragment.replace('<a class="cite"',
                                f'<a style="display:inline-block;padding:0 6px;border-radius:9px;background:{soft};'
                                f'color:{accent};font-size:12px;line-height:18px;text-decoration:none"')
    return fragment.replace('<a target="_blank" rel="noopener" href=',
                            f'<a target="_blank" rel="noopener" style="color:{accent};text-decoration:none" href=')


def email_html(mode: str, start: date, end: date, counts: dict, markdown_text: str, attachment: str | None,
               csv_name: str | None, problem: str = "", app_url: str | None = None, pdf_name: str | None = None) -> str:
    """The report email: header, key figures, the overview with clickable sources, how to open the report."""
    a, s, _ = ACCENT.get(mode, ACCENT["scanning"])
    title, _, _ = _split_header(markdown_text)
    overview = _email_inline_styles(_body_html(first_section(markdown_text)), a, s)
    figures = ([(counts.get("relevant", 0), "neue relevante Veröffentlichungen"), (counts.get("hot", 0), "Hot Publikationen 🔥🔥🔥"),
                (counts.get("updates", 0), "neue Ausgaben/Versionen")] if mode == "scanning" else
               [(counts.get("relevant", 0), "relevante Funde"), (counts.get("signals", 0), "mögliche Trendsignale"),
                (counts.get("hot", 0), "Hot Topics 🔥🔥🔥")])
    cells = "".join(
        f'<td width="33%" style="padding:12px 8px;text-align:center;background:{s};border-radius:8px">'
        f'<div style="font-size:24px;font-weight:700;color:{a}">{n}</div>'
        f'<div style="font-size:12px;color:#5d6878">{label}</div></td>'
        + ('<td width="8" style="font-size:0">&nbsp;</td>' if i < 2 else "")
        for i, (n, label) in enumerate(figures))
    notice = (f'<p style="margin:0 0 14px;padding:10px 14px;background:#fff4d6;border-radius:8px;font-size:14px">'
              f'Hinweis: Die KI-Zusammenfassung fehlt ({html.escape(problem)}). Der Bericht enthält trotzdem alle '
              'Funde; er kann später neu erstellt werden.</p>') if problem else ""
    button = (f'<p style="margin:0 0 16px"><a href="{html.escape(app_url, quote=True)}" style="display:inline-block;'
              f'background:{a};color:#ffffff;padding:9px 16px;border-radius:8px;text-decoration:none;'
              'font-weight:600">TrendScan öffnen</a></p>') if app_url else ""
    lines = []
    if pdf_name:
        lines.append(f"Zum Lesen – auch in der Vorschau jedes Mailprogramms: Anhang <b>{html.escape(pdf_name)}</b>.")
    if attachment:
        lines.append(f"Anhang <b>{html.escape(attachment)}</b>: öffnet sich per Doppelklick im Browser, mit allen "
                     "Funden, Trendsignalen, Empfehlungen, klickbaren Quellen und aufklappbaren Abschnitten. In "
                     "Web-Mail wie Gmail zeigt die Vorschau nur den Quelltext: dort den Anhang zuerst herunterladen "
                     "und dann öffnen.")
    if csv_name:
        lines.append(f"Alle Funde für Excel: <b>{html.escape(csv_name)}</b>.")
    if not (pdf_name or attachment):
        lines.append("Der vollständige Bericht konnte nicht als PDF angehängt werden (kein Chrome/Edge gefunden). "
                     "Er liegt in TrendScan im Bereich „Report“ und im Berichtsordner.")
    how_to_open = "<br>\n".join(lines)
    return f"""<!doctype html><html lang="de"><head><meta charset="utf-8"></head>
<body style="margin:0;padding:0;background:#f4f6f9">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f6f9"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="max-width:640px;width:100%;background:#ffffff;border-radius:12px;font-family:-apple-system,'Segoe UI',Roboto,Arial,sans-serif;color:#1d2633">
<tr><td style="background:{a};color:#ffffff;padding:22px 28px;border-radius:12px 12px 0 0">
<div style="font-size:12px;letter-spacing:1px;text-transform:uppercase;opacity:.85">TrendScan · {MODE_LABEL.get(mode, '')}</div>
<div style="font-size:22px;font-weight:700;margin-top:6px">{html.escape(title)}</div>
<div style="font-size:14px;opacity:.9;margin-top:4px">Zeitraum {start:%d.%m.%Y} – {end:%d.%m.%Y}</div>
</td></tr>
<tr><td style="padding:22px 28px 6px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{cells}</tr></table>
</td></tr>
<tr><td style="padding:16px 28px 4px;font-size:15px">
{notice}
<div style="font-size:12px;letter-spacing:1px;text-transform:uppercase;color:#5d6878;margin-bottom:8px">Kurzüberblick</div>
{overview}
</td></tr>
<tr><td style="padding:4px 28px 22px">
<div style="border:1px solid #e2e7ee;border-radius:10px;padding:14px 16px;font-size:14px;line-height:1.55">
<div style="font-weight:600;margin-bottom:4px">Vollständigen Bericht öffnen</div>
{how_to_open}
</div>
{button}
</td></tr>
<tr><td style="padding:14px 28px 20px;border-top:1px solid #e2e7ee;font-size:12px;color:#5d6878">
KI-gestützt erstellt (Gemini). Aussagen vor einer Weiterverwendung an der verlinkten Quelle prüfen.
</td></tr>
</table></td></tr></table>
</body></html>"""
