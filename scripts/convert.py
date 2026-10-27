"""Ham belgeleri (docx/pdf/xlsx/html) tek bir JSONL bilgi tabanına dönüştürür.

Önce scripts/prepare_office.py çalıştırılmalıdır (.doc/.xls dönüşümü ve numaralandırma).

Çıktı: veriseti/islenmis/belgeler.jsonl -- her satır bir belge:
    id, baslik, kategori, belge_kodu, dosya, kaynak_url, sayfa_url,
    yayin_tarihi, revizyon_tarihi,
    metin     : belgenin tamamı, tablolar markdown tablo olarak yerinde
    tablolar  : veri tablolarının yapısal hâli [{baslik, sutunlar, satirlar}]
                (chunking aşamasında satır bazlı embedding metni üretmek için)

Kullanım:
    python scripts/convert.py
"""
import datetime as dt
import json
import re
import unicodedata
import urllib.parse
from pathlib import Path

import docx
import openpyxl
import pdfplumber
from bs4 import BeautifulSoup
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.hyperlink import Hyperlink
from docx.text.paragraph import Paragraph

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "veriseti"
OFFICE = ROOT / "build" / "office"
OUT = SRC / "islenmis" / "belgeler.jsonl"
# kalite.yildiz.edu.tr'den inen bazı dosya adları diskte NFD ("o" + birleşik nokta) biçiminde;
# eşleştirme ve çıktı için tüm yollar NFC'ye çevrilir
MANIFEST = {unicodedata.normalize("NFC", k): v
            for k, v in json.loads((SRC / "kaynaklar.json").read_text(encoding="utf-8")).items()}

