"""Finds the events a site's own code can send, without having to click through the site and trigger each one.

A capture only sees events that fired during the visit. Most custom events (add to cart, form submit, video play, purchase) sit in the page's JavaScript
and wait for a click. This reads the scripts the page loaded and lists every event name written into the code as plain text, for:
    gtag('event', 'x')        dataLayer.push({event: 'x'})        fbq('track' | 'trackCustom', 'X')        ttq.track('X')        pintrk('track', 'x')
    snaptr('track', 'X')      rdt('track', 'X')                   twq('event', ...)        analytics.track('x')        mixpanel.track('x')
    amplitude.track / logEvent        clevertap.event.push('x')        moengage.track_event('x')        webengage.track('x')        braze.logCustomEvent('x')
    ga('send', 'event', ...)  _paq.push(['trackEvent', ...])
Only names written as text can be found. A name built at run time (for example 'view_' + page) or hidden in a bundler's string table is not listed, and
the result says so. Scripts are downloaded with the same address checks as the rest of the tool.
"""
import collections
import re
from urllib.parse import urlparse

from . import site

MAX_SCRIPTS = 40
MAX_BYTES = 3_000_000
NAME = r"""['"]([A-Za-z0-9_.\-: ]{1,60})['"]"""
PATTERNS = (
    ("GA4 / gtag", re.compile(r"""gtag\(\s*['"]event['"]\s*,\s*""" + NAME)),
    ("dataLayer", re.compile(r"""dataLayer\s*\.\s*push\(\s*\{[^{}]{0,400}?\bevent['"]?\s*:\s*""" + NAME)),
    ("Meta Pixel", re.compile(r"""fbq\(\s*['"](?:track|trackCustom|trackSingle|trackSingleCustom)['"]\s*,\s*(?:['"]\d{5,}['"]\s*,\s*)?""" + NAME)),
    ("TikTok", re.compile(r"""ttq\s*\.\s*(?:track|trackEvent)\(\s*""" + NAME)),
    ("Pinterest", re.compile(r"""pintrk\(\s*['"]track['"]\s*,\s*""" + NAME)),
    ("Snap", re.compile(r"""snaptr\(\s*['"]track['"]\s*,\s*""" + NAME)),
    ("Reddit", re.compile(r"""rdt\(\s*['"]track['"]\s*,\s*""" + NAME)),
    ("X (Twitter)", re.compile(r"""twq\(\s*['"]event['"]\s*,\s*""" + NAME)),
    ("Segment", re.compile(r"""analytics\s*\.\s*track\(\s*""" + NAME)),
    ("Mixpanel", re.compile(r"""mixpanel\s*\.\s*track\(\s*""" + NAME)),
    ("Amplitude", re.compile(r"""amplitude\s*\.\s*(?:track|logEvent)\(\s*""" + NAME)),
    ("CleverTap", re.compile(r"""clevertap\s*\.\s*event\s*\.\s*push\(\s*""" + NAME)),
    ("MoEngage", re.compile(r"""(?:Moengage|moengage)\s*\.\s*track_event\(\s*""" + NAME)),
    ("WebEngage", re.compile(r"""webengage\s*\.\s*track\(\s*""" + NAME)),
    ("Braze", re.compile(r"""(?:braze|appboy)\s*\.\s*(?:logCustomEvent|logPurchase)\(\s*""" + NAME)),
    ("Universal Analytics (retired)", re.compile(r"""\bga\(\s*['"]send['"]\s*,\s*['"]event['"]""")),
    ("Matomo", re.compile(r"""_paq\s*\.\s*push\(\s*\[\s*['"]trackEvent['"]\s*,\s*""" + NAME)),
)
SKIP_HOSTS = re.compile(r"(^|\.)(googletagmanager|google-analytics|googleadservices|doubleclick|facebook|connect\.facebook|snap\.licdn|analytics\.tiktok|s\.pinimg|cdn\.segment|"
                        r"cdn\.amplitude|static\.hotjar|clarity\.ms|cloudflare|jsdelivr|unpkg|cdnjs|gstatic|recaptcha)\.", re.I)


def scan_text(text, source=""):
    """[(platform, event name, source)] for every event name written as text in one script."""
    out = []
    for plat, rx in PATTERNS:
        for m in rx.finditer(text):
            name = m.group(1).strip() if m.groups() else "(event)"
            if name and name.lower() not in ("event", "send") and not name.startswith("gtm."):
                out.append((plat, name, source))
    return out


def script_urls(cap):
    """The page's own scripts first, then other scripts, from the capture; vendor library files are left out."""
    urls, seen = [], set()
    for r in cap.get("requests", []):
        u = r.get("url", "")
        host = (r.get("host") or urlparse(u).netloc or "").lower()
        if not u.startswith("http") or u in seen:
            continue
        if (r.get("type") or "").lower() == "script" or urlparse(u).path.lower().endswith((".js", ".mjs")):
            if SKIP_HOSTS.search(host + "."):
                continue
            seen.add(u)
            urls.append((bool(r.get("third_party")), u))
    urls.sort(key=lambda x: x[0])  # first-party code before third-party code
    return [u for _tp, u in urls][:MAX_SCRIPTS]


def scan(cap, fetch=site.safe_fetch_bytes):
    """Downloads the page's scripts and lists the event names found. Returns dict(events=[[platform, name, count, files]], scripts, scanned, failed, notes)."""
    urls = script_urls(cap)
    hits = collections.defaultdict(lambda: [0, set()])
    scanned = failed = 0
    for u in urls:
        code, _final, body, err = fetch(u, limit=MAX_BYTES)
        if err or code >= 400 or not body:
            failed += 1
            continue
        scanned += 1
        name = urlparse(u).path.rsplit("/", 1)[-1][:40] or urlparse(u).netloc
        for plat, ev, _src in scan_text(body.decode("utf-8", "replace"), name):
            h = hits[(plat, ev)]
            h[0] += 1
            h[1].add(name)
    events = sorted(([p, e, n, ", ".join(sorted(f)[:3])] for (p, e), (n, f) in hits.items()), key=lambda x: (x[0], x[1]))
    notes = ["Only event names written as plain text in the scripts can be listed. Names built at run time are not found, so treat this as a floor, not a full list."]
    if len(urls) >= MAX_SCRIPTS:
        notes.append(f"Only the first {MAX_SCRIPTS} scripts were read.")
    if failed:
        notes.append(f"{failed} script(s) could not be downloaded.")
    return dict(events=events, scripts=len(urls), scanned=scanned, failed=failed, notes=notes)
