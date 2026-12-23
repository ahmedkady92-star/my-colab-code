"""Cars245 direct item lookup and brand guard (no network: HTTP is faked)."""
import json
import tempfile
import unittest

import cars245_direct as direct
import cars245_strict as strict
import cars245_fitment_enrich as enrich
from tools import cars245_result_gate as gate

APP_HEADER = "<table><tr><th>Brand</th><th>Model</th><th>Engine code</th><th>Fuel</th><th>Displacement</th><th>HP</th><th>KW</th><th>Year</th></tr>"


def page(h1, rows=(), extra=""):
    trs = "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows
    )
    return f"<html><head><title>{h1}</title></head><body><h1>{h1}</h1>{extra}{APP_HEADER}{trs}</table></body></html>"


BREMI = "https://cars245.com/en/item/bremi-20702-ignition-coil/"
GAITER = "https://cars245.com/en/item/3rg-20702-gear-shift-lever-gaiter/"
PORSCHE_ROWS = [
    ("PORSCHE", "911 (991)", "MA1.03", "Petrol", "3.8", "400hp", "294kw", "2012-2019"),
    ("PORSCHE", "Boxster (981)", "MA1.22", "Petrol", "2.7", "211hp", "155kw", "2012-2016"),
]
AUDI_ROWS = [("AUDI", "A3 (8P1)", "BKD", "Diesel", "2.0", "140hp", "103kw", "2003-2012")]
SEARCH_HTML = f'<html><body><a href="{GAITER}">x</a></body></html>'

PAGES = {
    BREMI: page("BREMI 20702 Ignition Coil", PORSCHE_ROWS),
    GAITER: page("3RG 20702 Gear Lever Gaiter", AUDI_ROWS),
}


class FakeResp:
    def __init__(self, url, text, status=200):
        self.url, self.text, self.status_code = url, text, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise strict.requests.HTTPError(f"{self.status_code} {self.url}")


class FakeSession:
    headers = {}

    def get(self, url, timeout=30):
        if "/en/catalog/" in url:
            return FakeResp(url, SEARCH_HTML)
        if url in PAGES:
            return FakeResp(url, PAGES[url])
        return FakeResp(url, "not found", 404)


class HeadingParsing(unittest.TestCase):
    def test_types_outside_the_short_list_keep_brand_and_code(self):
        self.assertEqual(strict.parse_product_heading("NTY HCZ-AU-002 Warning Contact, brake pad wear")[:2], ("NTY", "HCZ-AU-002"))
        self.assertEqual(strict.parse_product_heading("TOPRAN 115 408 Coolant Flange")[:2], ("TOPRAN", "115408"))
        self.assertEqual(strict.parse_product_heading("AUDI / VOLKSWAGEN 4M0 615 121 P Warning Contact, brake pad wear")[1], "4M0615121P")
        self.assertEqual(strict.parse_product_heading("NTY CCL-WW-013 Oil Cooler, engine oil")[:2], ("NTY", "CCL-WW-013"))

    def test_known_types_unchanged(self):
        self.assertEqual(strict.parse_product_heading("BREMI 20702 Ignition Coil"), ("BREMI", "20702", "Ignition Coil"))
        self.assertEqual(strict.parse_product_heading("SACHS 312 638 Shock Absorber"), ("SACHS", "312638", "Shock Absorber"))

    def test_family_for_long_cars245_type_names(self):
        self.assertEqual(strict.type_family("Warning Contact, brake pad wear"), "brake-wear-sensor")
        self.assertEqual(strict.type_family("Oil Cooler, engine oil"), "oil-cooler")
        self.assertEqual(strict.type_family("Gear Lever Gaiter"), "")


