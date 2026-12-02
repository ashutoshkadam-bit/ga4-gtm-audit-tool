"""Team views of an audit: what the media team and what the CLM (customer lifecycle) team need to see.

Built from public references: each platform's own event reference (Meta Pixel and Conversions API, Google Ads and GA4 recommended events,
Pinterest, TikTok, LinkedIn, Snap, Reddit, Microsoft Advertising, Floodlight), the Segment ecommerce and lifecycle spec used by most CDPs, and the
public audit guidance from Stape and Trackingplan. Every check works on data the audit already has: the network log, cookies, dataLayer, containers,
an uploaded GA4 events file and an uploaded app package. Nothing here sends data anywhere.

analyze(lens, pages, evidence, containers) returns dict(findings, blocks, title). Findings use the same shape as every other check.
"""
import collections
import json
import re
from urllib.parse import parse_qsl, urlparse

from . import evidence as ev_mod
from . import knowledge

LENSES = {"full": "Full audit", "media": "Media team", "clm": "CLM team"}
LENS_AREAS = {
    "media": {"Media", "Collection", "Data layer", "Consent and privacy", "GA4 configuration", "Network health", "App"},
    "clm": {"CLM", "Data layer", "Consent and privacy", "Collection", "GA4 configuration", "App"},
}

SRC_META = ("Meta Pixel reference (standard events and parameters)", "https://developers.facebook.com/docs/meta-pixel/reference")
SRC_DEDUP = ("Meta: Handling duplicate Pixel and Conversions API events", "https://developers.facebook.com/docs/marketing-api/conversions-api/deduplicate-pixel-and-server-events")
SRC_GA4EV = ("Google: GA4 recommended events", "https://developers.google.com/analytics/devguides/collection/ga4/reference/events")
SRC_SEGMENT = ("Segment: V2 Ecommerce events spec", "https://www.twilio.com/docs/segment/connections/spec/ecommerce/v2")
SRC_STAPE = ("Stape: Google Tag Manager audit", "https://stape.io/blog/google-tag-manager-audit")
SRC_TP = ("Trackingplan: Google Analytics audit checklist", "https://www.trackingplan.com/blog/google-analytics-audit-checklist")
SRC_ADS = ("Google Ads Help: About enhanced conversions", "https://support.google.com/google-ads/answer/9888656")


def _q(u):
    try:
        return dict(parse_qsl(urlparse(u).query, keep_blank_values=True))
    except ValueError:
        return {}


def _json(s):
    try:
        v = json.loads(s)
        return v if isinstance(v, (dict, list)) else {}
    except (ValueError, TypeError):
        return {}


def _first(*vals):
    for v in vals:
        if v not in (None, ""):
            return v
    return ""


# ------------------------------------------------------------------------------------------------ media platforms
def _p_meta(r, q, b):
    return dict(id=q.get("id", ""), event=q.get("ev", ""), eid=q.get("eid", ""), value=q.get("cd[value]", ""), currency=q.get("cd[currency]", ""),
                matched=any(k.startswith("ud[") for k in q))


def _p_gads(r, q, b):
    m = re.search(r"/(?:conversion|viewthroughconversion|1p-conversion)/(\d+)", r["url"])
    ev = "conversion" if q.get("label") else ("remarketing" if "viewthrough" in r["url"] else "page")
    return dict(id="AW-" + m.group(1) if m else q.get("tid", ""), event=ev, eid=q.get("oid", ""), value=q.get("value", ""), currency=q.get("currency_code", ""),
                matched=bool(q.get("em") or q.get("ec_mode") or q.get("ecsid")))


def _p_flood(r, q, b):
    m = re.search(r"activityi;src=(\d+);type=([^;]*);cat=([^;?]*)", r["url"])
    return dict(id=m.group(1) if m else "", event=f"{m.group(2)}/{m.group(3)}" if m else "activity", eid=_first(re.search(r"ord=([^;?&]*)", r["url"]) and re.search(r"ord=([^;?&]*)", r["url"]).group(1)),
                value=q.get("cost", "") or _first(re.search(r"cost=([^;?&]*)", r["url"]) and re.search(r"cost=([^;?&]*)", r["url"]).group(1)), currency="", matched=False)


def _p_pin(r, q, b):
    ed = _json(q.get("ed", ""))
    ed = ed if isinstance(ed, dict) else {}
    return dict(id=q.get("tid", ""), event=q.get("event", ""), eid=q.get("eid", "") or str(ed.get("order_id", "")), value=str(ed.get("value", "")),
                currency=str(ed.get("currency", "")), matched=bool(q.get("pd[em]") or q.get("eh")))


def _p_tt(r, q, b):
    d = _json(b)
    d = d if isinstance(d, dict) else {}
    props = d.get("properties") or {}
    return dict(id=_first(d.get("pixel_code"), q.get("sdkid")), event=str(d.get("event", "")), eid=str(d.get("event_id", "")), value=str(props.get("value", "")),
                currency=str(props.get("currency", "")), matched=bool((d.get("context") or {}).get("user", {}).get("email")))


def _p_li(r, q, b):
    return dict(id=q.get("pid", ""), event="conversion" if q.get("conversionId") else "page", eid="", value="", currency="", matched=False)


def _p_snap(r, q, b):
    d = _json(b)
    d = d if isinstance(d, dict) else {}
    return dict(id=_first(q.get("pid"), d.get("pid")), event=str(_first(q.get("ev"), d.get("ev"))), eid=str(_first(q.get("tid"), d.get("tid"))),
                value=str(_first(q.get("pr"), q.get("value"))), currency=str(_first(q.get("cur"), q.get("currency"))), matched=bool(q.get("u_hem") or q.get("em")))


def _p_reddit(r, q, b):
    return dict(id=q.get("id", ""), event=q.get("event", "") or q.get("ev", ""), eid="", value="", currency="", matched=False)


def _p_x(r, q, b):
    return dict(id=_first(q.get("p_id"), q.get("txn_id")), event="conversion" if q.get("txn_id") else "page", eid="", value=q.get("tw_sale_amount", ""), currency=q.get("tw_order_quantity", ""), matched=False)


def _p_bing(r, q, b):
    return dict(id=q.get("ti", ""), event=_first(q.get("ea"), q.get("evt")), eid="", value=q.get("gv", ""), currency=q.get("gc", ""), matched=False)


def _p_generic(r, q, b):
    return dict(id=_first(q.get("id"), q.get("pid"), q.get("a")), event=_first(q.get("event"), q.get("ev"), q.get("en")), eid="", value="", currency="", matched=False)


# name, url pattern, parser, cookie pattern (set by the pixel in the browser)
MEDIA = [
    ("Meta Pixel", r"facebook\.com/tr/?(\?|$)|connect\.facebook\.net/.*/fbevents\.js", _p_meta, r"^_fbp$|^_fbc$"),
    ("Google Ads", r"googleadservices\.com/pagead/conversion|google\.com/pagead/1p-conversion|doubleclick\.net/pagead/viewthroughconversion|google\.com/ccm/collect", _p_gads, r"^_gcl_(au|aw|dc|gb)"),
    ("Floodlight (CM360 / DV360)", r"fls\.doubleclick\.net/activityi|ad\.doubleclick\.net/activity", _p_flood, r"^_gcl_dc$"),
    ("Pinterest Tag", r"ct\.pinterest\.com/v3|s\.pinimg\.com/ct/core\.js", _p_pin, r"^_epik$|^_pin_unauth$"),
    ("TikTok Pixel", r"analytics\.tiktok\.com/api/v2/pixel|analytics\.tiktok\.com/i18n/pixel", _p_tt, r"^_ttp$|^ttclid"),
    ("LinkedIn Insight Tag", r"px\.ads\.linkedin\.com/collect|snap\.licdn\.com/li\.lms-analytics", _p_li, r"^li_fat_id$|^UserMatchHistory$|^bcookie$|^lidc$"),
    ("Snap Pixel", r"tr\.snapchat\.com/(p|cm|config)|sc-static\.net/scevent", _p_snap, r"^_scid$|^_sctr$|^sc_at$"),
    ("Reddit Pixel", r"alb\.reddit\.com/rp\.gif|events\.reddit\.com", _p_reddit, r"^_rdt_uuid$"),
    ("X (Twitter) Pixel", r"analytics\.twitter\.com/i/adsct|t\.co/i/adsct|static\.ads-twitter\.com", _p_x, r"^personalization_id$|^muc_ads$"),
    ("Microsoft Advertising UET", r"bat\.bing\.com/(action|bat\.js)", _p_bing, r"^_uetsid$|^_uetvid$|^MUID$"),
    ("Criteo", r"criteo\.(com|net)/", _p_generic, r"^cto_"),
    ("Taboola", r"trc\.taboola\.com", _p_generic, r"^t_gid$|^taboola"),
    ("Outbrain", r"tr\.outbrain\.com|amplify\.outbrain\.com", _p_generic, r"^obuid$"),
    ("Amazon Ads", r"amazon-adsystem\.com", _p_generic, r"^ad-id$|^ad-privacy$"),
    ("Quora Pixel", r"q\.quora\.com|a\.quora\.com", _p_generic, r"^m-b$"),
    ("AppsFlyer Web / Smart Banner", r"websdk\.appsflyer\.com|onelink\.me|appsflyer\.com/.*/websdk", _p_generic, r"^afUserId$|^AF_"),
    ("Branch", r"api2?\.branch\.io|cdn\.branch\.io", _p_generic, r"^branch_"),
    ("Adjust Web", r"app\.adjust\.(com|io)|web-sdk\.adjust", _p_generic, r"^adjust"),
    ("Singular Web", r"sdk-api-v1\.singular\.net|web-sdk-cdn\.singular\.net", _p_generic, r"^singular"),
]
_MEDIA_RX = [(n, re.compile(p, re.I), fn, re.compile(c, re.I)) for n, p, fn, c in MEDIA]

