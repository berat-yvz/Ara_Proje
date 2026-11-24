# Çalışma Notları — Muhammet Sezai İNCE

Projede yaptığım teknik işlerin, alınan kararların ve gerekçelerinin notları. Rapor yazarken kaynak olarak kullanılacak.

---

## 1. Veri toplama ve dönüştürme (H5–H7)

- 5 siteden (ogi, fbe, elk, ce, erasmus) belgeler toplandı ve tek bir bilgi tabanına (`veriseti/islenmis/belgeler.jsonl`) dönüştürüldü. Güncel toplam: **279 belge**.
- Word, PDF, Excel ve HTML formatları tek bir markdown metnine çevrildi. Madde/fıkra numaraları, tablolar (markdown tablo + yapısal `tablolar` alanı) ve köprüler (`metin (url)`) korundu.
- Word otomatik numaralandırması `ConvertNumbersToText` ile metne gömüldü. Olmasa "MADDE 5"in "(1)" fıkraları kaybolurdu.
- SSS'ler (ogi 73, elk 12, ce 41) bilgi tabanına alınmadı. SFT ve test seti için ayrı tutuldu.
- Bilgi tabanında olmayan belge, form ve sayfalar için `veriseti/linkler.json` link ağacı oluşturuldu (yaklaşık 2000 düğüm). Cevap bulunamadığında bağlantı önermek için kullanılacak.
- Elle indirilen ce belgelerinin doğrudan bağlantıları `kaynak_url` olarak kaydedildi (`scripts/scrape_ce.py` → `FILE_URLS`).

---

## 2. Chunking stratejisi (H8)

### 2.1 Veri setinin yapısal analizi

Chunking öncesinde 279 belge yapılarına göre incelendi:

| Belge tipi | Kategoriler | Yaklaşık belge | Yapı |
|---|---|---|---|
| Madde yapılı mevzuat | yönetmelik, yönerge, lisansüstü mevzuat, af esasları, esasların bir kısmı | 45 | "MADDE N – (1) …" madde/fıkra hiyerarşisi, bölüm başlıkları |
| Numaralı esaslar | esas ve ilkeler, bazı ekler | 10 | "1.", "2)" şeklinde numaralı kurallar, MADDE ibaresi yok |
| Tablo ağırlıklı | akademik takvimler, staj takvimi, kontenjan listeleri, not dönüşüm tabloları, ders programları | 20 | Bilginin neredeyse tamamı tabloda |
| Web sayfası / bilgilendirme | erasmus sayfaları, lisansüstü sayfaları, ogi bilgilendirmeleri | 135 | Kısa metin, başlıklar, anahtar–değer tabloları |
| Uzun kılavuz / el kitabı | Erasmus KA131/KA171 el kitapları, başvuru ve tez kılavuzları, öğrenci rehberi | 15 | Uzun (en büyükleri 180 bin karakter), başlık ya da numaralı bölümler |
| İş akışı / form | iş akışları, başvuru formları, dilekçeler, şablonlar | 40 | Kısa, akış adımları ya da doldurulacak alanlar |

Madde yapılı belgelerde **690 madde** bulundu. Madde uzunluğunun medyanı yaklaşık 650 karakter, %90'lık dilimi yaklaşık 2500 karakter, en uzun madde yaklaşık 9400 karakter. 102 madde 2000 karakterden uzun.

### 2.2 Temel ilke: madde bütünlüğü

Mevzuat belgelerinde **chunk sınırı madde sınırıdır**: her madde ayrı bir chunk olur ve bir chunk iki maddeyi karıştırmaz. Gerekçeler:

- Öğrenci soruları genellikle tek bir maddenin kapsamındadır (örneğin kredi sınırı → Madde 20).
- Kaynak gösterimi madde düzeyinde yapılabilir ("Lisans Yönetmeliği, Madde 20").
- Test setindeki hedef etiketler madde düzeyindedir; böylece madde düzeyinde isabet ölçülebilir.
- Sabit uzunluklu chunking bir maddeyi ortasından bölerek koşulu ve sonucunu ayrı chunk'lara düşürebilir.

### 2.3 Belge tipine göre kurallar

