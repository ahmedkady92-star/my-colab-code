"""Check which public catalogues answer a part-number search from GitHub Actions.
Read-only: fetches a few search pages and records status, title and whether the
searched number appears. Nothing is written to Sheets."""
import json, re, sys
from pathlib import Path
from urllib.parse import quote
import requests
from bs4 import BeautifulSoup

H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139 Safari/537.36",
     "Accept-Language": "en-US,en;q=0.9"}
PARTS = [("1J0412331B", "1142400400"), ("5Q0407365", "1140303970"), ("06A906262E", "1193803100")]
SOURCES = {
    "7zap_search": "https://7zap.com/en/search/?keyword={oem}",
    "partsouq_search": "https://partsouq.com/en/search/all?q={oem}",
    "jpgroup_search": "https://www.jpgroup.dk/search?q={jp}",
    "jpgroup_catalog": "https://catalogue.jpgroup.dk/search?q={jp}",
    "autodoc_search": "https://www.autodoc.co.uk/spares-search?keyword={oem}",
    "onlinecarparts": "https://www.onlinecarparts.co.uk/spares-search.html?keyword={oem}",
    "daparto": "https://www.daparto.de/Teilenummernsuche/Teile/Alle-Hersteller/{oem}",
    "kfzteile24": "https://www.kfzteile24.de/suche?search={oem}",
    "spareto": "https://spareto.com/search?q={oem}",
}
norm = lambda v: re.sub(r"[^A-Z0-9]", "", v.upper())
out = []
for oem, jp in PARTS:
    for name, tpl in SOURCES.items():
        url = tpl.format(oem=quote(oem), jp=quote(jp))
        rec = {"source": name, "oem": oem, "jp": jp, "url": url}
        try:
            r = requests.get(url, headers=H, timeout=25, allow_redirects=True)
            rec["status"] = r.status_code
            rec["final_url"] = r.url[:200]
            soup = BeautifulSoup(r.text, "html.parser")
            rec["title"] = (soup.title.get_text(" ", strip=True) if soup.title else "")[:120]
            text = norm(" ".join(soup.stripped_strings))
            rec["oem_hits"] = text.count(norm(oem))
            rec["jp_hits"] = text.count(norm(jp))
            links = []
            for a in soup.find_all("a", href=True):
                h = a["href"]
                if norm(oem) in norm(h) or norm(jp) in norm(h):
                    links.append(h[:160])
            rec["links_with_number"] = sorted(set(links))[:6]
            rec["bytes"] = len(r.text)
            rec["blocked_hint"] = bool(re.search(r"captcha|cf-chl|access denied|attention required|just a moment", r.text[:20000], re.I))
        except Exception as exc:
            rec["error"] = str(exc)[:160]
        out.append(rec)
Path(sys.argv[1]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
