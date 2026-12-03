# Ara_Proje

**Yıldız Teknik Üniversitesi Bilgisayar Mühendisliği Bölümü**  
**BLM3010 Bilgisayar Projesi (2026–2027 Güz)**

* **Proje Başlığı:** RAG ve Dil Modeli Destekli Öğrenci İşleri Chatbot Uygulaması
* **Danışman:** Dr. Ahmet ELBİR
* **Geliştiriciler:**
  * Berat YAVUZ (23011097)
  * Muhammet Sezai İNCE (23011013)

---

Chatbot, Yıldız Teknik Üniversitesi öğrencilerinin ders kaydı, sınav, staj, ara/bitirme projesi, mezuniyet, yatay geçiş, ÇAP/yandal, lisansüstü süreçler ve Erasmus+ gibi konulardaki sorularını üniversitenin resmî mevzuat dokümanlarına dayanarak, lisans/lisansüstü ayrımını gözeterek ve kaynak göstererek (`[1]`, `[2]`) yanıtlar. Cevabı bilgi tabanında yer almayan konularda halüsinasyon üretmek yerine çekimser kalır ve `linkler.json` üzerinden ilgili resmi YTÜ web sayfasına yönlendirir.

## Sistem Mimarisi

```text
[Çevrimdışı Bilgi Tabanı Hattı]
5 Resmi YTÜ Kaynağı (ogi, fbe, ce, erasmus, elk)
  ├─> convert.py         -> veriseti/islenmis/belgeler.jsonl (278 aktif resmi doküman, 196 yapısal tablo)
  ├─> build_link_tree.py -> veriseti/linkler.json (1.988 düğümlü yönlendirme ağacı)
  ├─> chunk.py           -> veriseti/islenmis/chunks.jsonl (6 yapısal tipte 2.678 chunk)
  └─> embed.py           -> veriseti/islenmis/embeddings/bge-m3.npy (2678 x 1024 yoğun vektör matrisi)

[Çevrimiçi Sorgu ve Yanıt Üretim Hattı]
Öğrenci Sorusu (q)
  ├─> Yoğun Arama (BAAI/bge-m3 kosinüs benzerliği, top-20) ─┐
  └─> Seyrek Arama (Türkçe F5 gövdelemeli BM25, top-20)    ─┴─> RRF Birleştirme (c=60)
                                                                      │
                                                                      ▼
                                              Cross-Encoder Reranker (BAAI/bge-reranker-v2-m3)
                                                                      │
                                            ┌─────────────────────────┴─────────────────────────┐
                                    top-1 skoru < 0.83                                  top-1 skoru >= 0.83
                                            │                                                   │
                                            ▼                                                   ▼
                           "Bilgi bulunamadı" + linkler.json                   Üst-5 Chunk ([1]..[5]) + prompt.py
                              Resmi Sayfa/Form Yönlendirmesi                     Açık Kaynaklı Dil Modeli (LLM)
                                                                                                │
                                                                                                ▼
                                                                                Kaynak Atıflı ([1], [2]) Yanıt
```

Mimari şemanın yüksek çözünürlüklü görseli [`dokumanlar/mimari/algoritma_semasi.png`](dokumanlar/mimari/algoritma_semasi.png) ve [`rapor/assets/algoritma_semasi.png`](rapor/assets/algoritma_semasi.png) konumlarında yer almaktadır.

---

## Dizin Yapısı

