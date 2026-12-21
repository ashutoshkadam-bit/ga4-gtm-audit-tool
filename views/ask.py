"""Audit anything: type what you want audited, in your own words, and get a full structured report."""
import collections
import datetime
import json
from urllib.parse import urlparse

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from gga import auth, eventscan, platformapi, consultant, core, deck, fulldata, evidence, gtmjs, journey, lenses, log, pageanalysis, pagecapture, query, report, schedule, site, ui, workflow

S = st.session_state
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
WEB = auth.is_web()
if WEB:
    ui.require_login("Audit anything")  # on a hosted copy the server opens addresses only for signed-in staff

HAS_RESULT = bool(S.get("ask_result"))
creds = ui.get_creds()


def set_q(text):
    S["ask_q"] = text


FOCUS_HINT = {None: "Full audit: everything the tool can check, with both team views as sections.",
              "media": "Media team: ad platforms, conversion events, click IDs, consent and server-side tracking.",
              "clm": "CLM team: identity, lifecycle events, CRM, e-mail and push tools, consent and channels."}

if HAS_RESULT:
    ui.page_title("Audit anything", "")
    composer = st.container()
else:
    composer = st.container(border=True, key="composer")
with composer:
    if not HAS_RESULT:
        st.markdown("""<div class="gga-ask"><div class="gga-eyebrow">Audit anything</div>
<h2>What do you want to audit today?</h2>
<div class="gga-sub">A website, a Tag Manager container, a GA4 property or whole accounts. You get one structured report, from the page down to every tag, hit and error.</div></div>""", unsafe_allow_html=True)
        st.markdown('<div class="gga-step"><i>1</i>What to audit</div>', unsafe_allow_html=True)
    # the search bar
    with st.form("ask_form", border=False):
        c1, c2 = st.columns([6, 1], vertical_alignment="bottom")
        q = c1.text_input("What do you want to audit?", key="ask_q", label_visibility="collapsed",
                          placeholder="e.g. audit https://www.example.com fully: containers, dataLayer, GA4, CSP blocks and network errors")
        go = c2.form_submit_button("Run audit", type="primary", width="stretch")
    auto = st.toggle("Autopilot: find the other important pages and audit them too", True, key="ask_auto",
                     help="Give one address. The tool accepts the cookie banner, clicks harmless controls, finds one page for each funnel step from the site's own links and sitemap "
                          "and audits them all, with no settings. Takes a few minutes. It never submits forms, signs in or pays.")
    if not HAS_RESULT:
        st.markdown('<div class="gga-step"><i>2</i>Who is it for (optional)</div>', unsafe_allow_html=True)
    focus = st.segmented_control("Audit for", ["media", "clm"], format_func=lambda k: lenses.LENSES[k], key="ask_focus", default=None,
                                 label_visibility="collapsed" if not HAS_RESULT else "visible",
                                 help="Pick a team to audit specifically for what that team needs: Media (ad pixels, conversion events, click IDs, consent, server-side) or CLM "
                                      "(identity, lifecycle events, e-mail, push and CRM tools). Pick nothing for the full audit.")
    st.markdown(f'<p class="gga-hint">{FOCUS_HINT[focus]}</p>', unsafe_allow_html=True)
    if not HAS_RESULT:
        st.markdown('<div class="gga-step"><i>3</i>Or start from an example</div>', unsafe_allow_html=True)
        cols = st.columns(len(query.EXAMPLES))
        for i, ex in enumerate(query.EXAMPLES):
            cols[i].button(ex, key=f"ex_{i}", on_click=set_q, args=(ex,), width="stretch")
        st.markdown('<div class="gga-trust"><span><b>Read-only.</b> Nothing is changed in your accounts.</span><span><b>Private.</b> Evidence files are read, never run.</span>'
                    '<span><b>Complete.</b> PDF, HTML, Markdown, PowerPoint and Excel.</span></div>', unsafe_allow_html=True)
with st.expander("Options"):
    o1, o2, o3, o4, o5, o6 = st.columns(6)
    device_override = o1.selectbox("Device", ["as typed", "desktop", "mobile"])
    wait_s = o2.number_input("Wait for the page to settle (s)", 2, 30, 8)
    match_props = o3.checkbox("Match GA4 IDs to my properties", True, disabled=creds is None,
                              help="Needs sign-in. The first time it reads every GA4 stream you can open, which takes 1 to 2 minutes.")
    use_acct = o4.checkbox("Use my GTM account", False, disabled=creds is None,
                           help="Shows container names and built-in variables for containers you own. Slower: it lists every container you can open first.")
    save_hist = o5.checkbox("Save to history", True)
    attach = "" if WEB else st.text_input("Use my own Chrome (optional)", key="ask_attach", placeholder="http://localhost:9222",
                                          help="Advanced, this computer only. Start Chrome once with:  chrome.exe --remote-debugging-port=9222 --user-data-dir=C:/gga-chrome  then enter http://localhost:9222. "
                           "The audit then opens a tab in your own Chrome (your real address, cookies and fingerprint) so sites see an ordinary visit. Log in or pass any check there first if a site asks.")
    audit_key = st.text_input("Allowlist key (only if the site owner gave you one)", key="ask_audit_key", type="password",
                              help="Sent as the header x-audit-key to the audited site only, so the owner's bot rules can let the audit through. Use a throwaway value made for this audit.")
    explore = st.checkbox("Explore the page by clicking harmless controls", False, key="ask_explore",
                          help="Clicks up to 12 tabs, menus, accordions, filters, sliders and add-to-cart buttons so events that only fire on interaction show up. "
                               "It never submits a form, signs in, pays or deletes, and it returns to the page if a click leaves it. Adds about 30 seconds per page.")
    like_me = o6.checkbox("Look like my browser", True, help="The audit's browser uses your own browser's user agent and language, so sites treat it like a normal visit instead of a robot.")
