"""Sitelerin link ağacını veriseti/linkler.json olarak oluşturur.

Amaç: chatbot cevabı bilgi tabanında bulamadığında ya da bir belgenin/formun/kılavuzun nereden
alınacağı sorulduğunda ilgili sayfanın veya dosyanın bağlantısını verebilmesi.

Ağaç yapısı: site -> menü sayfaları (sitenin ana menüsünden) -> sayfadaki dosya / sayfa / dış bağlantılar.
Her düğüm: {baslik, url, tur, aciklama?, bilgi_tabaninda?, cocuklar?}
  tur: site | menu | sayfa | dosya | dis_baglanti | eposta
  bilgi_tabaninda: bağlantının içeriği belgeler.jsonl'da varsa true (chatbot önce oradan cevaplar)

Drupal siteleri (ogi, fbe, elk) için menü ve menü sayfaları siteden okunur; erasmus ve ce için
scrape script'lerinin kaydettiği sayfalar kullanılır.

Kullanım:
    python scripts/build_link_tree.py
"""
import datetime as dt
import json
import re
import unicodedata
import urllib.parse

from bs4 import BeautifulSoup

from scrape_site import ROOT, content_block, soup

OUT = ROOT / "linkler.json"
DRUPAL_SITES = ["ogi.yildiz.edu.tr", "fbe.yildiz.edu.tr", "elk.yildiz.edu.tr"]
SITE_TITLES = {
    "ogi.yildiz.edu.tr": "Öğrenci İşleri Daire Başkanlığı",
    "fbe.yildiz.edu.tr": "Fen Bilimleri Enstitüsü (lisansüstü)",
    "elk.yildiz.edu.tr": "Elektrik-Elektronik Fakültesi",
    "erasmus.yildiz.edu.tr": "Erasmus+ Program Birimi",
    "ce.yildiz.edu.tr": "Bilgisayar Mühendisliği Bölümü",
}
FILE_RE = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|zip)$", re.I)
DOC_HOSTS = ("drive.google.com", "docs.google.com")  # Google Drive/Docs bağlantıları dosya sayılır
SKIP_LINK = re.compile(r"^(#|javascript:|tel:)|sharer|share\?|intent/tweet|shareArticle|/en(/|$)|"
                       r"facebook\.com|instagram\.com|twitter\.com|x\.com/|linkedin\.com|youtube\.com", re.I)
GENERIC = re.compile(r"^(tıklayınız\.?|buradan|burada|here|link|linkten|\.|📄.*|görüntüle|.)$", re.I)


def nfc(s):
    return unicodedata.normalize("NFC", s or "")


def clean(s):
    s = "".join(c for c in nfc(s) if unicodedata.category(c) != "So")  # 📄 gibi simgeler
    return re.sub(r"\s+", " ", s).strip()


def link_type(url, host):
    p = urllib.parse.urlparse(url)
    if url.startswith("mailto:"):
        return "eposta"
    if FILE_RE.search(p.path) or p.netloc in DOC_HOSTS:
        return "dosya"
    return "sayfa" if p.netloc.removeprefix("www.") == host else "dis_baglanti"


def describe(a):
    """Bağlantı metni; "tıklayınız" gibi genelse çevresindeki cümle."""
    text = clean(a.get_text(" "))
    parent = a.find_parent(["p", "li", "td", "div"])
    context = clean(parent.get_text(" ")) if parent else ""
    if text and not GENERIC.match(text) and len(text) <= 120:
        return text, (context if context != text and len(context) <= 300 else None)
    return (context[:160] if context else text), None


def page_links(body, page_url, host, kb_urls):
    nodes, seen = [], set()
    for a in body.find_all("a", href=True):
        href = a["href"].strip()
        if SKIP_LINK.search(href):
            continue
        url = urllib.parse.urljoin(page_url, href).split("#")[0]
        url = re.sub(r"^http://", "https://", url)
        if url in seen or url.rstrip("/") == page_url.rstrip("/"):
            continue
        seen.add(url)
        title, context = describe(a)
        if not title:
            continue
        node = {"baslik": title, "url": url, "tur": link_type(url, host)}
        if context:
            node["aciklama"] = context
        if url in kb_urls:
            node["bilgi_tabaninda"] = True
        nodes.append(node)
    return nodes


def menu_tree(ul, base):
    """Drupal ana menüsü (nav.ymh__nav) -> iç içe düğümler"""
    nodes = []
    for li in ul.find_all("li", recursive=False):
        a = li.find("a", href=True)
        title = clean(a.get_text(" ")) if a else clean(li.find(string=True))
        url = urllib.parse.urljoin(base + "/", a["href"]) if a and a["href"].strip() else None
        node = {"baslik": title, "url": url, "tur": "menu"}
        sub = li.find("ul")
        if sub:
            node["cocuklar"] = menu_tree(sub, base)
        if title and not (url and SKIP_LINK.search(url)):
            nodes.append(node)
    return nodes


def walk(nodes):
    for n in nodes:
        yield n
        yield from walk(n.get("cocuklar", []))