```text
Ara_Proje/
├── dokumanlar/
│   ├── literatur/                  # 26 makalelik doğrulanmış literatür taraması (Excel, CSV, PDF'ler, README)
│   ├── mimari/                     # Uçtan uca RAG sistem mimarisi ve akış şeması (algoritma_semasi.png)
│   ├── modeller/                   # Gemma 2/3/4 ve Qwen 2.5/3 (1B–9B) dil modeli araştırma tablosu
│   └── calisma_notlari.md          # Parçalama, OCR, embedding, reranker, eşik ve LLM deney çalışma notları
├── notebooks/
│   ├── 01_embedding_karsilastirma.ipynb # 5 embedding modeli + Türkçe F5 BM25 + RRF karşılaştırma deneyleri
│   ├── 02_reranker_karsilastirma.ipynb  # 5 embedding × 3 Cross-Encoder reranker matrisi ve AUC/eşik analizi
│   └── 03_dil_modeli_colab.ipynb        # Colab GPU üzerinde aday dil modellerinin yanıt üretim deney defteri
├── rapor/                          # Overleaf ile senkronize LaTeX ara rapor kaynak dosyaları
│   ├── RDTemplate.tex              # Bölüm 1 (Giriş), Bölüm 2 (Analiz & Fizibilite), Bölüm 3 (Sistem Tasarımı)
│   ├── kaynaklar.bib               # 26 akademik kaynağın BibTeX veri tabanı
│   └── assets/                     # Rapor görselleri (logo.png, ara_proje_gantt.png, algoritma_semasi.png)
├── veriseti/
│   ├── islenmis/
│   │   ├── belgeler.jsonl          # Resmi belgelerden oluşan temizlenmiş Markdown bilgi tabanı (278 aktif belge)
│   │   ├── chunks.jsonl            # Belge türüne duyarlı parçalanmış 2.678 bilgi parçası (chunk)
│   │   └── embeddings/             # 5 embedding modeli için vektör matrisleri (.npy) ve meta verileri (.json)
│   ├── degerlendirme/
│   │   ├── test_seti_1_parti.jsonl # 105 soruluk 1. parti değerlendirme soru seti (TS-001..TS-105, Şema v2)
│   │   ├── test_seti_2_parti.jsonl # 62 soruluk 2. parti değerlendirme soru seti (TS-106..TS-167, Şema v2)
│   │   ├── test_seti.jsonl         # 167 soruluk birleştirilmiş tam altın standart değerlendirme seti
│   │   ├── baglamlar/              # Dil modeli deneyleri için önceden çekilmiş top-10 reranker bağlamları
│   │   └── README.md               # Test veri kümesi dağılımı ve Şema v2 dokümantasyonu
│   ├── sft/
│   │   ├── sft_taslak.jsonl        # Test setinde kullanılmayan 70 SSS'den üretilmiş 187 örneklik SFT veri seti
│   │   └── README.md               # Sıfır veri sızıntısı (zero data leakage) ve SFT şema dokümantasyonu
│   ├── linkler.json                # 1.988 düğümlü web bağlantı ağacı (5 birim sitesi yönlendirme indeksi)
│   └── kaynaklar.json              # Ham dosyaların kaynak URL ve sayfa meta verileri
├── scripts/
│   ├── scrape_*.py                 # ogi, fbe, elk, erasmus ve ce resmi web siteleri veri kazıma betikleri
│   ├── prepare_office.py           # .doc/.xls/.htm -> .docx/.xlsx ve Word otomatik numaralandırma dönüşümü
│   ├── convert.py                  # Tüm ham belgeleri yapısal Markdown/tablolu belgeler.jsonl'a dönüştürme
│   ├── build_link_tree.py          # Yönlendirme bağlantı ağacı (linkler.json) oluşturma
│   ├── chunk.py                    # Belge türüne duyarlı 6 tipli parçalama hattı (chunks.jsonl)
│   ├── embed.py                    # Çoklu embedding modeli kodlama ve önbellekleme
│   ├── retrieval.py                # Yoğun arama, F5 BM25, RRF, Cross-Encoder reranker, eşik ve değerlendirme
│   ├── prompt.py                   # Sistem istemi (SISTEM), kaynak biçimlendirme ve atıf çıkarma
│   ├── build_contexts.py           # Test soruları için üst-10 bağlamlarını önceden hesaplama
│   └── generate.py                 # HuggingFace dil modelleriyle (full/8-bit/4-bit) yanıt üretim modülü
├── requirements.txt                # Python kütüphane bağımlılıkları
└── README.md
```

---

## Proje İlerleme Durumu

