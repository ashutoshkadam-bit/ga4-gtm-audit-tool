"""Reads what is inside a Google Tag Manager container, from two sources, into one common shape.

published script   Anyone can download a container's public script (googletagmanager.com/gtm.js?id=GTM-XXXX). It lists the container's tags,
                   variables and trigger conditions by type, but not their names. No sign-in needed.
GTM API            For containers in an account the signed-in person can open, the live version has names, built-in (system defined) variables,
                   triggers, folders and custom templates.

Common shape (see `empty`): id, source, version, name, tags, variables, system_variables, triggers, folders, templates, ids, events,
datalayer_vars, notes.
"""
import json
import re

from . import site

# tag function names in the published script, and the type names in the GTM API
TAG_TYPES = {
    "ua": "Universal Analytics (retired)", "gaawc": "GA4 Configuration", "gaawe": "GA4 Event", "googtag": "Google tag",
    "html": "Custom HTML", "img": "Custom Image", "awct": "Google Ads Conversion Tracking", "sp": "Google Ads Remarketing",
    "flc": "Floodlight Counter", "fls": "Floodlight Sales", "baut": "Microsoft Advertising UET", "bzi": "LinkedIn Insight",
    "cl": "Click listener", "fsl": "Form submit listener", "hl": "History listener", "lcl": "Link click listener",
    "sdl": "Scroll depth listener", "tl": "Timer listener", "ytl": "YouTube video listener", "evl": "Element visibility listener",
    "zone": "Zone", "gclidw": "Conversion Linker", "awcc": "Google Ads Calls from Website", "cegg": "Crazy Egg", "hjtc": "Hotjar",
    "ytl_": "YouTube listener", "uspa": "Google Ads user-provided data", "ga4_event": "GA4 Event", "sdl_": "Scroll depth",
    "pntr": "Pinterest tag", "ldp": "LinkedIn", "gcs": "Consent settings", "cvt": "Custom template tag", "dc": "Floodlight",
    "opt": "Google Optimize (retired)", "lcl_": "Link click", "mpm": "Mixpanel", "fbq": "Meta pixel",
}
VAR_TYPES = {
    "e": "Event", "v": "Data Layer Variable", "c": "Constant", "u": "URL", "f": "Referrer", "k": "1st-Party Cookie", "j": "JavaScript Variable",
    "jsm": "Custom JavaScript", "smm": "Lookup Table", "remm": "RegEx Table", "gas": "Google Analytics Settings (retired)",
    "aev": "Auto-Event Variable", "d": "DOM Element", "r": "Random Number", "cid": "Container ID", "ctv": "Container Version",
    "dbg": "Debug Mode", "vis": "Element Visibility", "hid": "HTML ID", "uv": "Undefined Value", "ev": "Environment Name",
    "t": "Timestamp", "gtes": "Google tag settings", "c_": "Constant", "ed": "Event settings", "tl": "Timer", "cvt": "Custom template variable",
    "ctp": "Cookie parameter", "ytl": "YouTube", "jsv": "JavaScript",
}
# variable kinds that only exist as GTM's built-in (system defined) variables
SYSTEM_KINDS = {"e", "r", "cid", "ctv", "dbg", "aev", "hid", "ev"}
LIKELY_SYSTEM = {"u", "f"}  # Page URL, Page Hostname, Page Path, Referrer can be built in or user made
API_BUILTIN = {
    "pageUrl": "Page URL", "pageHostname": "Page Hostname", "pagePath": "Page Path", "referrer": "Referrer", "event": "Event",
    "clickElement": "Click Element", "clickClasses": "Click Classes", "clickId": "Click ID", "clickTarget": "Click Target", "clickUrl": "Click URL",
    "clickText": "Click Text", "firstPartyServingUrl": "First Party Serving URL", "formElement": "Form Element", "formClasses": "Form Classes",
    "formId": "Form ID", "formTarget": "Form Target", "formUrl": "Form URL", "formText": "Form Text", "errorMessage": "Error Message",
    "errorUrl": "Error URL", "errorLine": "Error Line", "newHistoryUrl": "New History Fragment", "oldHistoryUrl": "Old History Fragment",
    "newHistoryFragment": "New History Fragment", "oldHistoryFragment": "Old History Fragment", "newHistoryState": "New History State",
    "oldHistoryState": "Old History State", "historySource": "History Source", "containerVersion": "Container Version",
    "debugMode": "Debug Mode", "randomNumber": "Random Number", "containerId": "Container ID", "environmentName": "Environment Name",
    "scrollDepthThreshold": "Scroll Depth Threshold", "scrollDepthUnits": "Scroll Depth Units", "scrollDepthDirection": "Scroll Direction",
    "videoProvider": "Video Provider", "videoUrl": "Video URL", "videoTitle": "Video Title", "videoDuration": "Video Duration",
    "videoPercent": "Video Percent", "videoVisible": "Video Visible", "videoStatus": "Video Status", "videoCurrentTime": "Video Current Time",
    "elementVisibilityRatio": "Percent Visible", "elementVisibilityTime": "On-Screen Duration", "elementVisibilityFirstTime": "First Time Visible",
    "elementVisibilityRecentTime": "Recently Visible", "elementVisibilityElement": "Visible Element", "elementVisibilityId": "Visible ID",
    "elementVisibilityClasses": "Visible Classes", "elementVisibilityText": "Visible Text", "elementVisibilityUrl": "Visible URL",
    "elementVisibilityTarget": "Visible Target", "triggerId": "Trigger ID", "scrollDepth": "Scroll Depth",
}
ID_RES = dict(ga4=re.compile(r"\bG-[A-Z0-9]{8,12}\b"), aw=re.compile(r"\bAW-\d{6,12}\b"), ua=re.compile(r"\bUA-\d{4,10}-\d{1,4}\b"),
              fbq=re.compile(r"fbq\(\s*['\"]init['\"]\s*,\s*['\"](\d{8,20})['\"]"), dc=re.compile(r"\bDC-\d{5,12}\b"))


