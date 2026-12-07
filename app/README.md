# `app/` — Backend ve Sohbet Arayüzü Modülü

YTÜ Öğrenci İşleri RAG Chatbot uygulamasının çevrimiçi sorgu, yönlendirme, API ve web arayüzü katmanı. Mevcut `scripts/`, `notebooks/` ve `veriseti/` dosyalarını değiştirmeden `app.ensure_scripts_path()` üzerinden mevcut retrieval ve prompt altyapısını kullanır.

## Dizin Yapısı

```text
app/
├── __init__.py       # Sürüm ve `scripts/` yol köprüsü (`ensure_scripts_path`)
├── config.py         # Pydantic v2 + `.env` tabanlı merkezi yapılandırma (`Settings`)
├── schemas.py        # FastAPI / UI veri sözleşmeleri (`ChatRequest`, `ChatResponse`, `HealthResponse`)
├── services/         # Erişim (`retrieval_service`), `linkler.json` yönlendirme (`link_router`), LLM adaptörü (`llm_provider`)
├── api/              # FastAPI uygulaması ve uç noktalar
└── ui/               # Kaynak atıflı sohbet arayüzü
```

## Temel `.env` Parametreleri

| Değişken | Varsayılan | Açıklama |
| :--- | :--- | :--- |
| `EMB_KEY` | `bge-m3` | Yoğun arama modeli (`bge-m3`, `e5-instruct`, `gemma2`, `qwen3-0.6b`, `cosmos-tr`) |
| `RERANKER_KEY` | `bge-v2-m3` | Cross-encoder reranker (`bge-v2-m3`, `qwen3-0.6b`, `cosmos-tr` veya kapatmak için `none`) |
| `THRESHOLD` | `0.83` | Kapsam dışı soru karar eşiği ($\tau$) |
| `TOP_K` / `TOP_N` | `20` / `5` | RRF/reranker aday havuzu (`TOP_K`) ve LLM bağlam sayısı (`TOP_N`) |
| `RETRIEVAL_DEVICE` | `auto` | Embedding/reranker cihazı (`auto`, `cpu`, `cuda`) |
| `LLM_BACKEND` | `mock` | Yanıt üretici modu (`mock`, `ollama`, `openai_compat`, `hf_local`) |
| `LLM_DEVICE` | `auto` | Yerel LLM cihazı (`auto`, `cpu`, `cuda`) |
| `HF_ADAPTER_PATH` | *(boş)* | İsteğe bağlı QLoRA (SFT) adaptör klasör yolu |

## Hazır Donanım Profilleri

### Profil A — Dahili GPU / CPU Geliştirme Ortamı (Berat)
```env
RETRIEVAL_DEVICE=cpu
LLM_BACKEND=mock          # Hızlı UI/API testi; canlı LLM için 'ollama'
LLM_DEVICE=cpu
OLLAMA_MODEL=qwen3:4b
```

### Profil B — RTX 4050 (6 GB VRAM) Yerel Demo Ortamı (Sezai)
```env
RETRIEVAL_DEVICE=cpu      # 6 GB VRAM'i tamamen LLM'e bırakmak için
LLM_BACKEND=hf_local      # veya 'ollama'
LLM_DEVICE=cuda
HF_MODEL_ID=Qwen/Qwen3.5-4B
HF_PRECISION=4bit
```

### Profil C — Bulut (Colab / Kaggle) Tünel Bağlantısı
```env
RETRIEVAL_DEVICE=auto
LLM_BACKEND=openai_compat
OPENAI_BASE_URL=https://<tunel-adresi>/v1
OPENAI_MODEL=Qwen/Qwen3.5-9B
```

## Yapılandırmayı Doğrulama

Proje kök dizininde (`Ara_Proje/`) çalıştırın:

```bash
python -m app.config
```

Tüm veri yolları (`chunks.jsonl`, `linkler.json`, `<emb_key>.npy/.json`) mevcutsa çıkış kodu `0` ile aktif yapılandırma özeti JSON olarak yazdırılır.
