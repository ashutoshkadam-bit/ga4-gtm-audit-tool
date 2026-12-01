from gga import consultant


def F(check, status, detail="x", scope="PAGE"):
    return dict(scope=scope, account="a.com", entity="a.com", entity_id="a.com", check=check, status=status, detail=detail)


FIND = [F("GTM container loads", "FAIL", "gtm.js blocked"), F("Mixed content", "FAIL", "http://a/x.js"), F("Caching", "WARN", "no cache"),
        F("Tracking before consent", "FAIL", "GA4 fired"), F("HTTPS", "PASS")]
CAP = dict(status=200, requests=[dict(url="https://www.google-analytics.com/g/collect?em=bob%40mail.com", host="www.google-analytics.com", third_party=True)])
CONT = {"GTM-1": dict(id="GTM-1", source="live", version="3", name="n", tags=[dict(label="GA4 event", paused=False)], counts={}, ids={"ga4": ["G-1"]}, events=["purchase"], notes=[])}


def test_sections_and_register():
    doc = consultant.build(FIND, dict(url="https://a.com"), CAP, None, CONT)
    md = consultant.to_markdown(doc)
    for h in ["1. Executive summary", "Direct answers", "Scorecard", "Issue register", "2. Scope, method and limits", "3. Measurement architecture",
              "How events are recorded", "How to read severity", "8. Fix plan and roadmap", "9. Legal and consent track", "Appendix D", "Done when"]:
        assert h in md
    assert "**Evidence**" in md and "**Why it matters.**" in md and "**Fix.**" in md and "Owner:" in md
    ids = {i["check"]: i for i in doc["issues"]}
    assert ids["Mixed content"]["sev"] == "P0" and ids["GTM container loads"]["sev"] == "P1" and ids["Caching"]["sev"] == "P2"
    assert ids["Tracking before consent"]["legal"]
    assert ids["Personal data in tracking URLs"]["sev"] == "P0"


def test_html_escapes_and_prints():
    doc = consultant.build([F("Caching", "WARN", "<script>alert(1)</script>")], {}, None, None, None)
    h = consultant.to_html(doc).decode()
    assert "<script>alert" not in h and "&lt;script&gt;" in h and "@media print" in h


def test_pdf_and_cards():
    doc = consultant.build(FIND, dict(url="https://a.com"), CAP, None, CONT)
    pdf = consultant.to_pdf(doc)
    assert pdf[:5] == b"%PDF-" and len(pdf) > 3000
    h = consultant.to_html(doc).decode()
    assert 'class="card"' in h and 'class="kpis"' in h and 'id="contents"' in h and "Done when" in h


def test_pptx_deck_has_brand_logo_and_structure():
    import io

    from pptx import Presentation

    from gga import deck
    doc = consultant.build(FIND, dict(url="https://a.com"), CAP, None, CONT)
    prs = Presentation(io.BytesIO(deck.to_pptx(doc)))
    texts = [sh.text_frame.text for sl in prs.slides for sh in sl.shapes if sh.has_text_frame]
    assert len(prs.slides) >= 8
    assert any("Prepared by Havas CSA" in t for t in texts)
    assert any(sh.shape_type == 13 for sh in prs.slides[0].shapes)  # logo picture on the title slide
    assert any("Mixed content" in t for t in texts) and any("Done when" in t.title() or "DONE WHEN" in t for t in texts)


def test_container_view_tolerates_missing_keys():
    from gga import workflow
    assert workflow.container_children(dict(source="exported file x", tags=[]))


def test_complete_report_has_part_two_and_exports():
    from gga import deck, workflow
    F = [dict(scope="page", account="", entity="x.com", entity_id="", check="Consent Mode", status="PASS", detail="ok", severity="")]
    root = workflow.node("Page", "PASS", "root", children=[workflow.node("Tag", "WARN", "child", table=workflow.table(["a"], [["1"]]))])
    cap = dict(requests=[dict(url="https://a.com/x", host="a.com", status=500)], console=[dict(type="error", text="boom")], cookies=[dict(name="c", domain="x.com")],
               datalayer=[dict(v=dict(event="view"), t=1)], doc_headers={"server": "nginx"}, status=200, final_url="https://x.com")
    doc = consultant.build(F, dict(url="https://x.com"), cap, None, {}, dict(complete=True, pages=[dict(url="https://x.com", cap=cap, an=None, root=root)]))
    md = consultant.to_markdown(doc)
    for h in ("Part II", "Appendix E", "Appendix F", "Appendix G", "Consent Mode", "boom", "a.com"):
        assert h in md
    assert consultant.to_pdf(doc)[:4] == b"%PDF" and consultant.to_html(doc) and deck.to_pptx(doc)


def test_full_data_workbook_and_part_two_slides():
    import io

    from openpyxl import load_workbook

    from gga import fulldata, workflow
    cap = dict(requests=[dict(url="https://a.com/x", host="a.com", status=200)], console=[dict(type="error", text="boom")], cookies=[], datalayer=[dict(v={"event": "v"}, t=1)])
    root = workflow.node("Page", "PASS", "s", children=[workflow.node("Child", "WARN", "c")])
    data = fulldata.to_xlsx([dict(scope="page", check="C", status="PASS", detail="d")], [dict(url="u", cap=cap)], {}, [("u", root)])
    names = load_workbook(io.BytesIO(data)).sheetnames
    assert "All checks" in names and "Requests" in names and "Outline 1" in names and "dataLayer" in names
    assert fulldata.to_xlsx([], None, None, None)
