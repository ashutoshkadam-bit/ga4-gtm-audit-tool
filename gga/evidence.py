"""Extra evidence a person can hand to the audit: a sitemap, Tag Manager exports, a GA4 events CSV and an Android APK.

Everything here reads data and never runs it. The APK is opened as a zip archive and scanned for text, nothing inside it is executed.
Findings use the same dict shape as the rest of the tool: scope, account, entity, entity_id, check, status, detail.
"""
import collections
import csv
import datetime
import html
import io
import json
import re
import struct
import zipfile
import zlib
from urllib.parse import urljoin, urlparse

from . import pagecapture, gtmexport, gtmjs, site

LOC = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.I | re.S)
SNAKE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
MAX_URLS = 100000
ALL_CAP = 30
MAX_PAGES = 500
GZ_LIMIT = 300_000_000


def _f(scope, account, entity, check, status, detail):
    return dict(scope=scope, account=account, entity=entity, entity_id=entity, check=check, status=status, detail=str(detail)[:500])


# ------------------------------------------------------------------------------------------------ sitemap
def parse_sitemap(text):
    """(page urls, child sitemap urls) from sitemap XML. Read with a regex so a hostile file cannot trigger XML entity tricks."""
    locs = [html.unescape(x) for x in LOC.findall(text or "")]
    if re.search(r"<sitemapindex", text or "", re.I):
        return [], locs
    return locs, []


def decode_sitemap(data):
    """Bytes of a sitemap (plain or gzip) to text. Gzip is unpacked with a size ceiling so a zip bomb cannot fill memory."""
    if isinstance(data, str):
        return data
    if data[:2] == b"\x1f\x8b":
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        data = d.decompress(data, GZ_LIMIT)
    return data.decode("utf-8-sig", errors="replace")


def _fetch_text(url):
    code, final, body, err = site.safe_fetch_bytes(url)
    if err:
        return code, final, "", err
    try:
        return code, final, decode_sitemap(body), ""
    except (zlib.error, OSError):
        return code, final, "", "the compressed file could not be unpacked"


def load_sitemap(address="", fetch=None, max_children=200, seed=None):
    """Finds and reads a site's sitemap from a site address, a sitemap address, robots.txt, or an uploaded file (seed, plain or .gz).
    Returns dict(urls, source, notes). Uses the same public-address guard as the page audit."""
    if seed is not None:
        text = decode_sitemap(seed)
        first = fetch or _fetch_text
        addr = address or (LOC.findall(text) or [""])[0]
        table = {"uploaded file": text}
        fetch = lambda u: (200, u, table[u], "") if u in table else first(u)  # noqa: E731
        return _load(addr, fetch, max_children, ["uploaded file"])
    return _load(address, fetch or _fetch_text, max_children, [])


def _load(address, fetch, max_children, first_queue):
    """Finds and reads a site's sitemap from a site address, a sitemap address or robots.txt.
    Returns dict(urls, source, notes). Uses the same public-address guard as the page audit."""
    fetch = fetch or site.safe_fetch
    notes, urls, source = [], [], ""
    base = site.normalize(address)
    p = urlparse(base)
    root = f"{p.scheme}://{p.netloc}"
    candidates = list(first_queue) or ([base] if re.search(r"\.xml(\.gz)?$|sitemap", p.path, re.I) else [])
    if not candidates:
        code, _u, txt, err = fetch(root + "/robots.txt")
        if not err and code == 200:
            candidates += [m.strip() for m in re.findall(r"(?im)^\s*sitemap:\s*(\S+)", txt)]
        candidates += [root + "/sitemap.xml", root + "/sitemap_index.xml"]
    seen = set()
    queue = list(dict.fromkeys(candidates))
    children_read = 0
    while queue and len(urls) < MAX_URLS:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        code, _u, txt, err = fetch(sm)
        if err or code != 200 or "<loc" not in txt.lower():
            if sm in candidates[:1] or not urls:
                notes.append(f"Could not read {sm}" + (f" ({err})" if err else f" (HTTP {code})" if code else ""))
            continue
        pages, kids = parse_sitemap(txt)
        source = source or sm
        urls += pages
        for k in kids:
            if children_read < max_children:
                queue.append(urljoin(sm, k))
                children_read += 1
            elif not any("child sitemaps were read" in n for n in notes):
                notes.append(f"Only the first {max_children} child sitemaps were read, so some pages are missing.")
    if len(urls) >= MAX_URLS:
        notes.append(f"Stopped at {MAX_URLS} addresses.")
    host = p.netloc.lower()
    same = [u for u in dict.fromkeys(urls) if urlparse(u).netloc.lower().removeprefix("www.") == host.removeprefix("www.")]
    if len(same) < len(set(urls)):
        notes.append(f"{len(set(urls)) - len(same)} addresses on other hosts were ignored.")
    if not same:
        notes.append("No sitemap was found. Give the sitemap address, or paste page addresses in the search box.")
    return dict(urls=same, source=source, notes=notes)


def _segment(s):
    if re.fullmatch(r"\d+", s):
        return "{n}"
    if re.fullmatch(r"[0-9a-f-]{16,}", s) or (len(s) > 28 and "-" in s):
        return "{slug}"
    return s


def template_of(url):
    """A short label for the kind of page: first path segment and depth, with ids and long slugs collapsed."""
    segs = [x for x in urlparse(url).path.split("/") if x]
    if not segs:
        return "/"
    head = _segment(segs[0])
    return f"/{head}/" + "/".join("*" for _ in segs[1:]) if len(segs) > 1 else f"/{head}"


def group_templates(urls):
    """[dict(template, count, url, example_urls)] biggest group first. The shortest address represents each group."""
    groups = collections.defaultdict(list)
    for u in urls:
        groups[template_of(u)].append(u)
    out = [dict(template=t, count=len(v), url=min(v, key=lambda x: (len(x), x)), examples=sorted(v, key=len)[:3]) for t, v in groups.items()]
    out.sort(key=lambda g: (g["template"] != "/", -g["count"], g["template"]))
    return out


# Funnel stages and the address words that usually mark them, so one page per stage can be picked from a sitemap.
JOURNEY = [
    ("Home", r"^/?$"),
    ("Listing or category", r"categor|collection|catalog|/shop|listing|/products?/?$|/plans?/?$|/cards?/?$|/loans?/?$|/offers?"),
    ("Product or detail", r"/product|/p/|/item|/detail|/plan/|/card/|/loan/|/service"),
    ("Search", r"/search(-results)?(/|\.|$)"),
    ("Pricing or compare", r"pricing|price|compare|rates|calculator|emi"),
    ("Cart", r"(^|[/_-])(cart|basket)($|[/_.-])|/bag(/|$)"),
    ("Checkout or payment", r"checkout|payment|/pay"),
    ("Application or lead form", r"apply|application|enquir|inquiry|/lead|contact|get-?started|book|quote|demo|trial|callback"),
    ("Sign-up", r"sign-?up|register|join|create-?account|open-?account"),
    ("Login or account", r"login|log-in|sign-?in|my-?account|dashboard"),
    ("Thank-you or confirmation", r"thank|confirm|success|complete|order-?placed|received|submitted"),
]
_JOURNEY_RX = [(n, re.compile(p, re.I)) for n, p in JOURNEY]


def stages_of(url):
    """The funnel stages an address looks like."""
    path = urlparse(url).path or "/"
    return [n for n, rx in _JOURNEY_RX if rx.search(path)]


def pick_journey(urls):
    """One page per funnel stage found in the list. Returns (urls, note, missing stage names)."""
    chosen, found, missing = [], [], []
    for n, rx in _JOURNEY_RX:
        hit = next((u for u in sorted(urls, key=len) if rx.search(urlparse(u).path or "/") and u not in chosen), None)
        if hit:
            chosen.append(hit)
            found.append(n)
        else:
            missing.append(n)
    note = f"Funnel pages picked, one per stage: {', '.join(found) or 'none'}."
    if missing:
        note += f" No address looked like: {', '.join(missing)}. Record those steps in your own browser and add the recording as a HAR file."
    return chosen, note, missing


