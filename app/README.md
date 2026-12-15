# YTÜ Öğrenci İşleri RAG Chatbot Uygulaması (`app/`)

FastAPI tabanlı backend ve dahili web sohbet arayüzü.

## Hızlı Başlangıç

```bash
# 1. Ortamı doğrulayın (veri dosyaları, cihazlar, Ollama erişimi)
python -m app --check

# 2. Sunucuyu başlatın (API + Web Arayüzü tek adreste)
python -m app
```

Tarayıcıda açın: `http://127.0.0.1:8000` (OpenAPI dokümantasyonu: `http://127.0.0.1:8000/docs`)

## Çevrimdışı Çalışma

HuggingFace Hub önbelleğindeki modellerle internetsiz çalıştırmak için `.env` dosyasında `OFFLINE_MODE=true` yapın veya ortam değişkeni verin:

```bash
HF_HUB_OFFLINE=1 python -m app
```

## Başlıca Uç Noktalar

| Yöntem | Yol | Açıklama |
|---|---|---|
| `GET` | `/` | Dahili Web Sohbet Arayüzü (Öğrenci + AR-GE modu) |
| `GET` | `/api/health` | Sağlık, canlı model yükleme durumu ve Ollama erişimi |
| `GET` | `/api/options` | Embedding, reranker, kalibre eşikler ve Ollama model listesi |
| `POST` | `/api/chat` | Senkron RAG yanıtı |
| `POST` | `/api/chat/stream` | SSE canlı akış (`status`, `sources`, `token`, `done`) |
| `GET` | `/api/documents/{belge_id}` | Yerel mevzuat belgesi detayı |
| `GET` | `/api/documents/{belge_id}/raw` | Ham PDF/HTML belge görüntüleme |
| `POST` | `/api/attachments/pdf` | İsteğe bağlı geçici sohbet PDF eki (yalnızca RAM) |
| `DELETE` | `/api/attachments/{id}` | Geçici PDF ekini silme |

## Testler

```bash
pytest -q
```
