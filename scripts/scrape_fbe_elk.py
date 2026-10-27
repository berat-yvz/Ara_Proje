"""fbe.yildiz.edu.tr (Fen Bilimleri Enstitüsü) ve elk.yildiz.edu.tr (Elektrik-Elektronik Fakültesi)
sayfalarını ve eklerini indirir.

İndirilenler veriseti/<site>/ altına yazılır, kaynak bilgileri veriseti/kaynaklar.json'a eklenir.
kalite.yildiz.edu.tr'ye giden bağlantılar, yürürlükten kalkmış belgeler (fbe /mevzuat/arsiv),
doldurulacak şablonlar ve kişisel bilgi içeren sayfalar (akran danışmanları vb.) alınmaz.

Kullanım:
    python scripts/scrape_fbe_elk.py
"""
import json
import re
import urllib.parse

from scrape_sss import clean
from scrape_site import ROOT, abs_url, content_block, download, file_name, get, page_files, safe, save_html, soup, update_manifest

# Ek dosyası olarak alınmayacaklar: Word/LaTeX şablonları, değişiklik raporları, EYK kararları, jüri listeleri
SKIP_FILE = re.compile(r"sablon|template|degisiklik|değişiklik|eyk|karar|juri|jüri", re.I)
# Sadece öğretim üyelerini ilgilendiren OBS kılavuzları
SKIP_GUIDE = re.compile(r"ders.?acma|not.?giri|paylastirma", re.I)
# Farklı sayfalardan bağlanan aynı belgenin eski sürümleri (PDF oluşturulma tarihine göre)
OUTDATED = {
    "Lisansüstü Başvuru Kılavuzu(1).pdf",  # 12/2025; güncel: lisansustu-basvuru-kilavuzu__9.pdf (06/2026)
    "Sıkça Yapılan Hatalar(3).pdf",  # 10/2024; güncel: Sıkça Yapılan Hatalar 24 02 2025.pdf
    "Mezuniyet Akış Şeması(12).pdf",  # 10/2024, fontu bozuk; güncel: Mezuniyet Akış Şeması(16).pdf (09/2025)
}
# Bağlantı metninden anlamlı başlık çıkmayan ekler (başlıklar belgenin kendisinden alındı)
TITLES = {
    "ytu_ogrenci_rehberi_tr.pdf": "YTÜ Öğrenci Rehberi",
    "ytu-fbe-gre-ales-donusumu.pdf": "ALES-GRE Dönüşüm Tablosu",
    "tum-anabilim-dallari-egitim-mufredati-2.xlsx": "Tüm Anabilim Dalları Eğitim Müfredatı",
    "kilavuz(1).pdf": "YÖK Lisansüstü Tezlerin Elektronik Ortamda Toplanması, Düzenlenmesi ve Erişime Açılmasına İlişkin Yönerge",
    "lisansustu-basvuru-kilavuzu__9.pdf": "Lisansüstü Başvuru Kılavuzu",
    "Latex Büyük İ harfi Sorununun Çözümü.docx": "LaTeX Büyük İ Harfi Sorununun Çözümü",
}