NEVER_OPEN = re.compile(r"log-?out|sign-?out|delete|remove|unsubscribe|deactivate|\.(pdf|zip|jpe?g|png|gif|svg|webp|mp4|docx?|xlsx?|apk)($|\?)", re.I)


def site_links(html_text, base):
    """Addresses on the same site that a page links to. Links that could change something (log out, delete, unsubscribe) and files are left out."""
    root = pagecapture._site_root(urlparse(base).hostname or "")  # noqa: SLF001
    out = []
    for href in re.findall(r"""<a\s[^>]*?href\s*=\s*["']([^"'#]+)""", html_text or "", re.I):
        u = urljoin(base, html.unescape(href.strip()))
        if u.startswith(("http://", "https://")) and pagecapture._site_root(urlparse(u).hostname or "") == root and not NEVER_OPEN.search(u):  # noqa: SLF001
            out.append(u)
    return list(dict.fromkeys(out))


def autopilot_pages(home_url, home_html, limit=5, sitemap=None):
    """The other pages worth auditing once the first one is read: one per funnel stage, from the page's own links and the site's sitemap.
    Returns (urls, note)."""
    urls = site_links(home_html, home_url)
    try:
        sm = (sitemap or load_sitemap)(home_url)
        urls += [u for u in sm.get("urls", [])[:5000] if not NEVER_OPEN.search(u)]
    except Exception:  # noqa: BLE001  a missing or unreadable sitemap is normal; the page's links are still there
        pass
    home = home_url.split("?")[0].rstrip("/")
    urls = [u for u in dict.fromkeys(urls) if u.split("?")[0].rstrip("/") != home and (urlparse(u).path or "/") != "/"]
    chosen, _note, missing = pick_journey(urls)
    chosen = chosen[:limit]
    note = (f"Autopilot found {len(urls)} other pages and audited {len(chosen)} of them, one per funnel stage." if chosen else
            "Autopilot found no other pages that look like a funnel step, so only the address you gave was audited.")
    gaps = [m for m in missing if m != "Home"]
    if gaps:
        note += f" Not found automatically: {', '.join(gaps)}."
    return chosen, note


def pick_pages(urls, mode="templates", n=10):
    """Which addresses to audit. mode 'templates': the home page plus one page per template, biggest groups first (n at most).
    mode 'all': the first n addresses (up to MAX_PAGES). Returns (urls, note)."""
    if mode == "journey":
        chosen, note, _m = pick_journey(urls)
        return chosen or urls[:1], note
    if mode == "all":
        cap = max(1, min(int(n or ALL_CAP), MAX_PAGES))
        chosen = urls[:cap]
        note = (f"{len(urls)} pages are listed. You set a limit of {cap}, so the first {cap} were audited. Raise the limit to audit more. A browser audit takes about 10 to 20 seconds per page."
                if len(urls) > cap else f"All {len(urls)} pages were audited.")
        return chosen, note
    groups = group_templates(urls)
    chosen = [g["url"] for g in groups[:max(1, n)]]
    return chosen, f"{len(urls)} pages in the sitemap fall into {len(groups)} templates. One page per template was audited, biggest templates first."


# ------------------------------------------------------------------------------------------------ Tag Manager exports
def export_container(data, filename=""):
    """Reads one exported container. Returns (findings, container dict shaped like gtmjs containers, so reports can use it)."""
    v, info = gtmexport.load(data)
    findings, _inv = gtmexport.audit(data, account=filename or "(exported file)")
    cid = info.get("publicId") or info.get("name") or filename or "export"
    server, sfind = server_container(v, cid, info.get("name") or cid)
    findings = list(findings) + sfind
    cont = gtmjs.from_api(v, cid, "exported file")
    cont["id"] = cid
    cont["source"] = "exported file" + (f" {filename}" if filename else "")
    cont["name"] = info.get("name", "") or cont.get("name", "")
    cont["events"] = sorted({p.get("value", "") for t in v.get("trigger", []) for f in (t.get("customEventFilter") or [])
                             for p in f.get("parameter", []) if p.get("key") == "arg1" and p.get("value")})
    cont["notes"] = []
    cont["server"] = server
    return findings, cont


# Parameter names used by the public Meta Conversions API tag for server containers (github.com/stape-io/facebook-tag, template.tpl).
META_TAG_KEYS = {"pixelId", "pixelIdAndAccessTokenTable", "accessToken", "actionSource", "autoMapUserData", "useOptimisticScenario", "generateFbp"}


def _plist(t):
    out = {}
    for p in t.get("parameter", []) or []:
        if p.get("key"):
            out[p["key"]] = p.get("value", "")
    return out


def _literal(v):
    v = str(v or "").strip()
    return bool(v) and not (v.startswith("{{") and v.endswith("}}"))


def server_container(v, cid, name):
    """Reads an exported server-side Tag Manager container: clients, tags, and settings that commonly go wrong in the Meta Conversions API tag.
    Returns (summary dict or None for a web container, findings)."""
    ctx = [str(x).upper() for x in ((v.get("container") or {}).get("usageContext") or [])]
    clients = v.get("client") or []
    if "SERVER" not in ctx and not clients:
        return None, []
    tags = v.get("tag", []) or []
    F = []

    def A(check, status, detail):
        F.append(dict(scope="GTM", account=name, entity=name, entity_id=cid, check=check, status=status, detail=str(detail)[:500]))

    ctypes = [str(c.get("type", "")) for c in clients]
    meta_tags = [t for t in tags if META_TAG_KEYS & set(_plist(t))]
    google_tags = [t for t in tags if str(t.get("type", "")).startswith("sgtm")]
    A("Server container read", "INFO", f"{len(clients)} client(s) ({', '.join(sorted(set(ctypes))) or 'none'}), {len(tags)} tag(s), {len(v.get('transformation') or [])} transformation(s); "
      f"{len(meta_tags)} Meta Conversions API tag(s) and {len(google_tags)} Google server tag(s).")
    if not clients:
        A("Server container clients", "WARN", "The server container has no client, so no incoming request is claimed and nothing is processed.")
    live = [t for t in tags if not t.get("paused")]
    notrig = [t.get("name", "?") for t in live if not t.get("firingTriggerId")]
    if notrig:
        A("Server tags with no trigger", "WARN", f"{len(notrig)} server tag(s) have no firing trigger and never run: {', '.join(notrig[:6])}.")
    for t in meta_tags:
        pr = _plist(t)
        tn = t.get("name", "Meta tag")
        if str(pr.get("testId", "")).strip():
            A("Meta test event code left on", "WARN", f"{tn}: a Test ID is set ({'variable ' + pr['testId'] if not _literal(pr['testId']) else 'fixed value'}). Events sent with it go to the Test Events screen and do not count for campaigns.")
        if _literal(pr.get("accessToken")) and len(str(pr.get("accessToken"))) > 20:
            A("Access token stored in the container", "WARN", f"{tn}: the Meta access token is typed into the tag, so it is in every export and backup of the container. Keep it in a constant or secret variable and rotate it if exports were shared.")
        if str(pr.get("useOptimisticScenario", "")).lower() == "true":
            A("Meta optimistic scenario", "WARN", f"{tn}: Optimistic Scenario is on, so the tag reports success without waiting for Meta, and failed deliveries stay invisible.")
        if str(pr.get("adStorageConsent", "optional")).lower() != "required":
            A("Meta server tag ignores consent", "WARN", f"{tn}: it sends data even when marketing consent (ad_storage) is not given. Set it to send only when consent is given where consent is required.")
        if str(pr.get("autoMapUserData", "")).lower() == "false":
            A("Meta customer data mapping", "INFO", f"{tn}: automatic mapping of customer data is off, so e-mail and phone are sent only if mapped by hand. Check match quality in Events Manager.")
    if meta_tags and not [x for x in F if x["check"] == "Meta test event code left on"]:
        A("Meta test event code left on", "PASS", "No Meta server tag has a Test ID set.")
    return dict(clients=ctypes, tags=len(tags), meta_tags=len(meta_tags), google_tags=len(google_tags), name=name, id=cid), F