class DirectUrls(unittest.TestCase):
    def test_urls_follow_cars245_spelling(self):
        self.assertIn("https://cars245.com/en/item/maxgear-230159-warning-contact-brake-pad-wear/",
                      direct.direct_item_urls("Maxgear", "23-0159", "brake-wear-sensor"))
        self.assertIn("https://cars245.com/en/item/mann-filter-C1869-air-filter/",
                      direct.direct_item_urls("Mann", "C1869", "air-filter"))
        self.assertIn("https://cars245.com/en/item/nty-CCLWW013-oil-cooler-engine-oil/",
                      direct.direct_item_urls("NTY", "CCL-WW-013", "oil-cooler"))
        self.assertIn("https://cars245.com/en/item/topran-115578-warning-contact-brake-pad-wear/",
                      direct.direct_item_urls("Topran", "115578001", "brake-wear-sensor"))

    def test_oem_numbers_and_unknown_family_do_not_guess(self):
        self.assertEqual(direct.direct_item_urls("", "06M905606F", "spark-plug"), [])
        self.assertEqual(direct.direct_item_urls("Audi", "06M905606F", "spark-plug"), [])
        self.assertEqual(direct.direct_item_urls("NTY", "HCZ-AU-002", ""), [])

    def test_brand_matching(self):
        self.assertTrue(direct.brand_matches("MANN-FILTER C1869 Air Filter", "Mann"))
        self.assertTrue(direct.brand_matches("BREMI 20702 Ignition Coil", "Bremi"))
        self.assertFalse(direct.brand_matches("3RG 20702 Gear Lever Gaiter", "Bremi"))
        self.assertEqual(direct.url_brand_slug(GAITER), "3rg")
        self.assertEqual(direct.url_brand_slug("https://cars245.com/en/item/mann-filter-C1869-air-filter/"), "mann-filter")


class BremiScenario(unittest.TestCase):
    """The 20 Dec Cars245 order: BREMI 20702 got the 3RG gaiter's 253 fitments."""

    def setUp(self):
        self._session, self._gate_session = strict.session, gate.requests.Session
        strict.session = lambda: FakeSession()
        gate.requests.Session = FakeSession

    def tearDown(self):
        strict.session, gate.requests.Session = self._session, self._gate_session

    def run_pipeline(self, brand_hint):
        with tempfile.TemporaryDirectory() as d:
            report = strict.scrape_strict("20702", 20, 0, d, brand_hint=brand_hint, description="بوبينة (Ignition Coil)")
            path = next(__import__("pathlib").Path(d).glob("*_strict.json"))
            enrich.enrich_file(path, FakeSession(), 8)
            report = json.loads(path.read_text(encoding="utf-8"))
        return report, gate.validate_report(report, "20702", "بوبينة (Ignition Coil)", brand_hint=brand_hint)

    def test_brand_page_found_directly_and_gaiter_rejected(self):
        report, v = self.run_pipeline("Bremi")
        self.assertEqual(report["direct_item_urls"], [BREMI])
        self.assertEqual(report["allowed_product_family"], "ignition-coil")
        self.assertEqual(v["exact_oem_urls"], [BREMI])
        self.assertTrue(v["family_match"])
        makes = {r["vehicle_make"] for r in v["safe_fitments"]}
        self.assertEqual(makes, {"PORSCHE"})
        self.assertTrue(all("2012" in r["fitment_text"] for r in v["safe_fitments"]))

    def test_without_brand_hint_gaiter_is_never_a_strong_match(self):
        report, v = self.run_pipeline("")
        self.assertEqual(report["direct_item_urls"], [])
        self.assertEqual(v["safe_fitments"], [])


if __name__ == "__main__":
    unittest.main()


NTY = "https://cars245.com/en/item/nty-HCZAU002-warning-contact-brake-pad-wear/"
OEM_PLUG = "https://cars245.com/en/item/audi-volkswagen-06M905606F-spark-plug/"


class SearchDownSession(FakeSession):
    def get(self, url, timeout=30):
        if "/en/catalog/" in url:
            return FakeResp(url, "blocked", 503)
        if url == NTY:
            return FakeResp(url, page("NTY HCZ-AU-002 Warning Contact, brake pad wear", AUDI_ROWS))
        if url == OEM_PLUG:
            return FakeResp(url, page("AUDI / VOLKSWAGEN 06M 905 606 F Spark Plug", PORSCHE_ROWS))
        return FakeResp(url, "not found", 404)


class OtherScenarios(unittest.TestCase):
    def setUp(self):
        self._session, self._gate_session = strict.session, gate.requests.Session
        strict.session = lambda: SearchDownSession()
        gate.requests.Session = SearchDownSession

    def tearDown(self):
        strict.session, gate.requests.Session = self._session, self._gate_session

    def test_wear_sensor_found_even_when_catalog_search_fails(self):
        with tempfile.TemporaryDirectory() as d:
            r = strict.scrape_strict("HCZ-AU-002", 20, 0, d, brand_hint="NTY", description="حساس تيل (Warning Contact)")
        self.assertEqual(r["direct_item_urls"], [NTY])
        self.assertEqual(r["allowed_product_family"], "brake-wear-sensor")
        self.assertTrue(r["search_error"])
        v = gate.validate_report(r, "HCZ-AU-002", "حساس تيل (Warning Contact)", brand_hint="NTY")
        self.assertEqual(v["exact_oem_urls"], [NTY])
        self.assertTrue(v["family_match"])

    def test_oem_page_shortcut_still_works_without_brand(self):
        report = {"alternatives": [{"brand": "AUDI / VOLKSWAGEN", "part_number": "06M905606F", "product_type": "", "url": OEM_PLUG}],
                  "fitments": [{"vehicle_make": "PORSCHE", "fitment_text": "x 2012", "source_url": OEM_PLUG}]}
        v = gate.validate_report(report, "06M905606F", "بوجيهات / Spark plugs")
        self.assertEqual(v["exact_oem_urls"], [OEM_PLUG])
        self.assertEqual(len(v["safe_fitments"]), 1)


