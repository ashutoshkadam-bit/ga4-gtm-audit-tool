"""Turns audit findings into CSV, Excel and a self-contained HTML report."""
import collections
import csv
import datetime
import html
import io

COLS = ["scope", "account", "entity", "entity_id", "check", "status", "detail"]
ORDER = ["FAIL", "WARN", "ERROR", "PASS", "INFO"]
COLORS = {"FAIL": "#f8d7da", "WARN": "#fff3cd", "ERROR": "#e2d9f3", "PASS": "#d4edda", "INFO": "#e9ecef"}


def summarize(findings):
    """One row per property or container with status counts and a 0-100 health score."""
    by = collections.defaultdict(collections.Counter)
    for r in findings:
        by[(r["scope"], r["account"], r["entity"], r["entity_id"])][r["status"]] += 1
    rows = []
    for (scope, acct, ent, eid), c in by.items():
        score = max(0, 100 - 20 * c["FAIL"] - min(40, 5 * (c["WARN"] + c["ERROR"])))
        rows.append(dict(scope=scope, account=acct, entity=ent, entity_id=eid, score=score,
                         FAIL=c["FAIL"], WARN=c["WARN"], ERROR=c["ERROR"], PASS=c["PASS"], INFO=c["INFO"]))
    rows.sort(key=lambda r: (r["score"], r["account"], r["entity"]))
    return rows


def by_check(findings):
    by = collections.defaultdict(collections.Counter)
    for r in findings:
        by[(r["scope"], r["check"])][r["status"]] += 1
    rows = [dict(scope=s, check=c, **{k: v[k] for k in ORDER}) for (s, c), v in by.items()]
    rows.sort(key=lambda r: (-(r["FAIL"] * 1000 + r["WARN"]), r["scope"], r["check"]))
    return rows


def by_account(findings):
    ent = collections.defaultdict(set)
    cnt = collections.defaultdict(collections.Counter)
    for r in findings:
        k = (r["scope"], r["account"])
        ent[k].add(r["entity_id"] or r["entity"])
        cnt[k][r["status"]] += 1
    rows = [dict(scope=s, account=a, entities=len(ent[(s, a)]), **{k: cnt[(s, a)][k] for k in ("FAIL", "WARN", "ERROR")})
            for (s, a) in ent]
    rows.sort(key=lambda r: (-(r["FAIL"] * 1000 + r["WARN"]), r["scope"], r["account"]))
    return rows


def rating(score):
    return "Good" if score >= 85 else "Fair" if score >= 70 else "Poor" if score >= 50 else "Critical"


def _first_sentence(text):
    text = (text or "").strip()
    cut = text.find(". ")
    return text[:cut + 1] if 0 < cut < 220 else text[:220]