**Madde yapılı mevzuat**
- Madde başlangıçları için tek bir regex kullanılır; şu yazım farklarını kapsar: "MADDE 5-", "MADDE 5 –", "MADDE 5 - ", "Madde 5 –", "Madde-5", "GEÇİCİ MADDE 1".
- Bölüm başlıkları ("BİRİNCİ BÖLÜM – Amaç, Kapsam, Dayanak ve Tanımlar") ayrı chunk yapılmaz. Altındaki maddelere `bolum` alanı olarak eklenir.
- Embedding modelinin token sınırını aşan uzun maddeler **fıkra sınırından** ("(1)", "(2)" …) bölünür. Her parçada aynı `madde` değeri ve "Belge > MADDE N (devam)" başlığı bulunur.
- Tanımlar maddesi (a), b), c) … bentleri) gerekirse bent sınırından bölünür.
- Değişiklik ibareleri ("(Değişik: …)", "(Ek: …)") metinde kalır. İçeriği yalnızca "(Mülga …)" olan fıkralar atılır.
- Maddenin içindeki tablolar maddeyle birlikte kalır.
- İlk maddeden önceki giriş metni (belge adı, karar tarihi vb.) ayrı bir "önsöz" chunk'ı olur.

**Numaralı esaslar**
- "1.", "2)", "1-" şeklindeki numaralı kurallar madde gibi ele alınır (`madde: "1"`).
- Token sınırının altındaki kısa belgeler tek chunk olarak tutulur.

**Tablo ağırlıklı belgeler**
- Her tablo satırı "sütun: değer; sütun: değer" cümlesine çevrilir ve **satır bazlı** chunk yapılır. Boş hücreler yazılmaz.
- Her satır chunk'ına belge adı ve tablo başlığı eklenir. Böylece hangi yılın ve hangi programın (lisans/lisansüstü) takvimi olduğu her chunk'ta görünür.
- Çok kısa satırlar (örneğin dönüşüm tablolarının tek değerli satırları) birkaç satırlık gruplar hâlinde birleştirilir.

**Web sayfaları ve bilgilendirmeler**
- Token sınırının altındaki sayfalar tek chunk olur. Uzun sayfalar `##` başlıklarından, gerekirse paragraf sınırından bölünür.
- Anahtar–değer tabloları ("Başvuru tarihleri | …") satır cümlesine çevrilir.
- Erasmus KA131 ve KA171 sayfaları birbirine çok benzediği için chunk başlığında program adı açıkça bulunur.
- Metindeki bağlantılar korunur; dil modeli bunları yanıtta önerebilir.

**Uzun kılavuzlar ve el kitapları**
- Önce başlık ya da numaralı bölüm sınırından, ardından paragraf sınırından token sınırına göre bölünür. Ardışık chunk'lar arasında yaklaşık %10–15 örtüşme bırakılır.
- Bu belgeler çok sayıda chunk ürettiği için arama sonuçlarındaki ağırlıkları değerlendirmede izlenecektir.

**İş akışları ve formlar**
- İş akışları tek chunk olarak tutulur; adımları bölmek akışın anlamını bozar.
- Formlar tek chunk olur. Değerleri asıl olarak "bu form nedir, nereden alınır" sorularına yanıt vermektir; başlık ve bağlantı chunk'ta belirgin tutulur.

### 2.4 Tüm chunk'lar için ortak kurallar

