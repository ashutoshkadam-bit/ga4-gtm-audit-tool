"""Fix guides: why each check matters, how to fix it, and where the official source is.

Written in our own words from public documentation. Every link was found on the publisher's own site. A check with no
link has none because we did not find an authoritative page for it. Treat limits and defaults as of the writing date
(Nov 2026) and confirm against the linked page before acting, because Google changes them.
"""
GA = "https://support.google.com/analytics/answer/"
TM = "https://support.google.com/tagmanager/answer/"

_UA_SRC = ("Google: Universal Analytics migration Q&A", GA + "14196937")
_CONSENT_SRC = ("Tag Manager Help: Introduction to user consent management", TM + "12329599")
_KEY_SRC = ("Analytics Help: Mark events as key events", GA + "13128484")
_LIMITS_SRC = ("Analytics Help: Configuration limits", GA + "12229528")
_SETUP_SRC = ("Analytics Help: Set up Analytics for a website and/or app", GA + "14183469")

GUIDES = {
    # ------------------------------------------------------------------ GA4
    "Data retention": dict(
        why="Event-level data is kept for only 2 months unless you change it. That limits how far back Explorations "
            "and funnel reports can look. Standard aggregated reports are not affected.",
        fix="Admin > Data settings > Data retention. Set Event data retention to 14 months, the longest a standard "
            "property allows. The change takes effect after a short delay and can be reverted.",
        source=("Analytics Help: Data retention", GA + "7667196")),
    "Data streams": dict(
        why="A property with no data stream collects nothing, so it is empty or abandoned.",
        fix="Add a web or app data stream and install its tag, or archive the property if it is no longer used.",
        source=_SETUP_SRC),
    "Enhanced measurement": dict(
        why="When it is off, GA4 does not collect scrolls, outbound clicks, site search, video engagement, file "
            "downloads or form interactions automatically.",
        fix="Admin > Data streams > choose the stream > Enhanced measurement, and switch on the events you need.",
        source=("Analytics Help: Enhanced measurement events", GA + "9216061")),
    "Key events": dict(
        why="Key events are GA4's conversions. With none, nothing is reported as a conversion. Some events such as "
            "purchase are marked by default but do not fit sites that generate leads. Standard properties allow up "
            "to 30 key events.",
        fix="Mark your real business events (form submit, call click, thank-you page view) as key events. Do not "
            "mark page_view itself. Create a derived event for a specific page instead.",
        source=_KEY_SRC),
    "Key events firing": dict(
        why="A key event with no hits means that conversion is not being recorded, or the event is defined but "
            "irrelevant to the site (for example the default purchase event on a lead-generation site).",
        fix="Test the tag and trigger in Tag Manager Preview mode and Tag Assistant. Remove key events that do not "
            "apply and fix the ones that should fire.",
        source=_KEY_SRC),
    "Custom dimensions": dict(
        why="Standard properties allow 50 event-scoped and 25 user-scoped custom dimensions. Near the limit you "
            "cannot add new ones, and after deleting some you may have to wait before adding more.",
        fix="Archive dimensions that no report uses and reuse existing parameters before creating new ones.",
        source=_LIMITS_SRC),
    "Custom metrics": dict(
        why="Standard properties allow 50 custom metrics. They are informational here.",
        fix="Archive metrics nobody uses.",
        source=_LIMITS_SRC),
    "Google Ads links": dict(
        why="A link lets GA4 key events and audiences be used in Google Ads. No link means ad campaigns cannot use "
            "GA4 conversions.",
        fix="Admin > Product links > Google Ads links. Link the Ads accounts that advertise for this site."),
    "BigQuery links": dict(
        why="BigQuery export gives you raw event-level data. Standard properties have a daily export limit of about "
            "1 million events for the batch export, and exports pause if a property keeps exceeding it.",
        fix="Admin > Product links > BigQuery links. Link it where you need raw data, and watch the daily event "
            "count against the limit.",
        source=("Analytics Help: BigQuery Export", GA + "9358801")),
    "Google Signals": dict(
        why="Google signals adds cross-device reporting and demographics for users who consented, and it can trigger "
            "data thresholds that hide small groups. Its extra data is not included in the BigQuery export.",
        fix="Turn it on only if you need those reports and your consent setup allows it.",
        source=("Analytics Help: Activate Google signals", GA + "9445345")),
    "Attribution settings": dict(
        why="The attribution model and look-back windows decide which touchpoints get credit for a conversion. "
            "Different settings change reported numbers, including against Google Ads.",
        fix="Admin > Data display > Attribution settings. Choose the model and windows that match how your team "
            "reports, and keep them the same across properties you compare."),
    "Currency vs timezone": dict(
        why="A US dollar currency with an Asian time zone often means the property was created with defaults, so "
            "revenue shows in the wrong currency and daily boundaries are off.",
        fix="Admin > Property details. Set the right time zone and currency."),
    "Property details": dict(
        why="Time zone, currency and industry category shape reporting. Recorded for reference.",
        fix="Admin > Property details."),
    "Internal traffic filter": dict(
        why="Staff and agency visits distort traffic and conversions. The Google API does not expose filters, so "
            "this tool cannot check them. A data filter, once active, permanently changes the data it is applied to.",
        fix="Define internal traffic by IP address, create the data filter in Testing state, confirm it matches, "
            "then activate it.",
        source=("Analytics Help: Filter out internal traffic", GA + "10104470")),
    "Events last 30d": dict(
        why="No events in the window means tracking is broken, the tag was removed, or the property is abandoned.",
        fix="Check Realtime, then check the site with Tag Assistant. If the site is retired, archive the property.",
        source=_SETUP_SRC),
    "page_view present": dict(
        why="page_view is collected automatically on web streams once the Google tag is installed. Its absence "
            "usually means the tag is missing or blocked, or that the stream is for something else.",
        fix="Confirm the tag is on every page and not blocked by consent settings. Test with Tag Assistant.",
        source=("Analytics Help: Automatically collected events", GA + "9234069")),
    "Unassigned traffic": dict(
        why="Unassigned sessions could not be matched to a default channel group. A high share often points to "
            "inconsistent campaign tagging, or to tags that fire in the wrong order.",
        fix="Standardise UTM source and medium values, review referral exclusions, and check that the Google tag "
            "fires early on the page. Samples under a few hundred sessions are too small to judge.",
        source=("Analytics Help: Traffic acquisition report", GA + "12923437")),
    # ------------------------------------------------------------------ GTM
    "Published version": dict(
        why="A container that was never published does nothing on the website.",
        fix="Review the workspace in Preview mode, then submit and publish a version."),
    "Tags present": dict(
        why="A live version with no tags is either unused or never finished.",
        fix="Finish it, or delete the container if it is not used."),
    "Paused tags": dict(
        why="Paused tags never fire. They add clutter, slow reviews and hide what is really running.",
        fix="Delete tags that are obsolete. Container versions keep the history, so deleting is safe to undo."),
    "Tags with no firing trigger": dict(
        why="A tag with no trigger never fires unless another tag sequences it. A Conversion Linker without a "
            "trigger weakens Google Ads conversion measurement.",
        fix="Attach a trigger. Google suggests the All Pages trigger for a Conversion Linker in most cases.",
        source=("Tag Manager Help: Conversion linker", TM + "7549390")),
    "Unused triggers": dict(
        why="Triggers attached to no tag are clutter and make the container harder to review.",
        fix="Delete them after confirming no tag or trigger group uses them."),
    "Unused variables": dict(
        why="Variables referenced nowhere are clutter, and leftovers often hold old account IDs.",
        fix="Delete them after confirming nothing references them."),
    "Duplicate tags": dict(
        why="Two tags with the same settings and triggers can fire twice and double count conversions.",
        fix="Keep one, and delete or merge the other."),
    "Universal Analytics remnants": dict(
        why="Universal Analytics no longer processes data, so tags for it collect nothing.",
        fix="Remove the Universal Analytics tags and variables, and make sure a GA4 tag does the measuring.",
        source=_UA_SRC),
    "Hardcoded GA4 IDs in tags": dict(
        why="A measurement ID typed into many tags is easy to get wrong and slow to change.",
        fix="Store the ID once in a Constant variable, or reuse configuration settings, and reference it in the tags.",
        source=("Tag Manager Help: Reuse configuration settings", TM + "13438166")),
    "Custom HTML tags": dict(
        why="Custom HTML runs arbitrary code on your site, which is a security and performance risk. Google "
            "advises putting separate tools in separate Custom HTML tags.",
        fix="Replace them with built-in tag templates where one exists, review the rest, and split bundled code.",
        source=("Tag Manager Help: Custom tags", TM + "6107167")),
    "Default/test tag names": dict(
        why="Names like Test or Copy of in a live version suggest unfinished or forgotten work.",
        fix="Rename or delete them, and adopt a naming convention such as Platform - Event - Detail."),
    "Tag consent settings": dict(
        why="Consent settings decide whether a tag may fire for a visitor who has not agreed. Tags without them "
            "rely entirely on the site's own banner. Informational here.",
        fix="For sites subject to privacy law, review consent settings on every tag with the legal owner.",
        source=_CONSENT_SRC),
    "GA4 IDs referenced": dict(
        why="The GA4 measurement IDs found inside the container. Recorded for reference and for the cross-check.",
        fix="None needed."),
    "GA4 ID not in accessible properties": dict(
        why="The container sends data to a GA4 property you cannot open. It may belong to another team or client, "
            "be retired, or contain a typo.",
        fix="Ask the property owner for Viewer access, or confirm the ID is meant to be there."),
    # ------------------------------------------------------------------ live site
    "Page loads": dict(
        why="The page could not be read, so nothing else could be checked.",
        fix="Check the address, and whether the site blocks automated requests."),
    "GTM installed": dict(
        why="No Tag Manager container was found in the page HTML. It may be added by a plugin or script, or "
            "not installed.",
        fix="Check the page source and Tag Assistant. Install the container snippet if it is missing."),
    "Multiple GTM containers": dict(
        why="Several containers on one page raise the risk of duplicate tags and slower pages.",
        fix="Confirm each one is intended, and consolidate where you can."),
    "GTM noscript snippet": dict(
        why="The noscript iframe from the Tag Manager install guide was not found. Informational.",
        fix="Add it right after the opening body tag if you want to follow the install guide."),
    "GTM container in your accounts": dict(
        why="The container on the page is not in any Tag Manager account you can open, so you cannot audit or "
            "change it.",
        fix="Ask who owns the container and request access, or confirm it belongs to a third party."),
    "GTM container published": dict(
        why="Google returned an error for the container's public script, so it may not exist or may be unpublished.",
        fix="Check the container ID in the snippet and publish a version."),
    "GA4 tag present": dict(
        why="No GA4 measurement ID was found on the page or inside its containers.",
        fix="Install the Google tag or a GA4 tag in Tag Manager and test with Tag Assistant."),
    "Many GA4 IDs": dict(
        why="Several different GA4 IDs on one page may be intentional (for example roll-up properties) but often "
            "signal leftovers.",
        fix="Confirm each property is meant to receive this site's data."),
    "GA4 loaded twice": dict(
        why="The same GA4 ID in the page HTML and inside a Tag Manager container can send each page view twice.",
        fix="Keep one installation method and remove the other."),
    "GA4 ID in your properties": dict(
        why="The GA4 ID on the page belongs to no property you can open.",
        fix="Ask the owner for access, or confirm the site is meant to report elsewhere."),
    "Universal Analytics": dict(
        why="Universal Analytics no longer processes data, so a UA ID on a page collects nothing.",
        fix="Remove the UA code and use GA4.",
        source=_UA_SRC),
    "Other tracking IDs": dict(
        why="Google Ads and Meta pixel IDs found, listed for reference.",
        fix="None needed."),
    "Audit": dict(
        why="The check could not run, usually a permission problem or an API limit.",
        fix="Confirm you have access to the item and run it again."),
}