with st.expander("Add evidence (optional): sitemap, Tag Manager exports, GA4 events, Android app"):
    st.caption("Each item makes the audit and the full report more complete. Nothing is uploaded anywhere except into this audit. Files are read, never run.")
    e1, e2 = st.columns([3, 2])
    sitemap_in = e1.text_input("Sitemap or site address", key="ask_sitemap", placeholder="https://www.example.com/sitemap.xml (or just the site address)",
                               help="The tool reads robots.txt and the sitemap, groups the pages into templates and picks pages to audit.")
    pages_mode = e2.radio("Which pages", ["Top and template pages (recommended)", "Funnel pages (one per stage)", "All pages"], key="ask_pages_mode",
                          help="Template pages: the home page plus one page for each kind of page, biggest kinds first. Funnel pages: one page per journey stage (home, listing, product, search, cart, checkout, lead form, sign-up, login, thank-you). All pages: every page in the sitemap, up to the limit you set.")
    sitemap_file = e1.file_uploader("Or upload a sitemap (.xml or .xml.gz)", type=["xml", "gz"], key="ask_sitemap_file",
                                    help="Plain or compressed. If it is an index, the tool reads the sitemaps it lists.")
    n1, n2 = st.columns(2)
    top_n = n1.slider("How many template pages", 3, 60, 10, key="ask_top_n", disabled=pages_mode.startswith("All"))
    all_n = n2.number_input("Page limit when auditing all pages", 1, evidence.MAX_PAGES, evidence.ALL_CAP, key="ask_all_n", disabled=not pages_mode.startswith("All"),
                            help=f"Each page takes about 10 to 20 seconds in a real browser, so 100 pages is roughly 20 to 30 minutes. Up to {evidence.MAX_PAGES} per run.")
    h1, h2 = st.columns(2)
    har_files = h1.file_uploader("Recorded journey (.har)", type=["har", "json"], accept_multiple_files=True, key="ask_har_files",
                                 help="Record a real journey (search, cart, checkout, thank-you, even behind a login) in your browser: DevTools, Network, tick Preserve log, then Save all as HAR. The media and CLM views read every stage of it.")
    plat_files = h2.file_uploader("Ad platform event reports (.csv)", type=["csv"], accept_multiple_files=True, key="ask_plat_files",
                                  help="An export of the event table from Meta Events Manager or Google Ads conversions, with event, count and source (browser or server). It shows the server-side events a browser audit cannot see.")
    m1, m2 = st.columns(2)
    meta_id = m1.text_input("Meta pixel or dataset ID (reads server-side events live)", key="ask_meta_id", placeholder="123456789012345",
                            help="Reads the last 7 days of events from Meta, split into browser and server, plus event match quality and server coverage. No export needed.")
    meta_token = m2.text_input("Meta access token", key="ask_meta_token", type="password",
                               help="Your own token with access to the pixel (a system user token or one made in Events Manager). Used for this audit only, sent in a header, never saved or logged.")
    journey_text = st.text_area("Or let the tool record a journey for you (one step per line)", key="ask_journey", height=120,
                                placeholder="open https://www.example.com/" + chr(10) + "accept cookies" + chr(10) + "click Pricing" + chr(10) + "open https://www.example.com/cart",
                                help="Steps: open ADDRESS, click TEXT (or css=SELECTOR), type css=SELECTOR = TEST VALUE, press Enter, wait 3, scroll, accept cookies. The tool drives a real browser, records the session "
                                     "and reads it like an uploaded recording. Use test values only, never a real password or card.")
    session_file = st.file_uploader("Saved login session for the recorded journey (.json, optional)", type=["json"], key="ask_session_file",
                                    help="To audit pages behind a sign-in without giving the tool a password: sign in once in your own browser, then save the session "
                                         "(python scripts/save_login.py https://your-site/login opens a browser where you sign in yourself, or npx playwright codegen --save-storage=auth.json) or export cookies with a browser extension, and upload the file. "
                                         "It is used only inside the recording browser for this audit, and only for addresses written in the steps above.")
    u1, u2, u3 = st.columns(3)
    gtm_files = u1.file_uploader("Tag Manager exports (.json)", type=["json"], accept_multiple_files=True, key="ask_gtm_files",
                                 help="In Tag Manager: Admin, Export Container. Audited offline, no sign-in needed. You can add several.")
    csv_files = u2.file_uploader("GA4 events (.csv)", type=["csv"], accept_multiple_files=True, key="ask_csv_files",
                                 help="A GA4 export with the columns Event name, Hostname, Stream name and Event count. Shows which hostnames and streams send which events.")
    apk_file = u3.file_uploader("Android app (.apk, .xapk, .apks, .aab)", type=["apk", "xapk", "apks", "aab"], key="ask_apk_file",
                                help="Reviewed as a zip file for SDKs, permissions, the Firebase app ID and a consent library. Works on shrunk apps too. Nothing is installed or run.")


