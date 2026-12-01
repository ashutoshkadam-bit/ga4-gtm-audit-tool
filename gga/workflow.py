"""The full, structured report for one page: a hierarchy that covers everything the audit can see, from the page down to each tag.

Page
 +- Is everything loading correctly?  (one row per container, gtag.js file, GA4 ID and vendor)
 +- Tag management
 |   +- each Google Tag Manager container: how it loaded, system defined variables, variables, triggers, tags, IDs, declared versus observed
 |   +- each gtag.js file: how it loaded, config commands, the GA4 ID it feeds
 |   +- other tag managers
 +- GA4: each measurement ID, its hits, consent mode, the property it belongs to
 +- Other analytics, advertising and tools
 +- dataLayer: events, gtag commands, variables, full timeline
 +- Network: totals, failures by cause, tracking calls that failed, HTTP errors, redirects, slow requests
 +- Content Security Policy and security headers: the policy, violations, hosts a policy would block
 +- Console and script errors
 +- Cookies, storage and consent
 +- Performance
 +- Findings and fixes

A node is a plain dict: title, status (FAIL, WARN, INFO, PASS), summary, facts [(label, value)], table {cols, rows}, children, key.
"""
import collections
import html
import json
import re
from urllib.parse import urlparse

from . import pageanalysis, techdb

RANK = {"FAIL": 4, "WARN": 3, "ERROR": 3, "INFO": 1, "PASS": 0, "": 0}
TRACK_HOSTS = ["googletagmanager.com", "google-analytics.com", "analytics.google.com", "googleadservices.com", "doubleclick.net", "google.com",
               "facebook.net", "facebook.com", "connect.facebook.net", "clarity.ms", "hotjar.com", "linkedin.com", "snap.licdn.com"]
TOPICS = {  # words in a question -> the section to show first
    "csp": "security", "content security": "security", "security": "security", "header": "security", "network": "network",
    "error": "network", "fail": "network", "404": "network", "blocked": "security", "datalayer": "datalayer", "data layer": "datalayer",
    "gtm": "tags", "container": "tags", "tag manager": "tags", "variable": "tags", "gtag": "tags", "ga4": "ga4", "analytics": "ga4",
    "property": "ga4", "consent": "privacy", "cookie": "privacy", "gdpr": "privacy", "privacy": "privacy", "speed": "performance",
    "performance": "performance", "slow": "performance", "adobe": "vendors", "meta": "vendors", "pixel": "vendors", "facebook": "vendors",
    "console": "console", "javascript": "console", "loading": "health", "loaded": "health", "working": "health",
}


def node(title, status="INFO", summary="", facts=None, table=None, children=None, key=""):
    return dict(title=title, status=status, summary=summary, facts=facts or [], table=table, children=children or [], key=key)


def table(cols, rows, limit=300):
    rows = [[("" if c is None else c) for c in r] for r in rows]
    return dict(cols=cols, rows=rows[:limit], more=max(0, len(rows) - limit))


def rollup(children, base="INFO"):
    """The worst status among children: FAIL, then WARN, then PASS if anything passed, else INFO."""
    st = {c["status"] for c in children if c["status"]}
    if "FAIL" in st:
        return "FAIL"
    if st & {"WARN", "ERROR"}:
        return "WARN"
    if "PASS" in st:
        return "PASS"
    return "INFO" if st else base


def _h(u):
    try:
        return (urlparse(u).hostname or "").lower()
    except ValueError:
        return ""


def _short(u, n=90):
    return u if len(u) <= n else u[:n - 1] + "…"


# ------------------------------------------------------------------------------------------------------------ CSP
def parse_csp(value):
    """A Content-Security-Policy header value as {directive: [sources]}."""
    out = {}
    for part in (value or "").split(";"):
        bits = part.strip().split()
        if bits and bits[0].lower() not in out:
            out[bits[0].lower()] = bits[1:]
    return out


def _source_allows(src, host, page_host):
    s = src.lower()
    if src == "*":
        return True
    if src.lower() == "'self'":
        return host == page_host
    if src.startswith("'") or src.endswith(":"):
        return False
    s = re.sub(r"^[a-z]+://", "", s).split("/")[0].split(":")[0]
    if s.startswith("*."):
        return host == s[2:] or host.endswith(s[1:])
    return host == s


def host_allowed(policy, directive, host, page_host):
    """True/False whether the policy lets `directive` load from host, or None when the policy does not restrict it."""
    fallback = {"script-src-elem": ["script-src", "default-src"], "script-src": ["default-src"], "connect-src": ["default-src"],
                "img-src": ["default-src"], "frame-src": ["child-src", "default-src"]}
    for d in [directive] + fallback.get(directive, []):
        if d in policy:
            srcs = policy[d]
            if "'none'" in srcs:
                return False
            return any(_source_allows(s, host, page_host) for s in srcs)
    return None