MDN = "https://developer.mozilla.org/en-US/docs/Web/"
WEBDEV = "https://web.dev/articles/"

# ---------------------------------------------------------------------- browser page audit
GUIDES.update({
    "HTTPS": dict(
        why="A page served over plain http can be read or changed in transit, and browsers mark it as not secure.",
        fix="Install a certificate, redirect http to https, and send an HSTS header.",
        source=("MDN: Strict-Transport-Security", MDN + "HTTP/Headers/Strict-Transport-Security")),
    "Mixed content": dict(
        why="An https page that loads scripts or images over http can be tampered with, and browsers may block them.",
        fix="Change every resource address to https, or to a protocol-relative path.",
        source=("MDN: Mixed content", MDN + "Security/Mixed_content")),
    "CSP violations": dict(
        why="A Content Security Policy tells the browser which scripts, connections and images are allowed. When it blocks a Tag Manager, "
            "analytics or advertising address, that tag silently loses data while the page looks fine.",
        fix="Read the violation list (directive and blocked address) and add the address to the matching directive, usually script-src for "
            "scripts and connect-src for data sends. Use a nonce for the Tag Manager snippet where possible. Test in report-only mode first.",
        source=("Google: Use Tag Manager with a Content Security Policy", "https://developers.google.com/tag-platform/security/guides/csp")),
    "CSP mode": dict(
        why="A report-only policy reports problems but blocks nothing, so it gives no protection yet.",
        fix="Review the reported violations, fix them, then switch the header to the enforcing Content-Security-Policy.",
        source=("MDN: Content Security Policy", "https://developer.mozilla.org/en-US/docs/Web/HTTP/CSP")),
    "Network failures by cause": dict(
        why="Grouping failures by cause shows whether a problem is a typo (404), a server fault (5xx), a blocked address (CSP, CORS, an extension) "
            "or a network problem (DNS, certificate, timeout), and each one is fixed in a different place.",
        fix="Fix the groups marked as warnings first: CSP and CORS blocks, server errors and anything that carries tracking."),
    "Bot protection": dict(
        why="Some sites run a service that challenges or blocks visits it thinks are automated. If it blocks the audit, the report describes the challenge page, not the "
            "real site, so missing tags or CSP findings may be wrong. The audit reports this instead of trying to get around it.",
        fix="Ask the site owner to allow the audit machine's address or user agent in the bot rules, or run the tool on your own computer with Look like my browser on, "
            "or capture the page with the Chrome extension while you are browsing normally.",
        source=("Cloudflare: Challenge pages", "https://developers.cloudflare.com/cloudflare-challenges/")),
    "Tracking requests failing": dict(
        why="An analytics, advertising or tag-manager request that does not complete means events or tags are lost for real visitors too.",
        fix="Open the Network section's failure group for the cause. Common ones are a Content Security Policy block, a wrong or retired address, "
            "an ad blocker (expected for some visitors) and a server error."),
    "GTM container started": dict(
        why="A container script can download and still not run, for example because a policy blocked it, a script error stopped it or it is waiting for consent.",
        fix="Check the console errors and Content Security Policy violations, and confirm the Tag Manager snippet is in the head and is not modified."),
    "dataLayer created before GTM": dict(
        why="If the page creates the dataLayer after the Tag Manager snippet has started, values pushed earlier can be missed by tags that fire on the first events.",
        fix="Declare window.dataLayer = window.dataLayer || [] and push the page's initial data above the Tag Manager snippet in the page head.",
        source=("Tag Manager Help: The data layer", "https://developers.google.com/tag-platform/tag-manager/datalayer")),
    "Container GA4 IDs observed": dict(
        why="A GA4 ID inside the container that never sent a hit is either on a trigger that did not fire, paused, waiting for consent or left over from an old setup.",
        fix="In Tag Manager Preview mode check that the tag fires on this page, remove tags for IDs you no longer use, and review consent settings."),
    "Console errors": dict(
        why="JavaScript errors can stop tags and features from running. Missing files (404) also show up as console errors.",
        fix="Open the page in browser developer tools, fix or remove the failing script, and replace broken file links."),
    "Failed requests": dict(
        why="Requests that fail outright (blocked, refused, timed out) mean content or tags did not load.",
        fix="Check the address, the server and any blockers such as content security rules or ad blockers."),
    "HTTP errors on resources": dict(
        why="Files returning 4xx or 5xx are missing or broken, which slows the page and can break tracking.",
        fix="Fix the file path or remove the reference."),
    "Redirect chain": dict(
        why="Each redirect before the page adds delay and can drop campaign parameters.",
        fix="Link straight to the final address and keep redirects to one hop.",
        source=("MDN: HTTP redirections", MDN + "HTTP/Redirections")),
    "Technology stack": dict(
        why="What the page is built with, found from network requests, headers, page code and browser globals. Recorded for reference.",
        fix="None needed. Use it to see what an audit must cover."),
    "Consent management": dict(
        why="A consent tool lets visitors choose before tracking runs. Without one, tracking tags load for everyone. Google Consent "
            "Mode signals alone are not a banner.",
        fix="Install a consent management platform and connect it to Tag Manager's consent settings, with legal review.",
        source=_CONSENT_SRC),
    "GTM container loads": dict(
        why="Shows how and when each Tag Manager container loaded. A container in the HTML that never loads is blocked or waiting.",
        fix="If a container never loads, check consent settings and blockers. Move the snippet as high in the head as possible.",
        source=("Google: Install Tag Manager on a web page", "https://developers.google.com/tag-platform/tag-manager/web")),
    "Multiple tag managers": dict(
        why="Two tag managers (for example GTM and Adobe Launch) on one page double the maintenance and risk of duplicate tags.",
        fix="Pick one tag manager per site and migrate the other's tags."),
    "GA4 hits observed": dict(
        why="Proves that GA4 actually sends data, and which events. A loaded GA4 tag with no hit may be waiting for consent or broken.",
        fix="Check the trigger, consent settings and measurement ID, and test in Tag Assistant."),
    "GA4 duplicate hits": dict(
        why="The same event sent twice inflates page views and conversions.",
        fix="Find the second tag (often one in the page HTML and one in Tag Manager) and remove one."),
    "GA4 properties receiving hits": dict(
        why="Several GA4 IDs on one page can be deliberate roll-ups or leftovers. Recorded for reference.",
        fix="Confirm each property should receive this site's data."),
    "Adobe Analytics hits": dict(
        why="Adobe Analytics collection seen on the page, with its report suite. Recorded for reference.",
        fix="None needed."),
    "GA4 and Adobe together": dict(
        why="Two analytics tools measuring the same page rarely agree exactly, because of different definitions and processing.",
        fix="Agree which tool is the source of truth for each metric."),
    "Meta pixel hits": dict(
        why="Meta pixel events seen on the page. Recorded for reference.",
        fix="Check that the pixel ID and events match the campaigns."),
    "Tags outside the tag manager": dict(
        why="Tags hard-coded in the page or its inline scripts sit outside tag manager governance, are easy to miss in audits and can duplicate tag manager tags.",
        fix="Move them into the tag manager, or document why they are hard-coded."),
    "Tracking before consent": dict(
        why="Analytics and advertising requests sent before the visitor chooses may breach consent rules in places that require consent. "
            "Google Consent Mode pings with everything denied are not counted here.",
        fix="Hold these tags until consent, using the tag manager's consent settings, and have legal confirm the requirements.",
        source=_CONSENT_SRC),
    "Cookies before consent": dict(
        why="Tracking cookies set before any choice are a common consent finding.",
        fix="Block the tags that set them until consent is given."),
    "Consent test": dict(
        why="Records what changed after a visible accept button was clicked. Recorded for reference.",
        fix="If no banner was found, check manually. The banner may sit in a frame or need a different click."),
    "dataLayer": dict(
        why="The dataLayer carries events and data from the page to Tag Manager. Recorded for reference.",
        fix="Check that the events you rely on, such as form submit or purchase, appear here.",
        source=("Google: The data layer", "https://developers.google.com/tag-platform/tag-manager/datalayer")),
    "Third-party requests": dict(
        why="Every outside host adds delay, risk and privacy exposure. Large numbers usually come from tags and ads.",
        fix="Remove tags nobody uses and load the rest after the page is usable."),
    "Page weight": dict(
        why="Heavy pages load slowly, especially on mobile networks.",
        fix="Compress images, split or remove large scripts, and lazy-load content below the fold.",
        source=("web.dev: Web Vitals", WEBDEV + "vitals")),
    "Large resources": dict(
        why="Single files over 1.5 MB, often images or video, dominate load time.",
        fix="Resize, convert to modern formats such as WebP or AVIF, and stream video.",
        source=("web.dev: Largest Contentful Paint", WEBDEV + "lcp")),
    "Loading speed": dict(
        why="Slow server response and slow first or largest paint hurt users and conversions. This is one lab run, not field data.",
        fix="Improve server response, preload the main image, defer non-critical scripts and use a CDN. Confirm with real-user data.",
        source=("web.dev: Largest Contentful Paint", WEBDEV + "lcp")),
    "Layout stability": dict(
        why="Content that jumps while loading frustrates users and causes mis-clicks.",
        fix="Reserve space for images, ads and embeds with width and height or aspect-ratio.",
        source=("web.dev: Cumulative Layout Shift", WEBDEV + "cls")),
    "Compression": dict(
        why="Uncompressed text files are several times larger than necessary.",
        fix="Enable Brotli or gzip on the server or CDN.",
        source=("MDN: Compression in HTTP", MDN + "HTTP/Compression")),
    "Caching": dict(
        why="Files with no cache lifetime are re-downloaded on every visit.",
        fix="Send Cache-Control with a long max-age for versioned static files.",
        source=("MDN: HTTP caching", MDN + "HTTP/Caching")),
    "HTTP protocol": dict(
        why="HTTP/2 and HTTP/3 load many files faster than HTTP/1.1. Recorded for reference.",
        fix="Enable HTTP/2 or HTTP/3 on the server or CDN if most requests use HTTP/1.1."),
    "CDN": dict(
        why="A content delivery network serves files from nearby locations. Evidence comes from response headers and file hosts.",
        fix="Consider one for static files if none is detected and visitors are spread across regions.",
        source=("MDN: CDN", "https://developer.mozilla.org/en-US/docs/Glossary/CDN")),
    "Blocking scripts": dict(
        why="Third-party scripts without async or defer stop the page from rendering until they download.",
        fix="Add async or defer, or load them through the tag manager after the page is usable.",
        source=("MDN: The script element", MDN + "HTML/Reference/Elements/script")),
    "Security headers": dict(
        why="Headers such as HSTS, Content-Security-Policy and X-Content-Type-Options reduce common attacks. Missing ones are a hardening gap.",
        fix="Add them at the server or CDN, starting with HSTS and X-Content-Type-Options, then a tested Content-Security-Policy.",
        source=("MDN: Content Security Policy", MDN + "HTTP/CSP")),
    "Cookie security": dict(
        why="Cookies without the Secure flag can be sent over unencrypted connections.",
        fix="Set Secure, and SameSite and HttpOnly where it applies, in whatever sets the cookie.",
        source=("MDN: Using HTTP cookies", MDN + "HTTP/Cookies")),
    "Third-party cookies": dict(
        why="Cookies from other domains come from embedded services such as ads and analytics. Recorded for reference.",
        fix="Review each against your privacy notice."),
})


