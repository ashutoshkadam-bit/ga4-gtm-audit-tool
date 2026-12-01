"""Extra live-page checks that work on a capture: Consent Mode state, security header and CSP quality, privacy leaks, dataLayer
quality, SEO and accessibility basics.

Each check group is a function ``(cap, an) -> [(check, status, detail), ...]``. ``findings(cap, an)`` runs them all and
returns finding dicts in the same shape as pageanalysis.to_findings. A group that raises is skipped, never fatal.
"""
import collections
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlparse

IP_LOOKUP_HOSTS = ("jsonip.com", "api.ipify.org", "ipify.org", "ipinfo.io", "ip-api.com", "ipapi.co", "checkip.amazonaws.com",
                   "icanhazip.com", "api.my-ip.io", "geolocation-db.com", "freegeoip.app")
AUTO_EVENTS = {"gtm.click", "gtm.linkClick", "gtm.formSubmit", "gtm.scrollDepth", "gtm.elementVisibility", "gtm.historyChange", "gtm.timer"}
PAGE_CONTEXT_KEYS = {"page_type", "pagetype", "page_name", "pagename", "page_category", "page_section", "site_section", "section",
                     "language", "page_language", "content_group", "product_name", "product", "user_status", "login_status", "logged_in",
                     "user_type", "customer_type", "page_title", "page_path", "screen_name", "page_id", "website_section"}
