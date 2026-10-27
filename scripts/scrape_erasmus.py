"""erasmus.yildiz.edu.tr (Erasmus+ Program Birimi) öğrenci hareketliliği sayfalarını ve eklerini indirir.

Site /sayfa/<bölüm>/<başlık>/<id> yapısındadır; ana menüdeki öğrenci bölümlerinden başlanarak
site içi bağlantılar taranır. Alınmayanlar: personel hareketliliği, haberler, İngilizce sürüm,
geçmiş yılların hibe/yerleştirme sonuç listeleri (eski bilgi ve öğrenci listeleri içerir) ve
bölüm anlaşma sayfalarındaki partner üniversite dosyaları (yüzlerce ders kataloğu; link ağacında yer alır).

Kullanım:
    python scripts/scrape_erasmus.py
"""
import hashlib
import re
import urllib.parse

from scrape_site import ROOT, download, file_name, save_html, soup, update_manifest

HOST = "erasmus.yildiz.edu.tr"
BASE = f"https://{HOST}"
SITE_DIR = ROOT / HOST
START = ["/sayfa/21/1", "/sayfa/23/3", "/sayfa/33/5", "/sayfa/24/4", "/sayfa/32/12", "/sayfa/6",
         "/sayfa/7/SSS-FAQ/807"]
SKIP_PAGE = re.compile(r"/en(/|$)|/haberler|/mansetler|personel|/sayfa/22/|hibe-sonu|hibe-listeleri|yerleştirme|"
                       r"akademik-yılı-hibe", re.I)
# Metni alınıp ekleri alınmayan sayfalar: bölüm/fakülte anlaşmaları ve partner üniversite tanıtımları
# (dış kurum belgeleri, link ağacında yer alır), koordinatör/personel rehberleri
NO_FILES_PAGE = re.compile(r"FAKÜLTESİ---Faculty|BAĞLI-BÖLÜMLER|ICM-ANLAŞMALARI|Fact-Sheet|"
                           r"Faaliyetlere-ait-Süreçler", re.I)
FILE_RE = re.compile(r"\.(pdf|docx?|xlsx?)$", re.I)
SKIP_FILES = {
    "2025-2026 erasmus sınav sonuçları.pdf",  # öğrenci numarası ve maskeli TC kimlik numarası içerir
    # Ulusal Ajans el kitaplarının eski yılları; güncel: ka131 el kitabı 2026, ka171 el kitabı 2026
    "2021 erasmus Uygulama El Kitabı-V2-01_02_2022.pdf", "2022 Yılı Uygulama El Kitabı.pdf",
    "01_ 2023 Uygulama El Kitabı.pdf", "Uygulama El Kitabı 2024-V3.pdf", "2025 erasmus Uygulama El Kitabı.pdf",
    "2023 Dönemi KA171 Uygulama El Kitabı.pdf", "erasmus ka171 el kitabı 2024.pdf", "KA171 el kitabı 2025.pdf",
    # eski yılların oryantasyon sunumları ve çağrı metni; güncel: 2026-2027
    "Erasmus+ Sunum 2023-2024 Giden Öğrenim Oryantasyon Sunumu (güncellenmiş).pdf",
    "Yıldız Teknik Üniversitesi Erasmus+ Sunum 2024-2025 giden öğrenim oryantasyon sunumu.pdf",
    "Erasmus+ Sunum 2025-2026 giden öğrenim oryantasyon sunumu.pdf",
    "2023-2024 Erasmus+ ka131 öğrenci başvuru çağrı metni(1).pdf",
    # birebir aynı kopyalar
    "Erasmus+ Ogrenci Beyannamesi(2)(2)(1).pdf", "OLA öğrenci rehberi(3).pdf",
    "FR-1293-ICM-Student Agreement-Learning Agreement(2).docx",
    # personel ve kurumlar arası anlaşma süreçleri
    "İA-005-Erasmus Gelen Personel İş Akışı.pdf", "İA-006-Erasmus Giden Personel İş Akışı.pdf",
    "İA-013-Erasmus İkili Anlaşmaları İş Akışı.pdf", "iia_en.pdf",
}
MAX_PAGES = 200


def norm(href):
    u = urllib.parse.urljoin(BASE + "/", href.strip()).split("#")[0]
    return urllib.parse.unquote(u).rstrip("/")


def main():
    entries, queue, visited, hashes = {}, [BASE + p for p in START], set(), set()
    while queue and len(visited) < MAX_PAGES:
        url = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        page = soup(url[len(BASE):], BASE)
        body = page.select_one(".page-content")
        if body is None:
            continue
        for a in page.find_all("a", href=True):
            u = norm(a["href"])
            if u.startswith(BASE + "/sayfa/") and not SKIP_PAGE.search(u) and u not in visited:
                queue.append(u)
        text = re.sub(r"\s+", " ", body.get_text(" ", strip=True))
        digest = hashlib.sha1(text.encode()).hexdigest()
        if len(text) < 80 or digest in hashes:  # boş menü sayfası ya da farklı adresle tekrar eden sayfa
            continue
        hashes.add(digest)
        title_el = page.select_one(".page-bar-title")
        title = title_el.get_text(" ", strip=True) if title_el else url.rsplit("/", 2)[-2].replace("-", " ")
        out, meta = save_html("sayfalar", title, url, body, site_dir=SITE_DIR)
        if out.relative_to(ROOT).as_posix() in entries:  # aynı başlıklı farklı sayfa
            out, meta = save_html("sayfalar", f"{title} ({url.rsplit('/', 1)[-1]})", url, body, site_dir=SITE_DIR)
        entries[out.relative_to(ROOT).as_posix()] = meta
        print("  +", out.relative_to(ROOT))
        if NO_FILES_PAGE.search(url):
            continue
        for a in body.find_all("a", href=True):
            f = norm(a["href"])
            if (f.startswith(BASE) and FILE_RE.search(urllib.parse.urlparse(f).path)
                    and file_name(f) not in SKIP_FILES):
                out = download("ekler", f, SITE_DIR)
                if out and out.relative_to(ROOT).as_posix() not in entries:
                    text = a.get_text(" ", strip=True)
                    entries[out.relative_to(ROOT).as_posix()] = {
                        "baslik": text if 3 < len(text) <= 90 and not re.search(r"tıkla|burada|here", text, re.I)
                        else file_name(f).rsplit(".", 1)[0],
                        "kaynak_url": f, "sayfa_url": url}
                    print("  +", out.relative_to(ROOT))
    print(f"{len(visited)} sayfa tarandı")
    update_manifest(entries, f"{HOST}/")


if __name__ == "__main__":
    main()