CATEGORIES = [  # (göreli yol öneki, kategori) -- ilk eşleşen kazanır
    ("ogi.yildiz.edu.tr/mevzuat/yönetmelik", "yonetmelik"),
    ("ogi.yildiz.edu.tr/mevzuat/yönergeler", "yonerge"),
    ("ogi.yildiz.edu.tr/mevzuat/esas ve ilkeler", "esas_ve_ilkeler"),
    ("ogi.yildiz.edu.tr/mevzuat/af kanunu", "af_esaslari"),
    ("ogi.yildiz.edu.tr/mevzuat/YÖK not", "not_donusum"),
    ("ogi.yildiz.edu.tr/is akis surecleri", "is_akisi"),
    ("ogi.yildiz.edu.tr/akademik takvim", "akademik_takvim"),
    ("ogi.yildiz.edu.tr/bilgilendirmeler/ekler/FR-", "form"),
    ("ogi.yildiz.edu.tr/bilgilendirmeler/ekler", "bilgilendirme_eki"),
    ("ogi.yildiz.edu.tr/bilgilendirmeler", "bilgilendirme"),
    ("ogi.yildiz.edu.tr/sayfalar", "sayfa"),
    # Fen Bilimleri Enstitüsü: lisansüstü öğrencilere yönelik
    ("fbe.yildiz.edu.tr/mevzuat", "lisansustu_mevzuat"),
    ("fbe.yildiz.edu.tr/akademik takvim", "lisansustu_akademik_takvim"),
    ("fbe.yildiz.edu.tr/kilavuzlar", "lisansustu_kilavuz"),
    ("fbe.yildiz.edu.tr/ekler", "lisansustu_eki"),
    ("fbe.yildiz.edu.tr/sayfalar", "lisansustu_sayfa"),
    ("elk.yildiz.edu.tr/ekler", "rehber"),
    ("elk.yildiz.edu.tr/sayfalar", "sayfa"),
    # Bilgisayar Mühendisliği (elle indirilen belgeler)
    ("ce.yildiz.edu.tr/ara_bitirme", "proje"),
    ("ce.yildiz.edu.tr/staj belgeleri", "staj"),
    ("ce.yildiz.edu.tr/ders programları", "ders_programi"),
    ("ce.yildiz.edu.tr/çok disiplinli tasarım projesi", "cok_disiplinli_tasarim_projesi"),
    ("erasmus.yildiz.edu.tr/sayfalar", "erasmus_sayfa"),
    ("erasmus.yildiz.edu.tr/ekler", "erasmus_eki"),
]
TITLES = {  # dosya adından düzgün başlık çıkmayanlar
    "8.5.15812": ("YTÜ Önlisans ve Lisans Eğitim-Öğretim Yönetmeliği", None),
    "ytu-lisans-duzeyindeki-programlar-icin-gecis-ile-cift-anadal-ve-yan-dal-yonergesi-2026":
        ("YTÜ Lisans Düzeyindeki Programlar İçin Geçiş ile Çift Anadal ve Yan Dal Yönergesi", "YÖ-098"),
    "yo-102-ytu-yurt-disindan-lisans-programlarina-ogrenci-kabul-yonergesi-25.06.2026":
        ("YTÜ Yurt Dışından Lisans Programlarına Öğrenci Kabul Yönergesi", "YÖ-102"),
    "4lukSistem": ("YÖK 4'lük Sistemdeki Notların 100'lük Sistemdeki Karşılıkları", None),
    "5likSistem": ("YÖK 5'lik Sistemdeki Notların 100'lük Sistemdeki Karşılıkları", None),
    "1.5.4982": ("4982 Sayılı Bilgi Edinme Hakkı Kanunu", None),
    "ytu-2026-2027-ytu-egitim-ogretim-yili-akademik-takvimi": ("YTÜ 2026-2027 Eğitim-Öğretim Yılı Lisans Akademik Takvimi", None),
    "7.5.21510": ("YÖK Lisansüstü Eğitim ve Öğretim Yönetmeliği", None),
}
# Yan yana sütun çiftleri hâlinde dizilmiş dönüşüm cetvelleri -> iki sütuna indirgenir
PAIR_TABLES = {
    "DD-039": ("4'lük Not", "100'lük Karşılığı"),
    "4lukSistem": ("4'lük Not", "100'lük Karşılığı"),
    "5likSistem": ("5'lik Not", "100'lük Karşılığı"),
}
SKIP = {
    "sikca sorulan sorular",  # SSS ayrı tutulur (SFT / test seti)
    # ülke geneli program isim eşdeğerlik listesi: sayfalara bölünmüş birleşik hücreler
    # güvenilir ayrıştırılamıyor, öğrenci işleri soruları için değeri düşük
    "YÖK (17_12_2021 - 92774)-Program_Eşdeğerlikleri-Pdf Ekli.pdf",
    "1.5.4982.pdf",  # Bilgi Edinme Hakkı Kanunu, öğrenci işleriyle doğrudan ilgili değil
    "tum-anabilim-dallari-egitim-mufredati-2.xlsx",  # çok büyük tablo; chatbot link ağacındaki bağlantıya yönlendirir
    "sss",  # ce: tarayıcıdan kaydedilen SSS sayfası (soru-cevaplar scrape_ce.py ile sss.jsonl'a çıkarılır)
    # taranmış görüntü, metin katmanı yok (OCR gerekir)
    "2627_GUZ_BLM_LisansV6-d3d3b1d7-f832-4065-a981-d95a2b341f93.pdf",
    "2627_GUZ_BLM_LisansustuV4-a8504ff2-391c-473b-9296-6ae6276596a5.pdf",
}
# boş, sadece ":" / "İmza:" gibi doldurulacak etiket ya da onay kutusu içeren hücre
FORM_CELL = re.compile(r"^(|[:\s.…_]*|.{0,40}:\s*|:.*|□.*|İmza:?)$", re.S)
CODE_RE = re.compile(r"^((?:DD|YÖ|YO|İA|FR)-?\s?\d+)[\s\-_]*", re.I)


# ---------------------------------------------------------------- yardımcılar

# Word'\u00fcn Symbol/Wingdings fontlar\u0131ndan gelen \u00f6zel alan karakterleri
SYMBOLS = str.maketrans({"\uf0b7": "\u2022", "\uf0a7": "\u2022", "\uf076": "\u2022", "\uf00e": "\u25a1", "\uf06f": "\u25a1", "\u200b": ""})