# ------------------------------------------------------------------------------------------------ doing the work
def containers_for(cap_ids, auditor, status):
    """Published contents for every container ID, upgraded to the full GTM API view when the person owns the container."""
    out = {}
    sess = None
    gtm_rows = S.get("ask_gtm_rows")
    if not use_acct:
        auditor = None
    if auditor is not None and gtm_rows is None:
        status.write("Listing the Tag Manager containers you can open...")
        try:
            gtm_rows = S["ask_gtm_rows"] = auditor.list_gtm()
        except Exception as e:  # noqa: BLE001
            log.exception("ask_gtm_list_failed", e)
            gtm_rows = S["ask_gtm_rows"] = []
    mine = {r["public_id"]: r for r in (gtm_rows or [])}
    for cid in sorted(cap_ids):
        status.write(f"Reading container {cid}...")
        c, _st, _err = gtmjs.fetch_published(cid, sess)
        if cid in mine and auditor is not None:
            try:
                api = core.gtm_api_container(auditor, mine[cid])
                api["notes"] = []
                out[cid] = api
                continue
            except Exception as e:  # noqa: BLE001
                log.exception("ask_gtm_api_failed", e)
                c["notes"].append("You own this container but its live version could not be read through your account, so the published script is shown.")
        out[cid] = c
    return out


def ga_lookup(ids, auditor, status):
    """(measurement-ID map, {ID: property findings}) for the GA4 IDs found, using the person's Google account."""
    if auditor is None or not ids:
        return None, None
    if "ask_ga_map" not in S:
        status.write("Reading every GA4 stream you can open, to match IDs to properties (first time only)...")
        try:
            rows = auditor.list_ga4()
            bar = st.progress(0.0, "Matching GA4 IDs")
            S["ask_ga_map"] = core.ga4_id_map(auditor, rows, lambda d, n, name: bar.progress(d / max(n, 1), f"{d}/{n}  {name}"))
            bar.empty()
        except Exception as e:  # noqa: BLE001
            log.exception("ask_ga_map_failed", e)
            return None, None
    gmap = S["ask_ga_map"]
    pf = {}
    settings_only = core.Auditor(creds, dict(ga4_data=False))
    for gid in sorted(ids)[:3]:
        if gid in gmap:
            status.write(f"Auditing the GA4 property behind {gid}...")
            try:
                pf[gid], _inv = settings_only.audit_ga4_property(gmap[gid]["row"])
            except Exception as e:  # noqa: BLE001
                log.exception("ask_property_failed", e)
    return gmap, pf


def run_page(url, plan, auditor):
    device = plan["device"] if device_override == "as typed" else device_override
    with st.status(f"Auditing {url}", expanded=True) as status:
        try:
            cap = pagecapture.capture(url, device=device, wait_s=wait_s, scroll=True, consent="accept" if plan["consent"] else "none",
                                      allow_private=False if WEB else False, progress=lambda m: status.write(m),
                                      user_agent=ui.browser_identity()[0] if like_me else "", accept_language=ui.browser_identity()[1] if like_me else "", attach_url=attach, explore=explore or bool(plan.get("auto")), audit_key=audit_key)
        except pagecapture.BrowserUnavailable:
            status.write("No browser is available on this server, so a limited check runs instead (page HTML and the published containers).")
            lim = site.scan_url(url, known_containers=None, known_ga4=None)
            ids = set(plan["gtm_ids"]) | {x for f in lim if f["check"] in ("GTM installed",) for x in f["detail"].replace(",", " ").split() if x.startswith("GTM-")}
            conts = containers_for(ids, auditor, status)
            root = workflow.build_containers(conts, f"Limited check of {url}", lim)
            status.update(label=f"Limited check done: {url}", state="complete")
            return dict(url=url, limited=True, root=root, findings=lim, cap=None, an=None, containers=conts)
        except site.BlockedAddress as e:
            status.update(label=f"Skipped {url}", state="complete")
            status.write(f"This address is not allowed here: {e}.")
            return None
        reason = workflow.bot_block(cap)
        if reason:
            status.update(label=f"Blocked by the site: {url}", state="error")
            log.event("ask_page_blocked", status=cap.get("status"))
            return dict(url=url, limited=False, blocked=reason, root=None, findings=[], cap=None, an=None, containers={})
        an = pageanalysis.analyze(cap)
        try:
            status.write("Reading the page's scripts for events written into the code...")
            an["static_events"] = eventscan.scan(cap)
        except Exception as e:  # noqa: BLE001
            log.exception("eventscan_failed", e)
        findings = pageanalysis.to_findings(cap, an)
        hits = an["hits"]
        import re
        ids = {g["id"] for g in hits["gtm"]} | set(re.findall(r"\bGTM-[A-Z0-9]{4,8}\b", cap.get("html", ""))) | set(plan["gtm_ids"])
        conts = containers_for(ids, auditor, status) if cap.get("status") and (cap.get("status") or 0) < 400 else {}
        ga_ids = {e["tid"] for e in hits["ga4"] if e.get("tid")} | {g["id"] for g in hits["gtag"] if g["id"].startswith("G-")} | set(plan["ga4_ids"])
        ga_ids |= {x for c in conts.values() for x in c["ids"].get("ga4", [])}
        gmap, pf = ga_lookup(ga_ids, auditor, status) if match_props else (None, None)
        findings += workflow.extra_findings(cap, an, conts)
        root = workflow.build(cap, an, findings, conts, gmap, pf, plan["focus"])
        status.update(label=f"Done: {url}", state="complete")
    log.event("ask_page", host=an["page_host"], requests=len(cap["requests"]), containers=len(conts), user=log.who(S.get("email", "")))
    return dict(url=url, limited=False, root=root, findings=findings, cap=cap, an=an, containers=conts)