- **Bağlam öneki:** Embedding'e giden metnin başına `[Birim] Belge adı > Bölüm > MADDE N` eklenir. Birim öneki (örneğin "Lisans – Öğrenci İşleri" ve "Lisansüstü – Fen Bilimleri Enstitüsü") aynı konudaki lisans ve lisansüstü kurallarının ayrışmasını sağlar.
- **Uzunluk sınırı:** Sınır karakterle değil, embedding modelinin kendi tokenizer'ıyla ölçülür. Karşılaştırılan modellerden multilingual-e5-large 512 token'da metni kestiği için hedef üst sınır 512 token alınmıştır (bge-m3 8192 token'a kadar destekler).
- **Kalite filtresi:** OCR'ı bozuk çıkan belge ("Tezlerin Elektronik Ortam İşlemleri") ve 100 karakterin altındaki boş chunk'lar dışarıda bırakılır.

### 2.5 Chunk kaydı

`veriseti/islenmis/chunks.jsonl`, her satır bir chunk:

| Alan | Açıklama |
|---|---|
| `chunk_id` | `<belge_id>#<sıra>` |
| `belge_id`, `baslik`, `birim`, `kategori`, `belge_kodu` | Belgeden gelir |
| `tip` | `madde`, `numarali`, `tablo_satiri`, `bolum`, `tam_belge`, `onsoz` |
| `bolum` | Bölüm ya da başlık yolu (yoksa null) |
| `madde` | "Madde 20" biçiminde (yoksa null); test setindeki etiket biçimiyle aynıdır |
| `madde_baslik` | Maddenin başlığı ("Amaç", "Ders kaydı" vb.) |
| `maddeler` | Chunk'ın kapsadığı madde etiketleri; kısa esaslar tek chunk olduğunda birden fazla olabilir. Madde düzeyinde değerlendirmede bu alan kullanılır. |
| `metin` | Dil modeline verilecek ham chunk metni |
| `embed_metin` | Bağlam öneki eklenmiş, embedding'e giden metin |
| `kaynak_url`, `sayfa_url` | Kaynak gösterimi için |
| `token` | `embed_metin`'in token sayısı |

### 2.6 Test setiyle uyum

- Berat'ın 105 soruluk test setindeki tüm `hedef_etiketler.belge_id` değerleri bilgi tabanıyla eşleşir.
- Hedeflerin 113'ü "Madde N" biçimindedir; bunlarda madde düzeyinde isabet ölçülür. Geri kalanı ("Tablo 1", "Genel Açıklama", "İş Akışı" vb.) belge düzeyinde değerlendirilir.

### 2.7 Uygulama ve sonuçlar (`scripts/chunk.py`)

- Token sayısı bge-m3 tokenizer'ı ile ölçüldü (multilingual-e5-large aynı XLM-RoBERTa tokenizer'ını kullanır). Chunk üst sınırı, e5'in "passage: " öneki ve özel token'lar için pay bırakılarak **500 token** alındı.
- Belge tipi otomatik seçiliyor: 3 ya da daha fazla "MADDE N" → madde yapılı; kural kategorisinde numaralı satırlar → numaralı esas; takvim/program/dönüşüm kategorileri ya da tablo payı %60'tan fazla → tablo; sınıra sığan belge → tek chunk; geri kalanı → başlık/paragraf.
- Sonuç: **279 belge → 2678 chunk**.

| Tip | Chunk |
|---|---|
| madde | 836 |
| tablo_satiri | 980 |
| bolum (başlık/paragraf) | 721 |
| tam_belge | 101 |
| onsoz | 24 |
| numarali | 16 |

- Token dağılımı: medyan 193, ortalama 258, en büyük 497. 512'yi aşan chunk yok, yani e5 hiçbir chunk'ı kesmiyor.
- Test setindeki 111 "Madde N" hedefinin **111'i** chunk olarak mevcut.
- Uygulamada çıkan sorunlar ve çözümleri:
  - Bazı Word belgelerinde madde ve bent satırları başlık stiliyle yazılmıştı ("## MADDE 5 – …"). 150 karakterden uzun ya da madde/fıkra/bent ile başlayan "başlıklar" paragraf sayıldı.
  - Tablo satırları "sütun: değer" cümlesine çevrilince sütun adları her satırda tekrarlandığı için token sayısı markdown hâlinden fazla çıktı. Bölme kararları embedding metninin boyutuna göre verildi.
  - Kısa esaslar (örneğin Sınav Sonuçlarına İtiraz Esasları) tek chunk olduğu için madde etiketleri boş kalıyordu. İçlerindeki "1-", "2)" numaraları `maddeler` alanına yazıldı.
  - Sınırı aşan iş akışları adım bölünmeden paragraf sınırından parçalandı.