def csp_node(cap, an, reqs):
    h = cap.get("doc_headers", {})
    enforced, report_only = h.get("content-security-policy", ""), h.get("content-security-policy-report-only", "")
    page_host = an["page_host"]
    kids = []
    viol = list(cap.get("csp", []))
    for c in cap.get("console", []):
        if "content security policy" in (c.get("text") or "").lower() and c["type"] in ("error", "warning"):
            m = re.search(r"(?:load|connect to|execute|apply|frame)[^']*'([^']+)'", c["text"])
            d = re.search(r"directive[: ]+\"?'?([a-z-]+)", c["text"])
            viol.append(dict(directive=d.group(1) if d else "", blocked=m.group(1) if m else "", source=c.get("url", ""), disposition="enforce",
                             from_console=True))
    csp_failed = [r for r in reqs if (r.get("blocked_reason") or "").lower() == "csp" or "csp" in (r.get("error") or "").lower()]
    for r in csp_failed:
        viol.append(dict(directive="(network)", blocked=r["url"], source="", disposition="enforce", from_network=True))
    seen, grouped = set(), collections.OrderedDict()
    for v in viol:
        key = (v.get("directive", ""), _h(v.get("blocked", "")) or v.get("blocked", "")[:40], v.get("disposition", ""))
        g = grouped.setdefault(key, dict(v, n=0))
        g["n"] += 1
    for key in list(grouped):
        seen.add(key)
    v_rows = [[g.get("directive", ""), _short(g.get("blocked", ""), 70), _short(g.get("source", ""), 60), g.get("disposition", ""), g["n"]]
              for g in grouped.values()]
    if viol:
        blocking = [g for g in grouped.values() if g.get("disposition") != "report"]
        kids.append(node("Violations seen while loading", "WARN" if blocking else "INFO",
                         f"{len(viol)} violation(s) in {len(grouped)} group(s); {len(blocking)} group(s) actually blocked something",
                         table=table(["Directive", "Blocked", "Source", "Mode", "Times"], v_rows), key="csp_violations"))
    else:
        kids.append(node("Violations seen while loading", "PASS", "No Content Security Policy violation was reported during this visit",
                         key="csp_violations"))
    policy = parse_csp(enforced)
    ro_policy = parse_csp(report_only)
    if enforced:
        rows = [[d, " ".join(s)[:140]] for d, s in policy.items()]
        kids.append(node("Enforced policy", "INFO", f"{len(policy)} directives", table=table(["Directive", "Sources"], rows), key="csp_policy"))
    if report_only:
        rows = [[d, " ".join(s)[:140]] for d, s in ro_policy.items()]
        kids.append(node("Report-only policy", "INFO", "Violations are reported but nothing is blocked", table=table(["Directive", "Sources"], rows),
                         key="csp_report_only"))
    if not enforced and not report_only:
        kids.append(node("Policy", "INFO", "No Content-Security-Policy header was sent with the page, so nothing can be blocked by one",
                         key="csp_policy"))
    # would the policy block hosts that the page really uses for tracking?
    if policy or ro_policy:
        used = sorted({r["host"] for r in reqs if r.get("host") and any(r["host"] == t or r["host"].endswith("." + t) for t in TRACK_HOSTS)})
        risky = []
        for host in used:
            for label, pol in (("enforced", policy), ("report-only", ro_policy)):
                if not pol:
                    continue
                for d, what in (("script-src", "scripts"), ("connect-src", "data sends")):
                    ok = host_allowed(pol, d, host, page_host)
                    if ok is False and not (d == "script-src" and "'strict-dynamic'" in pol.get("script-src", [])):
                        risky.append([host, what, label, d])
        if risky:
            kids.append(node("Tracking hosts the policy does not allow", "WARN" if any(r[2] == "enforced" for r in risky) else "INFO",
                             f"{len({r[0] for r in risky})} tracking host(s) this page uses are not listed in the policy",
                             table=table(["Host", "For", "Policy", "Directive"], risky), key="csp_gaps"))
    # other security headers
    sec = an["security"]
    kids.append(node("Other security headers", "WARN" if sum(not v for v in sec.values()) >= 3 else "INFO",
                     "; ".join(f"{k}: {'yes' if v else 'missing'}" for k, v in sec.items()), key="sec_headers"))
    st = rollup(kids)
    return node("Content Security Policy and security", st, f"{len(viol)} violation(s); policy {'enforced' if enforced else 'report-only' if report_only else 'not set'}",
                children=kids, key="security")


# ------------------------------------------------------------------------------------------------------------ network
def failure_cause(r):
    """A plain-language cause for a failed request, or '' when it worked."""
    err, why, status = (r.get("error") or ""), (r.get("blocked_reason") or "").lower(), r.get("status") or 0
    if why == "csp" or "csp" in err.lower():
        return "Blocked by Content Security Policy"
    if r.get("cors") or "cors" in why or "cors" in err.lower():
        return "Blocked by CORS"
    if "blockedbyclient" in err.lower():
        return "Refused by this tool (private or internal address)"
    if why in ("mixed-content",):
        return "Blocked as mixed content"
    if why:
        return f"Blocked by the browser ({why})"
    if "ERR_NAME_NOT_RESOLVED" in err:
        return "DNS lookup failed"
    if re.search(r"ERR_(CONNECTION|TIMED_OUT|SSL|CERT|TUNNEL|PROXY|EMPTY|INTERNET|ADDRESS|NETWORK)", err):
        return "Connection, timeout or certificate problem"
    if "ERR_BLOCKED_BY_CLIENT" in err:
        return "Blocked by an extension or content blocker"
    if "ERR_ABORTED" in err:
        return ""  # the page moved on; normal
    if err:
        return "Failed: " + err[:60]
    if status >= 500:
        return "Server error (5xx)"
    if status >= 400 and r.get("type") != "Document":
        return "Client error (4xx)"
    return ""


def is_tracking(r):
    for sig, url_re, _hr, _cr, _hdr in techdb._COMPILED:  # noqa: SLF001
        if url_re and sig["category"] in pageanalysis.TRACKING_CATS | {"Tag manager"} and url_re.search(r["url"]):
            return sig["name"]
    return ""


def network_node(cap, an, reqs):
    nw = an["network"]
    kids = []
    causes = collections.defaultdict(list)
    for r in reqs:
        c = failure_cause(r)
        if c:
            causes[c].append(r)
    fail_kids = []
    for c, rs in sorted(causes.items(), key=lambda kv: -len(kv[1])):
        sev = "WARN" if any(is_tracking(r) for r in rs) or "Content Security" in c or "CORS" in c or "Server error" in c else "INFO"
        fail_kids.append(node(f"{c} ({len(rs)})", sev, "",
                              table=table(["URL", "Type", "Status", "Detail", "Vendor"],
                                          [[_short(r["url"], 100), r.get("type", ""), r.get("status") or "", (r.get("error") or "")[:60], is_tracking(r)] for r in rs]),
                              key="fail_" + re.sub(r"\W+", "_", c.lower())[:24]))
    kids.append(node("Failures by cause", rollup(fail_kids) if fail_kids else "PASS",
                     f"{sum(len(v) for v in causes.values())} failed request(s)" if fail_kids else "No failed requests", children=fail_kids,
                     key="failures"))
    trk = [r for r in reqs if failure_cause(r) and is_tracking(r)]
    kids.append(node("Tracking and tag requests that failed", "FAIL" if trk else "PASS",
                     f"{len(trk)} analytics, advertising or tag-manager request(s) did not complete" if trk else "Every analytics, advertising and tag request completed",
                     table=table(["Vendor", "URL", "Cause"], [[is_tracking(r), _short(r["url"], 100), failure_cause(r)] for r in trk]) if trk else None,
                     key="tracking_failures"))
    sends = [r for r in reqs if r.get("status") and pageanalysis.GA4_RE.search(r["url"]) and r["status"] not in (200, 204)]
    if sends:
        kids.append(node("GA4 collection calls with an unexpected answer", "WARN", f"{len(sends)} call(s) did not answer 200 or 204",
                         table=table(["URL", "Status"], [[_short(r["url"], 100), r["status"]] for r in sends]), key="ga4_status"))
    redirects = [r for r in reqs if 300 <= (r.get("status") or 0) < 400]
    kids.append(node("Redirects", "INFO", f"{len(redirects)} redirect response(s)",
                     table=table(["From", "Status", "To"], [[_short(r["url"], 80), r["status"], _short(r.get("resp_headers", {}).get("location", ""), 80)]
                                                             for r in redirects[:100]]) if redirects else None, key="redirects"))
    slow = sorted((r for r in reqs if r.get("end_ms") and r.get("start_ms") is not None), key=lambda r: -(r["end_ms"] - r["start_ms"]))[:10]
    kids.append(node("Slowest requests", "INFO", "Top 10 by time from start to finish",
                     table=table(["URL", "Type", "Took (ms)", "Size (KB)"], [[_short(r["url"], 90), r.get("type", ""), round(r["end_ms"] - r["start_ms"]),
                                                                           round((r.get("encoded_size") or 0) / 1024)] for r in slow]), key="slow"))
    kids.append(node("By resource type", "INFO", "",
                     table=table(["Type", "Requests", "KB"], [[k, v[0], round(v[1] / 1024)] for k, v in sorted(nw["by_type"].items(), key=lambda kv: -kv[1][0])]),
                     key="by_type"))
    kids.append(node("By domain (top 25)", "INFO", f"{len(nw['third_party_hosts'])} third-party host(s)",
                     table=table(["Host", "Requests", "KB", "Third party"], [[d, n, round(b / 1024), "yes" if d in nw["third_party_hosts"] else ""]
                                                                           for d, n, b in nw["by_domain"][:25]]), key="by_domain"))
    st = rollup([k for k in kids if k["key"] in ("failures", "tracking_failures", "ga4_status")])
    return node("Network", st, f"{nw['total_requests']} requests, {nw['total_bytes'] / 1e6:.2f} MB, protocols "
                + (", ".join(f"{k}: {v}" for k, v in nw['protocols'].items()) or "n/a"), children=kids, key="network")