def run_plan(plan):
    auditor = core.Auditor(creds, dict(ga4_data=False)) if creds is not None else None
    res = dict(plan=plan, pages=[], containers=None, ga4=None, account=None, notes=[], when=datetime.datetime.now().strftime("%d %b %Y %H:%M"))
    if "page" in plan["scopes"]:
        for u in plan["urls"][:plan.get("max_pages", 3)]:
            r = run_page(u, plan, auditor)
            if r:
                res["pages"].append(r)
        home = res["pages"][0] if res["pages"] else None
        if plan.get("auto") and home and home.get("cap"):
            with st.spinner("Autopilot: looking for the other important pages..."):
                more_urls, note = evidence.autopilot_pages(home["cap"].get("final_url") or home["url"], home["cap"].get("html", ""))
            res["notes"].append(note)
            for u in more_urls:
                r = run_page(u, plan, auditor)
                if r:
                    res["pages"].append(r)
        if len(plan["urls"]) > plan.get("max_pages", 3):
            res["notes"].append(f"Only the first {plan.get('max_pages', 3)} addresses were audited. Run the rest in another search, or add a sitemap to pick pages by template.")
    if "container" in plan["scopes"]:
        with st.status("Reading Tag Manager containers", expanded=True) as status:
            conts = containers_for(plan["gtm_ids"], auditor, status)
            status.update(label="Containers read", state="complete")
        res["containers"] = dict(root=workflow.build_containers(conts, "Tag Manager containers"), containers=conts)
    if "ga4" in plan["scopes"]:
        if auditor is None:
            res["notes"].append("A GA4 property lookup needs your Google account. Sign in on the Profile page and search again.")
        else:
            with st.status("Looking up GA4 properties", expanded=True) as status:
                gmap, _ = ga_lookup(set(plan["ga4_ids"]), auditor, status)
                full = core.Auditor(creds, dict(days=30))
                targets = [gmap[g]["row"] for g in plan["ga4_ids"] if gmap and g in gmap]
                rows = S.get("ask_ga_rows") or auditor.list_ga4()
                S["ask_ga_rows"] = rows
                targets += [r for r in rows if r["property_name"].split("/")[-1] in plan["property_ids"]]
                fnd = []
                for p in targets[:3]:
                    status.write(f"Auditing {p['property']}...")
                    f, _inv = full.audit_ga4_property(p)
                    fnd += f
                missing = [g for g in plan["ga4_ids"] if not gmap or g not in gmap]
                status.update(label="GA4 lookup done", state="complete")
            res["ga4"] = dict(findings=fnd, missing=missing)
    if "account" in plan["scopes"]:
        if auditor is None:
            res["notes"].append("Auditing accounts needs your Google account. Sign in on the Profile page and search again.")
        else:
            with st.status("Auditing your accounts", expanded=True) as status:
                bar = st.progress(0.0, "Starting")
                try:
                    f, inv = schedule.run_audit(creds, ", ".join(plan["accounts"]), plan["only"], 30, True,
                                                lambda d, n, label: bar.progress(d / max(n, 1), f"{d}/{n}  {label}"))
                    res["account"] = dict(findings=f, inventory=inv)
                    status.update(label="Account audit done", state="complete")
                except schedule.ScheduleError as e:
                    status.update(label="Nothing to audit", state="error")
                    res["notes"].append(str(e))
                bar.empty()
    return res


