"""Reads server-side events straight from the ad platform's own reporting API, so they no longer have to be exported by hand.

A browser can never see an event that a server sends, but the platform has counted it and says whether it came from the browser or from a server.
Meta Graph API, used with the person's own access token (given for this audit only, sent in a header, never saved or logged):
    GET /{pixel_id}/stats?aggregation=event&event_source=WEB_ONLY | SERVER_ONLY      (last 7 days, counts per event)
    GET /dataset_quality?dataset_id=...&fields=web{event_name,event_match_quality,event_coverage,dedupe_key_feedback}
Reference: developers.facebook.com/documentation/ads-commerce/marketing-api/reference/ads-pixel/stats and .../conversions-api/dataset-quality-api
The token needs access to the pixel (a system user token, or one made in Events Manager); quality data needs the "Use events dataset" permission.
The result has the same shape as an uploaded event report, so the rest of the tool treats it the same way.
"""
import collections
import datetime
import re

import requests

from . import evidence, log

GRAPH = "https://graph.facebook.com/v25.0"
TIMEOUT = 25


class PlatformError(Exception):
    """A message that is safe to show: it never contains the token."""


def _clean(text, token):
    return str(text).replace(token, "***") if token else str(text)


def _get(path, token, params, get=requests.get):
    try:
        r = get(GRAPH + path, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise PlatformError(f"Could not reach Meta: {_clean(e.__class__.__name__, token)}.") from None
    try:
        body = r.json()
    except ValueError:
        raise PlatformError(f"Meta answered with something unreadable (HTTP {r.status_code}).") from None
    err = body.get("error") if isinstance(body, dict) else None
    if err:
        msg = _clean(err.get("message", "error"), token)
        hint = {190: " The token is invalid or expired.", 200: " The token has no access to this pixel.", 100: " Check the pixel ID.", 80004: " Meta is rate limiting; try again later."}.get(err.get("code"), "")
        raise PlatformError(f"Meta said: {msg[:160]}.{hint}")
    return body


def _walk_counts(node, out):
    """Collects (value, count) pairs from a stats response, whatever the nesting: [{start_time, data:[{value, count}]}] or flat."""
    if isinstance(node, dict):
        if "value" in node and isinstance(node.get("count"), (int, float)):
            out[str(node["value"])] += node["count"]
        for v in node.values():
            if isinstance(v, (list, dict)):
                _walk_counts(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk_counts(v, out)


def meta_stats(pixel_id, token, days=7, get=requests.get):
    """{"browser": Counter(event -> count), "server": Counter(...)} for the last days (Meta keeps seven)."""
    if not re.fullmatch(r"\d{5,20}", str(pixel_id).strip()):
        raise PlatformError("The pixel or dataset ID should be a number of 5 to 20 digits.")
    end = datetime.datetime.now(datetime.timezone.utc)
    start = end - datetime.timedelta(days=min(7, max(1, days)))
    out = {}
    for label, src in (("browser", "WEB_ONLY"), ("server", "SERVER_ONLY")):
        c = collections.Counter()
        body = _get(f"/{pixel_id.strip()}/stats", token, dict(aggregation="event", event_source=src, start_time=int(start.timestamp()), end_time=int(end.timestamp())), get)
        _walk_counts(body.get("data", []), c)
        out[label] = c
    return out


def meta_quality(dataset_id, token, get=requests.get):
    """Per-event quality rows from the Dataset Quality API: [{event, emq, coverage, dedupe: [(key, browser %, server %)]}]. Empty when the token cannot read it."""
    body = _get("/dataset_quality", token, dict(dataset_id=dataset_id.strip(), fields="web{event_name,event_match_quality,event_coverage,dedupe_key_feedback}"), get)
    rows = []
    for it in body.get("web", []) if isinstance(body, dict) else []:
        emq = ((it.get("event_match_quality") or {}).get("composite_score"))
        cov = ((it.get("event_coverage") or {}).get("percentage"))
        dd = []
        for d in it.get("dedupe_key_feedback") or it.get("dedup_key_feedback") or []:
            def pct(k, d=d):
                return ((d.get(k) or {}).get("percentage"))
            dd.append((d.get("dedupe_key", "?"), pct("browser_events_with_dedupe_key"), pct("server_events_with_dedupe_key")))
        rows.append(dict(event=it.get("event_name", "?"), emq=emq, coverage=cov, dedupe=dd))
    return rows


def meta_report(pixel_id, token, get=requests.get):
    """Everything above as one evidence item shaped like an uploaded platform report. Raises PlatformError with a message that is safe to show."""
    st = meta_stats(pixel_id, token, get=get)
    if not (st["browser"] or st["server"]):
        raise PlatformError("Meta returned no events for this pixel in the last 7 days.")
    lines = ["event,source,count"] + [f"{e},{src},{int(n)}" for src in ("browser", "server") for e, n in st[src].items()]
    res = evidence.analyze_platform_csv(("\n".join(lines) + "\n").encode("utf-8"), f"Meta Graph API (pixel {pixel_id.strip()})")
    res["platform"] = "Meta"
    res["notes"].append("Counts are the last 7 days as reported by Meta, read live with your token.")
    host = res["name"]
    try:
        q = meta_quality(pixel_id, token, get=get)
    except PlatformError as e:
        res["notes"].append(f"Quality data was not read: {e}")
        q = []
    scored = [(r["event"], float(r["emq"])) for r in q if isinstance(r.get("emq"), (int, float))]
    if scored:
        low = sorted((s, e) for e, s in scored if s < 6)
        res["findings"].append(evidence._f("PAGE", host, host, "Meta event match quality", "WARN" if low else "PASS",  # noqa: SLF001
                                           (f"{len(low)} event(s) score below 6 out of 10: " + ", ".join(f"{e} {s:g}" for s, e in low[:6]) + ". Send hashed e-mail and phone, fbp and fbc with each event.") if low
                                           else f"All {len(scored)} events score 6 or higher (lowest {min(s for _e, s in scored):g})."))
    covs = [(r["event"], float(r["coverage"])) for r in q if isinstance(r.get("coverage"), (int, float))]
    if covs:
        weak = [(e, c) for e, c in covs if c < 75]
        res["findings"].append(evidence._f("PAGE", host, host, "Meta deduplication rate", "WARN" if weak else "PASS",  # noqa: SLF001
                                           ("Server coverage of browser events is under 75 percent for: " + ", ".join(f"{e} {c:g}%" for e, c in weak[:6]) + ". Share one event_id between browser and server.") if weak
                                           else f"Server events cover browser events well for all {len(covs)} events (lowest {min(c for _e, c in covs):g}%)."))
    res["quality"] = q
    log.event("meta_api_read", events=len(res["events"]), quality=len(q))
    return res