# Funnel stage -> the event name each platform's public reference uses. Source: each platform's standard event list.
FUNNEL = [
    # stage, GA4, Meta, Google Ads, Pinterest, TikTok, LinkedIn, Snap, Reddit, Microsoft UET
    ("Page view", "page_view", "PageView", "remarketing tag", "pagevisit", "Pageview", "Insight Tag", "PAGE_VIEW", "PageVisit", "pageLoad"),
    ("Content or product view", "view_item", "ViewContent", "view_item", "pagevisit / viewcategory", "ViewContent", "-", "VIEW_CONTENT", "ViewContent", "custom"),
    ("Search", "search", "Search", "search", "search", "Search", "-", "SEARCH", "Search", "custom"),
    ("Add to cart", "add_to_cart", "AddToCart", "add_to_cart", "addtocart", "AddToCart", "-", "ADD_CART", "AddToCart", "custom"),
    ("Start checkout", "begin_checkout", "InitiateCheckout", "begin_checkout", "checkout", "InitiateCheckout", "-", "START_CHECKOUT", "custom", "custom"),
    ("Add payment info", "add_payment_info", "AddPaymentInfo", "-", "-", "AddPaymentInfo", "-", "ADD_BILLING", "custom", "custom"),
    ("Purchase or payment", "purchase", "Purchase", "purchase", "checkout", "CompletePayment", "Purchase conversion", "PURCHASE", "Purchase", "custom (gv, gc)"),
    ("Lead or application", "generate_lead", "Lead / SubmitApplication", "submit_lead_form", "lead", "SubmitForm", "Lead conversion", "SIGN_UP", "Lead", "custom"),
    ("Registration or sign-up", "sign_up", "CompleteRegistration", "sign_up", "signup", "CompleteRegistration", "Sign-up conversion", "SIGN_UP", "SignUp", "custom"),
]
FUNNEL_HEAD = ["Stage", "GA4", "Meta", "Google Ads", "Pinterest", "TikTok", "LinkedIn", "Snap", "Reddit", "Microsoft UET"]
GA4_FOR_STAGE = {s[0]: s[1] for s in FUNNEL}
META_STANDARD = {"PageView", "ViewContent", "Search", "AddToCart", "AddToWishlist", "InitiateCheckout", "AddPaymentInfo", "Purchase", "Lead", "CompleteRegistration",
                 "Contact", "CustomizeProduct", "Donate", "FindLocation", "Schedule", "StartTrial", "SubmitApplication", "Subscribe"}
MEDIA_EVENTS = ["page_view", "view_item", "search", "add_to_cart", "begin_checkout", "add_payment_info", "purchase", "generate_lead", "sign_up"]

# ------------------------------------------------------------------------------------------------ CLM platforms
# name, category, url pattern, cookie / storage name pattern
CLM = [
    ("Braze", "Engagement (push, email, in-app)", r"js\.appboycdn\.com|braze\.com/api|sdk\.[a-z]+-\d+\.braze|\.braze\.(?:com|eu)/api|braze-sdk|appboy\.com", r"^ab\.storage|^appboy"),
    ("MoEngage", "Engagement (push, email, in-app)", r"moengage\.com|moe-sdk", r"^moe_|^MOE_"),
    ("CleverTap", "Engagement (push, email, in-app)", r"clevertap-prod\.com|wzrkt\.com|clevertap\.com", r"^WZRK|^clevertap"),
    ("WebEngage", "Engagement (push, email, in-app)", r"webengage\.com|widgets\.in\.webengage|cdn\.webengage", r"^_we_|^webengage"),
    ("Netcore / Smartech", "Engagement (push, email, in-app)", r"smartech\.|netcoresmartech|netcore\.", r"^smt_|^_sm"),
    ("Insider", "Engagement (push, email, in-app)", r"api\.useinsider\.com|useinsider\.com|insent\.ai", r"^ins-|^insider"),
    ("Klaviyo", "Email and SMS", r"static\.klaviyo\.com|a\.klaviyo\.com|klaviyo\.com/client", r"^_kla_id|^__kla"),
    ("Mailchimp", "Email and SMS", r"chimpstatic\.com|list-manage\.com|mailchimp\.com", r"^mc_"),
    ("Brevo (Sendinblue)", "Email and SMS", r"sibautomation|sibforms|sendinblue\.com|brevo\.com", r"^sib_"),
    ("Iterable", "Engagement (push, email, in-app)", r"iterable\.com|links\.iterable", r"^iterableEmailCampaignId"),
    ("Customer.io", "Engagement (push, email, in-app)", r"customer\.io|track\.customer", r"^_cio"),
    ("OneSignal", "Web and app push", r"onesignal\.com|OneSignalSDK", r"^onesignal"),
    ("Airship", "Web and app push", r"urbanairship\.com|airship\.com", r"^ua_"),
    ("HubSpot", "CRM and marketing automation", r"js\.hs-scripts\.com|hs-analytics\.net|hubspot\.com|hsforms\.|hs-banner", r"^hubspotutk$|^__hs"),
    ("Salesforce Marketing Cloud", "CRM and marketing automation", r"exacttarget\.com|marketingcloud|evergage\.com|igodigital\.com", r"^_evga|^_sfid"),
    ("Salesforce Pardot / Account Engagement", "CRM and marketing automation", r"pardot\.com|pi\.pardot", r"^visitor_id"),
    ("Marketo", "CRM and marketing automation", r"munchkin\.marketo|mktoresp|marketo\.net", r"^_mkto_trk"),
    ("Zoho", "CRM and marketing automation", r"zohopublic|zoho\.com|salesiq\.zoho|zohocdn", r"^zps|^zalb"),
    ("Freshworks / Freshsales", "CRM and marketing automation", r"freshworks\.com|freshsales|freshmarketer|freshchat", r"^fw_|^_fwuid"),
    ("Intercom", "Chat and messaging", r"intercom\.io|intercomcdn", r"^intercom-"),
    ("Segment", "Customer data platform", r"cdn\.segment\.(com|io)|api\.segment\.io", r"^ajs_"),
    ("mParticle", "Customer data platform", r"mparticle\.com", r"^mprtcl"),
    ("RudderStack", "Customer data platform", r"rudderstack\.com|rudderlabs", r"^rl_"),
    ("Tealium AudienceStream", "Customer data platform", r"tiqcdn\.com|tealiumiq\.com", r"^utag_|^utag"),
    ("Mixpanel", "Product analytics", r"api(-js)?\.mixpanel\.com|cdn\.mxpnl\.com", r"^mp_"),
    ("Amplitude", "Product analytics", r"api2?\.amplitude\.com|cdn\.amplitude\.com", r"^amp_"),
    ("Optimove", "Engagement (push, email, in-app)", r"optimove\.net|optimove\.com", r""),
    ("Bloomreach / Exponea", "Customer data platform", r"exponea\.com|bloomreach\.com", r"^__exponea"),
    ("Emarsys", "Engagement (push, email, in-app)", r"emarsys\.(net|com)|scarabresearch", r"^emarsys"),
]
_CLM_RX = [(n, c, re.compile(p, re.I), re.compile(k) if k else None) for n, c, p, k in CLM]