def gather_evidence(plan):
    """Reads the sitemap and uploads. Adds the chosen pages to the plan. Returns the evidence dict (or None) and notes."""
    ev, notes = {}, []
    if (sitemap_in or "").strip() or sitemap_file is not None:
        with st.spinner("Reading the sitemap..."):
            sm = evidence.load_sitemap((sitemap_in or "").strip(), seed=sitemap_file.getvalue() if sitemap_file is not None else None)
        notes += sm["notes"]
        if sm["urls"]:
            mode = "all" if pages_mode.startswith("All") else "journey" if pages_mode.startswith("Funnel") else "templates"
            picked, note = evidence.pick_pages(sm["urls"], mode, int(all_n) if mode == "all" else top_n)
            if note:
                notes.append(note)
            plan["urls"] = list(dict.fromkeys(plan["urls"] + picked))
            plan["max_pages"] = len(plan["urls"])
            if "page" not in plan["scopes"]:
                plan["scopes"].append("page")
            plan["lines"].append(f"Read the sitemap ({len(sm['urls'])} pages), then audit {len(picked)} page(s) chosen as {'the first pages' if mode == 'all' else 'one per funnel stage' if mode == 'journey' else 'one per template'}.")
            ev["sitemap"] = dict(source=sm["source"], total=len(sm["urls"]), templates=evidence.group_templates(sm["urls"]), mode=mode, audited=picked)
    F, conts = [], {}
    for f in gtm_files or []:
        try:
            ff, cont = evidence.export_container(f.getvalue(), f.name)
            F += ff
            conts[cont["id"]] = cont
        except Exception as e:  # noqa: BLE001
            notes.append(f"{f.name}: {e}")
    if gtm_files:
        plan["lines"].append(f"Audit {len(gtm_files)} exported Tag Manager container file(s) offline.")
    ev["gtm"] = dict(findings=F, containers=conts) if (F or conts) else None
    evs = []
    for f in csv_files or []:
        try:
            evs.append(evidence.analyze_events_csv(f.getvalue(), f.name))
        except ValueError as e:
            notes.append(f"{f.name}: {e}")
    if evs:
        plan["lines"].append(f"Review {len(evs)} GA4 events file(s) by hostname and stream.")
    ev["events"] = evs
    if apk_file is not None:
        try:
            ev["apk"] = evidence.analyze_apk(apk_file.getvalue(), apk_file.name)
            plan["lines"].append("Review the Android app package for SDKs, permissions and consent.")
        except ValueError as e:
            notes.append(f"{apk_file.name}: {e}")
    hars = []
    for f in har_files or []:
        try:
            hars.append(evidence.analyze_har(f.getvalue(), f.name))
        except ValueError as e:
            notes.append(f"{f.name}: {e}")
    if (journey_text or "").strip():
        with st.status("Recording your journey in a browser", expanded=True) as jst:
            try:
                sess = None
                if session_file is not None:
                    sess, snote = journey.parse_session(session_file.getvalue())
                    notes.append(snote)
                jh, jn = journey.record(journey_text, progress=lambda m: jst.write(m), session=sess)
                hars.append(jh)
                notes += jn
                jst.update(label=f"Journey recorded: {jh['requests']:,} requests", state="complete")
            except (ValueError, journey.pagecapture.BrowserUnavailable) as e:
                notes.append(f"Journey not recorded: {e}")
                jst.update(label="Journey not recorded", state="error")
    if hars:
        plan["lines"].append(f"Read {len(hars)} recorded journey file(s) ({sum(h['requests'] for h in hars):,} requests).")
    ev["har"] = hars
    plats = []
    for f in plat_files or []:
        try:
            plats.append(evidence.analyze_platform_csv(f.getvalue(), f.name))
        except ValueError as e:
            notes.append(f"{f.name}: {e}")
    if (meta_id or "").strip() and (meta_token or "").strip():
        with st.status("Reading Meta events through the Graph API...", expanded=False) as mst:
            try:
                plats.append(platformapi.meta_report(meta_id, meta_token.strip()))
                mst.update(label="Meta events read", state="complete")
            except (platformapi.PlatformError, ValueError) as e:
                notes.append(f"Meta API: {e}")
                mst.update(label="Meta events not read", state="error")
    if plats:
        plan["lines"].append(f"Read {len(plats)} ad platform event report(s) for server-side events.")
    ev["platform"] = plats
    has = bool(ev.get("sitemap") or ev.get("gtm") or evs or ev.get("apk") or hars or plats)
    return (ev if has else None), notes


if go:
    plan = query.parse(S.get("ask_q", ""))
    plan["lens"] = focus or "full"
    plan["auto"] = bool(auto) and len(plan["urls"]) == 1
    if plan["auto"]:
        plan["consent"] = True
        plan["lines"].append("Autopilot is on: the cookie banner is accepted, harmless controls are clicked, and one page per funnel step is found and audited too.")
    if focus:
        plan["lines"].insert(0, f"Focus: audit specifically for the {lenses.LENSES[focus]}. Findings, views and the report are limited to what that team needs.")
    ev_in, ev_notes = gather_evidence(plan)
    if ev_in and plan["empty"]:
        plan["empty"] = False
    if plan["empty"]:
        S.pop("ask_result", None)
        ui.notice("I could not tell what to audit", "Include a website address (example.com), a Tag Manager ID (GTM-XXXX), a GA4 ID (G-XXXX), or say "
                  "something like 'audit all gtm containers for acme'. Click one of the examples to see the idea.", "info")
    else:
        S["ask_result"] = run_plan(plan)
        r = S["ask_result"]
        r["evidence"] = ev_in
        r["lens"] = plan["lens"]
        r["notes"] += ev_notes
        if save_hist:
            for p in r["pages"]:
                if p["cap"]:
                    p["run_id"] = ui.save_history("page", p["an"]["page_host"], p["cap"].get("final_url", ""), p["findings"], dict(via="ask"))
            if r["account"] and r["account"]["findings"]:
                ui.save_history("audit", "Audit anything", ", ".join(plan["accounts"]) or "all accounts", r["account"]["findings"], dict(via="ask"))
        st.rerun()

# ------------------------------------------------------------------------------------------------ results
R = S.get("ask_result")
if not R:
    st.stop()
plan = R["plan"]
LENS = R.get("lens", "full")
EV = R.get("evidence")


def lf(findings):
    """Findings for the selected team (all of them for the full audit)."""
    return consultant.filter_for_lens(findings, LENS)


def team_inputs():
    pages_ = [dict(url=p["url"], cap=p["cap"], an=p["an"]) for p in R["pages"] if p.get("cap")]
    pages_ += [dict(url=h["cap"]["final_url"], cap=h["cap"], an=h["an"], visited=h["pages"]) for h in (EV or {}).get("har") or []]
    conts_ = {}
    for p in R["pages"]:
        conts_.update(p["containers"])
    if EV and EV.get("gtm"):
        conts_.update(EV["gtm"]["containers"])
    return pages_, conts_