# ------------------------------------------------------------------------------------------------------------ dataLayer
def _dl_kind(v):
    if isinstance(v, dict):
        if v.get("event"):
            return "event", str(v["event"])
        return "data", ", ".join(list(v)[:5])
    if isinstance(v, list) and v and isinstance(v[0], str):
        return "gtag " + v[0], " ".join(str(x)[:40] for x in v[1:3])
    return "other", ""


def datalayer_node(cap, an, hits):
    dl = cap.get("datalayer", [])
    kids = []
    if not dl:
        return node("dataLayer", "INFO", "Nothing was pushed to dataLayer during the visit", key="datalayer")
    events = collections.OrderedDict()
    keys = collections.OrderedDict()
    cmds = []
    ecommerce = collections.Counter()
    for e in dl:
        v = e.get("v")
        kind, name = _dl_kind(v)
        if kind == "event":
            g = events.setdefault(name, dict(n=0, first=e.get("t")))
            g["n"] += 1
        if isinstance(v, dict):
            for k, val in v.items():
                if k not in keys:
                    keys[k] = json.dumps(val, default=str)[:80]
            ec = v.get("ecommerce")
            if isinstance(ec, dict) and ec.get("items") is not None:
                ecommerce[str(v.get("event", "(no event)"))] += 1
        if kind.startswith("gtag"):
            cmds.append([round(e.get("t") or 0), kind, json.dumps(v[1:], default=str)[:160]])
    kids.append(node("Events", "INFO", f"{len(events)} distinct event(s)",
                     table=table(["Event", "Times", "First at (ms)"], [[k, g["n"], round(g["first"] or 0)] for k, g in events.items()]), key="dl_events"))
    if cmds:
        kids.append(node("gtag commands (config, set, consent, event)", "INFO", f"{len(cmds)} command(s)", table=table(["At (ms)", "Command", "Arguments"], cmds),
                         key="dl_gtag"))
    if ecommerce:
        kids.append(node("Ecommerce data", "INFO", "Pushes that carry ecommerce.items: " + ", ".join(f"{k} x{v}" for k, v in ecommerce.items()), key="dl_ecom"))
    kids.append(node("Variables seen (keys and an example value)", "INFO", f"{len(keys)} key(s)",
                     table=table(["Key", "Example value"], [[k, v] for k, v in list(keys.items())[:150]]), key="dl_keys"))
    rows = []
    for i, e in enumerate(dl[:500], 1):
        kind, name = _dl_kind(e.get("v"))
        rows.append([i, round(e.get("t") or 0), "before hook" if e.get("pre") else "", kind, name[:50], json.dumps(e.get("v"), default=str)[:300]])
    kids.append(node("Full timeline (every push, in order)", "INFO", f"{len(dl)} push(es)" + (f", first {len(rows)} shown" if len(dl) > len(rows) else ""),
                     table=table(["#", "At (ms)", "Note", "Kind", "Name", "Content"], rows, limit=500), key="dl_timeline"))
    status = "INFO"
    notes = []
    gtm_t = min((g["t"] for g in hits["gtm"] if g.get("t") is not None), default=None)
    first = cap.get("datalayer_first_ms")
    if gtm_t is not None and first is not None and first > gtm_t + 200:
        status = "WARN"
        notes.append("dataLayer was created after Tag Manager started loading, so early pushes may be missed")
    if "gtm.js" not in events and hits["gtm"]:
        status = "WARN"
        notes.append("the gtm.js event was not seen, so the container may not have started")
    return node("dataLayer", status, f"{len(dl)} push(es), {len(events)} event(s)" + ("; " + "; ".join(notes) if notes else ""), children=kids, key="datalayer")


# ------------------------------------------------------------------------------------------------------------ tag management
def container_children(c):
    c = dict(dict(system_variables=[], variables=[], triggers=[], tags=[], templates=[], folders=[], ids={}, datalayer_vars=[], notes=[], events=[],
                  source="", version="", counts={}), **c)
    kids = []
    if c["notes"]:
        kids.append(node("Notes", "WARN", " ".join(c["notes"]), key="c_notes"))
    sysv = c["system_variables"]
    kids.append(node("System defined (built-in) variables", "INFO",
                     f"{len(sysv)} found" + ("" if c["source"].startswith(("GTM API", "exported file")) else " (read from the published script; built-in variables that are not used by any tag do not appear)"),
                     table=table(["Variable", "Type"], [[v["label"], v.get("type", "")] for v in sysv]) if sysv else None, key="c_sysvars"))
    vs = c["variables"]
    api = c["source"].startswith(("GTM API", "exported file"))
    cols = ["Name", "Type", "Detail", "Folder"] if api else ["Type", "Detail", "Likely system defined"]
    rows = [([v.get("name", ""), v["label"], v.get("detail", ""), v.get("folder", "")] if api else [v["label"], v.get("detail", ""), "yes" if v.get("system") == "likely" else ""])
            for v in vs]
    kids.append(node("Variables", "INFO", f"{len(vs)} user-defined variable(s)", table=table(cols, rows) if rows else None, key="c_vars"))
    trig = c["triggers"]
    tcols = ["Name", "Type"] if api else ["Fires on"]
    trows = [([t.get("name", ""), t["label"]] if api else [t["label"]]) for t in trig]
    kids.append(node("Triggers" if api else "Events the container reacts to", "INFO", f"{len(trig)} item(s)", table=table(tcols, trows) if trows else None, key="c_triggers"))
    tg = c["tags"]
    if api:
        rows = [[t["name"], t["label"], t["detail"], ", ".join(t["triggers"]) or "(none)", "paused" if t["paused"] else "", t["consent"]] for t in tg]
        cols = ["Tag", "Type", "ID or event", "Fires on", "State", "Consent"]
    else:
        rows = [[t["label"], t["detail"], ", ".join(t["events"])] for t in tg]
        cols = ["Type", "ID or event", "Fires on events"]
    paused = sum(1 for t in tg if t.get("paused"))
    kids.append(node("Tags", "WARN" if paused else "INFO", f"{len(tg)} tag(s)" + (f", {paused} paused" if paused else ""), table=table(cols, rows) if rows else None, key="c_tags"))
    if c["templates"]:
        kids.append(node("Custom templates", "INFO", ", ".join(c["templates"])[:300], key="c_templates"))
    if c["folders"]:
        kids.append(node("Folders", "INFO", ", ".join(c["folders"])[:300], key="c_folders"))
    ids = [f"{k.upper()}: {', '.join(v)}" for k, v in c["ids"].items() if v]
    kids.append(node("IDs inside the container", "INFO", "; ".join(ids) or "none found", key="c_ids"))
    if c["datalayer_vars"]:
        kids.append(node("dataLayer keys the container reads", "INFO", ", ".join(sorted(set(c["datalayer_vars"]))[:60]), key="c_dlvars"))
    return kids