# ---------------------------------------------------------------------- extra page checks (gga/pagechecks.py)
_DL_SRC = ("Google: The data layer", "https://developers.google.com/tag-platform/tag-manager/datalayer")
_CSP_SRC = ("MDN: Content Security Policy", MDN + "HTTP/CSP")
_H_SRC = ("MDN: Heading elements", MDN + "HTML/Reference/Elements/Heading_Elements")
GUIDES.update({
    "Consent Mode state": dict(
        why="Without a Consent Mode default, Google tags behave as if every visitor agreed to analytics and advertising storage. "
            "The hit carries no sign of a denied choice, so cookies and identifiers are set before anyone has decided. Under India's DPDP Act and "
            "similar laws that is a compliance risk for a bank or any site that handles financial data.",
        fix="Add a consent management tool and set Consent Mode defaults (denied for ad_storage, analytics_storage, ad_user_data and ad_personalization) "
            "in a Consent Initialization trigger that fires before every other tag, then update them when the visitor chooses.",
        source=_CONSENT_SRC),
    "Ads signals before consent": dict(
        why="Advertising requests that fire before a consent choice can create ad profiles for visitors who did not agree.",
        fix="Hold Google Ads, DoubleClick and remarketing tags until consent is granted, or send them in denied mode so they carry no identifiers.",
        source=_CONSENT_SRC),
    "HSTS strength": dict(
        why="A short HSTS lifetime, or one that skips subdomains, leaves a window where a browser can be tricked onto plain http.",
        fix="Send Strict-Transport-Security with max-age of at least 31536000, includeSubDomains, and preload once every subdomain is https.",
        source=("MDN: Strict-Transport-Security", MDN + "HTTP/Headers/Strict-Transport-Security")),
    "CSP strength": dict(
        why="A policy that allows 'unsafe-inline' or 'unsafe-eval' for scripts, or a wildcard, no longer stops injected script. "
            "Missing object-src, base-uri or frame-ancestors leaves other injection and clickjacking routes open.",
        fix="Move to nonces or hashes with 'strict-dynamic', drop 'unsafe-eval', add object-src 'none', base-uri 'self' and frame-ancestors, "
            "and trial the stricter policy in Content-Security-Policy-Report-Only first.",
        source=_CSP_SRC),
    "CSP versus loaded hosts": dict(
        why="Third-party hosts that load without being listed mean the policy is report-only, overridden by a wider rule, or has a gap.",
        fix="Compare the hosts with the policy, then list the ones you trust and remove the ones you do not.",
        source=_CSP_SRC),
    "CSP vendor list drift": dict(
        why="Hosts that stay in the policy after a tool is retired widen what an attacker can use, and long lists get harder to review.",
        fix="Confirm which allowed hosts are still used on other pages, and remove the rest.",
        source=_CSP_SRC),
    "Server information headers": dict(
        why="Headers that name the platform, version or internal host help an attacker pick a known weakness. The risk is low but easy to remove.",
        fix="Strip or generalise X-Powered-By, Server version strings and internal routing headers at the CDN or web server."),
    "Deprecated headers": dict(
        why="X-XSS-Protection is ignored by current browsers, and in old ones it could create new problems.",
        fix="Remove it (or set it to 0) and rely on a Content-Security-Policy.",
        source=("MDN: X-XSS-Protection", MDN + "HTTP/Headers/X-XSS-Protection")),
    "IP lookup services": dict(
        why="A call to a public IP lookup service sends every visitor's address to a third party, which needs a basis under privacy law and is rarely needed.",
        fix="Use the IP the server or CDN already sees, or remove the tag that makes the call."),
    "dataLayer page context": dict(
        why="Without page type, section, language or user status in the dataLayer, reports can only be split by URL, which breaks when URLs change.",
        fix="Push one page-level object before the Tag Manager snippet, and read its values in GTM variables.",
        source=_DL_SRC),
    "dataLayer auto-event noise": dict(
        why="All-click and link-click triggers push an event, with the clicked element, for every click. That bloats the dataLayer, slows the page, and can double count if two tags listen.",
        fix="Replace them with explicit events on the elements that matter (data attributes or pushes from code), or filter the trigger to specific selectors.",
        source=_DL_SRC),
    "dataLayer event naming": dict(
        why="GA4 event names are case-sensitive, so 'Select Card' and 'select_card' report separately.",
        fix="Agree one convention (snake_case is Google's) and rename the outliers in the code that pushes them.",
        source=_DL_SRC),
    "dataLayer personal data": dict(
        why="Personal values in analytics data break Google's terms and privacy law, and are hard to remove once collected.",
        fix="Stop pushing the value, hash it only if the use is allowed, and ask Google to delete the affected data.",
        source=("Analytics Help: Best practices to avoid sending PII", GA + "6366373")),
    "Title tag": dict(
        why="Long titles are cut off in search results, and a repeated brand wastes the limited space.",
        fix="Keep titles near 60 characters, with the page topic first and the brand once at the end.",
        source=("MDN: The title element", MDN + "HTML/Reference/Elements/title")),
    "Meta description": dict(
        why="Search engines show it under the title, and a missing or overlong one is replaced by arbitrary page text.",
        fix="Write a unique summary of about 150 characters for each page.",
        source=("MDN: The meta element", MDN + "HTML/Reference/Elements/meta/name")),
    "Canonical link": dict(
        why="Without a canonical tag, address variants (tracking parameters, http and https) can split ranking across copies.",
        fix='Add <link rel="canonical"> pointing to the preferred address of each page.'),
    "Open Graph tags": dict(
        why="Social and messaging apps build link previews from these tags. Missing ones give plain or wrong previews.",
        fix="Add og:title, og:description, og:image and og:url.",
        source=("The Open Graph protocol", "https://ogp.me/")),
    "Structured data": dict(
        why="Valid JSON-LD helps search engines show rich results. Invalid blocks are ignored.",
        fix="Validate the markup and fix JSON syntax errors.",
        source=("Google: Intro to structured data", "https://developers.google.com/search/docs/appearance/structured-data/intro-structured-data")),
    "Heading structure": dict(
        why="Exactly one H1 gives search engines and screen readers a clear page topic.",
        fix="Use one H1 for the page title and H2 to H6 in order below it.",
        source=_H_SRC),
    "Heading order": dict(
        why="Skipped levels or a heavy imbalance between H2 and H3 makes the outline hard to follow for screen-reader users.",
        fix="Do not skip levels, and choose headings by structure rather than by size.",
        source=_H_SRC),
    "Pinch-zoom allowed": dict(
        why="Blocking zoom stops low-vision visitors from enlarging text and fails WCAG success criterion 1.4.4.",
        fix="Remove user-scalable=no and maximum-scale from the viewport meta tag.",
        source=("WCAG 2.2: Resize Text", "https://www.w3.org/WAI/WCAG22/Understanding/resize-text.html")),
    "Page language": dict(
        why="Screen readers and translation tools use the lang attribute to pick pronunciation and language.",
        fix='Set lang on the html element, such as lang="en".',
        source=("MDN: lang attribute", MDN + "HTML/Reference/Global_attributes/lang")),
    "Image alt text": dict(
        why="Images with no alt attribute are read out as file names, or skipped, by screen readers.",
        fix='Add a short description, or alt="" for purely decorative images.',
        source=("W3C: Images tutorial", "https://www.w3.org/WAI/tutorials/images/")),
    "Image dimensions": dict(
        why="Images without width and height let the page jump while they load, which hurts layout stability (CLS).",
        fix="Add width and height attributes (or CSS aspect-ratio) matching each image.",
        source=("web.dev: Optimize CLS", WEBDEV + "optimize-cls")),
    "Unlabelled links and buttons": dict(
        why="Icon-only links and buttons with no text or aria-label are announced as just 'link' or 'button', so keyboard and screen-reader users cannot tell what they do.",
        fix="Add visible text, or an aria-label or title that names the action.",
        source=("WCAG 2.2: Link Purpose", "https://www.w3.org/WAI/WCAG22/Understanding/link-purpose-in-context.html")),
    "DOM size": dict(
        why="Very large pages cost more memory and slow style and layout work, especially on mid-range phones.",
        fix="Load below-the-fold sections on demand and remove hidden duplicate markup such as separate desktop and mobile menus.",
        source=("Chrome: Avoid an excessive DOM size", "https://developer.chrome.com/docs/lighthouse/performance/dom-size")),
    "Autoplay media": dict(
        why="Several autoplay videos and large GIFs use bandwidth before the visitor acts, and moving content that cannot be paused fails WCAG 2.2.2.",
        fix="Load video on demand, compress or replace GIFs with video, and give moving content a pause control.",
        source=("WCAG 2.2: Pause, Stop, Hide", "https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html")),
    "Extra page checks": dict(
        why="One group of the extra page checks could not run on this capture.",
        fix="Run the page audit again, and report the message if it repeats."),
})


