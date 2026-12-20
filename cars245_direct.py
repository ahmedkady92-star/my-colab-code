#!/usr/bin/env python3
"""Direct Cars245 item-page lookup for aftermarket parts with a known brand.

Cars245 item pages live at /en/item/<brand-slug>-<article>-<type-slug>/, for
example /en/item/nty-HCZAU002-warning-contact-brake-pad-wear/. When the CRM
already knows the manufacturer (Maxgear, NTY, Topran, Bremi, Mann...) and the
part family, the page can be opened directly instead of relying on a car-make
catalog search, which only covers the one or two catalogs that are tried and
misses parts for other makes (e.g. a Porsche-only coil searched in Audi/VW).

A direct page is accepted only when its H1 starts with the expected brand and
contains the article number, so a same-number part of another brand (3RG 20702
gear-lever gaiter vs BREMI 20702 ignition coil) can never be taken.
"""
from __future__ import annotations

import re

# Brands whose Cars245 slug is not simply the lowercased name with dashes.
BRAND_SLUGS = {
    "MANN": "mann-filter",
    "MANNFILTER": "mann-filter",
    "MANN-FILTER": "mann-filter",
    "FEBI": "febi-bilstein",
    "FEBIBILSTEIN": "febi-bilstein",
    "LEMFORDER": "lemforder",
    "LEMFÖRDER": "lemforder",
    "AUDIVW": "audi-volkswagen",
    "AUDIVOLKSWAGEN": "audi-volkswagen",
    "VAG": "audi-volkswagen",
}

# Car makers are OEM sources, not aftermarket manufacturers: a hint like this
# must not switch on direct aftermarket lookup or the brand guard.
OEM_BRAND_WORDS = {
    "", "RESEARCH", "AIBACKFILL", "AUDI", "VW", "VOLKSWAGEN", "SKODA", "SEAT", "CUPRA",
    "PORSCHE", "BENTLEY", "LANDROVER", "RANGEROVER", "JAGUAR", "BMW", "MERCEDES",
    "MERCEDESBENZ", "VOLVO", "AUDIVW", "AUDIVOLKSWAGEN", "VAG", "OEM", "GENUINE", "ORIGINAL",
}

# Cars245 type slugs per CRM family (first is the most common spelling).
FAMILY_TYPE_SLUGS = {
    "brake-wear-sensor": ["warning-contact-brake-pad-wear"],
    "oil-cooler": ["oil-cooler-engine-oil"],
    "air-filter": ["air-filter"],
    "oil-filter": ["oil-filter"],
    "cabin-filter": ["filter-interior-air"],
    "fuel-filter": ["fuel-filter"],
    "ignition-coil": ["ignition-coil"],
    "spark-plug": ["spark-plug"],
    "belt": ["v-ribbed-belt", "v-ribbed-belts"],
    "coolant-flange": ["coolant-flange"],
    "thermostat": ["thermostat-coolant"],
    "water-pump": ["water-pump-engine-cooling"],
    "brake-pad": ["brake-pad-set-disc-brake"],
    "brake-disc": ["brake-disc"],
    "shock-absorber": ["shock-absorber"],
    "gas-spring": ["gas-spring-boot-cargo-area"],
    "control-arm": ["control-trailing-arm-wheel-suspension"],
    "ball-joint": ["ball-joint"],
    "tie-rod": ["tie-rod-end"],
    "stabilizer-link": ["link-coupling-rod-stabiliser-bar"],
    "wheel-bearing": ["wheel-bearing-kit"],
    "engine-mount": ["mounting-engine"],
    "lambda-sensor": ["lambda-sensor"],
    "radiator": ["radiator-engine-cooling"],
    "coolant-expansion-tank": ["expansion-tank-coolant"],
    "coolant-tank-cap": ["cap-coolant-tank"],
    "belt-tensioner": ["tensioner-pulley-v-ribbed-belt"],
    "hose": ["radiator-hose"],
}