def norm(s):
    s = unicodedata.normalize("NFC", s or "").replace("\xa0", " ").translate(SYMBOLS)
    s = re.sub(r"[ \t]+", " ", s)
    return "\n".join(l.strip() for l in s.splitlines()).strip()


def cell_str(v):
    if v is None:
        return ""
    if isinstance(v, dt.datetime):
        return v.strftime("%d.%m.%Y")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = norm(str(v))
    return "" if s.startswith("#") and s.endswith(("!", "?", "A")) else s  # #REF!, #VALUE!, #N/A


def md_escape(s):
    return s.replace("|", "\\|").replace("\n", " ")


def drop_empty(rows):
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        return rows
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    keep = [i for i in range(width) if any(r[i] for r in rows)]
    return [[r[i] for i in keep] for r in rows]


def dedupe_cols(rows):
    """Birleştirilmiş hücrelerden kaynaklanan tamamen aynı komşu sütunları teke indirir."""
    if not rows:
        return rows
    keep = [0]
    for i in range(1, len(rows[0])):
        if any(r[i] != r[keep[-1]] for r in rows):
            keep.append(i)
    return [[r[i] for i in keep] for r in rows]


class Doc:
    """Bir belgenin markdown blokları ve yapısal tabloları."""

    def __init__(self):
        self.blocks, self.tables, self.links = [], [], []

    def text(self, s, heading=False):
        s = norm(s)
        if s:
            self.blocks.append(("## " + s) if heading else s)

    def table(self, rows, caption=None):
        """rows: hücre metinlerinden oluşan liste listesi. Tablonun türüne karar verir."""
        rows = dedupe_cols(drop_empty([[norm(c) for c in r] for r in rows]))
        if not rows:
            return
        # üstte tek dolu hücreli satırlar başlık/açıklamadır
        while len(rows) > 1 and sum(1 for c in rows[0] if c) == 1 and len(rows[0]) > 1:
            title = next(c for c in rows[0] if c)
            caption = f"{caption} - {title}" if caption else title
            rows = dedupe_cols(drop_empty(rows[1:]))
        if caption:
            caption = " ".join(caption.split())
            self.text(f"**{caption}**")
        ncol = len(rows[0])
        if ncol == 1 or len(rows) == 1 and ncol <= 2:  # düzen tablosu
            for r in rows:
                self.text(" - ".join(c for c in r if c))
            return
        cells = [c for r in rows for c in r]
        if sum(1 for c in cells if FORM_CELL.match(c)) / len(cells) >= 0.5:  # doldurulacak form şablonu
            labels = list(dict.fromkeys(c for c in cells if c and not re.fullmatch(r"[:\s\d]*", c)))
            self.text("[Form şablonu] " + " | ".join(labels))
            return
        # ilk satır kısa hücrelerden oluşuyorsa başlıktır; değilse (anahtar-değer tablosu) başlıksız
        has_header = all(len(c) <= 40 for c in rows[0])
        header, body = ([" ".join(c.split()) for c in rows[0]], rows[1:]) if has_header else ([""] * ncol, rows)
        if not body:  # sadece başlık satırı (imza bloğu, boş değerlendirme formu)
            self.text(" | ".join(header))
            return
        md = ["| " + " | ".join(md_escape(c) for c in header) + " |",
              "|" + "---|" * ncol]
        md += ["| " + " | ".join(md_escape(c) for c in r) + " |" for r in body]
        self.blocks.append("\n".join(md))
        self.tables.append({"baslik": caption, "sutunlar": header if has_header else None, "satirlar": body,
                            "_blok": len(self.blocks) - 1})

    def pair_table(self, values, cols):
        nums = [v.replace(",", ".") for v in values if re.fullmatch(r"\d+(?:[.,]\d+)?", v)]
        pairs = sorted({(a, b) for a, b in zip(nums[::2], nums[1::2])}, key=lambda p: -float(p[0]))
        self.table([list(cols)] + [list(p) for p in pairs])

    def markdown(self):
        return "\n\n".join(self.blocks)


# ---------------------------------------------------------------- DOCX