def executive_summary(findings, top=8):
    """A plain-language overview of a whole audit: overall health, what to fix first, where, and what could not be checked."""
    from . import knowledge
    items = summarize(findings)
    tot = collections.Counter(r["status"] for r in findings)
    if not items:
        return dict(empty=True)
    avg = round(sum(i["score"] for i in items) / len(items))
    scopes = collections.Counter(i["scope"] for i in items)
    accounts = {(i["scope"], i["account"]) for i in items}
    dist = dict(healthy=sum(i["score"] >= 85 for i in items), attention=sum(50 <= i["score"] < 85 for i in items),
                critical=sum(i["score"] < 50 for i in items))
    guides = {g["check"]: g for g in knowledge.for_findings(findings)}
    affected = collections.defaultdict(lambda: collections.defaultdict(set))
    for r in findings:
        if r["status"] in ("FAIL", "WARN", "ERROR"):
            affected[r["check"]][r["status"]].add(r["entity_id"] or r["entity"])
    problems = []
    for chk, st_ in affected.items():
        g = guides.get(chk, {})
        problems.append(dict(check=chk, fails=len(st_["FAIL"]), warns=len(st_["WARN"]), errors=len(st_["ERROR"]),
                             items=len(set().union(*st_.values())), why=_first_sentence(g.get("why", "")), fix=g.get("fix", "")))
    problems.sort(key=lambda p: (-(p["fails"] * 3 + p["warns"] + p["errors"] * 0.5), p["check"]))
    fix_first = [p for p in problems if p["fails"]][:top]
    next_up = [p for p in problems if not p["fails"] and p["warns"]][:top]
    could_not = [p for p in problems if p["errors"]][:top]
    accts = by_account(findings)[:5]
    worst = [i for i in items if i["score"] < 85][:5]
    if dist["critical"]:
        headline = (f"{dist['critical']} of {len(items)} audited items are in critical shape. Start with the failures listed under "
                    "Fix first; they are broken or missing settings, not just best-practice gaps.")
    elif tot["FAIL"]:
        headline = f"No item is critical, but {tot['FAIL']} checks failed across {len(fix_first)} kinds of problem. Fix those first."
    elif tot["WARN"]:
        headline = f"Nothing failed outright. {tot['WARN']} warnings are risks or best-practice gaps worth scheduling."
    else:
        headline = "No failures or warnings were found."
    return dict(empty=False, average=avg, rating=rating(avg), headline=headline, items=len(items), accounts=len(accounts),
                scopes=dict(scopes), checks=len(findings), totals={k: tot[k] for k in ORDER}, distribution=dist,
                fix_first=fix_first, next_up=next_up, could_not=could_not, accounts_top=accts, worst_items=worst)


def summary_markdown(s):
    """The executive summary as Markdown (used on screen)."""
    if s.get("empty"):
        return "No findings to summarise."
    t = s["totals"]
    scope_txt = ", ".join(f"{n} {k}" for k, n in s["scopes"].items())
    out = [f"**{s['headline']}**", "",
           f"Overall health **{s['average']}/100 ({s['rating']})** across {s['items']} items ({scope_txt}) in {s['accounts']} accounts. "
           f"{s['checks']} checks ran: {t['FAIL']} fail, {t['WARN']} warn, {t['ERROR']} could not run, {t['PASS']} passed. "
           f"{s['distribution']['healthy']} items are healthy (85+), {s['distribution']['attention']} need attention, "
           f"{s['distribution']['critical']} are critical (under 50)."]

    def block(title, rows, fmt):
        if rows:
            out.extend(["", f"#### {title}"] + [fmt(p) for p in rows])

    block("Fix first (failures)", s["fix_first"], lambda p: f"- **{p['check']}**: {p['fails']} failing"
          + (f", {p['warns']} warning" if p["warns"] else "") + f" ({p['items']} items). {p['why']}")
    block("Schedule next (warnings)", s["next_up"], lambda p: f"- **{p['check']}**: {p['warns']} items. {p['why']}")
    block("Could not be checked", s["could_not"], lambda p: f"- **{p['check']}**: {p['errors']} items, usually a permission or API limit. Run these again.")
    block("Accounts needing most attention", s["accounts_top"],
          lambda a: f"- **{a['account']}** ({a['scope']}): {a['FAIL']} fail, {a['WARN']} warn across {a['entities']} items")
    block("Lowest-scoring items", s["worst_items"],
          lambda i: f"- **{i['entity']}** ({i['scope']}, {i['account']}): {i['score']}/100, {i['FAIL']} fail, {i['WARN']} warn")
    out.extend(["", "*Scope and limits: the audit is read-only, uses the live published GTM version and recent GA4 data, and cannot read "
                "GA4 internal traffic filters. The How to fix tab has the steps for each problem.*"])
    return "\n".join(out)


# ------------------------------------------------------------------ detailed summary (everything explained)
SCORE_RULE = "Each item starts at 100. Every failed check takes off 20 points and every warning or check that could not run takes off 5, but warnings alone never take off more than 40, so only failures can make an item critical."
LIMITS = ("The audit is read-only. It reads the live published Tag Manager version and recent GA4 data, so a draft that is not published, "
          "traffic that has not happened yet and GA4 internal-traffic filters are outside what it can see. A page audit shows one visit with "
          "one browser, so different consent choices, devices or logged-in states can behave differently.")
