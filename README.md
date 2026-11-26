# Ara_Proje

**Yıldız Teknik Üniversitesi Bilgisayar Mühendisliği Bölümü**  
**BLM3010 Bilgisayar Projesi (2024–2025 Güz)**

* **Proje Başlığı:** RAG ve Dil Modeli Destekli Öğrenci İşleri Chatbot Uygulaması
* **Danışman:** Öğr. Gör. Dr. Ahmet ELBİR
* **Geliştiriciler:**
  * Berat YAVUZ (23011097)
  * Muhammet Sezai İNCE (23011013)

---

Chatbot, Yıldız Teknik Üniversitesi öğrencilerinin ders kaydı, sınav, staj, ara/bitirme projesi, mezuniyet, yatay geçiş, ÇAP/yandal, lisansüstü süreçler ve Erasmus+ gibi konulardaki sorularını üniversitenin resmî mevzuat dokümanlarına dayanarak, lisans/lisansüstü ayrımını gözeterek ve kaynak göstererek (`[1]`, `[2]`) yanıtlar. Cevabı bilgi tabanında yer almayan konularda halüsinasyon üretmek yerine çekimser kalır ve `linkler.json` üzerinden ilgili resmi YTÜ web sayfasına yönlendirir.

## Sistem Mimarisi

```text
[Çevrimdışı Bilgi Tabanı Hattı]
5 Resmi YTÜ Kaynağı (ogi, fbe, ce, erasmus, elk)
  ├─> convert.py         -> veriseti/islenmis/belgeler.jsonl (279 belge, 194 yapısal tablo)
  ├─> build_link_tree.py -> veriseti/linkler.json (~2.000 düğümlü yönlendirme ağacı)
  ├─> chunk.py           -> veriseti/islenmis/chunks.jsonl (278 aktif belgeden 2.678 yapısal chunk)
  └─> embed.py           -> veriseti/islenmis/embeddings/bge-m3.npy (2678 x 1024 yoğun vektör matrisi)

[Çevrimiçi Sorgu ve Yanıt Üretim Hattı]
Öğrenci Sorusu (q)
  ├─> Yoğun Arama (BAAI/bge-m3 kosinüs benzerliği, top-20) ─┐
  └─> Seyrek Arama (Türkçe F5 gövdelemeli BM25, top-20)    ─┴─> RRF Birleştirme (k_rrf=60)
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
│   ├── modeller/                   # Gemma 3/4 ve Qwen 3 (1B–9B) dil modeli araştırma tablosu
│   └── calisma_notlari.md          # Parçalama, OCR, embedding, reranker, eşik ve LLM deney çalışma notları
├── notebooks/
│   ├── 01_chunking_analiz.ipynb    # Chunking stratejileri ve token dağılım analizi
│   ├── 02_embedding_deneme.ipynb   # 5 embedding modeli + BM25 + 3 reranker karşılaştırma deneyleri
│   └── 03_dil_modeli_colab.ipynb   # Colab T4 GPU üzerinde aday dil modellerinin yanıt üretim karşılaştırması
├── rapor/                          # Overleaf uyumlu LaTeX ara rapor kaynak dosyaları
│   ├── RDTemplate.tex              # Bölüm 1 (Giriş), Bölüm 2 (Analiz & Fizibilite), Bölüm 3 (Sistem Tasarımı)
│   ├── kaynaklar.bib               # 26 akademik kaynağın BibTeX veri tabanı
│   └── assets/                     # Rapor görselleri (logo.png, ara_proje_gantt.png, algoritma_semasi.png)
├── veriseti/
│   ├── islenmis/
│   │   ├── belgeler.jsonl          # 279 resmi belgeden oluşan temizlenmiş Markdown bilgi tabanı
│   │   ├── chunks.jsonl            # Belge türüne duyarlı parçalanmış 2.678 bilgi parçası (chunk)
│   │   ├── test_contexts.jsonl     # Dil modeli deneyleri için önceden çekilmiş top-5 reranker bağlamları
│   │   └── embeddings/             # 5 embedding modeli için vektör matrisleri (.npy) ve meta verileri (.json)
│   ├── degerlendirme/
│   │   ├── test_seti_1_parti.jsonl # 105 soruluk 1. parti değerlendirme soru seti (TS-001..TS-105, Şema v2)
│   │   ├── test_seti_2_parti.jsonl # 62 soruluk 2. parti değerlendirme soru seti (TS-106..TS-167, Şema v2)
│   │   ├── test_seti.jsonl         # 167 soruluk birleştirilmiş tam altın standart değerlendirme seti
│   │   └── README.md               # Test veri kümesi dağılımı ve Şema v2 dokümantasyonu
│   ├── sft/
│   │   ├── sft_taslak.jsonl        # Test setinde kullanılmayan 70 SSS'den üretilmiş 187 örneklik SFT veri seti
│   │   └── README.md               # Sıfır veri sızıntısı (zero data leakage) ve SFT şema dokümantasyonu
│   ├── linkler.json                # ~2.000 düğümlü web bağlantı ağacı ve 279 belge yönlendirme indeksi
│   └── kaynaklar.json              # Ham dosyaların kaynak URL ve sayfa meta verileri
├── scripts/
│   ├── scrape_*.py                 # ogi, fbe, elk, erasmus ve ce resmi web siteleri veri kazıma betikleri
│   ├── prepare_office.py           # .doc/.xls/.htm -> .docx/.xlsx ve Word otomatik numaralandırma dönüşümü
│   ├── convert.py                  # Tüm ham belgeleri yapısal Markdown/tablolu belgeler.jsonl'a dönüştürme
│   ├── build_link_tree.py          # Yönlendirme bağlantı ağacı (linkler.json) oluşturma
│   ├── chunk.py                    # Belge türüne duyarlı 6 stratejili parçalama hattı (chunks.jsonl)
│   ├── embed.py                    # Çoklu embedding modeli kodlama ve önbellekleme
│   ├── retrieval.py                # Yoğun arama, F5 BM25, RRF, Cross-Encoder reranker, eşik ve değerlendirme
│   ├── prompt.py                   # Sistem istemi (SISTEM), kaynak biçimlendirme ve atıf doğrulama
│   ├── build_contexts.py           # Test soruları için üst-k bağlamlarını önceden hesaplama
│   └── generate.py                 # HuggingFace nedensel dil modelleriyle (4-bit/FP16) yanıt üretimi
├── requirements.txt                # Python kütüphane bağımlılıkları
└── README.md
```