def textbox_texts(el):
    """Çizim/metin kutularındaki metinler (Word'ün VML yedek kopyaları atlanır)."""
    out = []
    for tb in el.iter(qn("w:txbxContent")):
        if any(a.tag.endswith("}Fallback") for a in tb.iterancestors()):
            continue
        t = norm(" ".join("".join(x.text or "" for x in p.iter(qn("w:t"))) for p in tb.iter(qn("w:p"))))
        if t:
            out.append(t)
    return out


def is_heading(p):
    style = (p.style.name if p.style is not None else "") or ""
    if style.lower().startswith(("heading", "başlık", "title")):
        return True
    t = p.text.strip()
    runs = [r for r in p.runs if r.text.strip()]
    return (0 < len(t) < 90 and runs and all(r.bold for r in runs)
            and not t.endswith((".", ":", ";", ",")) and not re.match(r"^(MADDE|Madde)\s*\d", t))


def para_text(p):
    """Paragraf metni; köprüler (e-Devlet sayfası, form bağlantısı vb.) "metin (url)" olarak yerinde tutulur."""
    parts = []
    for item in p.iter_inner_content():
        if isinstance(item, Hyperlink) and item.address.startswith(("http", "mailto")) and item.address not in item.text:
            parts.append(f"{item.text} ({item.address})")
        else:
            parts.append(item.text)
    return re.sub(r"\t+", " ", "".join(parts))


def docx_links(d):
    links = []
    for p in d.element.body.iter(qn("w:p")):
        for item in Paragraph(p, d).iter_inner_content():
            if isinstance(item, Hyperlink) and item.address.startswith(("http", "mailto")):
                links.append({"metin": norm(item.text), "url": item.address})
    return links


def pdf_line_links(line, hyperlinks):
    """PDF satırıyla aynı hizadaki köprülerin adresleri (köprüler sayfada konumlu açıklama olarak durur)."""
    urls = []
    for h in hyperlinks:
        uri = h.get("uri") or ""
        overlaps = h["top"] < line["bottom"] and h["bottom"] > line["top"] and h["x0"] < line["x1"] and h["x1"] > line["x0"]
        if uri.startswith(("http", "mailto")) and overlaps and uri not in line["text"] and uri not in urls:
            urls.append(uri)
    return urls


def docx_header_meta(d):
    text = " | ".join(c.text for s in d.sections for t in s.header.tables for r in t.rows for c in r.cells)
    text += " " + " ".join(p.text for s in d.sections for p in s.header.paragraphs)
    meta = {}
    m = re.search(r"Revizyon Tarihi\s*[:|]?\s*\|?\s*(\d{2}[./]\d{2}[./]\d{4})", text)
    if m:
        meta["revizyon_tarihi"] = m.group(1)
    m = re.search(r"Doküman No\s*[:|]?\s*\|?\s*([A-ZİÖ]{2}-\d+)", text)
    if m:
        meta["belge_kodu"] = m.group(1)
    return meta