# ---------------------------------------------------------------------- exported container checks (gga/gtmexport.py)
GUIDES.update({
    "Consent initialization": dict(
        why="Consent Mode defaults must be set before any other tag runs. Only a tag on the Consent Initialization trigger is guaranteed to run first.",
        fix="Put your consent tool's default-settings tag (or a Consent Mode template tag) on the Consent Initialization - All Pages trigger.",
        source=_CONSENT_SRC),
    "Unfiltered click triggers": dict(
        why="A click trigger with no condition fires on every click on the page. Each one pushes an event with the clicked element, which bloats the dataLayer and can send unwanted hits.",
        fix="Add a condition (Click Classes, Click ID, or a CSS selector), or use a custom event pushed by the page for the elements you care about."),
    "Duplicate GA4 configuration": dict(
        why="Two active Google tags for the same measurement ID can send every page view twice, doubling traffic numbers.",
        fix="Keep one Google tag per measurement ID, firing once per page, and pause or delete the extra.",
        source=_SETUP_SRC),
    "Multiple GA4 properties": dict(
        why="Sending to several measurement IDs is valid (for example a roll-up property), but it is easy to do by accident.",
        fix="Confirm each measurement ID is intended and owned."),
    "Risky Custom HTML": dict(
        why="Custom HTML runs with full access to the page. document.write, eval, insecure scripts and reads of form fields can break the page, leak data or open a security hole.",
        fix="Replace them with a vetted tag template, load scripts over https from a known host, and never read password, card or ID fields."),
    "Custom JavaScript variables": dict(
        why="Custom JavaScript variables run on every evaluation and are hard to audit. Recorded for reference.",
        fix="Prefer built-in or template variables where one exists, and keep the code short and tested."),
    "Ad tags without consent checks": dict(
        why="Advertising and marketing tags with no consent settings may fire for visitors who refused marketing cookies.",
        fix="Open each tag's Advanced settings > Consent settings and require ad_storage (and ad_user_data and ad_personalization where used).",
        source=_CONSENT_SRC),
    "GA4 event naming in tags": dict(
        why="GA4 event names are case-sensitive, so mixed styles split reports.",
        fix="Rename event tags to one convention (snake_case) and update reports that used the old names.",
        source=("Analytics Help: Event naming rules", GA + "13316687")),
    "Container organisation": dict(
        why="A large container with no folders or naming convention is slow to review and easy to break.",
        fix="Group tags, triggers and variables into folders and adopt one naming pattern, such as 'GA4 - event - name'."),
})