def declared_vs_observed(c, hits):
    """Tracking IDs inside a container compared with the calls the page really made."""
    rows = []
    ga4_seen = {e.get("tid") for e in hits["ga4"]}
    for gid in c["ids"].get("ga4", []):
        rows.append(["GA4", gid, "yes" if gid in ga4_seen else "no hit seen"])
    ads_seen = {a["id"] for a in hits["ads"]}
    for gid in c["ids"].get("aw", []):
        rows.append(["Google Ads", gid, "yes" if gid in ads_seen else "no call seen"])
    meta_seen = {m["pixel"] for m in hits["meta"]}
    for gid in c["ids"].get("fbq", []):
        rows.append(["Meta pixel", gid, "yes" if gid in meta_seen else "no call seen"])
    if c["ids"].get("ua"):
        for gid in c["ids"]["ua"]:
            rows.append(["Universal Analytics (retired)", gid, "yes" if hits["ua"] else "no call seen"])
    return rows


def tag_management_node(cap, an, hits, containers, runtime):
    kids = []
    final = cap.get("final_url") or cap.get("url", "")
    html_gtm = set(re.findall(r"\bGTM-[A-Z0-9]{4,8}\b", cap.get("html", "")))
    gtm_ids = sorted({g["id"] for g in hits["gtm"]} | html_gtm | {k for k in containers if k.startswith("GTM-")})
    for gid in gtm_ids:
        reqd = [g for g in hits["gtm"] if g["id"] == gid]
        facts = [("Mentioned in the page HTML", "yes" if gid in html_gtm else "no")]
        status = "PASS"
        summary = ""
        if reqd:
            g = reqd[0]
            dur = round(g["t_end"] - g["t"]) if g.get("t_end") and g.get("t") is not None else None
            facts += [("Script requested", f"yes, at {round(g['t'] or 0)} ms, took {dur if dur is not None else '?'} ms, {round((g.get('size') or 0) / 1024)} KB"),
                      ("HTTP status", g["status"]), ("Loaded by", pageanalysis.loader_of(g["rec"], an["page_reg"], final)),
                      ("Source address", _short(g["url"], 110))]
            m = re.search(r"[?&]l=([^&]+)", g["url"])
            facts.append(("dataLayer name", m.group(1) if m else "dataLayer"))
            if (g["status"] or 0) != 200:
                status, summary = "FAIL", f"the container script answered HTTP {g['status']}"
        else:
            status, summary = ("WARN", "mentioned on the page but its script was never requested (blocked, waiting for consent, or only in code)") if gid in html_gtm else ("INFO", "known container, no request seen")
        if runtime is not None:
            executed = gid in runtime
            facts.append(("Started in the browser (google_tag_manager)", "yes" if executed else "no"))
            if reqd and (reqd[0]["status"] or 0) == 200 and not executed:
                status, summary = "WARN", "the script downloaded but the container did not start (blocked by a policy, an error, or consent)"
        c = containers.get(gid)
        sub = []
        if c:
            sub = container_children(c)
            dv = declared_vs_observed(c, hits)
            if dv:
                miss = [r for r in dv if r[2] != "yes"]
                sub.append(node("Declared in the container versus seen on the wire", "WARN" if miss else "PASS",
                                f"{len(miss)} of {len(dv)} declared ID(s) sent nothing" if miss else "Every declared ID sent data",
                                table=table(["Vendor", "ID", "Observed"], dv), key="c_declared"))
            facts.append(("Container contents read from", c["source"] + (f", version {c['version']}" if c["version"] else "")))
        kids.append(node(f"Google Tag Manager container {gid}", rollup(sub + [node("", status)]) if sub else status, summary or "loaded", facts=facts, children=sub, key=f"gtm_{gid}"))
    # gtag.js
    for g in hits["gtag"]:
        gid = g["id"]
        cmds = [e for e in cap.get("datalayer", []) if isinstance(e.get("v"), list) and len(e["v"]) > 1 and e["v"][0] == "config" and e["v"][1] == gid]
        sent = [e for e in hits["ga4"] if e.get("tid") == gid] if gid.startswith("G-") else []
        facts = [("HTTP status", g["status"]), ("Requested at", f"{round(g['t'] or 0)} ms"),
                 ("Loaded by", pageanalysis.loader_of(g["rec"], an["page_reg"], final)),
                 ("config command seen", f"yes ({len(cmds)})" if cmds else "no (it may come from Tag Manager or not have run)"),
                 ("Hits sent", len(sent) if gid.startswith("G-") else "n/a")]
        status = "FAIL" if (g["status"] or 0) >= 400 else ("WARN" if gid.startswith("G-") and not sent else "PASS")
        kids.append(node(f"gtag.js file for {gid}", status, "loaded and sending data" if status == "PASS" else "check the notes", facts=facts,
                         children=[node("config parameters", "INFO", json.dumps(cmds[0]["v"][2], default=str)[:300], key="gt_cfg")] if cmds and len(cmds[0]["v"]) > 2 else [], key=f"gtag_{gid}"))
    other = [t for t in an["technologies"] if t["category"] == "Tag manager" and t["name"] not in ("Google Tag Manager", "GTM (first-party or server-side loader)", "Google tag (gtag.js)")]
    if other:
        kids.append(node("Other tag managers", "INFO", ", ".join(t["name"] for t in other), key="other_tms"))
    if not kids:
        return node("Tag management", "WARN", "No Google Tag Manager container or gtag.js file was found on this page", key="tags")
    return node("Tag management", rollup(kids), f"{sum(1 for k in kids if k['key'].startswith('gtm_'))} container(s), {len(hits['gtag'])} gtag.js file(s)", children=kids, key="tags")


