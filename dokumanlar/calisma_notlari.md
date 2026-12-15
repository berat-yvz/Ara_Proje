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

---

## 5. Reranker (H8)

### 5.1 Aday modeller (ilk deneme)

Türkçe desteği olan, 6 GB VRAM'e sığan, açık lisanslı (Apache-2.0) ve `trust_remote_code` gerektirmeden yüklenebilen dört reranker seçildi:

| Anahtar | Model | Boyut | Neden seçildi |
|---|---|---|---|
| bge-v2-m3 | BAAI/bge-reranker-v2-m3 | 568M | En yaygın kullanılan açık çok dilli cross-encoder; raporda öngörülen model |
| cosmos-tr | ytu-ce-cosmos/modernbert-tr-reranker | 150M | Türkçeye özel; YTÜ Bilgisayar Mühendisliği COSMOS grubu, Qwen3-Reranker-8B'den damıtılmış |
| qwen3-0.6b | Qwen/Qwen3-Reranker-0.6B | 0.6B | LLM tabanlı; Qwen'in kendi çok dilli ölçümlerinde bge-v2-m3'ün önünde |
| mxbai-base-v2 | mixedbread-ai/mxbai-rerank-base-v2 | 0.5B | Qwen2 tabanlı, çok dilli |

Dışarıda bırakılanlar: Alibaba-NLP/gte-multilingual-reranker-base (model deposundaki kodun çalıştırılmasını, yani `trust_remote_code`'u gerektiriyor), Jina reranker'ları (CC BY-NC, ticari olmayan lisans), 2B ve üzeri modeller (dil modeliyle birlikte VRAM'e sığmaz).

### 5.2 Yöntem

- Her soru için üç embedding modelinin hibrit (dense + BM25, RRF) ilk 20 adayı alındı. Her reranker bu adayları (soru, chunk `embed_metin`) çiftleri olarak puanladı.
- Kod: `scripts/retrieval.py` (`RERANKERS`, `rerank`, `auc`, `best_threshold`), `notebooks/02_reranker_karsilastirma.ipynb`.

### 5.3 Sonuçlar (90 kapsam içi soru)

| Aday | Reranker | Belge Hit@1 | Belge Hit@3 | Belge MRR | Madde Hit@3 | Madde Hit@5 | Lisans/Lisansüstü Recall@5 | Süre (20 aday) | Tepe VRAM |
|---|---|---|---|---|---|---|---|---|---|
| bge-m3+bm25 | **bge-v2-m3** | 0,767 | **0,944** | 0,847 | 0,844 | **0,906** | 0,817 | 0,30 sn | 2,85 GB |
| gemma2+bm25 | bge-v2-m3 | **0,778** | 0,933 | **0,851** | 0,844 | 0,891 | **0,833** | | |
| e5-large+bm25 | bge-v2-m3 | 0,767 | 0,933 | 0,843 | 0,828 | 0,891 | **0,833** | | |
| gemma2+bm25 | qwen3-0.6b | 0,733 | 0,911 | 0,826 | **0,859** | 0,875 | 0,750 | 1,39 sn | 1,62 GB |
| e5-large+bm25 | cosmos-tr | 0,733 | 0,878 | 0,813 | 0,797 | 0,875 | 0,817 | **0,20 sn** | **0,69 GB** |
| gemma2+bm25 | mxbai-base-v2 | 0,733 | 0,889 | 0,815 | 0,812 | 0,828 | 0,717 | 0,80 sn | 1,54 GB |
| e5-large+bm25 | (rerank yok) | 0,689 | 0,867 | 0,789 | 0,734 | 0,828 | 0,683 | | |
| bge-m3+bm25 | (rerank yok) | 0,633 | 0,856 | 0,757 | 0,719 | 0,750 | 0,683 | | |

Gözlemler:
- **Dört reranker da isabeti artırıyor.** En büyük kazanç bge-v2-m3'te: bge-m3+bm25 ile Madde Hit@5 0,75 → 0,91, Belge Hit@3 0,86 → 0,94.
- **Rerank sonrasında embedding modelinin etkisi çok azalıyor.** Aynı reranker ile üç aday kaynağı arasındaki farklar 1–2 soru. Bu yüzden embedding modeli için bge-m3 ile devam etmek mantıklı: rerank sonrası en iyi Madde Hit@5 ve Belge Hit@3 onunla elde edildi; 8192 token desteği var; kapsam dışı soruları ayırmada embedding'ler içinde en iyisi.
- Qwen3-0.6B madde düzeyinde bge-v2-m3'e yakın, ancak 4,6 kat yavaş ve lisans/lisansüstü ayrımında zayıf.
- cosmos-tr en hızlı ve en hafif model (0,69 GB). Dil modeli VRAM'i doldurursa yedek seçenek.
- mxbai-base-v2 en zayıf sonucu verdi; kapsam dışı sorulara da yüksek skor veriyor.

### 5.4 Eşik ("bulunamadı" kararı, FG-5)

Rerank sonrası en yüksek skor (e5-large+bm25 adayları üzerinde):

| Reranker | AUC | Kapsam içi medyan | Kapsam dışı medyan | En iyi eşik | Eşik altında kalan kapsam içi | Eşiği geçen kapsam dışı |
|---|---|---|---|---|---|---|
| bge-v2-m3 | 0,890 | 0,997 | 0,206 | 0,833 | 3 / 90 | 4 / 15 |
| cosmos-tr | 0,889 | 0,994 | 0,485 | 0,978 | 14 / 90 | 2 / 15 |
| qwen3-0.6b | 0,880 | 8,93 (logit) | 4,18 | 5,93 | 1 / 90 | 4 / 15 |
| mxbai-base-v2 | 0,849 | 0,999 | 0,968 | 0,989 | 7 / 90 | 5 / 15 |

- bge-v2-m3 skorları iki uca ayrışıyor (kapsam içi yaklaşık 1, kapsam dışı yaklaşık 0,2). Bu yüzden eşik koymaya en uygun model o.
- **Eşiği geçen 4 kapsam dışı soru aslında yanlış alarm değil.** Getirilen chunk'larda sorulan şeyin bağlantısı var: müfredat sayfası, Formlar ve Dilekçeler sayfası, Erasmus süreç takvimi, bilgi edinme sayfası. Bu sorularda beklenen davranış zaten "link yönlendirme" olduğu için dil modeli bu chunk'lardaki bağlantıyı verebilir. Gerçek yanlış eşleşme yalnızca TS-101'de (YÖK eşdeğerlik sorusuna YTÜ program tablosu geldi, skor 0,816).
- Başlangıç eşiği olarak **0,8–0,85** uygun görünüyor. Kesin değer, test setinin 2. partisindeki kapsam dışı sorularla doğrulanacak.

### 5.5 Genişletilmiş karşılaştırma: embedding × reranker matrisi

"Aynı ailenin embedding ve reranker modelleri birlikte daha mı iyi çalışıyor?" sorusunu test etmek için her ailenin **1B altındaki en güncel** modelleri çapraz olarak denendi. mxbai çıkarıldı; e5-large yerine güncel e5-large-instruct alındı.

- Embedding (5): bge-m3, multilingual-e5-large-instruct, EmbeddingGemma 2, Qwen3-Embedding-0.6B, ytu-ce-cosmos/modernbert-tr-embed.
- Reranker (3): bge-reranker-v2-m3, Qwen3-Reranker-0.6B, ytu-ce-cosmos/modernbert-tr-reranker.
- e5 ve Gemma ailelerinin 1B altında reranker'ı yok. Gemma tabanlı tek reranker (BAAI/bge-reranker-v2-gemma) 2,5B parametreli; fp16'da 6 GB'a sığmadı (tepe 7,2 GB, paylaşımlı belleğe taştı), bu yüzden kapsam dışı bırakıldı.

Yeni embedding modellerinin üretimi: e5-instruct 28 sn / 1,3 GB, Qwen3-Embedding 109 sn / 2,8 GB, COSMOS 23 sn / 1,9 GB.

**Madde Hit@5** (aynı aile `*`):

| Embedding | dense | hibrit | bge-v2-m3 | qwen3-0.6b | cosmos-tr |
|---|---|---|---|---|---|
| bge-m3 | 0,703 | 0,750 | **0,906*** | 0,875 | 0,875 |
| e5-instruct | 0,781 | 0,797 | **0,906** | 0,875 | 0,891 |
| gemma2 | 0,750 | 0,812 | **0,906** | 0,875 | 0,891 |
| qwen3-0.6b | 0,781 | 0,859 | **0,891** | 0,875* | 0,891 |
| cosmos-tr | 0,766 | 0,828 | **0,906** | 0,875 | 0,875* |

**Belge Hit@3**:

| Embedding | dense | hibrit | bge-v2-m3 | qwen3-0.6b | cosmos-tr |
|---|---|---|---|---|---|
| bge-m3 | 0,822 | 0,856 | **0,944*** | 0,911 | 0,867 |
| e5-instruct | 0,844 | 0,889 | **0,944** | 0,889 | 0,889 |
| gemma2 | 0,844 | 0,856 | **0,933** | 0,900 | 0,867 |
| qwen3-0.6b | 0,856 | 0,856 | **0,933** | 0,900* | 0,878 |
| cosmos-tr | 0,811 | 0,878 | **0,933** | 0,889 | 0,867* |

**Aynı aile etkisi** (reranker'ın kendi ailesinin adaylarıyla sonucu ve diğer dört embedding'in ortalaması):

| Reranker | Metrik | Aynı aile | Diğerleri (ort.) |
|---|---|---|---|
| bge-v2-m3 | Madde Hit@5 | 0,906 | 0,902 |
| qwen3-0.6b | Madde Hit@5 | 0,875 | 0,875 |
| cosmos-tr | Madde Hit@5 | 0,875 | 0,887 |
| bge-v2-m3 | Belge MRR | 0,847 | 0,848 |
| qwen3-0.6b | Belge MRR | 0,814 | 0,826 |
| cosmos-tr | Belge MRR | 0,811 | 0,812 |

Gözlemler:
- **Aynı aile avantajı yok.** Reranker yalnızca soru ve chunk metnini görür; embedding'in etkisi sadece aday listesi üzerinden olur. Fark her reranker'da en fazla 1 soru, Qwen ve COSMOS'ta aynı aile ortalamanın altında bile.
- **Sonucu belirleyen reranker.** bge-v2-m3 her embedding ile en iyi sonucu veriyor (Madde Hit@5 0,89–0,91, Belge Hit@3 0,93–0,94). Rerank sonrasında embedding'ler arasındaki fark en fazla 1 soru.
- Qwen3-Reranker madde MRR'da biraz önde (0,72–0,74 ve 0,72), ancak 4,6 kat yavaş ve lisans/lisansüstü ayrımında belirgin şekilde zayıf.
- **Reranker'sız (hibrit) aşamada** yeni modeller bge-m3'ten iyi: Qwen3-Embedding Madde Hit@5 0,86, e5-instruct Belge MRR 0,81, bge-m3 ise 0,75 ve 0,76. Bu fark reranker sonrasında kapanıyor. Hibrit adayların ilk 20'sinde doğru belgenin bulunma oranı e5-instruct'ta 1,00, bge-m3'te 0,98; aday havuzu açısından e5-instruct bir soru daha iyi.
- Eşik için embedding skorlarının ayırma gücü (AUC): bge-m3 0,90, Qwen3-Embedding 0,90, e5-instruct 0,86, Gemma 0,84, COSMOS 0,81. Reranker'larda AUC 0,88–0,89, ancak bge-v2-m3 skorları iki uca ayrıştığı için eşik koymaya en elverişli model.

### 5.6 Seçim

**Embedding: bge-m3 + BM25 (RRF), reranker: bge-reranker-v2-m3, eşik yaklaşık 0,83.**
- Reranker sonrası en iyi sonuç (Madde Hit@5 0,906, Belge Hit@3 0,944) bu eşleşmeyle elde edildi ve diğer embedding'lerle fark yok. Bu yüzden embedding değiştirmek bir kazanç sağlamıyor.
- Raporda öngörülen bileşenlerle örtüşüyor.
- Alternatif: e5-instruct + BM25 (aday havuzunda doğru belge oranı 1,00). Test setinin 2. partisinde bge-m3'ün aday havuzunda belge kaçırması artarsa değerlendirilecek.

### 5.7 Güncel test setiyle tekrar (167 soru, 7 Aralık 2026)

`scripts/eval_retrieval.py` (notebook 02 ile aynı yöntem, yeni etiketler) → `deneyler/retrieval_167/`. 133 kapsam içi, 34 kapsam dışı soru.

| Embedding | Reranker | Belge Hit@3 | Belge MRR | Madde Hit@5 | Lisans/Lisansüstü Recall@5 |
|---|---|---|---|---|---|
| bge-m3 | bge-v2-m3 | 0,970 | 0,882 | 0,959 | 0,794 |
| diğer 4 embedding | bge-v2-m3 | 0,962–0,970 | 0,881–0,888 | 0,959 | 0,806–0,844 |
| bge-m3 | qwen3-0.6b | 0,947 | 0,845 | 0,932 | 0,694 |
| bge-m3 | cosmos-tr | 0,902 | 0,822 | 0,918 | 0,778 |
| bge-m3 | (rerank yok) | 0,902 | 0,818 | 0,836 | 0,722 |

- Seçim değişmiyor: bge-v2-m3 her embedding ile en iyi; rerank sonrası embedding farkı en fazla 1 soru. Dil modeli deneylerinin bağlamları geçerli.
- 1. partideki artış (Madde Hit@5 0,906 → 0,952) etiket ve soru düzeltmelerinden. 2. partide madde etiketli yalnızca 11 soru var (Madde Hit@5 1,000).
- bge-m3'ün aday havuzunda hedef belge yok: TS-060, TS-070 (e5-instruct'ta 0). İlk 5'e girmeyen: TS-005, TS-109.
- Eşik (bge-v2-m3 top-1): bütün kapsam dışı için en iyi eşik yine 0,833 (AUC 0,917); 0,83'te kapsam içi 2/133 altında kalıyor (TS-008, TS-011), kapsam dışı 10/34 geçiyor (7'si bağlantı sorusu). Yalnızca "bulunamadı" sorularında AUC 0,981, 0,83'ü geçen 3/23 (TS-097, TS-153, TS-157).