# Lifecycle stages and the event names public specs use. GA4 names come from Google's recommended events; the Segment names from its lifecycle and ecommerce spec.
LIFECYCLE = [
    ("Acquire: land and identify the source", "page_view (with campaign data)", "Page / Campaign", "utm_* and click IDs kept on first touch"),
    ("Acquire: capture contact", "generate_lead, sign_up", "Signed Up / Lead Generated", "email or phone captured with opt-in state"),
    ("Activate: first value", "login, tutorial_complete, first_open, session_start", "Signed In / Application Opened", "login method and a stable user_id"),
    ("Engage: browse and intent", "view_item, search, add_to_wishlist, select_content", "Product Viewed / Products Searched / Product Added to Wishlist", "item_id, category, price"),
    ("Convert: basket and pay", "add_to_cart, begin_checkout, add_payment_info, purchase", "Product Added / Checkout Started / Payment Info Entered / Order Completed", "order_id (transaction_id), value, currency, items"),
    ("Retain: return and re-engage", "user_engagement, notification_open, notification_receive, app_update", "Push Notification Tapped / Application Updated", "campaign and message IDs on opens"),
    ("Reactivate and churn", "app_remove (export only), subscription cancel", "Subscription Cancelled / Application Uninstalled", "reason and last-active date"),
    ("Preferences and consent", "consent update, unsubscribe", "Email Unsubscribed / Consent Updated", "channel-level opt-in and opt-out state"),
]
CLM_EVENTS = ["sign_up", "login", "generate_lead", "view_item", "search", "add_to_cart", "begin_checkout", "purchase", "first_open", "session_start", "user_engagement",
              "notification_open", "notification_receive", "app_update", "screen_view"]
