"""ogi.yildiz.edu.tr üzerinden mevzuat dışındaki faydalı sayfaları ve ekleri indirir.

İndirilenler (ham hâliyle) veriseti/ogi.yildiz.edu.tr/ altına yazılır, her dosyanın
kaynak URL'si / başlığı / tarihi veriseti/kaynaklar.json içine kaydedilir.
Mevzuat klasöründeki elle indirilmiş dosyalar da mevzuat sayfasındaki linklerle
eşleştirilip manifest'e eklenir.

Kullanım:
    python scripts/scrape_site.py
"""
import json
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup

BASE = "https://ogi.yildiz.edu.tr"
ROOT = Path(__file__).resolve().parent.parent / "veriseti"
SITE_DIR = ROOT / "ogi.yildiz.edu.tr"
MANIFEST = ROOT / "kaynaklar.json"

# Tek sayfa olarak alınacaklar: (klasör, yol)
PAGES = [
    ("sayfalar", "/iletisim"),
    ("sayfalar", "/iletisim/hizli-erisim/formlar-ve-dilekceler"),
    ("sayfalar", "/iletisim/hizli-erisim/diploma-diploma-eki-ve-mezuniyete-iliskin-belgelerin-duzenlenme-islemleri"),
    ("sayfalar", "/birim-hakkinda/yapilan-isler"),
]
# Sayfadaki eklerin indirileceği klasörler: (klasör, yol, link filtresi)
ATTACHMENT_PAGES = [
    ("is akis surecleri", "/birim-hakkinda/akis-surecleri", None),
    # sadece güncel lisans akademik takvimi
    ("akademik takvim", "/akademik-takvim", r"2026-2027-ytu-egitim-ogretim-yili-akademik-takvimi"),
]
BILGILENDIRMELER = "/birim-hakkinda/hizli-erisim/bilgilendirmeler"
MEVZUAT = "/mevzuat"
FILE_RE = re.compile(r"\.(pdf|docx?|xlsx?)$", re.I)


def get(url):
    req = urllib.request.Request(urllib.parse.quote(url, safe=":/?=&%#+,()"), headers={"User-Agent": "Mozilla/5.0"})
    time.sleep(0.5)  # siteyi yormamak için
    return urllib.request.urlopen(req, timeout=60).read()


def soup(path, base=BASE):
    return BeautifulSoup(get(base + path).decode("utf-8"), "html.parser")


def abs_url(href, base=BASE):
    href = href.strip()
    if href.startswith("//"):
        return "https:" + href
    if href.startswith("/"):
        return base + href
    # www.kalite.yildiz.edu.tr sertifikası geçersiz, www'suz hâli çalışıyor
    return re.sub(r"^https?://(www\.)?", "https://", href)


def file_name(url):
    name = urllib.parse.unquote(urllib.parse.urlparse(url).path.rsplit("/", 1)[-1])
    return unicodedata.normalize("NFC", name)


def safe(name):
    name = unicodedata.normalize("NFC", name)
    return re.sub(r'[\\/:*?"<>|]+', "-", name).strip(" .")[:150]


def content_block(page):
    """Sayfanın asıl içerik alanını döndürür (menü, paylaş, önceki/sonraki hariç)."""
    block = page.select_one("#block-ytu-content")
    body = block.select_one(".row.other > .col-lg-9")  # haber/bilgilendirme sayfaları
    if body is None:
        body = block
        for x in body.select(".content-footer"):
            x.decompose()
    return body


