import io
import json
import struct
import zipfile

import pytest

from gga import consultant, evidence

SITEMAP = "<urlset>" + "".join(f"<url><loc>https://x.com/blog/post-{i}</loc></url>" for i in range(40)) + \
    "<url><loc>https://x.com/</loc></url><url><loc>https://x.com/loans/home-loan</loc></url><url><loc>https://x.com/loans/car-loan</loc></url>" \
    "<url><loc>https://x.com/about</loc></url><url><loc>https://x.com/product/123</loc></url><url><loc>https://other.com/z</loc></url></urlset>"


def fake_fetch(table):
    return lambda u: (200, u, table[u], "") if u in table else (404, u, "", "")


def test_sitemap_templates_and_modes():
    got = evidence.load_sitemap("https://x.com", fetch=fake_fetch({"https://x.com/robots.txt": "Sitemap: https://x.com/s.xml", "https://x.com/s.xml": SITEMAP}))
    assert got["source"] == "https://x.com/s.xml" and len(got["urls"]) == 45 and any("other hosts" in n for n in got["notes"])
    top, note = evidence.pick_pages(got["urls"], "templates", 4)
    assert top[0] == "https://x.com/" and len(top) == 4 and "templates" in note
    allp, note2 = evidence.pick_pages(got["urls"] * 2, "all", 30)
    assert len(allp) == evidence.ALL_CAP and note2


def test_sitemap_index_children():
    idx = "<sitemapindex><sitemap><loc>https://x.com/a.xml</loc></sitemap></sitemapindex>"
    got = evidence.load_sitemap("https://x.com/sitemap.xml", fetch=fake_fetch({"https://x.com/sitemap.xml": idx, "https://x.com/a.xml": SITEMAP}))
    assert len(got["urls"]) == 45


CSV = """# GA4 export
# Hostname, Stream name, Event name, Event count
Hostname,Stream name,Event name,Event count
www.x.com,Web,page_view,"1,000"
staging.x.com,Web,page_view,50
x.com,Web,Select Card,10
www.x.com,Android app,first_open,5
"""


def test_events_csv_findings():
    r = evidence.analyze_events_csv(CSV.encode())
    checks = {f["check"]: f for f in r["findings"]}
    assert checks["Non-production hostnames"]["status"] == "WARN" and "staging.x.com" in checks["Non-production hostnames"]["detail"]
    assert checks["Event naming in export"]["status"] == "WARN"
    assert checks["App stream events"]["status"] == "WARN"
    assert any(h[0] == "www.x.com" for h in r["hosts"])
    with pytest.raises(ValueError):
        evidence.analyze_events_csv(b"a,b\n1,2\n")


def axml(strings):
    pool = b"".join(struct.pack("<H", len(s)) + s.encode("utf-16le") + b"\x00\x00" for s in strings)
    offs, o = [], 0
    for s in strings:
        offs.append(o)
        o += 2 + len(s) * 2 + 2
    start = 28 + 4 * len(strings)
    chunk = struct.pack("<HHIIIIII", 1, 28, start + len(pool), len(strings), 0, 0, start, 0) + struct.pack(f"<{len(strings)}I", *offs) + pool
    return struct.pack("<HHI", 3, 8, 8 + len(chunk)) + chunk


def make_apk(sdk=b"com/google/firebase/analytics", perms=("android.permission.READ_SMS", "android.permission.INTERNET")):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("AndroidManifest.xml", axml(["com.acme.bank", *perms]))
        z.writestr("classes.dex", b"xx" + sdk + b"/Foo;" + b"com/appsflyer/AppsFlyerLib")
        z.writestr("resources.arsc", b"1:123456789012:android:0123456789abcdef0123")
    return b.getvalue()


def test_apk_static_review():
    r = evidence.analyze_apk(make_apk(), "a.apk")
    c = {f["check"]: f for f in r["findings"]}
    assert r["facts"]["package"] == "com.acme.bank" and "Firebase Analytics (GA4)" in r["facts"]["sdks"]
    assert c["Firebase Analytics SDK"]["status"] == "PASS" and c["Google app ID in app"]["status"] == "PASS"
    assert "READ_SMS" in c["Sensitive permissions"]["detail"]
    assert c["Advertising ID permission"]["status"] == "WARN"
    assert c["App consent library"]["status"] == "WARN"
    with pytest.raises(ValueError):
        evidence.analyze_apk(b"not a zip")


def test_gtm_export_adapter_and_report_sections():
    data = json.dumps({"containerVersion": {"container": {"publicId": "GTM-AAA", "name": "Site"}, "tag": [{"name": "GA4", "type": "googtag", "parameter": []}], "trigger": [], "variable": []}})
    f, cont = evidence.export_container(data, "site.json")
    assert cont["id"] == "GTM-AAA" and cont["source"].startswith("exported file") and cont["counts"]["tags"] == 1
    apk = evidence.analyze_apk(make_apk())
    ev = evidence.analyze_events_csv(CSV.encode())
    doc = consultant.build(f + apk["findings"] + ev["findings"], dict(url="https://x.com"), None, None, {"GTM-AAA": cont},
                           extra=dict(events=ev, apk=apk["facts"], sitemap=dict(source="s.xml", templates=[dict(template="/", count=1, url="https://x.com/")], mode="templates", total=45, audited=["https://x.com/"])))
    md = consultant.to_markdown(doc)
    assert "GA4 data profile" in md and "Android app audit" in md and "Sitemap and page coverage" in md