# ------------------------------------------------------------------------------------------------------------ GA4
def ga4_node(cap, an, hits, containers, ga_map, property_findings):
    ids = {}
    for e in hits["ga4"]:
        ids.setdefault(e.get("tid", ""), dict(src=set()))["src"].add("hits")
    for g in hits["gtag"]:
        if g["id"].startswith("G-"):
            ids.setdefault(g["id"], dict(src=set()))["src"].add("gtag.js")
    for cid, c in containers.items():
        for gid in c["ids"].get("ga4", []):
            ids.setdefault(gid, dict(src=set()))["src"].add(f"container {cid}")
    for gid in set(re.findall(r"\bG-[A-Z0-9]{8,12}\b", cap.get("html", ""))):
        ids.setdefault(gid, dict(src=set()))["src"].add("page HTML")
    ids.pop("", None)
    if not ids:
        return node("GA4", "WARN", "No GA4 measurement ID was found on this page", key="ga4")
    kids = []
    for gid, info in sorted(ids.items()):
        evs = [e for e in hits["ga4"] if e.get("tid") == gid]
        names = collections.Counter(e["en"] for e in evs)
        stats = collections.Counter(str(e.get("status")) for e in evs)
        gcs = sorted({e.get("gcs") for e in evs if e.get("gcs")})
        facts = [("Found in", ", ".join(sorted(info["src"]))), ("Hits sent", len(evs)),
                 ("Events", ", ".join(f"{n} x{c}" for n, c in names.most_common(12)) or "none"),
                 ("Server answers", ", ".join(f"{k}: {v}" for k, v in stats.items()) or "n/a"),
                 ("Consent Mode state (gcs)", ", ".join(gcs) or "not sent")]
        status, summary = "PASS", "receiving data"
        if not evs:
            status, summary = "WARN", "the ID is present but no hit was sent (waiting for consent, blocked, or the tag did not fire)"
        elif any(str(e.get("status")) not in ("200", "204", "None") for e in evs):
            status, summary = "FAIL", "some collection calls were answered with an error"
        elif "page_view" not in names:
            status, summary = "INFO", "hits seen but no page_view"
        sub = []
        prop = ga_map.get(gid) if ga_map else None
        if prop:
            facts.append(("GA4 property", f"{prop['property']} ({prop['account']}, property {prop['id']})"))
            pf = property_findings.get(gid) if property_findings else None
            if pf:
                sub.append(node("Property configuration (from the GA4 Admin API)", rollup([node("", f["status"]) for f in pf]),
                                f"{sum(f['status'] == 'FAIL' for f in pf)} fail, {sum(f['status'] == 'WARN' for f in pf)} warn",
                                table=table(["Check", "Status", "Detail"], [[f["check"], f["status"], f["detail"][:200]] for f in pf]), key="ga_prop"))
        elif ga_map is not None:
            facts.append(("GA4 property", "not in the properties your Google account can open"))
            status = status if status != "PASS" else "INFO"
        kids.append(node(f"GA4 measurement ID {gid}", rollup(sub + [node("", status)]) if sub else status, summary, facts=facts, children=sub, key=f"ga4_{gid}"))
    return node("GA4", rollup(kids), f"{len(ids)} measurement ID(s)", children=kids, key="ga4")


def vendors_node(an):
    by = collections.defaultdict(list)
    for t in an["tags"]:
        if t["category"] not in ("Tag manager",):
            by[t["category"]].append(t)
    cats = []
    for cat, ts in by.items():
        rows = [[t["name"], t["requests"], t["loaded_by"], f"{round((t['first_ms'] or 0))} ms", "yes" if t["before_consent"] else "", round(t["bytes"] / 1024)] for t in ts]
        cats.append(node(cat, "INFO", f"{len(ts)} vendor(s)", table=table(["Vendor", "Requests", "Loaded by", "First seen", "Before consent", "KB"], rows), key="v_" + cat[:8]))
    return node("Other analytics, advertising and tools", "INFO", f"{sum(len(v) for v in by.values())} vendor(s) in {len(by)} categories", children=cats, key="vendors")


# ------------------------------------------------------------------------------------------------------------ console, cookies, performance
def console_node(cap, an):
    errs = [c for c in cap.get("console", []) if c["type"] == "error"] + [dict(type="error", text=e["text"], url="") for e in cap.get("errors", [])]
    warns = [c for c in cap.get("console", []) if c["type"] == "warning"]
    grouped = collections.OrderedDict()
    for c in errs:
        key = re.sub(r"\d+", "N", c["text"])[:120]
        g = grouped.setdefault(key, dict(text=c["text"], n=0, src=c.get("url", "")))
        g["n"] += 1
    kids = [node("Errors", "WARN" if errs else "PASS", f"{len(errs)} error(s) in {len(grouped)} group(s)" if errs else "No console or script errors",
                 table=table(["Message", "Times", "From"], [[g["text"][:200], g["n"], _short(g["src"], 70)] for g in grouped.values()]) if grouped else None, key="con_err"),
            node("Warnings", "INFO", f"{len(warns)} warning(s)", key="con_warn")]
    return node("Console and script errors", rollup(kids), f"{len(errs)} error(s), {len(warns)} warning(s)", children=kids, key="console")


def privacy_node(cap, an):
    ck = an["cookies"]
    rows = [[c["name"], c.get("vendor", ""), c.get("category", ""), "yes" if c["third_party"] else "", "yes" if c.get("secure") else "no", c.get("sameSite", ""), c.get("days", "")]
            for c in ck]
    kids = [node("Cookies set during the visit", "INFO", f"{len(ck)} cookie(s)", table=table(["Name", "Vendor", "Category", "Third party", "Secure", "SameSite", "Days"], rows) if rows else None, key="ck")]
    st = cap.get("storage", {})
    kids.append(node("Local and session storage", "INFO", f"{len(st.get('local', []))} local key(s), {len(st.get('session', []))} session key(s)", key="storage"))
    ci = cap.get("consent", {})
    pre = [t["name"] for t in an["tags"] if t["category"] in pageanalysis.TRACKING_CATS and t["before_consent"]]
    kids.append(node("Tracking before any consent choice", "WARN" if pre else "PASS", ", ".join(pre[:12]) if pre else "No tracking vendor made requests before a choice", key="pre_consent"))
    if ci.get("tested"):
        kids.append(node("Cookie banner test", "INFO", f"clicked {ci.get('clicked') or 'nothing'}; {ci.get('new_requests', 0)} new requests afterwards", key="banner"))
    return node("Cookies, storage and consent", rollup(kids), f"{len(ck)} cookie(s)", children=kids, key="privacy")


