"""ce.yildiz.edu.tr (Bilgisayar Mühendisliği) verileri.

ce.yildiz.edu.tr içeriği tarayıcıda bir API'den yüklendiği için sayfalar otomatik çekilemiyor; belgeler
veriseti/ce.yildiz.edu.tr/ altına elle indirilir. Bu script:
- elle indirilen dosyaları kaynaklar.json'a kaydeder (kaynak sayfaları SOURCES ile verilir),
- bölümün ara/bitirme projesi sitesini (Google Sites) sade HTML olarak kaydeder,
- tarayıcıdan "Web sayfası, tamamı" olarak kaydedilen SSS sayfasından (sss/*.html) soru-cevapları çıkarır.

Kullanım:
    python scripts/scrape_ce.py
"""
import html
import json
import re
import unicodedata

from bs4 import BeautifulSoup

from scrape_sss import clean
from scrape_site import ROOT, get, update_manifest

HOST = "ce.yildiz.edu.tr"
SITE_DIR = ROOT / HOST
PROJECTS_SITE = "https://sites.google.com/view/ytuceprojeler"
SSS_URL = f"https://{HOST}/siklikla-sorulan-sorular"
# Elle indirilen dosyaların alındığı sayfalar (klasör -> sayfa; adresler sitenin menüsünden)
SOURCES = {
    "ara_bitirme": PROJECTS_SITE,
    "staj belgeleri": f"https://{HOST}/genel-sayfa/tr/6101be266e7d0a23894f3bf8/staj-belgeleri",
    "ders programları": f"https://{HOST}/genel-sayfa/tr/6101be266e7d0a23894f3bf8/ders-programlari",
    "çok disiplinli tasarım projesi": f"https://{HOST}/genel-sayfa/tr/6101be266e7d0a23894f3bf8/cdtp",
    "sss": SSS_URL,
}
# Doğrudan bağlantısı bilinen dosyalar (dosya adı -> kaynak_url); diğerlerinde yalnızca sayfa_url kaydedilir
FILE_URLS = {
    "EEF+Staj+Uygulama+İlkeleri_07_2023 - Kopya-e1d25e71-ecbf-434c-ad23-c14ef8c76edd.pdf":
        f"https://{HOST}:8080/content-images/62bc056f2cf4630012f603d0/EEF+Staj+Uygulama+%C4%B0lkeleri_07_2023%20-%20Kopya-e1d25e71-ecbf-434c-ad23-c14ef8c76edd.pdf",
    "Staj Yönergesi Ek Belgeler-f185095e-012e-4651-b1c7-86d8da07f751.pdf":
        f"https://{HOST}:8080/content-images/62bc056f2cf4630012f603d0/Staj%20Y%C3%B6nergesi%20Ek%20Belgeler-f185095e-012e-4651-b1c7-86d8da07f751.pdf",
    "Adım Adım Staj İşlemleri_25 Ocak_2026-ffdd598f-e268-4a69-a7c9-fc568f6f6d5d.pdf":
        f"https://{HOST}:8080/content-images/666ae9422cf4630012004481/Ad%C4%B1m%20Ad%C4%B1m%20Staj%20%C4%B0%C5%9Flemleri_25%20Ocak_2026-ffdd598f-e268-4a69-a7c9-fc568f6f6d5d.pdf",
    # proje sitesindeki "Proje raporlarında bölüm olarak olması gerekenler" tablosu
    "ara_bitirme_yeni_rapor_bulunması_gerekenler.html":
        "https://docs.google.com/spreadsheets/d/e/2PACX-1vTKVzzlNrhIvZ12p434GKwlywDvpnlk5OKUCF9FbSM5CP_UbGBudSGpy9omeTvcknNTmSJq1Yfi9X1x/pubhtml",
}
# Dosya adlarının sonundaki ce sitesi dosya kimliği: "...-d3d3b1d7-f832-4065-a981-d95a2b341f93"
UUID_SUFFIX = re.compile(r"(-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})+")