def save_html(folder, title, url, body, date=None, site_dir=SITE_DIR):
    out = site_dir / folder / (safe(title) + ".html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"<html><head><meta charset='utf-8'><title>{title}</title></head><body>{body}</body></html>", encoding="utf-8")
    return out, {"baslik": title, "kaynak_url": url, "yayin_tarihi": date}


def download(folder, url, site_dir=SITE_DIR):
    out = site_dir / folder / safe(file_name(url))
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        return out
    # kalite sitesindeki eski yollar (login/sys/admin/subPages/img) bazen media/files altına taşınmış
    alt = re.sub(r"/login/sys/admin/subPages/img/", "/media/files/", url)
    for u in dict.fromkeys([url, alt]):
        try:
            out.write_bytes(get(u))
            return out
        except Exception as e:
            print("  ! indirilemedi:", u, e)
    return None


def page_files(body, pattern=None, base=BASE):
    for a in body.find_all("a", href=True):
        url = abs_url(a["href"], base)
        if FILE_RE.search(urllib.parse.urlparse(url).path) and (pattern is None or re.search(pattern, url)):
            yield a, url


def update_manifest(entries, prefix):
    """kaynaklar.json içinde sadece `prefix` ile başlayan (bu siteye ait) kayıtları yeniler."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    manifest = {k: v for k, v in manifest.items() if not k.startswith(prefix)}
    manifest.update(entries)
    MANIFEST.write_text(json.dumps(dict(sorted(manifest.items())), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(entries)} kayıt ({prefix}) -> {MANIFEST}")


def main():
    manifest = {}

    def add(path, meta):
        manifest[path.relative_to(ROOT).as_posix()] = meta
        print("  +", path.relative_to(ROOT))

    print("Sayfalar")
    for folder, path in PAGES:
        page = soup(path)
        title = page.find("h1").get_text(" ", strip=True)
        add(*save_html(folder, title, BASE + path, content_block(page)))

    print("Ekler")
    for folder, path, pattern in ATTACHMENT_PAGES:
        body = content_block(soup(path))
        for a, url in page_files(body, pattern):
            out = download(folder, url)
            if out is None:
                continue
            add(out, {"baslik": a.find_parent(["li", "p", "td"]).get_text(" ", strip=True) if a.find_parent(["li", "p", "td"]) else out.stem,
                      "kaynak_url": url, "sayfa_url": BASE + path})

    print("Bilgilendirmeler")
    listing = content_block(soup(BILGILENDIRMELER))
    nodes = []
    for a in listing.find_all("a", href=True):
        href = a["href"]
        if re.match(r"^(https://ogi\.yildiz\.edu\.tr)?/node/\d+$", href) and a.get_text(strip=True):
            if href not in [n[0] for n in nodes]:
                nodes.append((href, a.get_text(" ", strip=True)))
    for href, _ in nodes:
        page = soup(urllib.parse.urlparse(abs_url(href)).path)
        title = page.find("h1").get_text(" ", strip=True)
        t = page.select_one("#block-ytu-content time")
        date = t.get_text(strip=True) if t else None
        body = content_block(page)
        url = abs_url(href)
        add(*save_html("bilgilendirmeler", title, url, body, date))
        for a, furl in page_files(body):
            out = download("bilgilendirmeler/ekler", furl)
            if out is None:
                continue
            add(out, {"baslik": out.stem, "kaynak_url": furl, "sayfa_url": url, "yayin_tarihi": date})

    print("Mevzuat eşleştirme")
    body = content_block(soup(MEVZUAT))
    links = {}
    for a, url in page_files(body):
        links[file_name(url).casefold()] = (url, a.find_parent(["p", "li"]).get_text(" ", strip=True) if a.find_parent(["p", "li"]) else None)
    for f in sorted((SITE_DIR / "mevzuat").rglob("*")):
        if not f.is_file():
            continue
        key = unicodedata.normalize("NFC", f.name).casefold()
        url, text = links.get(key, (None, None))
        if url is None:  # dosya adı farklı kaydedilmişse ilk 6 karakter (ör. "DD-125") ile dene
            code = re.match(r"^(DD|YÖ|YO)-?\s?\d+", unicodedata.normalize("NFC", f.name), re.I)
            for k, v in links.items():
                if code and k.startswith(code.group(0).casefold()):
                    url, text = v
                    break
        if url is None and f.name == "8.5.15812.doc":
            url = "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=15812&MevzuatTur=8&MevzuatTertip=5"
        meta = {"baslik": f.stem, "kaynak_url": url, "sayfa_url": BASE + MEVZUAT}
        if url is None:
            print("  ! kaynak bulunamadı:", f.name)
        manifest[f.relative_to(ROOT).as_posix()] = meta

    sss = SITE_DIR / "sikca sorulan sorular" / "sss.jsonl"
    if sss.exists():
        manifest[sss.relative_to(ROOT).as_posix()] = {
            "baslik": "Sıkça Sorulan Sorular",
            "kaynak_url": BASE + "/birim-hakkinda/hizli-erisim/sikca-sorulan-sorular",
        }

    update_manifest(manifest, "ogi.yildiz.edu.tr/")


if __name__ == "__main__":
    main()
