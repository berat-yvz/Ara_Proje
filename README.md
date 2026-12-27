# YTÜ Öğrenci İşleri RAG Chatbot Uygulaması (`Ara_Proje`)

**Yıldız Teknik Üniversitesi Bilgisayar Mühendisliği Bölümü**  
**BLM3010 Bilgisayar Projesi (2026–2027 Güz)**

* **Proje Başlığı:** RAG ve Dil Modeli Destekli Öğrenci İşleri Chatbot Uygulaması
* **Danışman:** Dr. Ahmet ELBİR
* **Geliştiriciler:**
  * Berat YAVUZ (23011097)
  * Muhammet Sezai İNCE (23011013)
* **Demo Videosu (İngilizce):** [https://youtu.be/GrfD0jY9SDs](https://youtu.be/GrfD0jY9SDs)
* **Proje Posteri:** [İngilizce Poster (`EN`)](dokumanlar/poster/YTU_Student_Affairs_Assistant_Poster_EN.png) · [Türkçe Poster (`TR`)](dokumanlar/poster/YTU_Ogrenci_Isleri_Asistani_Poster_TR.png)

---

**YTÜ Öğrenci İşleri Asistanı**, Yıldız Teknik Üniversitesi öğrencilerinin ders kaydı, sınav, staj, ara/bitirme projesi, mezuniyet, yatay geçiş, ÇAP/yandal, lisansüstü süreçler ve Erasmus+ gibi konulardaki sorularını üniversitenin resmî mevzuat dokümanlarına dayanarak, lisans/lisansüstü ayrımını gözeterek ve tıklanabilir kaynak atıflarıyla (`[1]`, `[2]`) yanıtlayan **tamamen yerel ve çevrimdışı çalışabilen** bir RAG (Retrieval-Augmented Generation) sistemidir.

Cevabı bilgi tabanında yer almayan konularda halüsinasyon üretmek yerine reranker güven eşiği ($\tau = 0.5$) ile çekimser kalır ve `linkler.json` üzerinden ilgili resmî YTÜ web sayfasına veya formuna yönlendirir.

---

## Öne Çıkan Özellikler

* **Hibrit Arama + Cross-Encoder Reranker:** `BAAI/bge-m3` yoğun vektör araması ile Türkçe F5 gövdelemeli `BM25` seyrek aramasını RRF ($c=60$) ile birleştirir; adayları `BAAI/bge-reranker-v2-m3` ile yeniden sıralar (167 soruluk test setinde **Belge Hit@3 = %97,0**, **Madde Hit@5 = %95,9**).
* **Kapsam Dışı Soru Tespiti ve Akıllı Link Yönlendirme:** Reranker güven eşiği ($\tau = 0.5$) altında kalan sorularda dil modeli çağrılmadan çekimser kalır; eşiği geçen ama belgelerde cevabı olmayan soruları dil modeli kendisi reddeder (`bulunamadi` sorularında **23/23 doğru ret**). Her yanıtta 1.988 düğümlü `linkler.json` ağacında semantik arama yapılarak (AUC = **0,98**) ilgili resmî YTÜ sayfaları önerilir.
* **Soru Yeniden Yazımı:** Takip soruları sohbet geçmişine göre her zaman tek başına anlaşılır hale getirilir; sohbetin ilk sorusu yalnızca eşiğin altında kalırsa yeniden yazılır (hitap, argo, yazım hatası ve kısaltmalar düzeltilir). Yeniden yazılan soru arayüzde "Aranan: …" olarak gösterilir.
* **Yerel LLM + Canlı SSE Akışı:** Yerel **Ollama** üzerinden `Gemma-4-E4B` (yalnızca metin sürümü, varsayılan), `Qwen3.5-4B` ve `Ministral-3-3B` (GGUF Q4_K_M) modellerini destekler; model öğrenci modunda da seçilebilir ve geçişte önceki model VRAM'den boşaltılır; Ollama erişilemezse veya model kurulu değilse otomatik `mock` yedek moduna geçerek arama/kaynak doğrulama akışını kesintisiz sürdürür.
* **Öğrenci ve AR-GE Çift Modlu Web Arayüzü (`app/ui/static/index.html`):** Sıfır haricî CDN bağımlılığıyla tamamen çevrimdışı çalışır. **Öğrenci modu** sade, kaynak atıflı sohbet ve yerel belge inceleme çekmecesi (belge içi arama + madde vurgusu) sunar; **AR-GE modu** ise anlık embedding/reranker/eşik ($\tau$)/LLM/prompt profili değiştirme, adım adım gecikme/VRAM telemetrisi ve ham chunk skor tablosu sağlar.
* **Geçici PDF Eki (Yalnızca RAM):** Kullanıcı sohbet sırasında kendi PDF belgesini ekleyip soru sorabilir; belge eşikten bağımsız olarak her zaman bağlama girer (kısaysa tamamı, uzunsa ~5.000 token'lık en ilgili parçaları; iki sütunlu sayfalar ve tablolar korunarak okunur). Dosya diske yazılmaz, yalnızca bellekte TTL süresi boyunca tutulur ve mevzuat indeksiyle karışmaz.
* **6 GB VRAM Dostu Ayrık Cihaz Yerleşimi:** Embedding modeli CPU'da, Cross-Encoder reranker ve kuantize LLM GPU'da çalışacak şekilde yapılandırılmıştır (`EMB_DEVICE=cpu`, `RERANKER_DEVICE=auto`).

---

## Sistem Mimarisi

```text
[1. Çevrimdışı Bilgi Tabanı Hattı]
5 Resmî YTÜ Kaynağı (ogi, fbe, ce, erasmus, elk)
  ├─> scripts/convert.py         -> veriseti/islenmis/belgeler.jsonl (278 aktif resmî doküman, 196 tablo)
  ├─> scripts/build_link_tree.py -> veriseti/linkler.json (1.988 düğümlü yönlendirme ağacı)
  ├─> scripts/chunk.py           -> veriseti/islenmis/chunks.jsonl (6 yapısal tipte 2.678 chunk)
  └─> scripts/embed.py           -> veriseti/islenmis/embeddings/<model>.npy (5 embedding indeksi)

[2. Çevrimiçi Sorgu, FastAPI/SSE ve Yanıt Üretim Hattı (app/)]
Öğrenci Sorusu (q) [+ İsteğe Bağlı Birim Filtresi / Sohbet Geçmişi / RAM PDF Eki]
  ├─> Takip sorusu: her zaman yeniden yazım / İlk soru: yalnızca eşik altındaysa yeniden yazım + tekrar arama
  ├─> Yoğun Arama (BAAI/bge-m3 kosinüs benzerliği, top-20) ─┐
  └─> Seyrek Arama (Türkçe F5 gövdelemeli BM25, top-20)    ─┴─> RRF Birleştirme (c=60)
                                                                      │
                                                                      ▼
                                              Cross-Encoder Reranker (BAAI/bge-reranker-v2-m3)
                                                                      │
                                            ┌─────────────────────────┴─────────────────────────┐
                                    top-1 skoru < 0.5                                   top-1 skoru >= 0.5 
                                            │                                                   │
                                            ▼                                                   ▼
                           Çekimser Yanıt + linkler.json                       Üst-5 Chunk ([1]..[5]) + prompt.py
                             Resmî YTÜ Sayfa/Form Önerisi                        Yerel Ollama LLM (SSE Akışı)
                                                                                                │
                                                                                                ▼
                                                                           Tıklanabilir Kaynak Atıflı ([1], [2]) Yanıt
                                                                              + Yerel Belge İnceleme Çekmecesi
```

Mimari şemanın yüksek çözünürlüklü bölünmüş görsellerine [`dokumanlar/mimari/algoritma_semasi_cevrimdisi.png`](dokumanlar/mimari/algoritma_semasi_cevrimdisi.png) ve [`dokumanlar/mimari/algoritma_semasi_cevrimici.png`](dokumanlar/mimari/algoritma_semasi_cevrimici.png) (rapor kopyaları `rapor/assets/` altında) konumlarından erişilebilir.

---

## Hızlı Başlangıç (Kurulum ve Çalıştırma)

### 1. Ortam ve Bağımlılıklar

Gereksinimler: **Python 3.10+** (önerilen 3.11–3.13) ve isteğe bağlı olarak yerel dil modeli çıkarımı için **Ollama** (6 GB+ VRAM önerilir; CPU'da da çalışır).

```bash
# Sanal ortam oluşturma ve bağımlılıkları kurma
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# Linux / macOS
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Ortam Değişkenleri (`.env`)

Örnek yapılandırma dosyasını kopyalayıp kendi donanım profilinize göre düzenleyin:

```bash
cp .env.example .env
```

Varsayılan önerilen profil (`.env.example`):

| Değişken | Varsayılan | Açıklama |
| :--- | :--- | :--- |
| `EMB_KEY` | `bge-m3` | Embedding modeli (`bge-m3`, `e5-instruct`, `gemma2`, `qwen3-0.6b`, `cosmos-tr`) |
| `RERANKER_KEY` | `bge-v2-m3` | Cross-Encoder reranker (`bge-v2-m3`, `qwen3-0.6b`, `cosmos-tr`, `none`) |
| `THRESHOLD` | `0.5` | Kapsam dışı soru karar eşiği (`bge-v2-m3=0.5`, `cosmos-tr=0.97`, `qwen3-0.6b=5.76`); kalibre değer 0,83 gündelik dille yazılmış soruları kestiği için düşürüldü |
| `TOP_K` / `TOP_N` | `20` / `5` | RRF aday havuzu ve LLM'e gönderilecek üst bağlam parçası sayısı |
| `EMB_DEVICE` / `RERANKER_DEVICE` | `cpu` / `auto` | Ayrık cihaz yerleşimi (6 GB VRAM için embedding CPU, reranker GPU) |
| `LLM_BACKEND` | `auto` | `auto` (Ollama varsa kullan, yoksa `mock`), `ollama` veya `mock` |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | `localhost` yerine `127.0.0.1` (Windows'ta `localhost` her istekte ~2 sn ekliyor) |
| `OLLAMA_MODEL` | `gemma4-e4b-metin:latest` | Yerel Ollama model etiketi (yalnızca metin Gemma; bkz. 3. adım) |
| `PROMPT_VERSION` | `v1` | `v1` (Gemma/Ministral için önerilen) veya `v2` (Qwen için önerilen) |
| `PDF_BUTCE_TOKEN` | `5000` | Sohbet PDF ekinden bağlama girecek en fazla token |
| `OFFLINE_MODE` | `false` | `true` yapıldığında `HF_HUB_OFFLINE=1` ile tamamen çevrimdışı çalışır |

### 3. Yerel Dil Modelini İndirme (Ollama)

Canlı LLM yanıtları için [Ollama](https://ollama.com/) kuruluysa önerilen modeli bir kez indirin:

```bash
# Önerilen birincil model: Gemma-4-E4B Q4_K_M + yalnızca metin sürümü (görsel/ses projektörü çıkarılır;
# 3,2 GB, tamamen GPU'da, ~48 tok/sn). Orijinal model metin sürümünün kaynağı olarak kurulu kalmalı.
ollama pull hf.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M
python scripts/ollama_metin_modeli.py   # -> gemma4-e4b-metin:latest

# İsteğe bağlı alternatif modeller
ollama pull hf.co/unsloth/Qwen3.5-4B-GGUF:Q4_K_M
ollama pull hf.co/unsloth/Ministral-3-3B-Instruct-2512-GGUF:Q4_K_M
```

> **Not:** Ollama'yı `LLAMA_ARG_CACHE_RAM=0` ortam değişkeniyle başlatmanız önerilir (aksi halde llama-server prompt önbelleği RAM kullanımını ~8 GB artırır).

> **Not:** Ollama çalışmıyorsa veya henüz model indirilmediyse uygulama `LLM_BACKEND=auto` ile hata vermeden `mock` modunda açılır; hibrit arama, reranker, kapsam dışı tespiti, link yönlendirme ve yerel belge inceleme özellikleri eksiksiz test edilebilir.

### 4. Uygulamayı Doğrulama ve Başlatma

```bash
# 1. Veri dosyaları, embedding indeksleri, GPU/CPU cihazları ve Ollama erişimini kontrol edin
python -m app --check

# 2. FastAPI backend + Web Arayüzünü başlatın
python -m app
```

* **Web Arayüzü:** `http://127.0.0.1:8000`
* **Swagger / OpenAPI:** `http://127.0.0.1:8000/docs`
* **Tamamen Çevrimdışı Çalıştırma:** `HF_HUB_OFFLINE=1 python -m app` (veya `.env` içinde `OFFLINE_MODE=true`)

### 5. Otomatik Testleri Çalıştırma

```bash
pytest -q
```

`tests/` altında API uç noktaları, yapılandırma doğrulaması, link yönlendirme/URL normalizasyonu, RAG akış hattı ve hibrit arama için **20 otomatik test** yer almaktadır.

---

## Web Arayüzü ve API Uç Noktaları (`app/`)

Uygulama tek bir FastAPI servisi üzerinden hem REST/SSE API'yi hem de yerleşik tek sayfalık web arayüzünü (`app/ui/static/index.html`) sunar:

| Yöntem | Uç Nokta | Açıklama |
| :--- | :--- | :--- |
| `GET` | `/` | Dahili Web Sohbet Arayüzü (**Öğrenci** ve **AR-GE** modları, Açık/Koyu tema) |
| `GET` | `/api/health` | Sağlık durumu, cihaz/VRAM bilgisi, yüklü modeller ve Ollama erişimi |
| `GET` | `/api/options` | Kullanılabilir embedding/reranker modelleri, kalibre eşikler ve kurulu Ollama modelleri |
| `POST` | `/api/chat` | Senkron RAG yanıtı (kaynaklar, yönlendirme linkleri, telemetri) |
| `POST` | `/api/chat/stream` | Server-Sent Events (SSE) canlı yanıt akışı (`status`, `rewrite`, `sources`, `token`, `done`); istekte `gecmis` alanıyla son sohbet turları gönderilir |
| `GET` | `/api/documents/{belge_id}` | Yerel mevzuat belgesi tam metni ve parçaları (belge çekmecesi için) |
| `GET` | `/api/documents/{belge_id}/raw` | Ham PDF/HTML kaynak belgesini doğrudan görüntüleme |
| `POST` | `/api/attachments/pdf` | Geçici sohbet PDF eki yükleme (yalnızca RAM, TTL korumalı) |
| `DELETE` | `/api/attachments/{attachment_id}` | Geçici PDF ekini bellekten kaldırma |
| `POST` | `/api/reload` | `.env` yapılandırmasını yeniden yükleme |

---

## Dizin Yapısı

```text
Ara_Proje/
├── app/                                # FastAPI backend servisi ve dahili Web Sohbet Arayüzü
│   ├── __main__.py                     # CLI giriş noktası (`python -m app` / `--check`)
│   ├── config.py                       # Pydantic ortam yapılandırması ve kalibre eşik profilleri
│   ├── schemas.py                      # API istek/yanıt şemaları
│   ├── api/
│   │   ├── main.py                     # FastAPI uygulaması, yaşam döngüsü (lifespan) ve statik sunum
│   │   └── routes.py                   # REST & SSE uç noktaları (`/api/*`)
│   ├── services/
│   │   ├── search.py                   # Hibrit arama (dense + BM25 + RRF), reranker ve birim kapsam uyarısı
│   │   ├── links.py                    # `linkler.json` semantik yönlendirme ve YTÜ URL normalizasyonu
│   │   ├── llm.py                      # Yerel Ollama istemcisi (senkron + akış) ve Mock yedek motoru
│   │   └── pipeline.py                 # Uçtan uca RAG orkestrasyonu, atıf temizleme ve RAM PDF eki
│   └── ui/static/                      # Sıfır dış bağımlılıklı tek dosya arayüz (`index.html`) ve YTÜ logoları
├── tests/                              # Pytest birim ve entegrasyon test paketi (20 test)
│   ├── test_api.py                     # FastAPI ve SSE uç nokta testleri
│   ├── test_config.py                  # Yapılandırma ve eşik profili testleri
│   ├── test_links.py                   # Link yönlendirme ve URL normalizasyon testleri
│   ├── test_pipeline.py                # Uçtan uca RAG pipeline ve atıf doğrulama testleri
│   └── test_search.py                  # Hibrit arama ve kapsam dışı filtreleme testleri
├── deneyler/                           # Tekrarlanabilir deney çıktıları (CSV, JSON, JSONL)
│   ├── retrieval_167/                  # 167 soruluk 5 embedding × 3 reranker matrisi ve eşik/AUC analizi
│   ├── dil_modeli/                     # 1. aşama (88 ortak soru) HuggingFace full/8bit/4bit + kör hakem karşılaştırması
│   ├── dil_modeli_167/                 # 2. aşama (167 soru) yerel Ollama GGUF (Q4_K_M) + kör hakem karşılaştırması
│   ├── gemma_prompt_v2/ & qwen_prompt_v2/ # Prompt v1 vs v2 karşılaştırma deneyleri (167 soru)
│   ├── uctan_uca_v1/                   # Uçtan uca Gemma-4-E4B (orijinal vs yalnızca metin) değerlendirmesi
│   ├── link_modulu/                    # `linkler.json` yönlendirme modülü AUC ve hit metrikleri
│   ├── belge_yukleme_v2/               # Geçici PDF yükleme (tam metin / parça kipi) 17 soruluk değerlendirme
│   ├── takip_sorulari_son/ & _genel_*/ # Çok turlu takip sorusu yeniden yazımı (ayar ve bağımsız 30 sohbetlik set)
│   ├── uygulama_v1/ & uygulama_v2/     # Çalışan uygulama (FastAPI) üzerinden uçtan uca test: 167 soru, takip, PDF, model değişimi
│   ├── esiksiz_smoke/                  # Eşik kaldırıldığında kapsam dışı sorular (Gemma / Ministral)
│   ├── yedek_arama_smoke/              # Gündelik dille 30 soruda yeniden yazım ve yedek arama
│   ├── once_asil_smoke/                # "Önce asıl soru" ile "her zaman yeniden yazım" karşılaştırması
│   └── model_degisim/                  # Çalışma zamanında dinamik model geçişi süre/bellek ölçümleri
├── dokumanlar/
│   ├── literatur/                      # 26 makalelik doğrulanmış literatür taraması (Excel, CSV, PDF'ler)
│   ├── mimari/                         # Uçtan uca RAG sistem mimarisi (`algoritma_semasi_cevrimdisi.png`, `algoritma_semasi_cevrimici.png`)
│   ├── modeller/                       # Gemma 2/3/4 ve Qwen 2.5/3 (1B–9B) dil modeli araştırma tablosu
│   ├── poster/                         # Final proje posterleri (`YTU_Student_Affairs_Assistant_Poster_EN.png`, `_TR.png`)
│   ├── raporlar/                       # Etkileşimli HTML deney raporları ve yanıt inceleme arayüzleri
│   └── calisma_notlari.md              # Parçalama, OCR, embedding, reranker, eşik, LLM ve uygulama çalışma notları
├── notebooks/
│   ├── 01_embedding_karsilastirma.ipynb # 5 embedding modeli + Türkçe F5 BM25 + RRF karşılaştırma deneyleri
│   ├── 02_reranker_karsilastirma.ipynb  # 5 embedding × 3 Cross-Encoder reranker matrisi ve AUC/eşik analizi
│   └── 03_dil_modeli_colab.ipynb        # Colab GPU üzerinde aday dil modellerinin yanıt üretim deney defteri
├── rapor/                              # Overleaf ile senkronize LaTeX Final Raporu kaynak dosyaları
│   ├── RDTemplate.tex                  # Final Raporu: Özet/Abstract, Bölüm 1–5, Kaynakça ve Ekler
│   ├── kaynaklar.bib                   # 32 akademik kaynağın BibTeX veri tabanı
│   └── assets/                         # Rapor görselleri (`logo.png`, `ara_proje_gantt.png`, bölünmüş şemalar, deney grafikleri)
├── veriseti/
│   ├── islenmis/
│   │   ├── belgeler.jsonl              # Resmî belgelerden oluşan temizlenmiş Markdown bilgi tabanı (278 aktif belge)
│   │   ├── chunks.jsonl                # Belge türüne duyarlı parçalanmış 2.678 bilgi parçası (chunk)
│   │   └── embeddings/                 # 5 embedding modeli için vektör matrisleri (`.npy`) ve meta verileri (`.json`)
│   ├── degerlendirme/
│   │   ├── test_seti_1_parti.jsonl     # 105 soruluk 1. parti değerlendirme soru seti (`TS-001`..`TS-105`, Şema v2)
│   │   ├── test_seti_2_parti.jsonl     # 62 soruluk 2. parti değerlendirme soru seti (`TS-106`..`TS-167`, Şema v2)
│   │   ├── test_seti.jsonl             # 167 soruluk birleştirilmiş tam altın standart değerlendirme seti
│   │   ├── baglamlar/                  # Dil modeli deneyleri için önceden çekilmiş üst-10 reranker bağlamları
│   │   └── README.md                   # Test veri kümesi dağılımı ve Şema v2 dokümantasyonu
│   ├── sft/
│   │   ├── sft_taslak.jsonl            # Test setinde kullanılmayan 70 SSS'den üretilmiş 187 örneklik SFT veri seti
│   │   └── README.md                   # Sıfır veri sızıntısı (zero data leakage) ve SFT şema dokümantasyonu
│   ├── linkler.json                    # 1.988 düğümlü web bağlantı ağacı (5 birim sitesi yönlendirme indeksi)
│   └── kaynaklar.json                  # Ham dosyaların kaynak URL ve sayfa meta verileri
├── scripts/                            # Veri toplama, işleme, retrieval, LLM üretimi ve değerlendirme script'leri
├── .env.example                        # Ortam değişkenleri yapılandırma şablonu
├── requirements.txt                    # Python kütüphane bağımlılıkları
└── README.md
```

---

## Proje İlerleme Durumu

- [x] **Veri toplama ve yapısal dönüştürme** (`veriseti/islenmis/belgeler.jsonl` — 5 birimden 278 aktif resmî belge, 196 tablo, `linkler.json`)
- [x] **Akademik literatür taraması ve fizibilite analizi** (6 temada 26 hakemli makale, Ara Rapor-1 + danışman revizyonları)
- [x] **Belge türüne duyarlı parçalama (chunking)** (`veriseti/islenmis/chunks.jsonl` — 6 yapısal tipte **2.678 chunk**, medyan 193 / maks 497 token)
- [x] **Altın standart değerlendirme test soru seti — 167 soru + canlı URL doğrulaması** (`veriseti/degerlendirme/test_seti.jsonl`, Şema v2, 99 doğrulanmış benzersiz URL)
- [x] **167 soruluk tam embedding, hibrit arama, reranker ve karar eşiği deneyleri** (`deneyler/retrieval_167/` — 5 embedding × 3 reranker matrisi, seçilen hat: `bge-m3 + BM25 (RRF)` $\rightarrow$ `bge-reranker-v2-m3`, kalibre $\tau = 0.83$, uygulamada 0,5)
- [x] **Sıfır veri sızıntılı SFT veri seti taslağı** (`veriseti/sft/sft_taslak.jsonl` — 187 örnek, %0 SSS örtüşmesi)
- [x] **Dil modeli karşılaştırma deneyleri (HF full/8bit/4bit + yerel Ollama GGUF Q4_K_M)** (`deneyler/dil_modeli/`, `deneyler/dil_modeli_167/`, `deneyler/uctan_uca_v1/`)
- [x] **Link yönlendirme, geçici PDF yükleme ve çok turlu takip sorusu modülleri ve değerlendirmeleri** (`deneyler/link_modulu/`, `deneyler/belge_yukleme_v2/`, `deneyler/takip_sorulari_son/`)
- [x] **FastAPI backend servisi, SSE canlı akış ve Öğrenci/AR-GE Web Arayüzü** (`app/`, `tests/` — 20/20 test geçer)
- [x] **Deney modüllerinin uygulamaya entegrasyonu ve uçtan uca uygulama testi** (soru yeniden yazımı, PDF eki, link önerisi, model değişimi; `deneyler/uygulama_v2/`)
- [x] **Ara Rapor-2 Sistem Tasarımı** (`rapor/RDTemplate.tex` — danışman revizyonları dahil)
- [x] **Final Raporu (Özet, Abstract, Bölüm 4 Deneysel Sonuçlar, Bölüm 5 Sonuç ve Tartışma, Ekler)** (`rapor/RDTemplate.tex`)
- [x] **İngilizce poster ve demo videosu** (`dokumanlar/poster/`, [Demo Videosu](https://youtu.be/GrfD0jY9SDs))

---

## 1. Bilgi Tabanı ve Belge Türüne Duyarlı Parçalama (`belgeler.jsonl` & `chunks.jsonl`)

### 1.1. Birimlere Göre Resmî Belge ve Chunk Dağılımı

Ham veri hazırlama aşamasında ikili Office dosyaları (`.doc`/`.xls`) ve Word otomatik madde/fıkra numaralandırmaları (`ConvertNumbersToText`) `scripts/prepare_office.py` ile dönüştürülmüş; boş şablonlar, kişisel veri içeren listeler ve yürürlükten kalkmış eski mevzuat kopyaları elenirken 2026–2027 Bilgisayar Mühendisliği haftalık ders programları (`LisansV6`, `LisansustuV4`, `BT_V5`, `SiberGuvenlikV3`) ve ÇDTP belgeleri metin katmanlarıyla bilgi tabanına dahil edilmiştir.

| Birim Kodu | Kurumsal Kaynak | Kapsanan Belge Türleri | Aktif Belge | Chunk Sayısı | Ort. Chunk/Belge |
| :--- | :--- | :--- | :---: | :---: | :---: |
| `erasmus` | Erasmus+ Koordinatörlüğü (`erasmus.yildiz.edu.tr`) | 96 süreç ve bilgilendirme sayfası; KA131/KA171 el kitapları, çağrı metinleri, hibe/kontenjan tabloları ve otomasyon kılavuzlarından oluşan 26 ek belge | 122 | 861 | 7,1 |
| `ogi` | Öğrenci İşleri Daire Başkanlığı (`ogi.yildiz.edu.tr`) | 1 yönetmelik, 14 yönerge, 11 senato esas ve ilkesi, 4 öğrenci affı esası, 15 iş akışı, 12 bilgilendirme ve 3 eki, 4 sayfa, 3 form, 2 not dönüşüm tablosu, 1 akademik takvim | 70 | 1.024 | 14,6 |
| `fbe` | Fen Bilimleri Enstitüsü (`fbe.yildiz.edu.tr`) | 6 lisansüstü mevzuat/esas, 13 sistem kılavuzu, 6 akademik takvim, 20 bilgilendirme sayfası; tez yazım kılavuzu ve kontenjan/dönüşüm tablolarından oluşan 15 ek belge | 60 | 606 | 10,1 |
| `ce` | Bilgisayar Mühendisliği Bölümü (`ce.yildiz.edu.tr`) | 13 staj yönerge/takvim/form belgesi, 4 haftalık ders programı, 4 ara/bitirme projesi esası, 3 ÇDTP duyuru ve proje belgesi | 24 | 168 | 7,0 |
| `elk` | Elektrik-Elektronik Fakültesi (`elk.yildiz.edu.tr`) | 39 sayfalık YTÜ Öğrenci Rehberi ve 1 fakülte iletişim sayfası | 2 | 19 | 9,5 |
| **Toplam** | **5 Birim / 23 Alt Kategori** | **`linkler.json`: 1.988 düğümlü yönlendirme ağacı** | **278** | **2.678** | **9,6** |

> **Not:** Ham dönüştürme çıktısı `belgeler.jsonl` içinde 279 kayıt yer almakta olup `fbe` altındaki taranmış *Tezlerin Elektronik Ortam İşlemleri* PDF belgesi metin katmanı (OCR) bozuk olduğu için kalite filtresiyle `chunk.py` aşamasında elenmiş ve aktif bilgi tabanı **278 resmî doküman** üzerinden kurulmuştur.

### 1.2. Yapısal Parçalama Stratejileri (`scripts/chunk.py`)

`BAAI/bge-m3` tokenizer'ı ile **500 token** üst sınırını (bölümlerde en fazla 60 token örtüşme, tablo satırlarında ~200 token grup hedefi) esas alan kural tabanlı parçalama uygulanmış; her parçanın `embed_metin` alanına `[Birim] Belge Başlığı > Bölüm > Madde` bağlam öneki eklenmiştir:

| Chunk Tipi (`tip`) | Adet | Oran (%) | Token (Medyan / Maks.) | Uygulama Kuralı |
| :--- | :---: | :---: | :---: | :--- |
| `tablo_satiri` | 980 | %36,6 | 174 / 494 | Akademik takvim, not dönüşüm, ders programı ve kontenjan tablolarının `"Sütun: Değer"` cümlelerine çevrilerek gruplanan satırları |
| `madde` | 836 | %31,2 | 197 / 497 | Yönetmelik, yönerge ve senato esaslarında `MADDE N` veya `Geçici Madde N` sınırlarına göre ayrılan (uzunsa fıkra/bentten bölünen) maddeler |
| `bolum` | 721 | %26,9 | 448 / 494 | Başlık (`##`) ve paragraf sınırlarına göre en fazla 60 token örtüşmeyle bölünen kılavuz, el kitabı ve bilgilendirme sayfaları |
| `tam_belge` | 101 | %3,8 | 279 / 496 | Tek parçada bütünlüğü korunan kısa belgeler, iş akışları (`İA-*`) ve formlar (`FR-*`) |
| `onsoz` | 24 | %0,9 | 99 / 377 | Madde veya kural yapılı mevzuat belgelerinde ilk maddeden önce yer alan amaç, kapsam ve karar bilgileri |
| `numarali` | 16 | %0,6 | 400 / 479 | `MADDE` ibaresi taşımayan senato esaslarındaki `1.`, `2)` biçimli numaralı kuralların bölünmeden gruplanan parçaları |
| **Toplam** | **2.678** | **%100,0** | **193 / 497** | **512 token sınırını aşan parça sayısı: 0 (ortalama: 258 token)** |

---

## 2. Deneysel Sonuçlar (167 Soruluk Altın Standart Set)

### 2.1. Geri-Getirme (Retrieval), Reranker ve Karar Eşiği (`deneyler/retrieval_167/`)

167 soruluk tam altın standart seti (133 kapsam içi + 34 kapsam dışı/link) üzerinde 5 embedding modeli, Türkçe F5 gövdelemeli BM25 + RRF ($c=60$) ve 3 Cross-Encoder reranker karşılaştırılmıştır (`deneyler/retrieval_167/matris.csv` ve `esik.csv`):

| Yöntem / Model Kombinasyonu | Belge Hit@1 | Belge Hit@3 | Belge Hit@5 | Belge MRR@20 | Madde Hit@1 | Madde Hit@5 | Madde MRR@20 | Lisans/Lisansüstü Recall@5 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `BAAI/bge-m3` (yalnızca yoğun) | 0,722 | 0,850 | 0,895 | 0,801 | 0,589 | 0,795 | 0,693 | 0,700 |
| `bge-m3 + BM25 (RRF)` (hibrit) | 0,722 | 0,902 | 0,940 | 0,818 | 0,603 | 0,836 | 0,720 | 0,722 |
| `bge-m3 + BM25` $\rightarrow$ `cosmos-tr` reranker | 0,737 | 0,902 | 0,932 | 0,822 | **0,726** | 0,918 | 0,805 | 0,778 |
| `bge-m3 + BM25` $\rightarrow$ `Qwen3-Reranker-0.6B` | 0,752 | 0,947 | 0,962 | 0,845 | 0,671 | 0,932 | 0,794 | 0,694 |
| **Seçilen Hat:** `bge-m3 + BM25 (RRF)` $\rightarrow$ **`BAAI/bge-reranker-v2-m3`** | **0,812** | **0,970** | **0,970** | **0,882** | 0,699 | **0,959** | **0,809** | **0,794** |
| `gemma2 + BM25` $\rightarrow$ `BAAI/bge-reranker-v2-m3` | **0,820** | **0,970** | **0,977** | **0,888** | 0,699 | **0,959** | 0,808 | 0,822 |
| `cosmos-tr + BM25` $\rightarrow$ `BAAI/bge-reranker-v2-m3` | 0,812 | **0,970** | **0,970** | 0,884 | 0,699 | **0,959** | 0,808 | **0,844** |

* **Kapsam Dışı Soru Tespiti ($\tau = 0.83$):** `bge-reranker-v2-m3` top-1 skoru kapsam içi soruları (medyan **0,997**) kapsam dışı sorulardan (tüm kapsam dışı medyan **0,279**, yalnızca `bulunamadi` medyan **0,074**) **ROC AUC = 0,917** (tüm kapsam dışı) ve **ROC AUC = 0,981** (yalnızca `bulunamadi`) ile ayırmaktadır. $\tau = 0.83$ eşiğinde 133 kapsam içi sorudan yalnızca 2'si eşik altında kalmaktadır.
* **Uygulamada $\tau = 0.5$:** Test setindeki sorular belgelerin diline yakın yazıldığı için kalibre eşik (0,83) gündelik dille yazılmış soruları kesiyordu (ör. doğru belge 1. sıradayken skor 0,75). Uygulamada eşik 0,5'e indirildi; 167 soruda yalnızca 2 sonuç değişiyor (TS-008 artık doğru yanıtlanıyor, TS-156 dil modeline gidip Gemma tarafından reddediliyor). Eşik tamamen kaldırıldığında Gemma 23 kapsam dışı sorunun 23'ünü kendisi reddederken Ministral 13'üne uydurma yanıt verdi (`deneyler/esiksiz_smoke/`).

### 2.2. Dil Modeli Karşılaştırması: Otomatik Metrikler, Kör LLM Hakem ve Yerel GGUF (`dil_modeli/`, `dil_modeli_167/`, `uctan_uca_v1/`)

Dil modelleri iki aşamada değerlendirilmiştir:
1. **1. Aşama (88 ortak soru, Colab/Lokal — `deneyler/dil_modeli/`):** `full` (`bf16`/`fp16`) ve `4-bit NF4` hassasiyetlerinde 4B ile 8B/9B sınıfı modeller karşılaştırılmıştır. Otomatik metrikler (`sayi_isabeti`, `token_f1`) yön ve anlam hatalarını yakalayamadığından **DeepSeek V4.1 Flash** ile kör, karışık sıralı hakem değerlendirmesi yapılmıştır (doğruluk `0–2`, sadakat `0/1`, davranış `0/1`). `Gemma-4-E4B full` **1,70/2,00** doğruluk ve **%93** sadakat ile birinci olmuş; `Ministral-3-8B full` (`1,67`), `Qwen3.5-9B full` (`1,64`), `Qwen3.5-4B 4-bit` (`1,45`) ve `Ministral-3-3B` (`1,27–1,32`) onu izlemiştir.
2. **2. Aşama (167 soru, Yerel Ollama GGUF `Q4_K_M` — `deneyler/dil_modeli_167/`):** Sabit `bge-m3 + bge-reranker-v2-m3` bağlamı (kanıtın bağlamda bulunma oranı **%94,0**) ile yerel RTX 4050 (6 GB VRAM) üzerinde çalıştırılan 3 kuantize modelin sonuçları:

| Model (Ollama GGUF `Q4_K_M`) | Hakem Doğruluk (0–2) | Sadakat | Sayı İsabeti | Token F1 | Uydurma Sayı | Atıf Oranı / Doğruluğu | Bulunamadı Ret | Hız (tok/sn) | Tepe VRAM |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`Gemma-4-E4B`** *(Önerilen)* | **1,72** | **%91** | 0,705 | **0,525** | **0,008** | 0,985 / **0,746** | **23/23** | 42,4 | 4,24 GB |
| `Qwen3.5-4B` | 1,51 | %68 | 0,698 | 0,492 | 0,018 | **0,992** / 0,715 | 20/23 | 53,6 | 3,95 GB |
| `Ministral-3-3B` | 1,22 | %42 | **0,726** | 0,493 | 0,038 | 0,880 / 0,723 | 15/23 | **65,7** | **3,92 GB** |

* **Sadece Metin Gemma Optimizasyonu (`gemma4-e4b-metin`, `deneyler/uctan_uca_v1/`):** Orijinal Unsloth GGUF paketi ~1 GB'lık görsel/ses projektörü (`mmproj`) nedeniyle 5,7 GB kaplayıp GPU'ya %56 sığarken, `scripts/ollama_metin_modeli.py` ile projektör çıkarıldığında model **3,2 GB** ile tamamen GPU'ya yerleşmektedir. Canlı 167 soruluk uçtan uca testte medyan ilk token süresi (**TTFT**) **6,4 sn → 1,6 sn**, medyan toplam yanıt süresi **12,1 sn → 4,9 sn**, hız **29,7 → 48,7 tok/sn**, tepe VRAM (reranker dahil) **5,7 → 4,9 GB** olmuş; doğruluk (**1,67/2**), sadakat (**%90**), uydurma sayı (**0,000**) ve `bulunamadi` doğru ret (**23/23**) korunmuştur.
* **Cihaz Yerleşimi ve Dinamik Model Değiştirme (`deneyler/model_degisim/`):** Embedding CPU'da (`bf16`, `0,08 sn/sorgu`, `1,6 GB RAM`), reranker ve LLM GPU'da tutulduğunda toplam süre tümü GPU'da yerleşime göre **14,1 sn → 8,1 sn** düşmektedir. Çalışma zamanında modeller arası geçiş (boşaltma + yükleme) `3,6–5,6 sn` (3 tur medyanı) sürmekte ve her an yalnızca tek dil modeli VRAM'de tutulmaktadır.
* **Prompt v2 Etkisi (`gemma_prompt_v2/`, `qwen_prompt_v2/`):** Kural sıkılaştırması Qwen'de doğruluğu `1,49 → 1,53` ve birim ayrımlı sadakati `%47 → %80` iyileştirirken, Gemma'da doğruluğu `1,65 → 1,62` hafifçe düşürdüğü için uygulamada Gemma/Ministral için `v1`, Qwen için `v2` varsayılan profil seçilmiştir.

### 2.3. Ek Modül Değerlendirmeleri

* **Link Yönlendirme Modülü (`deneyler/link_modulu/ozet.json`):** 1.616 indekslenmiş link belgesi üzerinde medyan **0,191 sn** sürede çalışır; `link` sorularını `bulunamadi` sorularından **AUC = 0,98** ile ayırır (`link` medyan skoru **0,706**, `bulunamadi` medyan skoru **0,001**; 11 link sorusunda Hit@5 = **8/11**).
* **Geçici PDF Eki Modülü (`deneyler/belge_yukleme_v2/ozet.json`):** Kısa belgeler (4 sayfa, 1.878 token) tam metin kipinde (0,29 sn), uzun belgeler (10–24 sayfa, 10.932–19.527 token) dinamik parça kipinde (1,53–3,17 sn) işlenerek 17 soruluk testte **17/17 (%100)** doğruluk elde edilmiştir.
* **Çok Turlu Takip Sorusu Yeniden Yazımı (`deneyler/takip_sorulari_son/`, `deneyler/takip_sorulari_yeni/`):** Prompt'un ayarlandığı 24 takip sorusunda hedef belge **23/24** ilk 5'te; prompt'a hiç bakılmadan yazılmış bağımsız 25 takip sorusunda **21/25** (yeniden yazımsız 20/25), konu değişimlerinde soru bozulmadı (yeniden yazım medyan **0,73 sn**). Ölçümler yedek arama varken yapıldı; yedek arama gündelik dille 30 soruda yalnızca 1 kez devreye girdiği için uygulamadan kaldırıldı (`deneyler/yedek_arama_smoke/`).
* **İlk Soruda Koşullu Yeniden Yazım (`deneyler/once_asil_smoke/`):** Her soruyu yeniden yazmak bazen doğru soruyu bozuyordu (ör. "müdek" -> "müdür"); sohbetin ilk sorusu artık yalnızca eşiğin altında kalırsa yeniden yazılıyor. Takip sorularında asıl soruyla aramak, konusu yazılmayan soruların eşiği yanlış belgelerle geçmesine yol açtığı için takip soruları her zaman yeniden yazılıyor.
* **Uygulama Üzerinden Uçtan Uca Test (`deneyler/uygulama_v2/`, eşik 0,83 iken):** 167 soruda bağlam ve eşik kararı deney hattıyla **167/167** aynı, `bulunamadi` **23/23**, ilk token medyan **1,77 sn**; PDF sorularında **16/17**; model değişiminde her an tek model yüklü.

---

## 3. Altın Standart Test Seti (167 Soru) ve SFT Veri Seti (187 Örnek)

Değerlendirme veri kümesi (`veriseti/degerlendirme/test_seti.jsonl`) iki parti halinde **167 soru** (`TS-001`..`TS-167`, Şema v2) olarak hazırlanmış; her kapsam içi öğeye `belgeler.jsonl` içinde birebir geçen `kanit` metni, standart `madde` etiketi ve canlı doğrulanan **99 benzersiz URL** eklenmiştir.

Toplam **126 SSS sorusu** (`ogi`: 73, `ce`: 41, `elk`: 12) bilgi tabanından ayrı tutulmuştur. Test kümesindeki (`test_seti.jsonl`) 167 sorunun **46'sı** doğrudan SSS kaynaklı (`sss_ogi`: 29, `sss_ce`: 10, `sss_elk`: 7), **77'si** doğrudan mevzuat belgelerinden yazılan, **13'ü** lisans/lisansüstü karşılaştırması ve **31'i** kapsam dışı/link yönlendirme sorusudur. Opsiyonel SFT veri seti taslağı (`veriseti/sft/sft_taslak.jsonl`, nihai modelde uygulanmadı) için test sorularıyla konu örtüşmesi taşıyan 56 SSS kaydı dışarıda bırakılıp kalan **70 SSS** üzerinden 187 örnek hazırlanarak **%0 veri sızıntısı** korunmuştur:

| Beklenen Davranış | Test 1. Parti | Test 2. Parti | Test Toplam | SFT Örnek Sayısı | Hedeflenen Sistem Davranışı |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `kaynakli_yanit` | 80 | 38 | **118** | **141** (47 SSS $\times 3$) | Mevzuat parçalarından köşeli parantezli kaynak atfıyla (`[1]`) doğru yanıt üretimi |
| `birim_ayrimli_yanit` | 10 | 5 | **15** | — | Lisans (`ogi`) ve lisansüstü (`fbe`) kurallarını birim bazında ayrı ayrı yanıtlama |
| `bulunamadi` | 10 | 13 | **23** | **34** (17 SSS $\times 2$) | Bilgi tabanında olmayan konularda çekimser kalma yanıtı |
| `link_yonlendirme` | 5 | 6 | **11** | **12** (6 SSS $\times 2$) | Bilgi tabanında olmayan form/portal sorularında resmî YTÜ linkine yönlendirme |
| **Toplam** | **105** | **62** | **167** | **187** | **Test ve SFT kümeleri arasında %0 SSS örtüşmesi** |

---

## 4. Literatür Taraması ve Raporlama (`rapor/RDTemplate.tex`)

Proje kapsamında 6 ana tema altında **26 hakemli akademik makale** (rapor kaynakçasında klasik erişim, kök bulma ve güncel model teknik kaynaklarıyla birlikte toplam **32 kaynak**) incelenmiştir:
1. **RAG Mimarisi ve Evrimi** (Lewis vd., Gao vd., Arslan vd., Jiang vd.)
2. **Yükseköğretim Chatbotları** (Kumluca Topallı / EkoBot, Neupane vd. / BARK-PLUG, Budak ve Aslan / UniROBO, Özer vd., Swacha ve Gracel, Németh vd.)
3. **Yoğun Bilgi Erişimi ve Türkçe Temsil Modelleri** (Karpukhin vd. / DPR, Baysan vd. / TR-MTEB, Ezerceli vd. / TurkColBERT, Chen vd. / BGE-M3)
4. **Yeniden Sıralama (Reranking) Stratejileri** (Al-Ammar vd., Wang vd., Atagün vd., Çetin)
5. **Açık Kaynaklı Dil Modelleri ve PEFT/QLoRA** (Gemma 4, Qwen 3 / 3.5, Hu vd. / LoRA, Dettmers vd. / QLoRA, Bilgin ve Bozdemir)
6. **RAG Değerlendirme ve Sadakat Metrikleri** (Es vd. / RAGAS, Yu vd., Liu vd. / Lost in the Middle)

Özet tabloya [`dokumanlar/literatur/Literatür özet.xlsx`](dokumanlar/literatur/Literatür%20özet.xlsx), tam metinlere [`dokumanlar/literatur/Kaynaklar/`](dokumanlar/literatur/Kaynaklar/) ve LaTeX rapor kaynaklarına [`rapor/RDTemplate.tex`](rapor/RDTemplate.tex) konumlarından ulaşılabilir.

---

## 5. Veri Hattını ve Deneyleri Yeniden Çalıştırma Komutları

### 5.1. Veri Toplama ve `belgeler.jsonl` Dönüştürme Hattı
*(Not: `.doc`/`.xls` dönüşümü ve Word otomatik numaralandırmasını metne gömmek için Windows + Microsoft Office gerektirir.)*

```bash
python scripts/scrape_sss.py       # ogi SSS -> sss.{txt,jsonl}
python scripts/scrape_site.py      # ogi bilgilendirmeler, iş akışları, akademik takvim + kaynaklar.json
python scripts/scrape_fbe_elk.py   # fbe ve elk sayfaları, ekleri, elk SSS
python scripts/scrape_erasmus.py   # erasmus öğrenci hareketliliği sayfaları ve ekleri
python scripts/scrape_ce.py        # ce belgeleri, proje sitesi, ce SSS
python scripts/prepare_office.py   # .doc/.xls/.htm -> .docx/.xlsx
python scripts/convert.py          # tüm belgeler -> veriseti/islenmis/belgeler.jsonl (278 aktif belge)
python scripts/build_link_tree.py  # link ağacı -> veriseti/linkler.json
```

### 5.2. Parçalama, Embedding ve Değerlendirme Deneyleri

```bash
# 1. Belge türüne duyarlı parçalama (2.678 chunk) ve test seti madde kontrolü
python scripts/chunk.py

# 2. Embedding matrislerinin hesaplanması (bge-m3, e5-instruct, gemma2, qwen3-0.6b, cosmos-tr)
python scripts/embed.py bge-m3

# 3. Dil modeli deneyleri için üst-10 reranker bağlamlarının hazırlanması
python scripts/build_contexts.py

# 4. Değerlendirme ve optimizasyon betikleri
python scripts/eval_retrieval.py       # 167 soruluk retrieval & reranker matrisi
python scripts/ollama_metin_modeli.py  # Gemma-4-E4B'den mmproj çıkarıp gemma4-e4b-metin üretimi
python scripts/generate_ollama.py      # Yerel Ollama GGUF modelleri ile yanıt üretimi
python scripts/evaluate_answers.py     # Sayı isabeti, token F1, atıf ve ret metrikleri
python scripts/llm_judge.py            # DeepSeek V4.1 Flash ile kör LLM hakem değerlendirmesi
python scripts/eval_linkler.py         # Link yönlendirme modülü değerlendirmesi
python scripts/eval_belge_yukle.py     # Geçici PDF eki modülü değerlendirmesi
python scripts/eval_takip.py           # Çok turlu takip sorusu yeniden yazımı değerlendirmesi
python scripts/model_degisim.py        # Çalışma zamanında dinamik model değişimi ölçümü
python scripts/run_e2e.py              # Uçtan uca hat değerlendirmesi
python scripts/eval_uygulama.py        # Çalışan uygulamanın API'si üzerinden uçtan uca test (python -m app açıkken)

# 5. Uygulama birim ve entegrasyon testleri
pytest -q
```