---

## Proje İlerleme Durumu

- [x] **Veri toplama ve yapısal dönüştürme** (`veriseti/islenmis/belgeler.jsonl` — 5 birimden 279 resmi belge, 194 tablo, 126 SSS, `linkler.json`)
- [x] **Akademik literatür taraması ve fizibilite analizi** (6 temada 26 hakemli makale, Ara Rapor-1 Bölüm 1 ve Bölüm 2)
- [x] **Belge türüne duyarlı parçalama (chunking)** (`veriseti/islenmis/chunks.jsonl` — 278 aktif belgeden 6 yapısal tipte **2.678 chunk**)
- [x] **Embedding, hibrit arama ve reranker karşılaştırması** (5 embedding modeli + Türkçe F5 BM25 + RRF + 3 Cross-Encoder reranker; en iyi hat: `bge-m3 + BM25 (RRF)` + `bge-reranker-v2-m3`, karar eşiği $\tau = 0.83$)
- [x] **Altın standart değerlendirme test soru seti — 1. ve 2. Parti** (`veriseti/degerlendirme/test_seti.jsonl` — toplam **167 soru**: 105 1. parti + 62 2. parti; birebir `kanit` metni, `madde`, `soru_bicimi` ve `beklenen_link` etiketli)
- [x] **Dil modeli araştırma tablosu ve üretim hattı** (`dokumanlar/modeller/dil_modeli_arastirma_tablosu.md`, `scripts/prompt.py`, `scripts/generate.py`, `notebooks/03_dil_modeli_colab.ipynb`)
- [x] **Sıfır veri sızıntılı SFT veri seti taslağı** (`veriseti/sft/sft_taslak.jsonl` — test setinde hiç kullanılmayan 70 SSS sorusundan çoğaltılmış **187 örnek**: 141 kaynaklı yanıt, 34 çekimser kalma, 12 link yönlendirme)
- [x] **Ara Rapor-2 Sistem Tasarımı yazımı** (`rapor/RDTemplate.tex` — Bölüm 3.1 Sistemin Genel Görünümü ve Önerilen Metot, Bölüm 3.2 Materyal ve Veri Kümesi)
- [ ] **Dil modeli seçimi ve QLoRA ince ayarı (SFT)** (Colab T4 GPU üzerinde Qwen 2.5/3 ve Gemma 2/3 karşılaştırması ve QLoRA adaptasyonu)
- [ ] **Backend servisi ve sohbet arayüzü** (FastAPI + kaynak gösteren Gradio/Streamlit arayüzü)
- [ ] **Uçtan uca değerlendirme ve Final Raporu** (RAGAS metrikleri ve insan değerlendirmesi)