def performance_node(cap, an):
    p = cap.get("perf", {})
    facts = [("Server response (TTFB)", f"{round(p.get('ttfb') or 0)} ms"), ("First contentful paint", f"{round(p.get('fcp') or 0)} ms"),
             ("Largest contentful paint", f"{round(p.get('lcp') or 0)} ms"), ("Layout shift", f"{(p.get('cls') or 0):.3f}"),
             ("Long tasks", p.get("longTasks", 0)), ("DOM nodes", p.get("domNodes", ""))]
    bad = (p.get("lcp") or 0) > 4000 or (p.get("ttfb") or 0) > 1800 or (p.get("cls") or 0) > 0.25
    return node("Performance", "WARN" if bad else "INFO", "lab test, one run", facts=facts, key="performance")


# ------------------------------------------------------------------------------------------------------------ load health
def load_health(cap, an, hits, containers, runtime, reqs):
    rows = []
    final = cap.get("final_url") or cap.get("url", "")
    html_gtm = set(re.findall(r"\bGTM-[A-Z0-9]{4,8}\b", cap.get("html", "")))
    for gid in sorted({g["id"] for g in hits["gtm"]} | html_gtm):
        g = next((x for x in hits["gtm"] if x["id"] == gid), None)
        if not g:
            rows.append(["Tag Manager container", gid, "yes", "no", "", "", "WARN", "never requested"])
            continue
        ex = "n/a" if runtime is None else ("yes" if gid in runtime else "no")
        v = "PASS" if (g["status"] or 0) == 200 and ex != "no" else ("FAIL" if (g["status"] or 0) != 200 else "WARN")
        rows.append(["Tag Manager container", gid, "yes" if gid in html_gtm else "no", "yes", g["status"], ex, v,
                     pageanalysis.loader_of(g["rec"], an["page_reg"], final)])
    for g in hits["gtag"]:
        rows.append(["gtag.js file", g["id"], "", "yes", g["status"], "", "PASS" if (g["status"] or 0) < 400 else "FAIL", pageanalysis.loader_of(g["rec"], an["page_reg"], final)])
    for tid in sorted({e.get("tid") for e in hits["ga4"] if e.get("tid")}):
        evs = [e for e in hits["ga4"] if e.get("tid") == tid]
        bad = [e for e in evs if str(e.get("status")) not in ("200", "204", "None")]
        rows.append(["GA4 measurement ID", tid, "", "yes", ",".join(sorted({str(e.get('status')) for e in evs})), f"{len(evs)} hit(s)", "FAIL" if bad else "PASS", ""])
    for t in an["tags"]:
        if t["category"] in ("Tag manager",):
            continue
        fails = [r for r in reqs if failure_cause(r) and is_tracking(r) == t["name"]]
        rows.append([t["category"], t["name"], "", "yes", "", f"{t['requests']} request(s)", "WARN" if fails else "PASS",
                     f"{len(fails)} failed" if fails else t["loaded_by"]])
    if not rows:
        return node("Is everything loading correctly?", "INFO", "No tag manager, analytics or advertising component was detected", key="health")
    bad = sum(r[6] in ("FAIL", "WARN") for r in rows)
    return node("Is everything loading correctly?", "FAIL" if any(r[6] == "FAIL" for r in rows) else ("WARN" if bad else "PASS"),
                f"{len(rows)} component(s) checked, {bad} need attention" if bad else f"All {len(rows)} component(s) load and respond",
                table=table(["Component", "ID or name", "In page HTML", "Requested", "HTTP", "Running / sending", "Verdict", "Notes"], rows), key="health")


# ------------------------------------------------------------------------------------------------------------ the whole tree
def build(cap, an, findings=None, containers=None, ga_map=None, property_findings=None, focus=()):
    """The structured report for one capture. Returns the root node."""
    reqs = cap.get("requests", [])
    hits = an["hits"]
    containers = containers or {}
    runtime = cap.get("gtm_runtime") if "gtm_runtime" in cap else None
    final = cap.get("final_url") or cap.get("url", "")
    page = node("Page and delivery", "FAIL" if cap.get("nav_error") or (cap.get("status") or 0) >= 400 else "PASS",
                f"HTTP {cap.get('status')} in {cap.get('seconds', '?')} s",
                facts=[("Address", final), ("Title", cap.get("title", "")), ("Device", cap.get("device", "")), ("HTTP status", cap.get("status")),
                       ("Captured by", cap.get("source", "")), ("Served over", "https" if final.startswith("https://") else "plain http"),
                       ("Language", cap.get("lang", "")), ("Canonical", (cap.get("links") or {}).get("canonical", ""))] +
                      ([("Page did not load", cap["nav_error"])] if cap.get("nav_error") else []), key="page")
    sections = {
        "health": load_health(cap, an, hits, containers, runtime, reqs),
        "tags": tag_management_node(cap, an, hits, containers, runtime),
        "ga4": ga4_node(cap, an, hits, containers, ga_map, property_findings),
        "vendors": vendors_node(an),
        "datalayer": datalayer_node(cap, an, hits),
        "network": network_node(cap, an, reqs),
        "security": csp_node(cap, an, reqs),
        "console": console_node(cap, an),
        "privacy": privacy_node(cap, an),
        "performance": performance_node(cap, an),
    }
    order = ["health", "tags", "ga4", "vendors", "datalayer", "network", "security", "console", "privacy", "performance"]
    want = [f for f in focus if f in sections]
    order = want + [k for k in order if k not in want]
    kids = [page] + [sections[k] for k in order]
    if findings:
        bad = [f for f in findings if f["status"] in ("FAIL", "WARN", "ERROR")]
        from . import knowledge
        guides = knowledge.for_findings(findings)
        gk = [node(f"{g['check']}", "FAIL" if g["FAIL"] else "WARN", f"{g['FAIL']} fail, {g['WARN']} warn", facts=[("Why it matters", g["why"]), ("How to fix", g["fix"])] +
                   ([("Source", f"{g['source'][0]} {g['source'][1]}")] if g["source"] else []), key="fix") for g in guides]
        kids.append(node("Findings and how to fix them", "FAIL" if any(f["status"] == "FAIL" for f in bad) else ("WARN" if bad else "PASS"),
                         f"{len(bad)} problem(s)", table=table(["Check", "Status", "Detail"], [[f["check"], f["status"], f["detail"][:220]] for f in bad]) if bad else None,
                         children=gk, key="findings"))
    root = node(f"Full audit of {final}", rollup(kids), "", children=kids, key="root")
    c = collections.Counter()
    _count(root, c)
    root["summary"] = f"{c['FAIL']} section(s) failing, {c['WARN']} with warnings, {c['PASS']} passing"
    return root