- Dikkat edilecek nokta: Erasmus KA131 ve KA171 el kitapları 109'ar chunk üretiyor (toplamın yaklaşık %8'i). Retrieval değerlendirmesinde bu belgelerin sonuçları domine edip etmediği izlenecek.

---

## 3. Görsel içerik ve OCR değerlendirmesi (H8)

Ham PDF ve DOCX dosyaları sayfa başına metin miktarı ve sayfanın en az dörtte birini kaplayan görsellere göre tarandı:

- **DOCX'lerdeki görseller** (esaslar, yönergeler, af esasları): kalite belgelerinin başlığındaki logo. Bilgi içermiyor.
- **Ekran görüntülü sistem kılavuzları** (fbe OBS başvuru/kayıt/ders kaydı kılavuzları, e-Enstitü, Turnitin, Erasmus otomasyon kılavuzları): bilgi büyük ölçüde ekran görüntülerinde. Örneğin OBS Lisansüstü Başvuru Kılavuzu 31 sayfa olduğu hâlde metni yaklaşık 1300 karakter. Bunlar "hangi butona basılır" anlatımı; chatbot için asıl değerleri kılavuzun varlığı ve bağlantısı. Tek ya da birkaç chunk olarak kalıyorlar, OCR'a gerek görülmedi.
- **Sunumlar** (Erasmus oryantasyon ve bilgilendirme sunumları): sayfalar görsel arka planlı ama metin katmanı var ve metin çıkarılabiliyor.
- **Taranmış belgeler** (gerçek OCR adayları): "Tezlerin Elektronik Ortam İşlemleri" (metin katmanı bozuk, bilgi tabanından çıkarıldı) ve ce'nin iki ders programı PDF'i (zaten bilgi tabanı dışında). Toplam 3 belge, öncelik düşük.

Sonuç: Bilgi tabanının neredeyse tamamı metin; OCR ya da görsel embedding gerektiren önemli bir içerik yok.

---

## 4. Embedding (H8)

### 4.1 Ortam

- Donanım: NVIDIA RTX 4050 Laptop GPU, 6 GB VRAM. PyTorch 2.11 (CUDA 12.8) GPU'yu görüyor.
- Kütüphaneler: sentence-transformers 6.3, transformers 5.24. EmbeddingGemma 2 (`embedding_gemma2` mimarisi) eski sürümlerde (transformers 5.6, sentence-transformers 5.5) yüklenmediği için yükseltildi.
- Ölçülen VRAM kullanımı: bge-m3 float16 yaklaşık 1,1 GB, EmbeddingGemma 2 bfloat16 yaklaşık 1,5 GB. Embedding modelleri 6 GB'a rahatça sığıyor.

### 4.2 Ollama yerine sentence-transformers

