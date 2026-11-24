"""Dil modeline giden prompt şablonu.

Bağlam olarak reranker sonrası ilk `top_n` chunk verilir. Her chunk numaralandırılır ([1], [2] ...) ve başında
birim, belge adı, bölüm ve madde bilgisi bulunur; model yanıtta bu numaralarla kaynak gösterir.
"""
import re

BIRIM = {
    "ogi": "Lisans – Öğrenci İşleri Daire Başkanlığı",
    "fbe": "Lisansüstü – Fen Bilimleri Enstitüsü",
    "ce": "Bilgisayar Mühendisliği Bölümü",
    "elk": "Elektrik-Elektronik Fakültesi",
    "erasmus": "Erasmus+ Koordinatörlüğü",
}

SISTEM = """Sen Yıldız Teknik Üniversitesi öğrencilerine eğitim-öğretim, sınav, staj, proje, mezuniyet, yatay geçiş ve Erasmus gibi konularda yardımcı olan bir öğrenci işleri asistanısın.

Kurallar:
1. Yalnızca sana verilen belgelerdeki bilgilere dayanarak yanıt ver. Belgelerde olmayan bilgiyi uydurma, genel bilgi ya da tahmin ekleme.
2. Sorunun cevabı belgelerde yoksa "Bu konuda elimdeki belgelerde bilgi bulunamadı." de. Belgelerde konuyla ilgili bir bağlantı varsa onu öner.
3. Kullandığın her bilginin sonunda dayandığın belgenin numarasını [1], [2] biçiminde belirt.
4. Lisans ve lisansüstü kuralları farklıdır. Soru hangisiyle ilgiliyse o birimin belgesini kullan; belirsizse ikisini ayrı ayrı belirt.
5. Sayı, tarih, süre, not ve kredi değerlerini belgede yazdığı gibi aktar.
6. Kısa ve net yanıt ver: en fazla 5-6 cümle ya da kısa bir madde listesi. Yanıtı Türkçe yaz."""


def chunk_header(c):
    parts = [c["baslik"]]
    if c.get("bolum"):
        parts.append(c["bolum"])
    if c.get("madde"):
        parts.append(c["madde"])
    head = f"{BIRIM.get(c['birim'], c['birim'])} | " + " > ".join(parts)
    url = c.get("kaynak_url") or c.get("sayfa_url")
    return head + (f"\nKaynak: {url}" if url else "")


def build_messages(question, chunks, top_n=5):
    """chunks: skor sırasına göre chunk sözlükleri (en az baslik, birim, metin alanları)."""
    docs = "\n\n".join(f"[{i}] {chunk_header(c)}\n{c['metin']}" for i, c in enumerate(chunks[:top_n], 1))
    user = f"Belgeler:\n\n{docs}\n\nSoru: {question}"
    return [{"role": "system", "content": SISTEM}, {"role": "user", "content": user}]


def clean_answer(text):
    """Düşünme bloklarını ve baştaki/sondaki boşlukları temizler."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    text = re.sub(r"<\|channel\|>.*?<\|message\|>", "", text, flags=re.S)
    return text.strip()


def cited(text):
    """Yanıtta atıf yapılan belge numaraları."""
    return sorted({int(n) for n in re.findall(r"\[(\d+)\]", text)})