def guide(check):
    """Returns dict(why, fix, source=(title, url) or None) for a check name, or None."""
    g = GUIDES.get(check)
    if not g:
        return None
    return dict(check=check, why=g["why"], fix=g["fix"], source=g.get("source"))


def for_findings(findings, statuses=("FAIL", "WARN", "ERROR")):
    """Guides for the checks that actually have problems in these findings, with their counts, worst first."""
    counts = {}
    for r in findings:
        if r["status"] in statuses:
            c = counts.setdefault(r["check"], dict(FAIL=0, WARN=0, ERROR=0))
            c[r["status"]] += 1
    out = []
    for check, c in counts.items():
        g = guide(check)
        if g:
            out.append(dict(g, **c))
    out.sort(key=lambda g: (-(g["FAIL"] * 1000 + g["ERROR"] * 100 + g["WARN"]), g["check"]))
    return out


GUIDES.update({
    "page_view in export": dict(
        why="page_view is the event behind page and session reports. Without it a web stream looks empty even if other events arrive.",
        fix="Check that the Google tag or GA4 configuration tag fires on every page and that no consent or trigger rule stops it.",
        source=("Analytics Help: Automatically collected events", GA + "9234069")),
    "Non-production hostnames": dict(
        why="Test and staging sites that send data into the live property mix fake visits and events with real ones and distort every report.",
        fix="Remove or change the measurement ID on those sites, or add a hostname condition so the tag fires only on production. Then create a data filter for the leftovers.",
        source=("Analytics Help: Data filters", GA + "10108813")),
    "Hostnames in export": dict(
        why="Knowing which hostnames send data shows whether other sites, subdomains or tests share one property, and whether paths are split across www and non-www.",
        fix="Agree which hostnames belong in the property. Add a hostname filter in reports, and send the others to their own property or block them."),
    "Streams in export": dict(
        why="Without a stream column, web and app data cannot be told apart.",
        fix="Add the Stream name dimension to the export."),
    "Event naming in export": dict(
        why="GA4 event names are case-sensitive, so 'Select Card' and 'select_card' count separately and break funnels.",
        fix="Choose snake_case, rename the outliers in the code or the tag, and merge old names with event modification rules where needed.",
        source=("Analytics Help: Event naming rules", GA + "13316687")),
    "Reserved event names": dict(
        why="Names with reserved prefixes, or longer than 40 characters, are rejected or truncated by GA4.",
        fix="Rename them without ga_, google_ or firebase_ and keep each name under 40 characters.",
        source=("Analytics Help: Event naming rules", GA + "13316687")),
    "Event volume limits": dict(
        why="A property accepts 500 distinct event names. Events beyond that are not collected.",
        fix="Stop sending one event per page or per button. Use a few events with parameters instead.",
        source=_LIMITS_SRC),
    "Key events in export": dict(
        why="If none of the usual conversion events appear, the property may not be measuring the business goal.",
        fix="List the business goals and make sure an event exists for each, then mark it as a key event.",
        source=_KEY_SRC),
    "App stream events": dict(
        why="An app stream without screen_view events cannot report which screens people use.",
        fix="Check that the Firebase SDK is initialised and that automatic screen tracking is not switched off.",
        source=("Firebase: Track screen views", "https://firebase.google.com/docs/analytics/screenviews")),
    "Firebase Analytics SDK": dict(
        why="The Firebase library sends app data to GA4. Without it the app is invisible to GA4.",
        fix="Add the Firebase Analytics SDK, set up the app stream and confirm events in DebugView.",
        source=("Firebase: Get started with Analytics", "https://firebase.google.com/docs/analytics/get-started")),
    "Google app ID in app": dict(
        why="The Firebase app ID ties the app to its GA4 app stream. Without it no data can reach the property.",
        fix="Add google-services.json from the Firebase console to the app and rebuild.",
        source=("Firebase: Add Firebase to your Android project", "https://firebase.google.com/docs/android/setup")),
    "Analytics SDKs bundled": dict(
        why="Every extra analytics, attribution or ad SDK collects data, adds size and adds privacy duties.",
        fix="List each SDK with its purpose and owner, and remove those nobody uses."),
    "Advertising ID permission": dict(
        why="From Android 13 apps need the AD_ID permission to read the advertising ID. Without it ad and attribution SDKs get zeros. If it is declared, Google Play needs it in the data safety form.",
        fix="Declare the permission if you use advertising or attribution, and describe it in the Play Console data safety form.",
        source=("Google Play: Advertising ID", "https://support.google.com/googleplay/android-developer/answer/6048248")),
    "Sensitive permissions": dict(
        why="Permissions such as SMS, contacts, precise location and phone state expose personal data and are checked closely by Google Play and by regulators.",
        fix="Remove the ones the app does not need and ask for the rest only at the moment of use.",
        source=("Android: Permissions on Android", "https://developer.android.com/guide/topics/permissions/overview")),
    "App consent library": dict(
        why="Analytics SDKs that start before the person has chosen can break consent rules. A consent library lets the app wait for the choice.",
        fix="Add a consent tool such as Google UMP, set Firebase consent defaults to denied, and update them when the person chooses.",
        source=("Firebase: Consent mode for apps", "https://firebase.google.com/docs/analytics/configure-data-collection")),
    "Network security config": dict(
        why="Without a network security configuration the app may allow plain http traffic on older Android versions.",
        fix="Add a network security config that blocks clear-text traffic."),
})