SITES: dict[str, dict] = {
    "fbe.yildiz.edu.tr": {
        # (klasör, yol): sayfa metni + sayfadaki aynı siteye ait ekler
        "pages": [
            ("sayfalar", "/aday-ogrenci/genel-basvuru-bilgileri"),
            ("sayfalar", "/iletisim/hizli-erisim/lisansustu-basvuru"),
            ("sayfalar", "/aday-ogrenci/lisansustu-programlara-yatay-gecis"),
            # program listeleri; başlıkları program tanım sayfalarıyla aynı olduğundan ayrı adla kaydedilir
            ("sayfalar", "/lisansustu-programlar/tezsiz-yuksek-lisans", "Tezsiz Yüksek Lisans Programları Listesi"),
            ("sayfalar", "/lisansustu-programlar/tezli-yuksek-lisans", "Tezli Yüksek Lisans Programları Listesi"),
            ("sayfalar", "/lisansustu-programlar/doktora", "Doktora Programları Listesi"),
            ("sayfalar", "/tezsiz-yuksek-lisans"),
            ("sayfalar", "/tezli-yuksek-lisans"),
            ("sayfalar", "/doktora"),
            ("sayfalar", "/mezuniyet/mezuniyet-basvurusu"),
            ("sayfalar", "/node/27690"),  # mezuniyet takvimi
            ("sayfalar", "/node/27693"),  # mezuniyet yayın şartları
            ("sayfalar", "/mezuniyet/tez-yazim-kurallari"),
            ("sayfalar", "/mezuniyet/tez-benzerlik-kontrolu"),
            ("sayfalar", "/mezuniyet/tez-sablon-kontrolu"),
            ("sayfalar", "/lisansustu-ogrenci/belge-talebi"),
            ("sayfalar", "/lisansustu-ogrenci/formlar"),
            ("sayfalar", "/lisansustu-ogrenci/erasmus-ogrenim-hareketliligi"),
            ("sayfalar", "/iletisim/hizli-erisim/egitim-mufredati"),
            ("sayfalar", "/iletisim"),
        ],
        # (klasör, yol): sadece ekler alınır (sayfanın kendisi bağlantı listesinden ibaret)
        "attachments": [
            ("akademik takvim", "/iletisim/hizli-erisim/akademik-takvim"),
            ("kilavuzlar", "/iletisim/hizli-erisim/lisansustu-surec-kilavuzlari"),
        ],
        # mevzuat sayfaları: belge ya PDF eki ya da dış bağlantı (Resmî Gazete, mevzuat.gov.tr)
        "mevzuat": [
            "/mevzuat/ytu-lisansustu-egitim-ve-ogretim-yonetmeligi-uygulama-usul-ve-esaslari-2026",
            "/mevzuat/tezsiz-yuksek-lisans-programlari-donem-projesi-esaslari-2026",
            "/mevzuat/fbe-lisansustu-yonetmeligi-2024",
            "/mevzuat/yok-lisansustu-yonetmeligi-2016",
            "/mevzuat/doktora-tezinin-bilimsel-makalelerden-olusma-esaslari-2021",
            "/mevzuat/tez-orijinallik-raporu-intihal-esaslari-2019",
            "/mevzuat/tezlerin-elektronik-ortam-islemleri",
        ],
    },
    "elk.yildiz.edu.tr": {
        "pages": [("sayfalar", "/iletisim")],
        "attachments": [],
        "mevzuat": [],
        "sss": "/sss",
        # öğrenci rehberi yildiz.edu.tr üzerinde duruyor
        "external_files": [("ekler", "/ogrenci-rehberi", r"ytu_ogrenci_rehberi_tr\.pdf$")],
    },
}


GENERIC_LINK = re.compile(r"tıklayınız|linkteki|görüntüle|dosyasını aç|^\W*$", re.I)


def link_title(a, fallback):
    """Ek dosyasının başlığı; link metni "tıklayınız" gibi genel bir ifadeyse çevresindeki metinden çıkarılır."""
    name = file_name(a["href"])
    if name in TITLES:
        return TITLES[name]
    text = re.sub(r"[^\w\s'’\"“”().,:;/&+-]", "", a.get_text(" ", strip=True)).strip()
    if not GENERIC_LINK.search(text) and len(text) <= 90:
        return text
    context = a.find_parent(["p", "li", "td", "div"])
    context = context.get_text(" ", strip=True) if context else ""
    quoted = re.search(r"[\"“]([^\"”]{5,90})[\"”]", context)
    if quoted:
        return quoted.group(1)
    context = re.sub(r"\s*(ulaşmak |erişmek )?için\s+tıklayınız\.?|\s*tıklayınız\.?", "", context).strip(" .:")
    return context if 5 <= len(context) <= 90 else fallback


def mevzuat_gov_doc(url):
    """mevzuat.gov.tr görüntüleme bağlantısını indirilebilir .doc adresine çevirir."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    no, tur, tertip = q["MevzuatNo"][0], q["MevzuatTur"][0], q["MevzuatTertip"][0]
    return f"https://www.mevzuat.gov.tr/MevzuatMetin/yonetmelik/{tur}.{tertip}.{no}.doc"


def resmi_gazete_htm(url, title, site_dir, page_url):
    """Resmî Gazete metni Word'den dışa aktarılmış, Windows-1254 kodlamalı bir HTML'dir ve metni satır satır
    bir düzen tablosunda verir. Olduğu gibi .htm olarak saklanır; prepare_office.py Word ile .docx'e çevirir."""
    out = site_dir / "mevzuat" / (safe(title) + ".htm")
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists():
        out.write_bytes(get(url))
    return out, {"baslik": title, "kaynak_url": url, "sayfa_url": page_url}