def test_gzip_sitemap_and_uploaded_seed():
    import gzip
    plain = evidence.load_sitemap("https://x.com", fetch=fake_fetch({}), seed=gzip.compress(SITEMAP.encode()))
    assert len(plain["urls"]) == 45
    assert evidence.decode_sitemap(gzip.compress(b"<loc>a</loc>")) == "<loc>a</loc>"
    top, note = evidence.pick_pages(plain["urls"], "all", 100)
    assert len(top) == 45 and "All 45" in note


def test_apk_obfuscated_classes_still_detected_by_other_signals():
    b = io.BytesIO()
    renamed = b"".join(b"La/b/c%d;" % i for i in range(400))
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("AndroidManifest.xml", axml(["com.acme.bank", "com.google.firebase.provider.FirebaseInitProvider", "android.permission.INTERNET"]))
        z.writestr("classes.dex", renamed + b"https://app-measurement.com/a")
        z.writestr("META-INF/appsflyer-1.0.version", b"1")
    r = evidence.analyze_apk(b.getvalue(), "o.apk")
    c = {f["check"]: f for f in r["findings"]}
    assert c["Firebase Analytics SDK"]["status"] == "PASS" and "manifest" in c["Firebase Analytics SDK"]["detail"]
    assert "AppsFlyer" in r["facts"]["sdks"] and r["facts"]["obfuscated"] > 0.5
    assert "obfuscated" in c["App package"]["detail"]


def test_xapk_bundle_reads_inner_apk():
    inner = make_apk()
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("com.acme.apk", inner)
        z.writestr("manifest.json", "{}")
    r = evidence.analyze_apk(b.getvalue(), "a.xapk")
    assert r["facts"]["package"] == "com.acme.bank"


def test_events_csv_formats_and_deep_checks():
    semi = "Event name;Hostname;Event count\r\npage_view;a.com;100\r\nclick_alice@mail.com;a.com;3\r\n".encode("utf-16")
    r = evidence.analyze_events_csv(semi, "s.csv")
    c = {f["check"]: f for f in r["findings"]}
    assert c["Personal data in event names"]["status"] == "FAIL"
    big = "Event name,Event count\n" + "\n".join(f"cc_card_{i},5" for i in range(120)) + "\npage_view,50\n"
    r2 = evidence.analyze_events_csv(big.encode(), "b.csv")
    assert any(f["check"] == "Event name families" and f["status"] == "WARN" for f in r2["findings"])
    with pytest.raises(ValueError):
        evidence.analyze_events_csv(b"Event name,Event count\n", "e.csv")


def test_manifest_walker_reads_package_and_flags():
    d = axml(["com.acme.bank", "android.permission.INTERNET"])
    m = evidence.parse_manifest(d)
    assert m["strings"][0] == "com.acme.bank"


def test_signin_cookie_roundtrip(monkeypatch):
    from google.oauth2.credentials import Credentials

    from gga import auth
    c = Credentials(token="a", refresh_token="r" * 20, client_id="id.apps.googleusercontent.com", client_secret="s" * 12)
    tok = auth.pack_session(c)
    assert tok and "r" * 20 not in tok
    assert auth.pack_session(Credentials(token="a")) == ""
    assert auth.restore_session("garbage") is None and auth.restore_session("") is None


def test_autopilot_picks_one_page_per_funnel_step_and_skips_dangerous_links():
    from gga import evidence
    html = """<a href="/products/x">p</a><a class="n" href="/cart">c</a><a href="/logout">o</a><a href="https://other.com/checkout">x</a>
    <a href="/brochure.pdf">b</a><a href="/">home</a><a href="/contact?utm=1&amp;b=2">lead</a><a href="https://www.shop.com/pricing">pr</a>"""
    links = evidence.site_links(html, "https://www.shop.com/")
    assert "https://www.shop.com/logout" not in links and not any("other.com" in u or u.endswith(".pdf") for u in links)
    assert "https://www.shop.com/contact?utm=1&b=2" in links
    urls, note = evidence.autopilot_pages("https://www.shop.com/", html, limit=3, sitemap=lambda u: dict(urls=["https://www.shop.com/search", "https://www.shop.com/logout"]))
    assert len(urls) == 3 and not any("logout" in u or u.rstrip("/").endswith("shop.com") for u in urls)
    assert "one per funnel stage" in note


def test_search_and_cart_stages_need_a_whole_word():
    from gga import evidence
    assert evidence.stages_of("https://a.com/search?q=x") == ["Search"] and "Cart" in evidence.stages_of("https://a.com/shopping-cart")
    assert evidence.stages_of("https://a.com/ai-search-grader") == [] and "Cart" not in evidence.stages_of("https://a.com/partners/carta")