SDK_MEDIA = {"AppsFlyer", "Adjust", "Branch", "Singular", "Kochava", "Meta App Events", "Google Mobile Ads"}
SDK_CLM = {"CleverTap", "MoEngage", "WebEngage", "Braze", "OneSignal", "Segment", "Mixpanel", "Amplitude"}
ENGAGEMENT = "Engagement (push, email, in-app)"
CMP_HOSTS = re.compile(r"cookielaw\.org|onetrust\.com|cookiebot\.com|usercentrics\.eu|didomi\.io|hs-banner\.com|trustarc\.com|termly\.io|iubenda\.com|osano\.com|cookieyes\.com|consentmanager\.net|quantcast\.mgr|consent\.cookiefirst|cookiepro\.com|transcend\.io|ketch\.com|sourcepoint|privacy-mgmt\.com", re.I)
CMP_COOKIES = re.compile(r"^__hs_cookie_cat_pref$|^__hs_opt_out$|^OptanonConsent$|^OptanonAlertBoxClosed$|^CookieConsent$|^cookieyes-consent$|^didomi_token$|^cmplz_|^euconsent|^usprivacy$|^TCF", re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+(?:@|%40)[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_STATIC_TLD = {"png", "jpg", "jpeg", "gif", "webp", "avif", "svg", "ico", "css", "js", "map", "woff", "woff2", "ttf", "otf", "mp4", "webm", "json", "html", "xml", "pdf", "txt"}


def find_email(text):
    """The first real e-mail address in some text. File names such as hero@2x.webp are not e-mail addresses."""
    for m in EMAIL_RE.finditer(text or ""):
        tld = m.group(0).rsplit(".", 1)[-1].lower()
        dom = re.split(r"@|%40", m.group(0))[-1]
        if tld in _STATIC_TLD or re.match(r"^\d+x\.", dom, re.I):
            continue
        return m
    return None


GOOGLE_HOSTS = ("google-analytics.com", "googletagmanager.com", "doubleclick.net", "google.com", "googleadservices.com", "googlesyndication.com", "gstatic.com")
SS_VENDORS = re.compile(r"stape\.(io|jp)|addingwell\.com|zaraz|\.analytics\.tags\.|sgtm|jentis", re.I)  # strong: seen in a host or a path
SS_HOST_ONLY = re.compile(r"(^|\.)tagging\.|tracking-server", re.I)  # weaker words: only counted when they are part of the host name


def _site_root(host):
    """The registrable domain, for example shop.example.co.uk -> example.co.uk, so a first-party check does not match every .co.uk site."""
    parts = host.lower().split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net", "gov", "ac") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])
SS_HOST = re.compile(r"^(sgtm[\w-]*|ss|sst|gtm\d*|tags?|tagging|server|collect|metrics|data|events?|analytics|capig|ga|stats)$", re.I)
LIB_JS = re.compile(r"\.js(\?|$)", re.I)
ID_KEYS = re.compile(r"^(user_?id|userid|customer_?id|crm_?id|member_?id|account_?id|uid|visitor_?id|profile_?id|login_?state|logged_?in)$", re.I)


# ------------------------------------------------------------------------------------------------ extraction
def _finding(check, status, detail, host=""):
    return dict(scope="PAGE", account=host, entity=host, entity_id=host, check=check, status=status, detail=detail)


def media_hits(cap):
    out = []
    for r in (cap or {}).get("requests", []):
        u = r.get("url", "")
        for name, rx, fn, _c in _MEDIA_RX:
            if rx.search(u):
                body = r.get("post") or ""
                try:
                    h = fn(r, _q(u), body)
                except Exception:  # noqa: BLE001 a parser must never stop the audit
                    h = dict(id="", event="", eid="", value="", currency="", matched=False)
                h.update(platform=name, phase=r.get("phase", "load"), status=r.get("status"), url=u, script=bool(LIB_JS.search(urlparse(u).path or "")) and not h.get("event"), failed=bool(r.get("error") or r.get("blocked_reason") or (r.get("status") or 0) >= 400))
                out.append(h)
                break
    return out


def clm_hits(cap):
    out = []
    for r in (cap or {}).get("requests", []):
        u = r.get("url", "")
        for name, cat, rx, _c in _CLM_RX:
            if rx.search(u):
                out.append(dict(platform=name, category=cat, phase=r.get("phase", "load"), url=u, post=(r.get("post") or ""), failed=bool(r.get("error") or r.get("blocked_reason") or (r.get("status") or 0) >= 400)))
                break
    return out


def _cookie_names(cap):
    return [c.get("name", "") for c in (cap or {}).get("cookies", [])]


def _layer_events(page):
    """Event names seen in the dataLayer and in GA4 hits for one page."""
    cap, an = page.get("cap") or {}, page.get("an") or {}
    dl, ga = set(), set()
    for e in cap.get("datalayer", []):
        v = e.get("v")
        if isinstance(v, dict) and v.get("event"):
            dl.add(str(v["event"]))
    for e in (an.get("hits") or {}).get("ga4", []):
        if e.get("en") and e["en"] != "(batched)":
            ga.add(e["en"])
    return dl, ga


def _id_signals(page):
    cap = page.get("cap") or {}
    found = set()
    for e in cap.get("datalayer", []):
        v = e.get("v")
        if isinstance(v, dict):
            for k, val in v.items():
                if ID_KEYS.search(str(k)) and val not in (None, "", False, "false", "0"):
                    found.add(f"dataLayer {k}")
    for r in cap.get("requests", []):
        if "google-analytics.com/g/collect" in r.get("url", "") or "/g/collect" in r.get("url", ""):
            q = _q(r["url"])
            if q.get("uid"):
                found.add("GA4 user_id (uid)")
    return sorted(found)


def _tag_text(c):
    out = []
    for t in c.get("tags", []):
        out.append(f"{t.get('name', '')} {t.get('type', '')} {json.dumps(t.get('parameter', ''), default=str)[:800]}")
    return out


def _in_containers(containers, rxs):
    """How many container tags look like each platform (by name, type or script text)."""
    res = collections.Counter()
    for c in (containers or {}).values():
        for text in _tag_text(c):
            for name, rx in rxs:
                if rx.search(text):
                    res[name] += 1
    return res


def _export_events(evidence):
    ev = (evidence or {}).get("events") or []
    seen = {}
    for e in ev:
        for row in e.get("events", []):
            try:
                seen[str(row[0])] = seen.get(str(row[0]), 0) + int(str(row[1]).replace(",", ""))
            except (ValueError, IndexError):
                seen[str(row[0])] = seen.get(str(row[0]), 0)
    return seen


def _tab(ok):
    return "Yes" if ok else "No"


def server_side(pages):
    """Evidence of server-side or first-party tagging in the network logs: [(kind, host, example)]. A browser audit cannot see what a server sends on to
    an ad platform, but it can see that events go to a first-party or tagging-server address instead of the vendor."""
    found = {}
    for p in pages:
        cap = p.get("cap") or {}
        page_host = (p.get("an") or {}).get("page_host", "")
        for r in cap.get("requests", []):
            host, u = (r.get("host") or "").lower(), r.get("url", "")
            if not host or host.endswith(GOOGLE_HOSTS):
                continue
            path = urlparse(u).path or ""
            label = host.split(".")[0]
            kind = ""
            if re.search(r"/g/collect|/j/collect|/gtag/js|/gtm\.js|/gtag/destination", path) and (r.get("third_party") is not None):
                kind = "Google tag served or collected from a non-Google address"
            elif SS_VENDORS.search(host) or SS_VENDORS.search(path) or SS_HOST_ONLY.search(host):
                kind = "Tagging-server vendor or edge tagging"
            elif SS_HOST.match(label) and (r.get("type") or "") in ("XHR", "Fetch", "Ping", "Image", "Other") and page_host and host != page_host and _site_root(host) == _site_root(page_host):
                kind = "Likely first-party tagging endpoint"
            elif "/capig" in path or ("/events/v1" in path and "facebook" not in host):
                kind = "Meta Conversions API gateway"
            if kind:
                found.setdefault((kind, host), u)
    return [(k, h, u) for (k, h), u in found.items()]


SERVER_COOKIES = re.compile(r"^(FPID|FPLC|_ga|_ga_[A-Z0-9]+|_fbp|_fbc|_gcl_au|_gcl_aw|_ttp|_scid|_pin_unauth)$")
VENDOR_HOSTS = re.compile(r"(facebook|fbcdn|google|doubleclick|googleadservices|googletagmanager|tiktok|pinterest|pinimg|snapchat|sc-static|linkedin|licdn|reddit|twitter|ads-twitter|bing|clarity)", re.I)


def server_proof(pages):
    """Evidence from the browser that a server copy of the events exists, even though the server's own traffic cannot be seen.
    Returns dict(handoff=[(event id, host, platform)], cookies=[(name, host)]).
    handoff: an event ID sent to a Meta or TikTok pixel also appears in a request to a non-vendor address, so the same ID is being passed to the site's own
             endpoint, which is how a server container or the Conversions API deduplicates against the browser event.
    cookies: analytics or ad cookies marked HttpOnly (JavaScript cannot create those), or Google's FPID, so a server is setting them (a server container
             with first-party cookie management)."""
    handoff, cookies = [], []
    for p in pages:
        cap = p.get("cap") or {}
        reqs = cap.get("requests", [])
        eids = {}
        for h in media_hits(cap):
            e = str(h.get("eid") or "")
            if len(e) >= 8:
                eids[e] = h["platform"]
        if eids:
            for r in reqs:
                host = (r.get("host") or urlparse(r.get("url", "")).netloc or "").lower()
                if not host or VENDOR_HOSTS.search(host):
                    continue
                blob = (r.get("url", "") or "") + " " + (r.get("post") or "")
                for e, plat in eids.items():
                    if e in blob and (e, host) not in [(a, b) for a, b, _c in handoff]:
                        handoff.append((e, host, plat))
        for c in cap.get("cookies", []):
            n = c.get("name", "")
            if SERVER_COOKIES.match(n) and (c.get("httpOnly") or n in ("FPID", "FPLC")) and (n, c.get("domain", "")) not in cookies:
                cookies.append((n, c.get("domain", "")))
    return dict(handoff=handoff, cookies=cookies)


# Funnel stage of the media table -> the page stages (from evidence.JOURNEY) where it can be seen
STAGE_PAGES = {"Page view": ["Home"], "Content or product view": ["Product or detail", "Listing or category"], "Search": ["Search"], "Add to cart": ["Cart", "Product or detail"],
               "Start checkout": ["Checkout or payment", "Cart"], "Add payment info": ["Checkout or payment"], "Purchase or payment": ["Thank-you or confirmation", "Checkout or payment"],
               "Lead or application": ["Application or lead form", "Thank-you or confirmation"], "Registration or sign-up": ["Sign-up", "Thank-you or confirmation"]}


def _visited(pages):
    urls = []
    for p in pages:
        urls.append(p.get("url", ""))
        urls += p.get("visited") or []
    return [u for u in dict.fromkeys(urls) if u]


def _journey_table(pages, evidence):
    """For each funnel stage: which audited or recorded pages look like it, and which sitemap pages could be added to cover it."""
    seen = _visited(pages)
    sm = (evidence or {}).get("sitemap") or {}
    cand = [t["url"] for t in sm.get("templates", [])]
    rows = []
    for stage, js in STAGE_PAGES.items():
        have = [u for u in seen if set(ev_mod.stages_of(u)) & set(js) or (stage == "Page view" and urlparse(u).path in ("", "/"))]
        add = [u for u in cand if u not in seen and set(ev_mod.stages_of(u)) & set(js)][:2]
        rows.append([stage, str(len(have)), ", ".join(h[:60] for h in have[:2]) or "none", ", ".join(a[:60] for a in add) or ("-" if have else "none in sitemap: record it as a HAR file")])
    return rows


# ------------------------------------------------------------------------------------------------ media view
def media(pages, evidence, containers):
    F, B = [], []
    H = lambda lv, t: B.append(("h", lv, t))
    P = lambda t: B.append(("p", t))
    T = lambda head, rows: B.append(("table", head, rows))
    L = lambda items: B.append(("ul", items))
    hits, cookies, dl_all, ga_all, host = [], [], set(), set(), ""
    for p in pages:
        cap = p.get("cap") or {}
        if not cap:
            continue
        host = host or (p.get("an") or {}).get("page_host", "")
        hits += media_hits(cap)
        cookies += _cookie_names(cap) + list((cap.get("consent") or {}).get("cookies_after") or [])
        d, g = _layer_events(p)
        dl_all |= d
        ga_all |= g
    has_cmp = any(CMP_COOKIES.search(c) for c in cookies) or any(CMP_HOSTS.search(r.get("host") or "") for p in pages for r in (p.get("cap") or {}).get("requests", []))
    by = collections.defaultdict(list)
    for h in hits:
        by[h["platform"]].append(h)
    cont_n = _in_containers(containers, [(n, rx) for n, rx, _f, _c in _MEDIA_RX])
    # event hits only: library downloads (fbevents.js and similar) are not events
    ev_by = {k: [h for h in v if not h.get("script")] for k, v in by.items()}

    H(3, "What the media team needs from this site")
    P("Paid media runs on three things: events that reach each platform with the right name, value and identifiers; a click or customer identifier that survives from "
      "the ad click to the conversion; and consent that lets the pixels fire legally. This view checks all three from the network log, cookies, dataLayer, containers and any "
      "files you uploaded. Server-side events (Conversions API and similar) are invisible to a browser audit, so the view says what to confirm with the platform's own tools.")
    # platform matrix
    H(3, "Platform readiness matrix")
    rows = []
    for name, rx, _fn, crx in _MEDIA_RX:
        hs = by.get(name, [])
        cks = sorted({c for c in cookies if crx.search(c)})
        if not hs and not cont_n.get(name) and not cks:
            continue
        evs = collections.Counter(h["event"] for h in hs if h["event"] and not h.get("script"))
        ids = sorted({h["id"] for h in hs if h["id"]})
        rows.append([name, "Yes" if hs else "No", str(cont_n.get(name, 0)), ", ".join(ids[:3]) or "-", ", ".join(f"{k} x{v}" for k, v in evs.most_common(6)) or "-",
                     "Yes" if any(h["eid"] for h in hs) else "No" if hs else "-", "Yes" if any(h["value"] and h["currency"] for h in hs) else "No" if hs else "-",
                     ", ".join(cks[:3]) or "none", str(sum(1 for h in hs if h["failed"]))])
    if rows:
        T(["Platform", "Hits seen", "Tags in containers", "IDs", "Events seen", "Event ID", "Value and currency", "Cookies", "Failed"], rows)
    else:
        P("No paid-media pixel was seen on the captured page(s) and none was found in the containers read. If media is running, the pixels may sit behind consent, load on "
          "other pages (checkout, thank-you), or run server-side. Capture those pages to see them.")
    F.append(_finding("Media platforms detected", "INFO", f"{len(by)} platform(s) seen in the network log: {', '.join(sorted(by)) or 'none'}", host))

    # coverage by stage
    H(3, "Funnel coverage: where each stage is seen")
    P("Each row shows whether the stage's standard event was seen in the dataLayer, in GA4 and at the media pixels, across every page you audited or recorded.")
    stage_rows = []
    for st in FUNNEL:
        ga_name = st[1]
        stage_rows.append([st[0], ga_name, _tab(ga_name in dl_all), _tab(ga_name in ga_all), _stage_pixels(st, by)])
    T(["Stage", "GA4 name", "In dataLayer", "Sent to GA4", "Seen at media pixels"], stage_rows)
    H(3, "Journey coverage: which pages stand for each stage")
    T(["Stage", "Pages audited or recorded", "Examples", "Pages from the sitemap that could be added"], _journey_table(pages, evidence))
    P("A single page only shows some stages: a landing page shows page views and the purchase appears only on the thank-you page. Choose Funnel pages (one per stage) to have the tool pick "
      "them from the sitemap, or record the real journey in your browser and upload it as a HAR file to see every stage, including the ones behind a login or a payment.")

    # export coverage
    exp = _export_events(evidence)
    if exp:
        miss = [e for e in MEDIA_EVENTS if e not in exp]
        H(3, "Event coverage in the GA4 events export")
        T(["Event", "Rows in export"], [[e, f"{exp[e]:,}" if e in exp else "missing"] for e in MEDIA_EVENTS])
        F.append(_finding("Media event coverage in export", "WARN" if miss else "PASS",
                          (f"These events that media platforms optimise on are missing from the GA4 export: {', '.join(miss)}." if miss else "Every funnel event media platforms optimise on is present in the GA4 export."), host))

    # checks
    meta_h = ev_by.get("Meta Pixel", [])
    if meta_h:
        no_eid = [h for h in meta_h if not h["eid"]]
        F.append(_finding("Meta event ID for deduplication", "WARN" if no_eid else "PASS",
                          (f"{len(no_eid)} of {len(meta_h)} Meta Pixel events carry no event ID (eid). If the Conversions API also sends these events, Meta cannot match the two copies and will count them twice."
                           if no_eid else "Every Meta Pixel event carries an event ID, so browser and server copies can be matched."), host))
        pur = [h for h in meta_h if h["event"].lower() == "purchase"]
        if pur:
            bad = [h for h in pur if not (h["value"] and h["currency"])]
            F.append(_finding("Meta Purchase value and currency", "FAIL" if bad else "PASS",
                              ("A Purchase event is sent without value or currency, so purchase value optimisation and ROAS reporting are impossible." if bad else "Purchase events carry value and currency."), host))
        ids = sorted({h["id"] for h in meta_h if h["id"]})
        F.append(_finding("Meta pixel IDs", "WARN" if len(ids) > 1 else "PASS", (f"{len(ids)} Meta pixel IDs fire on this page ({', '.join(ids)}). Confirm each is intended; duplicate pixels double-count." if len(ids) > 1 else "One Meta pixel fires."), host))
        nonstd = sorted({h["event"] for h in meta_h if h["event"] and h["event"] not in META_STANDARD})
        if nonstd:
            F.append(_finding("Meta custom event names", "WARN", f"Custom event names are used instead of standard ones: {', '.join(nonstd[:8])}. Standard events are required for dynamic ads, catalog sales and Aggregated Event Measurement priorities.", host))
        F.append(_finding("Meta advanced matching", "INFO" if any(h["matched"] for h in meta_h) else "WARN",
                          "Hashed customer data is sent with the pixel." if any(h["matched"] for h in meta_h) else "No hashed customer data (em, ph) is sent with the Meta pixel. Advanced matching and Conversions API customer parameters improve match quality.", host))
        if not any(re.match(r"^_fbp$", c) for c in cookies):
            F.append(_finding("Click and browser IDs kept", "WARN", "Meta hits are sent but the _fbp cookie is not present, so the browser ID is missing from events.", host))
    gh = ev_by.get("Google Ads", [])
    if gh:
        conv = [h for h in gh if h["event"] == "conversion"]
        if conv:
            novalue = [h for h in conv if not (h["value"] and h["currency"])]
            F.append(_finding("Google Ads conversion value", "WARN" if novalue else "PASS",
                              ("Google Ads conversions without value and currency cannot feed value-based bidding." if novalue else "Google Ads conversions carry value and currency."), host))
            noid = [h for h in conv if not h["eid"]]
            F.append(_finding("Google Ads transaction ID", "WARN" if noid else "PASS",
                              ("Conversion hits carry no transaction ID (oid), so repeated loads of a thank-you page can double-count." if noid else "Conversion hits carry a transaction ID."), host))
            F.append(_finding("Google Ads enhanced conversions", "INFO" if any(h["matched"] for h in conv) else "WARN",
                              "Enhanced conversion data is sent." if any(h["matched"] for h in conv) else "No enhanced conversion data was seen on conversion hits. Enhanced conversions recover conversions lost to cookie limits.", host))
        if not any(re.match(r"^_gcl_(au|aw)", c) for c in cookies):
            F.append(_finding("Google click ID cookie", "WARN", "Google Ads hits are sent but no _gcl_au or _gcl_aw cookie is set. The Conversion Linker may be missing, so clicks cannot be tied to conversions.", host))
    for name, hs in by.items():
        late = [h for h in hs if h["phase"] != "after_consent"]
        if late and not has_cmp:
            F.append(_finding("Media pixels before consent", "WARN", f"{name} sent {len(late)} request(s) on load and no consent platform was found (cookie or script).", host))
        bad = [h for h in hs if h["failed"]]
        if bad:
            F.append(_finding("Media pixel requests failing", "WARN", f"{name}: {len(bad)} of {len(hs)} requests failed or were blocked.", host))
    # server-side and first-party tagging
    ss = server_side(pages)
    H(3, "Server-side and first-party tagging")
    if ss:
        T(["What was seen", "Host", "Example request"], [[k, h, _cut(u, 90)] for k, h, u in ss[:12]])
        F.append(_finding("Server-side tagging signal", "PASS", f"{len(ss)} server-side or first-party tagging endpoint(s) seen: {', '.join(sorted({h for _k, h, _u in ss})[:4])}. First one: {ss[0][0].lower()}, {_cut(ss[0][2], 80)}", host))
    else:
        P("No server-side or first-party tagging endpoint was seen, so events appear to go from the browser straight to each vendor. Ad blockers, browser tracking limits and consent "
          "choices can then remove conversions that a server container or the Conversions API would keep.")
        F.append(_finding("Server-side tagging signal", "WARN" if by else "INFO",
                          ("Events go from the browser straight to ad platforms and no server-side or first-party tagging endpoint was seen. Conversions lost to blockers and browser limits cannot be recovered."
                           if by else "No server-side or first-party tagging endpoint was seen."), host))
    sp = server_proof(pages)
    H(3, "Proof of a server copy, seen from the browser")
    if sp["handoff"] or sp["cookies"]:
        if sp["handoff"]:
            T(["Event ID", "Also sent to", "Pixel it came from"], [[e[:18], h, pl] for e, h, pl in sp["handoff"][:10]])
        if sp["cookies"]:
            T(["Cookie", "Domain"], [[n, d] for n, d in sp["cookies"][:10]])
        P("The first table shows an event ID that went to an ad pixel and also to the site's own address, which is how a server copy is matched to the browser event. "
          "The second shows cookies that only a server can set. Neither shows what the server sent on to the ad platform, but both are evidence that a server copy exists.")
        F.append(_finding("Server-side proof", "PASS", f"{len(sp['handoff'])} event ID(s) were also sent to the site's own address and {len(sp['cookies'])} cookie(s) were set by a server. "
                          "A server copy of the events very likely exists.", host))
    else:
        P("No event ID was seen going to the site's own address and no server-set analytics cookie was found. This does not prove there is no server copy: it may be sent without a shared "
          "event ID, which is the case Meta cannot deduplicate. Add the platform's event report to confirm.")
    srv = [(c.get("id", k), c["server"]) for k, c in (containers or {}).items() if c.get("server")]
    if srv:
        H(3, "Server containers read")
        T(["Container", "Clients", "Tags", "Meta API tags", "Google server tags"], [[cid, ", ".join(sorted(set(sv["clients"]))) or "none", str(sv["tags"]), str(sv["meta_tags"]), str(sv["google_tags"])] for cid, sv in srv])
        P("Settings in these exports were checked against the public Meta Conversions API tag template for server containers. See the findings for test codes, stored tokens, consent and optimistic scenario.")
    plat = (evidence or {}).get("platform") or []
    if plat:
        H(3, "Server-side events reported by the ad platforms")
        P("A browser audit cannot see what a server sends to an ad platform, but the platform's own event report can. These files were read from the exports you added.")
        for pe in plat:
            T([f"{pe['platform']} event", "Count", "By source"], [[e, f"{n:,}", src] for e, n, src in pe["events"][:40]])
    # apps
    apk = (evidence or {}).get("apk") or {}
    sdks = set((apk.get("facts") or {}).get("sdks") or [])
    if apk:
        att = sdks & SDK_MEDIA
        F.append(_finding("Mobile attribution SDK", "PASS" if att else "WARN",
                          (f"The app bundles {', '.join(sorted(att))}." if att else "No mobile attribution or ads SDK (AppsFlyer, Adjust, Branch, Singular, Kochava, Meta) was found in the app, so app installs and in-app conversions cannot be attributed to campaigns."), host))
        H(3, "App: media SDKs found")
        T(["SDK", "Role"], [[s, "Media and attribution"] for s in sorted(sdks & SDK_MEDIA)] or [["none", "-"]])

    # checklist
    H(3, "Checklist the media team should confirm")
    L(["Upload each platform's own event report (Meta Events Manager or Google Ads conversion export) in Add evidence to see server-side events and deduplication.",
       "Every campaign objective has a named conversion event, and each name matches the platform's standard event (Meta, TikTok and Pinterest all penalise custom names for optimisation).",
       "Purchase and lead events send a transaction or lead ID, value and currency, once per order, from the thank-you page or the server.",
       "Meta: pixel and Conversions API both send the same events with the same event_id; domain is verified; the highest-priority conversion is first in Aggregated Event Measurement.",
       "Google Ads: Conversion Linker runs on every page; enhanced conversions are on; Consent Mode v2 passes ad_user_data and ad_personalization; GA4 is linked to Google Ads and the right key events are imported.",
       "Click IDs (gclid, gbraid, wbraid, fbclid, ttclid, li_fat_id, epik, msclkid, scclid) are captured on landing, stored first-party and passed with the lead or order.",
       "UTM parameters follow one naming convention and survive redirects; no internal links carry UTMs.",
       "Pixels fire only after consent where required, and the consent state reaches each platform (Consent Mode, limited data use, or equivalent).",
       "Server-side or first-party tagging, if used, receives the same event_id as the browser event so platforms can de-duplicate.",
       "Offline or CRM conversions (leads that convert later) are uploaded back to the ad platforms with the click ID."])
    H(3, "Public references used")
    L([f"{t}: {u}" for t, u in (SRC_META, SRC_DEDUP, SRC_GA4EV, SRC_ADS, SRC_STAPE, SRC_TP)])
    H(3, "Standard event names by platform")
    T(FUNNEL_HEAD, [list(s) for s in FUNNEL])
    return F, B


def _cut(s, n=90):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + "..."


def _stage_pixels(stage, by):
    """Platforms whose hits include this stage's standard event name."""
    names = []
    pos = {"Meta Pixel": 2, "Pinterest Tag": 4, "TikTok Pixel": 5, "Snap Pixel": 7, "Reddit Pixel": 8}
    by = {k: [h for h in v if not h.get("script")] for k, v in by.items()}
    for plat, i in pos.items():
        want = {x.strip().lower() for x in re.split(r"[/]", stage[i])}
        if any(h["event"].lower() in want for h in by.get(plat, [])):
            names.append(plat.split(" ")[0])
    if stage[0] in ("Purchase or payment", "Lead or application", "Registration or sign-up") and any(h["event"] == "conversion" for h in by.get("Google Ads", [])):
        names.append("Google Ads (conversion)")
    return ", ".join(dict.fromkeys(names)) or "not seen"


# ------------------------------------------------------------------------------------------------ CLM view
def clm(pages, evidence, containers):
    F, B = [], []
    H = lambda lv, t: B.append(("h", lv, t))
    P = lambda t: B.append(("p", t))
    T = lambda head, rows: B.append(("table", head, rows))
    L = lambda items: B.append(("ul", items))
    hits, cookies, dl_all, ga_all, ids, host = [], [], set(), set(), set(), ""
    for p in pages:
        cap = p.get("cap") or {}
        if not cap:
            continue
        host = host or (p.get("an") or {}).get("page_host", "")
        hits += clm_hits(cap)
        cookies += _cookie_names(cap)
        d, g = _layer_events(p)
        dl_all |= d
        ga_all |= g
        ids |= set(_id_signals(p))
    has_cmp = any(CMP_COOKIES.search(c) for c in cookies) or any(CMP_HOSTS.search(r.get("host") or "") for p in pages for r in (p.get("cap") or {}).get("requests", []))
    by = collections.defaultdict(list)
    for h in hits:
        by[h["platform"]].append(h)
    cont_n = _in_containers(containers, [(n, rx) for n, _c, rx, _k in _CLM_RX])
    cat = {n: c for n, c, _r, _k in _CLM_RX}

    H(3, "What the CLM team needs from this site")
    P("Customer lifecycle management works on people, not pages. It needs a stable identity (who is this, across web, app and e-mail), the events that move a person through "
      "acquire, activate, engage, convert and retain, the consent and channel preferences that say how each person may be contacted, and clean hand-offs between the site, the "
      "CDP or CRM and the engagement tool. This view checks what the audit can see of all four.")
    H(3, "Platform inventory")
    rows = []
    for name, c, rx, krx in _CLM_RX:
        hs = by.get(name, [])
        cks = sorted({k for k in cookies if krx and krx.search(k)})
        if not hs and not cont_n.get(name) and not cks:
            continue
        rows.append([name, c, str(len(hs)), str(cont_n.get(name, 0)), ", ".join(cks[:3]) or "none", str(sum(1 for h in hs if h["failed"]))])
    if rows:
        T(["Platform", "Category", "Requests", "Tags in containers", "Cookies", "Failed"], rows)
    else:
        P("No CRM, CDP, e-mail or push platform was seen on the captured page(s) or found in the containers read. They may load only for logged-in users, after consent, or from the server.")
    F.append(_finding("CLM platforms detected", "INFO", f"{len(by)} platform(s) seen: {', '.join(sorted(by)) or 'none'}", host))
    eng = sorted(n for n in set(by) | set(cont_n) if cat.get(n) == ENGAGEMENT)
    if len(eng) > 1:
        F.append(_finding("Overlapping engagement platforms", "WARN", f"{len(eng)} engagement tools are present ({', '.join(eng)}). Two tools sending push, e-mail or in-app messages to the same person causes duplicate messages and split profiles.", host))
    cdp = sorted(n for n in set(by) | set(cont_n) if cat.get(n) == "Customer data platform")
    if len(cdp) > 1:
        F.append(_finding("Overlapping data platforms", "WARN", f"{len(cdp)} customer data platforms are present ({', '.join(cdp)}). Confirm which one is the source of truth for identity.", host))
    if hits and not has_cmp:
        late = sorted({h["platform"] for h in hits if h["phase"] != "after_consent"})
        if late:
            F.append(_finding("CLM tools before consent", "WARN", f"{', '.join(late)} contacted their servers on load and no consent platform was found (cookie or script). Profiles, device tokens and behaviour data should wait for the right consent.", host))
    for name, hs in by.items():
        em = [h for h in hs if "?" in h["url"] and find_email(h["url"].split("?", 1)[-1])]
        if em:
            F.append(_finding("Personal data in CLM request URLs", "WARN", f"{name}: {len(em)} request(s) carry an e-mail address in the web address, where it is stored in logs and caches. Send identifiers in the request body.", host))
        if any(h["failed"] for h in hs):
            F.append(_finding("CLM requests failing", "WARN", f"{name}: {sum(1 for h in hs if h['failed'])} of {len(hs)} requests failed or were blocked.", host))

    H(3, "Identity")
    if ids:
        L(sorted(ids))
        F.append(_finding("Identity signal", "PASS", f"A stable user identifier reaches the data layer or GA4: {', '.join(sorted(ids))}.", host))
    else:
        P("No user identifier was seen in the dataLayer or GA4 hits. On a logged-out page this is normal, so repeat the audit on a logged-in journey.")
        F.append(_finding("Identity signal", "WARN" if hits else "INFO", ("A CLM platform is present but no stable user ID (user_id, customer_id, crm_id) reaches the dataLayer or GA4 on this page. Without one, web, app and CRM behaviour cannot be joined. If this page is logged out, repeat on a logged-in page." if hits else "No stable user identifier was seen. Repeat on a logged-in page."), host))

    H(3, "Lifecycle events: what a CLM programme runs on")
    T(["Lifecycle stage", "GA4 events", "Segment spec names", "What each event should carry"], [list(r) for r in LIFECYCLE])
    life_rows = []
    for e in CLM_EVENTS:
        life_rows.append([e, _tab(e in dl_all), _tab(e in ga_all)])
    H(3, "Lifecycle events seen on the audited page(s)")
    T(["Event", "In dataLayer", "Sent to GA4"], life_rows)
    exp = _export_events(evidence)
    if exp:
        miss = [e for e in CLM_EVENTS if e not in exp]
        H(3, "Lifecycle event coverage in the GA4 events export")
        T(["Event", "Rows in export"], [[e, f"{exp[e]:,}" if e in exp else "missing"] for e in CLM_EVENTS])
        F.append(_finding("CLM event coverage in export", "WARN" if miss else "PASS",
                          (f"These lifecycle events are missing from the GA4 export: {', '.join(miss)}. CLM journeys, win-back and churn flows cannot be triggered or measured without them." if miss else "Every lifecycle event the CLM programme needs is in the GA4 export."), host))
        if not (exp.get("login") or exp.get("sign_up")):
            F.append(_finding("Sign-up and login events", "WARN", "Neither sign_up nor login appears in the export, so new-customer and returning-customer journeys cannot be separated.", host))

    apk = (evidence or {}).get("apk") or {}
    if apk:
        sdks = set((apk.get("facts") or {}).get("sdks") or [])
        perms = [p.rsplit(".", 1)[-1] for p in (apk.get("facts") or {}).get("permissions") or []]
        clm_sdk = sdks & SDK_CLM
        eng_sdk = clm_sdk & {"CleverTap", "MoEngage", "WebEngage", "Braze", "OneSignal"}
        H(3, "App: CLM SDKs and push")
        T(["Item", "Detail"], [["Engagement and CDP SDKs", ", ".join(sorted(clm_sdk)) or "none found"], ["Push permission declared", "Yes" if "POST_NOTIFICATIONS" in perms else "No"],
                               ["Consent library", ", ".join((apk.get("facts") or {}).get("consent") or []) or "none found"]])
        F.append(_finding("CLM SDK in app", "PASS" if clm_sdk else "WARN",
                          (f"The app bundles {', '.join(sorted(clm_sdk))}." if clm_sdk else "No engagement, push or CDP SDK (Braze, MoEngage, CleverTap, WebEngage, OneSignal, Segment) was found in the app, so push and in-app journeys cannot run from it."), host))
        if len(eng_sdk) > 1:
            F.append(_finding("Overlapping engagement SDKs in app", "WARN", f"The app bundles {len(eng_sdk)} engagement SDKs ({', '.join(sorted(eng_sdk))}). Each registers a push token and can send duplicate messages.", host))
        if eng_sdk and "POST_NOTIFICATIONS" not in perms:
            F.append(_finding("Push permission", "WARN", "A push SDK is bundled but the POST_NOTIFICATIONS permission is not declared, so on current Android versions users are never asked and push cannot be delivered.", host))

    H(3, "Journey coverage: which pages stand for each stage")
    T(["Stage", "Pages audited or recorded", "Examples", "Pages from the sitemap that could be added"], _journey_table(pages, evidence))
    P("Identity and lifecycle events appear on login, sign-up, checkout and confirmation pages. Upload a HAR recording of a logged-in journey to cover them.")
    H(3, "Checklist the CLM team should confirm")
    L(["One stable customer ID is created at sign-up or first lead, sent as user_id to GA4 and as the external ID to the CDP and engagement tool, and never changes.",
       "Anonymous activity is merged into the known profile on login or lead capture (identify call or equivalent), on web and in the app.",
       "Each lifecycle stage above has an event with the properties listed, named the same on web, app and server.",
       "E-mail, SMS, WhatsApp and push each have their own opt-in state, captured with a time stamp and source, and honoured by the engagement tool and the ad audiences.",
       "Consent changes reach every tool (CDP, engagement, advertising) within minutes, including withdrawal.",
       "Web push asks for permission after value is shown, not on load, and the push token is tied to the customer ID.",
       "Order, application or lead status changes (approved, declined, disbursed, cancelled) are sent to the CLM tool from the back end, so messages follow the real state.",
       "E-mail addresses and phone numbers are not placed in web addresses, and are hashed before they are sent to advertising platforms.",
       "Unsubscribe, bounce and complaint data flows back to the CRM so suppressed people are never messaged again.",
       "Only one engagement tool and one source of truth for identity exist per channel."])
    H(3, "Public references used")
    L([f"{t}: {u}" for t, u in (SRC_SEGMENT, SRC_GA4EV, SRC_STAPE, SRC_TP)])
    return F, B


def analyze(lens, pages, evidence=None, containers=None):
    """lens: 'media', 'clm' or 'full' (both views). Returns dict(findings, sections=[(title, blocks)])."""
    pages = [p for p in (pages or []) if p]
    secs, findings = [], []
    if lens in ("media", "full"):
        f, b = media(pages, evidence, containers)
        findings += f
        secs.append(("Media team view: pixels, events and click IDs", b))
    if lens in ("clm", "full"):
        f, b = clm(pages, evidence, containers)
        findings += f
        secs.append(("CLM team view: identity, lifecycle events and channels", b))
    return dict(findings=findings, sections=secs)


# ------------------------------------------------------------------------------------------------ check metadata for the report
META = {
    "Media event coverage in export": ("Media", "Analytics", "S", "A new GA4 export shows every funnel event media platforms optimise on."),
    "Meta event ID for deduplication": ("Media", "Tag management", "M", "Every Meta Pixel event carries an event ID equal to the Conversions API event_id; Events Manager shows deduplication above 90 percent."),
    "Meta Purchase value and currency": ("Media", "Tag management", "S", "Purchase events show value and currency in Events Manager test events."),
    "Meta pixel IDs": ("Media", "Marketing", "S", "Only the documented Meta pixel fires on each template."),
    "Meta custom event names": ("Media", "Marketing", "S", "Optimisation events use Meta standard names."),
    "Meta advanced matching": ("Media", "Marketing", "M", "Event match quality for key events is 6 or higher with hashed customer data."),
    "Click and browser IDs kept": ("Media", "Tag management", "S", "The _fbp cookie exists after the Meta pixel loads."),
    "Google Ads conversion value": ("Media", "Marketing", "S", "Conversion hits carry value and currency in Tag Assistant."),
    "Google Ads transaction ID": ("Media", "Tag management", "S", "Conversion hits carry a unique transaction ID and reloads do not double-count."),
    "Google Ads enhanced conversions": ("Media", "Marketing", "M", "Enhanced conversions diagnostics in Google Ads show Recording."),
    "Google click ID cookie": ("Media", "Tag management", "S", "The Conversion Linker runs on every page and _gcl_au exists."),
    "Media pixels before consent": ("Consent and privacy", "Legal and tag management", "M", "No media pixel request is sent before consent where consent is required."),
    "Media pixel requests failing": ("Media", "Tag management", "S", "Every media pixel request returns a success status."),
    "Mobile attribution SDK": ("App", "Mobile development", "M", "The release build bundles one attribution SDK and install events reach the ad platform."),
    "CLM event coverage in export": ("CLM", "Analytics", "M", "A new GA4 export shows every lifecycle event the CLM programme needs."),
    "Sign-up and login events": ("CLM", "Web development", "S", "sign_up and login events fire with a method and the customer ID."),
    "Overlapping engagement platforms": ("CLM", "CLM", "L", "One engagement tool sends each channel."),
    "Overlapping data platforms": ("CLM", "CLM", "L", "One customer data platform is the documented source of identity."),
    "CLM tools before consent": ("Consent and privacy", "Legal and tag management", "M", "No CLM tool creates a profile or token before the right consent."),
    "Personal data in CLM request URLs": ("Consent and privacy", "Web development", "S", "No CLM request carries an e-mail or phone number in the address."),
    "CLM requests failing": ("CLM", "Web development", "S", "Every CLM request returns a success status."),
    "Identity signal": ("CLM", "Web development", "M", "A stable user ID reaches the dataLayer, GA4 and the CLM tool on logged-in pages."),
    "CLM SDK in app": ("App", "Mobile development", "M", "The release build bundles the agreed engagement SDK and push tokens register."),
    "Overlapping engagement SDKs in app": ("App", "Mobile development", "M", "One engagement SDK remains in the app."),
    "Push permission": ("App", "Mobile development", "S", "POST_NOTIFICATIONS is declared and the prompt is shown after value."),
}
knowledge.GUIDES.update({
    "Meta event ID for deduplication": dict(why="When the browser pixel and the Conversions API both report the same purchase, Meta uses the event name and event ID to count it once. Without an ID, it is counted twice, which inflates results and misleads bidding.",
                                            fix="Generate one ID per event in the page, pass it to the pixel as eventID and to the server call as event_id, and keep the event names identical.", source=SRC_DEDUP),
    "Meta Purchase value and currency": dict(why="Value and currency are required for Purchase events. Without them Meta cannot optimise for value or report return on ad spend.", fix="Send value as a number and currency as a three-letter code on every Purchase.", source=SRC_META),
    "Meta pixel IDs": dict(why="More than one pixel on a page means events may be counted in two datasets, or a retired pixel may still collect data.", fix="Keep only the documented pixel per template and remove the rest.", source=SRC_META),
    "Meta custom event names": dict(why="Standard events unlock catalog ads, dynamic ads and event prioritisation. Custom names often cannot be used for those.", fix="Rename optimisation events to Meta standard events and keep custom ones for reporting only.", source=SRC_META),
    "Meta advanced matching": dict(why="Hashed e-mail and phone sent with events raise match quality, which improves attribution and delivery.", fix="Send hashed customer data from forms and logins, with consent, through the pixel and the Conversions API.", source=SRC_DEDUP),
    "Click and browser IDs kept": dict(why="The _fbp browser ID helps Meta match events to people. Its absence lowers match quality.", fix="Make sure the pixel can set first-party cookies and that nothing clears them.", source=SRC_META),
    "Google Ads conversion value": dict(why="Value-based bidding needs a value and currency on every conversion.", fix="Pass value and currency in the conversion tag from the dataLayer.", source=SRC_ADS),
    "Google Ads transaction ID": dict(why="A transaction ID lets Google Ads ignore repeat conversions for the same order.", fix="Pass the order ID as the transaction ID on the conversion tag.", source=SRC_ADS),
    "Google Ads enhanced conversions": dict(why="Enhanced conversions send hashed first-party data to recover conversions that cookies miss.", fix="Turn on enhanced conversions and send hashed e-mail, phone or address from the confirmation page, with consent.", source=SRC_ADS),
    "Google click ID cookie": dict(why="Google Ads stores the click ID in first-party cookies so a later conversion can be tied to the click.", fix="Add the Conversion Linker tag to fire on all pages and check for _gcl_au and _gcl_aw.", source=SRC_ADS),
    "Media pixels before consent": dict(why="Advertising pixels set identifiers and share behaviour with ad platforms. Many laws and platform policies require consent first.", fix="Gate each pixel by consent state in the tag manager and test with a clean browser profile.", source=SRC_STAPE),
    "Media pixel requests failing": dict(why="A failing pixel request means conversions are lost for that platform.", fix="Check blockers, CSP rules, and the pixel ID, and re-test in each platform's debugging tool.", source=SRC_STAPE),
    "Mobile attribution SDK": dict(why="Without an attribution SDK, installs and in-app conversions cannot be tied to campaigns.", fix="Add the agreed attribution SDK and test installs and events in its dashboard.", source=SRC_GA4EV),
    "Media event coverage in export": dict(why="Platforms optimise on standard funnel events. A missing event removes a signal and a campaign objective.", fix="Add the missing events to the tracking plan and the dataLayer, then re-export to confirm.", source=SRC_GA4EV),
    "CLM event coverage in export": dict(why="Lifecycle messaging triggers on events. A missing sign-up, login or purchase event stops whole journeys from running.", fix="Add the missing events with customer ID and the properties in the lifecycle table, then re-export to confirm.", source=SRC_SEGMENT),
    "Sign-up and login events": dict(why="New and returning customers need different journeys, and the two events are how a tool tells them apart.", fix="Fire sign_up and login with a method and the customer ID.", source=SRC_GA4EV),
    "Overlapping engagement platforms": dict(why="Two engagement tools can message the same person twice and keep two versions of the profile.", fix="Choose one tool per channel, migrate journeys, and remove the other.", source=SRC_TP),
    "Overlapping data platforms": dict(why="Two customer data platforms disagree on who a person is, which breaks audiences and reporting.", fix="Name one source of truth for identity and route the other tools from it.", source=SRC_SEGMENT),
    "CLM tools before consent": dict(why="Profiles, tokens and behaviour data are personal data. Collecting them before consent can breach data protection rules.", fix="Load CLM scripts after the right consent and test with a clean profile.", source=SRC_STAPE),
    "Personal data in CLM request URLs": dict(why="Web addresses are stored in logs, caches and referrer headers. An e-mail in one is exposed in all of them.", fix="Move identifiers into the request body and hash where the destination allows.", source=SRC_STAPE),
    "CLM requests failing": dict(why="Failed CLM requests mean profiles and events are missing, so messages go to the wrong people.", fix="Check blockers, CSP, keys and endpoints in the CLM tool's debugger.", source=SRC_TP),
    "Identity signal": dict(why="Joining web, app and CRM behaviour needs one customer ID in every system.", fix="Send a stable user_id on login and sign-up to GA4 and the CLM tool, and keep it the same across web and app.", source=SRC_SEGMENT),
    "CLM SDK in app": dict(why="Push and in-app messaging need an engagement SDK in the app.", fix="Bundle the agreed SDK, register push tokens, and test a campaign on a release build.", source=SRC_SEGMENT),
    "Overlapping engagement SDKs in app": dict(why="Each SDK registers its own token and can send its own push, so people get duplicates.", fix="Keep one engagement SDK in the app.", source=SRC_TP),
    "Push permission": dict(why="From Android 13 an app must declare and request notification permission before it can show push.", fix="Declare POST_NOTIFICATIONS and ask after the user has seen value.", source=SRC_GA4EV),
})


for _p in ("Meta", "Google Ads", "Ad platform"):
    META[f"{_p} server-side events"] = ("Media", "Tag management", "M", f"The {_p} event report shows server events next to browser events for every conversion event.")
    META[f"{_p} events with no server copy"] = ("Media", "Tag management", "M", f"Each conversion event reaches {_p} from the browser and the server with one shared event ID.")
    META[f"{_p} browser and server overlap"] = ("Media", "Tag management", "S", "Every event that arrives from both sources shows deduplication above 90 percent.")
    META[f"{_p} deduplication rate"] = ("Media", "Tag management", "M", "Deduplication of overlapping browser and server events is above 90 percent.")
    META[f"{_p} event match quality"] = ("Media", "Marketing", "M", "Event match quality for every key event is 6 or higher.")
    for _k, _w, _f in (("server-side events", "Server events recover conversions that ad blockers, browser limits and consent choices remove from the browser.", "Send server events through the Conversions API or a server container, with one shared event ID per event."),
                       ("events with no server copy", "A conversion that only the browser reports is lost whenever the browser blocks it.", "Add a server copy for each conversion event and share the event ID."),
                       ("browser and server overlap", "Events that arrive from both sources are counted twice unless they share an event ID.", "Pass the same event ID from the page to the server and check deduplication in the platform."),
                       ("deduplication rate", "A low deduplication rate means the same conversion is being counted more than once.", "Make the event name and event ID identical in the browser and server events."),
                       ("event match quality", "Low match quality means the platform cannot tie events to people, which weakens attribution and delivery.", "Send hashed e-mail and phone, the browser ID and the click ID with each server event.")):
        knowledge.GUIDES[f"{_p} {_k}"] = dict(why=_w, fix=_f, source=SRC_DEDUP)
META["Server-side proof"] = ("Media", "Tag management", "S", "The same event ID reaches the pixel and the site's own server address for each conversion event.")
knowledge.GUIDES["Server-side proof"] = dict(why="A server copy of an event only recovers conversions if it carries the same event ID as the browser event.", fix="Pass the browser event ID to the server and send it with the server event.", source=SRC_DEDUP)
META["Server-side tagging signal"] = ("Media", "Tag management", "L", "Events reach ad platforms through a server container or first-party endpoint, verified in the network log.")
knowledge.GUIDES["Server-side tagging signal"] = dict(
    why="Sending events from a server you control, on your own domain, recovers conversions that ad blockers and browser tracking limits remove, and lets you control what is shared with each platform.",
    fix="Set up a server-side Tag Manager container on a first-party subdomain and the platforms' server APIs (Meta Conversions API, Google Ads and GA4 server events), sharing one event ID per event.", source=SRC_STAPE)


SRC_STAPE_FB = ("Stape Meta Conversions API tag for server containers (public template, GitHub)", "https://github.com/stape-io/facebook-tag")
for _name, _area, _own, _eff, _done, _why, _fix in (
        ("Server container read", "Media", "Tag management", "S", "The server container is documented with its clients, tags and owners.", "A server container decides what reaches ad platforms. It needs an owner and a record of what it does.", "Document the clients, tags and destinations, and review the container on a schedule."),
        ("Server container clients", "Media", "Tag management", "S", "The server container has a client for every source it receives.", "Without a client no request is claimed, so no event is processed.", "Add the GA4 client or the client for each source."),
        ("Server tags with no trigger", "Media", "Tag management", "S", "Every live server tag has a firing trigger.", "A tag without a trigger never runs, so events it should send are lost.", "Attach the intended trigger or delete the tag."),
        ("Meta test event code left on", "Media", "Tag management", "S", "No production Meta server tag has a Test ID.", "Events sent with a test code appear in the Test Events screen and are not used for optimisation or reporting.", "Remove the Test ID from the production tag and keep a separate test setup."),
        ("Access token stored in the container", "Media", "Security", "S", "The Meta access token is held in a secret variable and has been rotated.", "A token typed into a tag is in every export, backup and shared file of the container.", "Move the token to a constant or secret variable, then generate a new token in Events Manager."),
        ("Meta optimistic scenario", "Media", "Tag management", "S", "Optimistic Scenario is off, so tag status reflects Meta's response.", "With it on, failed deliveries to Meta look like successes.", "Turn it off and watch the tag's response in the server preview."),
        ("Meta server tag ignores consent", "Consent and privacy", "Legal and tag management", "M", "The Meta server tag sends only when marketing consent is given where it is required.", "Server events sent without consent defeat the choice the visitor made on the site.", "Set ad storage consent to required, and pass the consent state to the server."),
        ("Meta customer data mapping", "Media", "Tag management", "S", "Customer data is mapped and match quality is 6 or higher.", "Without mapped customer data the platform cannot match events to people.", "Map hashed e-mail, phone and browser IDs from the event data."),
        ("Recording coverage", "Collection", "Analytics", "S", "The recording covers every stage the media and CLM teams need.", "Stages that are not recorded cannot be checked.", "Record the missing steps and add them as another HAR file."),
        ("Recording request bodies", "Collection", "Analytics", "S", "The recording includes request bodies.", "Many tags send their event in the request body, which is unreadable without it.", "Record again with request content included."),
        ("Recording cookies", "Collection", "Analytics", "S", "The recording includes cookies.", "Click-ID and consent cookies cannot be checked without them.", "Save the HAR with sensitive data allowed, on a test account."),
):
    META[_name] = (_area, _own, _eff, _done)
    knowledge.GUIDES[_name] = dict(why=_why, fix=_fix, source=SRC_STAPE_FB if "Meta" in _name or "token" in _name else SRC_STAPE)
