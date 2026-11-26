"""belgeler.jsonl -> chunks.jsonl

Chunking stratejisi (ayrıntılar: dokumanlar/calisma_notlari.md, Bölüm 2):
- Madde yapılı mevzuat: her madde ayrı chunk; token sınırını aşan madde fıkra/bent sınırından bölünür.
- Numaralı esaslar ("1.", "2)"): kurallar bölünmeden, token sınırına kadar gruplanır.
- Tablo ağırlıklı belgeler (akademik takvim vb.): satırlar "sütun: değer" cümlesine çevrilip gruplanır.
- İş akışı / form: tek chunk.
- Diğerleri (sayfa, kılavuz, el kitabı): başlık sınırından, sonra paragraf sınırından, örtüşmeli.

Her chunk'ta `metin` (dil modeline giden ham metin) ve `embed_metin` (bağlam öneki eklenmiş,
tabloları cümleye çevrilmiş, embedding'e giden metin) ayrı tutulur.

Kullanım:
    python scripts/chunk.py
"""
import json
import re
import statistics
from collections import Counter
from pathlib import Path

from transformers import AutoTokenizer

ROOT = Path(__file__).resolve().parent.parent / "veriseti"
IN = ROOT / "islenmis" / "belgeler.jsonl"
OUT = ROOT / "islenmis" / "chunks.jsonl"
TEST_SET = ROOT / "degerlendirme" / "test_seti.jsonl"

# bge-m3 ve multilingual-e5-large aynı XLM-RoBERTa tokenizer'ını kullanır.
# e5 512 token'da kestiği için sınır 512; "passage: " öneki ve özel token'lar için pay bırakılır.
TOKENIZER = "BAAI/bge-m3"
MAX_TOKENS = 500
ROW_TOKENS = 200        # tablo satırı gruplarının hedef boyutu
OVERLAP_TOKENS = 60     # bölüm/paragraf chunk'larında örtüşme üst sınırı
MIN_CHARS = 100         # madde dışı chunk'lar için alt sınır

BIRIM = {
    "ogi": "Lisans – Öğrenci İşleri Daire Başkanlığı",
    "fbe": "Lisansüstü – Fen Bilimleri Enstitüsü",
    "ce": "Bilgisayar Mühendisliği Bölümü",
    "elk": "Elektrik-Elektronik Fakültesi",
    "erasmus": "Erasmus+ Koordinatörlüğü",
}
TABLE_CATS = {"akademik_takvim", "lisansustu_akademik_takvim", "ders_programi", "not_donusum"}
SINGLE_CATS = {"is_akisi", "form"}
RULE_CATS = {"esas_ve_ilkeler", "af_esaslari", "yonerge", "yonetmelik", "lisansustu_mevzuat"}
# taranmış PDF, metin katmanı bozuk
EXCLUDE = {"Tezlerin Elektronik Ortam İşlemleri"}

# "MADDE 5- (1)", "MADDE 5 – (1)", "MADDE 5 - Bu", "Madde 5 –", "Madde-5", "GEÇİCİ MADDE 1"
MADDE_RE = re.compile(
    r"^(?:\*\*)?\s*(GEÇİCİ\s+|Geçici\s+)?"
    r"(?:MADDE[\s\-–—]*(\d+)|Madde\s*[\-–—]\s*(\d+)|Madde\s+(\d+)\s*[\-–—:])"
)
BOLUM_RE = re.compile(r"\bBÖLÜM\s*$")
EK_RE = re.compile(r"^(?:EK|Ek)[\s\-–.:]*\d")
NUM_RE = re.compile(r"^(?:\*\*)?\s*(\d{1,2})\s*[.)\-]\s+\S")
FIKRA_RE = re.compile(r"^\(\d+\)")
BENT_RE = re.compile(r"^[a-zçğıöşü]\)\s")
MULGA_RE = re.compile(r"^(?:\(\d+\)\s*)?\(Mülga[^)]*\)\s*$")

tok = AutoTokenizer.from_pretrained(TOKENIZER)