GUIDES.update({
    "Test addresses in app": dict(
        why="Links to test or development servers left in a release build can send real users, or their data, to systems that are not secured or monitored.",
        fix="Remove test hosts from the manifest and the app configuration in release builds, and use build variants to keep them apart."),
    "App debuggable": dict(
        why="A debuggable app lets anyone attach a debugger and read its data and memory.",
        fix="Build the release with debuggable off and check the release manifest before upload.",
        source=("Android: Debug your app", "https://developer.android.com/studio/debug")),
    "Clear-text traffic": dict(
        why="Allowing plain http lets anyone on the network read or change what the app sends.",
        fix="Remove usesCleartextTraffic or set it to false, and use https for every server.",
        source=("Android: Network security configuration", "https://developer.android.com/privacy-and-security/security-config")),
    "App backup": dict(
        why="With backup on, app data can be copied off the phone.",
        fix="Set allowBackup to false, or exclude sensitive files with backup rules."),
    "Target SDK": dict(
        why="Old target levels miss recent privacy and security protections and are not accepted by Google Play for new or updated apps.",
        fix="Raise targetSdkVersion to the level Google Play currently requires and test.",
        source=("Google Play: Target API level requirements", "https://support.google.com/googleplay/android-developer/answer/11926878")),
    "Exported components": dict(
        why="Screens, services and receivers that are exported without a permission can be started by any other app on the phone.",
        fix="Set exported to false unless another app must reach it, and protect the rest with a permission.",
        source=("Android: App components exported", "https://developer.android.com/privacy-and-security/risks/android-exported")),
    "Deep links": dict(
        why="Deep links open the app from outside. Unchecked values in them can be abused.",
        fix="Validate every value that arrives through a link and prefer verified https app links."),
    "Event name families": dict(
        why="When a value such as a card name goes into the event name, each value becomes a new event. That fills the 500 event limit and makes reports hard to use.",
        fix="Send one event with a parameter, for example select_card with card_name, and register the parameter as a custom dimension.",
        source=_LIMITS_SRC),
    "Runaway events": dict(
        why="An event that fires dozens of times per person usually means a loop, a timer or a trigger on every scroll or click. It inflates counts and can hit quota limits.",
        fix="Find the tag or code that sends it, add a once-per-page condition or a throttle, and remove the extra triggers."),
    "Personal data in event names": dict(
        why="E-mail addresses or long numbers in event names are personal data in analytics. They break platform terms and cannot be edited out of GA4 afterwards.",
        fix="Stop the code that builds the name, move any needed value to a non-personal parameter, and ask GA4 to delete the affected data if required.",
        source=("Analytics Help: Best practices to avoid sending PII", GA + "6366369")),
})