- [x] **Veri toplama ve yapısal dönüştürme** (`veriseti/islenmis/belgeler.jsonl` — 5 birimden 278 aktif resmi belge, 196 tablo, bilgi tabanı dışı tutulan 126 SSS, `linkler.json`)
- [x] **Akademik literatür taraması ve fizibilite analizi** (6 temada 26 hakemli makale, Ara Rapor-1 Bölüm 1 ve Bölüm 2 + danışman geri bildirim revizyonları)
- [x] **Belge türüne duyarlı parçalama (chunking)** (`veriseti/islenmis/chunks.jsonl` — 278 aktif belgeden 6 yapısal tipte **2.678 chunk**, medyan 193 / maks 497 token)
- [x] **Embedding, hibrit arama ve reranker karşılaştırması** (5 embedding modeli + Türkçe F5 BM25 + RRF + 3 Cross-Encoder reranker; seçilen hat: `bge-m3 + BM25 (RRF)` + `bge-reranker-v2-m3`, karar eşiği $\tau = 0.83$)
- [x] **Altın standart değerlendirme test soru seti — 1. ve 2. Parti + canlı URL doğrulaması** (`veriseti/degerlendirme/test_seti.jsonl` — toplam **167 soru**: 105 1. parti + 62 2. parti; birebir `kanit` metni, `madde`, `soru_bicimi` ve tamamı canlı doğrulanmış **99 benzersiz URL**)
- [x] **Dil modeli araştırma tablosu ve yanıt üretim altyapısı** (`dokumanlar/modeller/dil_modeli_arastirma_tablosu.md`, `scripts/prompt.py`, `scripts/build_contexts.py`, `scripts/generate.py`, `notebooks/03_dil_modeli_colab.ipynb`)
- [x] **Sıfır veri sızıntılı SFT veri seti taslağı + canlı link kontrolü** (`veriseti/sft/sft_taslak.jsonl` — test setinde hiç kullanılmayan 70 SSS sorusundan çoğaltılmış **187 örnek**: 141 kaynaklı yanıt, 34 çekimser kalma, 12 link yönlendirme)
- [x] **Ara Rapor-2 Sistem Tasarımı (Bölüm 3.1 ve 3.2)** (`rapor/RDTemplate.tex` — Overleaf ile senkronize Sistemin Genel Görünümü ve Önerilen Metot, Materyal ve Veri Kümesi)
- [ ] **Ara Rapor-2 Kullanılan Yöntemler (Bölüm 3.3) ve 167 soruluk tam test seti bağlam/retrieval güncellemesi**
- [ ] **Dil modeli karşılaştırma deneyleri ve QLoRA ince ayarı (SFT)** (Colab/Kaggle GPU üzerinde aday modellerin `full`/`8bit`/`4bit` çalıştırılması ve QLoRA adaptasyonu)
- [ ] **Backend servisi ve sohbet arayüzü** (FastAPI + kaynak gösteren Gradio/Streamlit arayüzü + `linkler.json` yönlendirme entegrasyonu)
- [ ] **Uçtan uca değerlendirme ve Final Raporu** (RAGAS metrikleri ve karşılaştırmalı performans analizi)

---

## 1. Bilgi Tabanı ve Belge Türüne Duyarlı Parçalama (`belgeler.jsonl` & `chunks.jsonl`)

### 1.1. Birimlere Göre Resmi Belge ve Chunk Dağılımı

Ham veri hazırlama aşamasında ikili Office dosyaları (`.doc`/`.xls`) ve Word otomatik madde/fıkra numaralandırmaları (`ConvertNumbersToText`) `prepare_office.py` ile dönüştürülmüş; boş şablonlar, kişisel veri içeren listeler ve yürürlükten kalkmış eski mevzuat kopyaları elenirken 2026–2027 Bilgisayar Mühendisliği haftalık ders programları (`LisansV6`, `LisansustuV4`, `BT_V5`, `SiberGuvenlikV3`) ve ÇDTP belgeleri metin katmanlarıyla bilgi tabanına dahil edilmiştir.

