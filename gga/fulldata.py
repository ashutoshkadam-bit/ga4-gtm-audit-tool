"""The complete data workbook: nothing cut. Everything the report summarises, as filterable Excel sheets."""
import io
import json

from . import workflow

STATUS_FILL = {"FAIL": "FDE2E2", "ERROR": "FDE2E2", "WARN": "FEF3C7", "PASS": "DCFCE7", "INFO": "E5E7EB"}
CHECK_COLS = ["scope", "account", "entity", "entity_id", "check", "status", "detail"]


def _cell(v):
    if isinstance(v, (dict, list, tuple, set)):
        v = json.dumps(v, default=str)
    s = "" if v is None else str(v)
    return s[:32000]


def to_xlsx(findings, pages=None, evidence=None, roots=None):
    """pages: list of dict(url, cap, an). roots: list of (name, workflow root). Returns .xlsx bytes."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    state = {"first": True}

    def sheet(title, cols, rows):
        if not rows:
            return
        ws = wb.active if state["first"] else wb.create_sheet()
        state["first"] = False
        ws.title = title[:31]
        ws.append(cols)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append([_cell(x) for x in r])
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for i, c in enumerate(cols, 1):
            w = max([len(str(c))] + [len(str(r[i - 1])) for r in rows[:300]])
            ws.column_dimensions[get_column_letter(i)].width = min(w + 2, 80)
        if "status" in [c.lower() for c in cols]:
            col = [c.lower() for c in cols].index("status") + 1
            for row in ws.iter_rows(min_row=2, min_col=col, max_col=col):
                f = STATUS_FILL.get(row[0].value)
                if f:
                    row[0].fill = PatternFill("solid", fgColor=f)

    order = {"FAIL": 0, "ERROR": 1, "WARN": 2, "INFO": 3, "PASS": 4}
    fs = sorted(findings, key=lambda r: (order.get(r.get("status"), 5), r.get("scope", ""), r.get("check", "")))
    sheet("All checks", CHECK_COLS, [[r.get(c, "") for c in CHECK_COLS] for r in fs])
    for n, p in enumerate(pages or [], 1):
        cap = p.get("cap") or {}
        tag = f"P{n} " if len(pages) > 1 else ""
        reqs = cap.get("requests", [])
        sheet(f"{tag}Requests", ["host", "type", "method", "status", "error", "blocked", "size", "url"],
              [[r.get("host"), r.get("type"), r.get("method"), r.get("status"), r.get("error"), r.get("blocked_reason"), r.get("encoded_size"), r.get("url")] for r in reqs])
        sheet(f"{tag}Code events", ["platform", "event", "times", "found in"], ((p.get("an") or {}).get("static_events") or {}).get("events", []))
        sheet(f"{tag}Console", ["type", "text", "url"], [[c.get("type"), c.get("text"), c.get("url")] for c in cap.get("console", [])])
        sheet(f"{tag}Cookies", ["name", "domain", "path", "secure", "httpOnly", "sameSite", "expires"],
              [[c.get("name"), c.get("domain"), c.get("path"), c.get("secure"), c.get("httpOnly"), c.get("sameSite"), c.get("expires")] for c in cap.get("cookies", [])])
        sheet(f"{tag}dataLayer", ["t_ms", "push"], [[e.get("t"), e.get("v")] for e in cap.get("datalayer", [])])
        sheet(f"{tag}CSP", ["directive", "blocked", "source", "disposition"],
              [[c.get("directive"), c.get("blocked"), c.get("source"), c.get("disposition")] for c in cap.get("csp", [])])
        sheet(f"{tag}Headers", ["header", "value"], [[k, v] for k, v in (cap.get("doc_headers") or {}).items()])
    for n, (name, root) in enumerate(roots or [], 1):
        rows = workflow.to_rows(root)
        sheet(f"Outline {n}", ["path", "level", "status", "title", "summary", "facts"], [[r[c] for c in ("path", "level", "status", "title", "summary", "facts")] for r in rows])
    ev = evidence or {}
    for i, e in enumerate(ev.get("events") or [], 1):
        sheet(f"Events {i} by host", ["hostname", "event rows", "distinct events"], e.get("hosts", []))
        sheet(f"Events {i} by stream", ["stream", "event rows", "distinct events"], e.get("streams", []))
        sheet(f"Events {i} top", ["event", "rows"], e.get("events", []))
    sm = ev.get("sitemap")
    if sm:
        sheet("Sitemap templates", ["template", "pages", "example", "audited"],
              [[t["template"], t["count"], t["url"], t["url"] in sm.get("audited", [])] for t in sm.get("templates", [])])
    a = (ev.get("apk") or {}).get("facts")
    if a:
        sheet("App", ["item", "value"], [["package", a.get("package")], ["file", a.get("name")], ["size MB", a.get("size_mb")], ["SDKs", ", ".join(a.get("sdks") or [])],
                                         ["consent", ", ".join(a.get("consent") or [])]] + [["permission", x] for x in a.get("permissions") or []])
    if state["first"]:
        wb.active.title = "Empty"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
