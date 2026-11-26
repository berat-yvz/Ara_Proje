# İnce Ayar (SFT) Veri Seti Taslağı (`sft_taslak.jsonl`)

**Hazırlayan:** Berat YAVUZ (23011097)  
**Dosya:** `veriseti/sft/sft_taslak.jsonl` (**187 örnek**)  
**Kapsam:** Hafta 2 (H8) — Görev 2.2 (SFT Veri Seti Taslağı). Test setine (`test_seti.jsonl`, 167 soru) dahil edilmeyen **70 adet SSS sorusu** farklı öğrenci ifadeleriyle (`normal`, `gunluk`, `kisa`, `yazim_hatali`, `birlesik`) yeniden yazılarak (paraphrase) çoğaltılmış; her soru için hibrit geri-getirme hattı (`bge-m3` + `BM25`, RRF) çalıştırılarak üst-5 belge parçası (`chunks.jsonl`) ile `(bağlam, soru, cevap)` üçlüleri ve `scripts/prompt.py` şablonuyla tam uyumlu `messages` (`system`, `user`, `assistant`) dizileri oluşturulmuştur.

---

## 1. Veri Sızıntısı Önleme (Zero Data Leakage) ve Ayrım Özeti

Toplam 126 SSS sorusu (`ogi`: 73, `ce`: 41, `elk`: 12) tek tek incelenerek:
- **56 SSS sorusu** değerlendirme test setinde (`test_seti_1_parti.jsonl`: 45, `test_seti_2_parti.jsonl`: 11) kullanılmış ve SFT eğitim setinden **tamamen hariç tutulmuştur**.
- Geriye kalan **70 SSS sorusu** yalnızca SFT eğitim seti için ayrılmıştır:
  - **47 kapsam içi SSS maddesi $\times$ 3 farklı öğrenci ifadesi = 141 kaynaklı SFT örneği (`kaynakli_yanit`)**: Yanıtlar üst-5 bağlam içindeki birincil kaynağın köşeli parantezli numarasını (`[1]`, `[2]` vb.) referans gösterir.
  - **17 kapsam dışı tanıtım/genel SSS maddesi $\times$ 2 farklı öğrenci ifadesi = 34 negatif SFT örneği (`bulunamadi`)**: Modelin verilen kaynaklarda yer almayan konularda halüsinasyon üretmek yerine `"Bu konuda elimdeki belgelerde bilgi bulunamadı."` yanıtını vermesini öğretir.
  - **6 dış sistem/portal SSS maddesi $\times$ 2 farklı öğrenci ifadesi = 12 link yönlendirme SFT örneği (`link_yonlendirme`)**: Modelin bilgi tabanında yer almayan teknik destek/portal sorularında `"Bu konuda elimdeki belgelerde bilgi bulunamadı."` diyerek ilgili resmi YTÜ bağlantısına yönlendirme yapmasını öğretir.

| Örnek Tipi (`ornek_tipi`) | Kaynak SSS Sayısı | Çoğaltma Çarpanı | Toplam SFT Örneği |
| :--- | :---: | :---: | :---: |
| **`kaynakli_yanit`** | 47 | $\times 3$ | **141** |
| **`bulunamadi` (Negatif Örnek)** | 17 | $\times 2$ | **34** |
| **`link_yonlendirme` (Negatif + Link)** | 6 | $\times 2$ | **12** |
| **TOPLAM** | **70** | — | **187** |

---

## 2. Kayıt Şeması (`sft_taslak.jsonl`)

Her satır hem doğrudan `(baglam, soru, cevap)` alanlarını hem de HuggingFace `TRL` / `SFTTrainer` / `Unsloth` ile doğrudan eğitilebilen `messages` (`scripts/prompt.py` formatında) dizisini içerir:

```json
{
  "id": "SFT-001",
  "sss_no": "ogi-003",
  "site": "ogi",
  "kategori": "Üniversite Yeni Kayıt İşlemleri",
  "ornek_tipi": "kaynakli_yanit | bulunamadi | link_yonlendirme",
  "soru_bicimi": "normal | gunluk | kisa | yazim_hatali | birlesik",
  "hedef_chunk_id": "akademik-takvim-ytu-2026-2027-egitim-ogretim-yili-lisans-akademik-takvimi#000",
  "kaynak_chunk_idler": ["...", "...", "...", "...", "..."],
  "soru": "Öğrencinin sorduğu soru",
  "baglam": "Kaynaklar:\n\n[1] ...\n\n---\n\n[2] ...",
  "cevap": "Kaynak referanslı ([1]) veya kapsam dışı ('Bu konuda elimdeki belgelerde bilgi bulunamadı.') hedef yanıt",
  "messages": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "Kaynaklar:\n\n[1] ...\n\nSoru: ..."},
    {"role": "assistant", "content": "..."}
  ]
}
```