def ntok(text):
    return len(tok(text, add_special_tokens=True)["input_ids"])


# ---------------------------------------------------------------- metin -> bloklar

def blocks_of(text):
    """Metni boş satırlardan bloklara ayırır. Tablolar (| ile başlayan ardışık satırlar) tek blok kalır."""
    out = []
    for raw in re.split(r"\n\s*\n", text):
        raw = raw.strip()
        if not raw:
            continue
        lines = raw.splitlines()
        if all(l.lstrip().startswith("|") for l in lines):
            out.append({"t": "table", "text": raw})
        elif len(lines) == 1 and (raw.startswith("#") or (raw.startswith("**") and raw.endswith("**") and len(raw) < 200)):
            text = raw.strip("#* ").strip()
            # Word'de başlık stiliyle yazılmış madde, fıkra, bent ya da uzun paragraflar başlık sayılmaz
            if len(text) > 150 or MADDE_RE.match(text) or FIKRA_RE.match(text) or BENT_RE.match(text):
                out.append({"t": "para", "text": text})
            else:
                out.append({"t": "head", "text": text})
        else:
            out.append({"t": "para", "text": raw})
    return out


def md_rows(table):
    """Markdown tablosunu satır listesine çevirir (ayırıcı satır atılır)."""
    rows = []
    for line in table.splitlines():
        line = line.strip()
        if re.fullmatch(r"\|?\s*:?-{2,}.*", line):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        rows.append(cells)
    return rows


def row_sentence(header, row):
    """Tablo satırını "sütun: değer; ..." cümlesine çevirir. Boş ve satırda tekrarlanan hücreler atlanır."""
    seen, parts = set(), []
    has_header = header and any(header)
    if not has_header and len([c for c in row if c]) == 2:  # anahtar | değer tablosu
        k, v = [c for c in row if c]
        return f"{k}: {v}"
    for i, c in enumerate(row):
        if not c or c in seen:
            continue
        seen.add(c)
        h = header[i] if has_header and i < len(header) else ""
        parts.append(f"{h}: {c}" if h and h != c else c)
    return "; ".join(parts)


def table_sentences(table):
    rows = md_rows(table)
    if not rows:
        return []
    header, body = rows[0], rows[1:]
    if not body:  # tek satırlık tablo
        return [row_sentence([], header)]
    return [s for s in (row_sentence(header, r) for r in body) if s]


def embed_text(blocks):
    """Embedding metni: tablolar satır cümlelerine çevrilir."""
    out = []
    for b in blocks:
        if b["t"] == "table":
            out.extend(table_sentences(b["text"]))
        else:
            out.append(b["text"])
    return "\n".join(out)


def raw_text(blocks):
    return "\n\n".join(("## " + b["text"]) if b["t"] == "head" else b["text"] for b in blocks)


# ---------------------------------------------------------------- uzun birimleri bölme

def word_windows(text, limit):
    """Son çare: metni token sınırına göre kelime pencerelerine böler."""
    pieces, cur = [], []
    for w in text.split():
        if cur and ntok(" ".join(cur + [w])) > limit:
            pieces.append(" ".join(cur))
            cur = []
        cur.append(w)
    if cur:
        pieces.append(" ".join(cur))
    return pieces


def split_text(text, limit):
    """Paragraf/satır metnini önce satırlardan, sonra cümlelerden, en son kelimelerden sınıra göre böler."""
    pieces, cur = [], ""
    units = [s for line in text.split("\n") for s in re.split(r"(?<=[.;!?])\s+", line) if s.strip()]
    for s in units:
        if cur and ntok(cur + "\n" + s) > limit:
            pieces.append(cur)
            cur = ""
        if ntok(s) > limit:
            pieces.extend(word_windows(s, limit))
            continue
        cur = (cur + "\n" + s).strip()
    if cur:
        pieces.append(cur)
    return pieces


