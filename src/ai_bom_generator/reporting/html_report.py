"""Offline HTML. Only the fixed search script is executable."""
from base64 import b64encode
from hashlib import sha256
from html import escape


_STYLE = """
*{box-sizing:border-box}html{scroll-padding:5rem}body{margin:0;background:#f1f4f5;color:#182e3c;font:15px/1.55 system-ui,sans-serif}
main,header>div,nav>div{max-width:1200px;margin:auto;padding:0 4%}
header{background:#102e3b;color:white;border-top:5px solid #50d7b1;padding:35px 0 32px}
strong,small,th{font-size:12px;text-transform:uppercase;letter-spacing:.09em;font-weight:700}
strong{color:#78e1c4}h1{font-size:clamp(28px,4vw,43px);letter-spacing:-.04em;margin:6px 0}
header p{color:#c4dbdf;margin:5px 0}code{font:12px/1.6 ui-monospace,monospace;overflow-wrap:anywhere}
header code{color:#c0d6dd}nav{position:sticky;top:0;background:white;border-bottom:1px solid #d9e1e4;z-index:1}
nav>div{display:flex;gap:23px;overflow:auto;white-space:nowrap}a{color:#075f60;text-decoration:none;font-weight:600;padding:14px 0}
a:hover,a:focus{text-decoration:underline}.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:24px 0}
article,section{background:white;border:1px solid #dce4e5;border-radius:12px;overflow:hidden}
article{padding:15px 22px}article b{display:block;font-size:29px;letter-spacing:-.04em}
small{color:#516b77}section{margin:0 0 20px}h2{margin:0;font-size:19px;letter-spacing:-.02em}
.title{display:flex;align-items:center;gap:12px;padding:18px 20px;flex-wrap:wrap}
.title span{color:#48616d;font-size:13px}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;text-align:left;font-size:14px}
td,th{padding:12px 20px;border-top:1px solid #e6ebec}th{color:#4d6471;background:#f7f9fa;font-size:11px}
td{vertical-align:top;overflow-wrap:anywhere;min-width:90px;max-width:360px}td:first-child{font-weight:600}
tr:hover{background:#f7fbfb}.empty{color:#58707c;margin:0 20px 22px}.pill{display:inline-block;font-size:12px;
padding:3px 10px;border-radius:16px;background:#e9eef1;color:#384c56;font-weight:650;white-space:nowrap}
.good{background:#cef6e6;color:#075747}.bad{background:#ffe2de;color:#932c26}.warn{background:#ffefc3;color:#7b4c05}
header .pill{font-size:15px;float:right;margin-top:4px;padding:6px 16px;text-transform:uppercase;letter-spacing:.05em}
input{margin-left:auto;padding:10px 14px;border:1px solid #b5c6c9;border-radius:7px;min-width:min(330px,100%);font:inherit}
.edges{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(420px,100%),1fr));gap:14px;padding:0 20px 22px}
.edge{display:grid;grid-template-columns:1fr 1fr 1fr;align-items:center;text-align:center}
.edge b{background:#e7f6f2;color:#115c53;padding:10px;border:1px solid #abd8ca;border-radius:7px;overflow-wrap:anywhere}
.edge b:last-child{background:#f2f5fc;color:#364879;border-color:#d2dcf3}
.edge span{font-size:12px;border-bottom:2px solid #88a6ac;position:relative;margin-bottom:18px;color:#42606b}
.edge span:after{content:'▶';position:absolute;right:-2px;bottom:-10px;color:#688991}
.edge small{display:block;font-size:9px}footer{color:#53707a;font-size:13px;padding:5px 0 30px}
@media(max-width:700px){.metrics{grid-template-columns:1fr 1fr}td,th{padding:10px}article{padding:12px}.edge{font-size:12px}}
@media print{nav,input{display:none}.scroll,section{overflow:visible}tr,.edge{break-inside:avoid}td,th{min-width:0;font-size:9px;padding:4px}}
"""
_SCRIPT = """
const search = document.getElementById('search');
if (search) {
  const rows = Array.from(document.querySelectorAll('#evidence tbody tr'));
  search.addEventListener('input', () => {
    const q = search.value.toLowerCase().trim();
    let shown = 0;
    for (const row of rows) {
      row.hidden = !row.textContent.toLowerCase().includes(q);
      if (!row.hidden) shown++;
    }
    document.getElementById('matches').textContent = shown + ' of ' + rows.length;
  });
}
"""


def _cell(value):
    text = escape(value)
    if value in ("allowed", "complete", "reported", "direct"):
        return f'<span class="pill good">{text}</span>'
    if value in ("blocked", "conflict", "conflicted", "incomplete", "removed"):
        return f'<span class="pill bad">{text}</span>'
    if value in ("unknown", "unavailable", "indirect"):
        return f'<span class="pill warn">{text}</span>'
    return f"<code>{text}</code>" if len(text) >= 64 else text


def _section(table):
    key = table.title.lower().replace(" ", "-")
    yield f'<section id="{key}"><div class="title"><h2>{table.title}</h2>'
    if table.title == "Evidence" and table.rows:
        yield f'<span id="matches" aria-live="polite">{len(table.rows)}</span>'
        yield '<input id="search" type="search" aria-label="Filter evidence" placeholder="Search evidence IDs, fields or sources">'
    else:
        yield f'<span>{len(table.rows)}</span>'
    yield "</div>"
    if not table.rows:
        yield f'<p class="empty">{table.empty}</p>'
    elif table.title == "Relationships":
        yield '<div class="edges">'
        for start, rel, end, kind in table.rows:
            yield (f'<div class="edge"><b>{escape(start)}</b><span>{escape(rel)}</span>'
                   f'<b>{escape(end)}<small>{escape(kind)}</small></b></div>')
        yield "</div>"
    else:
        yield '<div class="scroll"><table><thead><tr>' + "".join(f"<th>{c}</th>" for c in table.columns) + "</tr></thead><tbody>"
        for row in table.rows:
            yield "<tr>" + "".join(f"<td>{_cell(v)}</td>" for v in row) + "</tr>"
        yield "</tbody></table></div>"
    yield "</section>"


def render(data):
    script_hash = b64encode(sha256(_SCRIPT.encode()).digest()).decode()
    status = data["status"]
    badge = "good" if status == "passed" else "bad"
    nav = "".join(f'<a href="#{t.title.lower().replace(" ", "-")}">{t.title}</a>' for t in data["tables"])
    metrics = "".join(f'<article><small>{label}</small><b>{data[key]}</b></article>' for key, label in (
        ("models", "Models"), ("components", "Components"), ("artifacts", "Artifacts"), ("affected", "Affected models")))
    sections = "".join(block for table in data["tables"] for block in _section(table))
    baseline = f'<br><code>Baseline {data["baseline"]}</code>' if data["baseline"] else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{script_hash}'; base-uri 'none'; form-action 'none'">
<title>AI-BOM · Release review</title><style>{_STYLE}</style></head>
<body><header><div><strong>AI-BOM / Evidence review</strong><span class="pill {badge}">{status}</span>
<h1>Release overview</h1><p>{escape(data["gates"])}</p><code>Evidence {data["identity"]}</code>{baseline}</div></header>
<nav><div>{nav}</div></nav><main><div class="metrics">{metrics}</div>{sections}
<footer>AI-BOM Generator · Local snapshot. Impact follows recorded relationships only.
A passing gate does not guarantee complete evidence.</footer></main><script>{_SCRIPT}</script></body></html>
"""