def flowchart(doc, table):
    """İş akışı şeması: kutulardaki adımlar sırayla, sorumlu/doküman sütunları özet olarak."""
    rows = table.rows
    header = [norm(c.text) for c in rows[0].cells]
    steps, columns = [], {h: [] for h in header[1:]}
    for r in rows[1:]:
        cells = r.cells
        steps += textbox_texts(cells[0]._tc)
        for h, c in zip(header[1:], cells[1:]):
            columns[h] += [norm(p.text) for p in c.paragraphs if p.text.strip()]
    if steps:
        doc.text("İş akışı adımları:\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(dict.fromkeys(steps), 1)))
    for h, vals in columns.items():
        if vals:
            doc.text(f"{h}: " + ", ".join(dict.fromkeys(vals)))


def is_layout_table(t):
    """Sayfa düzeni için kullanılan tablo: hücrelerinde iç içe tablo ya da uzun metin (çok paragraf) vardır.
    Ör. Resmî Gazete'de yönetmeliğin tamamı tek bir birleşik hücrenin içindedir."""
    return any(c.tables or sum(1 for p in c.paragraphs if p.text.strip()) >= 15
               for r in t.rows for c in r.cells)


def convert_docx(path, code):
    d = docx.Document(path)
    doc = Doc()

    def walk(container):
        for el in container.iterchildren():
            if el.tag == qn("w:p"):
                p = Paragraph(el, d)
                doc.text(para_text(p), heading=is_heading(p))
                for t in textbox_texts(el):
                    doc.text(t)
            elif el.tag == qn("w:tbl"):
                table(Table(el, d))

    def table(t):
        if textbox_texts(t._tbl) and code and code.upper().startswith("İA"):
            flowchart(doc, t)
            return
        if is_layout_table(t):  # hücre içerikleri sırayla düz metin olarak okunur
            # birleştirilmiş hücreler aynı öğe olarak tekrar gelir; öğeler listede tutulur
            # (id() kullanılamaz: lxml'in Python nesneleri silinince id'ler başka öğelere verilebilir)
            seen = []
            for r in t.rows:
                for c in r.cells:
                    if not any(c._tc is s for s in seen):
                        seen.append(c._tc)
                        walk(c._tc)
            return
        rows = []
        for r in t.rows:
            row, prev = [], None
            for c in r.cells:
                if c._tc is prev:  # yatay birleştirilmiş hücre tekrarı
                    continue
                prev = c._tc
                row.append("\n".join(para_text(p) for p in c.paragraphs) + " ".join(textbox_texts(c._tc)))
            rows.append(row)
        if code in PAIR_TABLES:
            doc.pair_table([v for r in rows for v in r], PAIR_TABLES[code])
        else:
            doc.table(rows)

    walk(d.element.body)
    doc.links = docx_links(d)
    return doc, docx_header_meta(d)


# ---------------------------------------------------------------- PDF

# sayfa üst/alt bilgisi, sayfa numarası, içindekiler satırı ("Amaç ........ 4")
PDF_NOISE = re.compile(r"(Doküman No:.*Sayfa:\s*\d+/\d+|^Sayfa\s*\d+\s*/\s*\d+|^\d+$|\.{5,}\s*\d*$|^İÇİNDEKİLER$)")
NEW_PARA = re.compile(r"^(MADDE\s*\d|Madde\s*\d|\(\d+\)|[a-zçğıöşü]\)|\d+\.\s|[A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ\s,\-]{6,}$|EK|Ek-)")


def pdf_lines_to_paras(lines):
    paras = []
    for line in lines:
        line = line.strip()
        if not line or PDF_NOISE.search(line):
            continue
        if paras and not NEW_PARA.match(line) and not re.search(r"[.:;]$", paras[-1]):
            paras[-1] = paras[-1][:-1] + line if paras[-1].endswith("-") else paras[-1] + " " + line
        else:
            paras.append(line)
    return paras


def convert_pdf(path, code):
    doc = Doc()
    with pdfplumber.open(path) as pdf:
        if code in PAIR_TABLES:
            vals = [tok for p in pdf.pages for line in (p.extract_text() or "").splitlines()
                    if re.fullmatch(r"[\d.,\s]+", line.strip()) for tok in line.split()]
            doc.pair_table(vals, PAIR_TABLES[code])
            return doc, {}
        pending = []
        for page in pdf.pages:
            # bazı PDF'lerde tablo kutusu sayfa sınırını taşıyor ya da tamamen dışında kalıyor
            x0, top, x1, bottom = page.bbox
            tables, boxes = [], []
            for t in page.find_tables():
                box = (max(t.bbox[0], x0), max(t.bbox[1], top), min(t.bbox[2], x1), min(t.bbox[3], bottom))
                if box[2] > box[0] and box[3] > box[1]:
                    tables.append(t)
                    boxes.append(box)
            items = [(t.bbox[1], "table", t) for t in tables]
            try:
                hyperlinks = page.hyperlinks
            except UnicodeDecodeError:  # bazı PDF'lerde açıklama metinleri bozuk kodlanmış
                hyperlinks = []
            outside = page
            for box in boxes:
                outside = outside.outside_bbox(box)
            for line in outside.extract_text_lines():
                # YÖK yazısının fontunda "i" harfi eşlemesi bozuk ve U+FFFD olarak çıkıyor
                text = line["text"].replace("�", "i")
                urls = pdf_line_links(line, hyperlinks)
                doc.links += [{"metin": norm(text), "url": u} for u in urls]
                items.append((line["top"], "line", text + "".join(f" ({u})" for u in urls)))
            for _, kind, obj in sorted(items, key=lambda x: x[0]):
                if kind == "line":
                    pending.append(obj)
                    continue
                # PDF hücrelerindeki satır sonları sadece sütun genişliğinden kaynaklanır
                clean = [[" ".join(re.sub(r"-\n", "-", norm(c)).split()).replace("�", "i") if c else ""
                          for c in r] for r in obj.extract()]
                kept = dedupe_cols(drop_empty(clean))
                if len(kept) <= 2 or len(kept[0]) == 1:  # altı çizili metin, çerçeve vb. sahte tablo -> düz metin
                    pending += [line for r in clean for c in r if c for line in c.splitlines()]
                    continue
                for para in pdf_lines_to_paras(pending):
                    doc.text(para)
                pending = []
                clean = dedupe_cols(drop_empty(clean))
                header = [" ".join(c.split()) for c in clean[0]]
                # aynı başlıkla gelen tablo, sayfa sonunda bölünmüş öncekinin devamıdır;
                # aradaki bloklar her sayfada tekrar eden üst bilgiyse atılır
                prev = doc.tables[-1] if doc.tables else None
                if prev and prev["sutunlar"] == header:
                    start = prev["_blok"]
                    between = doc.blocks[start + 1:]
                    if all(b in doc.blocks[:start] for b in between):
                        del doc.blocks[start:]
                        doc.tables.pop()
                        doc.table([header] + prev["satirlar"] + clean[1:], prev["baslik"])
                        continue
                doc.table(clean)
        for para in pdf_lines_to_paras(pending):
            doc.text(para)
    return doc, {}


# ---------------------------------------------------------------- XLSX

def convert_xlsx(path, code):
    doc = Doc()
    wb = openpyxl.load_workbook(path, data_only=True)
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":  # gizli sayfalarda eski yıllara ait veri var
            continue
        hidden_cols = {openpyxl.utils.column_index_from_string(k) for k, d in ws.column_dimensions.items() if d.hidden}
        rows = []
        for r in ws.iter_rows():
            if ws.row_dimensions[r[0].row].hidden:
                continue
            rows.append([cell_str(c.value) for c in r if c.column not in hidden_cols])
        if code in PAIR_TABLES:
            doc.pair_table([v for r in rows for v in r], PAIR_TABLES[code])
        else:
            doc.table(rows, caption=ws.title)
    return doc, {}


# ---------------------------------------------------------------- HTML

def convert_html(path, code):
    doc = Doc()
    s = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    body = s.body
    # göreli bağlantılar sayfanın kendi adresine göre tamamlanır (ogi, fbe, elk ... farklı siteler)
    page_url = MANIFEST.get(unicodedata.normalize("NFC", path.relative_to(SRC).as_posix()), {}).get("kaynak_url") or ""
    for a in body.find_all("a", href=True):
        href, text = urllib.parse.urljoin(page_url, a["href"].strip()), a.get_text(" ", strip=True)
        if href.startswith(("http", "mailto")):
            doc.links.append({"metin": norm(text), "url": href})
            if href.rstrip("/") not in text:
                a.replace_with(f"{text} ({href})")
    tables = []
    for t in body.find_all("table"):
        tables.append([[c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])] for tr in t.find_all("tr")])
        t.replace_with(s.new_string(f"\n@@TABLO{len(tables) - 1}@@\n"))
    for br in body.find_all("br"):
        br.replace_with("\n")
    for li in body.find_all("li"):
        li.insert_before("\n- ")
    for h in body.find_all(re.compile(r"^h[1-6]$")):
        h.insert_before("\n@@H@@")
    text = body.get_text("\n")
    for block in re.split(r"\n\s*\n|\n(?=@@)", text):
        block = norm(re.sub(r"\n(?!- )", " ", block))
        m = re.fullmatch(r"@@TABLO(\d+)@@", block)
        if m:
            doc.table(tables[int(m.group(1))])
        elif block.startswith("@@H@@"):
            doc.text(block[5:], heading=True)
        else:
            doc.text(re.sub(r"^-\s*$", "", block))
    return doc, {}