---

## 1. Bilgi Tabanı ve Belge Türüne Duyarlı Parçalama (`belgeler.jsonl` & `chunks.jsonl`)

### 1.1. Birimlere Göre Resmi Belge ve Chunk Dağılımı

Ham veri toplama aşamasında incelenen 329 dosya/sayfadan boş matbu formlar (166), kişisel veri içeren öğrenci listeleri (4), metin değeri taşımayan görseller (9) ve yürürlükten kalkmış eski mevzuatlar elenmiş; taranmış PDF formatındaki 2026–2027 Bilgisayar Mühendisliği haftalık ders programları (`LisansV6`, `LisansustuV4`, `BT_V5`, `SiberGuvenlikV3`) ve ÇDTP görev belgeleri yüksek doğrulukla yapısal metne dönüştürülerek bilgi tabanına dahil edilmiştir.

| Birim Kodu | Kurumsal Kaynak | Kapsanan Belge Türleri | Belge Sayısı | Chunk Sayısı | Ort. Chunk/Belge |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `ogi` | Öğrenci İşleri Daire Başkanlığı (`ogi.yildiz.edu.tr`) | 1 yönetmelik, 21 yönerge, 15 senato esas ve ilkesi, 3 öğrenci affı esası, 49 iş akışı, 17 form, 22 bilgilendirme, 1 akademik takvim, 2 YÖK not dönüşüm tablosu, 1 sayfa | 132 | 1.073 | 8,1 |
| `erasmus` | Erasmus+ Koordinatörlüğü (`erasmus.yildiz.edu.tr`) | 32 süreç sayfası, KA131/KA171 el kitapları, çağrı metinleri, hibe tabloları ve otomasyon kılavuzlarından oluşan 34 ek belge | 66 | 725 | 11,0 |
| `fbe` | Fen Bilimleri Enstitüsü (`fbe.yildiz.edu.tr`) | 6 lisansüstü mevzuat/esas, 11 sistem kılavuzu, 3 akademik takvim, 11 bilgilendirme sayfası, tez yazım kılavuzu ve kontenjan/dönüşüm tablolarından oluşan 14 ek belge | 45 (44 aktif) | 627 | 13,9 |
| `ce` | Bilgisayar Mühendisliği Bölümü (`ce.yildiz.edu.tr`) | 21 staj yönerge/takvim/dilekçe belgesi, 4 haftalık ders programı, 4 ara/bitirme projesi esası, 4 ÇDTP duyuru ve görev belgesi, 2 koordinatörlük belgesi | 35 | 226 | 6,5 |
| `elk` | Elektrik-Elektronik Fakültesi (`elk.yildiz.edu.tr`) | 39 sayfalık kapsamlı YTÜ Öğrenci Rehberi | 1 | 27 | 27,0 |
| **Toplam** | **5 Birim / 24 Alt Kategori** | **`linkler.json`: ~2.000 düğüm, 279 yönlendirme bağlantısı** | **279 (278 aktif)** | **2.678** | **9,6** |

> **Not:** `fbe` altındaki *Tezlerin Elektronik Ortam İşlemleri* web sayfası aynı isimli kılavuz PDF ile birebir aynı içeriği taşıdığından tekilleştirme amacıyla `chunk.py` aşamasında hariç tutulmuş ve aktif parçalama hattı **278 tekil belge** üzerinden yürütülmüştür.

### 1.2. Yapısal Parçalama (Chunking) Stratejileri (`scripts/chunk.py`)

Mevzuat metinlerinde sabit karakter uzunluklu bölme yapılması madde sınırlarını ve tablo satırlarını bozduğundan, `BAAI/bge-m3` tokenizer'ı ile 500 token üst sınırını (100 token örtüşme) esas alan 6 yapısal parçalama kuralı uygulanmıştır. Her parçanın `embed_metin` alanına `[Birim] Belge Kodu Belge Başlığı — Madde N` üst-bilgisi eklenmiştir:

| Chunk Tipi (`tip`) | Adet | Oran (%) | Token (Medyan / Maks.) | Uygulama Kuralı |
| :--- | :---: | :---: | :---: | :--- |
| `bolum` | 1.073 | %40,1 | 254 / 521 | Başlık (`##`) ve paragraf sınırlarına göre bölünen kılavuz, el kitabı ve bilgilendirme sayfaları |
| `madde` | 947 | %35,4 | 166 / 546 | Yönetmelik, yönerge ve senato esaslarında `MADDE N` veya `Geçici Madde N` sınırlarına göre ayrılan maddeler |
| `tablo_satiri` | 475 | %17,7 | 322 / 499 | Akademik takvim, not dönüşüm (DD-039, YÖK), ders programı ve kontenjan tablolarının sütun başlıklı (`Başlık: Değer`) satır grupları |
| `tam_belge` | 126 | %4,7 | 188 / 445 | Tek parçada bütünlüğü korunan kısa iş akışları (`İA-*`), formlar (`FR-*`) ve kısa duyurular ($\le 400$ token) |
| `soru_cevap` | 44 | %1,6 | 138 / 503 | Erasmus+ SSS belgelerindeki numaralı soru-cevap çiftleri |
| `kucuk_tablo` | 13 | %0,5 | 155 / 408 | Bütün olarak tek parçaya sığan küçük özet ve hibe tabloları |
| **Toplam** | **2.678** | **%100,0** | **219 / 546** | **Tüm parçalara yapısal üst-bilgi (`embed_metin`) eklenmiştir** |

---

## 2. Geri-Getirme (Retrieval), Reranker ve Karar Eşiği Deneyleri (`scripts/retrieval.py`)

5 farklı embedding modeli, Türkçe eklemeli yapı için kelimelerin ilk 5 harfini kök alan **F5 gövdelemeli BM25** ($k_1=1.5, b=0.75$), **Reciprocal Rank Fusion (RRF, $k=60$)** ve 3 farklı **Cross-Encoder Reranker** modeli karşılaştırılmıştır (`dokumanlar/calisma_notlari.md` ve `notebooks/02_embedding_deneme.ipynb`):

| Yöntem / Model Kombinasyonu | Belge Hit@1 | Belge Hit@5 | Belge MRR@20 | Madde Hit@1 | Madde Hit@5 | Madde MRR@20 | Lisans/Lisansüstü Recall@5 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `BM25` (Türkçe F5 gövdeleme) | 0,556 | 0,800 | 0,664 | 0,323 | 0,661 | 0,466 | 0,700 |
| `ytu-ce-cosmos/turkish-e5-large` | 0,533 | 0,744 | 0,636 | 0,274 | 0,565 | 0,404 | 0,650 |
| `Qwen/Qwen3-Embedding-0.6B` | 0,567 | 0,856 | 0,693 | 0,403 | 0,661 | 0,527 | 0,700 |
| `intfloat/multilingual-e5-large-instruct` | 0,667 | 0,856 | 0,749 | 0,468 | 0,790 | 0,602 | 0,750 |
| `BAAI/bge-m3` | 0,644 | 0,889 | 0,750 | 0,500 | 0,774 | 0,624 | 0,800 |
| `BAAI/bge-multilingual-gemma2` | 0,733 | 0,900 | 0,807 | 0,548 | 0,806 | 0,666 | 0,850 |
| **Hibrit:** `bge-m3 + BM25 (RRF)` | 0,678 | 0,922 | 0,781 | 0,516 | 0,839 | 0,653 | 0,850 |
| **Hibrit + Reranker:** `bge-m3 + BM25` $\rightarrow$ `gte-multilingual-reranker-base` | 0,778 | 0,911 | 0,842 | 0,677 | 0,871 | 0,762 | 0,800 |
| **Hibrit + Reranker:** `bge-m3 + BM25` $\rightarrow$ `jina-reranker-v2-base-multilingual` | 0,800 | 0,922 | 0,857 | 0,694 | 0,887 | 0,775 | 0,850 |
| **Seçilen Hat:** `bge-m3 + BM25 (RRF, k=20)` $\rightarrow$ **`BAAI/bge-reranker-v2-m3`** | **0,822** | **0,944** | **0,878** | **0,742** | **0,903** | **0,816** | **0,900** |