class FamilyFromNumbering(unittest.TestCase):
    def test_rows_without_description_still_get_a_family(self):
        self.assertEqual(direct.infer_family("TRW", "GDB1200"), "brake-pad")
        self.assertEqual(direct.infer_family("METELLI", "2209560"), "brake-pad")
        self.assertEqual(direct.infer_family("DENCKERMANN", "A210559"), "oil-filter")
        self.assertEqual(direct.infer_family("ATE", "21263014"), "")
        self.assertIn("https://cars245.com/en/item/metelli-2209560-brake-pad-set-disc-brake/",
                      direct.direct_item_urls("METELLI", "2209560", direct.infer_family("METELLI", "2209560")))


METELLI = "https://cars245.com/en/item/metelli-2209560-brake-pad-set-disc-brake/"


class NoDescriptionSession(FakeSession):
    def get(self, url, timeout=30):
        if "/en/catalog/" in url:
            return FakeResp(url, "<html><body>nothing</body></html>")
        if url == METELLI:
            return FakeResp(url, page("METELLI 2209560 Brake Pad Set, disc brake", PORSCHE_ROWS))
        return FakeResp(url, "not found", 404)


class NoDescriptionRow(unittest.TestCase):
    def setUp(self):
        self._session, self._gate_session = strict.session, gate.requests.Session
        strict.session = lambda: NoDescriptionSession()
        gate.requests.Session = NoDescriptionSession

    def tearDown(self):
        strict.session, gate.requests.Session = self._session, self._gate_session

    def test_metelli_row_without_description_is_found_and_validated(self):
        with tempfile.TemporaryDirectory() as d:
            r = strict.scrape_strict("2209560", 20, 0, d, brand_hint="METELLI", description="")
        self.assertEqual(r["direct_item_urls"], [METELLI])
        v = gate.validate_report(r, "2209560", "", brand_hint="METELLI")
        self.assertEqual(v["expected_family"], "brake-pad")
        self.assertTrue(v["family_match"])
        self.assertEqual(v["exact_oem_urls"], [METELLI])


class ElectricVehicleRows(unittest.TestCase):
    def test_ev_rows_without_displacement_are_kept(self):
        html = page("TRW GDB2351 Brake Pad Set, disc brake", [
            ("JAGUAR", "I-PACE (X590)", "QG", "Electric", "None", "400hp", "294kw", "2018-now"),
        ])
        rows = enrich.extract_text_fitments(html, "https://cars245.com/en/item/trw-GDB2351-brake-pad-set-disc-brake/")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["vehicle_make"], "JAGUAR")


TRW = "https://cars245.com/en/item/trw-GDB2351-brake-pad-set-disc-brake/"


class BrakePadBrandPage(unittest.TestCase):
    def test_brand_page_alone_gives_fitments(self):
        html = page("TRW GDB2351 Brake Pad Set, disc brake", [
            ("JAGUAR", "I-PACE (X590)", "QG", "Electric", "None", "400hp", "294kw", "2018-now"),
            ("JAGUAR", "I-PACE (X590)", "QG", "Electric", "None", "321hp", "236kw", "2020-now"),
        ])

        class S(FakeSession):
            def get(self, url, timeout=30):
                return FakeResp(url, html)

        with tempfile.TemporaryDirectory() as d:
            path = __import__("pathlib").Path(d) / "GDB2351_strict.json"
            path.write_text(json.dumps({"search_part": "GDB2351", "allowed_product_family": "brake-pad",
                                        "direct_item_urls": [TRW],
                                        "alternatives": [{"brand": "TRW", "part_number": "GDB2351", "url": TRW}]}), encoding="utf-8")
            enrich.enrich_file(path, S(), 8)
            data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["fitment_enrichment"]["exact_oem_urls"], 1)
        self.assertEqual(len(data["fitments"]), 2)