def drupal_site(host, kb_urls, saved_pages):
    base = f"https://{host}"
    home = soup("/", base)
    tree = menu_tree(home.select_one("nav.ymh__nav > ul"), base)
    menu_urls = set()
    for node in list(walk(tree)):  # liste: aşağıda eklenen sayfa bağlantıları gezilmesin
        url = node["url"]
        if not url or urllib.parse.urlparse(url).netloc != host or url in menu_urls:
            continue
        menu_urls.add(url)
        node["tur"] = "sayfa"
        if url in kb_urls:
            node["bilgi_tabaninda"] = True
        try:
            body = content_block(soup(urllib.parse.urlparse(url).path, base))
        except Exception as e:  # menüde kırık bağlantı
            print("  ! okunamadı:", url, e)
            continue
        links = page_links(body, url, host, kb_urls)
        if links:
            node.setdefault("cocuklar", []).extend(links)
    # menüde olmayan ama kaydedilmiş sayfalar (ör. ogi bilgilendirmeleri, fbe mezuniyet takvimi)
    others = []
    for url, (title, body) in saved_pages.get(host, {}).items():
        if url not in menu_urls:
            node = {"baslik": title, "url": url, "tur": "sayfa", "bilgi_tabaninda": url in kb_urls}
            links = page_links(body, url, host, kb_urls)
            if links:
                node["cocuklar"] = links
            others.append(node)
    if others:
        tree.append({"baslik": "Diğer sayfalar", "url": None, "tur": "menu", "cocuklar": others})
    return tree


def erasmus_site(kb_urls, saved_pages):
    """Erasmus sitesinde iç içe menü yok; sayfalar adresteki bölüm adına göre gruplanır."""
    host = "erasmus.yildiz.edu.tr"
    groups = {}
    for url, (title, body) in saved_pages.get(host, {}).items():
        parts = urllib.parse.unquote(urllib.parse.urlparse(url).path).split("/")
        section = parts[2] if len(parts) > 3 and not parts[2].isdigit() else "Genel"
        section = re.sub(r"-{2,}", " - ", section).replace("-", " ").strip()
        node = {"baslik": title, "url": url, "tur": "sayfa", "bilgi_tabaninda": url in kb_urls}
        links = page_links(body, url, host, kb_urls)
        if links:
            node["cocuklar"] = links
        groups.setdefault(section, []).append(node)
    return [{"baslik": s, "url": None, "tur": "menu", "cocuklar": n} for s, n in sorted(groups.items())]


def ce_site(kb_urls, saved_pages):
    host = "ce.yildiz.edu.tr"
    tree = [
        {"baslik": "Sıklıkla Sorulan Sorular", "url": f"https://{host}/siklikla-sorulan-sorular", "tur": "sayfa"},
        {"baslik": "Çok Disiplinli Tasarım Projesi", "url": f"https://{host}/genel-sayfa/tr/6101be266e7d0a23894f3bf8/cdtp", "tur": "sayfa"},
    ]
    for url, (title, body) in saved_pages.get(host, {}).items():
        node = {"baslik": title, "url": url, "tur": "sayfa", "bilgi_tabaninda": url in kb_urls}
        links = page_links(body, url, urllib.parse.urlparse(url).netloc, kb_urls)
        if links:
            node["cocuklar"] = links
        tree.append(node)
    return tree


def main():
    manifest = json.loads((ROOT / "kaynaklar.json").read_text(encoding="utf-8"))
    kb_docs = {json.loads(l)["dosya"] for l in open(ROOT / "islenmis" / "belgeler.jsonl", encoding="utf-8")}
    kb_urls = {m["kaynak_url"] for k, m in manifest.items() if nfc(k) in kb_docs and m.get("kaynak_url")}

    # scrape script'lerinin kaydettiği HTML sayfaları: host -> {url: (başlık, gövde)}
    saved_pages = {}
    for rel, meta in manifest.items():
        url = meta.get("kaynak_url")
        if not rel.endswith(".html") or not url:
            continue
        host = rel.split("/", 1)[0]
        page = BeautifulSoup((ROOT / rel).read_text(encoding="utf-8"), "html.parser")
        saved_pages.setdefault(host, {})[url] = (meta["baslik"], page.body)

    sites = []
    for host in DRUPAL_SITES:
        print("###", host)
        sites.append({"baslik": SITE_TITLES[host], "url": f"https://{host}", "tur": "site",
                      "cocuklar": drupal_site(host, kb_urls, saved_pages)})
    sites.append({"baslik": SITE_TITLES["erasmus.yildiz.edu.tr"], "url": "https://erasmus.yildiz.edu.tr", "tur": "site",
                  "cocuklar": erasmus_site(kb_urls, saved_pages)})
    sites.append({"baslik": SITE_TITLES["ce.yildiz.edu.tr"], "url": "https://ce.yildiz.edu.tr", "tur": "site",
                  "cocuklar": ce_site(kb_urls, saved_pages)})

    OUT.write_text(json.dumps({"olusturulma": dt.date.today().isoformat(), "siteler": sites},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    for s in sites:
        nodes = list(walk(s["cocuklar"]))
        kinds = {}
        for n in nodes:
            kinds[n["tur"]] = kinds.get(n["tur"], 0) + 1
        print(f"{s['baslik']:42} {len(nodes):5} düğüm {kinds}")
    print("->", OUT)


if __name__ == "__main__":
    main()