Embedding üretimi Ollama yerine doğrudan sentence-transformers ile GPU'da yapıldı:
- Karşılaştırılan üç modelin ikisi (multilingual-e5-large, EmbeddingGemma 2) Ollama'da resmî olarak bulunmuyor. Ollama'daki modeller GGUF formatında quantize edilmiş olduğundan sonuçlar orijinal modelle birebir aynı olmayabilir.
- Modellerin beklediği sorgu ve belge önekleri (e5: `query: ` / `passage: `, EmbeddingGemma 2: `Retrieval-query` / `Retrieval-document` prompt'ları) sentence-transformers'ta doğrudan kontrol edilebiliyor.
- 2678 chunk toplu (batch) olarak encode ediliyor; ek bir sunucu gerekmiyor.

Ollama, dil modelinin lokalde sunulması aşamasında değerlendirilecek.

### 4.3 Kod

- `scripts/embed.py`: model tanımları (önekler, dtype), chunk'ların encode edilmesi. Matrisler `veriseti/islenmis/embeddings/<model>.npy` (L2 normalize, float16) olarak saklanıyor. Yanındaki `<model>.json` model bilgisini, süreleri, VRAM'i ve chunk sırasını tutuyor; chunks.jsonl değişirse eski matrisin kullanılması engelleniyor.
- `scripts/retrieval.py`:
  - **Dense arama:** kosinüs benzerliği ile tam arama.
  - **BM25:** Türkçe küçük harf dönüşümü (İ→i, I→ı) ve ilk 5 karakterle kök bulma.
  - **Hibrit:** Reciprocal Rank Fusion.
  - **Değerlendirme:** belge düzeyinde Hit@k/MRR, madde düzeyinde Hit@k/MRR, lisans/lisansüstü çoklu belge Recall@k.
- `notebooks/01_embedding_karsilastirma.ipynb`: üç modelin embedding'lerini üretiyor, dense/BM25/hibrit yöntemlerini test setiyle karşılaştırıyor; birim kırılımını, kaçırılan soruları ve kapsam dışı soruların skor dağılımını gösteriyor.

### 4.4 İlk karşılaştırma (test seti 1. parti, 90 kapsam içi soru)

Embedding üretimi (2678 chunk, RTX 4050):

| Model | Boyut | Encode süresi | Tepe VRAM |
|---|---|---|---|
| bge-m3 (fp16) | 1024 | 28 sn | 1,35 GB |
| multilingual-e5-large (fp16) | 1024 | 28 sn | 1,33 GB |
| EmbeddingGemma 2 (bf16) | 768 | 56 sn | 2,90 GB |

Retrieval sonuçları (hibrit = dense + BM25, RRF):

| Yöntem | Belge Hit@1 | Belge Hit@5 | Belge Hit@20 | Belge MRR | Madde Hit@5 | Madde Hit@10 | Lisans/Lisansüstü Recall@10 |
|---|---|---|---|---|---|---|---|
| e5-large + BM25 | 0,689 | 0,922 | 0,978 | **0,789** | **0,828** | **0,891** | **0,900** |
| gemma2 + BM25 | 0,689 | 0,878 | 0,967 | 0,780 | 0,812 | 0,891 | 0,850 |
| e5-large | 0,689 | 0,856 | 0,944 | 0,762 | 0,750 | 0,812 | 0,817 |
| bge-m3 | 0,667 | 0,856 | 0,956 | 0,759 | 0,703 | 0,781 | 0,800 |
| bge-m3 + BM25 | 0,633 | 0,922 | 0,978 | 0,757 | 0,750 | 0,891 | 0,850 |
| gemma2 | 0,611 | 0,889 | 0,956 | 0,738 | 0,750 | 0,844 | 0,750 |
| BM25 | 0,578 | 0,933 | 0,978 | 0,726 | 0,797 | 0,875 | 0,850 |

Gözlemler:
- **BM25 eklemek her modelde madde düzeyindeki isabeti artırıyor** (örneğin bge-m3: Madde Hit@10 0,78 → 0,89). Mevzuat sorularındaki terimler (AGNO, kredi, yatay geçiş, madde numaraları) birebir eşleşmeden fayda görüyor. Hibrit aramanın kullanılması destekleniyor.
- En iyi sonuç e5-large + BM25. Ancak test seti küçük: 90 soruda bir soru yaklaşık 1,1 puan ediyor ve modeller arasındaki farklar çoğunlukla 1–3 soru. Kesin seçim, test setinin 2. partisi ve reranker eklendikten sonra yapılacak.
- Reranker ilk 20 adayı yeniden sıralayacağı için kritik metrik Hit@20. Hibrit yöntemlerde belge düzeyinde 0,97–0,98, yani doğru belge neredeyse her zaman aday listesine giriyor.
- **Kapsam dışı sorular:** Kapsam dışı soruların top-1 embedding skoru ortalamada daha düşük (bge-m3: 0,60 ve 0,72; e5: 0,85 ve 0,88). Ancak dağılımlar örtüşüyor; örneğin bge-m3'te kapsam içi en düşük skor 0,63, kapsam dışı en yüksek skor 0,75. Embedding skoru tek başına güvenilir bir eşik değil, eşik reranker skoru üzerinden belirlenecek. e5 skorları dar bir aralıkta toplandığı için eşik koymaya en az uygun model.
- Kaçırılan sorularda benzer belgeler karışıyor: YÖK ve YTÜ not dönüşüm tabloları, Çift Anadal/Yan Dal yönergesi ile lisans yönetmeliği. Bu tür hatalar reranker ile düzelebilir.
