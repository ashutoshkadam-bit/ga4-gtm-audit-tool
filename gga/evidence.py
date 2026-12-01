"""Extra evidence a person can hand to the audit: a sitemap, Tag Manager exports, a GA4 events CSV and an Android APK.

Everything here reads data and never runs it. The APK is opened as a zip archive and scanned for text, nothing inside it is executed.
Findings use the same dict shape as the rest of the tool: scope, account, entity, entity_id, check, status, detail.
"""
import collections
import csv
import html
import io
import re
import struct
import zipfile
import zlib
from urllib.parse import urljoin, urlparse

from . import gtmexport, site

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


def pick_pages(urls, mode="templates", n=10):
    """Which addresses to audit. mode 'templates': the home page plus one page per template, biggest groups first (n at most).
    mode 'all': the first n addresses (up to MAX_PAGES). Returns (urls, note)."""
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
    findings, inv = gtmexport.audit(data, account=filename or "(exported file)")
    tags = [dict(name=t.get("name", ""), type=t.get("type", ""), label=t.get("type", "tag"), paused=bool(t.get("paused"))) for t in v.get("tag", [])]
    cid = info.get("publicId") or info.get("name") or filename or "export"
    ids = collections.defaultdict(list)
    for tok in (inv.get("ids") or "").split():
        key = "ga4" if tok.startswith("G-") else "aw" if tok.startswith("AW-") else "ua" if tok.startswith("UA-") else "other"
        ids[key].append(tok)
    events = sorted({p.get("value", "") for t in v.get("trigger", []) for f in (t.get("customEventFilter") or [])
                     for p in f.get("parameter", []) if p.get("key") == "arg1" and p.get("value")})
    cont = dict(id=cid, name=info.get("name", ""), source="exported file", version=str(v.get("containerVersionId", "")), tags=tags,
                triggers=v.get("trigger", []), variables=v.get("variable", []), ids=dict(ids), events=events,
                counts=dict(tags=len(tags), triggers=len(v.get("trigger", [])), variables=len(v.get("variable", []))), notes=[])
    return findings, cont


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


def read_events_csv(data):
    """Parses a GA4 export (Explore or Reports download, with # comment lines). Returns (header, rows) or raises ValueError."""
    text = data.decode("utf-8-sig", errors="replace") if isinstance(data, bytes) else data
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if len(lines) < 2:
        raise ValueError("the file has no data rows")
    rows = list(csv.reader(lines))
    return rows[0], rows[1:]


NONPROD = re.compile(r"(^|[.-])(localhost|127\.0\.0\.1|staging|stage|stg|dev|test|qa|uat|sandbox|preview|netlify|vercel|pages\.dev|herokuapp|ngrok)([.-]|$)|^\d+\.\d+\.\d+\.\d+$", re.I)
RESERVED = ("ga_", "google_", "firebase_")
KEY_EVENTS = {"purchase", "generate_lead", "sign_up", "login", "begin_checkout", "add_to_cart", "submit_application", "form_submit", "lead"}


