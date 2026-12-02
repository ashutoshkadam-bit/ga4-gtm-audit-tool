"""Consultant-grade audit report: executive summary, issue register, evidence, fix plan and acceptance tests.

The layout follows a professional analytics audit write-up: key facts, how to read severity, executive summary with direct answers,
scope and limits, measurement architecture, dataLayer versus Tag Manager versus GA4, findings by severity (evidence, why it matters, fix, owner,
effort), roadmap, a separate legal and consent track, and appendices that end in a fix register with "done when" tests.
The document is a list of blocks that render to Markdown and to a self-contained, print-ready HTML page.
"""
import collections
import datetime
import html
import re

from . import knowledge, lenses, report

SEV = {
    "P0": ("P0", "Possible exposure of customer data or a legal risk", "this week"),
    "P1": ("P1", "Distorts reporting, bidding, data collection or release safety", "2 to 6 weeks"),
    "P2": ("P2", "Hygiene, maintainability and performance", "6 to 12 weeks"),
}
EFFORT = "S = under 2 days, M = up to 2 weeks, L = more than 2 weeks"

# check -> (area, owner, effort, done when)
META = {
    "GTM installed": ("Collection", "Tag management", "S", "The Tag Manager snippet is in the head of every template and the container loads with HTTP 200 on 20 sampled pages."),
    "GTM container loads": ("Collection", "Web development", "S", "gtm.js for the container returns HTTP 200 and is not blocked by CSP or a firewall, on desktop and mobile."),
    "GTM noscript snippet": ("Collection", "Web development", "S", "The noscript iframe is the first element in the body on every template."),
    "GTM container published": ("Collection", "Tag management", "S", "The live container version matches the approved workspace and a version note is recorded."),
    "GTM container started": ("Collection", "Tag management", "S", "gtm.js start and gtm.load events appear in the dataLayer on every sampled page."),
    "GA4 tag present": ("Collection", "Tag management", "S", "A GA4 configuration or Google tag fires on every sampled page."),
    "GA4 hits observed": ("Collection", "Analytics", "S", "At least one GA4 collect hit with a page_view is seen per page load in the network log."),
    "GA4 duplicate hits": ("Collection", "Tag management", "M", "One page_view per page load in the network log and in DebugView, for 7 days."),
    "GA4 loaded twice": ("Collection", "Tag management", "M", "Only one GA4 loader (gtag.js or Tag Manager) remains per measurement ID."),
    "Many GA4 IDs": ("Collection", "Analytics", "S", "Every measurement ID on the site is documented with an owner and a purpose."),
    "Tags outside the tag manager": ("Collection", "Web development", "M", "No analytics or marketing script is hardcoded in templates. All load from the container."),
    "Multiple GTM containers": ("Collection", "Tag management", "M", "Each remaining container has a documented purpose and no two fire the same tag."),
    "Multiple tag managers": ("Collection", "Tag management", "L", "One tag manager remains and the old one is removed from every template."),
    "Universal Analytics": ("Collection", "Analytics", "S", "No UA-XXXX IDs are present in the page or any container."),
    "Universal Analytics remnants": ("Collection", "Tag management", "S", "No UA tags, triggers or variables remain in the container."),
    "GA4 and Adobe together": ("Collection", "Analytics", "M", "Both products are documented as intended, or one is removed, and reported numbers are reconciled."),
    "Adobe Analytics hits": ("Collection", "Analytics", "S", "Adobe hits are documented as intended."),
    "Meta pixel hits": ("Collection", "Marketing", "S", "The Meta pixel fires only after consent and with the agreed events."),
    "Other tracking IDs": ("Collection", "Analytics", "S", "Every tracking ID seen is listed in the tracking plan."),
    "dataLayer": ("Data layer", "Web development", "M", "The dataLayer exists before the container loads and every agreed event is pushed with the agreed fields."),
    "dataLayer created before GTM": ("Data layer", "Web development", "S", "window.dataLayer is declared in the head before the Tag Manager snippet on every template."),
    "page_view present": ("Data layer", "Tag management", "S", "A page_view event is received for every page load in GA4 DebugView."),
    "Events last 30d": ("Data layer", "Analytics", "S", "The expected events show counts in the last 30 days."),
    "Key events": ("GA4 configuration", "Analytics", "S", "The agreed key events are marked and receive counts in the last 7 days."),
    "Key events firing": ("GA4 configuration", "Analytics", "S", "Every key event has counts in the last 7 days."),
    "Custom dimensions": ("GA4 configuration", "Analytics", "S", "Every parameter used in reports is registered as a custom dimension."),
    "Custom metrics": ("GA4 configuration", "Analytics", "S", "Every numeric parameter used in reports is registered as a custom metric."),
    "Data retention": ("GA4 configuration", "Analytics", "S", "Event data retention is set to 14 months."),
    "Data streams": ("GA4 configuration", "Analytics", "S", "Each property has at least one stream that receives data."),
    "Enhanced measurement": ("GA4 configuration", "Analytics", "S", "Enhanced measurement is on for the events the business uses."),
    "Google Signals": ("GA4 configuration", "Analytics", "S", "The Google signals decision is documented with legal sign-off."),
    "Internal traffic filter": ("GA4 configuration", "Analytics", "S", "Internal traffic rules exist and the filter is Active."),
    "Unassigned traffic": ("GA4 configuration", "Marketing", "M", "Unassigned share of sessions is under 5 percent for 14 days."),
    "BigQuery links": ("GA4 configuration", "Analytics", "M", "A BigQuery link is active and daily export tables appear."),
    "Google Ads links": ("GA4 configuration", "Marketing", "S", "The Google Ads link is present and conversions import."),
    "Attribution settings": ("GA4 configuration", "Analytics", "S", "The attribution model and lookback windows are documented and approved."),
    "Currency vs timezone": ("GA4 configuration", "Analytics", "S", "Currency and time zone match the reporting entity."),
    "Property details": ("GA4 configuration", "Analytics", "S", "Property name, industry and time zone are filled in."),
    "GA4 properties receiving hits": ("GA4 configuration", "Analytics", "S", "Every live site ID maps to a property you own."),
    "GA4 ID in your properties": ("GA4 configuration", "Analytics", "S", "Every measurement ID seen on the site belongs to a property in the audited account."),
    "Container GA4 IDs observed": ("Collection", "Analytics", "S", "IDs in containers match IDs seen in the network log."),
    "GA4 IDs referenced": ("GA4 configuration", "Analytics", "S", "Every referenced ID resolves to a property."),
    "Hardcoded GA4 IDs in tags": ("Tag Manager hygiene", "Tag management", "S", "Measurement IDs live in one constant variable and tags reference it."),
    "Custom HTML tags": ("Tag Manager hygiene", "Tag management", "M", "Each Custom HTML tag is reviewed, documented and replaced by a template where one exists."),
    "Duplicate tags": ("Tag Manager hygiene", "Tag management", "M", "No two tags send the same event to the same destination."),
    "Default/test tag names": ("Tag Manager hygiene", "Tag management", "S", "All tags follow the naming convention."),
    "Paused tags": ("Tag Manager hygiene", "Tag management", "S", "Paused tags are deleted or have a dated reason in notes."),
    "Tags present": ("Tag Manager hygiene", "Tag management", "S", "The published version contains the tags in the tracking plan."),
    "Tags with no firing trigger": ("Tag Manager hygiene", "Tag management", "S", "Every enabled tag has at least one firing trigger."),
    "Unused triggers": ("Tag Manager hygiene", "Tag management", "S", "Unused triggers are removed."),
    "Unused variables": ("Tag Manager hygiene", "Tag management", "S", "Unused variables are removed."),
    "Published version": ("Tag Manager hygiene", "Tag management", "S", "A published version exists and carries a version name and notes."),
    "Container organisation": ("Tag Manager hygiene", "Tag management", "M", "Items are grouped in folders and follow one naming pattern."),
    "Tag consent settings": ("Consent and privacy", "Legal and tag management", "M", "Every tag has consent settings that match its purpose, checked in Tag Assistant."),
    "Consent management": ("Consent and privacy", "Legal and web development", "M", "A consent banner is present and its choice is passed to Tag Manager as consent signals."),
    "Tracking before consent": ("Consent and privacy", "Legal and tag management", "M", "No analytics or marketing request is sent before the visitor accepts, in a clean browser profile."),
    "Cookies before consent": ("Consent and privacy", "Legal and web development", "M", "Only strictly necessary cookies are set before the visitor accepts."),
    "Consent test": ("Consent and privacy", "Legal and tag management", "S", "The accept and reject paths produce the expected requests and cookies."),
    "Third-party cookies": ("Consent and privacy", "Legal and web development", "S", "Every third-party cookie is listed in the cookie policy."),
    "HTTPS": ("Security", "Infrastructure", "S", "The site redirects to HTTPS and the certificate is valid."),
    "Mixed content": ("Security", "Web development", "S", "No http:// resource loads on any https page."),
    "Security headers": ("Security", "Infrastructure", "S", "HSTS, X-Content-Type-Options and a frame policy are present on the document response."),
    "Cookie security": ("Security", "Web development", "S", "Cookies carry Secure and SameSite, and session cookies carry HttpOnly."),
    "CSP mode": ("Security", "Security", "M", "A Content-Security-Policy is enforced and allows the measurement hosts in the tracking plan."),
    "CSP violations": ("Security", "Security", "M", "Zero CSP violations for measurement hosts on 20 sampled pages."),
    "Blocking scripts": ("Performance", "Web development", "M", "Third-party scripts load with async or defer."),
    "Caching": ("Performance", "Infrastructure", "S", "Static assets return long-lived Cache-Control."),
    "Compression": ("Performance", "Infrastructure", "S", "Text assets are served with gzip or brotli."),
    "HTTP protocol": ("Performance", "Infrastructure", "S", "Assets are served over HTTP/2 or HTTP/3."),
    "Large resources": ("Performance", "Web development", "M", "No single resource is over the agreed size budget."),
    "Layout stability": ("Performance", "Web development", "M", "Cumulative layout shift is under 0.1 on sampled pages."),
    "Loading speed": ("Performance", "Web development", "M", "Largest contentful paint is under 2.5 seconds on sampled pages."),
    "Page weight": ("Performance", "Web development", "M", "Total transfer is within the agreed budget."),
    "Redirect chain": ("Performance", "Infrastructure", "S", "The page resolves in at most one redirect."),
    "Third-party requests": ("Performance", "Web development", "M", "Every third-party host is justified in the tracking plan."),
    "Console errors": ("Network health", "Web development", "S", "No JavaScript errors on 20 sampled pages."),
    "Failed requests": ("Network health", "Web development", "S", "No failed requests for measurement hosts."),
    "HTTP errors on resources": ("Network health", "Web development", "S", "No 4xx or 5xx on page resources."),
    "Network failures by cause": ("Network health", "Web development", "S", "Failed requests are explained and removed."),
    "Tracking requests failing": ("Network health", "Web development", "S", "Every tracking request returns a success status."),
    "Page loads": ("Network health", "Web development", "S", "The page loads with HTTP 200."),
    "Bot protection": ("Access", "Infrastructure", "S", "The audit browser reaches the real page, not a challenge page."),
}