def _count(n, c):
    for k in n["children"]:
        c[k["status"]] += 1
        _count(k, c)


def build_containers(containers, title="Tag Manager containers", findings=None, extra=None):
    """A report for containers without a page capture (a question about a container ID, or no browser on the server)."""
    kids = []
    for gid, c in containers.items():
        sub = container_children(c)
        st = "WARN" if c["notes"] else "INFO"
        kids.append(node(f"Google Tag Manager container {gid}", rollup(sub + [node("", st)]), f"read from {c['source']}" + (f", version {c['version']}" if c["version"] else ""),
                         children=sub, key=f"gtm_{gid}"))
    root = node(title, rollup(kids), "", children=([node("Tag management", rollup(kids), f"{len(kids)} container(s)", children=kids, key="tags")] if kids else []) + (extra or []), key="root")
    if findings:
        bad = [f for f in findings if f["status"] in ("FAIL", "WARN", "ERROR")]
        root["children"].append(node("Findings", "FAIL" if any(f["status"] == "FAIL" for f in bad) else ("WARN" if bad else "PASS"), f"{len(bad)} problem(s)",
                                     table=table(["Check", "Status", "Detail"], [[f["check"], f["status"], f["detail"][:220]] for f in findings]), key="findings"))
    root["summary"] = f"{len(kids)} container(s)"
    return root


# ------------------------------------------------------------------------------------------------------------ extra findings
BOT_TITLES = ("just a moment", "attention required", "access denied", "are you a robot", "verify you are human", "pardon our interruption",
              "checking your browser", "request blocked", "unusual traffic", "security check", "human verification")


def bot_block(cap):
    """A sentence when the site answered with a bot challenge or block instead of the real page, else an empty string."""
    h = {str(k).lower(): str(v).lower() for k, v in (cap.get("doc_headers") or {}).items()}
    title = (cap.get("title") or "").lower()
    status = cap.get("status") or 0
    vendor = ("Cloudflare" if "cf-mitigated" in h or "cloudflare" in h.get("server", "") else "Akamai" if "akamai" in h.get("server", "") or "x-akamai" in " ".join(h)
              else "DataDome" if "datadome" in " ".join(h) else "Imperva" if "x-iinfo" in h or "incapsula" in " ".join(h) else "PerimeterX" if "px-" in " ".join(h) else "")
    challenged = "cf-mitigated" in h or any(t in title for t in BOT_TITLES) or status in (403, 429)
    if not challenged:
        return ""
    who = f" ({vendor})" if vendor else ""
    return (f"The site answered with {'HTTP ' + str(status) if status else 'a challenge page'}{who}, which usually means its bot protection judged this "
            "visit to be automated. What follows may not match what real visitors get. Allow this audit machine in the site's bot rules, or run the tool "
            "from your own computer with Look like my browser switched on.")


def extra_findings(cap, an, containers=None, runtime_known=True):
    """Findings for the new checks (CSP, failures by cause, container start, dataLayer order), to join the standard page findings."""
    out, host, final = [], an["page_host"], cap.get("final_url") or cap.get("url", "")
    reqs = cap.get("requests", [])

    def A(check, status, detail=""):
        out.append(dict(scope="PAGE", account=host, entity=final, entity_id=host, check=check, status=status, detail=str(detail)[:500]))

    block = bot_block(cap)
    if block:
        A("Bot protection", "WARN", block)
    if cap.get("nav_error") or (cap.get("status") or 0) >= 400 or not reqs:
        return out

    csp = cap.get("csp", [])
    csp_net = [r for r in reqs if (r.get("blocked_reason") or "").lower() == "csp"]
    n = len(csp) + len(csp_net)
    h = cap.get("doc_headers", {})
    A("CSP violations", "WARN" if n else "PASS",
      (f"{n} violation(s); first: {(csp[0].get('directive') if csp else '')} {(csp[0].get('blocked') if csp else csp_net[0]['url'])[:100]}") if n else "none during the visit")
    if h.get("content-security-policy-report-only") and not h.get("content-security-policy"):
        A("CSP mode", "INFO", "only a report-only policy is set, so violations are reported but nothing is blocked")
    causes = collections.Counter()
    trk = []
    for r in reqs:
        c = failure_cause(r)
        if c:
            causes[c] += 1
            if is_tracking(r):
                trk.append(r)
    A("Network failures by cause", "WARN" if any(k for k in causes if "Content Security" in k or "CORS" in k or "Server error" in k) else ("INFO" if causes else "PASS"),
      "; ".join(f"{k}: {v}" for k, v in causes.most_common(6)) or "none")
    A("Tracking requests failing", "FAIL" if trk else "PASS", f"{len(trk)} failed, e.g. {is_tracking(trk[0])} {trk[0]['url'][:80]} ({failure_cause(trk[0])})" if trk else "all completed")
    rt = cap.get("gtm_runtime")
    if rt is not None:
        for g in an["hits"]["gtm"][:6]:
            if (g["status"] or 0) == 200 and g["id"] not in rt:
                A("GTM container started", "WARN", f"{g['id']} downloaded but did not start in the browser")
            elif (g["status"] or 0) == 200:
                A("GTM container started", "PASS", f"{g['id']} is running")
    gtm_t = min((g["t"] for g in an["hits"]["gtm"] if g.get("t") is not None), default=None)
    first = cap.get("datalayer_first_ms")
    if gtm_t is not None and first is not None:
        A("dataLayer created before GTM", "WARN" if first > gtm_t + 200 else "PASS",
          "dataLayer appeared after Tag Manager began loading, so early pushes can be missed" if first > gtm_t + 200 else "dataLayer exists before Tag Manager loads")
    for gid, c in (containers or {}).items():
        declared = {g for g in c["ids"].get("ga4", [])}
        seen = {e.get("tid") for e in an["hits"]["ga4"]}
        miss = sorted(declared - seen)
        if declared:
            A("Container GA4 IDs observed", "WARN" if miss else "PASS", f"{gid}: " + (f"no hit for {', '.join(miss)}" if miss else "every declared GA4 ID sent data"))
    return out


# ------------------------------------------------------------------------------------------------------------ export
ICON = {"FAIL": "✖", "WARN": "▲", "PASS": "✔", "INFO": "•", "ERROR": "▲"}
COLORS = {"FAIL": "#f8d7da", "WARN": "#fff3cd", "PASS": "#d4edda", "INFO": "#e9ecef"}