def google_site():
    """Google Sites sayfası metni çok sayıda <span> parçasına bölünmüş hâlde verir; paragraflar birleştirilir."""
    page = BeautifulSoup(get(PROJECTS_SITE).decode("utf-8"), "html.parser")
    main = page.body  # role="main" sadece başlık bölümünü kapsıyor, içerik kardeş bölümlerde
    for x in main.find_all(["script", "style", "nav", "header", "footer"]):
        x.decompose()
    blocks = []
    for el in main.find_all(["p", "h1", "h2", "h3", "li"]):
        # metin parçaları birleştirilir, bağlantılar <a> olarak korunur
        parts = []
        for node in el.descendants:
            if getattr(node, "name", None) == "a" and node.get("href"):
                parts.append(f'<a href="{html.escape(node["href"])}">{html.escape(node.get_text("", strip=True))}</a>')
            elif isinstance(node, str) and not node.find_parent("a"):
                parts.append(html.escape(node))
        inner = re.sub(r"\s+", " ", "".join(parts)).strip()
        if inner and (not blocks or blocks[-1][1] != inner):
            blocks.append(("h2" if el.name.startswith("h") else "p", inner))
    body = "\n".join(f"<{t}>{x}</{t}>" for t, x in blocks)
    out = SITE_DIR / "ara_bitirme" / "YTUCE Projeler.html"
    out.write_text(f"<html><head><meta charset='utf-8'><title>YTUCE Projeler</title></head><body>{body}</body></html>",
                   encoding="utf-8")
    return out


def saved_sss():
    """Kaydedilmiş SSS sayfası: her soru bir .box bloğu (.box__header__title + cevap)."""
    pages = sorted((SITE_DIR / "sss").glob("*.html"))
    if not pages:
        return None, None
    page = BeautifulSoup(pages[0].read_text(encoding="utf-8"), "html.parser")
    records = []
    for box in page.select(".box"):
        q = box.select_one(".box__header__title")
        if q is None:
            continue
        question = clean(q)
        if not question.endswith("?"):  # sayfadaki "Tarihimiz", "Sky Lab" gibi tanıtım kutuları
            continue
        box.select_one(".box__header").decompose()
        answer = clean(box)
        if question and answer:
            records.append({"kategori": None, "soru": question, "cevap": answer, "kaynak": SSS_URL})
    out = SITE_DIR / "sikca sorulan sorular"
    out.mkdir(exist_ok=True)
    with open(out / "sss.jsonl", "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(out / "sss.txt", "w", encoding="utf-8") as f:
        for r in records:
            f.write(f"Soru: {r['soru']}\nCevap: {r['cevap']}\n\n")
    print(f"  + SSS: {len(records)} soru-cevap")
    return out / "sss.jsonl", pages[0]


def main():
    entries = {}
    sss, saved_page = saved_sss()
    if sss:
        entries[sss.relative_to(ROOT).as_posix()] = {"baslik": "Sıklıkla Sorulan Sorular", "kaynak_url": SSS_URL}
        # kaydedilmiş sayfa bilgi tabanına girmez; menüsündeki bağlantılar link ağacında kullanılır
        entries[saved_page.relative_to(ROOT).as_posix()] = {"baslik": "Bilgisayar Mühendisliği Bölümü", "kaynak_url": SSS_URL}
    out = google_site()
    entries[out.relative_to(ROOT).as_posix()] = {"baslik": "YTÜ-CE BLM3010 Bilgisayar Projesi ve BLM9000 Bitirme Çalışması",
                                                 "kaynak_url": PROJECTS_SITE}
    for f in sorted(SITE_DIR.rglob("*")):
        rel = f.relative_to(ROOT).as_posix()
        if not f.is_file() or rel in entries or f.parent.name.endswith("_files") or "sikca sorulan sorular" in rel:
            continue
        folder = f.relative_to(SITE_DIR).parts[0]
        title = UUID_SUFFIX.sub("", f.stem).replace("+", " ").replace("_", " ")
        title = re.sub(r"\s*\(\d+\)$|\.docx$| - Kopya", "", title).strip()
        entries[rel] = {"baslik": title, "kaynak_url": FILE_URLS.get(unicodedata.normalize("NFC", f.name)),
                        "sayfa_url": SOURCES.get(folder, f"https://{HOST}")}
        print("  +", rel, "|", title)
    update_manifest(entries, f"{HOST}/")


if __name__ == "__main__":
    main()