_MORE = {
    "Ad tags without consent checks": ("Consent and privacy", "Legal and tag management", "M", "Every ad tag has consent settings and does not fire when ad consent is denied."),
    "Ads signals before consent": ("Consent and privacy", "Legal and tag management", "M", "No ad request is sent before consent, in a clean browser profile."),
    "Consent Mode state": ("Consent and privacy", "Legal and tag management", "S", "Default consent state is set to denied before the container loads and updates on choice."),
    "Consent initialization": ("Consent and privacy", "Legal and tag management", "S", "The consent default tag fires on the Consent Initialization trigger, before any other tag."),
    "dataLayer personal data": ("Consent and privacy", "Legal and web development", "M", "No dataLayer push carries an e-mail, phone number or name."),
    "Autoplay media": ("Performance", "Web development", "S", "No media autoplays with sound, and autoplay video is muted and lazy-loaded."),
    "CSP strength": ("Security", "Security", "M", "The policy has no unsafe-inline or wildcard sources for script-src, or a nonce strategy is in place."),
    "CSP vendor list drift": ("Security", "Security", "S", "Every host in the policy is still used, and every host used is in the policy."),
    "CSP versus loaded hosts": ("Security", "Security", "S", "Every host the page loads is allowed by the policy."),
    "Canonical link": ("Search and content", "Web development", "S", "Each page has one self-referencing canonical link."),
    "Custom JavaScript variables": ("Tag Manager hygiene", "Tag management", "M", "Each custom JavaScript variable is reviewed and documented."),
    "Deprecated headers": ("Security", "Infrastructure", "S", "Deprecated headers are removed from the response."),
    "DOM size": ("Performance", "Web development", "M", "The page has fewer than 1,500 DOM nodes on sampled templates."),
    "Duplicate GA4 configuration": ("Collection", "Tag management", "M", "Each measurement ID has one configuration tag."),
    "Extra page checks": ("Network health", "Web development", "S", "Re-run the extra page checks with no failures."),
    "GA4 ID not in accessible properties": ("GA4 configuration", "Analytics", "S", "Every measurement ID seen belongs to a property in an audited account."),
    "GA4 event naming in tags": ("Data layer", "Tag management", "S", "Event names use lowercase snake_case and follow the tracking plan."),
    "GTM container in your accounts": ("Collection", "Tag management", "S", "Every container on the site is in an account you manage."),
    "HSTS strength": ("Security", "Infrastructure", "S", "HSTS has max-age of at least one year and includeSubDomains."),
    "Heading order": ("Search and content", "Web development", "S", "Headings do not skip levels."),
    "Heading structure": ("Search and content", "Web development", "S", "Each page has exactly one h1 and a logical outline."),
    "IP lookup services": ("Consent and privacy", "Legal and web development", "S", "No third-party IP lookup runs before consent."),
    "Image alt text": ("Search and content", "Web development", "S", "Every meaningful image has alt text."),
    "Image dimensions": ("Performance", "Web development", "S", "Images declare width and height."),
    "Meta description": ("Search and content", "Web development", "S", "Each page has a unique meta description."),
    "Multiple GA4 properties": ("Collection", "Analytics", "S", "The properties are documented and intended."),
    "Open Graph tags": ("Search and content", "Web development", "S", "Open Graph tags are present on shareable pages."),
    "Page language": ("Search and content", "Web development", "S", "The html element has a valid lang attribute."),
    "Pinch-zoom allowed": ("Search and content", "Web development", "S", "The viewport does not block zoom."),
    "Risky Custom HTML": ("Tag Manager hygiene", "Security", "M", "No Custom HTML tag loads unreviewed third-party code or uses document.write."),
    "Server information headers": ("Security", "Infrastructure", "S", "Server and framework version headers are removed."),
    "Structured data": ("Search and content", "Web development", "S", "Structured data validates for the page type."),
    "Title tag": ("Search and content", "Web development", "S", "Each page has a unique title of a sensible length."),
    "Unfiltered click triggers": ("Tag Manager hygiene", "Tag management", "S", "Click triggers have conditions so they do not fire on every click."),
    "Unlabelled links and buttons": ("Search and content", "Web development", "S", "Every link and button has an accessible name."),
    "dataLayer auto-event noise": ("Data layer", "Tag management", "S", "Auto events that no tag uses are not collected."),
    "dataLayer event naming": ("Data layer", "Web development", "S", "Event names follow the tracking plan."),
    "dataLayer page context": ("Data layer", "Web development", "S", "Every page pushes page type and language before the container loads."),
}
META.update(_MORE)
_EV = {
    "page_view in export": ("Data layer", "Tag management", "S", "page_view events appear for every web stream in a new export of the last 7 days."),
    "Non-production hostnames": ("GA4 configuration", "Analytics", "S", "No test or staging hostname appears in a new export of the last 14 days."),
    "Hostnames in export": ("GA4 configuration", "Analytics", "S", "Every hostname in the export is documented as belonging to the property."),
    "Streams in export": ("GA4 configuration", "Analytics", "S", "The export includes the stream name."),
    "Event naming in export": ("Data layer", "Analytics", "M", "All event names are lowercase snake_case in a new export."),
    "Reserved event names": ("Data layer", "Analytics", "S", "No event uses a reserved prefix or exceeds 40 characters."),
    "Event volume limits": ("GA4 configuration", "Analytics", "M", "Distinct events stay under 400."),
    "Key events in export": ("GA4 configuration", "Analytics", "S", "Each business goal has an event marked as a key event."),
    "App stream events": ("App", "Mobile development", "S", "screen_view events appear for the app stream."),
    "Firebase Analytics SDK": ("App", "Mobile development", "M", "App events reach DebugView from a release build."),
    "Google app ID in app": ("App", "Mobile development", "S", "The release build contains a Firebase app ID linked to the app stream."),
    "Analytics SDKs bundled": ("App", "Mobile development", "M", "Every bundled SDK is listed with a purpose and an owner."),
    "Advertising ID permission": ("App", "Mobile development", "S", "The permission matches the SDKs in use and the Play data safety form."),
    "Sensitive permissions": ("App", "Mobile development", "M", "Only permissions the app needs are declared."),
    "App consent library": ("App", "Mobile development", "L", "Analytics start only after the consent choice, verified in DebugView."),
    "App analytics collection flags": ("App", "Mobile development", "S", "Collection flags match the consent design."),
    "Network security config": ("App", "Mobile development", "S", "A network security config blocks clear-text traffic."),
    "GA4 events export": ("GA4 configuration", "Analytics", "S", "The events export is reviewed."),
    "App package": ("App", "Mobile development", "S", "The package is identified."),
}
META.update(_EV)
META.update(lenses.META)
META.update({
    "Test addresses in app": ("App", "Mobile development", "S", "No test or development host appears in the release manifest."),
    "App debuggable": ("App", "Mobile development", "S", "The release manifest is not debuggable."),
    "Clear-text traffic": ("App", "Mobile development", "S", "Clear-text traffic is blocked in the release build."),
    "App backup": ("App", "Mobile development", "S", "allowBackup is false or sensitive files are excluded."),
    "Target SDK": ("App", "Mobile development", "M", "The target level meets the current Google Play requirement."),
    "Exported components": ("App", "Mobile development", "M", "Only components that must be reached by other apps are exported, and each is protected."),
    "Deep links": ("App", "Mobile development", "S", "Every deep link value is validated."),
    "Event name families": ("Data layer", "Analytics", "M", "Variable values moved out of event names into parameters, and distinct events fall under 400."),
    "Runaway events": ("Data layer", "Tag management", "S", "No event averages more than 50 per active user in a new export."),
    "Personal data in event names": ("Consent and privacy", "Legal and web development", "M", "No event name contains an e-mail address or long number in a new export."),
})
AREAS = ["Media", "CLM", "Collection", "Data layer", "GA4 configuration", "Tag Manager hygiene", "Consent and privacy", "Security", "Performance", "Network health", "Search and content", "App", "Access"]
LEGAL = {"Consent and privacy"}
P0_CHECKS = {"HTTPS", "Mixed content", "dataLayer personal data", "Personal data in event names"}
DEFAULT_OWNER = {"Collection": "Tag management", "Data layer": "Web development", "GA4 configuration": "Analytics",
                 "Tag Manager hygiene": "Tag management", "Consent and privacy": "Legal and tag management", "Security": "Security",
                 "Performance": "Web development", "Network health": "Web development", "Search and content": "Web development", "App": "Mobile development", "Access": "Infrastructure", "Media": "Marketing", "CLM": "CLM"}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+(?:@|%40)[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _meta(check):
    return META.get(check) or ("Collection", "Tag management", "S", f"Re-run the audit: '{check}' shows PASS.")


def pii_findings(cap):
    """Looks for e-mail addresses in the URLs of tracking requests. That is possible exposure of customer data."""
    out = []
    for r in (cap or {}).get("requests", []):
        u = r.get("url", "")
        if "?" not in u or not r.get("third_party", True):
            continue
        m = lenses.find_email(u.split("?", 1)[1])
        if m:
            host = r.get("host") or u.split("/")[2]
            out.append(dict(scope="PAGE", account=host, entity=host, entity_id=host, check="Personal data in tracking URLs", status="FAIL",
                            detail=f"An e-mail address appears in a request to {host}: {u.split('?')[0]}?...{m.group(0)[:3]}***"))
    return out[:5]


META["Personal data in tracking URLs"] = ("Consent and privacy", "Legal and web development", "M",
                                           "No tracking request carries an e-mail address, phone number or name, checked on 20 sampled pages and every form.")
knowledge.GUIDES.setdefault("Personal data in tracking URLs", dict(
    why="Sending e-mail addresses or other personal data to analytics or ad platforms can breach their terms and data-protection law, "
        "and the data cannot easily be removed afterwards.",
    fix="Remove the value from the URL or parameter, hash it only where the platform's terms allow, and add a rule in Tag Manager that blocks such parameters.",
    source=("Analytics Help: Best practices to avoid sending PII", knowledge.GA + "6366369")))


PLATFORM_ONLY = re.compile(r"server-side events|events with no server copy|browser and server overlap|deduplication rate|event match quality|Server-side tagging signal|Server-side proof", re.I)


def basis(check, has_platform=False):
    """Where the evidence for a finding comes from: the site itself, or the ad platform's own numbers."""
    if PLATFORM_ONLY.search(check):
        return "Platform data" if has_platform else "Inferred from the site; platform data needed to confirm"
    return "Confirmed from the site"


def filter_for_lens(findings, lens):
    """Findings that matter to one team (media or clm). Any other value keeps everything."""
    keep = lenses.LENS_AREAS.get(lens)
    return [f for f in findings if _meta(f["check"])[0] in keep] if keep else list(findings)


def issues(findings):
    """One issue per check, with severity, area, owner, effort, evidence and ids. Worst first."""
    groups = collections.OrderedDict()
    for r in findings:
        if r["status"] not in ("FAIL", "WARN", "ERROR"):
            continue
        groups.setdefault(r["check"], []).append(r)
    out = []
    for check, rows in groups.items():
        area, owner, effort, done = _meta(check)
        worst = "FAIL" if any(x["status"] == "FAIL" for x in rows) else "WARN" if any(x["status"] == "WARN" for x in rows) else "ERROR"
        legal = area in LEGAL
        sev = "P0" if (worst == "FAIL" and check in P0_CHECKS) or check == "Personal data in tracking URLs" else "P1" if worst == "FAIL" else "P2"
        if check == "Bot protection":
            sev = "P1"
        g = knowledge.guide(check) or {}
        out.append(dict(check=check, area=area, owner=owner, effort=effort, done=done, status=worst, sev=sev, legal=legal, rows=rows,
                        why=g.get("why", "This check found a gap against analytics and tag management practice."), fix=g.get("fix", "See the detail in the evidence and correct it."),
                        source=g.get("source")))
    rank = {"P0": 0, "P1": 1, "P2": 2}
    out.sort(key=lambda i: (rank[i["sev"]], 0 if i["status"] == "FAIL" else 1, i["area"], i["check"]))
    for n, i in enumerate(out, 1):
        i["id"] = f"F{n:02d}"
    return out


def _evidence(rows, n=6):
    seen, ev = set(), []
    for r in rows:
        t = f"{r['entity_id'] or r['entity']}: {r['detail']}" if (r.get("entity_id") or r.get("entity")) else r["detail"]
        t = " ".join(str(t).split())[:360]
        if t not in seen:
            seen.add(t)
            ev.append(t)
    more = len(ev) - n
    return ev[:n] + ([f"and {more} more like these (see the findings CSV)"] if more > 0 else [])


def _area_scores(findings):
    by = collections.defaultdict(collections.Counter)
    for r in findings:
        by[_meta(r["check"])[0]][r["status"]] += 1
    out = []
    for a in AREAS:
        c = by.get(a)
        if not c:
            continue
        score = max(0, 100 - 20 * c["FAIL"] - 5 * (c["WARN"] + c["ERROR"]))
        out.append(dict(area=a, score=score, rating=report.rating(score), FAIL=c["FAIL"], WARN=c["WARN"], PASS=c["PASS"]))
    return out


def _why_area(area, c):
    if c["FAIL"] == 0 and c["WARN"] == 0:
        return f"All {c['PASS']} checks passed."
    return f"{c['FAIL']} failed, {c['WARN']} warnings, {c['PASS']} passed."


def build(findings, meta=None, cap=None, an=None, containers=None, extra=None):
    """Builds the document dict. findings: list of finding dicts. meta: title, url, when, device. cap/an/containers optional."""
    meta = dict(meta or {})
    extra = extra or {}
    ev, apk, sm = extra.get("events"), extra.get("apk"), extra.get("sitemap")
    lens = extra.get("lens", "full")
    secs = extra.get("lens_sections") or []
    order = ["exec", "scope", "arch"] + (["events"] if ev else []) + [f"lens{i}" for i in range(len(secs))] + ["layer", "p0", "p1", "p2"] + (["apk"] if apk else []) + ["roadmap", "legal"]
    num = {k: i + 1 for i, k in enumerate(order)}
    findings = list(findings) + pii_findings(cap) + list(extra.get("lens_findings") or [])
    if lens in lenses.LENS_AREAS:
        keep = lenses.LENS_AREAS[lens]
        findings = [f for f in findings if _meta(f["check"])[0] in keep]
    containers = containers or {}
    iss = issues(findings)
    host = (an or {}).get("page_host") or meta.get("host") or meta.get("title") or "the audited property"
    when = meta.get("when") or datetime.datetime.now().strftime("%d %b %Y %H:%M")
    counts = collections.Counter(r["status"] for r in findings)
    areas = _area_scores(findings)
    score = round(sum(a["score"] for a in areas) / len(areas)) if areas else 0
    overall = report.rating(score)
    B = []
    H = lambda lv, t: B.append(("h", lv, t))
    P = lambda t: B.append(("p", t))
    T = lambda head, rows: B.append(("table", head, rows))
    L = lambda items: B.append(("ul", items))
    reqs = (cap or {}).get("requests", [])
    n_p = {k: sum(1 for i in iss if i["sev"] == k and not i["legal"]) for k in SEV}
    n_legal = sum(1 for i in iss if i["legal"])
    n_cont = len(containers)
    n_tags = sum(len(c.get("tags", [])) for c in containers.values())
    ga_ids = sorted({e.get("tid") for e in ((an or {}).get("hits", {}).get("ga4", [])) if e.get("tid")})
    dl_events = (an or {}).get("datalayer_events", {})

    B.append(("title", f"{host}: {lenses.LENSES.get(lens, 'Full audit').lower() + ' report' if lens != 'full' else 'analytics and tag management audit'}"))
    P(f"Audit of measurement on **{host}**: data layer, Tag Manager, GA4, network, security and consent. Prepared by the GA4 and GTM Audit Tool, read-only.")
    B.append(("kpis", [("Health score", f"{score}", {"Good": "good", "Fair": "warn", "Poor": "warn", "Critical": "bad"}[overall], overall),
                       ("P0", str(n_p["P0"]), "bad" if n_p["P0"] else "good", "this week"), ("P1", str(n_p["P1"]), "bad" if n_p["P1"] else "good", "2 to 6 weeks"),
                       ("P2", str(n_p["P2"]), "warn" if n_p["P2"] else "good", "6 to 12 weeks"), ("Legal", str(n_legal), "warn" if n_legal else "good", "consent track"),
                       ("Checks passed", str(counts["PASS"]), "good", f"of {len(findings)}")]))
    B.append(("toc",))
    T(["Item", "Detail"], [
        ["Report date", when], ["Subject", meta.get("url") or host],
        ["Coverage", meta.get("coverage") or ("One page captured in a real browser" + (f" ({meta.get('device')})" if meta.get("device") else "") if cap else "Account and container configuration")],
        ["Containers read", f"{n_cont} ({n_tags} tags)" if n_cont else "None"],
        ["Tracking requests seen", str(len(reqs)) if cap else "Not captured"],
        ["GA4 measurement IDs seen", ", ".join(ga_ids) if ga_ids else "None observed"],
        ["Overall health", f"{score} out of 100 ({overall}), the average of the area scores"],
        ["Status", "Read-only audit. Nothing was changed in any account."]])
    H(2, "Measures used")
    T(["Measure", "Meaning"], [["Health score", report.SCORE_RULE], ["Rating", "Good 85 and above, Fair 70 to 84, Poor 50 to 69, Critical under 50."],
                               ["Issue count", "One issue per check that failed or warned, with every affected item listed as evidence."]])
    H(2, "How to read severity")
    T(["Level", "Meaning", "Target"], [[k, v[1], v[2]] for k, v in SEV.items()] + [["Legal track", "Consent and privacy items. Handled separately by legal and privacy owners, not ranked against the technical levels.", "Parallel"]])

    # 1 executive summary
    H(2, f"{num['exec']}. Executive summary")
    H(3, "Direct answers")
    dl_txt = (f"Yes. {sum(dl_events.values())} pushes with {len(dl_events)} distinct events were seen: " + ", ".join(f"{k} x{v}" for k, v in sorted(dl_events.items(), key=lambda kv: -kv[1])[:6]) + ".") if dl_events else \
        ("No dataLayer pushes were seen on the captured page." if cap else "Not checked, because no page was captured.")
    cl = [i for i in iss if i["check"] in ("GTM container loads", "GTM container started", "GTM installed", "Tracking requests failing")]
    first = [i for i in iss if not i["legal"]][:3]
    T(["Question", "Answer"], [
        ["Can the numbers be relied on?", (f"Mostly, with gaps. The audit scored {score} out of 100 ({overall}). " if iss else f"Yes on what was checked. Score {score} out of 100 ({overall}). ") +
         f"{n_p['P0']} P0, {n_p['P1']} P1 and {n_p['P2']} P2 issues were found."],
        ["Are events recorded in the dataLayer?", dl_txt],
        ["Do the containers load and fire?", ("No. " + "; ".join(f"{i['check']}" for i in cl) + " reported problems.") if cl else
         ("Yes. " + (f"{n_cont} container(s) were read. " if n_cont else "No container configuration was read, but ") + ("No load failure" if n_cont else "no load failure") + " was seen on the page." if cap else
          (f"{n_cont} container(s) were read. Load behaviour needs a page capture." if n_cont else "Not checked."))],
        ["What should be fixed first?", ("; ".join(f"{i['id']} {i['check']}" for i in first) + ".") if first else "Nothing urgent was found."],
        ["Is consent handled correctly?", f"{n_legal} consent or privacy issue(s) need a decision from legal and privacy owners. See section {num['legal']}." if n_legal else "No consent issue was detected. A consent test still needs a clean browser profile."]])
    H(3, "Priority themes")
    themes = collections.OrderedDict()
    for i in iss:
        themes.setdefault(i["area"], []).append(i)
    th = [f"**{a}**: " + ", ".join(f"{i['check']} ({i['id']})" for i in v[:5]) + (f" and {len(v) - 5} more" if len(v) > 5 else "") for a, v in sorted(themes.items(), key=lambda kv: -len(kv[1]))]
    L(th or ["No issues found. Keep the audit scheduled."])
    H(3, "Scorecard")
    ar = areas
    T(["Area", "Rating", "Why"], [[a["area"], f"{a['rating']} ({a['score']})", _why_area(a["area"], a)] for a in ar] or [["All", overall, "No checks ran."]])
    H(3, "Issue register")
    hp = bool(((extra or {}).get("evidence") or {}).get("platform"))
    T(["ID", "Severity", "Finding", "Basis", "Owner", "Effort"], [[i["id"], "Legal" if i["legal"] else i["sev"], i["check"], basis(i["check"], hp), i["owner"], i["effort"]] for i in iss] or [["-", "-", "No issues", "-", "-", "-"]])
    P(f"Effort: {EFFORT}.")

    # 2 scope
    H(2, f"{num['scope']}. Scope, method and limits")
    rows = []
    if cap:
        rows.append(["Page capture", f"Loaded the page in a real browser and recorded {len(reqs)} network requests, console messages, CSP reports and dataLayer pushes."])
    if containers:
        rows.append(["Containers", f"Read {n_cont} Tag Manager container(s): {n_tags} tags, triggers, variables and the IDs they use."])
    if sm:
        rows.append(["Sitemap", f"Read {sm.get('source') or 'the sitemap'}: {sm.get('total', 0)} pages in {len(sm.get('templates', []))} templates. {len(sm.get('audited', []))} page(s) were audited ({'all pages up to the cap' if sm.get('mode') == 'all' else 'one per template'})."])
    if ev:
        rows.append(["GA4 events export", f"{ev['distinct']} distinct events and {ev['total']:,} rows read from {ev.get('name', 'the file')}."])
    if apk:
        rows.append(["Android app", f"Static review of {apk.get('name', 'the APK')} ({apk.get('size_mb', 0)} MB)."])
    exp = [k for k, c in containers.items() if str(c.get("source", "")).startswith("exported file")]
    if exp:
        rows.append(["Tag Manager exports", f"{len(exp)} exported container file(s) audited offline: {', '.join(exp[:6])}."])
    rows.append(["Rules", f"Applied {len(findings)} checks to the evidence. Each issue links to a source in the appendix."])
    T(["Layer", "What was done"], rows)
    L([report.LIMITS, "One page was captured, so other templates may differ. Run the audit on the home, a list, a detail and a conversion page.",
       "Consent banners were accepted automatically where the audit ran with consent on, so pre-consent behaviour needs a separate test.",
       "Nothing behind a login, and no mobile app, was audited."])

    # 3 architecture
    H(2, f"{num['arch']}. Measurement architecture")
    if containers:
        T(["Container", "Source", "Version", "Tags", "Triggers", "Variables", "IDs"],
          [[c.get("id", k), c.get("source", ""), str(c.get("version", "")), str(len(c.get("tags", []))), str(c.get("counts", {}).get("triggers", len(c.get("triggers", [])))),
            str(c.get("counts", {}).get("variables", len(c.get("variables", [])))), ", ".join(sum((v for v in (c.get("ids") or {}).values()), [])[:6])] for k, c in containers.items()])
        inv = collections.Counter()
        paused = 0
        for c in containers.values():
            for t in c.get("tags", []):
                inv[t.get("label") or t.get("type") or "Tag"] += 1
                paused += 1 if t.get("paused") else 0
        H(3, "Tag inventory by type")
        T(["Tag type", "Count"], [[k, str(v)] for k, v in inv.most_common(20)] + ([["Paused", str(paused)]] if paused else []))
    else:
        P("No container could be read for this audit. Sign in with Google to read the published configuration.")
    if an:
        nw = an.get("network", {})
        H(3, "Third parties seen at runtime")
        hosts = nw.get("third_party_hosts", [])
        P(f"{nw.get('third_party_requests', 0)} of {nw.get('total_requests', 0)} requests went to {len(hosts)} third-party hosts.")
        L(hosts[:25] or ["None."])
        techs = an.get("technologies") or []
        names = [(t.get("name") if isinstance(t, dict) else str(t)) for t in techs]
        if names:
            H(3, "Technology stack")
            L([n for n in names if n][:25])

    # 4 dataLayer vs GTM vs GA4
    if ev:
        H(2, f"{num['events']}. GA4 data profile")
        P(f"From the uploaded events export **{ev.get('name', '')}**: {ev['distinct']} distinct events, {ev['total']:,} event rows.")
        if ev["hosts"]:
            H(3, "Events by hostname")
            T(["Hostname", "Event rows", "Distinct events"], [[h, f"{n:,}", str(d)] for h, n, d in ev["hosts"][:25]])
        if ev["streams"]:
            H(3, "Events by data stream")
            T(["Stream", "Event rows", "Distinct events"], [[h, f"{n:,}", str(d)] for h, n, d in ev["streams"][:15]])
        H(3, "Top events")
        T(["Event", "Rows"], [[e, f"{int(n):,}"] for e, n in ev["events"][:20]])
    lens_titles = []
    for i, (title, blocks) in enumerate(secs):
        lens_titles.append(f"{num[f'lens{i}']}. {title}")
        H(2, lens_titles[-1])
        B.extend(blocks)
    H(2, f"{num['layer']}. How events are recorded: dataLayer, Tag Manager, GA4")
    T(["Route", "What it means", "Seen"], [
        ["dataLayer push", "The site announces an event. Tag Manager reads it.", f"{len(dl_events)} distinct events" if cap else "Not captured"],
        ["Tag Manager tag", "A tag sends the event on to GA4 or an ad platform.", f"{n_tags} tags" if n_cont else "Not read"],
        ["Direct gtag or hardcoded", "A script on the page sends hits without Tag Manager.", "See 'Tags outside the tag manager'" if any(i["check"] == "Tags outside the tag manager" for i in iss) else "None flagged"]])
    declared = sorted({e for c in containers.values() for e in c.get("events", [])})
    if declared and dl_events:
        missing = [e for e in declared if e not in dl_events and not e.startswith("gtm.")][:12]
        P("Events that containers listen for but the captured page did not push: " + (", ".join(missing) if missing else "none") + ". Some only fire after a click or purchase, so confirm them in a recorded journey.")
    H(3, "Target design")
    L(["The site pushes one event per user action with a stable name and fields to the dataLayer.", "Tag Manager is the only place that sends hits to GA4 and ad platforms.",
       "Every event is registered in the tracking plan with its parameters, owner and test."])

    # 5-7 findings by severity
    for sev in ("P0", "P1", "P2"):
        H(2, f"{num[sev.lower()]}. {sev} findings: {SEV[sev][1].lower()}")
        sub = [i for i in iss if i["sev"] == sev and not i["legal"]]
        if not sub:
            P("No findings at this level.")
        for i in sub:
            B.append(("finding", i, _evidence(i["rows"])))
    if apk:
        H(2, f"{num['apk']}. Android app audit")
        P("A static review of the uploaded app package. Nothing was run. Findings for the app appear in the issue register with the area App.")
        T(["Item", "Detail"], [["Package", apk.get("package") or "not found"], ["File", apk.get("name", "")], ["Size", f"{apk.get('size_mb', 0)} MB"],
                               ["Firebase app ID", (apk.get("app_id") or "not found")[:14] + ("..." if apk.get("app_id") else "")],
                               ["SDKs found", ", ".join(apk.get("sdks") or []) or "none"], ["Consent library", ", ".join(apk.get("consent") or []) or "none found"]])
        pm = [p.rsplit(".", 1)[-1] for p in apk.get("permissions") or []]
        P("Permissions declared: " + (", ".join(pm) if pm else "none found") + ".")

    # 8 roadmap
    H(2, f"{num['roadmap']}. Fix plan and roadmap")
    plan = [["Week 1", "P0", ", ".join(i["id"] for i in iss if i["sev"] == "P0" and not i["legal"]) or "None"],
            ["Weeks 2 to 3", "P1 quick wins (effort S)", ", ".join(i["id"] for i in iss if i["sev"] == "P1" and i["effort"] == "S" and not i["legal"]) or "None"],
            ["Weeks 3 to 6", "P1 larger items", ", ".join(i["id"] for i in iss if i["sev"] == "P1" and i["effort"] != "S" and not i["legal"]) or "None"],
            ["Weeks 6 to 12", "P2 hygiene and performance", ", ".join(i["id"] for i in iss if i["sev"] == "P2" and not i["legal"]) or "None"],
            ["In parallel", "Legal track", ", ".join(i["id"] for i in iss if i["legal"]) or "None"]]
    T(["When", "Focus", "Items"], plan)
    H(3, "Targets to track")
    L(["Health score of 85 or more on every audited page and property.", "Zero P0 and zero failed checks in the first four areas of the scorecard.",
       "Zero CSP violations and zero failed tracking requests on sampled pages.", "The audit is scheduled weekly and the score never drops."])
    H(3, "Needed to close open questions")
    L(["A list of the pages and journeys that must be tracked, with the events each one must send.",
       "Access to the Tag Manager account and GA4 property in view mode, so every container can be read.",
       "The consent platform name and the decision on which tags need consent.",
       "A staging site or a test window to verify each fix before release."])

    # 9 legal
    H(2, f"{num['legal']}. Legal and consent track")
    lg = [i for i in iss if i["legal"]]
    if lg:
        T(["ID", "Finding", "Evidence", "Owner", "Effort"], [[i["id"], i["check"], _evidence(i["rows"], 2)[0], i["owner"], i["effort"]] for i in lg])
        for i in lg:
            P(f"**{i['id']} {i['check']}.** {i['why']} Fix: {i['fix']}")
    else:
        P("No consent or privacy issue was detected. Confirm with a clean browser profile that nothing non-essential fires before the visitor chooses.")
    P("This audit is technical and is not legal advice. Legal and privacy owners should confirm the lawful basis and the wording.")

    # appendices
    H(2, "Appendix A: Pages and coverage")
    T(["Item", "Detail"], [["Page", meta.get("url") or host], ["Final host", host], ["HTTP status", str((cap or {}).get("status", "n/a"))], ["Device", meta.get("device") or "n/a"]])
    if sm:
        H(3, "Sitemap and page coverage")
        P(f"{sm.get('total', 0)} pages were found in the sitemap. Template means the first path segment and depth, so one page can stand for many similar ones.")
        T(["Template", "Pages in sitemap", "Example", "Audited"], [[t["template"], str(t["count"]), t["url"], "Yes" if t["url"] in sm.get("audited", []) else "No"] for t in sm.get("templates", [])[:40]])
    H(2, "Appendix B: Container observations")
    if containers:
        for k, c in containers.items():
            L([f"**{c.get('id', k)}** ({c.get('name') or 'unnamed'}): {len(c.get('tags', []))} tags, source {c.get('source', 'n/a')}"] + [f"Note: {x}" for x in (c.get("notes") or [])[:5]])
    else:
        P("No containers were read.")
    H(2, "Appendix C: Identifiers and sources")
    ids = collections.defaultdict(set)
    for c in containers.values():
        for k, v in (c.get("ids") or {}).items():
            ids[k].update(v)
    T(["Type", "Values"], [["GA4 measurement IDs (network)", ", ".join(ga_ids) or "none"]] + [[k.upper(), ", ".join(sorted(v)[:12])] for k, v in ids.items() if v])
    src = sorted({(i["source"][0], i["source"][1]) for i in iss if i["source"]})
    P("External references")
    L([f"{t}: {u}" for t, u in src] or ["None."])
    H(2, "Appendix D: Fix register with acceptance tests")
    T(["ID", "Fix", "Done when", "Window", "Owner", "Effort"], [[i["id"], i["check"], i["done"], "7 days" if i["sev"] != "P2" else "14 days", i["owner"], i["effort"]] for i in iss] or [["-", "-", "-", "-", "-", "-"]])
    if extra.get("complete"):
        _complete(B, findings, extra, containers)
    return dict(blocks=B, issues=iss, host=host, when=when, score=score, rating=overall, counts=dict(counts), lens=lens, lens_titles=lens_titles)


# ---------------------------------------------------------------- complete record (Part II)
def _cut(s, n=160):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "…"


def _walk(n, out, depth=0, cap=[0], limit=1200):
    """Flattens a workflow tree to indented rows: (depth, status, title, summary, facts, table)."""
    if cap[0] >= limit:
        return
    cap[0] += 1
    out.append((depth, n.get("status", ""), n.get("title", ""), n.get("summary", ""), n.get("facts") or [], n.get("table")))
    for c in n.get("children") or []:
        _walk(c, out, depth + 1, cap, limit)


def _complete(B, findings, extra, containers):
    """Part II: the full record behind the report. Everything that was captured or read, in reading order."""
    H = lambda lv, t: B.append(("h", lv, t))
    P = lambda t: B.append(("p", t))
    T = lambda head, rows: B.append(("table", head, rows))
    L = lambda items: B.append(("ul", items))
    pages = [p for p in extra.get("pages") or []]
    H(2, "Part II. Complete technical record")
    P("Everything the audit captured or read, in the order it was gathered. Part I (above) is the decision-ready report; this part is the evidence behind it. "
      "Long lists are cut where noted so the file stays readable; the capture JSON holds the full data.")

    # E. page by page
    H(2, "Appendix E: Page-by-page technical record")
    if not pages:
        P("No page was captured in a browser.")
    for n, p in enumerate(pages, 1):
        cap, an = p.get("cap") or {}, p.get("an") or {}
        H(3, f"E{n}. {p.get('url') or an.get('page_host', 'page')}")
        if p.get("limited") or not cap:
            P("This page had a limited check only (no real browser was available), so network, console, cookie and dataLayer detail is not available.")
            continue
        se = (an.get("static_events") or {})
        if se.get("events"):
            H(4, "Events written into the page code")
            T(["Platform", "Event", "Times", "Found in"], se["events"][:200])
            P(" ".join(se.get("notes", [])))
        reqs = cap.get("requests", [])
        fails = [r for r in reqs if r.get("error") or r.get("blocked_reason") or (r.get("status") or 0) >= 400]
        T(["Item", "Detail"], [["Final URL", cap.get("final_url") or cap.get("url") or ""], ["HTTP status", str(cap.get("status", "n/a"))],
                               ["Requests", str(len(reqs))], ["Failed or blocked", str(len(fails))], ["Console messages", str(len(cap.get("console", [])))],
                               ["CSP violations", str(len(cap.get("csp", [])))], ["Cookies", str(len(cap.get("cookies", [])))],
                               ["dataLayer pushes", str(len(cap.get("datalayer", [])))], ["Scripts", str(len(cap.get("scripts", [])))]])
        by = collections.Counter(r.get("host") or "?" for r in reqs)
        if by:
            H(3, f"E{n}.1 Requests by host")
            T(["Host", "Requests"], [[h, str(c)] for h, c in by.most_common(40)])
        if fails:
            H(3, f"E{n}.2 Failed or blocked requests")
            T(["Status", "Cause", "URL"], [[str(r.get("status") or ""), _cut(r.get("blocked_reason") or r.get("error") or "", 60), _cut(r.get("url", ""), 110)] for r in fails[:80]])
            if len(fails) > 80:
                P(f"{len(fails) - 80} more failed requests are in the capture JSON.")
        hits = (an.get("hits") or {})
        if any(hits.get(k) for k in hits):
            H(3, f"E{n}.3 Tracking hits seen")
            T(["Type", "Hits", "IDs"], [[k, str(len(v)), ", ".join(sorted({str(e.get("tid") or e.get("id") or "") for e in v if (e.get("tid") or e.get("id"))})[:8])]
                                         for k, v in hits.items() if v])
        dl = cap.get("datalayer", [])
        if dl:
            names = collections.Counter(str(e["v"].get("event")) for e in dl if isinstance(e.get("v"), dict) and e["v"].get("event"))
            H(3, f"E{n}.4 dataLayer events")
            T(["Event", "Times"], [[k, str(c)] for k, c in names.most_common(50)] or [["(no named events)", str(len(dl))]])
        cons = [c for c in cap.get("console", []) if c.get("type") in ("error", "warning")]
        if cons:
            H(3, f"E{n}.5 Console errors and warnings")
            T(["Type", "Message"], [[c.get("type", ""), _cut(c.get("text", ""), 200)] for c in cons[:50]])
        ck = cap.get("cookies", [])
        if ck:
            H(3, f"E{n}.6 Cookies set")
            T(["Name", "Domain", "Secure", "HttpOnly"], [[_cut(c.get("name", ""), 40), c.get("domain", ""), str(c.get("secure", "")), str(c.get("httpOnly", ""))] for c in ck[:60]])
        hd = cap.get("doc_headers") or {}
        if hd:
            H(3, f"E{n}.7 Response headers of the page")
            T(["Header", "Value"], [[k, _cut(v, 180)] for k, v in sorted(hd.items())[:40]])

    # F. all checks
    H(2, "Appendix F: Complete check register (every result, passed or not)")
    st_ord = {"FAIL": 0, "ERROR": 1, "WARN": 2, "INFO": 3, "PASS": 4}
    rows = sorted(findings, key=lambda r: (st_ord.get(r.get("status"), 5), r.get("scope", ""), r.get("check", "")))
    cnt = collections.Counter(r.get("status") for r in rows)
    P("Totals: " + ", ".join(f"{k} {cnt[k]}" for k in ("FAIL", "ERROR", "WARN", "INFO", "PASS") if cnt[k]) + f". {len(rows)} checks in all.")
    T(["Status", "Where", "Check", "Detail"], [[r.get("status", ""), _cut(r.get("entity") or r.get("scope") or "", 36), _cut(r.get("check", ""), 50), _cut(r.get("detail", ""), 220)]
                                               for r in rows[:2500]])
    if len(rows) > 2500:
        P(f"{len(rows) - 2500} further results are in the findings CSV.")

    # G. structured outline
    roots = [(p.get("url") or "page", p.get("root")) for p in pages if p.get("root")]
    if extra.get("containers_root"):
        roots.append(("Tag Manager containers", extra["containers_root"]))
    if extra.get("evidence_root"):
        roots.append(("Tag Manager exports you added", extra["evidence_root"]))
    H(2, "Appendix G: Structured outline, page to container to tag to request")
    if not roots:
        P("No structured outline was built.")
    for n, (name, root) in enumerate(roots, 1):
        H(3, f"G{n}. {_cut(name, 90)}")
        flat = []
        _walk(root, flat, 0, [0])
        T(["Level", "Status", "Item", "Summary"], [["  " * min(d, 6) + str(d), s, _cut(t, 60), _cut(sm, 170)] for d, s, t, sm, _f, _tb in flat])
        for d, s, t, sm, facts, tb in flat:
            if tb and tb.get("rows") and d <= 3 and len(tb["rows"]) <= 60:
                P(f"**{_cut(t, 80)}**")
                T([str(c) for c in tb["cols"]], [[_cut(c, 90) for c in r] for r in tb["rows"]])
        if len(flat) >= 1200:
            P("The outline was cut at 1200 items; the outline CSV holds the rest.")

    # H. GA4 and account
    if extra.get("ga4") or extra.get("account"):
        H(2, "Appendix H: GA4 properties and account audit")
        g = extra.get("ga4") or {}
        if g.get("missing"):
            P("Not found in the connected account: " + ", ".join(g["missing"]) + ".")
        if extra.get("account"):
            P("Account audit by account:")
            by = collections.defaultdict(collections.Counter)
            for r in extra["account"]:
                by[r.get("account") or r.get("scope") or "?"][r.get("status")] += 1
            T(["Account", "Fail", "Warn", "Pass", "Info"], [[a, str(c["FAIL"]), str(c["WARN"] + c["ERROR"]), str(c["PASS"]), str(c["INFO"])] for a, c in by.items()])

    # I. evidence
    ev = extra.get("evidence") or {}
    if ev:
        H(2, "Appendix I: Evidence you added, in full")
        for e in ev.get("events") or []:
            H(3, f"GA4 events file: {e.get('name', '')}")
            P(f"{e.get('distinct', 0)} distinct events, {e.get('total', 0):,} rows.")
            T(["Hostname", "Event rows", "Distinct events"], [[str(x) for x in r] for r in e.get("hosts", [])[:60]])
            T(["Stream", "Event rows", "Distinct events"], [[str(x) for x in r] for r in e.get("streams", [])[:30]])
            T(["Event", "Rows"], [[str(x) for x in r] for r in e.get("events", [])[:100]])
        a = (ev.get("apk") or {}).get("facts")
        if a:
            H(3, f"Android app: {a.get('package') or a.get('name', '')}")
            L([f"SDKs: {', '.join(a.get('sdks') or []) or 'none'}", f"Consent libraries: {', '.join(a.get('consent') or []) or 'none'}",
               "Permissions: " + (", ".join(p.rsplit('.', 1)[-1] for p in a.get("permissions") or []) or "none")])
        for k, c in containers.items():
            if str(c.get("source", "")).startswith("exported file"):
                H(3, f"Container export: {c.get('id', k)} ({c.get('name') or 'unnamed'})")
                T(["Part", "Count"], [[x, str(v)] for x, v in (c.get("counts") or {}).items()])


# ---------------------------------------------------------------- shared helpers
def _label(i):
    return "Legal" if i["legal"] else i["sev"]


def _anchor(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def _sections(doc):
    return [b[2] for b in doc["blocks"] if b[0] == "h" and b[1] == 2]


# ---------------------------------------------------------------- Markdown
def _cell(t):
    return str(t).replace("|", "/").replace("\n", " ")


def to_markdown(doc):
    out = []
    for b in doc["blocks"]:
        k = b[0]
        if k == "title":
            out += [f"# {b[1]}", ""]
        elif k == "h":
            out += [f"{'#' * b[1]} {b[2]}", ""]
        elif k == "p":
            out += [b[1], ""]
        elif k == "ul":
            out += [f"- {x}" for x in b[1]] + [""]
        elif k == "kpis":
            out += ["| " + " | ".join(x[0] for x in b[1]) + " |", "|" + "---|" * len(b[1]), "| " + " | ".join(f"{x[1]} ({x[3]})" for x in b[1]) + " |", ""]
        elif k == "toc":
            out += ["## Contents", ""] + [f"{n}. {s}" for n, s in enumerate(_sections(doc), 1)] + [""]
        elif k == "finding":
            i, ev = b[1], b[2]
            out += [f"### {i['id']} {i['check']}", "", f"Severity: {_label(i)} | Area: {i['area']} | Status: {i['status']} | Owner: {i['owner']} | Effort: {i['effort']}", "",
                    "**Evidence**", ""] + [f"- {x}" for x in ev] + ["", "**Why it matters.** " + i["why"], "", "**Fix.** " + i["fix"], "",
                                                                    "**Done when.** " + i["done"], ""]
            if i["source"]:
                out += [f"**Source.** [{i['source'][0]}]({i['source'][1]})", ""]
            out += [f"Owner: {i['owner']} | Effort: {i['effort']}", ""]
        elif k == "table":
            out += ["| " + " | ".join(b[1]) + " |", "|" + "---|" * len(b[1])] + ["| " + " | ".join(_cell(c) for c in r) + " |" for r in b[2]] + [""]
    return "\n".join(out)


# ---------------------------------------------------------------- HTML
def _inline(t):
    s = html.escape(str(t))
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)


_BADGE = {"P0": "#ee0000", "P1": "#d97706", "P2": "#0070f3", "Legal": "#7928ca"}
_TONE = {"good": "#0a7d33", "warn": "#b45309", "bad": "#ee0000", "info": "#666"}
CSS = """:root{color-scheme:light}*{box-sizing:border-box}body{font:15px/1.65 Geist,Inter,system-ui,sans-serif;color:#171717;background:#fff;margin:0}
main{max-width:920px;margin:0 auto;padding:2.5rem 1.2rem 4rem}h1{font-size:2.1rem;letter-spacing:-.045em;margin:0 0 .6rem;line-height:1.15}
h2{font-size:1.4rem;letter-spacing:-.03em;margin:2.6rem 0 .7rem;padding:1rem 0 0;border-top:2px solid #171717}h3{font-size:1.05rem;margin:1.6rem 0 .4rem}
table{border-collapse:collapse;width:100%;margin:.6rem 0 1.1rem;font-size:.88rem}th,td{border:1px solid #e5e5e5;padding:.5rem .7rem;text-align:left;vertical-align:top}
th{background:#f5f5f5;font-weight:600}tbody tr:nth-child(even) td{background:#fafafa}ul{padding-left:1.2rem}li{margin:.25rem 0}p{margin:.5rem 0}
.b{display:inline-block;padding:0 .55rem;border-radius:999px;color:#fff;font-size:.75rem;font-weight:600;white-space:nowrap}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:.7rem;margin:1.2rem 0}
.kpi{border:1px solid #e5e5e5;border-left:4px solid var(--c);border-radius:8px;padding:.7rem .9rem}
.kpi .l{font-size:.7rem;text-transform:uppercase;letter-spacing:.07em;color:#666}.kpi .v{font-size:1.9rem;font-weight:600;letter-spacing:-.04em;color:var(--c);line-height:1.2}.kpi .d{font-size:.78rem;color:#666}
.toc{border:1px solid #e5e5e5;border-radius:8px;padding:.8rem 1.2rem;background:#fafafa;margin:1rem 0;columns:2}.toc a{color:#171717;text-decoration:none}.toc li{break-inside:avoid}
.card{border:1px solid #e5e5e5;border-left:5px solid var(--c);border-radius:8px;padding:1rem 1.2rem;margin:1.1rem 0;break-inside:avoid-page}
.card h3{margin:0 0 .5rem;font-size:1.1rem}.meta{display:flex;flex-wrap:wrap;gap:.4rem;margin:.2rem 0 .8rem;font-size:.78rem}
.meta span{border:1px solid #e5e5e5;border-radius:999px;padding:0 .6rem;background:#fafafa}.card .k{font-size:.72rem;text-transform:uppercase;letter-spacing:.07em;color:#666;margin:.8rem 0 .2rem;font-weight:600}
.card ul{margin:.2rem 0}.card .done{background:#f0fdf4;border:1px solid #bbf7d0;border-radius:6px;padding:.4rem .7rem}
.foot{margin-top:3rem;font-size:.8rem;color:#888;border-top:1px solid #e5e5e5;padding-top:.8rem}
@media print{main{max-width:none;padding:0}h2{break-after:avoid;break-before:auto}table{break-inside:auto}tr{break-inside:avoid}.card{break-inside:avoid}
body{-webkit-print-color-adjust:exact;print-color-adjust:exact}a{color:inherit}}
@media (max-width:640px){.toc{columns:1}}"""


def _td(c):
    s = str(c)
    if s in _BADGE:
        return f'<span class="b" style="background:{_BADGE[s]}">{s}</span>'
    return _inline(s)


def to_html(doc):
    out = []
    for b in doc["blocks"]:
        k = b[0]
        if k == "title":
            out.append(f"<h1>{_inline(b[1])}</h1>")
        elif k == "h":
            out.append(f'<h{b[1]} id="{_anchor(b[2])}">{_inline(b[2])}</h{b[1]}>')
        elif k == "p":
            out.append(f"<p>{_inline(b[1])}</p>")
        elif k == "ul":
            out.append("<ul>" + "".join(f"<li>{_inline(x)}</li>" for x in b[1]) + "</ul>")
        elif k == "kpis":
            out.append('<div class="kpis">' + "".join(f'<div class="kpi" style="--c:{_TONE[x[2]]}"><div class="l">{html.escape(x[0])}</div><div class="v">{html.escape(x[1])}</div>'
                                                    f'<div class="d">{html.escape(x[3])}</div></div>' for x in b[1]) + "</div>")
        elif k == "toc":
            out.append('<h2 id="contents">Contents</h2><ol class="toc">' + "".join(f'<li><a href="#{_anchor(s)}">{html.escape(s)}</a></li>' for s in _sections(doc)) + "</ol>")
        elif k == "finding":
            i, ev = b[1], b[2]
            c = _BADGE[_label(i)]
            src = f'<div class="k">Source</div><a href="{html.escape(i["source"][1])}">{html.escape(i["source"][0])}</a>' if i["source"] else ""
            out.append(f'<div class="card" style="--c:{c}" id="{i["id"].lower()}"><h3><span class="b" style="background:{c}">{_label(i)}</span> {i["id"]} {html.escape(i["check"])}</h3>'
                       f'<div class="meta"><span>Area: {html.escape(i["area"])}</span><span>Status: {i["status"]}</span><span>Owner: {html.escape(i["owner"])}</span><span>Effort: {i["effort"]}</span></div>'
                       f'<div class="k">Evidence</div><ul>{"".join(f"<li>{_inline(x)}</li>" for x in ev)}</ul>'
                       f'<div class="k">Why it matters</div><p>{html.escape(i["why"])}</p><div class="k">Fix</div><p>{html.escape(i["fix"])}</p>'
                       f'<div class="k">Done when</div><div class="done">{html.escape(i["done"])}</div>{src}</div>')
        elif k == "table":
            out.append("<table><thead><tr>" + "".join(f"<th>{_inline(h)}</th>" for h in b[1]) + "</tr></thead><tbody>" +
                       "".join("<tr>" + "".join(f"<td>{_td(c)}</td>" for c in r) + "</tr>" for r in b[2]) + "</tbody></table>")
    from . import __version__
    page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{html.escape(doc['host'])} audit report</title><style>{CSS}</style></head><body><main>{''.join(out)}"
            f'<div class="foot">Generated {html.escape(doc["when"])} by the GA4 and GTM Audit Tool v{__version__}. Use your browser\'s Print to save as PDF.</div></main></body></html>')
    return page.encode("utf-8")