def empty(cid="", source=""):
    return dict(id=cid, source=source, version="", name="", usage="", tags=[], variables=[], system_variables=[], triggers=[], folders=[], templates=[],
                ids={k: [] for k in ID_RES}, events=[], datalayer_vars=[], notes=[], counts={})


def _label(table, key):
    key = key.lstrip("_")
    if key.startswith("cvt"):
        return "Custom template"
    return table.get(key) or key.replace("_", " ").title()


def _balanced(text, start):
    """The JSON object that starts at text[start] == '{', or '' if it does not close properly (string aware)."""
    depth, i, n, in_str, esc = 0, start, len(text), False, False
    while i < n:
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return ""


def _vtp(d, *names):
    for n in names:
        v = d.get("vtp_" + n)
        if v not in (None, ""):
            return v
    return None


def parse_published(js, cid=""):
    """Container contents from the text of googletagmanager.com/gtm.js. Never raises; `notes` explains anything that could not be read."""
    out = empty(cid, "published script")
    m = re.search(r'"resource"\s*:\s*\{', js or "")
    res = None
    if m:
        blob = _balanced(js, m.end() - 1)
        try:
            res = json.loads(blob) if blob else None
        except ValueError:
            res = None
    for kind, rx in ID_RES.items():
        out["ids"][kind] = sorted(set(rx.findall(js or "")))
    if res is None:
        out["notes"].append("The container script could not be read in detail. Only the IDs inside it are listed.")
        return out
    out["version"] = str(res.get("version", ""))
    macros, tags, preds, rules = res.get("macros") or [], res.get("tags") or [], res.get("predicates") or [], res.get("rules") or []
    for i, mc in enumerate(macros):
        fn = str(mc.get("function", "")).lstrip("_")
        label = _label(VAR_TYPES, fn)
        detail = ""
        if fn == "v":
            detail = str(_vtp(mc, "name") or "")
            if detail:
                out["datalayer_vars"].append(detail)
        elif fn == "c":
            detail = str(_vtp(mc, "value") or "")[:60]
        elif fn in ("u", "f"):
            detail = str(_vtp(mc, "component") or "")
        elif fn == "k":
            detail = str(_vtp(mc, "name") or "")
        elif fn == "j":
            detail = str(_vtp(mc, "name") or "")
        system = "yes" if (fn in SYSTEM_KINDS or (fn == "v" and detail.startswith("gtm."))) else ("likely" if fn in LIKELY_SYSTEM else "")
        row = dict(index=i, type=fn, label=label, detail=detail, system=system)
        (out["system_variables"] if system == "yes" else out["variables"]).append(row)
    ev_of_macro = {i for i, mc in enumerate(macros) if str(mc.get("function", "")).lstrip("_") == "e"}
    # events each rule reacts to: equals-conditions on the Event variable
    pred_event = {}
    for i, pr in enumerate(preds):
        a0, a1 = pr.get("arg0"), pr.get("arg1")
        if isinstance(a0, list) and len(a0) == 2 and a0[0] == "macro" and a0[1] in ev_of_macro and isinstance(a1, str):
            pred_event[i] = a1
    rule_events = []
    for rule in rules:
        evs, add = set(), set()
        for step in rule:
            if not isinstance(step, list) or not step:
                continue
            if step[0] == "if":
                evs.update(pred_event[p] for p in step[1:] if p in pred_event)
            elif step[0] == "add":
                add.update(step[1:])
        rule_events.append((sorted(evs), sorted(add)))
    tag_events = {}
    for evs, add in rule_events:
        for t in add:
            tag_events.setdefault(t, set()).update(evs)
    events = sorted({e for evs, _ in rule_events for e in evs})
    out["events"] = events
    for i, tg in enumerate(tags):
        fn = str(tg.get("function", "")).lstrip("_")
        detail = _vtp(tg, "measurementIdOverride", "measurementId", "trackingId", "tagId", "conversionId", "eventName") or ""
        if fn == "gaawe":
            detail = f"{_vtp(tg, 'eventName') or '(event name from variable)'}"
        out["tags"].append(dict(index=i, type=fn, label=_label(TAG_TYPES, fn), detail=str(detail)[:80], events=sorted(tag_events.get(i, [])),
                                tag_id=tg.get("tag_id"), setup_only=bool(tg.get("priority"))))
    out["triggers"] = [dict(label="Event: " + e, type="event", detail="") for e in events]
    out["counts"] = dict(tags=len(tags), variables=len(macros), system_variables=len(out["system_variables"]), triggers=len(rules), events=len(events))
    return out


