#!/usr/bin/env python3
import argparse, hashlib, json, os, re
from pathlib import Path

import google.auth
from googleapiclient.discovery import build

SOURCE_ID = os.environ.get("ELKADY_SOURCE_SPREADSHEET_ID", "1A-8YoZkVIdelh2x3i7DmeFCERLeR1XREyEpK3Wrk6B0")
TARGET_ID = os.environ.get("ELKADY_SAFE_SPREADSHEET_ID", "1d3J25P1L6oBOMCb6O3_xdRXie-FV-qvRbWEBv53jgYs")
TAB = "41_AI_Product_Feed"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

CUSTOMER_AVAILABILITY = "السعر معتمد، والتوافر يحتاج تأكيدًا من فريق ELKADY AUTO PARTS."
HEADERS = [
    "AI_Feed_ID", "Product_ID", "Part_Number", "OEM_Number", "Brand", "Part_Name",
    "Description", "Condition", "Vehicle_Make", "Vehicle_Model", "Year_From", "Year_To",
    "Engine", "Customer_Price", "Currency", "Stock_Status", "Availability", "Warranty",
    "Return_Policy", "Verified_Status", "Last_Checked_At", "AI_Eligible", "Source_Record_ID", "Notes",
]
BLOCKED_TOKENS = [
    "supplier", "kano", "ksg", "cost", "profit", "margin", "github", "source_record",
    "supplier_cost", "target profit", "raw pre-discount", "internal calculated",
    "مورد",
]


def service():
    creds, _ = google.auth.default(scopes=SCOPES)
    return build("sheets", "v4", credentials=creds, cache_discovery=False)


def read_values(svc, spreadsheet_id, rng):
    return svc.spreadsheets().values().get(spreadsheetId=spreadsheet_id, range=rng).execute().get("values", [])


def clean_text(v):
    return str(v or "").strip()


def safe_id(original):
    digest = hashlib.sha256(clean_text(original).encode("utf-8")).hexdigest()[:12].upper()
    return f"WAI-{digest}"


# Customers must never hear about a supplier: availability is confirmed by the
# ELKADY AUTO PARTS team. Rephrase the Arabic supplier wording found in feed text.
ARABIC_SUPPLIER_REPLACEMENTS = [
    (r"تطبيق\s+المورد", "التوافق المسجل"),
    (r"حسب\s+(?:وصف\s+)?(?:رد|صورة|وصف|كلام)\s+المورد", ""),
    (r"(?:من|عند|لدى|مع)\s+المورد", "من فريق ELKADY AUTO PARTS"),
    (r"ال?مورد(?:ين)?", ""),
]


def scrub_supplier_words(txt):
    for pattern, repl in ARABIC_SUPPLIER_REPLACEMENTS:
        txt = re.sub(pattern, repl, txt)
    return txt


def scrub_blocked_tokens(value):
    txt = scrub_supplier_words(clean_text(value))
    for token in BLOCKED_TOKENS:
        txt = re.sub(re.escape(token), "", txt, flags=re.I)
    txt = re.sub(r"\s{2,}", " ", txt)
    txt = re.sub(r"\s*[-+/|]+\s*[-+/|]+\s*", " | ", txt)
    return txt.strip(" |-/+")


def safe_notes(row):
    src = clean_text(row.get("Notes"))
    segments = [x.strip() for x in src.split("|") if x.strip()]
    parts = []
    for label in ("السعر قبل الخصم", "السعر بعد الخصم", "الخصم"):
        prefix = label + ":"
        seg = next((x for x in segments if x.startswith(prefix)), "")
        if seg:
            parts.append(seg)
    if not any(x.startswith("السعر بعد الخصم:") for x in parts) and clean_text(row.get("Customer_Price")):
        price = clean_text(row.get("Customer_Price"))
        currency = clean_text(row.get("Currency")) or "EGP"
        parts.append(f"السعر المعتمد: {price} {currency}")
    parts.append(CUSTOMER_AVAILABILITY)
    status = clean_text(row.get("Verified_Status")).upper()
    eligible = clean_text(row.get("AI_Eligible")).upper()
    vehicle = clean_text(row.get("Vehicle_Model"))
    if vehicle:
        parts.append(f"توافقات السيارات المسجلة: {vehicle}")
    if "REVIEW" in status or eligible != "TRUE":
        parts.append("التوافق يحتاج مراجعة VIN/PR قبل التأكيد النهائي للعميل.")
    else:
        parts.append("اطلب VIN فقط عند الحاجة لتأكيد النسخة أو المحرك أو PR Code.")
    return " | ".join(parts)


def sanitize_row(headers, vals):
    vals = vals + [""] * (len(headers) - len(vals))
    row = dict(zip(headers, vals))
    out = {h: clean_text(row.get(h)) for h in HEADERS}
    sid = safe_id(out["AI_Feed_ID"] or out["Product_ID"] or out["Part_Number"] or out["OEM_Number"])
    out["AI_Feed_ID"] = sid
    out["Product_ID"] = sid
    out["Source_Record_ID"] = ""
    out["Availability"] = CUSTOMER_AVAILABILITY
    out["Stock_Status"] = "Availability Confirmation Required from ELKADY AUTO PARTS Team"
    out["Notes"] = safe_notes(row)

    # Scrub every customer-facing field, not only Description/Notes. This prevents
    # internal-source words such as GitHub from surviving in Verified_Status or
    # other fields and blocking the whole WhatsApp sync.
    for field in HEADERS:
        if field in ("AI_Feed_ID", "Product_ID", "Part_Number", "OEM_Number", "Customer_Price", "Currency", "Last_Checked_At", "AI_Eligible"):
            continue
        out[field] = scrub_blocked_tokens(out[field])

    return [out[h] for h in HEADERS]


