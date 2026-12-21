"""Shared interface pieces: theme CSS, header with profile menu, metric cards, badges and friendly messages.

Uses shadcn/ui components (MIT licence) through the streamlit-shadcn-ui package, with plain Streamlit fallbacks so a page never
breaks if a component cannot render.
"""
import hashlib
import html
import pathlib

import streamlit as st

from . import __version__, auth, compare, history, log

S = st.session_state

try:
    import streamlit_shadcn_ui as shadcn
except Exception:  # noqa: BLE001
    shadcn = None

_CSS_FILE = pathlib.Path(__file__).with_name("theme.css")


def inject_css():
    try:
        css = _CSS_FILE.read_text(encoding="utf-8")
    except OSError:
        css = ""
    st.markdown("<style>" + css + "</style>", unsafe_allow_html=True)


# ------------------------------------------------------------------ credentials
def get_creds():
    """Credentials for the current visitor, or None."""
    if auth.is_web():
        if not S.get("creds") and not S.get("_no_restore"):
            _restore_from_cookie()
        return S.get("creds")
    if S.get("creds"):  # pasted token or own client used in local mode this session
        return S["creds"]
    c = auth.load_credentials()
    return c


COOKIE = "gga_s"


def _restore_from_cookie():
    """A reload starts a new session, so the sign-in is rebuilt from the encrypted cookie the browser kept."""
    try:
        token = st.context.cookies.get(COOKIE, "")
    except Exception:  # noqa: BLE001
        token = ""
    S["_no_restore"] = True  # try once per session
    got = auth.restore_session(token) if token else None
    if got:
        S["creds"], S["email"], S["scopes"] = got
        S["auth_source"] = "restored sign-in"
    elif token:
        S["_cookie_op"] = "clear"  # stale or invalid: drop it


def remember(creds):
    """Keeps this sign-in across browser reloads (hosted mode only)."""
    if auth.is_web():
        tok = auth.pack_session(creds)
        if tok:
            S["_cookie_op"] = "set:" + tok
            S.pop("_no_restore", None)


def cookie_sync():
    """Writes or clears the sign-in cookie once, when a sign-in or sign-out asked for it."""
    op = S.pop("_cookie_op", None)
    if not op:
        return
    import streamlit.components.v1 as components
    if op.startswith("set:"):
        js = (f"document.cookie='{COOKIE}={op[4:]}; Max-Age={auth.SESSION_DAYS * 86400}; Path=/; Secure; SameSite=Lax';")
    else:
        js = f"document.cookie='{COOKIE}=; Max-Age=0; Path=/; Secure; SameSite=Lax';"
    components.html(f"<script>try{{const d=window.parent.document;{js.replace('document.cookie', 'd.cookie')}}}catch(e){{}}</script>", height=0)


def email():
    c = get_creds()
    if not c:
        return ""
    if not S.get("email"):
        S["email"] = auth.user_email(c)
    return S.get("email", "")


def sign_out():
    if not auth.is_web():
        auth.sign_out()
    for k in list(S.keys()):
        del S[k]
    if auth.is_web():
        S["_cookie_op"] = "clear"
        S["_no_restore"] = True


def require_login(what="this page"):
    """Stops the page with a friendly card if nobody is signed in."""
    creds = get_creds()
    if creds:
        return creds
    st.markdown(f"""<div class="gga-hero"><h2>Sign in to use {what}</h2>
        <div class="gga-sub" style="margin:0">Connect your Google account once. The tool is read-only and shows only what your account can already open.</div></div>""",
                unsafe_allow_html=True)
    c1, c2 = st.columns([1, 3])
    with c1:
        st.page_link("views/profile.py", label="Go to Profile and sign in", icon=":material/person:")
    st.stop()


# ------------------------------------------------------------------ saved history
@st.cache_resource(show_spinner=False)
def _shared_store(url, web):
    """One database connection per server process. Returns (store or None, note)."""
    store, note = history.open_store(None, web, url)
    return (store if store.mode != "session" else None), note


def get_store():
    """The history store for this visitor and a plain-language note about any fallback."""
    web = auth.is_web()
    url = auth._cfg("GGA_DATABASE_URL")  # noqa: SLF001
    note = ""
    if url or not web:
        try:
            store, note = _shared_store(url, web)
        except Exception as e:  # noqa: BLE001
            log.exception("history_store_failed", e)
            store, note = None, "The history database could not be opened, so history is kept for this session only."
        if store is not None:
            return store, note
    return history.SessionStore(S), note


def owner():
    return history.owner_id(email())


