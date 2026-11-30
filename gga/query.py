"""Turns what a person types into an audit plan. No AI service is involved: it recognises addresses, Tag Manager and GA4 IDs, account
names and topic words with fixed rules, and the Ask page shows the plan so the person can correct it before anything runs.

Examples
  "audit https://www.example.com and tell me about CSP blocks and network errors"
  "is GTM-ABC1234 loading correctly on example.com on mobile"
  "check all gtm containers for rustomjee and fifth quarter"
  "why is G-ABCDE12345 not receiving purchase events"
"""
import re

from . import workflow

GTM_RE = re.compile(r"\bGTM-[A-Z0-9]{4,8}\b", re.I)
GA4_RE = re.compile(r"\bG-[A-Z0-9]{8,12}\b", re.I)
UA_RE = re.compile(r"\bUA-\d{4,10}-\d{1,4}\b", re.I)
AW_RE = re.compile(r"\bAW-\d{6,12}\b", re.I)
PROP_RE = re.compile(r"\bproperty\s*(?:id\s*)?[:#]?\s*(\d{6,12})\b", re.I)
URL_RE = re.compile(r"\bhttps?://[^\s,;<>\"']+|\b(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,12}(?:/[^\s,;<>\"']*)?", re.I)
NOT_DOMAINS = {"e.g", "i.e", "etc", "vs", "ga4.0", "gtm.js", "gtag.js", "analytics.js", "ga.js", "dataLayer.push", "datalayer.push"}
FILE_EXT = {"js", "css", "json", "png", "jpg", "jpeg", "gif", "svg", "html", "csv", "xlsx", "pdf", "txt", "md", "py"}
SCOPE_WORDS = re.compile(r"\b(gtm|ga4?|propert(?:y|ies)|containers?|accounts?|everything|all)\b", re.I)
ACTION_WORDS = re.compile(r"\b(audit|check|review|scan|inspect|analy[sz]e|verify|test|find|show|list|why|is|are|what|how)\b", re.I)

EXAMPLES = [
    "Audit https://www.example.com fully: containers, dataLayer, GA4, CSP blocks and network errors",
    "Is GTM-ABC1234 loading correctly on example.com on mobile?",
    "Check every GA4 property and GTM container for rustomjee and 5th quarter",
    "Why does G-ABCDE12345 receive no purchase events?",
]


def _urls(text):
    found = []
    stripped = GTM_RE.sub(" ", GA4_RE.sub(" ", UA_RE.sub(" ", AW_RE.sub(" ", text))))
    for m in URL_RE.finditer(stripped):
        u = m.group(0).rstrip(".,);:")
        host = re.sub(r"^https?://", "", u, flags=re.I).split("/")[0].split(":")[0].lower()
        tld = host.rsplit(".", 1)[-1]
        if host in NOT_DOMAINS or tld in FILE_EXT or "." not in host or u.lower() in NOT_DOMAINS:
            continue
        if not u.lower().startswith("http"):
            u = "https://" + u
        if u not in found:
            found.append(u)
    return found


def _accounts(text, urls):
    words = [m.strip() for m in re.findall(r"[\"“]([^\"”]{2,40})[\"”]", text)]
    m = re.search(r"\baccounts?\s*(?:named|called|:)?\s+([a-z0-9 ,&'-]+?)(?:\s+(?:and then|then|with|including|only|please)\b|[.?!]|$)", text, re.I)
    if m:
        words += [w.strip() for w in re.split(r",|\band\b|&", m.group(1)) if w.strip()]
    m = re.search(r"\b(?:for|of)\s+((?:[a-z0-9'-]+(?:\s+|,\s*|\s+and\s+))*[a-z0-9'-]+)\s*(?:accounts?|properties|containers|$|[.?!])", text, re.I)
    if m and not urls:
        words += [w.strip() for w in re.split(r",|\band\b", m.group(1)) if w.strip()]
    stop = {"all", "every", "each", "my", "the", "this", "that", "gtm", "ga4", "ga", "containers", "container", "properties", "property", "accounts",
            "account", "everything", "me", "us", "a", "an", "it", "audit", "check", "mobile", "desktop"}
    out = []
    for w in words:
        w = re.sub(r"\b(?:all|every|each|my|the)\b", "", w, flags=re.I).strip()
        if w and w.lower() not in stop and w.lower() not in [o.lower() for o in out]:
            out.append(w)
    return out[:8]


def parse(text):
    """Returns the plan dict. `plan['empty']` is True when nothing actionable was recognised."""
    text = (text or "").strip()
    gtm = sorted({m.upper() for m in GTM_RE.findall(text)})
    ga4 = sorted({m.upper() for m in GA4_RE.findall(text)})
    ua = sorted({m.upper() for m in UA_RE.findall(text)})
    aw = sorted({m.upper() for m in AW_RE.findall(text)})
    props = sorted(set(PROP_RE.findall(text)))
    urls = _urls(text)
    low = text.lower()
    focus = []
    for word, section in workflow.TOPICS.items():
        if word in low and section not in focus:
            focus.append(section)
    for found, section in ((ga4 or props, "ga4"), (gtm, "tags")):
        if found and section not in focus:
            focus.append(section)
    full = bool(re.search(r"\b(full|fully|complete|completely|everything|each and every|end to end|all of it)\b", low))
    device = "mobile" if re.search(r"\b(mobile|phone|android|iphone)\b", low) else "desktop"
    consent = bool(re.search(r"\b(accept(ing)? (the )?(cookie|cookies|banner|consent)|after consent|consent test)\b", low))
    accounts = _accounts(text, urls)
    account_scope = bool(accounts) or (not urls and not gtm and not ga4 and not props and bool(SCOPE_WORDS.search(low)) and bool(ACTION_WORDS.search(low)))
    only = "ga4" if re.search(r"\bga4\b|\bpropert", low) and not re.search(r"\bgtm|container", low) else "gtm" if re.search(r"\bgtm|container", low) and not re.search(r"\bga4\b|\bpropert", low) else "all"
    scopes = []
    if urls:
        scopes.append("page")
    if gtm and not urls:
        scopes.append("container")
    if (ga4 or props) and not urls:
        scopes.append("ga4")
    if account_scope:
        scopes.append("account")
    lines = []
    if urls:
        lines.append(f"Load {len(urls)} page(s) in a real browser ({device}{', accepting the cookie banner' if consent else ''}) and build the full structured report: "
                     + ", ".join(urls[:5]))
    if gtm:
        lines.append("Read the published contents of Tag Manager container(s) " + ", ".join(gtm)
                     + (" and check them on the page" if urls else "") + ". If you are signed in and own them, include names and built-in variables.")
    if ga4 or props:
        lines.append("Look up GA4 " + ", ".join(ga4 + [f"property {p}" for p in props]) + " in your Google account and audit its configuration.")
    if account_scope:
        what = {"ga4": "GA4 properties", "gtm": "GTM containers", "all": "GA4 properties and GTM containers"}[only]
        lines.append(f"Audit {what} for " + (", ".join(accounts) if accounts else "every account you can open") + " and write the summary.")
    if focus:
        lines.append("Put these first in the report: " + ", ".join(focus))
    scopes_known = bool(scopes)
    return dict(text=text, urls=urls, gtm_ids=gtm, ga4_ids=ga4, ua_ids=ua, aw_ids=aw, property_ids=props, accounts=accounts, only=only, scopes=scopes,
                device=device, consent=consent, focus=focus, full=full, lines=lines, empty=not scopes_known)
