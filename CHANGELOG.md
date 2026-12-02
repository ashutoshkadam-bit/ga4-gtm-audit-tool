# Changelog

## Unreleased (full consultant report, extra page checks, container export audit)
- Page audit has the same start-of-page "Audit for" choice (Media team, CLM team, or none for full). Braze regional SDK hosts (for example sdk.fra-01.braze.eu) are now detected as a CLM platform, found by auditing nike.com and zalando.co.uk.

- Audit anything now starts with an "Audit for" choice: Media team, CLM team, or nothing for the full audit. A team audit limits findings, shows that team view first and builds that team report; the old "Report for" selector at the bottom is gone.
- Removed the remaining limits on the team views. The tool can now record a journey itself: write steps (open, click, type, press, wait, scroll, accept cookies) in Add evidence and a real browser runs them and saves a HAR recording (new `gga/journey.py`; test values only, addresses are checked against private networks). Recordings get a quality report (stages reached and missing, request bodies, cookies). Server-side Tag Manager container exports are now read: clients, tags, and settings checked against the public Stape Meta Conversions API template (test ID left on, access token typed into the tag, optimistic scenario, consent ignored, no trigger). The ad platform report reader now accepts long and wide layouts (one column per source), Google Ads and other platforms' tables, and works columns out from values when headers are unusual. Page counts for recordings use the browser's own document marker so iframes are not counted as pages.
- Team views no longer stop at one page or at what a browser can see. New evidence inputs: a recorded journey (.har from the browser's Network tab) that is read as a full journey through search, cart, checkout and thank-you (including logged-in steps), and ad platform event reports (.csv from Meta Events Manager or Google Ads) that show server-side events, browser/server overlap, deduplication and match quality. New page choice "Funnel pages (one per stage)" picks home, listing, product, search, cart, checkout, lead form, sign-up, login and thank-you pages from the sitemap. The Media view now detects server-side and first-party tagging endpoints (for example sgtm hosts, first-party gtag, Stape, Addingwell, Zaraz), shows which pages stand for each funnel stage and which sitemap pages could be added, and ignores library downloads when counting pixel events. Page audit gets the same Media and CLM tabs and the Report for selector. Fixed on real sites (hubspot.com, shopify.com): image names such as hero@2x.webp were reported as e-mail addresses, and consent platforms that load as scripts (HubSpot, OneTrust and others) are now recognised.
- New team views in Audit anything: Media team and CLM team (new `gga/lenses.py`). A "Team views" section shows each view on screen, and a "Report for" selector (Full audit, Media team, CLM team) at the bottom builds the PDF, HTML, Markdown, PowerPoint and Excel for that team. Media: detects 19 ad and attribution platforms (Meta, Google Ads, Floodlight, Pinterest, TikTok, LinkedIn, Snap, Reddit, X, Microsoft UET, Criteo and more) from the network log, reads their events, IDs, event IDs, value and currency, click-ID cookies and consent timing, adds a funnel map of standard event names per platform, event coverage against an uploaded GA4 events file, app attribution SDKs, and a checklist. CLM: detects 29 CRM, CDP, e-mail, push and engagement tools, checks overlap, consent timing, e-mail in URLs, identity signals, lifecycle events (GA4 and Segment spec names) against the page and the events file, app engagement SDKs and push permission, and adds a checklist. Sources: Meta, Google, Segment (Twilio), Stape and Trackingplan public documentation.
- The complete report files (PDF, HTML, Markdown, PowerPoint, Excel) are now built when you press "Build the complete report files", not on every screen refresh. Building five formats on every refresh was slow and could exhaust a small hosted server ("Error running app"). Fixed a NameError in the Page audit downloads. A format that fails to build shows its own message instead of stopping the page.
- The PowerPoint now also carries Part II (page record, check register, outline tables as slides), and the final download section adds an Excel workbook with all the data uncut (checks, every request, console, cookies, dataLayer, CSP, headers, outline, events, sitemap, app). New `gga/fulldata.py`.
- Hosted sign-in now survives a browser reload: after Google sign-in an encrypted token (refresh token, valid 30 days) is kept in a browser cookie and the session is rebuilt from it; Sign out clears it. Needs a stable `GGA_STATE_KEY` secret, otherwise a server restart signs people out.
- Downloads: Audit anything now ends with one final "Download the complete report" (PDF, HTML, Markdown, PowerPoint) covering the report plus a Part II record: page-by-page network, failures, tracking hits, dataLayer, console, cookies and headers; every check including passed and info; the full outline; GA4 and account results; and your uploaded evidence. The duplicate per-page and top-of-page full-report buttons are gone.
- Scoring: warnings alone take off at most 40 points, so only failures can make an item Critical (a page with 22 warnings and no failures used to score 0). The detailed summary now says item or items correctly and always shows section 6.
- Audit anything now asks for more evidence (Add evidence): a sitemap or site address (reads robots.txt and nested sitemaps, groups pages into templates, audits the home page plus one page per template or the first 30 pages), Tag Manager export files (audited offline), GA4 events CSV files with hostname and stream (page_view, non-production hostnames, naming, reserved names, event limits, app streams) and an Android APK (static review of SDKs, permissions, Firebase app ID, consent library; nothing is run). New `gga/evidence.py`. The full report gains GA4 data profile, Android app audit and sitemap coverage sections, and one combined report covers every page and file.
- Removed two limits: compressed sitemaps (.xml.gz, fetched or uploaded) are now read, and you can set the page limit for all-pages audits (up to 500, with up to 100,000 sitemap addresses and 200 child sitemaps). The APK review no longer depends on class names: it also looks at manifest components, server addresses and library files, reports when classes are shrunk, and reads .xapk, .apks and .aab bundles.
- New PowerPoint download (Download PPTX) built with python-pptx in `gga/deck.py`: Havas CSA logo and "Prepared by Havas CSA" on the title and closing slides, header band, KPI cards, native score chart, issue register, one slide per P0 and P1 finding (evidence, why, fix, done when, speaker notes), legal track, roadmap, architecture, GA4 profile, app audit and the fix register. Fixed a KeyError in the container view for exported containers.
- Uploads verified with real files in a browser (GTM exports, GA4 events CSVs, a 135 MB APK). Fixes: the APK review took 4.5 minutes and is now under a second; the package name was wrong (now read from the manifest, with version, target SDK, debuggable, clear-text, exported components and deep links); exported containers now show the full tag, trigger and variable outline; GA4 events files may be UTF-16 or separated by semicolons or tabs and are checked for event families, runaway events, personal data in names and silent hostnames.
- The full report now has a cover with KPI cards, a contents list, severity-coloured finding cards (evidence, why, fix, done-when, source) and a paginated A4 PDF download (new dependency fpdf2) next to HTML and Markdown.
- New `gga/consultant.py`: a full consultant-style audit report modelled on a professional analytics audit write-up. It has key facts, a severity guide (P0, P1, P2 and a separate legal track), an executive summary with direct answers, scorecard and issue register, scope and limits, measurement architecture, dataLayer versus Tag Manager versus GA4, findings with Evidence, Why it matters, Fix, Owner and Effort, a roadmap, and appendices ending in a fix register with acceptance tests. Download it as print-ready HTML (save as PDF) or Markdown from Audit anything and Page audit. It also flags e-mail addresses in tracking URLs as P0.
- New `gga/pagechecks.py`, run by every page audit: Consent Mode state (reads the `gcd` and `gcs` hit parameters), ads signals before consent,
  HSTS and CSP strength, CSP versus loaded hosts and vendor-list drift, server-information headers, IP lookup services, dataLayer quality
  (page context, auto-event noise, event naming, personal data), SEO (title, description, canonical, Open Graph, JSON-LD, headings) and
  accessibility (pinch-zoom, language, alt text, image size, unlabelled controls, DOM size, autoplay media). Each has a fix guide.
- Page capture now records exact page counts from the live DOM (`dom`), because the saved HTML is cut at 600 KB. Captures without them fall back to the HTML and say when counts are minimums.
- New `gga/gtmexport.py` and `python cli.py --gtm-export file.json ...`: audit an exported Tag Manager container offline with no sign-in. It reuses the
  API hygiene checks (now `core.gtm_version_checks`) and adds Consent Initialization, unfiltered click triggers, duplicate GA4 configuration,
  risky Custom HTML, advertising tags without consent checks and event naming.

## 1.4.0 (audit anything, full structured report)
- New default page **Audit anything**: type what you want checked in your own words (a website, a GTM-XXXX container, a G-XXXX ID, a GA4
  property, or account names). The tool shows what it understood, runs the right audits and builds one report. No AI service is involved.
- The report is a full hierarchy from the page down to each tag: every Tag Manager container (tags, triggers, variables, system defined
  variables, GA4/Ads/Meta IDs, events), gtag.js and the whole dataLayer timeline, GA4 properties, vendors, a load-health matrix
  (did each container and tag actually start), CSP (policy, violations, tracking hosts missing from it), network failures grouped by cause,
  console errors, privacy and performance. It can be searched, expanded and downloaded as HTML, Markdown outline or CSV.
- Page capture now records CSP violations, the reason a request was blocked and whether the dataLayer existed before the container.
- New **Detailed summary** beside every Summary (Ask, GA4 & GTM audit, Page audit) and inside the HTML report: what was audited, how scoring works, health of every item, each problem with what it is, what was found and how to fix it, what is working, what could not be checked, and the limits. Downloadable as Markdown.
- Restyled after the Vercel design system (ink on white, hairline borders, Geist type, pill buttons, mesh-gradient accent).
- Summaries are always fully open (no tabs or accordions) and the HTML reports expand everything when printed, so a PDF shows all of it.
- Cleaner results: the Audit anything hero collapses to a compact search once results show, results are numbered sections with an On this page row, and content is narrower and calmer.
- The audit browser now presents as an ordinary Chrome instead of HeadlessChrome (matching user agent and client hints, real Chrome or Edge when installed) and can adopt your own browser's user agent and language (Look like my browser). When a site's bot protection still answers with a challenge or 403, a new Bot protection finding says so instead of reporting the challenge page as the site.
- Use my own Chrome (optional, local runs): the audit can open a tab in your real Chrome through its debugging port, so sites see your own address, cookies and browser. Verified on a bank site that loads fully this way.
- Optional remote browser for the hosted audit: set the secret GGA_REMOTE_BROWSER to a provider's DevTools or websocket address (see DEPLOY.md) and hosted audits run in that browser, falling back to the server's own browser if it does not answer.
- New look: modern theme (gradient hero, colour-coded metric cards, pill buttons, glass header with version), a redesigned searchable report with status chips and dark mode.
- Looking up your own GTM account for container names is now an option (it is slow), off by default.
- The new checks have guides in the Guides page and are included in History.

## 1.3.0 (summaries and scheduled audits)
- An executive **Summary** now opens the audit results and the Page audit overview, and heads the HTML and Excel reports: overall health, what to
  fix first, what to schedule, what could not be checked, the accounts and items that need most attention.
- New **Schedules** page: run an audit daily, weekly or monthly without anyone present, save each run to History and get a webhook
  (Slack, Teams, Google Chat, Discord) or email alert when something is new or got worse. Saved sign-ins are encrypted and read-only.
- New workflow `scheduled-audits.yml` runs the due schedules every day (`python -m gga.schedule`).

## 1.2.0 (history release)
- New **History** page: every audit is saved, and any two runs can be compared (new problems, got worse, fixed, improved, still open,
  health score per item). Trends chart and "problems that keep coming back". Compare against a findings file you downloaded earlier.
- Results pages now say "Since your last run: ..." right after an audit.
- History is stored in a PostgreSQL database when `GGA_DATABASE_URL` is set, in a file on your own computer when running locally,
  or in the browser session only on a hosted copy without a database. Each person sees only their own runs.
- CI now tests against a real PostgreSQL.

## 1.1.0 (foundations release)
- Added an MIT licence, security policy and contributing guide.
- Added an automated test suite (Python and Chrome extension) and continuous integration on GitHub Actions.
- Pinned every direct dependency to a tested version; Dependabot proposes updates weekly.
- Added structured logging and optional error reporting to Sentry (`SENTRY_DSN`), plus privacy-safe usage events.

## 1.0.0
- GA4 and GTM audit, live site check, browser Page audit and Chrome extension, fix guides and frameworks library,
  profile with own OAuth client and tokens, new interface, hosted deployment.