def save_history(kind, title, scope_text, findings, meta=None):
    """Saves one run. Never raises: history must not break an audit. Returns the run id or None."""
    try:
        store, _ = get_store()
        rid = store.save_run(owner(), kind, title, scope_text, findings, meta, version=__version__)
        log.event("history_saved", kind=kind, findings=len(findings), where=store.mode)
        return rid
    except Exception as e:  # noqa: BLE001
        log.exception("history_save_failed", e)
        return None


def previous_run(kind, scope_text, exclude=None):
    """The latest saved run of the same kind and scope, or None."""
    try:
        store, _ = get_store()
        for r in store.list_runs(owner(), kind):
            if r["id"] != exclude and r["scope_text"] == scope_text:
                return r, store.get_findings(owner(), r["id"])
    except Exception as e:  # noqa: BLE001
        log.exception("history_read_failed", e)
    return None


def since_last_notice(kind, scope_text, run_id, findings, key):
    """Shows 'since your last run: ...' under a fresh result, or tells the person that history is now saved."""
    prev = previous_run(kind, scope_text, exclude=run_id)
    if prev:
        run, old = prev
        c = compare.compare(old, findings)
        st.success(f"Since your last run on {run['created_at'][:10]}: {compare.headline(c)}.")
        st.page_link("views/history.py", label="See what changed", icon=":material/difference:")
    elif run_id:
        st.info("Saved to history. Run this again later and this page will show what changed since now.")


# ------------------------------------------------------------------ header and profile menu
def header():
    c1, c2 = st.columns([5, 1.4], vertical_alignment="center")
    with c1:
        st.markdown(f'<div class="gga-brand"><span class="gga-logo" aria-hidden="true"></span>GA4 &amp; GTM Audit <span class="gga-ver">v{__version__}</span></div>',
                    unsafe_allow_html=True)
    with c2:
        connected = bool(get_creds())
        mail = email() if connected else ""
        label = (mail.split("@")[0][:18] if mail else ("Connected" if connected else "Sign in"))
        with st.popover(label, icon=":material/account_circle:", width="stretch"):
            if connected:
                _avatar(mail or "Account")
                st.markdown(f"**{mail or 'Connected account'}**")
                st.caption(f"Connected through {S.get('auth_source', 'your sign-in')}")
                st.page_link("views/profile.py", label="Profile and credentials", icon=":material/manage_accounts:")
                if st.button("Sign out", key="hdr_signout", width="stretch"):
                    sign_out()
                    st.rerun()
            else:
                st.markdown("**Not signed in**")
                st.caption("Connect your own Google account.")
                st.page_link("views/profile.py", label="Sign in", icon=":material/login:")


def _avatar(mail):
    initials = (mail[:2] or "?").upper()
    if shadcn is not None:
        try:
            shadcn.avatar(None, fallback=initials, key="hdr_avatar_" + hashlib.md5(mail.encode()).hexdigest()[:6], size="lg")
            return
        except Exception:  # noqa: BLE001
            pass
    st.markdown(f'<span class="gga-pill">{initials}</span>', unsafe_allow_html=True)


# ------------------------------------------------------------------ building blocks
def page_title(title, subtitle="", eyebrow=""):
    eyebrow = eyebrow or "GA4 &amp; GTM Audit"
    sub = f'<div class="gga-sub">{subtitle}</div>' if subtitle else ""
    st.markdown(f'<div class="gga-page"><div class="gga-eyebrow">{eyebrow}</div><h1>{html.escape(title)}</h1>{sub}</div>', unsafe_allow_html=True)


def _tone(label, value):
    low = str(label).lower()
    try:
        n = float(str(value).replace(",", "").split()[0])
    except (ValueError, IndexError):
        return "info"
    if any(w in low for w in ("fail", "error", "csp", "blocked", "broken")):
        return "bad" if n else "good"
    if "warn" in low:
        return "warn" if n else "good"
    if "pass" in low:
        return "good"
    return "info"


def metrics(items, key):
    """items: list of (label, value, description). Colour-coded cards: red for failures, amber for warnings, green for passes."""
    cards = "".join(f'<div class="gga-kpi {_tone(lab, val)}"><div class="l">{html.escape(str(lab))}</div><div class="v">{html.escape(str(val))}</div>'
                    f'<div class="d">{html.escape(str(desc or ""))}</div></div>' for lab, val, desc in items)
    st.markdown(f'<div class="gga-kpis">{cards}</div>', unsafe_allow_html=True)


def badges(items, key):
    """items: list of (text, variant) where variant is default, secondary, destructive or outline."""
    if not items:
        return
    if shadcn is not None:
        try:
            shadcn.badges(items, key=key)
            return
        except Exception:  # noqa: BLE001
            pass
    st.markdown(" ".join(f'<span class="gga-pill">{t}</span>' for t, _ in items), unsafe_allow_html=True)