def split_long_block(b, limit):
    """Tek blok sınırı aşıyorsa: tablo -> satır grupları (uzun satır cümleye çevrilip bölünür), paragraf -> cümleler."""
    if b["t"] == "table":
        rows = b["text"].splitlines()
        head = rows[:2] if len(rows) > 2 and re.fullmatch(r"\|?\s*:?-{2,}.*", rows[1].strip()) else rows[:1]
        header_cells = md_rows(head[0])[0] if head else []
        # boyut embedding metnine göre ölçülür (satır cümleleri markdown'dan uzundur)
        size = lambda rs: ntok(embed_text([{"t": "table", "text": "\n".join(head + rs)}]))
        pieces, cur = [], []
        for r in rows[len(head):]:
            if size([r]) > limit:  # tek satır bile sığmıyor
                if cur:
                    pieces.append({"t": "table", "text": "\n".join(head + cur)})
                    cur = []
                sent = row_sentence(header_cells, md_rows(r)[0])
                pieces.extend({"t": "para", "text": p} for p in split_text(sent, limit))
                continue
            if cur and size(cur + [r]) > limit:
                pieces.append({"t": "table", "text": "\n".join(head + cur)})
                cur = []
            cur.append(r)
        if cur:
            pieces.append({"t": "table", "text": "\n".join(head + cur)})
        return pieces
    return [{"t": "para", "text": p} for p in split_text(b["text"], limit)]


def pack(units, limit, prefix_tokens=0, overlap=False):
    """Birimleri (blok listeleri) sırayla, sınırı aşmayacak şekilde chunk'lara toplar.
    Tek başına sınırı aşan birim önce bloklarına, sonra cümlelerine bölünür."""
    budget = limit - prefix_tokens
    flat = []
    for u in units:
        if ntok(embed_text(u)) <= budget:
            flat.append(u)
            continue
        for b in u:  # birim -> bloklar
            if ntok(embed_text([b])) <= budget:
                flat.append([b])
            else:
                flat.extend([p] for p in split_long_block(b, budget))
    chunks, cur = [], []
    for u in flat:
        if cur and ntok(embed_text(cur + u)) > budget:
            chunks.append(cur)
            last = cur[-1]
            # örtüşme: önceki chunk'ın son bloğu kısaysa yeni chunk'ın başına taşınır
            cur = [last] if overlap and last["t"] == "para" and ntok(last["text"]) <= OVERLAP_TOKENS \
                and ntok(embed_text([last] + u)) <= budget else []
        cur = cur + u
    if cur:
        chunks.append(cur)
    return chunks


# ---------------------------------------------------------------- chunk kaydı

def header(doc, bolum=None, madde=None, extra=None):
    parts = [doc["baslik"]]
    if bolum:
        parts.append(bolum)
    if madde:
        parts.append(madde)
    if extra:
        parts.append(extra)
    return f"[{BIRIM.get(doc['birim'], doc['birim'])}] " + " > ".join(parts)


def make(doc, tip, blocks, bolum=None, madde=None, maddeler=None, head_extra=None):
    head = header(doc, bolum, madde, head_extra)
    body = embed_text(blocks)
    return {
        "belge_id": doc["id"],
        "baslik": doc["baslik"],
        "birim": doc["birim"],
        "kategori": doc["kategori"],
        "belge_kodu": doc.get("belge_kodu"),
        "tip": tip,
        "bolum": bolum,
        "madde": madde,
        "maddeler": maddeler if maddeler is not None else ([madde] if madde else []),
        "metin": raw_text(blocks),
        "embed_metin": head + "\n" + body,
        "kaynak_url": doc.get("kaynak_url"),
        "sayfa_url": doc.get("sayfa_url"),
    }


def madde_label(m):
    num = m.group(2) or m.group(3) or m.group(4)
    return ("Geçici Madde " if m.group(1) else "Madde ") + num


# ---------------------------------------------------------------- belge tipleri

def is_madde_doc(blocks):
    return sum(1 for b in blocks if b["t"] == "para" and MADDE_RE.match(b["text"])) >= 3