### 5.8 Cihaz yerleşimi (RTX 4050, 6 GB, Gemma 4 E4B Ollama'da)

10 soru, retrieval + Gemma yanıtı:

| Yerleşim | Retrieval | Dil modeli | Gemma hızı | Toplam | GPU |
|---|---|---|---|---|---|
| Hepsi GPU'da | 1,3 sn | 12,8 sn | 31 t/s | 14,1 sn | 5,8 GB |
| Embedding + reranker CPU'da | 14,2 sn | 7,3 sn | 40 t/s | 21,5 sn | 4,3 GB |
| **Embedding CPU, reranker GPU** | **0,9 sn** | **7,3 sn** | **40 t/s** | **8,1 sn** | 5,9 GB |

- CPU'da süre neredeyse tamamen reranker'dan (20 aday 13–15 sn); soru embedding'i 0,1–0,3 sn.
- Varsayılan yerleşim embedding CPU, reranker GPU (`retrieval.EMB_DEVICE`). Sonuçlar aynı (ilk 30 soruda top-5 bağlam kayıtlı bağlamla birebir).
- Gemma her durumda kısmen CPU'da (GPU payı 0,56): Ollama per-layer embedding tablolarını CPU'da tutuyor; hızı etkilemiyor.
- Not (12 Aralık): bu tablodaki dil modeli süreleri Ollama'ya `localhost` ile bağlanırken ölçüldü; Windows'ta `localhost` önce IPv6 denediği için her istek ~2 sn fazladan bekliyor. `127.0.0.1` ile istek 2 ms (bkz. 6.9). `token_sn` etkilenmiyor (Ollama'nın kendi süresi).

---

## 6. Dil modeli deneyleri (H8–H9)

### 6.1 Düzen

- **Bağlamlar önceden hazırlanıyor** (`scripts/build_contexts.py`). Her embedding (bge-m3, EmbeddingGemma 2, COSMOS) için test sorularına hibrit arama + bge-reranker-v2-m3 uygulanıyor; ilk 10 chunk, top-1 skoru ve eşik kararı `veriseti/degerlendirme/baglamlar/<embedding>.jsonl` dosyasına yazılıyor. Böylece tüm dil modelleri birebir aynı bağlamla karşılaştırılıyor ve Colab'de yalnızca dil modeli çalışıyor.
- **Prompt** (`scripts/prompt.py`): Reranker sonrası ilk 5 chunk numaralandırılarak veriliyor ([1]…[5]); her chunk'ın başında birim, belge, bölüm, madde ve kaynak bağlantısı var. Sistem talimatının kuralları:
  - yalnızca belgelere dayanmak, belgede yoksa "bilgi bulunamadı" demek ve varsa bağlantı önermek,
  - her bilgiye [n] ile atıf yapmak,
  - lisans/lisansüstü ayrımına dikkat etmek,
  - sayı ve tarihleri belgedeki gibi aktarmak,
  - kısa yanıt vermek.
- **Üretim** (`scripts/generate.py`): greedy decoding (örnekleme yok), en fazla 400 token, düşünme modu kapalı. Hassasiyet: full (bf16/fp16), 8bit (LLM.int8), 4bit (NF4). Yarıda kalan deney kaldığı yerden devam ediyor.
- **Colab** (`notebooks/03_dil_modeli_colab.ipynb`): Her deney için yalnızca deney numarası değişiyor. Sonuçlar Drive'a yazılıyor (`<deney>.jsonl` ve `deneyler_ozet.csv`).
- Lokal doğrulama: Qwen3.5-0.8B ile 3 soruda hat uçtan uca çalıştı (girdi yaklaşık 2500–3000 token, 2,5 GB VRAM).

### 6.2 Model seçimi

| Aile | Küçük (≈4B) | Büyük | Neden |
|---|---|---|---|
| Qwen | Qwen3.5-4B | Qwen3.5-9B | Ailenin en güncel sürümü (Şubat 2026), Apache-2.0, 200'den fazla dil |
| Gemma | Gemma 4 E4B-it | Gemma 4 12B-it | En güncel Gemma (Mart/Mayıs 2026), Apache-2.0 |
| Mistral | Ministral 3 3B | Ministral 3 8B | Aralık 2025 sürümü, Apache-2.0, erişim onayı gerektirmiyor; 3B/8B/14B boyutlarında aynı aile. Resmî dil listesinde Türkçe yok, deneyle ölçülecek |

Değerlendirilip seçilmeyenler:
- **Aya (Cohere):** Tiny Aya ve Aya Expanse Türkçeyi destekliyor, ancak CC BY-NC lisanslı ve Hugging Face'te erişim onayı (lisans kabulü ve token) gerektiriyor. Kurulum kolaylığı için Ministral 3 tercih edildi.
- **Phi-4 (Microsoft):** Phi-4-mini (3,8B) resmî olarak Türkçeyi destekliyor, ancak Şubat 2025 sürümü; büyük modeli Phi-4 (14B) ise ağırlıklı olarak İngilizce. Ministral 3 Türkçede zayıf kalırsa yedek aile.
- **GLM (Zhipu):** En küçük metin modeli GLM-4.7-Flash, 31B parametreli MoE (bf16'da 62 GB). GLM-4.6V-Flash (10B) ise görsel model.
- **DeepSeek:** Güncel modeller (V4) yüzlerce milyar parametreli. Tek küçük model DeepSeek-R1-0528-Qwen3-8B; Qwen3-8B'den damıtılmış ve sürekli düşünme modunda çalışan bir akıl yürütme modeli, aslında Qwen ailesinden.
- **Kimi (Moonshot):** En küçükleri 16B MoE (Moonlight-16B-A3B, Kimi-VL-A3B; 2025). Küçük boyutlu bir modelleri yok, Türkçe desteği belirtilmemiş ve model deposundaki kodun çalıştırılmasını (`trust_remote_code`) gerektiriyor.
- Bu üç ailenin hiçbiri hedef dağıtım ortamına (6 GB VRAM) sığmıyor.
- **COSMOS Turkish-Gemma-4b-T1-Scout:** Türkçe ama web arama ajanı olarak (araç çağrısı) eğitilmiş; RAG soru-cevap için uygun değil.

### 6.3 Deney planı

1. aşamada embedding bge-m3 sabit tutularak:
- 4B modeller full ve 4bit (6 deney),
- büyük modeller full ve 4bit (6 deney, Colab Pro A100),
- isteğe bağlı olarak 4B modellerin 8bit hâli (2 deney).

2. aşamada en iyi model, EmbeddingGemma 2 ve COSMOS bağlamlarıyla tekrar çalıştırılacak. Embedding'lerin reranker sonrası farkı 1 soru civarında olduğundan, dil modeli seçimi önce sabit bağlamla yapılıyor.

### 6.4 Yanıt değerlendirmesi (`scripts/evaluate_answers.py`)

LLM hakem gerektirmeyen otomatik ölçütler. Referans olarak test setindeki `dogru_cevap` kullanılıyor.

| Grup | Ölçüt | Tanım |
|---|---|---|
| Doğruluk | sayi_isabeti | Referans cevaptaki sayıların (kredi, AGNO, gün, tarih) yanıtta geçme oranı. Mevzuat sorularında cevabın özü çoğunlukla bir sayı olduğu için ana ölçüt |
| | token_f1 | Referans ile yanıt arasında Türkçe kök (ilk 5 harf) düzeyinde kelime örtüşmesi |
| | anlamsal | bge-m3 ile referans–yanıt kosinüs benzerliği (isteğe bağlı) |
| | sayi_isabeti\|hedef_baglamda | Yalnızca hedef belgenin bağlama girdiği sorularda sayı isabeti; dil modelinin payını retrieval hatasından ayırır |
| Sadakat | uydurma_sayi | Yanıttaki sayılardan bağlamda ve soruda hiç geçmeyenlerin oranı |
| Atıf | atif_orani | En az bir [n] atfı içeren yanıt oranı |
| | atif_dogrulugu | Atıf yapılan chunk'lardan hedef belgeye ait olanların oranı |
| | gecersiz_atif | Bağlamda olmayan numaraya atıf |
| Bulunamadı | gereksiz_ret / dogru_ret_veya_link | Model tek başına ve "hat" olarak (eşik altı sorular da ret sayılarak) |
| | eksik_ayrinti_belirtti | Model yanıt verip bir ayrıntının belgede olmadığını belirtmiş |
| Performans | süre, token/sn, çıktı token, tepe VRAM, 400 token sınırına dayanan yanıt sayısı | |

Ret tespiti: Prompt'taki kalıp cümle ("…belgelerde bilgi bulunamadı") ya da yanıtın ilk cümlesinde "bilgi yok" anlamında bir ifade. İlk sürümde yanıtın herhangi bir yerindeki "bulunmamaktadır" ret sayılıyordu. Bu, "devam zorunluluğu bulunmamaktadır" gibi geçerli yanıtları yanlışlıkla ret sayıyordu (62 yanıtta 8 yanlış tespit); ilk cümle kuralıyla düzeltildi.

Sınırlılık: Bu ölçütler yanıtın anlamca doğruluğunu tam ölçmez. Sayı içermeyen sorularda yalnızca kelime örtüşmesine dayanılıyor. Model seçimi daraldığında LLM hakem (RAGAS faithfulness/answer correctness) ve örneklem üzerinde elle değerlendirme eklenecek.

### 6.5 Lokal çalıştırma (RTX 4050, 6 GB)

- **Qwen3.5-4B 4bit (deney 2):** Tepe 5,6 GB, 9–12 token/sn, soru başına ortalama yaklaşık 20 sn. 105 soru lokalde tamamlandı.
- **Ministral 3 3B 4bit (deney 6):** Tepe 6,45 GB, kartın 6,14 GB belleğini aştı. Windows taşan kısmı paylaşımlı sistem belleğine aldığı için hız yaklaşık 1 token/sn'ye düştü (soru başına 80–330 sn); 9 sorudan sonra durduruldu. Sebepleri:
  - Model çok modlu, görüntü kodlayıcısı da yükleniyor.
  - 131 bin token'lık sözlüğün embedding ve çıkış katmanları 4-bit'e çevrilmiyor.
- **Sonuç:** 6 GB'lık hedef donanımda yalnızca Qwen3.5-4B (4bit) rahat çalışıyor. Ministral 3 3B ve Gemma 4 E4B lokal dağıtım için uygun değil; bu modellerin deneyleri Colab'de yapılacak. Bu, model seçiminde doğruluk kadar önemli bir kısıt.

### 6.6 1. aşama sonuçları (7 Aralık 2026)

Deneyler eski 105 soruluk setle yapıldı. Değerlendirme güncel test setiyle (şema v2) yapıldı: metni sonradan değişen 17 soru dışarıda bırakıldı. Kalan **88 ortak soru** kullanıldı: 78 kapsam içi, 9 `bulunamadi`, 1 `link_yonlendirme`. Deney 9–10 (Gemma 4 12B) çalıştırılmadı; 13 ve 14 (8bit) yarım kaldı.

| Model | Hassasiyet | Sayı isabeti | Token F1 | Anlamsal | Atıf oranı | Atıf doğruluğu | Gereksiz ret | Bulunamadı (model) | Tepe VRAM |
|---|---|---|---|---|---|---|---|---|---|
| Qwen3.5-4B | full | 0,751 | 0,460 | 0,861 | 0,99 | 0,65 | 3/78 | 7/9 | 11,0 GB |
| Qwen3.5-4B | 4bit | 0,761 | 0,462 | 0,864 | 1,00 | 0,67 | 1/78 | 6/9 | **5,7 GB** |
| Gemma 4 E4B | full | 0,761 | **0,526** | **0,873** | 0,99 | 0,69 | 2/78 | **9/9** | 16,6 GB |
| Gemma 4 E4B | 4bit | 0,733 | 0,497 | 0,872 | 0,89 | 0,74 | 4/78 | **9/9** | 10,0 GB |
| Ministral 3 3B | full | 0,793 | 0,470 | 0,832 | 0,89 | 0,69 | 1/78 | 5/9 | 13,2 GB |
| Ministral 3 3B | 4bit | 0,794 | 0,466 | 0,836 | 0,91 | 0,64 | 1/78 | 6/9 | 8,1 GB |
| Qwen3.5-9B | full | 0,754 | 0,482 | 0,864 | 0,99 | 0,66 | 1/78 | 8/9 | 19,0 GB |
| Qwen3.5-9B | 4bit | 0,789 | 0,447 | 0,864 | 0,95 | 0,61 | 2/78 | **9/9** | 8,7 GB |
| Ministral 3 8B | full | **0,797** | 0,517 | 0,864 | 0,90 | 0,73 | **0/78** | **9/9** | 18,9 GB |
| Ministral 3 8B | 4bit | 0,795 | 0,505 | 0,868 | 0,80 | 0,66 | 3/78 | 8/9 | 7,3 GB |

Embedding değişimi (Qwen3.5-4B full): sayı isabeti bge-m3 0,751, EmbeddingGemma 2 0,763, COSMOS 0,760. Fark yok; reranker sonrası embedding'in önemsiz olduğu bulgusunu doğruluyor.

Değerlendirme düzeltmesi: İlk hesaplamada Qwen ve Gemma'nın sayı isabeti 0,62–0,70, Ministral'ınki 0,75–0,78 çıktı. İnceleyince farkın büyük kısmının ölçütten geldiği görüldü: Qwen sayıları sıklıkla yazıyla ("üç iş günü") yazıyor, Ministral rakamla. Yazıyla sayılar, bir birimle (gün, yıl, yarıyıl, kredi…) birlikte geçtiklerinde rakama çevrilecek şekilde düzeltildi. Ayrıca büyük harfli Türkçe "İ" için Türkçe küçük harf dönüşümü kullanıldı.

Gözlemler:
- **Otomatik ölçütlerde açık bir kazanan yok.** Modeller arasındaki farklar en fazla yaklaşık 5 puan; sayı içeren 56 soruda bu 2–3 soru ediyor.
- **Büyük modeller belirgin kazanç sağlamıyor.** Qwen 9B ≈ Qwen 4B, Ministral 8B ≈ Ministral 3B. Bu görev (bağlamdan bilgi aktarma) için 4B sınıfı yeterli.
- **4-bit quantize:** Qwen ve Ministral 3B'de kayıp yok. Gemma E4B'de ve Ministral 8B'de atıf oranı belirgin düşüyor (0,99 → 0,89 ve 0,90 → 0,80).
- **"Bulunamadı" davranışı:** En iyisi Gemma (iki hassasiyette de 9/9). En zayıfı Ministral 3B (5–6/9). Eşik + model hattında bütün modeller 8–9/9; eşik işin büyük kısmını yapıyor, gereksiz ret ise 2–6/78.
- **Atıf:** Qwen en tutarlı (yanıtların %95–100'ünde atıf var), Ministral %80–91.
- **Uydurma sayı:** Bütün modellerde %3,5'in altında.
- **Dağıtım:** 6 GB'lık hedef donanıma yalnızca Qwen3.5-4B 4bit sığıyor (5,7 GB). Kalite farkı olmadığına göre pratik seçim bu model.
- **Sınırlılık:** Otomatik ölçütler anlam hatalarını kaçırıyor. Örneğin TS-028'de referans cevap "Hayır" olduğu hâlde hem Qwen hem Ministral "Evet" diye başlıyor. Kesin seçim için LLM hakem ve elle değerlendirme gerekiyor. Ayrıca link yönlendirme için yalnızca 1 soru vardı; yeni sette 11 soru var.

### 6.7 LLM hakem değerlendirmesi (7 Aralık 2026)

`scripts/llm_judge.py`: Her soru için 12 deneyin yanıtı tek istekte, model adları gizlenip sırası karıştırılarak hakeme veriliyor. Hakem soruyu, referans cevabı, beklenen davranışı ve modele verilen 5 chunk'ı görüyor. Puan vermeden önce her yanıtı referans ve belgeyle cümle cümle karşılaştırıyor (sınırın yönü, evet/hayır, koşullar). Puanlar:
- doğruluk: 0/1/2,
- sadakat: 0/1; yanıttaki bütün iddialar belgede var mı,
- davranış: 0/1; kapsam içinde yanıt vermek, kapsam dışında "bulunamadı" demek.

Sorunun sormadığı referans ayrıntılarının eksikliği puan düşürmüyor.

**Hakem: DeepSeek V4.1 Flash (OpenRouter).** Test edilen ailelerin dışından seçildi. Soru başına girdi yaklaşık 5.200 token.

Denenip bırakılan hakemler:
- Gemini 3.5 Flash: ücretsiz kota günde 20 istek.
- Kimi K3.1 Pro (NVIDIA API): sunucu aşırı yüklü (503).
- MiniMax M3.1 Flash ve Nemotron 3 Ultra: ince anlam hatalarını kaçırdı. TS-001'de Qwen "28 krediye kadar" kuralını "28 krediyi aşabilir" diye ters aktarıyor; bunu yalnızca Kimi ve DeepSeek yakaladı.

| Model | Hakem doğruluk (0–2) | Tam doğru | Yanlış | Sadakat | Sayı isabeti | Tepe VRAM |
|---|---|---|---|---|---|---|
| Qwen3.5-4B full | 1,49 | %58 | %9 | %60 | 0,75 | 11,0 GB |
| Qwen3.5-4B 4bit | 1,45 | %58 | %12 | %56 | 0,76 | **5,7 GB** |
| Gemma 4 E4B full | **1,70** | **%75** | %5 | **%93** | 0,76 | 16,6 GB |
| Gemma 4 E4B 4bit | 1,64 | %69 | %6 | %91 | 0,73 | 10,0 GB |
| Ministral 3 3B full | 1,27 | %45 | %18 | %50 | 0,79 | 13,2 GB |
| Ministral 3 3B 4bit | 1,32 | %50 | %18 | %50 | 0,79 | 8,1 GB |
| Qwen3.5-9B full | 1,64 | %69 | %6 | %80 | 0,75 | 19,0 GB |
| Qwen3.5-9B 4bit | 1,62 | %67 | %5 | %69 | 0,79 | 8,7 GB |
| Ministral 3 8B full | 1,67 | %72 | %5 | %77 | 0,80 | 18,9 GB |
| Ministral 3 8B 4bit | 1,60 | %69 | %9 | %68 | 0,80 | 7,2 GB |
| Qwen3.5-4B full · EmbeddingGemma 2 | 1,40 | %57 | %17 | %59 | 0,76 | 11,0 GB |
| Qwen3.5-4B full · COSMOS | 1,48 | %58 | %10 | %64 | 0,77 | 11,0 GB |

Bulgular:
- **Hakem, otomatik ölçütlerin göremediği farkları ortaya çıkarıyor.** Sayı isabetinde en iyi görünen Ministral 3B, hakeme göre en zayıf model (1,27–1,32). Gemma 4 E4B ise en iyi model (1,70). Model düzeyinde sayı isabeti ile hakem sıralaması uyuşmuyor; anlamsal benzerlik de hakem puanıyla zayıf ilişkili, çünkü embedding benzerliği "evet" ile "hayır"ı ayırt edemiyor.
- **Büyük modeller bu sefer fark yaratıyor.** 9B/8B'ye geçiş ortalama +0,25 puan getiriyor ve 4 karşılaştırmanın 4'ünde büyük model daha iyi. Otomatik ölçütlerde bu fark görünmüyordu.
- **4bit quantize (bitsandbytes NF4) kaybı küçük:** −0,07 ile +0,05 arasında.
- **Sadakat ihlalleri** çoğunlukla aynı biçimde: ana cevap doğru, ama yanına belgede olmayan bir ek iddia eklenmiş. Tipik örnek: "bu süre hem lisans hem lisansüstü için geçerlidir" (TS-054). Prompt'taki "lisans/lisansüstü ayrımına dikkat et" kuralı modelleri bu genellemeye itiyor. Kısa yanıt veren Gemma'da ihlal en az (%7–9).
- **Hataların kaynağı:** Tam doğru olmayan yanıtların yalnızca %12'sinde kanıt bağlamda yok. Kalan hataların çoğu, kanıt bağlamda olduğu hâlde dil modelinden geliyor.
- **Embedding değişimi** yine fark yaratmıyor (1,40–1,49).
- **Dağıtım ikilemi:** 6 GB'a sığan tek yapılandırma Qwen3.5-4B 4bit (1,45). Gemma 4 E4B (1,64–1,70) daha iyi, ama bitsandbytes ile 10 GB'ın altına inmiyor. Sonraki adım, Unsloth GGUF (Q4_K_M) ile Gemma 4 E4B ve Qwen3.5-9B'nin 6 GB'a sığıp sığmadığını ölçmek.

Çıktılar:
- `deneyler/dil_modeli/hakem.jsonl`: bütün hakemlerin kayıtları.
- `dokumanlar/raporlar/dil_modeli_raporu.html`: danışman raporu (`scripts/build_report.py`).
- `dokumanlar/raporlar/yanit_inceleme.html`: soru soru inceleme (`scripts/build_viewer.py`).

### 6.8 2. aşama: Ollama + Unsloth GGUF, 167 soru (7 Aralık 2026)

Klasör düzeni: deney sonuçları proje kökündeki `deneyler/<deney>/` klasörlerinde (her biri kendi `ayarlar.json`, `ozet.csv`, `soru_bazli.csv`, `hakem.jsonl` dosyasıyla), raporlar `dokumanlar/raporlar/` altında. Test seti ve bağlamlar `veriseti/degerlendirme/` altında kalıyor. Yeni deneyler `scripts/generate_ollama.py --deney <ad>` ile her zaman yeni klasöre yazılıyor; aynı klasörde farklı ayarla çalıştırma reddediliyor.

- Modeller: Unsloth GGUF Q4_K_M (Qwen3.5-4B, Gemma 4 E4B, Ministral 3 3B), Ollama 0.40.5, RTX 4050 Laptop. Aynı prompt (v1), greedy, 400 token, düşünme kapalı.
- Bağlamlar: 167 soru için `baglamlar/bge-m3_167.jsonl` (`build_contexts.py bge-m3 --etiket 167`). Metni değişmeyen 88 soruda 1. aşamayla birebir aynı.
- Hakem: DeepSeek V4.1 Flash, her soruda 3 yanıt tek istekte.

| Model | Hakem doğruluk | Sadakat | Bulunamadı (davranış) | Tepe VRAM | Hız |
|---|---|---|---|---|---|
| Gemma 4 E4B | 1,72 | %91 | 23/23 | 4,2 GB (GPU payı 0,56) | 42 t/s, ~7 sn |
| Qwen3.5-4B | 1,51 | %68 | 20/23 | 4,0 GB | 54 t/s, ~7 sn |
| Ministral 3 3B | 1,22 | %42 | 11/23 | 3,9 GB | 66 t/s, ~6 sn |

- 88 ortak soruda GGUF ≈ full: Qwen 1,49/1,49, Gemma 1,73/1,70, Ministral 1,30/1,27 (GGUF/full). bitsandbytes 4bit'ten hem iyi hem daha az bellek. Gemma 4 E4B artık 6 GB'a sığıyor.
- Tam doğru olmayan yanıtların ~%10'unda kanıt bağlamda yok; hataların çoğu dil modelinden.

Prompt v2 (`prompt.py` `SISTEM_V2`; deneyler `qwen_prompt_v2`, `gemma_prompt_v2`; v1 yanıtlarıyla aynı istekte puanlandı):
- Qwen: doğruluk 1,49 → 1,53, sadakat %64 → %69, birim ayrımlı sorularda sadakat %47 → %80, bulunamadı doğruluğu 1,74 → 1,91.
- Gemma: doğruluk 1,65 → 1,62, sadakat %87 → %90, bulunamadı doğru ret (otomatik) 23 → 21.
- Hakem göreli puanlıyor: aynı Gemma v1 yanıtları 3 modelli istekte 1,72, v2 ile birlikte 1,65 aldı. 0,1'in altındaki ortalama farklar tek başına yorumlanmamalı.
- Düşünme modu (Qwen): soru başına 4.700–6.400 token, ~95–130 sn; greedy decoding'de 4096 token'da bitmiyor (önerilen örnekleme: temperature 0.6, top_p 0.95, top_k 20). 167 soru ~5 saat; çalıştırılmadı.
- Sınırlılık: v2 kuralları test setindeki hatalara bakılarak yazıldı.

Çıktılar: `dokumanlar/raporlar/dil_modeli_raporu_gguf.html` (`scripts/build_report_gguf.py`), `dokumanlar/raporlar/yanit_inceleme_167.html` (`scripts/build_viewer.py --dizin dil_modeli_167`).

### 6.9 Uçtan uca test (12 Aralık 2026, 167 soru)

Ortak hat `scripts/pipeline.py` (retrieval → eşik kapısı → Ollama stream); test `scripts/run_e2e.py`, çıktılar `deneyler/uctan_uca_v1/`. Önceki deneylerden farkı: bağlam canlı hattan geliyor, eşiğin (0,83) altında dil modeli çağrılmıyor ("bulunamadı" dönüyor), ilk token süresi (TTFT) ölçülüyor.

| | Doğruluk | Sadakat | Davranış | TTFT (medyan) | Toplam (medyan) | Hız | VRAM (reranker dahil) |
|---|---|---|---|---|---|---|---|
| **Gemma 4 E4B, sadece metin** | 1,67 | %90 | %96 | **1,6 sn** | **4,9 sn** | 49 t/s | 4,9 GB |
| Gemma 4 E4B, orijinal (görsel modüllü) | 1,67 | %87 | %95 | 6,4 sn | 12,1 sn | 27–34 t/s | 5,7 GB |
| GGUF Gemma, 6.8 (kayıtlı bağlam, kapı yok) | 1,68 | %90 | %96 | – | – | 42 t/s | 4,2 GB |

- Üçü aynı istekte puanlandı. İki Gemma 7 soruda ayrışıyor (4'ü sadece metin, 3'ü orijinal lehine). Eşik kapısı ve canlı retrieval kaliteyi değiştirmiyor.
- Eşik kapısı: 26 soruda dil modeli çağrılmadı (20 bulunamadı, 4 link, 2 kaynaklı: TS-008 0,52, TS-011 0,50); bu sorularda yanıt 0,4 sn. 23/23 bulunamadı sorusu doğru reddedildi.
- Canlı bağlam 163/167 soruda kayıtlı bağlamla aynı; farklı 4 soruda (TS-032, 087, 110, 115) eşik kararı aynı, fark top-20 aday sınırında (embedding CPU'da, kayıtlı bağlam GPU fp16 ile üretilmişti).
- Kural tabanlı metrikler de aynı: sayı isabeti 0,688/0,688, token F1 0,508/0,511, atıf doğruluğu 0,719/0,733 (sadece metin/orijinal).

Yavaşlık ve çözümleri (16 GB RAM'li laptop):
- **`localhost` → `127.0.0.1`**: istek başına ~2 sn kazanç (`pipeline.py`, `generate_ollama.py`).
- **Orijinal Gemma RAM'e bağımlı**: Unsloth GGUF görsel/ses projektörüyle (mmproj, ~1 GB) geliyor, Ollama onu llama-server ile çalıştırıyor; model 5,7 GB, GPU'ya %56'sı sığıyor, kalanı CPU/RAM'de. Retriever (Python) ve tarayıcı belleği doldurunca Windows bu kısmı diske sayfalıyor: hız 44 → 24–34 t/s, prompt işleme 1,1 → 5–7 sn. Retriever kapalıyken Ollama sabit 44 t/s veriyor; torch thread ayarı ve `nvidia-smi` çağrıları etkisiz çıktı.
- **Sadece metin Gemma** (`gemma4-e4b-metin`, `scripts/ollama_metin_modeli.py`): projektör çıkarılınca Ollama kendi gemma4 motoruna geçiyor; 3,2 GB, tamamen GPU'da, 49 t/s, sayfalama yok. Aynı ağırlıklar; motor farklı olduğu için greedy yanıtlar kelime kelime aynı değil (12 yanıtın 3'ü birebir), içerik ve hakem puanı aynı. `pipeline.VARSAYILAN_MODEL` bu model.
- **Ollama prompt önbelleği**: llama-server her prompt'u RAM'de saklıyor (`--cache-ram`, varsayılan 8 GB); bizim sorularda işe yaramıyor, belleği 8 → 16 GB şişirdi. Ollama `LLAMA_ARG_CACHE_RAM=0` ortam değişkeniyle başlatılmalı (yalnızca llama-server ile çalışan modelleri etkiler).
- **Retriever belleği**: embedding CPU'da bf16 (2,4 → 1,6 GB, sorgu 0,19 → 0,08 sn, fp32 ile kosinüs ≥ 0,998); reranker `device_map` ile doğrudan GPU'ya (CPU'daki kopya 2,7 → 1,4 GB). Python süreci ~7,3 → ~6,5 GB.
- Ollama yeni açıldıktan hemen sonraki ilk model yüklemesi ara sıra `CUDA error` ile düşüyor; `model_yukle` bir kez yeniden deniyor.

### 6.10 Model değiştirme (12 Aralık 2026)

`scripts/model_degisim.py`, çıktılar `deneyler/model_degisim/`. Retriever yüklü (embedding CPU, reranker GPU), modeller sırayla seçildi, 3 tur:

| Seçilen model | Boşaltma + yükleme | Toplam VRAM | Hız |
|---|---|---|---|
| Gemma 4 E4B, sadece metin | ~5,5 sn | 4,6 GB | 49 t/s |
| Qwen3.5-4B | ~4,5 sn | 5,3 GB | 54 t/s |
| Ministral 3 3B | ~3,5 sn | 5,3 GB | 66 t/s |
| Gemma 4 E4B, orijinal | ~9,4 sn | 5,6 GB | 44 t/s |

- Reranker her değişimde GPU'da kaldı, retrieval 0,40 sn sabit; yükleme hatası olmadı.
- Değişimden sonraki ilk dil modeli çağrısı sonrakiler kadar hızlı (TTFT 1,3–1,8 sn); ısınma maliyeti yok. (Deneydeki ilk soru eşik altında kaldığı için ilk çağrı ikinci soru.)
- Disk önbelleği soğukken (makine yeni açılmış) ilk yükleme daha uzun: Qwen'de ~84 sn ölçülmüştü.
- UI için sonuç: model seçimi ayrı bir istek, 3,5–9,5 sn sürüyor; yükleme göstergesi yeterli, kuyruk ya da arka planda yükleme gerekmiyor. Aynı anda tek dil modeli (6 GB GPU); `pipeline.Pipeline.kilit` model değişimi ile soru-cevabı sıraya koyuyor.

### 6.11 Link modülü (12 Aralık 2026)

`scripts/linkler.py` (`LinkArama`), değerlendirme `scripts/eval_linkler.py`, çıktılar `deneyler/link_modulu/`. Bilgi tabanında metni olmayan sayfa, form ve dosyalar için `veriseti/linkler.json` ağacından bağlantı önerir.

- Link belgesi: benzersiz URL başına bir kayıt (1.616). Metni: o URL'ye götüren menü yolları (site > menü > sayfa), bu URL'den gelen chunk'ların belge başlıkları ve URL'deki dosya adı. E-posta, `internal:`/`entity:` ve sayfa içi bağlantılar dışarıda.
- Arama ana retrieval ile aynı: bge-m3 + BM25 (RRF, 20 aday) + bge-reranker-v2-m3. Modeller Retriever'dan paylaşılıyor, ek bellek yok; soru başına 0,19 sn. Link embedding'leri ilk çalıştırmada üretilip `veriseti/islenmis/embeddings/linkler_bge-m3.npy` olarak kaydediliyor (~65 sn).
- 11 beklenen linkin hepsi ağaçta var; 6'sı aynı zamanda chunk kaynak URL'si.

| Yöntem (11 link sorusu, URL birebir) | Hit@1 | Hit@3 | Hit@5 |
|---|---|---|---|
| Link modülü | 5 | 6 | 8 |
| Getirilen ilk 5 chunk'ın kaynak URL'leri | 5 | 5 | 5 |

- İki yöntem farklı soruları yakalıyor (modül: TS-101, 162, 165; chunk kaynakları: TS-096, 105). Elle bakınca modül TS-096'da (doğrudan FR-1153 ve FR-1445 dosyaları) ve TS-166'da (ÇAP/yan dal/yatay geçiş programları sayfası) da doğru; TS-105'te CİMER/bilgi edinme kanallarını veriyor. Gerçek kaçırılanlar TS-098 (TUM anlaşması) ve TS-164 (Bologna kataloğu: soruda "Bologna" geçmiyor).
- Link skoru (reranker) medyanları: link soruları 0,71, kapsam içi 0,09, bulunamadı 0,001; link/bulunamadı AUC 0,98. Eşik `LINK_ESIK = 0,3`: doğru linkler ≥ 0,40; bulunamadı sorularından yalnızca TS-097 (0,55, bir önceki yılın Erasmus sınav sonuçları PDF'i) geçiyor.
- Pipeline'a bağlandı: her soruda en çok 3 link (`linkler` alanı, UI'da "İlgili bağlantılar"). Eşik kapısı geçilemezse ve link varsa yanıt "bulunamadı" + bağlantılar (`kapi = esik_alti_link`).
- Hat düzeyinde (yanıt metni, link önerileri ya da eşik geçtiyse kaynak URL'leri): beklenen link 11 sorunun 8'inde kullanıcıya ulaşıyor (elle TS-166 ile 9); 23 bulunamadı sorusunun 1'inde link öneriliyor. Önceki durumda (6.9) model 0/11 sorunda beklenen linki verebiliyordu ve ayrı link önerisi yoktu.
- Sınırlılık: yalnızca 11 link sorusu var; eşik bu sorulara bakılarak seçildi.

### 6.12 Sohbete PDF yükleme (13 Aralık 2026)

`scripts/belge_yukle.py` (`OturumBelgesi`, `BelgeDeposu`), `pipeline.sor(..., belge=...)`, test `scripts/eval_belge_yukle.py`, çıktılar `deneyler/belge_yukleme_v2/` (ilk sürüm `deneyler/belge_yukleme/`).

- Eklenen PDF bilgi tabanına girmez; yalnızca o sohbetin bağlamında kalır (bellekte; 30 dk kullanılmazsa silinir, en fazla 5 belge; diske yazılmaz). PDF ekliyken eşik kapısı yok, dil modeli her zaman çağrılır; bağlamda PDF + bilgi tabanından 2 chunk.
- Metin sayfa sayfa çıkarılır (pdfplumber; tablolar markdown; iki sütunlu sayfalar sütun sütun okunur, aksi halde satırlar iki sütunu karıştırıyor). Metin katmanı olmayan (taranmış) PDF'te hata döner.
- PDF ≤ 5.000 token (~5–6 sayfa): tamamı sayfa işaretleriyle prompt'a. Daha uzunsa sayfa/paragraf sınırından ≤ 400 token'lık parçalar (her biri sayfa numarasını taşır; kaynak kartında "Sayfa n"); her soruda BM25 ilk 20 → reranker → skor sırasıyla ~5.000 token dolana kadar. Embedding hesaplanmaz.
- Bağlam prompt'a reranker skoruna göre sıralı girer (PDF parçaları ve bilgi tabanı chunk'ları birlikte); not: yüklenen belge YTÜ'ye ait olmayabilir.

| Test belgesi | Boyut | Kip | Hazırlık (ilk sürüm → şimdi) | Doğru |
|---|---|---|---|---|
| A. Dönem projesi esasları 2024 (FBE) | 4 s., 1.878 token | tam metin | 4,9 → 0,3 sn | 6/6 |
| B. EkoBot makalesi (iki sütun, içeriği bilgi tabanında yok) | 10 s., 10.932 token | parça | 13,6 → 1,6 sn | 8/8 |
| C. Lisansüstü usul ve esaslar 2025 (FBE) | 24 s., 19.527 token | parça | 23,5 → 3,1 sn | 2/2 |
| Kontrol: PDF ekli değilken makale sorusu | – | – | – | 1/1 ("bulunamadı") |

- Embedding'siz arama yeterli: uzun iki belgedeki 8 soruda doğru parçanın sırası BM25 → reranker ile embedding + BM25 hibritiyle aynı. Tüm parçaları reranker'a vermek de aynı sırayı veriyor ama soru başına 0,7–0,8 sn (BM25 ön elemesiyle ~0,3 sn).
- Sabit parça sayısı yetmiyor: B'de "GPT-4o" geçen parça üç yöntemde de 6. sırada; sabit 3 parçayla 13/17, bütçeyle 16–17/17.
- İlk token: tam metin kipinde ~1,9 sn, uzun belgede ~3,8 sn (prompt ~6.500 token).
- Düzeltilen hata: B'de bilgi tabanı sorusu (YTÜ kredi sınırı) sorulduğunda model makaledeki İzmir Ekonomi Üniversitesi yönetmelik alıntılarını (6/12 AKTS) YTÜ kuralı gibi verdi; bağlamın skora göre sıralanması (bilgi tabanı chunk'ı 0,999 ile [1] oldu) ve kısa not ile düzeldi.
- Belgede olmayan soruda (A: yayın şartı, B: GPU) model "belgede yok" diyor.
- Sınırlılık: 17 soruluk küçük test; doğruluk anahtar ifade + elle okuma ile.

### 6.13 Takip soruları (13 Aralık 2026)

`pipeline.sor(..., gecmis=[{"soru","yanit"}, ...])`, test `scripts/eval_takip.py`, çıktılar `deneyler/takip_sorulari_son/` (prompt denemeleri `takip_sorulari`, `_v2`, `_v3`).

- Geçmiş varsa soru önce dil modeliyle tek başına anlaşılır hale getirilir (son 2 tur, yanıtlar 400 karakterle kırpılır; num_predict 80, ~0,7 sn). Kurallar: "o/bu/orada/aynı" gibi göndermeleri konuyla değiştir, eksik konu/program adını geçmişten ekle; geçmişte olmayan bilgi (özellikle lisans/lisansüstü) ekleme; kendi başına anlaşılır ya da konu değiştiren soruyu değiştirme. Retrieval ve yanıt yeniden yazılmış soruyla yapılır.
- Yedek arama: yeniden yazılmış sorunun en iyi skoru eşiğin altındaysa "önceki soru + takip sorusu" ile bir kez daha aranır, eşiği geçerse o sonuç kullanılır.
- Test: 167 soruluk setten 24 takip sorusu (ilk tur sorusu + yanıtı uçtan uca testten) + 4 konu değiştiren kontrol sorusu. Ölçüt: hedef sorunun doğru belgesinin sırası ve eşik.

| Sorgu (24 takip sorusu) | doğru belge @1 | @5 | eşiği geçen |
|---|---|---|---|
| Ham takip sorusu | 15 | 20 | 16 |
| Önceki soru + takip (birleşik) | 10 | 22 | 23 |
| Yeniden yazım (v1 → v2 → v3 → son) | 18 → 16 → 17 → 17 | 23 → 23 → 24 → 23 | 23 → 22 → 21 → 22 |
| **Yeniden yazım + yedek arama (son)** | 16 | 23 | **24** |

- Konu değiştiren 4 kontrol sorusunda birleşik sorgu 2'sini bozuyor (@5: 2/4); yeniden yazım (v2'den sonra) bu soruları değiştirmiyor (@5: 4/4).
- Yedek arama 3 soruda devreye girdi (TS-014, TS-059, TS-003); üçünde de doğru belge ilk 3'te ve yanıt doğru.
- Prompt sorunları: v1 soruya "Lisans öğrencisi olarak" ekliyordu, v2 program adını düşürüyordu, v3'te prompt'taki örnek ("2026-2027 güz yarıyılı") soruya sızdı; örnek çıkarıldı.
- Süre: yeniden yazım medyan 0,74 sn, ilk token medyan 2,2 sn (geçmişsiz ~1,6 sn). 28 sorunun hepsinde dil modeli çağrıldı.
- Sınırlılık: prompt aynı 24 soru üzerinde düzeltildi (aşırı uyum riski); doğruluk belge sırası + elle okuma ile ölçüldü, hakem kullanılmadı. Yeniden yazım ayrı çağrı olduğundan testteki iki çağrı arasında küçük fark olabiliyor (TS-014).

**Bağımsız set** (`eval_takip.py --set yeni`, `deneyler/takip_sorulari_yeni/`): prompt ayarlanırken hiç bakılmamış 25 takip + 5 konu değişimi sohbeti (ilk tur ve hedef soruların hiçbiri ayar setinde yok); prompt ve yedek arama bu sete göre değiştirilmedi.

| Sorgu | Ayar seti (24): @1 / @5 / eşik | Bağımsız set (25): @1 / @5 / eşik |
|---|---|---|
| Ham takip sorusu | 15 / 20 / 16 | 13 / 20 / 16 |
| Önceki soru + takip | 10 / 22 / 23 | 13 / 19 / 25 |
| Yeniden yazım | 17 / 23 / 22 | 17 / 20 / 23 |
| Yeniden yazım + yedek arama | 16 / 23 / 24 | 17 / 21 / 25 |
| Konu değişimi kontrolleri, yeniden yazım @5 | 4/4 | 5/5 (birleşik sorgu: 4/5, @1 1/5) |

- @1 ve eşik ayar setiyle aynı düzeyde; @5 %96'dan %84'e düşüyor (ayar setine uyumun bir kısmı burada görünüyor). Yedek arama 2 soruda devreye girdi (TS-087'de doğru belgeyi 8. sıradan 1. sıraya getirdi).
- Yeniden yazım hataları (5/30): geçmişte olmayan bilgi eklemesi — "koop" (İşletmede Mesleki Eğitim) → "Erasmus+ stajı" (TS-072), siber güvenlik sorusuna önceki sorudaki "Bilgi Teknolojileri Tezsiz YL programında" eklenmesi (TS-117, yanıt "bulunamadı"), "danışmanın görevleri" → "doktora tez danışmanı" (TS-073); önceki soruyla takip sorusunu tek soruda birleştirme (TS-144); konu değişimi sorusuna "Bilgisayar Mühendisliği Bölümü'ndeki" eklenmesi (TS-018, retrieval etkilenmedi).
- TS-120'de doğru belge üç sorguda da ilk 10'da yok (takip sorusunun ifadesinden); TS-110 tek başına sorulduğunda da "bulunamadı" alıyor (takiple ilgisiz).

**Örneksiz prompt (son hali):** prompt'taki ayar setinden alınmış örnekler ("mezuniyet sınavında", "staj defterleri", "Erasmus+ hareketliliği için") çıkarıldı, kurallar aynı kaldı; iki set birer kez çalıştırıldı, başka değişiklik yapılmadı (`deneyler/takip_sorulari_genel_yeni/`, `takip_sorulari_genel_ayar/`).

| Yeniden yazım + yedek arama | Ayar seti (24): @1 / @5 / eşik | Bağımsız set (25): @1 / @5 / eşik | Konu değişimi (bağımsız, 5): doğru yanıt |
|---|---|---|---|
| Örnekli prompt | 16 / 23 / 24 | 17 / 21 / 25 | 5/5 |
| **Örneksiz prompt** | 17 / 23 / 24 | 18 / 21 / 25 | 4/5 |

- Takip sorularında örneksiz prompt aynı ya da 1 soru daha iyi; örnekler ayar setine özgü olduğundan örneksiz hali tutuldu.
- Yeni hata: konu değiştiren GRE/ALES sorusuna önceki konudan "Erasmus+ KA131 hareketliliği için" eklendi (TS-111), skor eşiğin altına düştü, yedek arama "önceki soru + takip" sorgusuna geçti ve o da yanlış belgeleri getirdi → "bulunamadı". Yedek aramanın bilinen zayıflığı: yeniden yazım konu değişimini kaçırırsa yedek de kaçırır.
- Diğer yeniden yazım hataları (TS-072 koop → Erasmus+, TS-117 program karışması, TS-073 doktora eklenmesi) örneksiz prompt'ta da sürüyor; bunlar için prompt değiştirilmedi.

### 6.14 Uygulama (app/, FastAPI + arayüz) entegrasyonu ve uçtan uca test (15 Aralık 2026)

Berat'ın backend'i (`app/`, main'den) kendi RAG hattını kullanıyordu; deneylerdeki geliştirmeler bu yapıya eklendi. Test `scripts/eval_uygulama.py` (istekler arayüzün kullandığı `/api/chat/stream` ve `/api/attachments/pdf`'e gider), çıktılar `deneyler/uygulama_v1/` (düzeltmelerden önce) ve `deneyler/uygulama_v2/`.

Eklenenler:
- Takip soruları: istekte `gecmis` (arayüz son 2 turu gönderir, "Yeni sohbet" sıfırlar); 6.13'teki yeniden yazım + yedek arama; aranan soru arayüzde kullanıcı sorusunun altında ("Aranan: ...").
- PDF: `belge_yukle.py` çıkarımı (tablolar markdown, iki sütun), 5.000 token bütçesi (`PDF_BUTCE_TOKEN`, eski 12.000 karakter sınırı yerine), bağlamda bilgi tabanından 2 chunk + "Yüklenen belge YTÜ'ye ait olmayabilir" notu (6.12).
- Linkler: `linkler.py` LinkArama (eski: eşiksiz BM25, bulunamadı sorularına hep 3 link). Her soruda, yanıt akışından sonra; eşik 0,3; "bulunamadı"da uygun link yoksa birimin iletişim sayfası.
- Varsayılanlar: Ollama 127.0.0.1, model metin-only Gemma, keep_alive -1 (birimsiz "-1" metni Ollama'da 400 veriyordu), Ministral prompt v1. Orijinal Gemma model listesinden çıkarıldı (GPU payı 0,56, 25 t/s; yalnızca metin modelinin kaynağı). Model değişiminde diğer model VRAM'den boşaltılır. Embedding CPU'da bf16. Model seçici öğrenci modunda da var.
- Gecikme düzeltmesi: backend her Ollama çağrısında yeni `httpx.AsyncClient` açıyordu (Windows'ta ~0,2 sn, istek başına 3 kez); paylaşılan istemci + model listesi önbelleği ile ilk token medyanı 2,27 -> 1,77 sn.
- Açılışta dil modeli ısınma çağrısı: model önceden yüklüyken uygulama yeniden başlatılıp reranker GPU'ya yüklenince ilk istekte prompt işleme 4 token/sn'ye düşüp ~1 dk sürdü (sonraki çağrılar normal).

| uygulama_v2 | Sonuç |
|---|---|
| 167 soru, hata | 0 |
| Bağlam / eşik kapısı referansla (uctan_uca_v1) aynı | 167/167, 167/167 |
| Yanıt aynı (atıf biçimi ayıklanınca) | 165/167 (2 fark backend son işleminden: geçersiz atıf silme, ÖBS notu) |
| "Bulunamadı" soruları doğru ret / gerçek link önerilen | 23/23 / 1 (TS-097) |
| Link soruları beklenen link (URL birebir) | 5/11 (uygulama_v1: 1/11; elle TS-096, TS-166 da doğru) |
| Kapsam içi sorularda ek link gösterilen | 41/133 |
| İlk token / toplam medyan (istemci, LLM çağrılan) | 1,77 / 5,18 sn (referans 1,60 / 4,91) |
| Takip: ayar seti @1/@5/eşik | 17 / 23 / 24 (24 soru) |
| Takip: bağımsız set @1/@5/eşik | 18 / 21 / 25 (25 soru) |
| Takip: yeniden yazım / ilk token medyan | 0,73 / 2,55 sn |
| PDF (17 soru) | 16/17 (A 5/6, B 8/8, C 2/2, kontrol 1/1); ilk token A 2,1, B/C 4,0 sn |

- PDF A'daki yanlış (Turnitin oranları): referansta da model "bulunamadı" ile başlıyordu, oranları yanıtın devamında verdiği için doğru sayılmıştı; prompt başlığındaki küçük farkla greedy çıktı değişti. Modelin bu sorudaki zayıflığı.

Model değiştirme (her geçişte 2 soru; ilk soru model yüklemeyi içerir):

| Model | 1. soru | 2. soru | t/s | Yüklü model |
|---|---|---|---|---|
| Gemma 4 E4B metin | 4,9 sn | 7,0 sn | 48 | yalnızca kendisi, 3,2 GB |
| Qwen3.5-4B | 10,8 sn | 6,2 sn | 53 | yalnızca kendisi, 3,5 GB |
| Ministral 3 3B | 7,3 sn | 7,7 sn | 65 | yalnızca kendisi, 3,3 GB |
| Gemma 4 E4B metin (geri dönüş) | 11,4 sn | 7,0 sn | 48 | yalnızca kendisi |

- Berat'ın 20 birim testi geçiyor (Ministral prompt beklentisi v1'e, embedding mock'u yeni parametreye göre güncellendi).

**Eşik 0,83 -> 0,5 (15 Aralık 2026):** "Hafta sonu staj yapabilir miyim, cumartesi günleri staj gününe sayılır mı?" sorusunda doğru belgeler (Staj Yönergesi ve EEF Staj İlkeleri'ndeki "iş günü" tanımı) ilk iki sıradaydı, ama reranker skoru 0,75 olduğu için eşik (0,83) yanıtı engelledi. Test setindeki sorular belgelerin diline yakın yazıldığı için kapsam içi 133 sorunun 131'i 0,83'ün üstünde; gündelik sorularda skor düşebiliyor, yani test seti eşiğin maliyetini olduğundan düşük gösteriyor.
- Karar: eşik tüm modeller için 0,5 (`app/config.py` `RERANKER_THRESHOLDS`). Eşik artık yalnızca gerçekten alakasız soruları kesiyor; sınırdaki kapsam dışı soruları dil modeli kendisi reddediyor.
- 167 soruda yalnızca iki sonuç değişiyor: TS-008 (kapsam içi, 0,52) artık yanıtlanıyor ve doğru; TS-156 (kapsam dışı, 0,70) dil modeline gidiyor, Gemma reddediyor. "Bulunamadı" 23/23 korunuyor (Gemma ile), eşik yüzünden yanıtlanmayan kapsam içi soru 2 -> 1 (TS-011, 0,498).
- Sınırlılık: 0,5'te eşiği geçen 4 kapsam dışı sorunun (TS-156, 157, 153, 097) 4'ünü Gemma reddediyor, ama Ministral TS-156'ya uydurma yanıt veriyor. Qwen/Ministral seçiliyken kapsam dışı sorularda uydurma riski 0,83'e göre daha yüksek.

**Gündelik dille 9 soru (eşik 0,5, Gemma):** Kullanıcının yazdığı gündelik ifadeli sorular. Embedding top-1 kosinüs karşılaştırması: test setinde kapsam içi medyan 0,729 (en düşük 0,610), kapsam dışı medyan 0,577 (en yüksek 0,703). Gündelik sorular 0,58-0,71 aralığında, yani kapsam dışıyla örtüşüyor; eşik için embedding tek başına kullanılamaz, reranker gerekli.

| Soru | Emb. kos. | Reranker | Sonuç |
|---|---|---|---|
| reis akademik takvimde güz yarıyılı ders seçimleri ne zaman | 0,621 | 0,42 | bulunamadı (aynı soru "reis" olmadan 0,93 ve doğru) |
| staj belgelerini nasıl hazırlamam lazım | 0,682 | 0,87 | yanıt, staj formları + Erasmus karışık |
| en fazla kaç kredilik ders alabiliyom | 0,684 | 0,96 | doğru (25/28 kredi) |
| bahar yarıyılı vize/final aralıkları ve derslerin son günü | 0,671 | 0,86 | doğru |
| erasmus başvurusu için hangi şartlar | 0,710 | 0,98 | doğru |
| erasmusa nasıl başvuruluyo | 0,688 | 0,99 | doğru |
| pc mühendisliğinde mezun olmak için kaç kredi | 0,581 | 0,04 | bulunamadı; bölümün toplam mezuniyet kredisi/AKTS bilgisi bilgi tabanında yok, ret doğru |
| mezun olmak için kaç gün staj | 0,682 | 0,74 | karışık yanıt; bağlam Erasmus ağırlıklı, BLM'nin 30+30 iş günü bilgisi ("Çalışılan iş günlerinin zorunlu staja saydırılması" duyurusu) bağlama girmedi |
| 60 günlük stajın hepsi aynı yerde yapılabilir mi | 0,632 | 0,66 | net olmayan yanıt; bilgi tabanında bununla ilgili açık bir kural bulunamadı |

- Sorunlar eşikten çok retrieval'da: soruya eklenen hitap sözcüğü ("reis") skoru 0,93'ten 0,42'ye düşürüyor; "kaç gün staj" gibi kısa sorularda Erasmus belgeleri staj yönergelerinin önüne geçiyor.

**Her soruda yeniden yazım (15 Aralık 2026):** Yukarıdaki bulgu üzerine yeniden yazım yalnızca takip sorularında değil, her soruda çalışıyor. Neden: kullanıcılar gündelik dille yazıyor (hitap, ağız/argo yazım, "pc" gibi kısaltmalar); reranker bu ifadelere duyarlı ve eşik bu yüzden ilgili soruları kesebiliyor. Bedeli soru başına 0,3-1 sn; öğrenci işleri sohbeti için kabul edilebilir.
- Geçmiş yoksa ayrı bir "soru düzeltici" prompt'u (`scripts/pipeline.py` `SORU_DUZELT_SISTEM`): hitap/dolgu sözcüklerini çıkar, yazım ve ağız hatalarını düzelt, kısaltmaları aç, bilgi ekleme, düzgün soruya dokunma. Prompt'ta örnek yok; kurallar yukarıdaki 9 soruya bakılarak yazıldı ama bu sorulara özgü sözcük içermiyor.
- Takip prompt'una aynı dil düzeltme kuralı (kural 4) eklendi; kural 3 "geçmişten bir şey ekleme" olarak yumuşatıldı.
- Yedek arama: düzeltilmiş soru eşiğin altındaysa geçmiş yoksa özgün soruyla bir kez daha aranıyor.
- Hızlı kontrol (9 soru + hafta sonu sorusu, 167 soruluk ölçüm yapılmadı, arayüzden elle denenecek): "reis ... ders seçimleri" 0,42 -> 0,88 ve yanıtlanıyor; "pc mühendisliği" -> "Bilgisayar mühendisliği" (bilgi yok, ret doğru); "kaç gün staj" hâlâ karışık; "hafta sonu staj yapabilir miyim" yedek aramayla eşiği geçiyor ama yanıt net değil. Eşik (0,5) yeniden yazımdan sonra tekrar değerlendirilecek.

**Eşiksiz smoke test (15 Aralık 2026, `deneyler/esiksiz_smoke`):** Eşik 0 (reranker'ın ilk 5 chunk'ı her zaman dil modeline gidiyor), karar LLM'de.
- 23 kapsam dışı soru: Gemma 23/23 reddetti (çoğu "bulunamadı" dedikten sonra bağlamdaki yakın bilgiyi de özetliyor). Ministral 13/23'e yanıt uydurdu (ör. TS-091'de belgede olmayan öğrenci numarası/AGNO, TS-158'de ALES ücreti); 13'ünün 12'si 0,1'in üstünde skor aldığı için düşük bir taban eşik Ministral'i korumuyor.
- Eşiğin kestiği kapsam içi TS-011 (0,498) doğru yanıtlandı.
- Gündelik sorularda (Gemma) kazanç sınırlı: "...öğrenebilir miyim?" sorusunda doğru chunk 1. sırada olduğu halde model de "bulunamadı" dedi; hafta sonu sorularında "doğrudan bilgi yok, ancak..." diye kısmi yanıt verdi; "60 gün aynı yerde" sorusuna Erasmus belgesine dayanarak yanlış temelli "Evet" dedi; "hoca şikayeti" sorusuna lisansüstü etik yönergesinden yanıt verdi. Yemekhane, eduroam, maç sonucu reddedildi.
- Sonuç: Gemma ile eşiği kaldırmak kapsam dışı sorularda güvenli görünüyor, ama düşük skorlu gündelik soruların çoğu eşiksiz de iyi yanıtlanmıyor; sorun büyük ölçüde retrieval ve ifade. Ministral eşiksiz kullanılamaz.

**Yedek arama smoke test (15 Aralık 2026, `deneyler/yedek_arama_smoke`):** Test setindeki 30 kapsam içi soru gündelik dille yeniden yazıldı ("büte hangi notlarla girebiliyoz", "çap a ne zaman başvurulur abi" vb.). Eşik 0,5 (değiştirilmedi).
- Eşiği geçen: asıl soruyla 21-22/30, yeniden yazılmış soruyla 25/30, yedek arama dahil 26/30. Yeniden yazım 4 soruyu kurtardı (TS-011 0,04 -> 0,82; TS-018 0,12 -> 0,74; TS-108 0,18 -> 0,79; TS-012 0,36 -> 0,64).
- Yedek arama 30 sorunun 1'inde devreye girdi ve onu kurtardı: TS-061'de yeniden yazım "MÜDEK"i "müfredat"a çevirdi (0,16), asıl soru 0,69 ile geçti. Yani yedek arama yeniden yazımın soruyu bozduğu durumda işe yarıyor; seyrek tetikleniyor, maliyeti tek bir ek arama (~0,2-1 sn, LLM yok).
- Yeniden yazımın zararı: 2 soruda eşik geçildiği halde hedef belge ilk 5'ten düştü (TS-084, TS-145); bunları yedek arama yakalamıyor çünkü eşik geçilmiş.
- İkisinin de kurtaramadığı 4 soru: TS-001 (iki soru bir arada), TS-021 ("çap" kısaltması açılmadı), TS-083 ve TS-087 (doğru belge 1-2. sırada ama skor 0,09/0,29). Bunlar "bulunamadı" olarak kabul edildi.
- Karar: yedek arama uygulamadan kaldırıldı (takip soruları dahil). Seyrek devreye giriyor ve yeniden yazım sonrası en sık görülen zararı (hedef belgenin eşik geçildiği halde ilk 5'ten düşmesi) zaten yakalamıyor. Not: takip sorularında 6.13'teki ölçümlerde 2-3 soruyu kurtarmıştı; bu kazanç kabul edilerek vazgeçildi. `scripts/pipeline.py` deney kodunda yedek arama duruyor (6.13 sonuçları onunla üretildi).

**"Önce asıl soru" smoke test (15 Aralık 2026, Qwen3.5-4B, `deneyler/once_asil_smoke`):** A = her soruda yeniden yazım (şu anki), B = önce asıl soruyla ara, eşiğin altındaysa yeniden yaz. Eşik geçen / hedef @1 / hedef @5:

| Grup | n | A (her zaman) | B (önce asıl) |
|---|---|---|---|
| Gündelik (geçmiş yok) | 30 | 22/15/25 | 24/16/26 |
| Takip, ayar seti | 24 | 23/15/23 | 23/15/20 |
| Takip, bağımsız set | 25 | 23/15/20 | 25/14/21 |
| Konu değişimi | 9 | 8/7/8 | 9/8/9 |

- Geçmiş yoksa B biraz daha iyi: yeniden yazımın soruyu bozduğu durumlar (TS-061 "müdek" -> "müdürü", TS-145 "danışman ne zaman atanıyo" 0,89 -> 0,07) hiç oluşmuyor.
- Takip sorularında B riskli: konusu yazılmayan takip sorusu 8 sohbette eşiği yanlış belgelerle geçiyor (ör. "peki çift anadal öğrencileri için bu sınır ne?" 0,91, hedef ilk 5'te yok); üstelik bu durumda dil modeli soruyu geçmiş olmadan görüyor. Kullanıcının örneği ("buna göre dönemde 14 ders varsa...") de B'de 0,58 ile yanlış belgelerle geçiyor.
- Qwen'in yeniden yazımı Gemma'dan zayıf: "büte" -> "BÜTE ... girebilmiştir?" (Gemma: "Bütünleme sınavına..."), bir soruda talimat metnini çıktı olarak verdi ("Yeni bir konuya geçildiği için soru değiştirilmedi."), birkaç soruyu düz cümleye çevirdi. Kullanıcının örneğindeki hatalı yeniden yazım da Qwen'den.
- Karar: takip soruları her zaman yeniden yazılıyor; sohbetin ilk sorusu yalnızca asıl soru eşiğin altında kalırsa yeniden yazılıyor. Geçmişe önceki soru, o turda yeniden yazıldıysa yeniden yazılmış haliyle, yazılmadıysa asıl haliyle giriyor (arayüz `yeni_soru`yu saklıyor). Yeniden yazım çıktısına ek koruma (soru işareti vb.) konmadı; gözlenen hatalara göre yazılmış bir kural olacağı için.
