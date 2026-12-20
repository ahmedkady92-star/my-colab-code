#!/usr/bin/env python3
from __future__ import annotations

import re
from collections import Counter
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from cars245_direct import brand_matches, infer_family, is_aftermarket_brand, url_brand_slug

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/139 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}

# Ordered: the first matching label wins, so specific names come before generic
# ones ("lambda sensor" before "sensor", "radiator fan" before "radiator").
TYPE_FAMILY_ORDERED = [
    ("air suspension strut", "shock-absorber"),
    ("suspension strut", "shock-absorber"),
    ("air spring damper", "shock-absorber"),
    ("shock absorber", "shock-absorber"),
    ("gas spring", "gas-spring"),
    ("gas strut", "gas-spring"),
    ("warning contact", "brake-wear-sensor"),
    ("wear indicator", "brake-wear-sensor"),
    ("brake pad", "brake-pad"),
    ("brake disc", "brake-disc"),
    ("brake master cylinder", "brake-master-cylinder"),
    ("wheel brake cylinder", "wheel-brake-cylinder"),
    ("master cylinder, clutch", "clutch-master-cylinder"),
    ("slave cylinder, clutch", "clutch-slave-cylinder"),
    ("clutch master cylinder", "clutch-master-cylinder"),
    ("clutch slave cylinder", "clutch-slave-cylinder"),
    ("clutch pressure plate", "clutch-pressure-plate"),
    ("clutch release bearing", "clutch-release-bearing"),
    ("releaser", "clutch-release-bearing"),
    ("clutch kit", "clutch-kit"),
    ("water pump", "water-pump"),
    ("fuel pump", "fuel-pump"),
    ("fuel feed unit", "fuel-pump"),
    ("thermostat", "thermostat"),
    ("coolant flange", "coolant-flange"),
    ("expansion tank", "coolant-expansion-tank"),
    ("cap, coolant tank", "coolant-tank-cap"),
    ("sealing cap", "coolant-tank-cap"),
    ("radiator fan", "radiator-fan"),
    ("fan, radiator", "radiator-fan"),
    ("fan, engine cooling", "radiator-fan"),
    ("electric motor, radiator fan", "radiator-fan"),
    ("interior blower", "interior-blower"),
    ("blower", "interior-blower"),
    ("oil cooler", "oil-cooler"),
    ("radiator", "radiator"),
    ("ball joint", "ball-joint"),
    ("tie rod end", "tie-rod"),
    ("tie rod", "tie-rod"),
    ("inner tie rod", "tie-rod"),
    ("control arm-/trailing arm bush", "bushing"),
    ("mounting, control", "bushing"),
    ("bush", "bushing"),
    ("control arm", "control-arm"),
    ("track control arm", "control-arm"),
    ("rod/strut, stabiliser", "stabilizer-link"),
    ("stabiliser", "stabilizer-link"),
    ("stabilizer", "stabilizer-link"),
    ("wheel hub", "wheel-hub"),
    ("wheel bearing", "wheel-bearing"),
    ("joint kit, drive shaft", "cv-joint"),
    ("cv joint", "cv-joint"),
    ("bellow, drive shaft", "cv-boot"),
    ("cv joint bellow", "cv-boot"),
    ("engine mounting", "engine-mount"),
    ("transmission mounting", "transmission-mount"),
    ("mounting, manual transmission", "transmission-mount"),
    ("mounting, automatic transmission", "transmission-mount"),
    ("oil filter", "oil-filter"),
    ("air filter", "air-filter"),
    ("cabin filter", "cabin-filter"),
    ("interior air filter", "cabin-filter"),
    ("fuel filter", "fuel-filter"),
    ("spark plug", "spark-plug"),
    ("ignition cable kit", "ignition-cable-kit"),
    ("ignition coil", "ignition-coil"),
    ("lambda sensor", "lambda-sensor"),
    ("sensor", "sensor"),
    ("sender unit", "sensor"),
    ("timing chain kit", "timing-chain"),
    ("timing chain", "timing-chain"),
    ("chain tensioner", "timing-chain-tensioner"),
    ("timing belt", "timing-belt"),
    ("v-ribbed belt", "belt"),
    ("tensioner pulley", "belt-tensioner"),
    ("belt tensioner", "belt-tensioner"),
    ("deflection/guide pulley", "belt-tensioner"),
    ("starter", "starter"),
    ("alternator freewheel", "alternator-pulley"),
    ("alternator", "alternator"),
    ("gasket, cylinder head", "head-gasket"),
    ("cylinder head gasket", "head-gasket"),
    ("gasket, cylinder head cover", "valve-cover-gasket"),
    ("gasket, exhaust manifold", "manifold-gasket"),
    ("gasket, intake manifold", "manifold-gasket"),
    ("shaft seal", "oil-seal"),
    ("gasket", "gasket"),
    ("horn", "horn"),
    ("window regulator", "window-regulator"),
    ("brake light switch", "switch"),
    ("switch", "switch"),
    ("screw plug", "oil-drain-plug"),
    ("sealing plug", "oil-drain-plug"),
    ("hose", "hose"),
    ("wiper blade", "wiper-blade"),
]
TYPE_FAMILY = dict(TYPE_FAMILY_ORDERED)