# Part family from the manufacturer's own numbering, for queue rows that have
# no description (most ICER/TRW/Metelli rows): without a family the item URL
# cannot be built. Checked on Cars245 20 Dec 2026 (TRW GDB1200, METELLI 2209560,
# DENCKERMANN A210559 pages exist under these types).
BRAND_CODE_FAMILY = [
    ("TRW", r"GDB\d", "brake-pad"),
    ("TRW", r"DF\d", "brake-disc"),
    ("METELLI", r"22\d{5}", "brake-pad"),
    ("METELLI", r"23\d{5}", "brake-disc"),
    ("ICER", r"18\d{4,7}", "brake-pad"),
    ("LUCAS", r"DMB\d", "ignition-coil"),
    ("DENCKERMANN", r"A21\d", "oil-filter"),
    ("DENCKERMANN", r"A14\d", "air-filter"),
    ("DENCKERMANN", r"M11\d", "cabin-filter"),
    ("MAXGEAR", r"230\d{3}", "brake-wear-sensor"),
    ("NTY", r"HCZ", "brake-wear-sensor"),
    ("NTY", r"FOF", "oil-filter"),
    ("NTY", r"CCL", "oil-cooler"),
    ("BREMI", r"20\d{3}", "ignition-coil"),
]


def infer_family(brand: str, code: str) -> str:
    b, c = norm(brand), norm(code)
    for rb, pattern, family in BRAND_CODE_FAMILY:
        if b == rb and re.match(pattern, c):
            return family
    return ""


def norm(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def is_aftermarket_brand(brand: str) -> bool:
    return norm(brand) not in OEM_BRAND_WORDS


def brand_slug(brand: str) -> str:
    raw = str(brand or "").strip()
    key = norm(raw)
    if key in BRAND_SLUGS:
        return BRAND_SLUGS[key]
    slug = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    return slug


def code_variants(brand: str, code: str) -> list[str]:
    """Article-number spellings Cars245 uses in item URLs and headings."""
    base = norm(code)
    out = [base] if base else []
    # TOPRAN prints a pack suffix "001" on the box (115408001) that is not part
    # of the catalog article number (115 408).
    if norm(brand) == "TOPRAN" and re.fullmatch(r"\d{9}", base) and base.endswith("001"):
        out.append(base[:6])
    return out


def direct_item_urls(brand: str, code: str, family: str, base_url: str = "https://cars245.com") -> list[str]:
    if not is_aftermarket_brand(brand) or not family:
        return []
    slug = brand_slug(brand)
    types = FAMILY_TYPE_SLUGS.get(family, [])
    if not slug or not types:
        return []
    urls = []
    for variant in code_variants(brand, code):
        for t in types:
            url = f"{base_url}/en/item/{slug}-{variant}-{t}/"
            if url not in urls:
                urls.append(url)
    return urls


def brand_matches(text: str, brand: str) -> bool:
    """True when `text` (a heading, URL slug or parsed brand) belongs to `brand`."""
    want = norm(brand)
    if not want:
        return True
    have = norm(text)
    if not have:
        return False
    alias = norm(BRAND_SLUGS.get(want, ""))
    return bool(have.startswith(want) or (alias and have.startswith(alias))
                or (len(have) >= 3 and want.startswith(have)))


def url_brand_slug(url: str) -> str:
    """Leading slug words of a Cars245 item URL before the article number."""
    m = re.search(r"/en/item/([^/]+)/?", str(url or ""))
    if not m:
        return ""
    parts = m.group(1).split("-")
    words = parts[:1]  # the first word is always the brand (also "3rg")
    for part in parts[1:]:
        if re.search(r"\d", part):
            break
        words.append(part)
    return "-".join(words)


def heading_is_part(heading: str, brand: str, variants: list[str]) -> bool:
    h = norm(heading)
    return brand_matches(heading, brand) and any(v and v in h for v in variants)