def notice(title, text, kind="info"):
    """A friendly message instead of an error box. kind: info, warn, error."""
    box = {"info": st.info, "warn": st.warning, "error": st.error}.get(kind, st.info)
    box(f"**{title}**  \n{text}")


def summary_block(findings, title, key):
    """The short summary and the long explained version, both fully visible (no tabs or accordions) so a printed or PDF copy shows everything."""
    from . import report
    st.markdown(report.summary_markdown(report.executive_summary(findings)))
    st.markdown("---")
    md = report.detailed_markdown(report.detailed_summary(findings, title))
    st.markdown(md)
    st.download_button("Download detailed summary (.md)", md.encode("utf-8"), f"detailed-summary-{key}.md", "text/markdown", key=f"dl_detail_{key}")


def section(anchor, num, title, sub=""):
    """A numbered section heading with an anchor, so long results read as a structured document."""
    s_ = f'<div class="gga-secsub">{html.escape(sub)}</div>' if sub else ""
    st.markdown(f'<div class="gga-sec" id="{anchor}"><span class="gga-num">{html.escape(num)}</span><div><div class="gga-sect">{html.escape(title)}</div>{s_}</div></div>',
                unsafe_allow_html=True)


def toc(items):
    """An 'On this page' row of anchor links."""
    links = "".join(f'<a href="#{a}">{html.escape(t)}</a>' for a, t in items)
    st.markdown(f'<div class="gga-toc"><span>On this page</span>{links}</div>', unsafe_allow_html=True)


def browser_identity():
    """The visitor's own browser user agent and language, read from the request, so the audit can present itself like their browser."""
    try:
        h = st.context.headers
        return (h.get("User-Agent") or "", h.get("Accept-Language") or "")
    except Exception:  # noqa: BLE001
        return "", ""


def blocked_panel(url, reason):
    """Shown instead of results when a site refuses the automated visit. Nothing from a block page is scored, and the honest routes to a full audit are listed."""
    from urllib.parse import urlparse
    host = urlparse(url if "//" in url else "https://" + url).hostname or url
    st.warning(f"**{host} refused this automated visit, so nothing was audited and no score is given.**  \n{reason.split(' What follows')[0]}")
    st.markdown("""**Three ways to get a full audit**

1. **Record it in your own browser (works today).** Open the site, press F12, open **Network**, tick **Preserve log**, browse the pages you want (home, product, cart, form),
   then choose **Save all as HAR**. Upload that file under **Add evidence**, **Recorded journey (.har)**, and run the audit again. You are the visitor, so the site shows you the real pages.
2. **Capture single pages with the Chrome extension** in the tool's `extension` folder, then import them on **Page audit**, **Import from the Chrome extension**.
3. **Ask the site owner to allow the audit.** Send them the message below, then put the same key under **Options**, **Allowlist key**.""")
    st.code(f"""Subject: Please allow our analytics audit on {host}

We are auditing the analytics and tagging on {host}. Your bot protection currently blocks the audit browser.
Please add a rule to your WAF / bot manager that allows requests carrying this header:

    x-audit-key: <choose a long random value and share it with us>

The audit is read-only: it loads pages, does not submit forms, sign in or pay. You can remove the rule when the audit is finished.""", language=None)


def static_events_block(an):
    """The event names written into the page's own scripts (see eventscan), including ones that only fire after a click."""
    se = (an or {}).get("static_events")
    if not se:
        return
    import pandas as pd
    with st.expander(f"Events written into the page's code ({len(se['events'])} found in {se['scanned']} scripts)"):
        st.caption("Read from the scripts the page loaded, so it includes events that only fire after a click, a form submit or a purchase. " + " ".join(se["notes"]))
        if se["events"]:
            st.dataframe(pd.DataFrame(se["events"], columns=["Platform", "Event", "Times", "Found in"]), width="stretch", hide_index=True)
        else:
            st.info("No event names written as plain text were found in these scripts.")


def render_blocks(blocks):
    """Shows report blocks (headings, paragraphs, lists, tables) on screen, for the Media and CLM team views."""
    import pandas as pd
    for blk in blocks:
        if blk[0] == "h":
            st.markdown(f"{'#' * (blk[1] + 1)} {blk[2]}")
        elif blk[0] == "p":
            st.markdown(blk[1])
        elif blk[0] == "ul":
            st.markdown(chr(10).join(f"- {x}" for x in blk[1]))
        elif blk[0] == "table":
            st.dataframe(pd.DataFrame(blk[2], columns=blk[1]), width="stretch", hide_index=True)