STATUS_TEXT = {"FAIL": "Broken or missing. Fix these first.", "WARN": "A risk or a best-practice gap. Schedule these.",
               "ERROR": "The check could not run, usually a permission or API limit.", "PASS": "Working as expected.", "INFO": "For your information."}


def _examples(rows, n=10, width=320):
    out = []
    for r in rows[:n]:
        d = " ".join(str(r.get("detail", "")).split())
        out.append(dict(entity=r.get("entity") or r.get("entity_id") or "", account=r.get("account", ""), detail=d[:width] + ("..." if len(d) > width else "")))
    return out, max(0, len(rows) - n)


def detailed_summary(findings, title="Audit"):
    """A long-form explanation of a whole audit: what was checked, how healthy each item is, every problem with why it matters,
    what was found and how to fix it, what passed, and what could not be checked."""
    from . import knowledge
    items = summarize(findings)
    if not items:
        return dict(empty=True)
    tot = collections.Counter(r["status"] for r in findings)
    es = executive_summary(findings)
    scopes = collections.Counter(i["scope"] for i in items)
    by_chk = collections.defaultdict(list)
    for r in findings:
        by_chk[r["check"]].append(r)
    problems, passing, notes, blocked = [], [], [], []
    for chk, rows in by_chk.items():
        c = collections.Counter(r["status"] for r in rows)
        g = knowledge.guide(chk) or {}
        bad = sorted([r for r in rows if r["status"] in ("FAIL", "WARN", "ERROR")], key=lambda r: (ORDER.index(r["status"]), r["entity"]))
        worst = "FAIL" if c["FAIL"] else "WARN" if c["WARN"] else "ERROR" if c["ERROR"] else ""
        if worst == "ERROR":
            blocked.append(dict(check=chk, items=c["ERROR"], examples=_examples(bad, 5)[0]))
        elif worst:
            ex, more = _examples(bad)
            problems.append(dict(check=chk, status=worst, fail=c["FAIL"], warn=c["WARN"], error=c["ERROR"], passed=c["PASS"], total=len(rows),
                                 why=g.get("why", ""), fix=g.get("fix", ""), source=g.get("source"), examples=ex, more=more))
        elif c["PASS"]:
            passing.append(dict(check=chk, items=c["PASS"], example=_examples([r for r in rows if r["status"] == "PASS"], 1)[0]))
        else:
            notes.append(dict(check=chk, items=c["INFO"], examples=_examples(rows, 3)[0]))
    problems.sort(key=lambda p: (-(p["fail"] * 1000 + p["warn"] * 10 + p["error"]), p["check"]))
    passing.sort(key=lambda p: (-p["items"], p["check"]))
    return dict(empty=False, title=title, summary=es, totals={k: tot[k] for k in ORDER}, scopes=dict(scopes), items=items, problems=problems,
                passing=passing, notes=notes, blocked=blocked, accounts=by_account(findings))


def _counts(p):
    return ", ".join(f"{p[k.lower()]} {k.lower()}" for k in ("FAIL", "WARN", "ERROR") if p[k.lower()])