| Birim Kodu | Kurumsal Kaynak | Kapsanan Belge Türleri | Aktif Belge | Chunk Sayısı | Ort. Chunk/Belge |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `erasmus` | Erasmus+ Koordinatörlüğü (`erasmus.yildiz.edu.tr`) | 96 süreç ve bilgilendirme sayfası; KA131/KA171 el kitapları, çağrı metinleri, hibe/kontenjan tabloları ve otomasyon kılavuzlarından oluşan 26 ek belge | 122 | 861 | 7,1 |
| `ogi` | Öğrenci İşleri Daire Başkanlığı (`ogi.yildiz.edu.tr`) | 1 yönetmelik, 14 yönerge, 11 senato esas ve ilkesi, 4 öğrenci affı esası, 15 iş akışı, 12 bilgilendirme ve 3 eki, 4 sayfa, 3 form, 2 not dönüşüm tablosu, 1 akademik takvim | 70 | 1.024 | 14,6 |
| `fbe` | Fen Bilimleri Enstitüsü (`fbe.yildiz.edu.tr`) | 6 lisansüstü mevzuat/esas, 13 sistem kılavuzu, 6 akademik takvim, 20 bilgilendirme sayfası; tez yazım kılavuzu ve kontenjan/dönüşüm tablolarından oluşan 15 ek belge | 60 | 606 | 9,9 |
| `ce` | Bilgisayar Mühendisliği Bölümü (`ce.yildiz.edu.tr`) | 13 staj yönerge/takvim/form belgesi, 4 haftalık ders programı, 4 ara/bitirme projesi esası, 3 ÇDTP duyuru ve proje belgesi | 24 | 168 | 7,0 |
| `elk` | Elektrik-Elektronik Fakültesi (`elk.yildiz.edu.tr`) | 39 sayfalık YTÜ Öğrenci Rehberi ve 1 fakülte iletişim sayfası | 2 | 19 | 9,5 |
| **Toplam** | **5 Birim / 23 Alt Kategori** | **`linkler.json`: 1.988 düğümlü yönlendirme ağacı** | **278** | **2.678** | **9,6** |

> **Not:** Ham dönüştürme çıktısı `belgeler.jsonl` içinde 279 kayıt yer almakta olup `fbe` altındaki taranmış *Tezlerin Elektronik Ortam İşlemleri* PDF belgesi metin katmanı (OCR) bozuk olduğu için kalite filtresiyle `chunk.py` aşamasında elenmiş ve aktif bilgi tabanı **278 resmi doküman** üzerinden kurulmuştur.

### 1.2. Yapısal Parçalama (Chunking) Stratejileri (`scripts/chunk.py`)

Mevzuat metinlerinde sabit karakter uzunluklu bölme yapılması madde sınırlarını ve tablo satırlarını bozduğundan, `BAAI/bge-m3` tokenizer'ı ile **500 token** üst sınırını (bölümlerde en fazla 60 token örtüşme, tablo satırlarında ~200 token grup hedefi) esas alan kural tabanlı parçalama uygulanmıştır. Her parçanın `embed_metin` alanına `[Birim] Belge Başlığı > Bölüm > Madde` bağlam öneki eklenmiştir:

| Chunk Tipi (`tip`) | Adet | Oran (%) | Token (Medyan / Maks.) | Uygulama Kuralı |
| :--- | :---: | :---: | :---: | :--- |
| `tablo_satiri` | 980 | %36,6 | 174 / 494 | Akademik takvim, not dönüşüm, ders programı ve kontenjan tablolarının `"Sütun: Değer"` cümlelerine çevrilerek gruplanan satırları |
| `madde` | 836 | %31,2 | 197 / 497 | Yönetmelik, yönerge ve senato esaslarında `MADDE N` veya `Geçici Madde N` sınırlarına göre ayrılan (uzunsa fıkra/bentten bölünen) maddeler |
| `bolum` | 721 | %26,9 | 448 / 494 | Başlık (`##`) ve paragraf sınırlarına göre en fazla 60 token örtüşmeyle bölünen kılavuz, el kitabı ve bilgilendirme sayfaları |
| `tam_belge` | 101 | %3,8 | 279 / 496 | Tek parçada bütünlüğü korunan kısa belgeler, iş akışları (`İA-*`) ve formlar (`FR-*`) |
| `onsoz` | 24 | %0,9 | 101 / 377 | Madde veya kural yapılı mevzuat belgelerinde ilk maddeden önce yer alan amaç, kapsam ve karar bilgileri |
| `numarali` | 16 | %0,6 | 401 / 479 | `MADDE` ibaresi taşımayan senato esaslarındaki `1.`, `2)` biçimli numaralı kuralların bölünmeden gruplanan parçaları |
| **Toplam** | **2.678** | **%100,0** | **193 / 497** | **512 token sınırını aşan parça sayısı: 0 (ortalama: 258 token)** |