# ---------------------------------------------------------------- PDF
def _t(s):
    """Core PDF fonts are Latin-1 only, so map other characters to plain ones."""
    s = str(s).replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-").replace("…", "...")
    return s.encode("latin-1", "replace").decode("latin-1")


def _rgb(h):
    return tuple(int(h[n:n + 2], 16) for n in (1, 3, 5))


def to_pdf(doc):
    """A paginated A4 PDF with a cover page, contents, severity-coloured finding cards and tables. Needs fpdf2."""
    from fpdf import FPDF, FontFace
    from fpdf.enums import XPos, YPos

    from . import __version__

    class Doc(FPDF):
        def footer(self):
            if self.page_no() == 1:
                return
            self.set_y(-12)
            self.set_font("Helvetica", "", 8)
            self.set_text_color(130)
            self.cell(0, 6, _t(f"{doc['host']} audit report | {doc['when']}"), align="L")
            self.cell(0, 6, f"Page {self.page_no()}", align="R")

    pdf = Doc(format="A4")
    pdf.set_auto_page_break(True, margin=16)
    pdf.set_margins(16, 16, 16)
    pdf.add_page()
    W = pdf.w - 32
    nl = dict(new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def para(text, size=10, style="", h=5.2, color=(23, 23, 23)):
        pdf.set_font("Helvetica", style, size)
        pdf.set_text_color(*color)
        pdf.multi_cell(W, h, _t(text), markdown=True, **nl)

    def heading(level, text):
        if level == 2:
            if pdf.get_y() > 235:
                pdf.add_page()
            pdf.ln(4)
            pdf.set_draw_color(23, 23, 23)
            pdf.set_line_width(0.5)
            pdf.line(16, pdf.get_y(), 16 + W, pdf.get_y())
            pdf.ln(2)
            para(text, 15, "B", 7)
        else:
            pdf.ln(2)
            para(text, 11.5, "B", 6)
        pdf.ln(1)

    # cover
    kp = next((b for b in doc["blocks"] if b[0] == "kpis"), None)
    pdf.ln(30)
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(0, 112, 243)
    pdf.cell(0, 6, "ANALYTICS AND TAG MANAGEMENT AUDIT", **nl)
    pdf.ln(2)
    para(doc["host"], 28, "B", 12)
    pdf.ln(2)
    para(f"Report date {doc['when']}", 11, "", 6, (100, 100, 100))
    pdf.ln(10)
    tone = {"good": (10, 125, 51), "warn": (180, 83, 9), "bad": (238, 0, 0), "info": (102, 102, 102)}
    if kp:
        bw = W / len(kp[1])
        y0 = pdf.get_y()
        for n, (lab, val, tn, sub) in enumerate(kp[1]):
            x = 16 + n * bw
            pdf.set_fill_color(*tone[tn])
            pdf.rect(x, y0, 1.2, 22, "F")
            pdf.set_xy(x + 3, y0)
            pdf.set_font("Helvetica", "", 7)
            pdf.set_text_color(110)
            pdf.cell(bw - 4, 5, _t(lab.upper()))
            pdf.set_xy(x + 3, y0 + 5)
            pdf.set_font("Helvetica", "B", 20)
            pdf.set_text_color(*tone[tn])
            pdf.cell(bw - 4, 9, _t(val))
            pdf.set_xy(x + 3, y0 + 14)
            pdf.set_font("Helvetica", "", 7)
            pdf.set_text_color(110)
            pdf.cell(bw - 4, 5, _t(sub))
        pdf.set_y(y0 + 30)
    para(f"Overall rating: {doc['rating']} ({doc['score']} out of 100). Read-only audit prepared by the GA4 and GTM Audit Tool v{__version__}.", 10, "", 5.5, (80, 80, 80))
    pdf.add_page()
    heading(2, "Contents")
    for n, s in enumerate(_sections(doc), 1):
        para(f"{n}. {s}", 10.5, "", 6.5)

    cols = {"P0": (238, 0, 0), "P1": (217, 119, 6), "P2": (0, 112, 243), "Legal": (121, 40, 202)}
    for b in doc["blocks"][2:]:
        k = b[0]
        if k in ("kpis", "toc", "title"):
            continue
        if k == "h":
            heading(b[1], b[2])
        elif k == "p":
            para(b[1])
            pdf.ln(1)
        elif k == "ul":
            for x in b[1]:
                para(f"- {x}", 10, "", 5)
            pdf.ln(1)
        elif k == "table":
            pdf.set_font("Helvetica", "", 8.5)
            pdf.set_fill_color(250, 250, 250)
            pdf.set_text_color(23, 23, 23)
            n = len(b[1])
            wide = max(range(n), key=lambda c: max(len(str(r[c])) for r in b[2]) if b[2] else 0)
            widths = [1.0] * n
            widths[wide] = 3.2
            tot = sum(widths)
            with pdf.table(col_widths=[w / tot * W for w in widths], text_align="LEFT", line_height=4.6, first_row_as_headings=True, cell_fill_color=(250, 250, 250), cell_fill_mode="EVEN_ROWS",
                           headings_style=FontFace(emphasis="BOLD", fill_color=(240, 240, 240))) as t:
                r0 = t.row()
                for h in b[1]:
                    r0.cell(_t(h))
                for r in b[2]:
                    rw = t.row()
                    for c in r:
                        rw.cell(_t(c))
            pdf.ln(3)
        elif k == "finding":
            i, ev = b[1], b[2]
            c = cols[_label(i)]
            if pdf.get_y() > 220:
                pdf.add_page()
            pdf.ln(3)
            y0 = pdf.get_y()
            pdf.set_font("Helvetica", "B", 9)
            pdf.set_fill_color(*c)
            pdf.set_text_color(255, 255, 255)
            pdf.cell(11, 5.5, _label(i), fill=True, align="C")
            pdf.set_text_color(23, 23, 23)
            pdf.set_font("Helvetica", "B", 11.5)
            pdf.cell(0, 5.5, _t(f"  {i['id']}  {i['check']}"), **nl)
            para(f"Area: {i['area']}   |   Status: {i['status']}   |   Owner: {i['owner']}   |   Effort: {i['effort']}", 8.5, "", 4.5, (100, 100, 100))
            pdf.ln(1)
            para("**Evidence**", 9.5, "", 5)
            for x in ev:
                para(f"- {x}", 9.5, "", 4.8)
            para("**Why it matters.** " + i["why"], 9.5, "", 4.8)
            para("**Fix.** " + i["fix"], 9.5, "", 4.8)
            para("**Done when.** " + i["done"], 9.5, "", 4.8, (10, 100, 40))
            if i["source"]:
                para(f"Source: {i['source'][0]}", 8.5, "I", 4.5, (100, 100, 100))
            y1 = pdf.get_y()
            if pdf.page == pdf.page_no():
                pdf.set_fill_color(*c)
                pdf.rect(14, y0, 1.1, max(1, y1 - y0), "F")
            pdf.ln(2)
    out = pdf.output()
    return bytes(out)
