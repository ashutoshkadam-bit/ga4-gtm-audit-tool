import json

import pytest

from gga import gtmexport, knowledge


def p(**kv):
    return [dict(type="template", key=k, value=v) for k, v in kv.items()]


def export(tags=(), triggers=(), variables=(), **extra):
    return {"exportFormatVersion": 2, "containerVersion": dict(
        container={"name": "Site", "publicId": "GTM-TEST123"}, containerVersionId="7", name="v7",
        tag=list(tags), trigger=list(triggers), variable=list(variables), **extra)}


TRIGGERS = [
    dict(triggerId="1", name="All Clicks", type="CLICK"),
    dict(triggerId="2", name="Nav Clicks", type="LINK_CLICK", filter=[{"type": "CONTAINS"}]),
    dict(triggerId="3", name="Consent Init", type="CONSENT_INIT"),
    dict(triggerId="4", name="All Pages", type="PAGEVIEW"),
]
TAGS = [
    dict(tagId="1", name="Google tag A", type="googtag", parameter=p(tagId="G-AAAAAAAAAA"), firingTriggerId=["4"]),
    dict(tagId="2", name="Google tag B", type="googtag", parameter=p(tagId="G-AAAAAAAAAA"), firingTriggerId=["4"]),
    dict(tagId="3", name="GA4 - Select Card", type="gaawe", parameter=p(eventName="Select Card", measurementIdOverride="G-AAAAAAAAAA"), firingTriggerId=["1"]),
    dict(tagId="4", name="Meta pixel", type="html", parameter=p(html="<script>fbq('init','1');document.write('x')</script>"), firingTriggerId=["2"]),
    dict(tagId="5", name="Ads conv", type="awct", parameter=[], firingTriggerId=["2"]),
]


def by_check(findings):
    out = {}
    for f in findings:
        out.setdefault(f["check"], f)
    return out


def test_problem_container_is_flagged():
    fnd, inv = gtmexport.audit(export(TAGS, TRIGGERS, [dict(variableId="1", name="js", type="jsm")]), account="site.json")
    f = by_check(fnd)
    assert f["Consent initialization"]["status"] == "WARN"
    assert f["Unfiltered click triggers"]["status"] == "WARN" and "All Clicks" in f["Unfiltered click triggers"]["detail"]
    assert f["Duplicate GA4 configuration"]["status"] == "WARN" and "G-AAAAAAAAAA" in f["Duplicate GA4 configuration"]["detail"]
    assert f["Risky Custom HTML"]["status"] == "WARN" and "document.write" in f["Risky Custom HTML"]["detail"]
    assert f["Ad tags without consent checks"]["status"] == "WARN" and "Meta pixel" in f["Ad tags without consent checks"]["detail"]
    assert f["GA4 event naming in tags"]["status"] == "WARN" and "Select Card" in f["GA4 event naming in tags"]["detail"]
    assert f["Custom JavaScript variables"]["status"] == "INFO"
    assert all(x["scope"] == "GTM" and x["entity_id"] == "GTM-TEST123" and x["account"] == "site.json" for x in fnd)
    assert inv["entity_id"] == "GTM-TEST123" and "G-AAAAAAAAAA" in inv["ids"]


def test_shared_hygiene_checks_still_run_on_an_export():
    f = by_check(gtmexport.audit(export(TAGS, TRIGGERS))[0])
    assert f["Published version"]["status"] == "PASS" and "5 tags" in f["Published version"]["detail"]
    assert "Unused triggers" in f and "Paused tags" in f


def test_clean_container_passes_the_new_checks():
    tags = [dict(tagId="1", name="Consent defaults", type="cvt_consent", parameter=[], firingTriggerId=["3"]),
            dict(tagId="2", name="Google tag", type="googtag", parameter=p(tagId="G-BBBBBBBBBB"), firingTriggerId=["4"]),
            dict(tagId="3", name="GA4 - select_card", type="gaawe", parameter=p(eventName="select_card"), firingTriggerId=["2"]),
            dict(tagId="4", name="Ads", type="awct", parameter=[], firingTriggerId=["2"], consentSettings={"consentStatus": "needed"})]
    f = by_check(gtmexport.audit(export(tags, TRIGGERS[1:]))[0])
    for c in ("Consent initialization", "Unfiltered click triggers", "Duplicate GA4 configuration", "Risky Custom HTML",
              "Ad tags without consent checks", "GA4 event naming in tags"):
        assert f[c]["status"] == "PASS", c


def test_accepts_json_text_bare_version_and_utf8_bom_free_input():
    text = json.dumps(export(TAGS, TRIGGERS))
    assert gtmexport.audit(text)[1]["entity_id"] == "GTM-TEST123"
    bare = export(TAGS, TRIGGERS)["containerVersion"]
    assert gtmexport.audit(bare)[0]


@pytest.mark.parametrize("bad", ["not json", "[]", {"hello": 1}, 42])
def test_non_exports_raise_a_clear_error(bad):
    with pytest.raises(gtmexport.ExportError):
        gtmexport.audit(bad)


def test_every_export_check_has_a_guide():
    fnd, _ = gtmexport.audit(export(TAGS, TRIGGERS, [dict(variableId="1", name="js", type="jsm")]))
    for x in fnd:
        assert knowledge.guide(x["check"]) or x["check"] in {"Published version", "Tags present", "GA4 IDs referenced"}, x["check"]