---

## 2. Geri-Getirme (Retrieval), Reranker ve Karar Eşiği Deneyleri (`scripts/retrieval.py`)

1. parti değerlendirme veri kümesi (105 soru: 90 kapsam içi + 15 kapsam dışı) üzerinde 5 farklı 1B-altı embedding modeli, Türkçe eklemeli yapı için kelimelerin ilk 5 harfini kök alan **F5 gövdelemeli BM25** ($k_1=1.5, b=0.75$), **Reciprocal Rank Fusion (RRF, $c=60$)** ve 3 açık lisanslı **Cross-Encoder Reranker** modeli çapraz olarak karşılaştırılmıştır (`dokumanlar/calisma_notlari.md`, `notebooks/01_embedding_karsilastirma.ipynb` ve `notebooks/02_reranker_karsilastirma.ipynb`):

| Yöntem / Model Kombinasyonu | Belge Hit@1 | Belge Hit@3 | Belge Hit@5 | Belge MRR@20 | Madde Hit@1 | Madde Hit@5 | Madde MRR@20 | Lisans/Lisansüstü Recall@5 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `BM25` (Türkçe F5 gövdeleme) | 0,578 | 0,856 | 0,933 | 0,726 | 0,406 | 0,797 | 0,569 | 0,733 |
| `intfloat/multilingual-e5-large-instruct` | 0,589 | 0,844 | 0,878 | 0,727 | 0,375 | 0,781 | 0,539 | 0,650 |
| `google/embeddinggemma-2` | 0,611 | 0,844 | 0,889 | 0,738 | 0,406 | 0,750 | 0,564 | 0,600 |
| `ytu-ce-cosmos/modernbert-tr-embed` | 0,622 | 0,811 | 0,856 | 0,735 | 0,516 | 0,766 | 0,629 | 0,800 |
| `BAAI/bge-m3` | 0,667 | 0,822 | 0,856 | 0,759 | 0,500 | 0,703 | 0,604 | 0,700 |
| `Qwen/Qwen3-Embedding-0.6B` | 0,689 | 0,856 | 0,900 | 0,781 | 0,469 | 0,781 | 0,591 | 0,733 |
| **Hibrit:** `bge-m3 + BM25 (RRF)` | 0,633 | 0,856 | 0,922 | 0,757 | 0,469 | 0,750 | 0,610 | 0,683 |
| **Hibrit:** `e5-instruct + BM25 (RRF)` | 0,722 | 0,889 | 0,933 | 0,811 | 0,562 | 0,797 | 0,667 | 0,633 |
| **Hibrit + Reranker:** `bge-m3 + BM25` $\rightarrow$ `modernbert-tr-reranker` | 0,733 | 0,867 | 0,911 | 0,810 | 0,609 | 0,875 | 0,715 | 0,717 |
| **Hibrit + Reranker:** `bge-m3 + BM25` $\rightarrow$ `Qwen3-Reranker-0.6B` | 0,733 | 0,911 | 0,933 | 0,824 | 0,609 | 0,875 | 0,736 | 0,667 |
| **Seçilen Hat:** `bge-m3 + BM25 (RRF, k=20)` $\rightarrow$ **`BAAI/bge-reranker-v2-m3`** | **0,767** | **0,944** | **0,944** | **0,847** | **0,594** | **0,906** | **0,717** | **0,817** |

* **Aynı Aile Etkisi ve Çıkarım Maliyeti:** 5 embedding $\times$ 3 reranker çapraz matrisinde reranker'ın kendi ailesine ait embedding ile kullanılmasının ek bir avantaj sağlamadığı; nihai sıralama başarısını reranker'ın belirlediği görülmüştür (`bge-reranker-v2-m3`, RTX 4050 üzerinde 20 adayı **0,30 sn** sürede ve **2,85 GB** tepe VRAM ile puanlamaktadır).
* **Kapsam Dışı Soru Tespiti ve Güven Eşiği ($\tau = 0.83$):** `bge-reranker-v2-m3` modelinin 1. sıradaki (`top-1`) skoru kapsam içi (medyan `0,997`) ve kapsam dışı (medyan `0,206`) soruları **ROC AUC = 0,890** (%85,0 dengeli doğruluk) ile iki uca ayırmaktadır. Bu doğrultuda **`ESIK = 0.83`** başlangıç karar eşiği olarak belirlenmiştir.