def is_numbered_doc(doc, blocks, min_rules=3):
    if doc["kategori"] not in RULE_CATS and not re.search(r"Esas|Kural|İlke", doc["baslik"]):
        return False
    return sum(1 for b in blocks if b["t"] == "para" and NUM_RE.match(b["text"])) >= min_rules


def is_table_doc(doc, blocks):
    if doc["kategori"] in TABLE_CATS:
        return True
    total = sum(len(b["text"]) for b in blocks) or 1
    return sum(len(b["text"]) for b in blocks if b["t"] == "table") / total > 0.6


def chunk_madde(doc, blocks):
    """Madde yapılı belge. Bölüm başlıkları `bolum` alanına, madde başlıkları ("Amaç") madde etiketine eklenir."""
    out = []
    onsoz, bolum, pending, cur, cur_label, cur_title = [], None, [], None, None, None
    ek_mode, ek_blocks, ek_title = False, [], None
    bolum_wait = False

    def flush():
        nonlocal cur
        if cur is None:
            return
        body = [b for b in cur if not (b["t"] == "para" and MULGA_RE.match(b["text"]))]
        first = body[0]["text"] if body else ""
        if not body or re.fullmatch(r".{0,40}\(Mülga[^)]*\)\s*", first, re.S):
            cur = None
            return
        title = f"{cur_label} – {cur_title}" if cur_title else cur_label
        units = group_fikra(body)
        parts = pack(units, MAX_TOKENS, ntok(header(doc, bolum, title)) + 4)
        for i, p in enumerate(parts):
            out.append(make(doc, "madde", p, bolum, cur_label,
                            head_extra=None if len(parts) == 1 else f"{i + 1}. kısım") | {"madde_baslik": cur_title})
        cur = None

    for b in blocks:
        if ek_mode:
            ek_blocks.append(b)
            continue
        if b["t"] == "head":
            if EK_RE.match(b["text"]) and cur is not None:
                flush()
                ek_mode, ek_title = True, b["text"]
                ek_blocks.append(b)
                continue
            if BOLUM_RE.search(b["text"]):
                flush()
                bolum, bolum_wait, pending = b["text"], True, []
                continue
            if bolum_wait:  # "BİRİNCİ BÖLÜM" ardından gelen bölüm adı
                bolum, bolum_wait = f"{bolum} – {b['text']}", False
                continue
            pending.append(b)
            continue
        bolum_wait = False
        m = MADDE_RE.match(b["text"]) if b["t"] == "para" else None
        if m:
            flush()
            cur_label = madde_label(m)
            cur_title = pending[-1]["text"] if pending else None
            pending = []
            cur = [b]
        elif cur is None:
            onsoz.extend(pending + [b])
            pending = []
        else:
            cur.extend(pending + [b])
            pending = []
    flush()
    if onsoz:
        onsoz_text = embed_text(onsoz)
        if len(onsoz_text) >= MIN_CHARS:
            for p in pack([[x] for x in onsoz], MAX_TOKENS, ntok(header(doc)) + 4):
                out.append(make(doc, "onsoz", p))
    if ek_blocks:
        out.extend(chunk_sections(doc, ek_blocks, root=ek_title))
    return out


def group_fikra(body):
    """Madde bloklarını fıkralara gruplar: "(1)" ile başlayan blok yeni fıkra başlatır; bentler fıkrasında kalır."""
    units, cur = [], []
    for b in body:
        if cur and b["t"] == "para" and FIKRA_RE.match(b["text"]):
            units.append(cur)
            cur = []
        cur.append(b)
    if cur:
        units.append(cur)
    return units