def scrape_sss(base, path, site_dir):
    """Bootstrap accordion biçimindeki SSS sayfası -> sss.jsonl + sss.txt"""
    page = content_block(soup(path, base))
    records = []
    for item in page.select(".accordion-item"):
        q, a = item.select_one(".accordion-button"), item.select_one(".accordion-body")
        if q and a:
            records.append({"kategori": None, "soru": clean(q), "cevap": clean(a), "kaynak": base + path})
    out = site_dir / "sikca sorulan sorular"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "sss.jsonl", "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(out / "sss.txt", "w", encoding="utf-8") as f:
        for r in records:
            f.write(f"Soru: {r['soru']}\nCevap: {r['cevap']}\n\n")
    print(f"  + SSS: {len(records)} soru-cevap")
    return out / "sss.jsonl"


def main():
    for host, cfg in SITES.items():
        base, site_dir = f"https://{host}", ROOT / host
        entries, seen = {}, set()  # seen: aynı dosya birden çok sayfadan bağlanıyorsa bir kez alınır

        def add(path, meta):
            entries[path.relative_to(ROOT).as_posix()] = meta
            seen.add(meta["kaynak_url"])
            print("  +", path.relative_to(ROOT))

        def attachments(body, folder, page_url):
            for a, url in page_files(body, base=base):
                name = file_name(url)
                if (url in seen or urllib.parse.urlparse(url).netloc != host or name in OUTDATED
                        or SKIP_FILE.search(name) or SKIP_GUIDE.search(name)):
                    continue
                out = download(folder, url, site_dir)
                if out:
                    add(out, {"baslik": link_title(a, out.stem), "kaynak_url": url, "sayfa_url": page_url})

        print(f"### {host}")
        for path in cfg["mevzuat"]:
            page = soup(path, base)
            title = page.find("h1").get_text(" ", strip=True)
            body = content_block(page)
            files = [(a, u) for a, u in page_files(body, base=base) if not SKIP_FILE.search(file_name(u))]
            if files:  # belge sitede PDF olarak duruyor
                for a, url in files[:1]:
                    out = download("mevzuat", url, site_dir)
                    if out:
                        add(out, {"baslik": title, "kaynak_url": url, "sayfa_url": base + path})
                continue
            link = next((abs_url(a["href"], base) for a in body.find_all("a", href=True)
                         if re.search(r"resmigazete\.gov\.tr|mevzuat\.gov\.tr", a["href"])), None)
            if link and "resmigazete" in link:
                add(*resmi_gazete_htm(link, title, site_dir, base + path))
            elif link:
                out = download("mevzuat", mevzuat_gov_doc(link), site_dir)
                if out:
                    add(out, {"baslik": title, "kaynak_url": link, "sayfa_url": base + path})
            else:
                print("  ! belge bulunamadı:", path)

        for folder, path, *title_override in cfg["pages"]:
            page = soup(path, base)
            title = title_override[0] if title_override else page.find("h1").get_text(" ", strip=True)
            body = content_block(page)
            add(*save_html(folder, title, base + path, body, site_dir=site_dir))
            attachments(body, "ekler", base + path)

        for folder, path in cfg["attachments"]:
            attachments(content_block(soup(path, base)), folder, base + path)

        for folder, path, pattern in cfg.get("external_files", []):
            body = content_block(soup(path, base))
            for a, url in page_files(body, pattern, base=base):
                out = download(folder, url, site_dir)
                if out:
                    add(out, {"baslik": link_title(a, out.stem), "kaynak_url": url, "sayfa_url": base + path})

        if cfg.get("sss"):
            out = scrape_sss(base, cfg["sss"], site_dir)
            entries[out.relative_to(ROOT).as_posix()] = {"baslik": "Sıkça Sorulan Sorular", "kaynak_url": base + cfg["sss"]}

        update_manifest(entries, f"{host}/")


if __name__ == "__main__":
    main()
