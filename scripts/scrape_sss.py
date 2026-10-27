"""ogi.yildiz.edu.tr Sıkça Sorulan Sorular sayfasını çekip txt + jsonl olarak kaydeder.

Kullanım:
    python scripts/scrape_sss.py
"""
import json
import re
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup

URL = "https://ogi.yildiz.edu.tr/birim-hakkinda/hizli-erisim/sikca-sorulan-sorular"
OUT_DIR = Path(__file__).resolve().parent.parent / "veriseti" / "ogi.yildiz.edu.tr" / "sikca sorulan sorular"


def clean(el):
    # <br>, <li>, <p> sınırlarını satır sonu olarak koru
    for br in el.find_all("br"):
        br.replace_with("\n")
    for li in el.find_all("li"):
        li.insert_before("\n- ")
    for a in el.find_all("a", href=True):
        href = a["href"]
        if href.startswith("/"):
            href = "https://ogi.yildiz.edu.tr" + href
        text = a.get_text(" ", strip=True)
        norm = lambda u: re.sub(r"^https?://(www\.)?", "", u).rstrip("/")
        if href and norm(href) not in norm(text):
            a.replace_with(f"{text} ({href})")
    text = el.get_text("\n")
    text = text.replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in text.splitlines()]
    text = "\n".join(l for l in lines if l)
    # "-" tek başına kalmışsa sonraki satırla birleştir
    text = re.sub(r"^-\n", "- ", text, flags=re.M)
    # tek maddelik listede madde işaretine gerek yok
    if text.startswith("- ") and len(re.findall(r"^- ", text, flags=re.M)) == 1:
        text = text[2:]
    return text.strip()


def main():
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
    soup = BeautifulSoup(html, "html.parser")

    records = []
    for details in soup.select(".ytu-sss details"):
        category = clean(details.find("summary"))
        for acc in details.select(".accordion"):
            q = acc.select_one(".accordion__question")
            a = acc.select_one(".accordion__answer")
            if not q or not a:
                continue
            records.append({"kategori": category, "soru": clean(q), "cevap": clean(a), "kaynak": URL})

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with open(OUT_DIR / "sss.jsonl", "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    with open(OUT_DIR / "sss.txt", "w", encoding="utf-8") as f:
        current = None
        for r in records:
            if r["kategori"] != current:
                current = r["kategori"]
                f.write(f"\n### {current}\n\n")
            f.write(f"Soru: {r['soru']}\nCevap: {r['cevap']}\n\n")

    print(f"{len(records)} soru-cevap, {len({r['kategori'] for r in records})} kategori -> {OUT_DIR}")


if __name__ == "__main__":
    main()