def to_markdown(n, depth=0):
    pad = "  " * depth
    line = f"{pad}- {ICON.get(n['status'], '•')} **{n['title']}**" + (f": {n['summary']}" if n["summary"] else "")
    out = [line]
    for k, v in n["facts"]:
        out.append(f"{pad}  - {k}: {v}")
    if n["table"] and n["table"]["rows"]:
        t = n["table"]
        out.append(f"{pad}  - " + " | ".join(t["cols"]))
        out += [f"{pad}    - " + " | ".join(str(c) for c in r) for r in t["rows"][:40]]
        if len(t["rows"]) > 40 or t.get("more"):
            out.append(f"{pad}    - ... {len(t['rows']) - 40 + t.get('more', 0)} more")
    for c in n["children"]:
        out += to_markdown(c, depth + 1).split("\n")
    return "\n".join(out)


def to_html(root, meta=None):
    meta = meta or {}

    def tbl(t):
        if not t or not t["rows"]:
            return ""
        h = "<table><tr>" + "".join(f"<th>{html.escape(str(c))}</th>" for c in t["cols"]) + "</tr>"
        for r in t["rows"]:
            h += "<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>"
        return h + "</table>" + (f"<p class=meta>{t['more']} more rows not shown</p>" if t.get("more") else "")

    def render(n, depth=0):
        body = "".join(f"<p class=fact><b>{html.escape(str(k))}</b><span>{html.escape(str(v))}</span></p>" for k, v in n["facts"]) + tbl(n["table"])             + "".join(render(c, depth + 1) for c in n["children"])
        st_ = html.escape(n["status"])
        head = (f'<span class="pill s-{st_}">{st_}</span><b class=t>{html.escape(n["title"])}</b>'
                f'<span class=sm>{html.escape(n["summary"])}</span>')
        if not body:
            return f'<div class="leaf">{head}</div>'
        return f'<details{" open" if depth < 1 else ""}><summary>{head}</summary><div class="in">{body}</div></details>'

    counts = collections.Counter()

    def tally(n):
        counts[n["status"]] += 1
        for c in n["children"]:
            tally(c)

    for c in root["children"]:
        tally(c)
    chips = "".join(f'<span class="chip s-{k}"><i></i>{counts[k]} {k.title()}</span>' for k in ("FAIL", "WARN", "PASS", "INFO") if counts[k])
    css = """
:root{color-scheme:light;--bg:#fafafa;--card:#fff;--tx:#171717;--mu:#71717a;--bd:#ebebeb;--ac:#0070f3;--hd:#f4f4f5}
*{box-sizing:border-box}body{font:14px/1.5 Inter,system-ui,Segoe UI,Arial,sans-serif;margin:0;background:var(--bg);color:var(--tx)}
.wrap{max-width:1240px;margin:0 auto;padding:20px 20px 48px}
h1{font-size:22px;letter-spacing:-.02em;margin:0 0 4px}.meta{color:var(--mu);font-size:13px}
.bar{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(8px);padding:12px 0;display:flex;gap:8px;flex-wrap:wrap;align-items:center;border-bottom:1px solid var(--bd);margin-bottom:12px}
#q{flex:1 1 260px;padding:9px 12px;border:1px solid var(--bd);border-radius:10px;background:var(--card);color:var(--tx);font:inherit}
#q:focus{outline:2px solid var(--ac);outline-offset:1px}
button{padding:8px 12px;border:1px solid var(--bd);border-radius:10px;background:var(--card);color:var(--tx);font:inherit;cursor:pointer}button:hover{border-color:var(--ac);color:var(--ac)}
.chip{display:inline-flex;align-items:center;gap:6px;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:600;border:1px solid var(--bd);background:var(--card)}
.chip i{width:8px;height:8px;border-radius:50%;background:currentColor}
.s-FAIL{--c:#ee0000}.s-WARN{--c:#f5a623}.s-PASS{--c:#0070f3}.s-INFO{--c:#6b7280}.chip{color:var(--c)}
details{margin:6px 0;border:1px solid var(--bd);border-radius:12px;background:var(--card)}
details details{border-radius:10px;background:transparent}
summary{cursor:pointer;padding:9px 12px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap;list-style:none}
summary::-webkit-details-marker{display:none}summary:before{content:"\\203A";color:var(--mu);font-size:16px;transition:transform .15s;width:10px}
details[open]>summary:before{transform:rotate(90deg)}summary:hover{background:var(--hd);border-radius:12px}
.in{padding:2px 12px 10px 22px;border-top:1px solid var(--bd)}.leaf{margin:4px 0;padding:6px 12px;display:flex;gap:10px;align-items:baseline;flex-wrap:wrap;border-radius:10px}.leaf:hover{background:var(--hd)}
.pill{padding:1px 8px;border-radius:999px;font-size:10.5px;font-weight:700;letter-spacing:.04em;color:var(--c);background:color-mix(in srgb,var(--c) 14%,transparent);border:1px solid color-mix(in srgb,var(--c) 35%,transparent)}
.t{font-weight:600}.sm{color:var(--mu);font-size:12.5px}
.fact{margin:2px 0;display:flex;gap:10px}.fact b{min-width:150px;color:var(--mu);font-weight:500}.fact span{word-break:break-word}
table{border-collapse:separate;border-spacing:0;width:100%;margin:8px 0;font-size:12px;border:1px solid var(--bd);border-radius:10px;overflow:hidden}
th,td{padding:5px 8px;text-align:left;vertical-align:top;word-break:break-word;border-bottom:1px solid var(--bd)}th{background:var(--hd);color:var(--mu);font-weight:600}tr:last-child td{border-bottom:0}
"""
    return (f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(root['title'])}</title><style>{css}</style></head><body><div class="wrap">
<h1>{html.escape(root['title'])}</h1><div class="meta">{html.escape(meta.get('when', ''))} · {html.escape(root['summary'])}</div>
<div class="bar"><input id="q" placeholder="Search this report (a host, tag, event, error...)">{chips}<button onclick="ex(true)">Expand all</button><button onclick="ex(false)">Collapse all</button></div>
<div id="tree">{"".join(render(c) for c in root['children'])}</div></div>
<script>function ex(o){{document.querySelectorAll('details').forEach(d=>d.open=o)}}
document.getElementById('q').addEventListener('input',function(){{var q=this.value.toLowerCase();
document.querySelectorAll('#tree details,#tree .leaf').forEach(function(n){{n.style.display=(!q||n.textContent.toLowerCase().indexOf(q)>=0)?'':'none';
if(q&&n.tagName==='DETAILS'&&n.textContent.toLowerCase().indexOf(q)>=0)n.open=true}})}});window.addEventListener('beforeprint',function(){{ex(true)}});</script></body></html>""").encode("utf-8")


def to_rows(n, path=""):
    """Flat outline rows (path, status, title, summary) for CSV and Excel."""
    here = f"{path} > {n['title']}" if path else n["title"]
    rows = [dict(path=here, level=here.count(" > "), status=n["status"], title=n["title"], summary=n["summary"],
                 facts="; ".join(f"{k}: {v}" for k, v in n["facts"]))]
    for c in n["children"]:
        rows += to_rows(c, here)
    return rows