def detailed_markdown(d):
    if d.get("empty"):
        return "No findings to explain."
    es, t = d["summary"], d["totals"]
    scope_txt = ", ".join(f"{n} {k}" for k, n in d["scopes"].items())
    o = [f"## {d['title']}: detailed summary", "", "### 1. What was audited",
         f"{len(d['items'])} {'item was' if len(d['items']) == 1 else 'items were'} checked ({scope_txt}) across {es['accounts']} {'account' if es['accounts'] == 1 else 'accounts'}, running {es['checks']} checks in total. "
         f"Of these, {t['PASS']} passed, {t['FAIL']} failed, {t['WARN']} raised a warning, {t['ERROR']} could not run and {t['INFO']} are informational notes.",
         "", f"**Overall verdict: {es['average']}/100 ({es['rating']}).** {es['headline']}", "",
         f"*How scoring works.* {SCORE_RULE} 85 and above is healthy, 70 to 84 is fair, 50 to 69 is poor and under 50 is critical.", "",
         "### 2. Health of every item", "", "| Item | Type | Account | Score | Fail | Warn | Error |", "|---|---|---|---|---|---|---|"]
    for i in d["items"][:60]:
        o.append(f"| {str(i['entity']).replace('|', '/')} | {i['scope']} | {str(i['account']).replace('|', '/')} | {i['score']} ({rating(i['score'])}) | {i['FAIL']} | {i['WARN']} | {i['ERROR']} |")
    if len(d["items"]) > 60:
        o.append(f"| ...and {len(d['items']) - 60} more | | | | | | |")
    o += ["", "### 3. Every problem, explained"]
    if not d["problems"]:
        o += ["", "No failures or warnings were found."]
    for n, p in enumerate(d["problems"], 1):
        o += ["", f"#### 3.{n} {p['check']} ({p['status']})", f"**Result:** {_counts(p)} out of {p['total']} checked. {STATUS_TEXT[p['status']]}"]
        if p["why"]:
            o += ["", f"**What it is and why it matters.** {p['why']}"]
        o += ["", "**What was found.**"]
        o += [f"- {x['entity']}" + (f" ({x['account']})" if x["account"] else "") + (f": {x['detail']}" if x["detail"] else "") for x in p["examples"]]
        if p["more"]:
            o.append(f"- ...and {p['more']} more (see the findings table or CSV).")
        if p["fix"]:
            o += ["", f"**How to fix it.** {p['fix']}"]
        if p["source"]:
            o += ["", f"**Read more:** [{p['source'][0]}]({p['source'][1]})"]
    o += ["", "### 4. What is working", ""]
    o += ([f"- **{p['check']}**: passed on {p['items']} item(s)" + (f". Example: {p['example'][0]['detail']}" if p["example"] and p["example"][0]["detail"] else "")
           for p in d["passing"]] or ["Nothing passed cleanly."])
    if d["notes"]:
        o += ["", "### 5. Notes for information", ""]
        o += [f"- **{p['check']}**: " + "; ".join(x["detail"] for x in p["examples"] if x["detail"])[:400] for p in d["notes"]]
    o += ["", "### 6. What could not be checked", ""]
    if not d["blocked"]:
        o.append("Every check ran.")
    else:
        o += [f"- **{p['check']}**: {p['items']} item(s). Usually a missing permission, an API limit or a timeout. "
              "Sign in with an account that can open the item, then run it again." for p in d["blocked"]]
    o += ["", "### 7. Accounts needing most attention", ""]
    o += [f"- **{a['account']}** ({a['scope']}): {a['FAIL']} fail, {a['WARN']} warn, {a['ERROR']} error across {a['entities']} items" for a in d["accounts"][:10]]
    o += ["", "### 8. Method and limits", "", LIMITS]
    return "\n".join(o)