def chunk_numbered(doc, blocks):
    """Numaralı esaslar: her kural bir birim; kurallar bölünmeden token sınırına kadar gruplanır."""
    pre, rules = [], []
    for b in blocks:
        m = NUM_RE.match(b["text"]) if b["t"] == "para" else None
        if m:
            rules.append((f"Madde {m.group(1)}", [b]))
        elif rules:
            rules[-1][1].append(b)
        else:
            pre.append(b)
    out = []
    prefix = ntok(header(doc)) + 4
    groups, cur, cur_labels = [], [], []
    for label, blks in rules:
        if cur and ntok(embed_text(cur + blks)) > MAX_TOKENS - prefix:
            groups.append((cur, cur_labels))
            cur, cur_labels = [], []
        cur, cur_labels = cur + blks, cur_labels + [label]
    if cur:
        groups.append((cur, cur_labels))
    for blks, labels in groups:
        for p in pack([blks], MAX_TOKENS, prefix):
            out.append(make(doc, "numarali", p, madde=labels[0] if len(labels) == 1 else None, maddeler=labels))
    pre = [b for b in pre if b["t"] != "head"]
    if pre and len(embed_text(pre)) >= MIN_CHARS:
        out.insert(0, make(doc, "onsoz", pre))
    return out


def chunk_table(doc, blocks):
    """Tablo ağırlıklı belge: satırlar cümleye çevrilir, tablo başlığıyla birlikte küçük gruplar hâlinde."""
    out, title, text = [], None, []
    for b in blocks:
        if b["t"] == "head" or (b["t"] == "para" and len(b["text"]) < 200 and not text):
            title = b["text"]
            continue
        if b["t"] != "table":
            text.append(b)
            continue
        sents = table_sentences(b["text"])
        prefix = ntok(header(doc, title)) + 4
        cur = []
        long_rows = []
        for s in sents:
            if ntok(s) > MAX_TOKENS - prefix:  # tek satır çok uzunsa kendi başına bölünür
                long_rows.extend(split_text(s, MAX_TOKENS - prefix))
                continue
            long_rows.append(s)
        for s in long_rows:
            if cur and ntok("\n".join(cur + [s])) > max(ROW_TOKENS - prefix, ntok(s)):
                out.append(make(doc, "tablo_satiri", [{"t": "para", "text": "\n".join(cur)}], bolum=title))
                cur = []
            cur.append(s)
        if cur:
            out.append(make(doc, "tablo_satiri", [{"t": "para", "text": "\n".join(cur)}], bolum=title))
    if text and len(embed_text(text)) >= MIN_CHARS:
        for p in pack([[b] for b in text], MAX_TOKENS, ntok(header(doc)) + 4, overlap=True):
            out.append(make(doc, "bolum", p))
    return out


def chunk_sections(doc, blocks, root=None):
    """Başlık sınırından bölümler; bölüm uzunsa paragraf sınırından, örtüşmeli."""
    sections, path, cur = [], [], []
    for b in blocks:
        if b["t"] == "head":
            if cur:
                sections.append((" > ".join(path) or root, cur))
                cur = []
            path = [b["text"]] if not path else path[:1] + [b["text"]]
            if root and path[0] != root:
                path = [root] + path[-1:]
            continue
        cur.append(b)
    if cur:
        sections.append((" > ".join(path) or root, cur))
    out = []
    for bolum, blks in sections:
        prefix = ntok(header(doc, bolum)) + 4
        for p in pack([[b] for b in blks], MAX_TOKENS, prefix, overlap=True):
            out.append(make(doc, "bolum", p, bolum=bolum))
    # çok küçük ardışık bölümler birleştirilir (aynı belge içinde)
    merged = []
    for c in out:
        prev = merged[-1] if merged else None
        if prev and len(prev["metin"]) < MIN_CHARS * 3:
            embed = prev["embed_metin"] + "\n" + (c["bolum"] + "\n" if c["bolum"] else "") + c["embed_metin"].split("\n", 1)[1]
            if ntok(embed) <= MAX_TOKENS:
                prev["metin"] += "\n\n" + (f"## {c['bolum']}\n\n" if c["bolum"] else "") + c["metin"]
                prev["embed_metin"] = embed
                continue
        merged.append(c)
    return merged