def analyze_events_csv(data, name="events.csv"):
    """Checks a GA4 events export that has an event name column and ideally hostname, stream and event count columns.
    Returns dict(findings, summary rows, columns, totals)."""
    header, rows = read_events_csv(data)
    ie, ih, isr, ic = _col(header, "event name", "event_name", "eventname"), _col(header, "hostname", "host name"), _col(header, "stream"), _col(header, "event count", "eventcount", "count", "events")
    if ie < 0:
        raise ValueError("no event name column found. Export Events with columns such as Event name, Hostname, Stream name and Event count.")
    F = []
    A = lambda check, status, detail: F.append(_f("GA4", name, name, check, status, detail))  # noqa: E731
    ev_total = collections.Counter()
    by_host = collections.defaultdict(collections.Counter)
    by_stream = collections.defaultdict(collections.Counter)
    for r in rows:
        if len(r) <= ie:
            continue
        e = r[ie].strip()
        n = _num(r[ic]) if 0 <= ic < len(r) else 1
        ev_total[e] += n
        if ih >= 0 and ih < len(r):
            by_host[r[ih].strip() or "(not set)"][e] += n
        if isr >= 0 and isr < len(r):
            by_stream[r[isr].strip() or "(not set)"][e] += n
    total = sum(ev_total.values())
    A("GA4 events export", "INFO", f"{len(ev_total)} distinct events, {int(total):,} event rows" + (f", {len(by_host)} hostnames" if by_host else "") + (f", {len(by_stream)} streams" if by_stream else "") +
      ". Top events: " + ", ".join(f"{k} {int(v):,}" for k, v in ev_total.most_common(6)))
    if ih < 0:
        A("Hostnames in export", "INFO", "No hostname column, so events could not be split by site. Add the Hostname dimension and export again.")
    if isr < 0:
        A("Streams in export", "INFO", "No stream column, so events could not be split by data stream. Add the Stream name dimension and export again.")
    groups = by_stream or {"all rows": ev_total}
    for sname, c in groups.items():
        low = sname.lower()
        is_app = any(k in low for k in ("android", "ios", "app"))
        if is_app:
            if "screen_view" not in c:
                A("App stream events", "WARN", f"Stream '{sname}' looks like an app stream but has no screen_view events.")
        elif "page_view" not in c:
            A("page_view in export", "FAIL", f"No page_view events in {'stream ' + repr(sname) if by_stream else 'the export'}. Reports of page and session activity will be empty or wrong.")
    if by_host:
        no = [h for h in by_host if NONPROD.search(h)]
        if no:
            A("Non-production hostnames", "WARN", "Test or staging hostnames are sending data into the property: " + ", ".join(f"{h} ({int(sum(by_host[h].values())):,})" for h in no[:8]))
        notset = [h for h in by_host if h in ("(not set)", "")]
        if notset:
            A("Hostnames in export", "WARN", f"{int(sum(by_host['(not set)'].values())):,} event rows have no hostname (not set). They may come from Measurement Protocol or an app.")
        bare = {h.removeprefix("www.") for h in by_host}
        if len(bare) < len(by_host):
            A("Hostnames in export", "INFO", "Both the www and non-www host send data, so page paths may be split across two hostnames. Add a hostname filter or a combined view.")
        if len(by_host) > 1:
            A("Hostnames in export", "INFO", "Hostnames sending data: " + ", ".join(f"{h} {int(sum(c.values())):,}" for h, c in sorted(by_host.items(), key=lambda kv: -sum(kv[1].values()))[:10]))
    bad = [e for e in ev_total if e and e != "(not set)" and not SNAKE.match(e)]
    if bad:
        A("Event naming in export", "WARN", f"{len(bad)} event names are not lowercase snake_case, for example {', '.join(bad[:6])}. GA4 names are case-sensitive, so variants report separately.")
    res = [e for e in ev_total if e.startswith(RESERVED)]
    if res:
        A("Reserved event names", "WARN", "Event names use reserved prefixes (ga_, google_, firebase_) and may be dropped: " + ", ".join(res[:6]))
    long = [e for e in ev_total if len(e) > 40]
    if long:
        A("Reserved event names", "WARN", f"{len(long)} event names are over 40 characters, the GA4 limit: {', '.join(x[:50] for x in long[:3])}")
    if len(ev_total) > 500:
        A("Event volume limits", "WARN", f"{len(ev_total)} distinct events. A standard property accepts 500 distinct events, extra ones are not collected.")
    elif len(ev_total) > 400:
        A("Event volume limits", "INFO", f"{len(ev_total)} distinct events, close to the limit of 500.")
    if "(not set)" in ev_total:
        A("Event naming in export", "WARN", f"{int(ev_total['(not set)']):,} rows have an event name of (not set).")
    if not KEY_EVENTS & set(ev_total):
        A("Key events in export", "INFO", "None of the common conversion events (" + ", ".join(sorted(KEY_EVENTS)[:5]) + ", ...) appear. Confirm which events are your key events.")
    summary = [[h, int(sum(c.values())), len(c)] for h, c in sorted(by_host.items(), key=lambda kv: -sum(kv[1].values()))]
    streams = [[s, int(sum(c.values())), len(c)] for s, c in sorted(by_stream.items(), key=lambda kv: -sum(kv[1].values()))]
    return dict(findings=F, hosts=summary, streams=streams, events=ev_total.most_common(25), total=int(total), distinct=len(ev_total), name=name)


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


def _axml_strings(data):
    """Strings of an Android binary XML file (the manifest). Returns [] if the file is not in that format."""
    try:
        if struct.unpack_from("<H", data, 0)[0] != 0x0003:
            return []
        off = struct.unpack_from("<H", data, 2)[0]
        typ, _hs, _size, count, _styles, flags, start, _sst = struct.unpack_from("<HHIIIIII", data, off)
        if typ != 0x0001 or count > 200000:
            return []
        utf8 = bool(flags & 0x100)
        offs = struct.unpack_from(f"<{count}I", data, off + 28)
        out = []
        for o in offs:
            p = off + start + o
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
        return out
    except (struct.error, IndexError):
        return []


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


def _obfuscation(dex):
    """Share of class descriptors with one or two letter package parts, such as La/b/c;. High means a shrinker renamed the classes."""
    desc = re.findall(rb"L[A-Za-z0-9_$/]{3,60};", dex[:30_000_000])[:60000]
    if len(desc) < 200:
        return 0.0
    short = sum(1 for d in desc if re.match(rb"L(?:[a-z]{1,2}/){2,}", d))
    return short / len(desc)