def detailed_html(d):
    """The detailed summary as an HTML fragment for the HTML report."""
    if d.get("empty"):
        return "<p>No findings to explain.</p>"
    e = html.escape
    es, t = d["summary"], d["totals"]
    h = (f"<h3>1. What was audited</h3><p>{len(d['items'])} items were checked across {es['accounts']} accounts, running {es['checks']} checks: "
         f"{t['PASS']} passed, {t['FAIL']} failed, {t['WARN']} warned, {t['ERROR']} could not run, {t['INFO']} informational.</p>"
         f"<p><b>Overall verdict: {es['average']}/100 ({es['rating']}).</b> {e(es['headline'])}</p><p><i>How scoring works.</i> {e(SCORE_RULE)} "
         "85+ is healthy, 70 to 84 fair, 50 to 69 poor, under 50 critical.</p><h3>2. Health of every item</h3>")
    h += _table([dict(item=i["entity"], type=i["scope"], account=i["account"], score=f"{i['score']} ({rating(i['score'])})", fail=i["FAIL"], warn=i["WARN"],
                      error=i["ERROR"]) for i in d["items"][:60]], ["item", "type", "account", "score", "fail", "warn", "error"])
    h += "<h3>3. Every problem, explained</h3>" if d["problems"] else "<h3>3. Problems</h3><p>No failures or warnings were found.</p>"
    for n, p in enumerate(d["problems"], 1):
        li = "".join(f"<li>{e(x['entity'])}" + (f" ({e(x['account'])})" if x["account"] else "") + (f": {e(x['detail'])}" if x["detail"] else "") + "</li>"
                     for x in p["examples"])
        h += (f"<div class=\"prob\"><h4>3.{n} {e(p['check'])} <small>({p['status']}: {_counts(p)} of {p['total']})</small></h4>"
              f"<p><b>Result.</b> {e(STATUS_TEXT[p['status']])}</p>" + (f"<p><b>What it is and why it matters.</b> {e(p['why'])}</p>" if p["why"] else "")
              + f"<p><b>What was found.</b></p><ul>{li}" + (f"<li>...and {p['more']} more</li>" if p["more"] else "") + "</ul>"
              + (f"<p><b>How to fix it.</b> {e(p['fix'])}</p>" if p["fix"] else "")
              + (f'<p><b>Read more:</b> <a href="{e(p["source"][1])}">{e(p["source"][0])}</a></p>' if p["source"] else "") + "</div>")
    h += "<h3>4. What is working</h3><ul>" + "".join(f"<li><b>{e(p['check'])}</b>: passed on {p['items']} item(s)</li>" for p in d["passing"]) + "</ul>"
    if d["blocked"]:
        h += ("<h3>5. What could not be checked</h3><ul>"
              + "".join(f"<li><b>{e(p['check'])}</b>: {p['items']} item(s), usually a permission or API limit. Run again.</li>" for p in d["blocked"]) + "</ul>")
    h += f"<h3>6. Method and limits</h3><p>{e(LIMITS)}</p>"
    return h