---

## 3. Altın Standart Değerlendirme Test Soru Seti (`veriseti/degerlendirme/test_seti.jsonl` — 167 Soru)

Değerlendirme veri kümesi iki parti halinde toplam **167 soru** olarak hazırlanmış ve tüm sorular Şema v2 standardına (`kanit`, `madde`, `soru_bicimi`, `beklenen_link`) yükseltilmiştir (`veriseti/degerlendirme/README.md`):

* **1. Parti (`test_seti_1_parti.jsonl` — 105 Soru, `TS-001`..`TS-105`):** 80 kapsam içi mevzuat/SSS sorusu (`40` SSS + `40` belgeden yazılan), 10 lisans/lisansüstü karşılaştırma sorusu ve 15 kapsam dışı/link yönlendirme sorusu.
* **2. Parti (`test_seti_2_parti.jsonl` — 62 Soru, `TS-106`..`TS-167`):** 15 tablo sorusu (`tablo_satiri`), 12 sayfa/kılavuz bölümü sorusu (`bolum`), 6 kısa belge/iş akışı/form sorusu (`tam_belge`), 5 staj ve FBE mevzuat maddesi sorusu, 5 lisans/lisansüstü ayrımı sorusu, 7 tamamen kapsam dışı soru, 6 mevzuata yakın çeldirici kapsam dışı soru ve 6 `linkler.json` yönlendirme sorusu.
* **Kalite ve Canlı URL Doğrulama Kuralları:**
  * Kapsam içi her `hedef_etiketler` öğesinde ilgili belgenin `belgeler.jsonl` metninde **birebir (`kanit in metin`) geçen** 20–150 karakterlik `kanit` alanı yer alır.
  * `madde` alanı yalnızca `^(Geçici )?Madde \d+$` formatında resmi madde etiketlerini (`"Madde 7"`, `"Madde 28"` vb.) veya `null` değerini alır (`chunk.py` `check_test_set()` eksik madde sayısı = **0**).
  * Test setinde yer alan toplam **99 benzersiz URL** (79 kaynak belge URL'si, 11 `beklenen_link` yönlendirme URL'si ve 9 referans portal bağlantısı) canlı HTTP ve içerik kontrolünden geçirilerek doğrulanmıştır.
  * Gerçek öğrenci sorgularını temsil etmek üzere 5 farklı `soru_bicimi` etiketi kullanılmıştır: `normal` (122), `gunluk` (19), `birlesik` (11), `kisa` (8), `yazim_hatali` (7).

---

## 4. Sıfır Veri Sızıntılı SFT Veri Seti Taslağı (`veriseti/sft/sft_taslak.jsonl` — 187 Örnek)

Toplam **126 SSS sorusu** (`ogi`: 73, `ce`: 41, `elk`: 12) tek tek denetlenerek değerlendirme ve ince ayar (SFT) kümeleri arasında **sıfır veri sızıntısı (%0 örtüşme)** sağlanmıştır (`veriseti/sft/README.md`):

* **56 SSS sorusu** değerlendirme test setinde (1. partide 45, 2. partide 11) kullanılmış ve SFT eğitim setinden tamamen hariç tutulmuştur.
* Test setinde hiç kullanılmayan **70 SSS sorusu** yalnızca SFT için ayrılmış; farklı öğrenci ifadeleriyle (`normal`, `gunluk`, `kisa`, `yazim_hatali`, `birlesik`) çoğaltılmış, hibrit arama (`bge-m3 + BM25`, RRF) üst-5 bağlamıyla (`[1]..[5]`) eşleştirilmiş ve tüm yönlendirme/kaynak URL'leri canlı doğrulanarak `scripts/prompt.py` şablonunda **187 SFT eğitim örneği** oluşturulmuştur:

| Beklenen Davranış | Test 1. Parti | Test 2. Parti | Test Toplam | SFT Örnek Sayısı | Hedeflenen Sistem Davranışı |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `kaynakli_yanit` | 80 | 38 | **118** | **141** (47 SSS $\times 3$) | Mevzuat parçalarından köşeli parantezli kaynak atfıyla (`[1]`) doğru yanıt üretimi |
| `birim_ayrimli_yanit` | 10 | 5 | **15** | — | Lisans (`ogi`) ve lisansüstü (`fbe`) kurallarını birim bazında ayrı ayrı yanıtlama |
| `bulunamadi` | 10 | 13 | **23** | **34** (17 SSS $\times 2$) | Bilgi tabanında olmayan konularda `"Bu konuda elimdeki belgelerde bilgi bulunamadı."` yanıtı |
| `link_yonlendirme` | 5 | 6 | **11** | **12** (6 SSS $\times 2$) | Bilgi tabanında olmayan form/portal sorularında çekimser kalıp resmi YTÜ linkine yönlendirme |
| **Toplam** | **105** | **62** | **167** | **187** | **Test ve SFT kümeleri arasında %0 SSS örtüşmesi (sıfır veri sızıntısı)** |

---

## 5. Açık Kaynaklı Dil Modeli Araştırması ve Üretim Hattı (`scripts/prompt.py` & `scripts/generate.py`)

Gemma ve Qwen ailelerinin 1B–9B aralığındaki 13 sürümü Türkçe morfolojik yetkinlik, talimat/atıf sadakati, VRAM gereksinimi, kuantizasyon desteği ve lisans koşulları açısından [`dokumanlar/modeller/dil_modeli_arastirma_tablosu.md`](dokumanlar/modeller/dil_modeli_arastirma_tablosu.md) altında incelenmiş; deneysel karşılaştırma için 3 açık ağırlıklı model ailesinin küçük (~3–4B, yerel 6 GB VRAM hedefi) ve büyük (8–12B, bulut GPU referansı) sürümleri seçilmiştir (`dokumanlar/calisma_notlari.md` Bölüm 6 ve `notebooks/03_dil_modeli_colab.ipynb`):

| Model Ailesi | Küçük Ölçekli Aday (Yerel Hedef) | Orta Ölçekli Aday (Üst Referans) | Hassasiyet Modları | Lisans |
| :--- | :--- | :--- | :---: | :--- |
| **Qwen 3.5** | `Qwen/Qwen3.5-4B` | `Qwen/Qwen3.5-9B` | `full` (bf16/fp16), `8bit`, `4bit` (NF4) | Apache 2.0 |
| **Gemma 4** | `google/gemma-4-E4B-it` | `google/gemma-4-12B-it` | `full` (bf16/fp16), `8bit`, `4bit` (NF4) | Apache 2.0 / Gemma |
| **Ministral 3** | `mistralai/Ministral-3-3B-Instruct-2512-BF16` | `mistralai/Ministral-3-8B-Instruct-2512-BF16` | `full` (bf16/fp16), `8bit`, `4bit` (NF4) | Apache 2.0 |

* **Sabit Bağlam Protokolü (`scripts/build_contexts.py`):** Tüm dil modellerinin birebir aynı geri-getirme çıktılarıyla adil karşılaştırılması için üst-10 reranker bağlamları ve eşik kararları `veriseti/degerlendirme/baglamlar/<embedding>.jsonl` dosyalarına önceden kaydedilir.
* **Kaynak Atıflı İstem Şablonu (`scripts/prompt.py`):** Modele üst-5 parça `[1]`..`[5]` numaraları, birim adı, belge başlığı, bölüm/madde bilgisi ve resmi URL ile verilir; modelden yalnızca verilen belgelere dayanması, her bilginin sonuna `[n]` atfı eklemesi, lisans/lisansüstü kurallarını ayırması ve bilgi yoksa çekimser kalması istenir.
* **Kesintiye Dayanıklı Üretim (`scripts/generate.py`):** Açgözlü çözme (`do_sample=False`, `max_new_tokens=400`, düşünme modu kapalı) ile yanıt, üretim hızı (`token/sn`), gecikme (`sure_sn`), çıkarılan atıflar ve tepe GPU belleği (`vram_gb`) kaydedilir; yarıda kesilen Colab oturumları kaldığı sorudan otomatik devam eder.

---

## 6. Literatür Taraması ve Raporlama (`rapor/RDTemplate.tex`)