def _part_key(value):
    return re.sub(r"[^A-Z0-9]", "", clean_text(value).upper())


def keep_latest_price_per_part_brand(rows):
    """Keep one customer price per (part number, brand): the most recently checked row.

    Older supplier quotes for the same part and brand stay in the CRM as history,
    but are not sent to the WhatsApp bot, so it never quotes two prices for one item.
    Rows without a part number or brand are kept untouched. On equal dates the
    later row in the source feed wins (newer rows are appended at the bottom).
    """
    pn_i, brand_i = HEADERS.index("Part_Number"), HEADERS.index("Brand")
    date_i = HEADERS.index("Last_Checked_At")
    latest = {}
    for pos, row in enumerate(rows):
        pn, brand = _part_key(row[pn_i]), clean_text(row[brand_i]).upper()
        if not pn or not brand:
            continue
        key = (pn, brand)
        stamp = (clean_text(row[date_i])[:10], pos)
        if key not in latest or stamp >= latest[key][0]:
            latest[key] = (stamp, pos)
    keep_pos = {pos for _, pos in latest.values()}
    kept, superseded = [], 0
    for pos, row in enumerate(rows):
        pn, brand = _part_key(row[pn_i]), clean_text(row[brand_i]).upper()
        if pn and brand and pos not in keep_pos:
            superseded += 1
            continue
        kept.append(row)
    return kept, superseded


def find_leaks(rows):
    leakage = []
    leaking_indexes = set()
    for idx, row in enumerate(rows):
        joined = " | ".join(str(x) for x in row)
        for token in BLOCKED_TOKENS:
            if token.lower() in joined.lower():
                leakage.append({"row": idx + 2, "token": token})
                leaking_indexes.add(idx)
    return leakage, leaking_indexes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--report", default="automation_output/whatsapp_safe_sync_report.json")
    args = ap.parse_args()

    svc = service()
    src = read_values(svc, SOURCE_ID, f"'{TAB}'!A1:Y5000")
    if not src:
        raise RuntimeError("Source AI feed is empty")
    source_headers = src[0]
    missing = [h for h in HEADERS if h not in source_headers]
    if missing:
        raise RuntimeError(f"Source AI feed missing headers: {missing}")

    idx = {h: source_headers.index(h) for h in HEADERS}
    valid_rows = []
    invalid = 0
    for raw in src[1:]:
        padded = raw + [""] * (len(source_headers) - len(raw))
        ordered = [padded[idx[h]] for h in HEADERS]
        if not clean_text(ordered[0]).startswith("AI-"):
            invalid += 1
            continue
        valid_rows.append(ordered)

    valid_rows, superseded = keep_latest_price_per_part_brand(valid_rows)
    safe_rows = [sanitize_row(HEADERS, ordered) for ordered in valid_rows]

    # Defense in depth: a bad/unknown row must never stop the entire WhatsApp
    # knowledge sync. Any row that still contains a blocked token after generic
    # sanitization is quarantined from this run while all other safe rows sync.
    leakage, leaking_indexes = find_leaks(safe_rows)
    quarantined = len(leaking_indexes)
    if leaking_indexes:
        safe_rows = [row for i, row in enumerate(safe_rows) if i not in leaking_indexes]

    target = read_values(svc, TARGET_ID, f"'{TAB}'!A1:Y5000")
    target_existing_rows = max(0, len(target) - 1)

    if args.apply:
        body = {"valueInputOption": "RAW", "data": [
            {"range": f"'{TAB}'!A1:X{len(safe_rows)+1}", "values": [HEADERS] + safe_rows},
        ]}
        svc.spreadsheets().values().batchUpdate(spreadsheetId=TARGET_ID, body=body).execute()
        if target_existing_rows > len(safe_rows):
            svc.spreadsheets().values().clear(
                spreadsheetId=TARGET_ID,
                range=f"'{TAB}'!A{len(safe_rows)+2}:X{target_existing_rows+1}",
                body={},
            ).execute()

    Path(args.report).parent.mkdir(parents=True, exist_ok=True)
    report = {
        "mode": "APPLY" if args.apply else "DRY_RUN",
        "source_rows": len(src) - 1,
        "safe_rows": len(safe_rows),
        "invalid_source_rows_skipped": invalid,
        "older_duplicate_prices_superseded": superseded,
        "target_existing_rows": target_existing_rows,
        "leakage_detected": len(leakage),
        "quarantined_rows": quarantined,
        "leakage_preview": leakage[:10],
        "internal_ids_replaced": True,
        "source_record_ids_removed": True,
        "notes_sanitized": True,
        "all_customer_fields_scrubbed": True,
        "sync_continues_on_quarantined_rows": True,
    }
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
