"""Audit a Tag Manager container from an exported JSON file (Admin > Export Container), with no Google sign-in.

It runs the same hygiene checks as the API audit (core.gtm_version_checks) and adds checks that need the whole container in one place:
Consent Mode, unfiltered click triggers, duplicate GA4 configuration, risky Custom HTML, ad tags without consent checks and event naming.
Findings use scope "GTM", so they join the other reports and fix guides.
"""
import json
import re

from . import core

AD_TYPES = {"awct", "sp", "flc", "fls", "gclidw", "bzi", "adm", "pntr", "twitter_website_tag"}
GA_CONFIG_TYPES = {"googtag", "gaawc"}
GA_EVENT_TYPES = {"gaawe"}
AD_HTML = re.compile(r"fbq\(|connect\.facebook\.net|snap\.licdn\.com|px\.ads\.linkedin|bat\.bing|clarity\.ms|ads\.tiktok|googleadservices|doubleclick|criteo|taboola|outbrain", re.I)
RISKY_HTML = [("document.write", re.compile(r"document\.write\s*\(")), ("eval()", re.compile(r"\beval\s*\(")),
              ("insecure http script", re.compile(r"""src\s*=\s*["']http://""", re.I)), ("innerHTML write", re.compile(r"\.innerHTML\s*=")),
              ("form value read", re.compile(r"""querySelector(All)?\(\s*["'][^"']*(password|card|cvv|otp|pan|aadhaar)""", re.I))]
SNAKE = re.compile(r"^[a-z][a-z0-9]*(_[a-z0-9]+)*$")


class ExportError(ValueError):
    """The file is not a Tag Manager container export."""


def load(data):
    """Accepts the parsed export (or a JSON string) and returns (version dict, container info dict)."""
    if isinstance(data, (str, bytes)):
        try:
            data = json.loads(data)
        except ValueError as e:
            raise ExportError("the file is not valid JSON") from e
    if not isinstance(data, dict):
        raise ExportError("the file is not a Tag Manager export")
    v = data.get("containerVersion") if "containerVersion" in data else (data if "tag" in data or "trigger" in data else None)
    if not isinstance(v, dict):
        raise ExportError("no containerVersion found: export the container from Admin > Export Container in Tag Manager")
    info = v.get("container") or {}
    return v, info


def _norm(t):
    return str(t or "").replace("_", "").lower()


def _tag_text(t):
    return json.dumps(t.get("parameter", []))


def audit(data, account="(exported file)", html_threshold=5):
    """Returns (findings, inventory_row) for one exported container."""
    v, info = load(data)
    cid = info.get("publicId") or info.get("name") or "(unnamed)"
    name = info.get("name") or cid
    out = []

    def A(check, status, detail=""):
        out.append(dict(scope="GTM", account=account, entity=name, entity_id=cid, check=check, status=status, detail=str(detail)[:500]))

    ids = core.gtm_version_checks(v, A, html_threshold)
    tags, trigs = v.get("tag", []), v.get("trigger", [])
    live = [t for t in tags if not t.get("paused")]
    used = {tid for t in live for tid in t.get("firingTriggerId", [])}

    # Consent Mode: a Consent Initialization trigger must exist and be used
    ci = [t for t in trigs if _norm(t.get("type")) == "consentinit"]
    ci_used = [t for t in ci if t.get("triggerId") in used]
    has_cvt = any(str(t.get("type", "")).startswith("cvt_") and "consent" in (t.get("name", "") + _tag_text(t)).lower() for t in tags)
    if not live:
        pass
    elif ci_used:
        A("Consent initialization", "PASS", f"{len(ci_used)} tag(s) fire on a Consent Initialization trigger: " +
          ", ".join(t["name"] for t in tags if set(t.get("firingTriggerId", [])) & {c['triggerId'] for c in ci_used})[:200])
    else:
        A("Consent initialization", "WARN", "no tag fires on a Consent Initialization trigger, so Consent Mode defaults are not set before other tags run"
          + (" (a consent template tag exists but is not on that trigger)" if has_cvt else ""))

    # click triggers with no filter fire on every click
    noisy = []
    for t in trigs:
        if _norm(t.get("type")) in ("click", "linkclick") and not (t.get("filter") or t.get("autoEventFilter")):
            noisy.append(t.get("name", t.get("triggerId")))
    A("Unfiltered click triggers", "WARN" if noisy else "PASS",
      (f"{len(noisy)} trigger(s) fire on every click and push an event each time: " + ", ".join(noisy)[:300]) if noisy else "every click trigger has a filter")

    # GA4 configuration declared more than once
    cfg = {}
    for t in tags:
        if t.get("type") in GA_CONFIG_TYPES and not t.get("paused"):
            mid = core.tparam(t, "measurementId") or core.tparam(t, "tagId") or ""
            cfg.setdefault(mid, []).append(t["name"])
    dup = {k: n for k, n in cfg.items() if len(n) > 1}
    A("Duplicate GA4 configuration", "WARN" if dup else "PASS",
      "; ".join(f"{k or '(no id)'} configured by {', '.join(n)}" for k, n in dup.items())[:300] if dup else
      (f"{len(cfg)} GA4 configuration tag(s), one per measurement ID" if cfg else "no GA4 configuration tag"))
    if len(cfg) > 1:
        A("Multiple GA4 properties", "INFO", f"the container sends to {len(cfg)} measurement IDs: {', '.join(sorted(k for k in cfg if k))}")

    # Custom HTML risk
    risky = {}
    for t in tags:
        if t.get("type") == "html":
            body = core.tparam(t, "html") or ""
            hit = [lab for lab, rx in RISKY_HTML if rx.search(body)]
            if hit:
                risky[t["name"]] = hit
    A("Risky Custom HTML", "WARN" if risky else "PASS",
      "; ".join(f"{n}: {', '.join(h)}" for n, h in list(risky.items())[:6]) if risky else "no document.write, eval, insecure script or form-value reads found")
    jsm = [x["name"] for x in v.get("variable", []) if x.get("type") == "jsm"]
    A("Custom JavaScript variables", "INFO", f"{len(jsm)} Custom JavaScript variable(s)" + (": " + ", ".join(jsm[:6]) if jsm else ""))

    # ad and marketing tags with no consent check
    unconsented = []
    for t in live:
        is_ad = t.get("type") in AD_TYPES or (t.get("type") == "html" and AD_HTML.search(core.tparam(t, "html") or ""))
        if is_ad and (t.get("consentSettings") or {}).get("consentStatus", "notSet") == "notSet":
            unconsented.append(t["name"])
    A("Ad tags without consent checks", "WARN" if unconsented else "PASS",
      (f"{len(unconsented)} advertising or marketing tag(s) have no consent settings: " + ", ".join(unconsented)[:300]) if unconsented else "every advertising tag declares its consent needs")

    # GA4 event naming
    names = {core.tparam(t, "eventName") for t in live if t.get("type") in GA_EVENT_TYPES}
    names = {n for n in names if n and "{{" not in n}
    bad = sorted(n for n in names if not SNAKE.match(n))
    A("GA4 event naming in tags", "WARN" if bad else "PASS",
      (f"{len(bad)} event name(s) are not snake_case: {', '.join(bad[:6])}") if bad else f"{len(names)} fixed event name(s), all snake_case")

    # organisation
    if len(tags) > 30 and not v.get("folder"):
        A("Container organisation", "INFO", f"{len(tags)} tags and no folders; folders and a naming convention make a large container reviewable")
    return out, dict(scope="GTM", account=account, entity=name, entity_id=cid, ids=" ".join(ids))