Proje kapsamında 6 ana tema altında **26 hakemli akademik makale** incelenmiş ve doğrulanmıştır:
1. **RAG Mimarisi ve Evrimi** (Lewis vd., Gao vd., Arslan vd., Jiang vd.)
2. **Yükseköğretim Chatbotları** (Topallı / EkoBot, Neupane vd. / BARK-PLUG, Budak ve Aslan / UniROBO, Özer vd., Swacha, Németh vd.)
3. **Yoğun Bilgi Erişimi ve Türkçe Temsil Modelleri** (Karpukhin vd. / DPR, Baysan vd. / TR-MTEB, Ezerceli vd. / TurkColBERT, Chen vd. / BGE-M3)
4. **Yeniden Sıralama (Reranking) Stratejileri** (Al-Ammar vd., Wang vd., Atagün vd., Çetin)
5. **Açık Kaynaklı Dil Modelleri ve PEFT/QLoRA** (Gemma 4, Qwen 3, Hu vd. / LoRA, Dettmers vd. / QLoRA, Bilgin ve Bozdemir)
6. **RAG Değerlendirme ve Sadakat Metrikleri** (Es vd. / RAGAS, Yu vd., Liu vd. / Lost in the Middle)

Detaylı 9 sütunlu özet tablosuna [`dokumanlar/literatur/Literatür özet.xlsx`](dokumanlar/literatur/Literatür%20özet.xlsx), tam metin PDF dosyalarına [`dokumanlar/literatur/Kaynaklar/`](dokumanlar/literatur/Kaynaklar/) ve Overleaf ile senkronize LaTeX rapor kaynaklarına ([`rapor/RDTemplate.tex`](rapor/RDTemplate.tex) — Bölüm 1 Giriş, Bölüm 2 Sistem Analizi ve Fizibilite, Bölüm 3 Sistem Tasarımı) ilgili dizinlerden erişilebilir.

---

## 7. Çalıştırma ve Yeniden Oluşturma Komutları

### 7.1. Veri Toplama ve `belgeler.jsonl` Dönüştürme Hattı
Gereksinimler: Python 3, Windows + Microsoft Office (`.doc`/`.xls` dönüşümü ve Word otomatik numaralandırmasının metne gömülmesi için).

```bash
pip install -r requirements.txt

python scripts/scrape_sss.py       # ogi SSS -> sss.{txt,jsonl}
python scripts/scrape_site.py      # ogi bilgilendirmeler, iş akışları, akademik takvim, iletişim + kaynaklar.json
python scripts/scrape_fbe_elk.py   # fbe ve elk sayfaları, ekleri, elk SSS
python scripts/scrape_erasmus.py   # erasmus öğrenci hareketliliği sayfaları ve ekleri
python scripts/scrape_ce.py        # ce: elle indirilen belgeleri kaydeder, proje sitesi (Google Sites), ce SSS
python scripts/prepare_office.py   # .doc/.xls/.htm -> .docx/.xlsx (build/office/)
python scripts/convert.py          # tüm belgeler -> veriseti/islenmis/belgeler.jsonl (278 aktif belge)
python scripts/build_link_tree.py  # link ağacı -> veriseti/linkler.json
```

### 7.2. Parçalama (Chunking), Embedding, Retrieval ve Dil Modeli Hattı

```bash
# 1. Belge türüne duyarlı parçalama (2.678 chunk) ve test seti madde kontrolü
python scripts/chunk.py

# 2. Embedding matrislerinin hesaplanması (bge-m3, e5-instruct, gemma2, qwen3-0.6b, cosmos-tr)
python scripts/embed.py bge-m3

# 3. Dil modeli deneyleri için üst-10 reranker bağlamlarının hazırlanması (veriseti/degerlendirme/baglamlar/)
python scripts/build_contexts.py
```

Dil modeli karşılaştırma deneyleri (`Qwen 3.5`, `Gemma 4`, `Ministral 3` adayları; `full` / `8bit` / `4bit`) `scripts/generate.py` içindeki `run_experiment()` fonksiyonu aracılığıyla [`notebooks/03_dil_modeli_colab.ipynb`](notebooks/03_dil_modeli_colab.ipynb) defteri üzerinden yürütülmektedir.