def chunk_doc(doc):
    blocks = blocks_of(doc["metin"])
    if not blocks:
        return []
    fits = ntok(header(doc) + "\n" + embed_text(blocks)) <= MAX_TOKENS
    if fits and not is_madde_doc(blocks):
        labels = []
        if is_numbered_doc(doc, blocks, min_rules=1):  # kısa esaslar: tek chunk, içindeki kural numaraları etiketlenir
            labels = [f"Madde {m.group(1)}" for b in blocks if b["t"] == "para" and (m := NUM_RE.match(b["text"]))]
        return [make(doc, "tam_belge", blocks, maddeler=labels)]
    if doc["kategori"] in SINGLE_CATS:
        # iş akışı/form sınırı aşıyorsa adımlar bölünmeden paragraf sınırından parçalanır
        return [make(doc, "tam_belge", p, head_extra=f"{i + 1}. kısım")
                for i, p in enumerate(pack([[b] for b in blocks], MAX_TOKENS, ntok(header(doc, None, None, "1. kısım")) + 4))]
    if is_madde_doc(blocks):
        return chunk_madde(doc, blocks)
    if is_numbered_doc(doc, blocks):
        return chunk_numbered(doc, blocks)
    if is_table_doc(doc, blocks):
        return chunk_table(doc, blocks)
    return chunk_sections(doc, blocks)


# ---------------------------------------------------------------- ana akış

def check_test_set(chunks):
    """Test setindeki "Madde N" hedeflerinin chunk olarak var olup olmadığını kontrol eder."""
    if not TEST_SET.exists():
        return
    have = {(c["belge_id"], m.casefold()) for c in chunks for m in c["maddeler"]}
    docs_with_chunks = {c["belge_id"] for c in chunks}
    total, missing, missing_doc = 0, [], []
    for line in open(TEST_SET, encoding="utf-8"):
        q = json.loads(line)
        for h in q["hedef_etiketler"]:
            if h["belge_id"] not in docs_with_chunks:
                missing_doc.append((q["id"], h["belge_id"]))
            m = re.fullmatch(r"(Geçici )?Madde (\d+)", h.get("madde") or "")
            if not m:
                continue
            total += 1
            if (h["belge_id"], h["madde"].casefold()) not in have:
                missing.append((q["id"], h["belge_id"], h["madde"]))
    print(f"\nTest seti: {total} madde hedefinden {total - len(missing)} tanesi chunk olarak var.")
    for x in missing:
        print("  ! madde yok:", *x)
    for x in missing_doc:
        print("  ! belge chunk'ı yok:", *x)


def main():
    docs = [json.loads(l) for l in open(IN, encoding="utf-8")]
    chunks = []
    for doc in docs:
        if doc["baslik"] in EXCLUDE:
            continue
        cs = [c for c in chunk_doc(doc) if c["tip"] == "madde" or len(c["metin"]) >= MIN_CHARS or c["tip"] == "tam_belge"]
        for i, c in enumerate(cs):
            c["chunk_id"] = f"{doc['id']}#{i:03d}"
            c["token"] = ntok(c["embed_metin"])
        chunks.extend(cs)

    keys = ["chunk_id", "belge_id", "baslik", "birim", "kategori", "belge_kodu", "tip", "bolum", "madde",
            "madde_baslik", "maddeler", "metin", "embed_metin", "token", "kaynak_url", "sayfa_url"]
    with open(OUT, "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps({k: c.get(k) for k in keys}, ensure_ascii=False) + "\n")

    toks = [c["token"] for c in chunks]
    print(f"{len(docs)} belge -> {len(chunks)} chunk -> {OUT}")
    print("tip:", dict(Counter(c["tip"] for c in chunks)))
    print("birim:", dict(Counter(c["birim"] for c in chunks)))
    print(f"token: medyan {statistics.median(toks):.0f}, ortalama {statistics.mean(toks):.0f}, "
          f"maks {max(toks)}, >{MAX_TOKENS + 12}: {sum(t > MAX_TOKENS + 12 for t in toks)}")
    check_test_set(chunks)


if __name__ == "__main__":
    main()