with st.container(border=True):
    st.markdown("**What I understood**")
    for line in plan["lines"]:
        st.markdown(f"- {line}")
for n in R["notes"]:
    ui.notice("Note", n, "info")
if LENS != "full" and (team_inputs()[0] or EV):
    _tp, _tc = team_inputs()
    ui.section("focus", "00", f"{lenses.LENSES[LENS]} view", "This audit was run for one team. The view below comes first, then the supporting detail.")
    for _title, _blocks in lenses.analyze(LENS, _tp, EV, _tc)["sections"]:
        ui.render_blocks(_blocks)
    if LENS == "media":
        st.caption("Server-side events cannot be seen from a browser. Add an ad platform event report in Add evidence to include them.")


def downloads(prefix, root, findings, cap=None, key=""):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    d = st.columns(5)
    d[0].download_button("Report (.html)", workflow.to_html(root, dict(when=R["when"])), f"{prefix}-{stamp}.html", "text/html", key=f"dl_h_{key}")
    d[1].download_button("Outline (.md)", workflow.to_markdown(root).encode("utf-8"), f"{prefix}-{stamp}.md", "text/markdown", key=f"dl_m_{key}")
    d[2].download_button("Outline (.csv)", report.to_csv(workflow.to_rows(root), ["path", "level", "status", "title", "summary", "facts"]),
                         f"{prefix}-outline-{stamp}.csv", "text/csv", key=f"dl_o_{key}")
    d[3].download_button("Findings (.csv)", report.to_csv(findings, report.COLS), f"{prefix}-findings-{stamp}.csv", "text/csv", key=f"dl_f_{key}")
    if cap:
        d[4].download_button("Capture (.json)", json.dumps(cap, default=str), f"{prefix}-capture-{stamp}.json", "application/json", key=f"dl_c_{key}")


def show_page(p, key):
    root, F, cap, an = p["root"], p["findings"], p["cap"], p["an"]
    if p.get("blocked"):
        ui.blocked_panel(p["url"], p["blocked"])
        return
    if p["limited"]:
        ui.notice("Limited check (no browser on this server)", "Network, CSP, console and dataLayer need a real browser. Run the tool on your own computer or "
                  "capture the page with the Chrome extension for those sections.", "info")
    else:
        ui.section("overview", "01", "Overview", "The page at a glance.")
        reqs = cap.get("requests", [])
        failed = sum(1 for r in reqs if workflow.failure_cause(r))
        n_csp = len(cap.get("csp", [])) + sum(1 for r in reqs if (r.get("blocked_reason") or "").lower() == "csp")
        ga = {e.get("tid") for e in an["hits"]["ga4"] if e.get("tid")}
        ui.static_events_block(an)
        ui.metrics([("Requests", len(reqs), "network calls"), ("Failed", failed, "by any cause"), ("CSP blocks", n_csp, "policy violations"),
                    ("Containers", len(p["containers"]), "Tag Manager"), ("GA4 IDs", len(ga), "receiving hits"),
                    ("dataLayer", len(cap.get("datalayer", [])), "pushes")], key=f"ask_kpi_{key}")
    ui.toc([("overview", "Overview"), ("summary", "Summary"), ("report", "Structured report"), ("downloads", "Downloads")])
    ui.section("summary", "02", "Summary", "Plain-language verdict, what to fix first, and every problem explained.")
    ui.summary_block(lf(F), (an or {}).get("page_host", "Page audit"), f"ask_page_{key}")
    ui.section("report", "03", "Structured report", "From the page down to every container, tag, variable, request and error. Search inside it.")
    if LENS == "full":
        components.html(workflow.to_html(root, dict(when=R["when"])).decode("utf-8"), height=900, scrolling=True)
    else:
        with st.expander("Technical detail: the full structured report for this page"):
            components.html(workflow.to_html(root, dict(when=R["when"])).decode("utf-8"), height=900, scrolling=True)
    ui.section("downloads", "04", "Downloads", "Take the report with you.")
    downloads(f"audit-{(an or {}).get('page_host', 'containers')}", root, F, cap, key)


def evidence_findings(ev):
    out = []
    if not ev:
        return out
    out += (ev.get("gtm") or {}).get("findings", [])
    for e in ev.get("events") or []:
        out += e["findings"]
    out += (ev.get("apk") or {}).get("findings", [])
    for h in ev.get("har") or []:
        out += h["findings"]
    for pe in ev.get("platform") or []:
        out += pe["findings"]
    return out