def to_csv(rows, cols=None):
    buf = io.StringIO()
    w = csv.DictWriter(buf, cols or list(rows[0].keys()) if rows else [], extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(findings, inventory):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()

    def sheet(title, rows, cols, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        ws.append(cols)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append([r.get(c, "") for c in cols])
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for i, c in enumerate(cols, 1):
            width = max([len(str(c))] + [len(str(r.get(c, ""))) for r in rows[:300]])
            ws.column_dimensions[get_column_letter(i)].width = min(width + 2, 70)
        if "status" in cols:
            col = cols.index("status") + 1
            for row in ws.iter_rows(min_row=2, min_col=col, max_col=col):
                v = row[0].value
                if v in COLORS:
                    row[0].fill = PatternFill("solid", fgColor=COLORS[v][1:])
        return ws

    es = executive_summary(findings)
    rows = []
    if not es.get("empty"):
        rows = [dict(section="Overview", item=f"Health {es['average']}/100 ({es['rating']})", detail=es["headline"])]
        for sec, key in (("Fix first", "fix_first"), ("Schedule next", "next_up"), ("Could not check", "could_not")):
            rows += [dict(section=sec, item=p["check"], detail=f"{p['fails']} fail, {p['warns']} warn, {p['errors']} error ({p['items']} items). {p['why']}")
                     for p in es[key]]
        rows += [dict(section="Account", item=a["account"], detail=f"{a['FAIL']} fail, {a['WARN']} warn, {a['entities']} items") for a in es["accounts_top"]]
    sheet("Executive summary", rows, ["section", "item", "detail"], True)
    sheet("Items by health", summarize(findings), ["scope", "account", "entity", "entity_id", "score", "FAIL", "WARN", "ERROR", "PASS", "INFO"])
    sheet("By account", by_account(findings), ["scope", "account", "entities", "FAIL", "WARN", "ERROR"])
    sheet("By check", by_check(findings), ["scope", "check"] + ORDER)
    from . import knowledge
    guides = [dict(check=g["check"], fails=g["FAIL"], warns=g["WARN"], errors=g["ERROR"], why=g["why"], fix=g["fix"],
                   source=g["source"][0] if g["source"] else "", link=g["source"][1] if g["source"] else "")
              for g in knowledge.for_findings(findings)]
    sheet("How to fix", guides, ["check", "fails", "warns", "errors", "why", "fix", "source", "link"])
    sheet("Findings", findings, COLS)
    sheet("GA4 IDs", inventory, ["scope", "account", "entity", "entity_id", "ids"])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _table(rows, cols, status_col=None):
    h = "<table><tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in cols) + "</tr>"
    for r in rows:
        h += "<tr>"
        for c in cols:
            v = html.escape(str(r.get(c, "")))
            style = f' style="background:{COLORS[r[c]]}"' if c == status_col and r.get(c) in COLORS else ""
            h += f"<td{style}>{v}</td>"
        h += "</tr>"
    return h + "</table>"


def _summary_html(findings):
    s = executive_summary(findings)
    if s.get("empty"):
        return "<p>No findings to summarise.</p>"
    t = s["totals"]
    h = (f"<p><b>{html.escape(s['headline'])}</b></p><p>Overall health <b>{s['average']}/100 ({s['rating']})</b> across {s['items']} items in "
         f"{s['accounts']} accounts. {t['FAIL']} fail, {t['WARN']} warn, {t['ERROR']} could not run, {t['PASS']} passed. "
         f"{s['distribution']['healthy']} healthy, {s['distribution']['attention']} need attention, {s['distribution']['critical']} critical.</p>")

    def ul(title, rows, fmt):
        return f"<h3>{title}</h3><ul>" + "".join(f"<li>{fmt(r)}</li>" for r in rows) + "</ul>" if rows else ""
    e = html.escape
    h += ul("Fix first (failures)", s["fix_first"], lambda p: f"<b>{e(p['check'])}</b>: {p['fails']} failing ({p['items']} items). {e(p['why'])}")
    h += ul("Schedule next (warnings)", s["next_up"], lambda p: f"<b>{e(p['check'])}</b>: {p['warns']} items. {e(p['why'])}")
    h += ul("Could not be checked", s["could_not"], lambda p: f"<b>{e(p['check'])}</b>: {p['errors']} items")
    h += ul("Accounts needing most attention", s["accounts_top"], lambda a: f"<b>{e(a['account'])}</b> ({e(a['scope'])}): {a['FAIL']} fail, {a['WARN']} warn")
    h += ul("Lowest-scoring items", s["worst_items"], lambda i: f"<b>{e(i['entity'])}</b> ({e(i['account'])}): {i['score']}/100")
    return h


def to_html(findings, meta):
    """Self-contained report. meta: dict(title, user, scope_text)."""
    total = collections.Counter(r["status"] for r in findings)
    ents = {(r["scope"], r["entity_id"] or r["entity"]) for r in findings}
    kpi = "".join(f'<div class="kpi" style="background:{COLORS[k]}"><b>{total[k]}</b><span>{k}</span></div>'
                  for k in ("FAIL", "WARN", "ERROR", "PASS"))
    problems = [r for r in findings if r["status"] in ("FAIL", "ERROR")]
    accounts = collections.defaultdict(list)
    for r in findings:
        if r["status"] in ("FAIL", "WARN", "ERROR"):
            accounts[(r["scope"], r["account"])].append(r)
    detail = ""
    for (scope, acct), rows in sorted(accounts.items(), key=lambda kv: -len(kv[1])):
        rows.sort(key=lambda r: (ORDER.index(r["status"]), r["entity"], r["check"]))
        detail += (f"<details><summary>{html.escape(scope)} · {html.escape(acct)} "
                   f"<small>({len(rows)} issues)</small></summary>"
                   + _table(rows, ["entity", "entity_id", "check", "status", "detail"], "status") + "</details>")
    from . import knowledge
    fixes = ""
    for g in knowledge.for_findings(findings):
        counts = ", ".join(f"{g[k]} {k.lower()}" for k in ("FAIL", "WARN", "ERROR") if g[k])
        src = (f' <a href="{html.escape(g["source"][1])}">{html.escape(g["source"][0])}</a>' if g["source"] else "")
        fixes += (f"<details><summary>{html.escape(g['check'])} <small>({counts})</small></summary>"
                  f"<p><b>Why it matters.</b> {html.escape(g['why'])}</p><p><b>How to fix.</b> {html.escape(g['fix'])}</p>"
                  + (f"<p><b>Source:</b>{src}</p>" if src else "") + "</details>")
    fixes = fixes or "<p>No failures or warnings to explain.</p>"
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(meta.get('title', 'Audit'))}</title>
<style>body{{font:14px system-ui,Segoe UI,Arial;margin:32px auto;max-width:1100px;color:#222;padding:0 16px}}
h1{{margin:0 0 4px}}h2{{margin-top:32px;border-bottom:1px solid #ddd;padding-bottom:4px}}
.kpis{{display:flex;gap:12px;margin:16px 0}}.kpi{{padding:12px 20px;border-radius:8px;min-width:90px}}
.kpi b{{display:block;font-size:26px}}table{{border-collapse:collapse;width:100%;margin:8px 0;font-size:13px}}
th,td{{border:1px solid #ddd;padding:4px 8px;text-align:left;vertical-align:top}}th{{background:#f4f4f4}}
details{{margin:6px 0}}summary{{cursor:pointer;font-weight:600;padding:4px 0}}small{{color:#666;font-weight:400}}
.meta{{color:#666}}.prob{{margin:10px 0;padding-top:6px;border-top:1px solid #eee;break-inside:avoid}}h4{{margin:6px 0}}@media print{{details>*{{display:block!important}}}}</style></head><body>
<h1>{html.escape(meta.get('title', 'GA4 & GTM audit'))}</h1>
<div class="meta">{datetime.date.today():%d %b %Y} · run by {html.escape(meta.get('user', ''))} · {html.escape(meta.get('scope_text', ''))}</div>
<div class="kpis">{kpi}</div><p>{len(ents)} properties and containers audited, {len(findings)} checks run.</p>
<h2>Executive summary</h2>{_summary_html(findings)}
<h2>Detailed summary</h2>{detailed_html(detailed_summary(findings, meta.get('title', 'Audit')))}
<h2>Results by check</h2>{_table(by_check(findings), ['scope', 'check'] + ORDER)}
<h2>Results by account</h2>{_table(by_account(findings), ['scope', 'account', 'entities', 'FAIL', 'WARN', 'ERROR'])}
<h2>Lowest health scores</h2>{_table(summarize(findings)[:25], ['scope', 'account', 'entity', 'entity_id', 'score', 'FAIL', 'WARN', 'ERROR'])}
<h2>Failures</h2>{_table(problems, ['scope', 'account', 'entity', 'check', 'status', 'detail'], 'status') if problems else '<p>None.</p>'}
<h2>How to fix</h2>{fixes}
<h2>All warnings and failures by account</h2>{detail}
<p class="meta">Score = 100 minus 20 per fail, 5 per warn or error. Read-only audit of live GTM versions and the last
{meta.get('days', 30)} days of GA4 data. GA4 internal traffic filters cannot be read through Google's API.</p>
<script>function oa(){{document.querySelectorAll('details').forEach(function(d){{d.open=true}})}}window.addEventListener('beforeprint',oa);</script></body></html>""".encode("utf-8")