# ---------------------------------------------------------------- ana akış

CONVERTERS = {".docx": convert_docx, ".pdf": convert_pdf, ".xlsx": convert_xlsx, ".html": convert_html}


def category(rel):
    return next((c for prefix, c in CATEGORIES if rel.startswith(prefix)), "diger")


def title_and_code(rel, stem):
    if stem in TITLES:
        return TITLES[stem]
    meta_title = (MANIFEST.get(rel) or {}).get("baslik") or stem
    if not category(rel).startswith(("yonerge", "esas", "af", "yonetmelik", "is_akisi", "form")):
        return meta_title, None
    m = CODE_RE.match(stem)
    code = m.group(1).replace(" ", "-").upper().replace("YO-", "YÖ-") if m else None
    title = CODE_RE.sub("", stem).replace("_", " ")
    title = re.sub(r"\s*\(1\)\s*$", "", title)
    return re.sub(r"\s+", " ", title).strip(), code


def source_file(f):
    """Dönüştürülmüş kopyası varsa (build/office) onu kullan."""
    ext = {".doc": ".docx", ".docx": ".docx", ".htm": ".docx", ".xls": ".xlsx"}.get(f.suffix.lower())
    if ext is None:
        return f
    conv = (OFFICE / f.relative_to(SRC)).with_suffix(ext)
    if not conv.exists():
        raise FileNotFoundError(f"{conv} yok -- önce scripts/prepare_office.py çalıştırın")
    return conv