* **Kapsam Dışı Soru Tespiti ve Güven Eşiği ($\tau = 0.83$):** `bge-reranker-v2-m3` modelinin 1. sıradaki (`top-1`) sigmoid skoru kapsam içi ve kapsam dışı soruları **ROC AUC = 0,921** başarımla ayırmaktadır. En yüksek dengeli doğruluğu (%87,2) sağlayan **$\tau = 0.83$** karar eşiği olarak seçilmiştir (`ESIK = 0.83`).

---

## 3. Altın Standart Değerlendirme Test Soru Seti (`veriseti/degerlendirme/test_seti.jsonl` — 167 Soru)

Değerlendirme veri kümesi iki parti halinde toplam **167 soru** olarak hazırlanmış ve tüm sorular Şema v2 standardına (`kanit`, `madde`, `soru_bicimi`, `beklenen_link`) yükseltilmiştir (`veriseti/degerlendirme/README.md`):

* **1. Parti (`test_seti_1_parti.jsonl` — 105 Soru, `TS-001`..`TS-105`):** 80 kapsam içi mevzuat/SSS sorusu (`40` SSS + `40` belgeden yazılan), 10 lisans/lisansüstü karşılaştırma sorusu ve 15 kapsam dışı/link yönlendirme sorusu.
* **2. Parti (`test_seti_2_parti.jsonl` — 62 Soru, `TS-106`..`TS-167`):** 15 tablo sorusu (`tablo_satiri` / `kucuk_tablo`), 12 sayfa/kılavuz bölümü sorusu (`bolum`), 6 kısa belge/iş akışı/form sorusu (`tam_belge`), 5 staj ve FBE mevzuat maddesi sorusu, 5 lisans/lisansüstü ayrımı sorusu, 7 tamamen kapsam dışı soru, 6 mevzuata yakın çeldirici kapsam dışı soru ve 6 `linkler.json` yönlendirme sorusu.
* **Doğrulama Kuralları:**
  * Kapsam içi her `hedef_etiketler` öğesinde ilgili belgenin `belgeler.jsonl` metninde **birebir (`kanit in metin`) geçen** 20–150 karakterlik `kanit` alanı yer alır.
  * `madde` alanı yalnızca `^(Geçici )?Madde \d+$` formatında resmi madde etiketlerini (`"Madde 7"`, `"Madde 28"` vb.) veya `null` değerini alır (`chunk.py` `check_test_set()` eksik madde sayısı = **0**).
  * Gerçek öğrenci sorgularını temsil etmek üzere 5 farklı `soru_bicimi` etiketi kullanılmıştır: `normal` (122), `gunluk` (19), `birlesik` (11), `kisa` (8), `yazim_hatali` (7).

---

## 4. Sıfır Veri Sızıntılı SFT Veri Seti Taslağı (`veriseti/sft/sft_taslak.jsonl` — 187 Örnek)

Toplam **126 SSS sorusu** (`ogi`: 73, `ce`: 41, `elk`: 12) tek tek denetlenerek değerlendirme ve ince ayar (SFT) kümeleri arasında **sıfır veri sızıntısı (%0 örtüşme)** sağlanmıştır (`veriseti/sft/README.md`):

* **56 SSS sorusu** değerlendirme test setinde (1. partide 45, 2. partide 11) kullanılmış ve SFT eğitim setinden tamamen hariç tutulmuştur.
* Test setinde hiç kullanılmayan **70 SSS sorusu** yalnızca SFT için ayrılmış; farklı öğrenci ifadeleriyle (`normal`, `gunluk`, `kisa`, `yazim_hatali`) çoğaltılmış ve hibrit arama (`bge-m3 + BM25`, RRF) üst-5 bağlamıyla (`[1]..[5]`) eşleştirilerek `scripts/prompt.py` şablonunda **187 SFT eğitim örneği** oluşturulmuştur:

| Beklenen Davranış | Test 1. Parti | Test 2. Parti | Test Toplam | SFT Örnek Sayısı | Hedeflenen Sistem Davranışı |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `kaynakli_yanit` | 80 | 38 | **118** | **141** (47 SSS $\times 3$) | Mevzuat parçalarından köşeli parantezli kaynak atfıyla (`[1]`) doğru yanıt üretimi |
| `birim_ayrimli_yanit` | 10 | 5 | **15** | — | Lisans (`ogi`) ve lisansüstü (`fbe`) kurallarını *"Lisans:"* / *"Lisansüstü:"* olarak ayırma |
| `bulunamadi` | 10 | 13 | **23** | **34** (17 SSS $\times 2$) | Bilgi tabanında olmayan konularda `"Bu konuda elimdeki belgelerde bilgi bulunamadı."` yanıtı |
| `link_yonlendirme` | 5 | 6 | **11** | **12** (6 SSS $\times 2$) | Bilgi tabanında olmayan form/portal sorularında çekimser kalıp resmi YTÜ linkine yönlendirme |
| **Toplam** | **105** | **62** | **167** | **187** | **Test ve SFT kümeleri arasında %0 SSS örtüşmesi (sıfır veri sızıntısı)** |