def analyze_apk(data, name="app.apk"):
    """Static review of an Android app package (.apk, .xapk, .apks or .aab) for measurement and privacy: SDKs, permissions, Google app ID,
    consent library. Reads the zip only, nothing is run. Detection uses several signals so renamed (obfuscated) classes do not hide SDKs."""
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
    names, dex_parts, arsc_parts, strings = [], [], [], []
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
                strings += _axml_strings(a.read(n))
            elif n == "base/manifest/AndroidManifest.xml":
                strings += _pb_strings(a.read(n))
    dex, arsc = b"".join(dex_parts), b"".join(arsc_parts)
    blob = ("\n".join(strings)).encode("utf-8", errors="replace") + b"\n" + arsc + arsc.replace(b"\x00", b"")
    names_blob = "\n".join(names).lower()
    pkg = next((s for s in strings if re.fullmatch(r"[a-z][a-z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*){2,}", s)
                and not s.startswith(("android.", "com.android.", "com.google.android.gms.", "com.google.firebase."))), "")
    perms = sorted({s for s in strings if s.startswith(("android.permission.", "com.google.android.gms.permission."))})
    sdk_hits = _detect(SDK_SIGNALS, dex, blob, names_blob)
    con_hits = _detect(CONSENT_SIGNALS, dex, blob, names_blob)
    found = [lab for lab, _h in sdk_hits]
    consent = [lab for lab, _h in con_hits]
    obf = _obfuscation(dex)
    m = re.search(rb"\d{9,14}:android:[0-9a-f]{12,}", dex + arsc) or re.search(rb"(?:\d\x00){9,14}:\x00a\x00n\x00d\x00r\x00o\x00i\x00d\x00:\x00(?:[0-9a-f]\x00){12,}", arsc)
    app_id = m.group(0).replace(b"\x00", b"").decode() if m else ""
    has_services = any(n.endswith("google-services.json") for n in names)
    ad_id = "com.google.android.gms.permission.AD_ID" in perms
    flags = [s for s in strings if s.startswith(("firebase_analytics_collection", "google_analytics_adid", "google_analytics_default_allow", "firebase_crashlytics_collection"))]
    cleartext_cfg = any("network_security_config" in n for n in names)
    n_dex = len(dex_parts)
    F = []
    A = lambda check, status, detail: F.append(_f("APP", pkg or name, pkg or name, check, status, detail))  # noqa: E731
    A("App package", "INFO", f"{pkg or 'package name not found'}; {kind}, {len(names)} files, {len(data) / 1e6:.1f} MB, {n_dex} dex file(s)"
      + (f"; class names look shrunk or obfuscated ({obf:.0%} renamed), so SDKs were identified from manifest entries, server addresses and library files too" if obf > 0.3 else ""))
    how = {lab: h for lab, h in sdk_hits}
    fb = how.get("Firebase Analytics (GA4)")
    if fb:
        A("Firebase Analytics SDK", "PASS", "The Google Analytics for Firebase library is bundled (seen in: " + ", ".join(fb) + ").")
    else:
        A("Firebase Analytics SDK", "WARN", "No sign of Google Analytics for Firebase was found in class names, manifest, server addresses or library files, so the app most likely sends no GA4 data."
          + (" The classes are renamed, which makes this less certain." if obf > 0.3 else ""))
    if app_id:
        A("Google app ID in app", "PASS", f"Firebase app ID {app_id[:12]}... is built in, so the app can be linked to a GA4 app stream.")
    elif fb:
        A("Google app ID in app", "WARN", "The Firebase library is present but no google_app_id was found" + (" (google-services.json is in the package)." if has_services else "."))
    others = [s for s in found if s not in ("Firebase Analytics (GA4)", "Crashlytics", "Tag Manager for Android")]
    A("Analytics SDKs bundled", "WARN" if len(others) >= 4 else "INFO",
      "; ".join(f"{lab} ({', '.join(h)})" for lab, h in sdk_hits) if sdk_hits else "none found"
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
        A("App analytics collection flags", "INFO", "The manifest sets collection flags: " + ", ".join(sorted(set(flags))))
    if not cleartext_cfg:
        A("Network security config", "INFO", "No network security config file was found. Check whether the app allows plain http traffic.")
    facts = dict(package=pkg, size_mb=round(len(data) / 1e6, 1), permissions=perms, sdks=found, consent=consent, app_id=app_id, name=name, obfuscated=round(obf, 2))
    return dict(findings=F, facts=facts)