def slug(s):
    s = unicodedata.normalize("NFKD", s.translate(str.maketrans("ıİ", "iI"))).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:80]


def main():
    records = []
    for f in sorted(SRC.rglob("*")):
        rel = unicodedata.normalize("NFC", f.relative_to(SRC).as_posix())
        if not f.is_file() or rel.startswith("islenmis/") or SKIP & {*f.relative_to(SRC).parts, unicodedata.normalize("NFC", f.name)} or f.suffix == ".json":
            continue
        src = source_file(f)
        conv = CONVERTERS.get(src.suffix.lower())
        if conv is None:
            print("  ? atlandı:", rel)
            continue
        title, code = title_and_code(rel, unicodedata.normalize("NFC", f.stem))
        if code is None and f.stem in TITLES:
            code = TITLES[f.stem][1]
        lookup = code or next((k for k in PAIR_TABLES if f.stem.startswith(k)), None)
        doc, meta = conv(src, lookup)
        man = MANIFEST.get(rel, {})
        rec = {
            "id": slug(f"{category(rel)}-{code or ''}-{title}"),
            "baslik": title,
            "kategori": category(rel),
            "birim": rel.split(".", 1)[0],  # ogi / fbe / elk: lisans ve lisansüstü kuralları ayırt etmek için
            "belge_kodu": code or meta.get("belge_kodu"),
            "dosya": rel,
            "kaynak_url": man.get("kaynak_url"),
            "sayfa_url": man.get("sayfa_url"),
            "yayin_tarihi": man.get("yayin_tarihi"),
            "revizyon_tarihi": meta.get("revizyon_tarihi"),
            # bazı bilgilendirmelerde bilginin tamamı başlıktadır (ör. başvuru saatleri)
            "metin": doc.markdown() or title,
            "tablolar": [{k: v for k, v in t.items() if k != "_blok"} for t in doc.tables],
            # belgedeki köprüler (metinde de "metin (url)" olarak yerinde durur)
            "baglantilar": list({l["url"]: l for l in doc.links}.values()),
        }
        records.append(rec)
        print(f"  {rec['kategori']:18} {len(rec['metin']):7} kar  {len(doc.tables):2} tablo  {title[:70]}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{len(records)} belge -> {OUT}")


if __name__ == "__main__":
    main()