PII_PATTERNS = [("email address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
                ("PAN number", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
                ("Aadhaar-like number", re.compile(r"\b[2-9]\d{3}\s?\d{4}\s?\d{4}\b")),
                ("mobile number", re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{9}(?!\d)")),
                ("card-like number", re.compile(r"\b(?:\d[ -]?){15,16}\b"))]
SNAKE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")
INFO_HEADERS = ("x-powered-by", "x-aspnet-version", "x-aspnetmvc-version", "x-generator", "x-dispatcher", "x-vhost", "x-served-by")


# ------------------------------------------------------------------------------------------------------------ html parsing
class _Page(HTMLParser):
    """One pass over the HTML: head tags, headings, images, labelled controls and JSON-LD."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.nodes = 0
        self.title = ""
        self.viewport = ""
        self.headings = []          # (level, text)
        self.imgs = []              # attribute dicts
        self.ld = []                # raw JSON-LD strings
        self.controls = []          # [tag, labelled]
        self.videos = 0
        self.autoplay = 0
        self._in = None
        self._buf = []
        self._ctl = []              # stack of open control records

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.nodes += 1
        if tag == "title":
            self._in, self._buf = "title", []
        elif tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._in, self._buf = "ld", []
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._in, self._buf = tag, []
        elif tag == "meta" and (a.get("name") or "").lower() == "viewport":
            self.viewport = a.get("content") or ""
        elif tag == "img":
            self.imgs.append(a)
            if self._ctl and (a.get("alt") or "").strip():
                self._ctl[-1][1] = True
        elif tag == "video":
            self.videos += 1
            if "autoplay" in a:
                self.autoplay += 1
        elif tag in ("a", "button"):
            labelled = bool((a.get("aria-label") or a.get("title") or a.get("aria-labelledby") or "").strip())
            if tag == "a" and not a.get("href"):
                return
            self._ctl.append([tag, labelled])
        elif tag in ("svg",) and self._ctl:
            pass

    def handle_endtag(self, tag):
        if self._in and (tag == self._in or (self._in == "ld" and tag == "script")):
            text = " ".join("".join(self._buf).split())
            if self._in == "title":
                self.title = text
            elif self._in == "ld":
                self.ld.append("".join(self._buf))
            else:
                self.headings.append((int(self._in[1]), text))
            self._in = None
        if tag in ("a", "button") and self._ctl and self._ctl[-1][0] == tag:
            self.controls.append(self._ctl.pop())

    def handle_data(self, data):
        if self._in:
            self._buf.append(data)
        if self._ctl and data.strip():
            self._ctl[-1][1] = True


def _parse(cap):
    p = _Page()
    try:
        p.feed(cap.get("html", "") or "")
    except Exception:  # noqa: BLE001 - malformed html must never break an audit
        pass
    return p


def _meta(cap, name):
    for k, v in cap.get("meta", []):
        if (k or "").lower() == name:
            return v or ""
    return ""


# ------------------------------------------------------------------------------------------------------------ consent
def decode_gcd(gcd):
    """Decodes the gcd parameter on a Google hit into {signal: letter}. Letter 'l' means no default or update was ever set.

    Format: '1' + version digit, then five (letter, digit) pairs for ad_storage, analytics_storage, ad_user_data,
    ad_personalization and a fifth signal. The meaning of the letters other than 'l' is only summarised here.
    """
    m = re.fullmatch(r"1\d((?:[a-z]\d)+)", gcd or "")
    if not m:
        return {}
    pairs = re.findall(r"([a-z])\d", m.group(1))
    names = ["ad_storage", "analytics_storage", "ad_user_data", "ad_personalization", "other"]
    return dict(zip(names, pairs))


def check_consent_mode(cap, an):
    out = []
    evs = [e for e in an["hits"]["ga4"]]
    if not evs:
        return out
    seen_gcd = {e.get("gcd") for e in evs if e.get("gcd")}
    seen_gcs = {e.get("gcs") for e in evs if e.get("gcs")}
    pre = [e for e in evs if e.get("phase", "load") == "load"]
    consent_tools = [t["name"] for t in an["technologies"] if t["category"] == "Consent management" and t["name"] != "Google Consent Mode signals"]
    if seen_gcd:
        decoded = [decode_gcd(g) for g in seen_gcd]
        unset = all(v == "l" for d in decoded for k, v in d.items() if k != "other") and any(decoded)
        if unset:
            out.append(("Consent Mode state", "WARN" if not consent_tools else "INFO",
                        f"GA4 hits carry gcd={sorted(seen_gcd)[0]}: no consent default was declared for ad_storage, analytics_storage, "
                        "ad_user_data or ad_personalization, so Google tags run as if everything were granted"
                        + (f" (consent tool present: {', '.join(consent_tools)})" if consent_tools else " and no consent tool was detected")))
        else:
            out.append(("Consent Mode state", "PASS", f"Consent Mode signals present on GA4 hits (gcd={sorted(seen_gcd)[0]})"))
    elif seen_gcs:
        denied = {g for g in seen_gcs if g in ("G100", "G101", "G110")}
        out.append(("Consent Mode state", "PASS" if denied or consent_tools else "INFO", f"Consent Mode v1 signal on hits: {', '.join(sorted(seen_gcs))}"))
    elif pre:
        out.append(("Consent Mode state", "WARN", "GA4 hits carry no Consent Mode parameter (gcd or gcs), so no consent default was set"))
    # Google Ads / DoubleClick signals before any consent choice
    ads = [r for r in cap.get("requests", []) if re.search(r"(stats\.g\.)?doubleclick\.net/g/collect|googleadservices\.com|google\.com/ccm/collect", r["url"])
           and r.get("phase", "load") == "load"]
    if ads and not consent_tools:
        out.append(("Ads signals before consent", "WARN", f"{len(ads)} Google advertising request(s) fired before any consent choice, e.g. {ads[0]['url'][:90]}"))
    return out


# ------------------------------------------------------------------------------------------------------------ headers
def parse_csp(value):
    d = collections.OrderedDict()
    for part in (value or "").split(";"):
        bits = part.split()
        if bits:
            d.setdefault(bits[0].lower(), bits[1:])
    return d


def _csp_hosts(csp):
    hosts = set()
    for toks in csp.values():
        for t in toks:
            t = t.strip("'")
            if t.startswith(("nonce-", "sha256-", "sha384-", "sha512-")) or t in ("self", "none", "unsafe-inline", "unsafe-eval", "strict-dynamic",
                                                                                    "data:", "blob:", "https:", "http:", "*", "unsafe-hashes", "wasm-unsafe-eval"):
                continue
            hosts.add(re.sub(r"^[a-z]+://", "", t).split("/")[0].split(":")[0].lower())
    return hosts


def _host_allowed(host, allowed):
    return any(host == a or (a.startswith("*.") and (host == a[2:] or host.endswith(a[1:]))) for a in allowed)


def check_headers(cap, an):
    out = []
    h = {k.lower(): v for k, v in (cap.get("doc_headers") or {}).items()}
    if not h:
        return out
    final = cap.get("final_url") or cap.get("url", "")
    # HSTS
    hsts = h.get("strict-transport-security")
    if hsts and final.startswith("https://"):
        m = re.search(r"max-age\s*=\s*(\d+)", hsts, re.I)
        age = int(m.group(1)) if m else 0
        gaps = []
        if age < 31536000:
            gaps.append(f"max-age {age}s is under one year")
        if "includesubdomains" not in hsts.lower():
            gaps.append("no includeSubDomains")
        if "preload" not in hsts.lower():
            gaps.append("no preload")
        out.append(("HSTS strength", "WARN" if age < 31536000 else ("INFO" if gaps else "PASS"),
                    ("; ".join(gaps) if gaps else "max-age of at least one year with includeSubDomains and preload") + f" (value: {hsts[:80]})"))
    # CSP quality
    raw = h.get("content-security-policy", "")
    if raw:
        csp = parse_csp(raw)
        script = csp.get("script-src") or csp.get("default-src") or []
        problems = []
        has_nonce = any(t.strip("'").startswith(("nonce-", "sha256-", "sha384-", "sha512-")) for t in script) or "'strict-dynamic'" in script
        if "'unsafe-eval'" in script:
            problems.append("script-src allows 'unsafe-eval'")
        if "'unsafe-inline'" in script and not has_nonce:
            problems.append("script-src allows 'unsafe-inline' with no nonce or hash, which defeats XSS protection")
        if any(t in ("*", "https:", "http:", "data:") for t in script):
            problems.append("script-src allows a wildcard or whole scheme")
        for d in ("object-src", "base-uri", "frame-ancestors"):
            if d not in csp and "default-src" not in csp:
                problems.append(f"no {d}")
            elif d in ("base-uri", "frame-ancestors") and d not in csp:
                problems.append(f"no {d} (default-src does not cover it)")
        hosts = _csp_hosts(csp)
        if len(hosts) > 25:
            problems.append(f"{len(hosts)} allowed hosts, a broad list that is hard to keep accurate")
        out.append(("CSP strength", "WARN" if problems else "PASS", "; ".join(problems) if problems else "script policy uses nonces, hashes or a tight allowlist"))
        # drift: loaded third-party hosts the policy does not list, and listed vendors never seen
        seen = {r["host"] for r in cap.get("requests", []) if r.get("third_party") and r.get("status") and r["status"] < 400}
        unlisted = sorted(x for x in seen if not _host_allowed(x, hosts))
        if unlisted:
            out.append(("CSP versus loaded hosts", "INFO", f"{len(unlisted)} third-party host(s) loaded that the policy does not list "
                        f"(report-only policy, a wider default, or a gap): {', '.join(unlisted[:6])}"))
        unseen = sorted(x for x in hosts if not x.startswith("*.") and x not in seen and "." in x)
        if len(unseen) >= 10:
            out.append(("CSP vendor list drift", "INFO", f"{len(unseen)} hosts are allowed but did not load on this page, e.g. {', '.join(unseen[:6])}. "
                        "They may serve other pages, or be left over from retired tools"))
    # disclosure and deprecated
    leak = [f"{k}: {h[k][:40]}" for k in INFO_HEADERS if k in h]
    srv = h.get("server", "")
    if re.search(r"\d+\.\d+", srv):
        leak.append(f"server: {srv[:40]}")
    if leak:
        out.append(("Server information headers", "INFO", "responses reveal platform details: " + "; ".join(leak[:5])))
    if "x-xss-protection" in h:
        out.append(("Deprecated headers", "INFO", f"X-XSS-Protection is deprecated and ignored by current browsers (value: {h['x-xss-protection'][:20]}); rely on CSP instead"))
    return out


# ------------------------------------------------------------------------------------------------------------ privacy
def check_privacy(cap, an):
    out = []
    reqs = cap.get("requests", [])
    lookups = sorted({r["host"] for r in reqs if any(r["host"] == x or r["host"].endswith("." + x) for x in IP_LOOKUP_HOSTS)})
    if lookups:
        out.append(("IP lookup services", "WARN", f"the page calls {', '.join(lookups)}, which sends every visitor's address to a third party"))
    else:
        csp = parse_csp((cap.get("doc_headers") or {}).get("content-security-policy", ""))
        listed = sorted(x for x in _csp_hosts(csp) if any(x == i or x.endswith("." + i) for i in IP_LOOKUP_HOSTS))
        if listed:
            out.append(("IP lookup services", "INFO", f"the CSP allows {', '.join(listed)}, an IP lookup service; it did not load here, so check whether a tag calls it on other pages"))
    return out


# ------------------------------------------------------------------------------------------------------------ dataLayer
def check_datalayer(cap, an):
    out = []
    dl = cap.get("datalayer") or []
    if not dl:
        return out
    pushes = [e.get("v") for e in dl if isinstance(e.get("v"), dict)]
    events = [str(v["event"]) for v in pushes if v.get("event")]
    custom = [e for e in events if not e.startswith("gtm.")]
    auto = [e for e in events if e in AUTO_EVENTS]
    keys = set()
    for v in pushes:
        keys |= {k.lower() for k in v if isinstance(k, str)}
        for sub in v.values():
            if isinstance(sub, dict):
                keys |= {k.lower() for k in sub if isinstance(k, str)}
    if "Google Tag Manager" in {t["name"] for t in an["technologies"]}:
        ctx = sorted(keys & PAGE_CONTEXT_KEYS)
        out.append(("dataLayer page context", "PASS" if ctx else "WARN",
                    f"page-level variables present: {', '.join(ctx[:6])}" if ctx else
                    "no page-level variables (page type, section, language, user status) were pushed, so reports depend on parsing the URL"))
    if len(auto) >= 6 and len(auto) > len(custom):
        c = collections.Counter(auto)
        out.append(("dataLayer auto-event noise", "WARN", f"{len(auto)} automatic events ({', '.join(f'{k} x{n}' for k, n in c.most_common(3))}) against {len(custom)} custom ones. "
                    "All-click triggers push every click with its element, which bloats the dataLayer"))
    bad = sorted({e for e in custom if not SNAKE.match(e)})
    if bad:
        out.append(("dataLayer event naming", "WARN", f"{len(bad)} custom event name(s) are not snake_case, e.g. {', '.join(bad[:5])}. Mixed styles split reports (GA4 event names are case-sensitive)"))
    elif custom:
        out.append(("dataLayer event naming", "PASS", f"{len(set(custom))} distinct custom event name(s), all snake_case"))
    blob = json.dumps(pushes, default=str)[:400000]
    found = [name for name, rx in PII_PATTERNS if rx.search(blob)]
    out.append(("dataLayer personal data", "FAIL" if found else "PASS",
                f"values that look like a {', '.join(found)} appear in dataLayer pushes. Do not send personal data to analytics" if found else "no emails, PAN, Aadhaar-like, mobile or card-like values found in pushes"))
    return out


# ------------------------------------------------------------------------------------------------------------ SEO and accessibility
def _dom(cap):
    """Page counts as one dict. Uses the exact counts the browser took from the live page (cap['dom']); for captures that
    lack them (the Chrome extension, older files) it parses the saved HTML, which is cut at 600 KB, so counts may be minimums."""
    d = cap.get("dom") or {}
    if d.get("nodes"):
        return dict(d, title=cap.get("title", ""), partial=False)
    pg = _parse(cap)
    return dict(nodes=pg.nodes, imgs=len(pg.imgs), imgsNoAlt=sum(1 for i in pg.imgs if i.get("alt") is None),
                imgsNoDim=sum(1 for i in pg.imgs if not (i.get("width") and i.get("height")) and not (i.get("src") or "").endswith(".svg")),
                headings=[lv for lv, _ in pg.headings], controls=len(pg.controls), unlabelled=sum(1 for c in pg.controls if not c[1]),
                autoplay=pg.autoplay, videos=pg.videos, ld=pg.ld, viewport=pg.viewport, title=pg.title or cap.get("title", ""),
                partial=len(cap.get("html") or "") >= 590_000)


def _min(d):
    return " (the saved HTML was cut short, so this is a minimum)" if d.get("partial") else ""


def check_seo(cap, an):
    out, d = [], _dom(cap)
    title = d.get("title") or cap.get("title", "")
    if not title:
        out.append(("Title tag", "FAIL", "the page has no title"))
    else:
        n = len(title)
        brand = [w for w, c in collections.Counter(re.findall(r"[A-Za-z]{4,}", title.lower())).items() if c >= 2]
        out.append(("Title tag", "WARN" if n > 65 else "PASS",
                    f"{n} characters" + (" (search results usually cut titles near 60)" if n > 65 else "") + (f"; repeats: {', '.join(brand[:3])}" if brand and n > 65 else "")))
    desc = _meta(cap, "description")
    out.append(("Meta description", "WARN" if not desc else ("INFO" if len(desc) > 170 else "PASS"),
                "missing" if not desc else f"{len(desc)} characters" + (" (may be truncated)" if len(desc) > 170 else "")))
    canon = (cap.get("links") or {}).get("canonical", "")
    if not canon:
        out.append(("Canonical link", "WARN", "no rel=canonical tag"))
    else:
        same = urlparse(canon).hostname == urlparse(cap.get("final_url") or cap.get("url", "")).hostname
        out.append(("Canonical link", "PASS" if same else "INFO", canon[:100] + ("" if same else " (points to a different host)")))
    og = {k.lower() for k, _ in (cap.get("meta") or []) if (k or "").lower().startswith("og:")}
    miss = [x for x in ("og:title", "og:description", "og:image", "og:url") if x not in og]
    out.append(("Open Graph tags", "WARN" if miss else "PASS", ("missing " + ", ".join(miss)) if miss else "title, description, image and url present"))
    types, invalid = [], 0
    for raw in d.get("ld") or []:
        try:
            j = json.loads(raw)
        except ValueError:
            invalid += 1
            continue
        for node in (j if isinstance(j, list) else j.get("@graph", [j]) if isinstance(j, dict) else []):
            if isinstance(node, dict):
                t = node.get("@type")
                types += t if isinstance(t, list) else [t or "?"]
    ld = d.get("ld") or []
    out.append(("Structured data", "WARN" if invalid else ("INFO" if not ld else "PASS"),
                f"{invalid} JSON-LD block(s) are not valid JSON" if invalid else (f"{len(ld)} JSON-LD block(s): {', '.join(sorted(set(map(str, types)))[:8])}" if ld else "no JSON-LD found")))
    lvls = d.get("headings") or []
    h1 = lvls.count(1)
    out.append(("Heading structure", "WARN" if h1 != 1 else "PASS", (f"{h1} H1 tag(s)" + _min(d)) if h1 != 1 else "one H1"))
    skips = sum(1 for x, y in zip(lvls, lvls[1:]) if y - x > 1)
    if lvls and (skips or (lvls.count(3) > lvls.count(2) * 1.2 and lvls.count(3) > 10)):
        out.append(("Heading order", "INFO", f"{skips} skipped heading level(s); {lvls.count(2)} H2 against {lvls.count(3)} H3 tags"))
    return out


def check_accessibility(cap, an):
    out, d = [], _dom(cap)
    vp = d.get("viewport") or _meta(cap, "viewport")
    if vp:
        bad = []
        if re.search(r"user-scalable\s*=\s*(no|0)", vp, re.I):
            bad.append("user-scalable is off")
        m = re.search(r"maximum-scale\s*=\s*([\d.]+)", vp, re.I)
        if m and float(m.group(1)) < 2:
            bad.append(f"maximum-scale={m.group(1)}")
        out.append(("Pinch-zoom allowed", "WARN" if bad else "PASS",
                    ("zoom is blocked (" + ", ".join(bad) + "), which fails WCAG 1.4.4 for low-vision visitors") if bad else "viewport allows zooming"))
    out.append(("Page language", "PASS" if cap.get("lang") else "WARN", cap.get("lang") or "the html element has no lang attribute"))
    n = d.get("imgs") or 0
    if n:
        na, nd = d.get("imgsNoAlt") or 0, d.get("imgsNoDim") or 0
        out.append(("Image alt text", "WARN" if na else "PASS", (f"{na} of {n} images have no alt attribute" + _min(d)) if na else f"all {n} images have alt"))
        out.append(("Image dimensions", "WARN" if nd > n * 0.2 and nd > 10 else "PASS",
                    f"{nd} of {n} images lack width and height, which lets the page jump while loading" + _min(d) if nd else "images declare their size"))
    c = d.get("controls") or 0
    if c:
        un = d.get("unlabelled") or 0
        out.append(("Unlabelled links and buttons", "WARN" if un >= 5 else ("INFO" if un else "PASS"),
                    f"{un} of {c} links or buttons have no text, aria-label, title or labelled image (icon-only controls are unusable with a screen reader)" if un else "every link and button has an accessible name"))
    nodes = d.get("nodes") or 0
    if nodes:
        out.append(("DOM size", "WARN" if nodes > 1500 else "PASS", f"{nodes} elements" + (" (large pages slow layout and use more memory; Lighthouse warns above 1,500)" if nodes > 1500 else "") + (_min(d) if nodes > 1500 else "")))
    media = [r for r in cap.get("requests", []) if (r.get("mime") or "").startswith("video/") or r["url"].lower().split("?")[0].endswith((".mp4", ".webm"))]
    gifs = [r for r in cap.get("requests", []) if r["url"].lower().split("?")[0].endswith(".gif") and (r.get("encoded_size") or 0) > 500_000]
    auto = d.get("autoplay") or 0
    if len(media) + len(gifs) >= 3 or auto >= 3:
        out.append(("Autoplay media", "WARN", f"{len(media)} video file(s), {len(gifs)} large GIF(s) and {auto} autoplay video tag(s) load on the first view; "
                    "this costs bandwidth and needs a pause control for WCAG 2.2.2"))
    return out


GROUPS = [check_consent_mode, check_headers, check_privacy, check_datalayer, check_seo, check_accessibility]


def findings(cap, an):
    host = an["page_host"]
    final = cap.get("final_url") or cap.get("url", "")
    out = []
    for fn in GROUPS:
        try:
            rows = fn(cap, an)
        except Exception as e:  # noqa: BLE001 - one broken group must not hide the others
            rows = [("Extra page checks", "ERROR", f"{fn.__name__} could not run: {str(e)[:150]}")]
        for check, status, detail in rows:
            out.append(dict(scope="PAGE", account=host, entity=final, entity_id=host, check=check, status=status, detail=str(detail)[:500]))
    return out
