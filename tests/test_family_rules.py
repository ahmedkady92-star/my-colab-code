"""Part-family rules used by the Cars245 safety gate (no network, no Google APIs)."""
from tools.cars245_result_gate import EXPECTED_FAMILY_RULES, expected_family, item_family


def test_specific_names_win_over_generic_ones():
    assert expected_family("بيض مقص A7 شمال") == "ball-joint"
    assert expected_family("جلبة مقص A4") == "bushing"
    assert expected_family("مساعد شنطة A4") == "gas-spring"
    assert expected_family("حساس تيل خلفي") == "brake-wear-sensor"
    assert expected_family("حساس شكمان A4 JP") == "lambda-sensor"
    assert expected_family("تيش ميزان 3008") == "stabilizer-link"
    assert expected_family("جوان وش سلندر A5") == "head-gasket"
    assert expected_family("غطاء قربة مرسيدس") == "coolant-tank-cap"


def test_crm_spelling_variants():
    assert expected_family("طلمبة مياة 2.0") == "water-pump"
    assert expected_family("طلمبة مياه") == "water-pump"
    assert expected_family("ترموستات نحلة") == "thermostat"
    assert expected_family("ثرموستات") == "thermostat"
    assert expected_family("طنبور امامي ابيزا FR") == "brake-disc"
    assert expected_family("طنابير") == "brake-disc"


def test_short_words_do_not_match_inside_other_words():
    assert expected_family("تيل سيراميك امامي") == "brake-pad"
    assert expected_family("سير دينامو A5") == "belt"


def test_existing_families_unchanged():
    assert expected_family("تيل امامي") == "brake-pad"
    assert expected_family("مساعد امامي باسات") == "shock-absorber"
    assert expected_family("فلتر زيت") == "oil-filter"
    assert expected_family("مقص امامي") == "control-arm"
    assert expected_family("") == ""


def test_cars245_product_types_map_to_the_same_families():
    assert item_family({"product_type": "Ball Joint"}) == "ball-joint"
    assert item_family({"product_type": "Lambda Sensor"}) == "lambda-sensor"
    assert item_family({"product_type": "Radiator Fan"}) == "radiator-fan"
    assert item_family({"product_type": "Radiator, engine cooling"}) == "radiator"
    assert item_family({"product_type": "Gasket, cylinder head"}) == "head-gasket"
    assert item_family({"product_type": "Brake Pad Set, disc brake"}) == "brake-pad"
    assert item_family({"product_type": "", "url": "https://cars245.com/x/ball-joint-1140303970/"}) == "ball-joint"


def test_every_expected_family_can_be_recognised_on_cars245():
    from tools.cars245_result_gate import TYPE_FAMILY_ORDERED
    page_families = {family for _, family in TYPE_FAMILY_ORDERED}
    missing = {family for _, family in EXPECTED_FAMILY_RULES} - page_families
    assert not missing, missing


def test_original_oem_page_takes_the_crm_family(monkeypatch):
    """A page whose URL is the searched OEM itself gets the CRM family; other pages do not."""
    from tools import cars245_result_gate as gate

    class Resp:
        def __init__(self, text):
            self.text = text
        def raise_for_status(self):
            pass

    pages = {
        "https://cars245.com/en/item/audi-volkswagen-1K0721388S-master-cylinder/": "<h1>Master cylinder 1K0721388S</h1>",
        "https://cars245.com/en/item/other-brand-12345-master-cylinder/": "<div>OE number 1K0721388S</div>",
    }

    class Session:
        headers = {}
        def get(self, url, timeout=30):
            return Resp(pages[url])

    monkeypatch.setattr(gate.requests, "Session", Session)
    report = {
        "alternatives": [{"url": u, "product_type": ""} for u in pages],
        "fitments": [{"source_url": next(iter(pages)), "vehicle_make": "VW", "fitment_text": "GOLF V"}],
    }
    out = gate.validate_report(report, "1K0721388S", "ماستر دبرياج كهرباء A5")
    fams = {p["url"]: (p["family"], p["family_source"]) for p in out["exact_page_evidence"]}
    assert fams[next(iter(pages))] == ("clutch-master-cylinder", "oem_identity")
    assert fams["https://cars245.com/en/item/other-brand-12345-master-cylinder/"] == ("", "")
    assert out["family_match"] is True
    assert out["safe_fitment_rows"] == 1