# ------------------------------------------------------------------------------------------------ GA4 events CSV
def _col(header, *names):
    low = [h.strip().lower() for h in header]
    for n in names:
        for i, h in enumerate(low):
            if n in h:
                return i
    return -1


def _num(s):
    try:
        return float(str(s).replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def _decode_text(data):
    if isinstance(data, str):
        return data
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def read_events_csv(data):
    """Parses an event export: GA4 Explore or Reports downloads, Meta Events Manager, Google Ads and other platform tables. Comma, semicolon, tab or pipe separated,
    UTF-8 or UTF-16. Report titles, date ranges and # comment lines above the table are skipped, and total rows are dropped.
    Returns (header, rows) or raises ValueError."""
    text = _decode_text(data)
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if len(lines) < 2:
        raise ValueError("the file has no data rows")
    head = lines[:25]
    delim = max([",", ";", "	", "|"], key=lambda d: max(ln.count(d) for ln in head))
    rows = [r for r in csv.reader(lines, delimiter=delim)]
    widths = collections.Counter(len(r) for r in rows if sum(bool(c.strip()) for c in r) >= 2)
    if not widths:
        raise ValueError("the file has no table with columns")
    modal = max(widths, key=lambda w: (widths[w], w))  # the width most rows share is the table; titles and date lines are narrower
    start = next((i for i, r in enumerate(rows) if len(r) == modal and sum(bool(c.strip()) for c in r) >= 2), 0)
    body = [r for r in rows[start + 1:] if not (r and re.match(r"\s*(grand\s+)?total(?![a-z])", r[0], re.I))]
    return rows[start], body


NONPROD = re.compile(r"(^|[.-])(localhost|127\.0\.0\.1|staging|stage|stg|dev|test|qa|uat|sandbox|preview|netlify|vercel|pages\.dev|herokuapp|ngrok)([.-]|$)|^\d+\.\d+\.\d+\.\d+$", re.I)
RESERVED = ("ga_", "google_", "firebase_")
KEY_EVENTS = {"purchase", "generate_lead", "sign_up", "login", "begin_checkout", "add_to_cart", "submit_application", "form_submit", "lead"}
PII_NAME = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|(?<!\d)\d{10,16}(?!\d)")


def _family(e):
    parts = re.split(r"[_\-\s]+", e.strip().lower())
    return parts[0] if len(parts) > 1 and parts[0] else ""


def analyze_events_csv(data, name="events.csv"):
    """Deep check of a GA4 events export with an event name column and ideally hostname, stream, event count and user columns.
    Looks at naming, personal data in names, event families, runaway events, long tail, hostnames and streams.
    Returns dict(findings, hosts, streams, events, families, total, distinct, name)."""
    header, rows = read_events_csv(data)
    ie, ih, isr = _col(header, "event name", "event_name", "eventname"), _col(header, "hostname", "host name"), _col(header, "stream")
    ic = _col(header, "event count", "eventcount")
    if ic < 0:
        ic = _col(header, "count", "events")
    iu = _col(header, "total users", "users")
    ip = _col(header, "per active user", "per user")
    if ie < 0:
        raise ValueError("no event name column found. Export Events with columns such as Event name, Hostname, Stream name and Event count.")
    F = []
    A = lambda check, status, detail: F.append(_f("GA4", name, name, check, status, detail))  # noqa: E731
    ev_total, ev_users, ev_per = collections.Counter(), collections.Counter(), {}
    by_host, by_stream = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
    for r in rows:
        if len(r) <= ie:
            continue
        e = r[ie].strip()
        if not e or e.lower() in ("total", "grand total"):
            continue
        n = _num(r[ic]) if 0 <= ic < len(r) else 1
        ev_total[e] += n
        if 0 <= iu < len(r):
            ev_users[e] = max(ev_users[e], _num(r[iu]))
        if 0 <= ip < len(r):
            ev_per[e] = max(ev_per.get(e, 0), _num(r[ip]))
        if 0 <= ih < len(r):
            by_host[r[ih].strip() or "(not set)"][e] += n
        if 0 <= isr < len(r):
            by_stream[r[isr].strip() or "(not set)"][e] += n
    if not ev_total:
        raise ValueError("no event rows were found under the header")
    total = sum(ev_total.values())
    A("GA4 events export", "INFO", f"{len(ev_total)} distinct events, {int(total):,} events" + (f", {len(by_host)} hostnames" if by_host else "") + (f", {len(by_stream)} streams" if by_stream else "") +
      ". Top events: " + ", ".join(f"{k} {int(v):,}" for k, v in ev_total.most_common(6)))
    if ih < 0:
        A("Hostnames in export", "INFO", "No hostname column, so events could not be split by site. Add the Hostname dimension and export again.")
    if isr < 0:
        A("Streams in export", "INFO", "No stream column, so events could not be split by data stream. Add the Stream name dimension and export again.")
    groups = by_stream or {"all rows": ev_total}
    for sname, c in groups.items():
        low = sname.lower()
        if any(k in low for k in ("android", "ios", "app")):
            if "screen_view" not in c:
                A("App stream events", "WARN", f"Stream '{sname}' looks like an app stream but has no screen_view events.")
        elif "page_view" not in c:
            A("page_view in export", "FAIL", f"No page_view events in {'stream ' + repr(sname) if by_stream else 'the export'}. Reports of page and session activity will be empty or wrong.")
    if by_host:
        no = [h for h in by_host if NONPROD.search(h)]
        if no:
            A("Non-production hostnames", "WARN", "Test or staging hostnames are sending data into the property: " + ", ".join(f"{h} ({int(sum(by_host[h].values())):,})" for h in no[:8]))
        if "(not set)" in by_host:
            A("Hostnames in export", "WARN", f"{int(sum(by_host['(not set)'].values())):,} events have no hostname (not set). They may come from Measurement Protocol, an app or a server-side tag.")
        bare = {h.removeprefix("www.") for h in by_host}
        if len(bare) < len(by_host):
            A("Hostnames in export", "INFO", "Both the www and non-www host send data, so page paths may be split across two hostnames. Use a hostname filter or a combined view.")
        if len(by_host) > 1:
            A("Hostnames in export", "INFO", "Hostnames sending data: " + ", ".join(f"{h} {int(sum(c.values())):,}" for h, c in sorted(by_host.items(), key=lambda kv: -sum(kv[1].values()))[:10]))
        silent = [h for h, c in by_host.items() if sum(c.values()) >= 1000 and "page_view" not in c and h not in ("(not set)",)]
        if silent and not by_stream:
            A("page_view in export", "WARN", "These hostnames send many events but no page_view: " + ", ".join(silent[:6]) + ". Their pages will be missing from page reports.")
    bad = [e for e in ev_total if e != "(not set)" and not SNAKE.match(e)]
    if bad:
        top_bad = sorted(bad, key=lambda e: -ev_total[e])[:6]
        A("Event naming in export", "WARN", f"{len(bad)} of {len(ev_total)} event names are not lowercase snake_case, for example {', '.join(top_bad)}. GA4 names are case-sensitive, so variants report separately.")
    lower = collections.defaultdict(set)
    for e in ev_total:
        lower[re.sub(r"[\s_\-]+", "_", e.lower())].add(e)
    dup = [v for v in lower.values() if len(v) > 1]
    if dup:
        A("Event naming in export", "WARN", f"{len(dup)} events are split across spellings, for example: " + "; ".join(" / ".join(sorted(v)[:3]) for v in dup[:3]) + ". Merge them into one name.")
    res = [e for e in ev_total if e.startswith(RESERVED)]
    if res:
        A("Reserved event names", "WARN", "Event names use reserved prefixes (ga_, google_, firebase_) and may be dropped: " + ", ".join(res[:6]))
    long = [e for e in ev_total if len(e) > 40]
    if long:
        A("Reserved event names", "WARN", f"{len(long)} event names are over 40 characters, the GA4 limit: {', '.join(x[:50] for x in long[:3])}")
    pii = [e for e in ev_total if PII_NAME.search(e)]
    if pii:
        A("Personal data in event names", "FAIL", f"{len(pii)} event names look like they contain an e-mail address or a long number, for example {pii[0][:3]}***. Event names are stored and cannot be edited out of GA4 later.")
    if len(ev_total) > 500:
        A("Event volume limits", "WARN", f"{len(ev_total)} distinct events. A standard property is documented to accept 500 distinct event names, and reports group the extras under (other), so many of these cannot be used in reports.")
    elif len(ev_total) > 400:
        A("Event volume limits", "INFO", f"{len(ev_total)} distinct events, close to the limit of 500.")
    fam = collections.Counter(_family(e) for e in ev_total if _family(e))
    fam_rows = [[f, n, int(sum(v for e, v in ev_total.items() if _family(e) == f))] for f, n in fam.most_common(15) if n >= 5]
    if fam_rows and len(ev_total) > 100:
        A("Event name families", "WARN", "Many events share a first word, which usually means a value was put into the event name instead of a parameter: " +
          ", ".join(f"{f}_ ({n} variants)" for f, n, _v in fam_rows[:5]) + ". Use one event with a parameter instead.")
    if len(ev_total) >= 20:
        rare = [e for e, v in ev_total.items() if v <= 10]
        if len(rare) / len(ev_total) > 0.3:
            A("Event name families", "INFO", f"{len(rare)} of {len(ev_total)} events fired 10 times or fewer, a long tail that adds clutter and uses up the 500 event limit.")
    runaway = sorted([(e, v) for e, v in ev_per.items() if v >= 50 and ev_total[e] > 1000], key=lambda x: -x[1])[:5]
    if runaway:
        A("Runaway events", "WARN", "Events fired very often per user, which can mean a loop or a trigger on every scroll or timer: " + ", ".join(f"{e} ({v:.0f} per user)" for e, v in runaway))
    if "(not set)" in ev_total:
        A("Event naming in export", "WARN", f"{int(ev_total['(not set)']):,} rows have an event name of (not set).")
    if not KEY_EVENTS & set(ev_total):
        A("Key events in export", "INFO", "None of the common conversion events (" + ", ".join(sorted(KEY_EVENTS)[:5]) + ", ...) appear. Confirm which events are your key events.")
    missing = [e for e in ("session_start", "first_visit", "user_engagement") if e not in ev_total]
    if missing and not any(k in n.lower() for k in ("android", "ios") for n in by_stream):
        A("GA4 events export", "INFO", "Automatic events not seen: " + ", ".join(missing) + ". This is normal if the export covers only some events.")
    summary = [[h, int(sum(c.values())), len(c)] for h, c in sorted(by_host.items(), key=lambda kv: -sum(kv[1].values()))]
    streams = [[s, int(sum(c.values())), len(c)] for s, c in sorted(by_stream.items(), key=lambda kv: -sum(kv[1].values()))]
    return dict(findings=F, hosts=summary, streams=streams, events=ev_total.most_common(25), families=fam_rows, total=int(total), distinct=len(ev_total), name=name)


# ------------------------------------------------------------------------------------------------ Android app package
# Each SDK is looked for with four kinds of signal, because shrinkers (R8, ProGuard) rename classes but cannot rename:
# components named in the manifest, web addresses the SDK talks to, resource keys, and library files inside the package.
# (label, class paths in dex, manifest or resource strings, web hosts in dex, file names)
SDK_SIGNALS = [
    ("Firebase Analytics (GA4)", [b"com/google/firebase/analytics"], ["FirebaseInitProvider", "AppMeasurementService", "AppMeasurementReceiver", "firebase_analytics_collection",
                                                                     "google_analytics_adid_collection", "google_app_id"], [b"app-measurement.com"], ["firebase-analytics", "play-services-measurement"]),
    ("Crashlytics", [b"com/google/firebase/crashlytics"], ["CrashlyticsRegistrar", "firebase_crashlytics_collection"], [b"crashlyticsreports-pa.googleapis.com", b"firebase-settings.crashlytics.com"], ["firebase-crashlytics"]),
    ("Google Mobile Ads", [b"com/google/android/gms/ads"], ["com.google.android.gms.ads.APPLICATION_ID", "AdActivity", "MobileAdsInitProvider"], [b"googleads.g.doubleclick.net", b"pagead2.googlesyndication.com"], ["play-services-ads"]),
    ("Tag Manager for Android", [b"com/google/android/gms/tagmanager"], ["TagManagerService", "TagManagerPreviewActivity"], [b"googletagmanager.com"], ["play-services-tagmanager"]),
    ("Meta App Events", [b"com/facebook/appevents"], ["com.facebook.sdk.ApplicationId", "FacebookActivity", "FacebookContentProvider"], [b"graph.facebook.com"], ["facebook-core"]),
    ("AppsFlyer", [b"com/appsflyer"], ["com.appsflyer", "appsflyer"], [b"appsflyer.com"], ["appsflyer"]),
    ("Adjust", [b"com/adjust/sdk"], ["com.adjust.sdk", "adjust_config"], [b"adjust.com", b"adjust.io"], ["adjust"]),
    ("Branch", [b"io/branch"], ["io.branch.referral", "io.branch.sdk.BranchKey"], [b"branch.io"], ["branch"]),
    ("Singular", [b"com/singular"], ["com.singular.sdk"], [b"singular.net"], ["singular"]),
    ("Kochava", [b"com/kochava"], ["com.kochava"], [b"kochava.com"], ["kochava"]),
    ("CleverTap", [b"com/clevertap"], ["com.clevertap", "CLEVERTAP_ACCOUNT_ID"], [b"clevertap-prod.com", b"wzrkt.com"], ["clevertap"]),
    ("MoEngage", [b"com/moengage"], ["com.moengage", "MOE_"], [b"moengage.com"], ["moengage"]),
    ("WebEngage", [b"com/webengage"], ["com.webengage", "com.webengage.sdk"], [b"webengage.com"], ["webengage"]),
    ("Braze", [b"com/braze", b"com/appboy"], ["com.braze", "com.appboy"], [b"braze.com", b"appboy.com"], ["braze", "appboy"]),
    ("OneSignal", [b"com/onesignal"], ["com.onesignal"], [b"onesignal.com"], ["onesignal"]),
    ("Mixpanel", [b"com/mixpanel"], ["com.mixpanel"], [b"api.mixpanel.com"], ["mixpanel"]),
    ("Amplitude", [b"com/amplitude"], ["com.amplitude"], [b"api.amplitude.com", b"api2.amplitude.com"], ["amplitude"]),
    ("Segment", [b"com/segment/analytics"], ["com.segment"], [b"api.segment.io", b"cdn-settings.segment.com"], ["segment"]),
    ("Sentry", [b"io/sentry"], ["io.sentry"], [b"sentry.io"], ["sentry"]),
]
CONSENT_SIGNALS = [
    ("Google User Messaging Platform", [b"com/google/android/ump"], ["com.google.android.ump"], [b"fundingchoicesmessages.google.com"], ["user-messaging-platform"]),
    ("OneTrust", [b"com/onetrust"], ["com.onetrust"], [b"cdn.cookielaw.org", b"onetrust.com"], ["onetrust"]),
    ("Usercentrics", [b"com/usercentrics"], ["com.usercentrics"], [b"usercentrics.eu"], ["usercentrics"]),
    ("Cookiebot", [b"com/cookiebot"], ["com.cookiebot"], [b"cookiebot.com"], ["cookiebot"]),
    ("Didomi", [b"io/didomi"], ["io.didomi"], [b"didomi.io"], ["didomi"]),
    ("Sourcepoint", [b"com/sourcepoint"], ["com.sourcepoint"], [b"sourcepoint"], ["sourcepoint"]),
]
DANGEROUS = {"READ_SMS": "reads text messages", "RECEIVE_SMS": "receives text messages", "READ_CONTACTS": "reads contacts", "READ_CALL_LOG": "reads the call log",
             "ACCESS_FINE_LOCATION": "precise location", "ACCESS_BACKGROUND_LOCATION": "location in the background", "RECORD_AUDIO": "records audio",
             "READ_PHONE_STATE": "reads phone identity", "GET_ACCOUNTS": "lists device accounts", "READ_EXTERNAL_STORAGE": "reads shared storage",
             "SYSTEM_ALERT_WINDOW": "draws over other apps", "REQUEST_INSTALL_PACKAGES": "installs other apps"}
MAX_ENTRY = 120 * 1024 * 1024
DEX_NAME = re.compile(r"(?:^|/)classes\d*\.dex$")


def _len8(d, p):
    n = d[p]
    p += 1
    if n & 0x80:
        n = ((n & 0x7F) << 8) | d[p]
        p += 1
    return n, p


def _pool(data, pos):
    """Strings of the string pool chunk starting at pos."""
    _t, _hs, _size, count, _styles, flags, start, _sst = struct.unpack_from("<HHIIIIII", data, pos)
    if count > 400000:
        return []
    utf8 = bool(flags & 0x100)
    offs = struct.unpack_from(f"<{count}I", data, pos + 28)
    out = []
    for o in offs:
        p = pos + start + o
        try:
            if utf8:
                _n, p = _len8(data, p)
                bl, p = _len8(data, p)
                out.append(data[p:p + bl].decode("utf-8", errors="replace"))
            else:
                n = struct.unpack_from("<H", data, p)[0]
                p += 2
                if n & 0x8000:
                    n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
                    p += 2
                out.append(data[p:p + n * 2].decode("utf-16le", errors="replace"))
        except (struct.error, IndexError):
            out.append("")
    return out


def parse_manifest(data):
    """Walks an Android binary manifest. Returns dict(strings, elements) where elements is a list of (depth, tag, {attribute: value}).
    Returns empty lists if the data is not binary XML."""
    out = dict(strings=[], elements=[])
    try:
        if struct.unpack_from("<H", data, 0)[0] != 0x0003:
            return out
        pos = struct.unpack_from("<H", data, 2)[0]
        strings, depth = [], 0
        while pos + 8 <= len(data):
            typ, hs, size = struct.unpack_from("<HHI", data, pos)
            if size < 8:
                break
            if typ == 0x0001:
                strings = _pool(data, pos)
                out["strings"] = strings
            elif typ == 0x0102 and strings:
                _line, _cm, _ns, name, _astart, _asize, acount = struct.unpack_from("<IIIIHHH", data, pos + 8)
                attrs = {}
                base = pos + 16 + 20
                for k in range(acount):
                    ans, an, raw, _sz, _r0, dt, dd = struct.unpack_from("<IIIHBBI", data, base + k * 20)
                    key = strings[an] if an < len(strings) else ""
                    if raw != 0xFFFFFFFF and raw < len(strings):
                        val = strings[raw]
                    elif dt == 0x12:
                        val = dd != 0
                    elif dt in (0x10, 0x11):
                        val = dd
                    else:
                        val = dd
                    attrs[key] = val
                out["elements"].append((depth, strings[name] if name < len(strings) else "", attrs))
                depth += 1
            elif typ == 0x0103:
                depth = max(0, depth - 1)
            pos += size
    except (struct.error, IndexError):
        pass
    return out


def _axml_strings(data):
    return parse_manifest(data)["strings"]


def _pb_strings(data):
    """Readable strings from a protobuf manifest (the .aab format): names are stored as plain UTF-8."""
    return sorted({m.decode("ascii") for m in re.findall(rb"[A-Za-z][A-Za-z0-9_.]{5,120}", data)})


def _detect(table, dex, strings_blob, names_blob):
    """[(label, [how it was seen])] for one signal table. Class names are the weakest signal because shrinkers rename them."""
    out = []
    for label, classes, manifest, hosts, files in table:
        how = []
        if any(c in dex for c in classes):
            how.append("class names")
        if any(m.encode() in strings_blob for m in manifest):
            how.append("manifest or resources")
        if any(h in dex for h in hosts):
            how.append("server address")
        if any(f in names_blob for f in files):
            how.append("library file")
        if how:
            out.append((label, how))
    return out


def _obfuscation(dex_first):
    """Share of class descriptors with one or two letter package parts, such as La/b/c;. High means a shrinker renamed the classes."""
    desc = re.findall(rb"L[A-Za-z0-9_$/]{3,60};", dex_first[:3_000_000])[:40000]
    if len(desc) < 200:
        return 0.0
    short = sum(1 for d in desc if re.match(rb"L(?:[a-z]{1,2}/){2,}", d))
    return short / len(desc)


def _app_id(blobs):
    for b in blobs:
        i = b.find(b":android:")
        tries = 0
        while i != -1 and tries < 20:
            seg = b[max(0, i - 16):i + 40]
            m = re.search(rb"\d{9,14}:android:[0-9a-f]{12,}", seg)
            if m:
                return m.group(0).decode()
            i = b.find(b":android:", i + 9)
            tries += 1
        u = b.find(":\x00a\x00n\x00d\x00r\x00o\x00i\x00d\x00:\x00".encode("latin-1"))
        if u != -1:
            seg = b[max(0, u - 40):u + 90].replace(b"\x00", b"")
            m = re.search(rb"\d{9,14}:android:[0-9a-f]{12,}", seg)
            if m:
                return m.group(0).decode()
    return ""


def _flag(attrs, key):
    v = attrs.get(key)
    return v if isinstance(v, bool) else (str(v).lower() == "true" if v is not None else None)


def analyze_apk(data, name="app.apk"):
    """Static review of an Android app package (.apk, .xapk, .apks or .aab) for measurement, privacy and release safety: SDKs, permissions,
    Google app ID, consent library, debuggable and clear-text flags, exported components, deep links. Reads the zip only, nothing is run.
    Detection uses several signals so renamed (obfuscated) classes do not hide SDKs."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ValueError("the file is not an APK (not a valid zip archive)") from e
    archives = [z]
    inner = [n for n in z.namelist() if n.lower().endswith(".apk")]
    kind = "apk"
    if "AndroidManifest.xml" not in z.namelist():
        if inner:  # .xapk or .apks bundle: read every split, the manifest comes from the base
            kind = "bundle"
            archives = []
            for n in inner:
                try:
                    archives.append(zipfile.ZipFile(io.BytesIO(z.read(n))))
                except (zipfile.BadZipFile, RuntimeError):
                    continue
            if not archives:
                raise ValueError("no readable APK inside this bundle")
        elif "base/manifest/AndroidManifest.xml" in z.namelist():
            kind = "aab"
        else:
            raise ValueError("no AndroidManifest.xml inside: this is not an Android app package")
    names, dex_parts, arsc_parts = [], [], []
    man = dict(strings=[], elements=[])
    pb_strings = []
    for a in archives:
        for n in a.namelist():
            names.append(n)
            info = a.getinfo(n)
            if info.file_size > MAX_ENTRY:
                continue
            if DEX_NAME.search(n):
                dex_parts.append(a.read(n))
            elif n == "resources.arsc":
                arsc_parts.append(a.read(n))
            elif n == "AndroidManifest.xml":
                m = parse_manifest(a.read(n))
                if (len(m["elements"]), len(m["strings"])) > (len(man["elements"]), len(man["strings"])):
                    man = m
            elif n == "base/manifest/AndroidManifest.xml":
                pb_strings += _pb_strings(a.read(n))
    strings = man["strings"] or pb_strings
    els = man["elements"]
    dex = b"\n".join(dex_parts)
    arsc = b"\n".join(arsc_parts)
    blob = "\n".join(strings).encode("utf-8", errors="replace") + b"\n" + arsc + b"\n" + arsc.replace(b"\x00", b"")
    names_blob = "\n".join(names).lower()
    # manifest facts
    root = next((a for d, t, a in els if t == "manifest"), {})
    sdk = next((a for d, t, a in els if t == "uses-sdk"), {})
    app = next((a for d, t, a in els if t == "application"), {})
    pkg = str(root.get("package") or "") or next((s for s in strings if re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*){2,}", s)
                                                  and not s.startswith(("android.", "androidx.", "com.android.", "com.google.android.gms.", "com.google.firebase."))), "")
    perms = sorted({str(a.get("name")) for d, t, a in els if t in ("uses-permission", "uses-permission-sdk-23", "uses-permission-sdk-m") and a.get("name")}
                   or {s for s in strings if s.startswith(("android.permission.", "com.google.android.gms.permission."))})
    meta = {str(a.get("name")): a.get("value", a.get("resource")) for d, t, a in els if t == "meta-data" and a.get("name")}
    comps = [(t, str(a.get("name", "")), a) for d, t, a in els if t in ("activity", "activity-alias", "service", "receiver", "provider")]
    has_filter = set()
    cur = None
    for d, t, a in els:
        if t in ("activity", "activity-alias", "service", "receiver", "provider"):
            cur = str(a.get("name", ""))
        elif t == "intent-filter" and cur:
            has_filter.add(cur)
    exported = [n for t, n, a in comps if (_flag(a, "exported") is True or (_flag(a, "exported") is None and n in has_filter)) and not a.get("permission")]
    schemes = sorted({f"{a.get('scheme')}://{a.get('host', '')}" for d, t, a in els if t == "data" and a.get("scheme") and a.get("scheme") not in ("http", "https", "content", "file", "*")})
    web_links = sorted({str(a.get("host")) for d, t, a in els if t == "data" and a.get("scheme") in ("http", "https") and a.get("host")})
    sdk_hits = _detect(SDK_SIGNALS, dex, blob, names_blob)
    con_hits = _detect(CONSENT_SIGNALS, dex, blob, names_blob)
    found = [lab for lab, _h in sdk_hits]
    consent = [lab for lab, _h in con_hits]
    obf = _obfuscation(dex_parts[0] if dex_parts else b"")
    app_id = _app_id([arsc, dex])
    has_services = any(n.endswith("google-services.json") for n in names)
    ad_id = "com.google.android.gms.permission.AD_ID" in perms
    flags = {k: v for k, v in meta.items() if k.startswith(("firebase_analytics_collection", "google_analytics_adid", "google_analytics_default_allow", "firebase_crashlytics_collection",
                                                            "firebase_messaging_auto_init", "google_analytics_automatic_screen_reporting"))}
    cleartext_cfg = any("network_security_config" in n for n in names)
    ver = f"{root.get('versionName', '')} (code {root.get('versionCode', '')})" if root.get("versionName") or root.get("versionCode") else ""
    min_sdk, tgt_sdk = sdk.get("minSdkVersion"), sdk.get("targetSdkVersion")
    F = []
    A = lambda check, status, detail: F.append(_f("APP", pkg or name, pkg or name, check, status, detail))  # noqa: E731
    A("App package", "INFO", f"{pkg or 'package name not found'}{' ' + ver if ver else ''}; {kind}, {len(names)} files, {len(data) / 1e6:.1f} MB, {len(dex_parts)} dex file(s), "
      f"{len(comps)} components (activities, services, receivers, providers)" + (f"; class names look shrunk or obfuscated ({obf:.0%} renamed), so SDKs were identified from manifest entries, server addresses and library files too" if obf > 0.3 else ""))
    if els:
        if _flag(app, "debuggable") is True:
            A("App debuggable", "FAIL", "The application is marked debuggable. Anyone can attach a debugger and read app data. A release build must not be debuggable (this may be a test build).")
        elif app:
            A("App debuggable", "PASS", "The app is not debuggable.")
        if _flag(app, "usesCleartextTraffic") is True:
            A("Clear-text traffic", "WARN", "The manifest allows plain http traffic (usesCleartextTraffic is true), so data can be read on the network.")
        elif app:
            A("Clear-text traffic", "PASS", "The manifest does not enable clear-text traffic" + ("" if cleartext_cfg else " and no network security config overrides it") + ".")
        if _flag(app, "allowBackup") is True:
            A("App backup", "INFO", "allowBackup is true, so app data can be copied out with a backup. Turn it off if the app stores sensitive data.")
        if isinstance(tgt_sdk, int):
            A("Target SDK", "WARN" if tgt_sdk < 33 else "INFO", f"targetSdkVersion {tgt_sdk}, minSdkVersion {min_sdk}. Google Play expects a recent target level for new and updated apps" + ("; this one is old." if tgt_sdk < 33 else "."))
        if exported:
            A("Exported components", "WARN" if len(exported) > 8 else "INFO", f"{len(exported)} components can be started by other apps without a permission: " + ", ".join(sorted(x.rsplit('.', 1)[-1] for x in exported)[:10]))
        dev = [h for h in web_links if NONPROD.search(h)]
        if dev:
            A("Test addresses in app", "WARN", "The manifest handles links for test or development hosts: " + ", ".join(dev[:6]) + ". Remove them from a release build.")
        if schemes or web_links:
            A("Deep links", "INFO", ("Custom schemes: " + ", ".join(schemes[:8]) + ". " if schemes else "") + ("Web link hosts: " + ", ".join(web_links[:8]) if web_links else ""))
    how = {lab: h for lab, h in sdk_hits}
    fb = how.get("Firebase Analytics (GA4)")
    off = flags.get("firebase_analytics_collection_enabled") is False or flags.get("firebase_analytics_collection_deactivated") is True
    if fb:
        A("Firebase Analytics SDK", "WARN" if off else "PASS", "The Google Analytics for Firebase library is bundled (seen in: " + ", ".join(fb) + ")."
          + (" But the manifest switches collection off, so no data is sent until the app turns it on." if off else ""))
    else:
        A("Firebase Analytics SDK", "WARN", "No sign of Google Analytics for Firebase was found in class names, manifest, server addresses or library files, so the app most likely sends no GA4 data."
          + (" The classes are renamed, which makes this less certain." if obf > 0.3 else ""))
    if app_id:
        A("Google app ID in app", "PASS", f"Firebase app ID {app_id[:12]}... is built in, so the app can be linked to a GA4 app stream.")
    elif fb:
        A("Google app ID in app", "WARN", "The Firebase library is present but no google_app_id was found" + (" (google-services.json is in the package)." if has_services else "."))
    others = [s for s in found if s not in ("Firebase Analytics (GA4)", "Crashlytics", "Tag Manager for Android")]
    A("Analytics SDKs bundled", "WARN" if len(others) >= 4 else "INFO",
      ("; ".join(f"{lab} ({', '.join(h)})" for lab, h in sdk_hits) if sdk_hits else "none found")
      + (f". {len(others)} third-party SDKs besides Firebase can multiply data collection." if len(others) >= 4 else ""))
    if ad_id:
        A("Advertising ID permission", "INFO", "The app declares the AD_ID permission. Make sure the Play Console data safety form says the app collects the advertising ID.")
    elif any(s in found for s in ("Google Mobile Ads", "AppsFlyer", "Adjust", "Meta App Events", "Singular", "Kochava", "Branch")):
        A("Advertising ID permission", "WARN", "Advertising or attribution SDKs are present but the AD_ID permission is not declared, so on Android 13 and above they receive zeros instead of the advertising ID.")
    risky = [f"{p.rsplit('.', 1)[-1]} ({DANGEROUS[p.rsplit('.', 1)[-1]]})" for p in perms if p.rsplit(".", 1)[-1] in DANGEROUS]
    A("Sensitive permissions", "WARN" if len(risky) >= 3 else "INFO" if risky else "PASS", ", ".join(risky) if risky else "No high-risk permissions were declared.")
    if found and not consent:
        A("App consent library", "WARN", "Analytics SDKs are present but no consent library (Google UMP, OneTrust, Usercentrics, Cookiebot, Didomi, Sourcepoint) was found. Check how consent is collected and passed to Firebase.")
    elif consent:
        A("App consent library", "PASS", "; ".join(f"{lab} ({', '.join(h)})" for lab, h in con_hits))
    if flags:
        A("App analytics collection flags", "INFO", "The manifest sets: " + ", ".join(f"{k}={v}" for k, v in sorted(flags.items())))
    if not cleartext_cfg and not els:
        A("Network security config", "INFO", "No network security config file was found. Check whether the app allows plain http traffic.")
    facts = dict(package=pkg, version=ver, size_mb=round(len(data) / 1e6, 1), permissions=perms, sdks=found, consent=consent, app_id=app_id, name=name, obfuscated=round(obf, 2),
                 target_sdk=tgt_sdk, min_sdk=min_sdk, debuggable=_flag(app, "debuggable"), exported=len(exported), deep_links=schemes + web_links)
    return dict(findings=F, facts=facts)


# ------------------------------------------------------------------------------------------------ recorded journey (HAR)
def _iso_ms(t):
    try:
        return datetime.datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp() * 1000
    except ValueError:
        return 0.0


def analyze_har(data, name="journey.har"):
    """A browser recording (HAR file from DevTools: Network, Save all as HAR) of a full journey, such as search, cart, checkout and thank-you.
    It is turned into the same capture shape the live audit produces, so every check, the media view and the CLM view can read it.
    Returns dict(name, requests, pages, cap, an, findings)."""
    try:
        har = json.loads(_decode_text(data))
        entries = har["log"]["entries"]
    except (ValueError, KeyError, TypeError):
        raise ValueError("this is not a HAR file (use Save all as HAR with content, from the browser's Network tab)") from None
    if not entries:
        raise ValueError("the recording has no requests")
    entries = entries[:20000]
    from . import pageanalysis, techdb
    t0 = _iso_ms(entries[0].get("startedDateTime"))
    first_host = urlparse(entries[0]["request"]["url"]).hostname or ""
    reg0 = techdb.registrable(first_host)
    reqs, cookies, docs, seen_ck = [], [], [], set()
    doc_headers = {}
    for e in entries:
        rq, rs = e.get("request", {}), e.get("response", {})
        url = rq.get("url", "")
        if not url.startswith(("http://", "https://")):
            continue
        host = (urlparse(url).hostname or "").lower()
        mime = ((rs.get("content") or {}).get("mimeType") or "").split(";")[0].lower()
        status = int(rs.get("status") or 0)
        rtype = (e.get("_resourceType") or "").capitalize() or ("Document" if mime == "text/html" else "Other")
        start = max(0.0, _iso_ms(e.get("startedDateTime")) - t0)
        hdrs = {str(h.get("name", "")).lower(): str(h.get("value", ""))[:600] for h in rs.get("headers", [])}
        rec = dict(id=str(len(reqs)), url=url, host=host, method=rq.get("method", "GET"), type=rtype, status=status or None, mime=mime,
                   post=((rq.get("postData") or {}).get("text") or "")[:4000], phase="load", start_ms=start, end_ms=start + max(0.0, float(e.get("time") or 0)),
                   encoded_size=max(0, int(rs.get("_transferSize") or rs.get("bodySize") or 0)), resp_headers=hdrs, third_party=techdb.registrable(host) != reg0,
                   error=(rs.get("_error") or e.get("_error") or "") if status == 0 else "", blocked_reason="", initiator_url="", initiator_type="",
                   protocol=str(rs.get("httpVersion", "")))
        reqs.append(rec)
        for c in (rq.get("cookies") or []) + (rs.get("cookies") or []):
            if c.get("name") and c["name"] not in seen_ck:
                seen_ck.add(c["name"])
                cookies.append(dict(name=c["name"], domain=c.get("domain") or host, path=c.get("path", "/"), expires=-1, secure=bool(c.get("secure")),
                                    httpOnly=bool(c.get("httpOnly")), sameSite=c.get("sameSite", "")))
        dest = next((str(h.get("value", "")).lower() for h in rq.get("headers", []) if str(h.get("name", "")).lower() == "sec-fetch-dest"), "")
        if mime == "text/html" and (dest == "document" or (not dest and rtype in ("Document", "Other"))) and status and status < 400 and rq.get("method", "GET") == "GET" and "sw_iframe" not in url:
            docs.append(url)
            if not doc_headers:
                doc_headers = hdrs
    if not reqs:
        raise ValueError("the recording has no web requests")
    final = docs[-1] if docs else reqs[0]["url"]
    cap = dict(url=reqs[0]["url"], final_url=final, status=200, requests=reqs, cookies=cookies, console=[], errors=[], csp=[], datalayer=[], doc_headers=doc_headers,
               html="", title="", scripts=[], globals={}, perf={}, consent={}, links=[], meta={}, dom={}, lang="", requests_dropped=0)
    try:
        an = pageanalysis.analyze(cap)
        findings = pageanalysis.to_findings(cap, an)
    except Exception:  # noqa: BLE001  a recording the full analysis cannot read is still useful to the media and CLM views
        an, findings = dict(page_host=first_host, hits=pageanalysis.parse_hits(reqs), datalayer_events={}), []
    pages = list(dict.fromkeys(docs))[:80]
    q = har_quality(reqs, cookies, pages, name)
    return dict(name=name, requests=len(reqs), pages=pages, cap=cap, an=an, findings=findings + q["findings"], quality=q)


def har_quality(reqs, cookies, pages, name="recording"):
    """How good a recording is for the audit: which funnel stages it reached and what is missing from it (request bodies, cookies)."""
    stages = set()
    for u in pages:
        stages |= set(stages_of(u))
    missing = [n for n, _rx in _JOURNEY_RX if n not in stages]
    posts = [r for r in reqs if r.get("method") == "POST"]
    bodies = [r for r in posts if r.get("post")]
    F = []

    def A(check, status, detail):
        F.append(dict(scope="PAGE", account=name, entity=name, entity_id=name, check=check, status=status, detail=detail))

    A("Recording coverage", "PASS" if len(stages) >= 5 else "WARN" if len(stages) < 3 else "INFO",
      f"{len(pages)} page(s) and {len(stages)} of {len(JOURNEY)} journey stages were recorded. " + (f"Not recorded: {', '.join(missing)}." if missing else "Every stage was recorded."))
    if len(posts) >= 5 and len(bodies) < 0.2 * len(posts):
        A("Recording request bodies", "WARN", f"{len(posts)} POST requests have no body in the recording, so events sent in the body (GA4 batches, TikTok, Snap, Meta server calls) cannot be read. "
          "Record again with request content included.")
    if not cookies:
        A("Recording cookies", "INFO", "No cookies were recorded. Chrome leaves them out unless 'Allow to generate HAR with sensitive data' is chosen when saving, so click-ID and consent cookies cannot be checked.")
    return dict(pages=len(pages), stages=sorted(stages), missing=missing, posts=len(posts), bodies=len(bodies), cookies=len(cookies), findings=F)


# ------------------------------------------------------------------------------------------------ platform event exports (server-side visibility)
_SRC_WORDS = (("server", "server"), ("conversions api", "server"), ("capi", "server"), ("offline", "server"), ("import", "server"), ("crm", "server"), ("api", "server"),
              ("browser", "browser"), ("pixel", "browser"), ("website", "browser"), ("web", "browser"), ("tag", "browser"), ("app", "app"), ("sdk", "app"), ("phone", "phone"))
_EVENT_COLS = ("event name", "event_name", "conversion action name", "conversion action", "conversion name", "custom conversion", "action name", "event", "action", "name", "conversion", "metric")
_COUNT_COLS = ("event count", "events received", "total events", "all conversions", "conversions", "received", "count", "events", "volume", "total", "value", "number")
_SRC_COLS = ("data source", "event source", "connection method", "conversion source", "source", "connection", "method", "integration", "channel", "type")


def _is_num(x):
    x = str(x).strip().replace(",", "").replace("%", "")
    return bool(re.fullmatch(r"-?\d+(\.\d+)?[kKmM]?", x))


def _to_num(x):
    x = str(x).strip().replace(",", "").replace("%", "")
    mult = {"k": 1e3, "m": 1e6}.get(x[-1:].lower(), 1)
    try:
        return float(x.rstrip("kKmM")) * mult
    except ValueError:
        return 0.0


def _pick(header, names, exclude=()):
    low = [h.strip().lower() for h in header]
    for n in names:
        for i, h in enumerate(low):
            if i not in exclude and (h == n or n in h):
                return i
    return -1


def analyze_platform_csv(data, name="platform.csv"):
    """An export from an ad platform's own event screen (Meta Events Manager, Google Ads conversions, TikTok, Pinterest, LinkedIn and others).
    It accepts a long layout (event, source, count), a wide layout (one count column per source, such as Browser and Server) and, when the headers are
    unusual, works the columns out from the values. Returns dict(name, platform, findings, events, by_source, both, server_only, browser_only, notes)."""
    header, rows = read_events_csv(data)
    header = [h.strip() for h in header]
    notes = []
    ncol = len(header)
    rows = [r for r in rows if len(r) >= 2 and any(c.strip() for c in r)]
    if not rows:
        raise ValueError("no data rows")
    ie = _pick(header, _EVENT_COLS)
    wide = [i for i, h in enumerate(header) if i != ie and re.search(r"browser|server|pixel|api|offline|app\b|web", h, re.I) and sum(_is_num(r[i]) for r in rows[:30] if len(r) > i) >= 1]
    isr = _pick(header, _SRC_COLS, exclude=(ie,)) if not wide else -1
    ic = -1 if wide else _pick(header, _COUNT_COLS, exclude=(ie, isr))
    if ie < 0 or (ic < 0 and not wide):  # unusual headers: read the values instead
        textcols = [i for i in range(ncol) if sum(not _is_num(r[i]) for r in rows[:30] if len(r) > i) > len(rows[:30]) * 0.6]
        numcols = [i for i in range(ncol) if sum(_is_num(r[i]) for r in rows[:30] if len(r) > i) > len(rows[:30]) * 0.6]
        if ie < 0 and textcols:
            ie = textcols[0]
            notes.append(f"Event column taken as '{header[ie]}' from its values.")
        if ic < 0 and not wide and numcols:
            ic = numcols[-1] if numcols[-1] != ie else numcols[0]
            notes.append(f"Count column taken as '{header[ic]}' from its values.")
        if isr < 0 and not wide:
            cand = [i for i in textcols if i != ie and len({r[i].strip().lower() for r in rows[:60] if len(r) > i}) <= 6]
            if cand:
                isr = cand[0]
                notes.append(f"Source column taken as '{header[isr]}' from its values.")
    if ie < 0 or (ic < 0 and not wide):
        raise ValueError("could not find an event or conversion name column and a number column; the first row should name the columns")
    low = " ".join(header).lower() + " " + name.lower() + " " + " ".join(r[ie].lower() for r in rows[:20] if len(r) > ie)
    plat = ("Meta" if any(k in low for k in ("meta", "facebook", "events manager", "addtocart", "initiatecheckout", "completeregistration", "pixel", "deduplicated", "connection method")) else
            "TikTok" if "tiktok" in low else "Pinterest" if "pinterest" in low else "LinkedIn" if "linkedin" in low else
            "Google Ads" if any(k in low for k in ("google", "conversion action", "ads", "all conv")) else "Ad platform")
    ev = collections.defaultdict(collections.Counter)
    alt = [ic] + [i for i, h in enumerate(header) if i not in (ic, ie, isr) and re.search(r"all conv|conversions|events|count|received", h, re.I) and not re.search(r"value|rate|cost|per|%|status", h, re.I)]

    def src_of(t):
        t = str(t).strip().lower()
        return next((v for k, v in _SRC_WORDS if k in t), t[:20] or "unknown")

    for r in rows:
        if len(r) <= ie:
            continue
        e = r[ie].strip()
        if not e:
            continue
        if wide:
            for i in wide:
                if len(r) > i and _is_num(r[i]):
                    ev[e][src_of(header[i])] += _to_num(r[i])
        else:
            cell = next((r[i] for i in alt if len(r) > i and _is_num(r[i])), None)  # the main count, or another count column when it is "--"
            if cell is not None:
                ev[e][src_of(r[isr]) if isr >= 0 and len(r) > isr else "unknown"] += _to_num(cell)
    if not ev:
        raise ValueError("no events with numbers were found")
    idup = _pick(header, ("dedup",))
    iq = _pick(header, ("match quality", "emq"))
    F, host = [], name
    tot = collections.Counter()
    for c in ev.values():
        tot.update(c)
    has_src = set(tot) - {"unknown"}
    both = sorted(e for e, c in ev.items() if c.get("server") and c.get("browser"))
    srv_only = sorted(e for e, c in ev.items() if c.get("server") and not c.get("browser") and not c.get("app"))
    brw_only = sorted(e for e, c in ev.items() if c.get("browser") and not c.get("server"))
    if has_src:
        F.append(_f("PAGE", host, host, f"{plat} server-side events", "PASS" if tot.get("server") else "WARN",
                    f"{int(tot.get('server', 0)):,} server events and {int(tot.get('browser', 0)):,} browser events in the export." if tot.get("server") else
                    f"No server-side events are in the export (browser {int(tot.get('browser', 0)):,}). Without them, ad blockers and browser limits cost conversions."))
        if brw_only:
            F.append(_f("PAGE", host, host, f"{plat} events with no server copy", "WARN" if len(brw_only) > len(both) else "INFO",
                        f"{len(brw_only)} event(s) arrive only from the browser: {', '.join(brw_only[:8])}. Add server copies for the conversion events."))
        if both:
            F.append(_f("PAGE", host, host, f"{plat} browser and server overlap", "INFO",
                        f"{len(both)} event(s) arrive from both browser and server: {', '.join(both[:8])}. Confirm each shares an event ID, or they are counted twice."))
    else:
        notes.append("The file has no source column (browser or server), so server-side events cannot be told apart. Export the table with the connection method.")
    if idup >= 0:
        vals = [_to_num(r[idup]) for r in rows if len(r) > idup and _is_num(r[idup])]
        if vals:
            avg = sum(vals) / len(vals)
            F.append(_f("PAGE", host, host, f"{plat} deduplication rate", "WARN" if avg < 50 else "PASS", f"Average deduplication {avg:.0f} percent across the events listed."))
    if iq >= 0:
        q = [_to_num(r[iq]) for r in rows if len(r) > iq and _is_num(r[iq])]
        if q:
            F.append(_f("PAGE", host, host, f"{plat} event match quality", "WARN" if min(q) < 6 else "PASS", f"Lowest match quality {min(q):g} out of 10 (6 is the usual bar)."))
    events = [[e, int(sum(c.values())), ", ".join(f"{k} {int(v):,}" for k, v in c.items())] for e, c in sorted(ev.items(), key=lambda x: -sum(x[1].values()))]
    return dict(name=name, platform=plat, findings=F, events=events, by_source={k: int(v) for k, v in tot.items()}, both=both, server_only=srv_only, browser_only=brw_only, notes=notes)