def fetch_published(cid, session=None):
    """Downloads and reads a container's public script. Returns (container_dict, http_status, error)."""
    status, _final, js, err = site.safe_fetch(f"https://www.googletagmanager.com/gtm.js?id={cid}", session)
    if err or status != 200:
        c = empty(cid, "published script")
        c["notes"].append(err or f"Google answered HTTP {status} for this container's public script, so it may be unpublished or not exist.")
        return c, status, err or f"HTTP {status}"
    return parse_published(js, cid), status, ""


def from_api(version, cid="", usage="", builtin=None):
    """The same shape from a GTM API container version (the live version). `builtin` is the list of built-in variable objects, if known."""
    out = empty(cid, "GTM API (your account)")
    out["version"] = str(version.get("containerVersionId", ""))
    out["name"] = version.get("name", "")
    out["usage"] = usage
    trig_name = {t.get("triggerId"): t.get("name", "") for t in version.get("trigger", [])}
    builtin = builtin if builtin is not None else version.get("builtInVariable", [])
    out["system_variables"] = [dict(type=b.get("type", ""), label=API_BUILTIN.get(b.get("type", ""), b.get("name") or b.get("type", "")), detail="",
                                    system="yes") for b in builtin]
    fol = {f.get("folderId"): f.get("name", "") for f in version.get("folder", [])}
    out["folders"] = sorted(fol.values())
    out["templates"] = [t.get("name", "") for t in version.get("customTemplate", [])]
    for v in version.get("variable", []):
        t = v.get("type", "")
        detail = ""
        for p in v.get("parameter", []):
            if p.get("key") in ("dataLayerVersion", "name", "value", "component", "javascript") and p.get("value"):
                detail = str(p["value"])[:80]
                break
        if t == "v" and detail:
            out["datalayer_vars"].append(detail)
        out["variables"].append(dict(name=v.get("name", ""), type=t, label=_label(VAR_TYPES, t) if not t.startswith("cvt") else "Custom template",
                                     detail=detail, system="", folder=fol.get(v.get("parentFolderId", ""), "")))
    for t in version.get("tag", []):
        ty = t.get("type", "")
        detail = ""
        for p in t.get("parameter", []):
            if p.get("key") in ("measurementId", "measurementIdOverride", "tagId", "trackingId", "conversionId", "eventName") and p.get("value"):
                detail = str(p["value"])[:80]
                break
        out["tags"].append(dict(name=t.get("name", ""), type=ty, label=_label(TAG_TYPES, ty), detail=detail, paused=bool(t.get("paused")),
                                triggers=[trig_name.get(i, i) for i in t.get("firingTriggerId", [])],
                                blocking=[trig_name.get(i, i) for i in t.get("blockingTriggerId", [])],
                                consent=t.get("consentSettings", {}).get("consentStatus", "notSet"), folder=fol.get(t.get("parentFolderId", ""), "")))
    for tr in version.get("trigger", []):
        out["triggers"].append(dict(name=tr.get("name", ""), type=tr.get("type", ""), label=tr.get("type", "").replace("_", " ").title(),
                                    detail=""))
    blob = json.dumps(version)
    for kind, rx in ID_RES.items():
        out["ids"][kind] = sorted(set(rx.findall(blob)))
    out["counts"] = dict(tags=len(out["tags"]), variables=len(out["variables"]), system_variables=len(out["system_variables"]),
                         triggers=len(out["triggers"]), templates=len(out["templates"]), folders=len(out["folders"]))
    return out