---

## 5. Literatür Taraması ve Raporlama (`rapor/RDTemplate.tex`)

Proje kapsamında 6 ana tema altında **26 hakemli akademik makale** incelenmiş ve doğrulanmıştır:
1. **RAG Mimarisi ve Evrimi** (Lewis vd., Gao vd., Arslan vd., Jiang vd.)
2. **Yükseköğretim Chatbotları** (Topallı / EkoBot, Neupane vd. / BARK-PLUG, Budak ve Aslan / UniROBO, Özer vd., Swacha, Németh vd.)
3. **Yoğun Bilgi Erişimi ve Türkçe Temsil Modelleri** (Karpukhin vd. / DPR, Baysan vd. / TR-MTEB, Ezerceli vd. / TurkColBERT, Chen vd. / BGE-M3)
4. **Yeniden Sıralama (Reranking) Stratejileri** (Al-Ammar vd., Wang vd., Atagün vd., Çetin)
5. **Açık Kaynaklı Dil Modelleri ve PEFT/QLoRA** (Gemma 4, Qwen 3, Hu vd. / LoRA, Dettmers vd. / QLoRA, Bilgin ve Bozdemir)
6. **RAG Değerlendirme ve Sadakat Metrikleri** (Es vd. / RAGAS, Yu vd., Liu vd. / Lost in the Middle)

Detaylı 9 sütunlu özet tablosuna [`dokumanlar/literatur/Literatür özet.xlsx`](dokumanlar/literatur/Literatür%20özet.xlsx), tam metin PDF dosyalarına [`dokumanlar/literatur/Kaynaklar/`](dokumanlar/literatur/Kaynaklar/) ve Overleaf LaTeX rapor kaynaklarına [`rapor/RDTemplate.tex`](rapor/RDTemplate.tex) üzerinden erişilebilir.

---

## 6. Çalıştırma ve Yeniden Oluşturma Komutları

### 6.1. Veri Toplama ve `belgeler.jsonl` Dönüştürme Hattı
Gereksinimler: Python 3, Windows + Microsoft Office (`.doc`/`.xls` dönüşümü ve Word otomatik numaralandırmasının metne gömülmesi için).

```bash
pip install -r requirements.txt

python scripts/scrape_sss.py       # ogi SSS -> sss.{txt,jsonl}
python scripts/scrape_site.py      # ogi bilgilendirmeler, iş akışları, akademik takvim, iletişim + kaynaklar.json
python scripts/scrape_fbe_elk.py   # fbe ve elk sayfaları, ekleri, elk SSS
python scripts/scrape_erasmus.py   # erasmus öğrenci hareketliliği sayfaları ve ekleri
python scripts/scrape_ce.py        # ce: elle indirilen belgeleri kaydeder, proje sitesi (Google Sites), ce SSS
python scripts/prepare_office.py   # .doc/.xls/.htm -> .docx/.xlsx (build/office/)
python scripts/convert.py          # tüm belgeler -> veriseti/islenmis/belgeler.jsonl (279 belge)
python scripts/build_link_tree.py  # link ağacı -> veriseti/linkler.json
```

### 6.2. Parçalama (Chunking), Embedding, Retrieval ve Dil Modeli Hattı

```bash
# 1. Belge türüne duyarlı parçalama (2.678 chunk) ve test seti madde kontrolü
python scripts/chunk.py

# 2. Embedding matrislerinin hesaplanması (bge-m3, e5-instruct, gemma2, qwen3-0.6b, cosmos-tr)
python scripts/embed.py --model bge-m3

# 3. Dil modeli deneyleri için üst-5 reranker bağlamlarının hazırlanması
python scripts/build_contexts.py

# 4. Aday dil modelleriyle yanıt üretimi (ör. qwen2.5-3b, qwen3-4b, gemma-3-4b, qwen2.5-7b, qwen3-8b, gemma-2-9b)
python scripts/generate.py --model qwen3-4b --4bit
```