def norm(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


# Arabic/English part words -> family. Ordered: the first matching rule wins,
# so specific names come first ("بيض مقص" before "مقص", "مساعد شنطة" before "مساعد",
# "حساس تيل" before "تيل"). Spelling variants used in the CRM are included
# (مياه/مياة/ميه، ثرموستات/ترموستات، طنبور/طنابير).
EXPECTED_FAMILY_RULES = [
    (("بيض مقص", "بيضة مقص", "ball joint"), "ball-joint"),
    (("جلبة", "جلبه", "جلب ", "bushing", "control arm bush"), "bushing"),
    (("مساعد شنطة", "مساعد شنطه", "مساعد كبوت", "مساعد باب", "gas spring", "tailgate strut"), "gas-spring"),
    (("حساس تيل", "فيشة تيل", "فيشه تيل", "brake wear sensor", "wear sensor", "brake pad wear"), "brake-wear-sensor"),
    (("حساس شكمان", "حساس اكسجين", "حساس أكسجين", "lambda", "oxygen sensor"), "lambda-sensor"),
    (("ماستر فرامل", "brake master cylinder"), "brake-master-cylinder"),
    (("ماستر عجل", "سلندر عجل", "wheel brake cylinder", "wheel cylinder"), "wheel-brake-cylinder"),
    (("ماستر دبرياج سفلي", "ماستر دبرياج تحت", "slave cylinder"), "clutch-slave-cylinder"),
    (("ماستر دبرياج", "clutch master cylinder"), "clutch-master-cylinder"),
    (("بطاحة", "بطاحه", "pressure plate"), "clutch-pressure-plate"),
    (("بلية دبرياج", "بليه دبرياج", "release bearing"), "clutch-release-bearing"),
    (("طقم دبرياج", "clutch kit"), "clutch-kit"),
    (("طلمبة بنزين", "طلمبه بنزين", "طرمبة بنزين", "fuel pump"), "fuel-pump"),
    (("طلمبة مياه", "طلمبه مياه", "طلمبة مياة", "طلمبه مياة", "طلمبة مية", "طرمبة مياه", "طرمبة مياة", "water pump"), "water-pump"),
    (("غطاء قربة", "غطا قربة", "غطاء قربه", "غطا قربه", "expansion tank cap", "coolant cap"), "coolant-tank-cap"),
    ((" قربة", " قربه", "expansion tank"), "coolant-expansion-tank"),
    (("شجرة", "شجره", "كوع ترموستات", "كوعة ترموستات", "كوعه ترموستات", "كوعة وش سلندر", "كوعة سخن", "كوعه سخن", "coolant flange"), "coolant-flange"),
    (("ثرموستات", "ترموستات", "thermostat"), "thermostat"),
    (("مروحة", "مروحه", "radiator fan"), "radiator-fan"),
    (("بلاور", "blower"), "interior-blower"),
    (("مبرد موتور", "مبرد زيت", "oil cooler"), "oil-cooler"),
    (("رادياتير", "ردياتير", "radiator"), "radiator"),
    (("تيش ميزان", "شداد ميزان", "stabilizer link", "stabiliser link"), "stabilizer-link"),
    (("تيش", " بارة", " باره", "tie rod"), "tie-rod"),
    (("قاعدة موتور", "قاعده موتور", "engine mount"), "engine-mount"),
    (("قاعدة فتيس", "قاعده فتيس", "شداد فتيس", "transmission mount", "gearbox mount"), "transmission-mount"),
    (("كوتش كوبلن", "جلد كوبلن", "cv boot"), "cv-boot"),
    (("كوبلن", "cv joint"), "cv-joint"),
    ((" صرة", " صره", "wheel hub"), "wheel-hub"),
    (("بلية عجل", "بليه عجل", "رولمان بلي عجل", "wheel bearing"), "wheel-bearing"),
    (("مساعد", "shock absorber", "shock absorbers", "suspension strut", "air suspension strut", "strut"), "shock-absorber"),
    (("حساس", "sensor"), "sensor"),
    (("تيل", "brake pad", "brake pads"), "brake-pad"),
    (("طنابير", "طنبور", "طنبوره", "brake disc", "brake discs", "brake rotor", "rotor"), "brake-disc"),
    (("مقص", "control arm"), "control-arm"),
    (("فلتر زيت", "oil filter"), "oil-filter"),
    (("فلتر هواء", "فلتر هوا", "air filter"), "air-filter"),
    (("فلتر تكييف", "cabin filter"), "cabin-filter"),
    (("فلتر بنزين", "fuel filter"), "fuel-filter"),
    (("سلك بوجيهات", "ignition cable"), "ignition-cable-kit"),
    (("بوجيه", "spark plug"), "spark-plug"),
    (("كويل", "موبينة", "موبينه", "بوبينة", "بوبينه", "ignition coil"), "ignition-coil"),
    (("بلية كاتينة", "بليه كاتينة", "بلية كاتينه"), "belt-tensioner"),
    (("بلف كاتينة", "بلف كاتينه", "شداد كاتينة", "chain tensioner"), "timing-chain-tensioner"),
    (("كاتينة", "كاتينه", "timing chain"), "timing-chain"),
    (("طقم سير", "timing belt"), "timing-belt"),
    (("بلية دينامو", "بليه دينامو", "شداد دينامو", " بكرة", " بكره", "tensioner pulley", "idler pulley"), "belt-tensioner"),
    ((" سير ", " سير\n", "v-ribbed belt"), "belt"),
    (("مارش", "starter"), "starter"),
    (("دينامو", "alternator"), "alternator"),
    (("جوان وش سلندر", "head gasket"), "head-gasket"),
    (("جوان غطا تاكيهات", "جوان غطاء تاكيهات", "valve cover gasket"), "valve-cover-gasket"),
    (("استك منفول", "جوان منفول", "manifold gasket"), "manifold-gasket"),
    (("اويل سيل", "أويل سيل", "oil seal"), "oil-seal"),
    (("جوان", "gasket"), "gasket"),
    (("كلاكس", "horn"), "horn"),
    (("ماكينة زجاج", "ماكينه زجاج", "ماكنة زجاج", "window regulator"), "window-regulator"),
    (("ماكنة ستوب", "ماكينة ستوب", "مفتاح", "switch"), "switch"),
    (("طبة كرتيرة", "طبة كارتير", "drain plug"), "oil-drain-plug"),
    (("خرطوم", "كوعة بخار", "كوعه بخار", "hose"), "hose"),
    (("مساحة", "مساحه", "ريشة", "wiper"), "wiper-blade"),
]


def expected_family(description: str) -> str:
    text = " " + str(description or "").lower() + " "
    for tokens, family in EXPECTED_FAMILY_RULES:
        if any(token in text for token in tokens):
            return family
    return ""


def item_family(item: dict) -> str:
    ptype = str(item.get("product_type", "")).strip().lower()
    if ptype in TYPE_FAMILY:
        return TYPE_FAMILY[ptype]
    for label, family in TYPE_FAMILY_ORDERED:
        if label in ptype:
            return family
    slug = urlparse(str(item.get("url", ""))).path.lower()
    for label, family in TYPE_FAMILY_ORDERED:
        token = label.replace(", ", "-").replace(" ", "-").replace("/", "-")
        if token in slug:
            return family
    return ""


OEM_URL_BRANDS = {
    "audi-volkswagen", "audi", "volkswagen", "skoda", "seat", "porsche", "bentley",
    "mercedes-benz", "bmw", "jaguar", "land-rover", "volvo",
}


def _reference_blocks(soup: BeautifulSoup):
    needles = (
        "oe number", "oem", "original number", "cross reference", "alternative products",
        "replacement", "replaces", "replaced by"
    )
    for node in soup.find_all(["tr", "li", "section", "div", "p"]):
        text = re.sub(r"\s+", " ", node.get_text(" ", strip=True))
        low = text.lower()
        if text and len(text) <= 2500 and any(x in low for x in needles):
            yield text


def oem_evidence(html: str, url: str, searched_oem: str, aliases: list[str] | None = None) -> tuple[bool, str]:
    targets = [t for t in dict.fromkeys([norm(searched_oem)] + [norm(a) for a in (aliases or [])]) if t]
    if not targets:
        return False, ""
    if any(t in norm(url) for t in targets):
        return True, "direct_url"
    soup = BeautifulSoup(html, "html.parser")
    h1 = soup.find("h1")
    if h1 and any(t in norm(h1.get_text(" ", strip=True)) for t in targets):
        return True, "direct_heading"
    for text in _reference_blocks(soup):
        if not any(t in norm(text) for t in targets):
            continue
        low = text.lower()
        if any(x in low for x in ("replaced by", "replaces", "replacement")):
            return True, "supersession_reference"
        if any(x in low for x in ("oe number", "oem", "original number", "cross reference", "alternative products")):
            return True, "oem_cross_reference"
    return False, ""


def _dedupe_fitments(rows: list[dict]) -> list[dict]:
    out, seen = [], set()
    for row in rows:
        key = (str(row.get("vehicle_make", "")).upper(), str(row.get("fitment_text", "")).upper())
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def validate_report(report: dict, searched_oem: str, description: str, max_urls: int = 16,
                    brand_hint: str = "") -> dict:
    expected = expected_family(description)
    if not expected and brand_hint and is_aftermarket_brand(brand_hint):
        # No description on the queue row: the brand's numbering gives the family
        # (TRW GDB = brake pads, Metelli 22xxxxx = brake pads...).
        expected = infer_family(brand_hint, searched_oem)
    target = norm(searched_oem)
    aliases = [a for a in report.get("search_aliases", []) if norm(a) and norm(a) != target]
    # An aftermarket article number (BREMI 20702, NTY HCZ-AU-002) is only unique
    # together with its brand: 3RG also sells a 20702. With a brand hint, a page
    # proves identity only when it is that brand's page.
    guard_brand = brand_hint if brand_hint and is_aftermarket_brand(brand_hint) else ""
    session = requests.Session()
    session.headers.update(HEADERS)

    candidates = []
    seen = set()
    for item in report.get("alternatives", []):
        url = str(item.get("url", "")).strip()
        if not url or url in seen:
            continue
        seen.add(url)
        fam = item_family(item)
        if expected and fam and fam != expected:
            continue
        candidates.append((url, fam, item))

    strong_pages = []
    candidate_pages = []
    errors = []
    for url, fam, item in candidates[:max_urls]:
        try:
            r = session.get(url, timeout=30)
            r.raise_for_status()
            soup = BeautifulSoup(r.text, "html.parser")
            page_text = norm(" ".join(soup.stripped_strings))
            page_mentions_target = any(t in page_text for t in [target] + [norm(a) for a in aliases] if t)
            ok, evidence = oem_evidence(r.text, url, searched_oem, aliases)
            h1 = soup.find("h1")
            heading = h1.get_text(" ", strip=True) if h1 else ""
            if guard_brand and evidence in ("direct_url", "direct_heading") and not (
                brand_matches(heading, guard_brand) or brand_matches(url_brand_slug(url), guard_brand)
            ):
                # Same number, different manufacturer: not the searched part.
                ok, evidence = False, ""
                page_mentions_target = False
            family_source = "page_type" if fam else ""
            # The parser only labels some product types. A page whose own URL is the
            # searched OEM number IS that original part, so its family is the part
            # family resolved from the CRM description. Cross-reference pages of other
            # brands never get this shortcut.
            # Only a car maker's own page (audi-volkswagen-..., porsche-...) or the
            # hinted manufacturer's page gets this shortcut: aftermarket numbers
            # repeat across brands (3RG 20702 gaiter vs BREMI 20702 coil).
            own_page = url_brand_slug(url) in OEM_URL_BRANDS or bool(
                guard_brand and brand_matches(url_brand_slug(url), guard_brand))
            if ok and evidence == "direct_url" and not fam and expected and own_page:
                fam = expected
                family_source = "oem_identity"
            page = {
                "url": url,
                "family": fam,
                "family_source": family_source,
                "evidence": evidence or "same_family_page_mentions_searched_oem",
                "brand": item.get("brand", ""),
                "part_number": item.get("part_number", ""),
            }
            # Candidate pages must at least mention the searched OEM somewhere on
            # the page. This prevents unrelated same-family item pages from
            # contributing fitments merely because they appeared in broad search results.
            if page_mentions_target:
                candidate_pages.append(page)
            if ok:
                strong_pages.append(page)
        except Exception as exc:
            errors.append(f"{url}: {str(exc)[:120]}")

    strong_family_counts = Counter(x["family"] for x in strong_pages if x["family"])
    validated_family = strong_family_counts.most_common(1)[0][0] if strong_family_counts else ""
    strong_family_match = bool(expected and validated_family == expected)
    strong_urls = {x["url"] for x in strong_pages if x["family"] == validated_family}

    candidate_family_counts = Counter(x["family"] for x in candidate_pages if x["family"])
    candidate_family = candidate_family_counts.most_common(1)[0][0] if candidate_family_counts else ""
    candidate_family_match = bool(expected and candidate_family == expected)
    candidate_urls = {x["url"] for x in candidate_pages if x["family"] == candidate_family}

    safe_fitments = []
    candidate_fitments = []
    for row in report.get("fitments", []):
        source_urls = [x.strip() for x in str(row.get("source_url", "")).split("|") if x.strip()]
        if not source_urls:
            continue
        if any(x in strong_urls for x in source_urls):
            safe_fitments.append(row)
        elif candidate_family_match and any(x in candidate_urls for x in source_urls):
            candidate_fitments.append(row)

    safe_fitments = _dedupe_fitments(safe_fitments)
    candidate_fitments = _dedupe_fitments(candidate_fitments)

    evidence_types = sorted({x["evidence"] for x in strong_pages})
    supersession_evidence = any(x == "supersession_reference" for x in evidence_types)
    exact_or_crossref_evidence = bool(strong_pages)
    catalog_mapped_candidate = bool(candidate_family_match and candidate_pages)

    return {
        "searched_oem": searched_oem,
        "normalized_oem": target,
        "expected_family": expected,
        "validated_family": validated_family,
        "family_match": strong_family_match,
        "exact_oem_pages": len(strong_pages),
        "exact_oem_urls": sorted(strong_urls),
        "exact_page_evidence": strong_pages,
        "evidence_types": evidence_types,
        "supersession_evidence": supersession_evidence,
        "exact_or_crossref_evidence": exact_or_crossref_evidence,
        "safe_fitments": safe_fitments,
        "safe_fitment_rows": len(safe_fitments),
        "candidate_family": candidate_family,
        "candidate_family_match": candidate_family_match,
        "candidate_pages": candidate_pages,
        "candidate_urls": sorted(candidate_urls),
        "candidate_fitments": candidate_fitments,
        "candidate_fitment_rows": len(candidate_fitments),
        "catalog_mapped_candidate": catalog_mapped_candidate,
        "candidate_urls_checked": min(len(candidates), max_urls),
        "errors": errors[:5],
    }