def full_report(F, key, cap=None, an=None, conts=None, ev=None, url="", more=None, lens="full"):
    extra = dict(complete=True, evidence=ev or {})
    la = lenses.analyze(lens, (more or {}).get("pages") or [], ev, conts)
    extra.update(lens=lens, lens_sections=la["sections"], lens_findings=la["findings"])
    if ev:
        if ev.get("sitemap"):
            extra["sitemap"] = ev["sitemap"]
        if ev.get("events"):
            extra["events"] = ev["events"][0]
        if ev.get("apk"):
            extra["apk"] = ev["apk"]["facts"]
    extra.update(more or {})
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    fkey = f"files_{key}_{lens}"
    tag = {"full": "complete-report", "media": "media-report", "clm": "clm-report"}.get(lens, "report")
    # The files are built only when asked for: building five formats on every screen refresh is slow and can exhaust a small server.
    if st.button(f"Build the {lenses.LENSES.get(lens, 'complete').lower()} report files", key=f"fr_build_{key}_{lens}", type="primary", icon=":material/description:"):
        with st.spinner("Building the PDF, HTML, Markdown, PowerPoint and Excel files..."):
            doc = consultant.build(F, dict(url=url, when=R["when"]), cap, an, conts or {}, extra)
            roots = [(p.get("url", ""), p["root"]) for p in (more or {}).get("pages", []) if p.get("root")]
            roots += [(n, (more or {})[k]) for n, k in (("Tag Manager containers", "containers_root"), ("Tag Manager exports", "evidence_root")) if (more or {}).get(k)]
            files = {}
            for label, name, fn, mime in (
                    ("PDF", "pdf", lambda: consultant.to_pdf(doc), "application/pdf"),
                    ("HTML", "html", lambda: consultant.to_html(doc), "text/html"),
                    ("Markdown", "md", lambda: consultant.to_markdown(doc).encode("utf-8"), "text/markdown"),
                    ("PowerPoint", "pptx", lambda: deck.to_pptx(doc), PPTX),
                    ("Excel (all data)", "xlsx", lambda: fulldata.to_xlsx(F, (more or {}).get("pages"), ev, roots), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")):
                try:
                    files[label] = (fn(), f"{tag}-{doc['host']}-{stamp}.{name}", mime)
                except Exception as e:  # noqa: BLE001
                    log.exception("report_build_failed", e, format=label)
                    files[label] = (None, str(e)[:120], mime)
            S[fkey] = files
    files = S.get(fkey)
    if files:
        cols = st.columns(len(files))
        for col, (label, (data, fname, mime)) in zip(cols, files.items()):
            if data is None:
                col.warning(f"{label} could not be built: {fname}")
            else:
                col.download_button(f"Download {label}", data, fname, mime, key=f"fr_{label}_{key}_{lens}")


if EV:
    ui.section("evidence", "00", "Evidence you added", "Sitemap, exports, events and app files read for this audit.")
    if EV.get("sitemap"):
        sm = EV["sitemap"]
        st.markdown(f"**Sitemap** `{sm['source']}`: {sm['total']} pages in {len(sm['templates'])} templates. "
                    f"{'First ' + str(len(sm['audited'])) + ' pages' if sm['mode'] == 'all' else 'One page per template'} audited.")
        st.dataframe(pd.DataFrame([dict(template=t["template"], pages=t["count"], example=t["url"], audited=t["url"] in sm["audited"]) for t in sm["templates"]]),
                     width="stretch", hide_index=True)
    if EV.get("gtm"):
        st.markdown(f"**Tag Manager exports**: {len(EV['gtm']['containers'])} container(s) audited offline.")
        ui.summary_block(EV["gtm"]["findings"], "Tag Manager exports", "ask_ev_gtm")
        gt_root = workflow.build_containers(EV["gtm"]["containers"], "Tag Manager exports", EV["gtm"]["findings"])
        components.html(workflow.to_html(gt_root, dict(when=R["when"])).decode("utf-8"), height=700, scrolling=True)
    for i, e in enumerate(EV.get("events") or []):
        st.markdown(f"**GA4 events** `{e['name']}`: {e['distinct']} distinct events, {e['total']:,} rows.")
        t1, t2, t3 = st.tabs(["By hostname", "By stream", "Top events"])
        t1.dataframe(pd.DataFrame(e["hosts"], columns=["hostname", "event rows", "distinct events"]), width="stretch", hide_index=True)
        t2.dataframe(pd.DataFrame(e["streams"], columns=["stream", "event rows", "distinct events"]), width="stretch", hide_index=True)
        t3.dataframe(pd.DataFrame(e["events"], columns=["event", "rows"]), width="stretch", hide_index=True)
        ui.summary_block(e["findings"], f"GA4 events: {e['name']}", f"ask_ev_csv_{i}")
    for h in EV.get("har") or []:
        st.markdown(f"**Recorded journey** `{h['name']}`: {h['requests']:,} requests across {len(h['pages'])} page(s).")
        if h["pages"]:
            st.dataframe(pd.DataFrame(dict(page=h["pages"])), width="stretch", hide_index=True)
        ui.summary_block(h["findings"], f"Recorded journey: {h['name']}", f"ask_ev_har_{h['name']}")
    for pe in EV.get("platform") or []:
        st.markdown(f"**{pe['platform']} event report** `{pe['name']}`: {sum(pe['by_source'].values()):,} events. By source: "
                    + (", ".join(f"{k} {v:,}" for k, v in pe["by_source"].items()) or "n/a") + ".")
        st.dataframe(pd.DataFrame(pe["events"], columns=["event", "count", "by source"]), width="stretch", hide_index=True)
        ui.summary_block(pe["findings"], f"{pe['platform']} event report", f"ask_ev_plat_{pe['name']}")
    if EV.get("apk"):
        a = EV["apk"]["facts"]
        st.markdown(f"**Android app** `{a['package'] or a['name']}`: {a['size_mb']} MB, {len(a['sdks'])} SDK(s), {len(a['permissions'])} permission(s).")
        ui.summary_block(EV["apk"]["findings"], "Android app", "ask_ev_apk")
if R["pages"]:
    pages = R["pages"]
    tabs = st.tabs([((urlparse(p["url"]).path.rstrip("/") or "Home")[-28:] if len({urlparse(q["url"]).netloc for q in pages}) == 1 else (p["an"]["page_host"] if p["an"] else p["url"])) for p in pages]) if len(pages) > 1 else [st.container()]
    for i, (t, p) in enumerate(zip(tabs, pages)):
        with t:
            show_page(p, str(i))

if R["containers"]:
    ui.section("containers", "01", "Tag Manager containers", "Tags, triggers, variables and IDs read from each container.")
    components.html(workflow.to_html(R["containers"]["root"], dict(when=R["when"])).decode("utf-8"), height=800, scrolling=True)
    downloads("containers", R["containers"]["root"], [], None, "cont")

if R["ga4"]:
    g = R["ga4"]
    ui.section("ga4", "01", "GA4 properties", "Configuration and findings for the properties found.")
    if g["missing"]:
        ui.notice("Not found in your account", "These GA4 IDs are not in any property your Google account can open: " + ", ".join(g["missing"]), "warn")
    if g["findings"]:
        ui.summary_block(lf(g["findings"]), "GA4 property audit", "ask_ga4")
        st.dataframe(pd.DataFrame(g["findings"])[["account", "entity", "check", "status", "detail"]], width="stretch", hide_index=True)

if R["account"]:
    a = R["account"]
    F = a["findings"]
    ui.section("account", "01", "Account audit", "Every property and container in scope.")
    tot = collections.Counter(r["status"] for r in F)
    ui.metrics([("Items", len({(r["scope"], r["entity_id"] or r["entity"]) for r in F}), "audited"), ("Fail", tot["FAIL"], "broken or missing"),
                ("Warn", tot["WARN"], "risks and gaps"), ("Errors", tot["ERROR"], "could not run"), ("Pass", tot["PASS"], "passed")], key="ask_acct_kpi")
    with st.container(border=True):
        ui.summary_block(F, "Account audit", "ask_acct")
    t1, t2, t3 = st.tabs(["By account", "Items by health", "All findings"])
    t1.dataframe(pd.DataFrame(report.by_account(F)), width="stretch", hide_index=True)
    t2.dataframe(pd.DataFrame(report.summarize(F)), width="stretch", hide_index=True)
    t3.dataframe(pd.DataFrame(F), width="stretch", hide_index=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    d1, d2, d3 = st.columns(3)
    d1.download_button("Excel report (.xlsx)", report.to_xlsx(F, a["inventory"]), f"audit-{stamp}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    d2.download_button("HTML report", report.to_html(F, dict(title="Audit anything", user=S.get("email", ""), scope_text=", ".join(plan["accounts"]) or "all accounts", days=30)),
                       f"audit-{stamp}.html", "text/html")
    d3.download_button("Findings (.csv)", report.to_csv(F, report.COLS), f"audit-{stamp}.csv", "text/csv")

# ------------------------------------------------------------------------------------------------ the one final download
# ------------------------------------------------------------------------------------------------ team views
if LENS == "full" and (R["pages"] or EV):
    _pages, _conts = team_inputs()
    if _pages or (EV and (EV.get("events") or EV.get("apk") or EV.get("platform"))):
        ui.section("teams", "98", "Team views", "What the media team and the CLM team need, read from the same audit.")
        _t1, _t2 = st.tabs(["Media team", "CLM team"])
        with _t1:
            ui.render_blocks(lenses.analyze("media", _pages, EV, _conts)["sections"][0][1])
            st.caption("Server-side events cannot be seen from a browser. Add an ad platform event report in Add evidence to include them.")
        with _t2:
            ui.render_blocks(lenses.analyze("clm", _pages, EV, _conts)["sections"][0][1])

ui.section("complete", "99", "Download the complete report" if LENS == "full" else f"Download the {lenses.LENSES[LENS]} report",
           "One file from start to end: summary, every finding, every page, export, events file and app, the full outline, all checks including passed ones, and the fix plan."
           if LENS == "full" else "The report for this team: its findings, its view, the evidence behind them and the fix plan, in PDF, HTML, Markdown, PowerPoint and Excel.")
allF, allC, pg = [], {}, []
for p in R["pages"]:
    if p.get("blocked"):
        continue
    allF += p["findings"]
    allC.update(p["containers"])
    pg.append(dict(url=p["url"], cap=p["cap"], an=p["an"], root=p["root"], limited=p["limited"]))
allF += evidence_findings(EV)
if EV and EV.get("gtm"):
    allC.update(EV["gtm"]["containers"])
for h in (EV or {}).get("har") or []:
    pg.append(dict(url=h["cap"]["final_url"], cap=h["cap"], an=h["an"], root=None, limited=False, visited=h["pages"]))
    allF += []
more = dict(pages=pg)
if R["containers"]:
    more["containers_root"] = R["containers"]["root"]
if EV and EV.get("gtm"):
    more["evidence_root"] = workflow.build_containers(EV["gtm"]["containers"], "Tag Manager exports", EV["gtm"]["findings"])
if R["ga4"]:
    allF += R["ga4"]["findings"]
    more["ga4"] = R["ga4"]
if R["account"]:
    allF += R["account"]["findings"]
    more["account"] = R["account"]["findings"]
first = next((p for p in R["pages"] if not p.get("blocked")), None)
if allF or pg or (EV and EV.get("platform")):
    full_report(allF, "all", first["cap"] if first else None, first["an"] if first else None, allC, EV, first["url"] if first else "", more, LENS)
else:
    st.caption("Nothing to put in a report yet.")
