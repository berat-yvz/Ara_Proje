# Dil Modeli Araştırma Tablosu: Gemma ve Qwen Aileleri (1B–9B)

**Hazırlayan:** Berat YAVUZ (23011097)  
**Kapsam:** Hafta 1 (H7) — Gemma (Gemma 2, Gemma 3, Gemma 4) ve Qwen (Qwen 2.5, Qwen 3) model ailelerinin 1–9 milyar parametre aralığındaki sürümlerinin Türkçe performansı, VRAM gereksinimleri, lisans koşulları, hazır kuantize (quantized) sürüm ekosistemleri ve proje donanım ortamlarıyla (PC / Kaggle / Colab) uyumluluk analizi.

---

## 1. Yönetici Özeti ve Mimari Bağlam

Öğrenci İşleri RAG sisteminde dil modeli (LLM); `BM25 + BGE-M3` hibrit arama ve `bge-reranker-v2-m3` yeniden sıralama katmanından gelen üst-$k$ ($k=5$) yönetmelik/yönerge parçasını (yaklaşık 1.500–3.000 token bağlam) okuyarak **yalnızca verilen resmi metne dayalı**, **madde/fıkra atıflı (`[Kaynak: Belge Adı, Madde X]`)** ve **halüsinasyonsuz** Türkçe yanıt üretmekle görevlidir. Ayrıca sorunun cevabı bilgi tabanında yer almadığında `"bulunamadı"` kararını vererek `linkler.json` üzerinden ilgili birime yönlendirme yapmalıdır.

Bu görev profili, dil modelinden ansiklopedik ezber bilgisinden ziyade şu dört temel yetkinliği talep etmektedir:
1. **Türkçe Morfolojik ve Hukuki/İdari Metin Anlama:** Sondan eklemeli Türkçe yapıları, şart kiplerini (*"-ması halinde"*, *"hariç olmak üzere"*, *"en çok"*) ve lisans/lisansüstü ayrımını doğru çözümleme.
2. **Sıkı Talimat Takibi (Instruction Following) ve Format Sadakati:** Sistem istemindeki (system prompt) kısıtlara ve kaynak gösterim şablonuna sapmadan uyma.
3. **Uzun Bağlam İçi Kanıt Çıkarımı (In-Context Attribution):** Getirilen 5 parçalık bağlamın ortasında yer alan kuralları gözden kaçırmama (*Lost in the Middle* direnci).
4. **Donanım Kısıtlarına Uygunluk:** Geliştirme bilgisayarındaki **NVIDIA RTX 4050 Laptop (6 GB VRAM)** üzerinde yerel çıkarım (inference) yapabilme ve **Google Colab (1x T4 16 GB)** / **Kaggle (2x T4 32 GB)** üzerinde QLoRA ile ince ayarlanabilme (SFT).

---

## 2. Gemma ve Qwen (1B–9B) Ana Karşılaştırma Tablosu

Aşağıdaki tabloda Gemma 2, Gemma 3, Gemma 4 ile Qwen 2.5 ve Qwen 3 ailelerinin 0.6B–9B aralığındaki tüm aday modelleri teknik özellikleri, çok dilli/Türkçe kıyaslama skorları ve lisans bilgileriyle birlikte karşılaştırılmıştır. Benchmark skorları modellerin resmi teknik raporlarından (`Gemma 4 Technical Report, 2026`; `Qwen3 Technical Report, 2025`) alınmıştır.

| Model | Mimari & Parametre (Etkin / Toplam) | Bağlam Penceresi | Kelime Dağarcığı (Vocab) | Düşünme Modu (Thinking) | MMLU / MMLU-Pro | MMMLU (Çok Dilli) | INCLUDE (Yerel Diller) | IFEval (Talimat Takibi) | Lisans |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Gemma 2 2B-IT** | Dense (2.6B / 2.6B) | 8K | 256K | Yok | 52.2 / 22.1 | ~48.5 | ~38.0 | 80.2 | Gemma Terms of Use |
| **Gemma 2 9B-IT** | Dense (9.2B / 9.2B) | 8K | 256K | Yok | 71.3 / 42.8 | ~68.4 | ~54.5 | 88.4 | Gemma Terms of Use |
| **Gemma 3 1B-IT** | Dense (1.0B / 1.0B) | 32K | 262K | Yok | 26.3 / 9.7 | 26.6 | 25.6 | 62.5 | Gemma Terms of Use |
| **Gemma 3 4B-IT** | Dense (4.0B / 4.0B) | 128K | 262K | Yok | 59.5 / 29.2 | 59.6 | 49.1 | 84.1 | Gemma Terms of Use |
| **Gemma 4 E2B-IT** | Dense + PLE* (2.3B / 5.0B) | 128K | 262K | Var (`<\|think\|>`) | — / **60.0** | **67.4** | — | **94.6** | Gemma Terms of Use |
| **Gemma 4 E4B-IT** | Dense + PLE* (4.5B / 8.0B) | 128K | 262K | Var (`<\|think\|>`) | — / **69.4** | **76.6** | — | **96.7** | Gemma Terms of Use |
| **Qwen 2.5 1.5B-Inst.** | Dense (1.5B / 1.5B) | 32K (128K) | 152K | Yok | 60.9 / 28.5 | 60.3 | 39.6 | 71.2 | **Apache 2.0** |
| **Qwen 2.5 3B-Inst.** | Dense (3.1B / 3.1B) | 32K | 152K | Yok | 65.6 / 34.6 | 65.6 | 45.9 | 78.5 | Qwen Research |
| **Qwen 2.5 7B-Inst.** | Dense (7.6B / 7.6B) | 128K | 152K | Yok | 74.2 / 45.0 | 71.3 | 54.0 | 84.8 | **Apache 2.0** |
| **Qwen 3 0.6B** | Dense (0.6B / 0.6B) | 32K | 152K | Var (Hibrit) | 52.8 / 24.7 | 50.2 | 34.3 | ~74.0 | **Apache 2.0** |
| **Qwen 3 1.7B** | Dense (1.7B / 1.7B) | 32K | 152K | Var (Hibrit) | 62.6 / 36.8 | 63.3 | 45.6 | ~83.5 | **Apache 2.0** |
| **Qwen 3 4B** | Dense (4.0B / 4.0B) | 128K | 152K | Var (Hibrit) | 73.0 / **50.6** | **71.4** | **56.3** | ~89.2 | **Apache 2.0** |
| **Qwen 3 8B** | Dense (8.2B / 8.2B) | 128K | 152K | Var (Hibrit) | **76.9** / **56.7** | **75.7** | **59.4** | ~91.5 | **Apache 2.0** |

> **\*Mimari Not (Gemma 4 E2B & E4B — Per-Layer Embeddings / PLE):** Gemma 4 E2B ve E4B modelleri, Gemma 3n mimarisindeki katman-bazlı gömme (Per-Layer Embeddings) yapısını kullanır. Toplam parametre sayıları sırasıyla 5.0B ve 8.0B olmakla birlikte, ileri besleme sırasında aktifleşen **etkin (effective) parametre sayıları 2.3B ve 4.5B** düzeyindedir. Ayrıca `p-RoPE` ($p=0.25$) ve anahtarların değer olarak yeniden kullanımı (KV sharing) sayesinde küresel KV önbellek boyutunu **%37,5 oranında** küçültmüştür (`Gemma Team, 2026`).

---

## 3. Türkçe Performansı ve RAG Uygunluk Analizi

### 3.1. Tokenizer Verimliliği ve Türkçe Morfoloji
* **Gemma Ailesi (256K – 262K SentencePiece):** Çok geniş kelime dağarcığı (262.144 token) sayesinde Türkçe kök ve ek kombinasyonlarını az sayıda alt-kelimeye (subword) böler. Bu durum aynı karakter uzunluğundaki bir YTÜ yönetmelik maddesinin daha az token tüketmesini ve çıkarım hızının (kelime/saniye) artmasını sağlar.
* **Qwen Ailesi (151.669 BBPE):** Qwen 3, 36 trilyon token ve **119 dil** (Türkçe dahil) üzerinde ön-eğitim görmüştür. Özellikle `INCLUDE` (yerel dillerdeki akademik/idari çoktan seçmeli sınavlar) kıstasında `Qwen 3 4B` (%56,29) ve `Qwen 3 8B` (%59,40) modelleri, kendilerinden daha büyük önceki nesil modelleri geride bırakmaktadır.

### 3.2. Talimat Takibi, Atıf Sadakati ve Halüsinasyon Direnci
* **Gemma 4 E4B-IT ve E2B-IT:** Resmi raporda eğitim verisine *"in-context attribution, hedging, and refusals to minimize hallucinations"* (bağlam içi kaynak atfı ve cevap bulunamadığında reddetme) alt kümelerinin doğrudan dahil edildiği belirtilmiştir. `IFEval` kıstasında **E2B (%94,6)** ve **E4B (%96,7)** skorları, `Gemma 3 27B` (%90,4) modelini dahi geçmektedir. Ayrıca 128K `LOFT Text Retrieval` testinde `Gemma 4 E4B` %58,5 Recall@k elde ederken `Gemma 3 27B` %8,6'da kalmıştır. Bu özellik, RAG sistemimizde 5 chunk içinden doğru maddeyi seçip formatlı kaynak gösterme (`FG-4`) ve cevapsız sorularda `"bulunamadı"` deme (`FG-5`) gereksinimleriyle birebir örtüşmektedir.
* **Qwen 3 (1.7B / 4B / 8B):** Küçük modeller (`0.6B–8B`), büyük `Qwen3-32B` ve `235B-A22B` modellerinden **Güçlüden Zayıfa Damıtma (Strong-to-Weak Distillation)** ile eğitilmiştir. Yerleşik **Thinking Mode Fusion** özelliği sayesinde istemde `/no_think` kullanıldığında düşük gecikmeli doğrudan yanıt üretmekte, `/think` veya düşünme bütçesi (thinking budget) açıldığında ise karmaşık mevzuat kurallarını (ör. *lisans vs. lisansüstü azami süre veya bağıl değerlendirme koşulları*) adım adım muhakeme ederek çözebilmektedir.
* **Yerli Literatür Bulgularıyla Uyum:** Atagün vd. (2025) ve Çetin (2025) çalışmalarında Türkçe yükseköğretim ve NLU görevlerinde Qwen ve Gemma modellerinin bağlama sadakat açısından LLaMA türevlerine kıyasla daha kararlı olduğu; Bilgin ve Bozdemir (2026) çalışmasında ise ince ayar (RAFT/QLoRA) ile çeldirici chunk'ların elenme başarısının belirgin biçimde arttığı gösterilmiştir.

---

## 4. VRAM İhtiyacı ve Kuantizasyon (Quantization) Analizi

RAG boru hattımızda yerel çalışmada dil modelinin yanı sıra **`BAAI/bge-m3` (~1.1 GB FP16)** ve **`BAAI/bge-reranker-v2-m3` (~1.1 GB FP16)** modelleri de kullanılmaktadır.
* Eğer embedding ve reranker GPU'da tutulursa dil modeline **6 GB VRAM'li RTX 4050** üzerinde yalnızca **~3.5 – 3.8 GB** güvenli alan kalır.
* Embedding/reranker CPU'da çalıştırıldığında veya sorgu anında bellekte yalnızca LLM tutulduğunda ise LLM için **~5.0 – 5.3 GB** VRAM kullanılabilir.

Aşağıdaki tabloda her modelin **BF16/FP16**, **4-Bit Çıkarım (ağırlık + 4K bağlam KV önbelleği)** ve **QLoRA İnce Ayar (4-bit NF4, `r=16`, `batch_size=1`, `grad_accum=4`, `seq_len=2048`, gradient checkpointing açık)** durumlarındaki VRAM gereksinimleri ve hazır kuantize sürüm kaynakları verilmiştir.

| Model | BF16 / FP16 Ağırlık | 4-Bit Ağırlık (Q4_K_M / QAT) | 4-Bit Çıkarım Toplam VRAM (4K Bağlam + KV) | QLoRA SFT VRAM İhtiyacı (seq=2048) | Hazır Quantize Sürüm Varlığı (Hugging Face / Ollama / GGUF) |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Gemma 2 2B-IT** | ~5.2 GB | ~1.6 GB | **~2.2 GB** | ~5.0 GB | **Tam:** HF (`unsloth/gemma-2-2b-it-bnb-4bit`), GGUF (`bartowski`), Ollama (`gemma2:2b`) |
| **Gemma 2 9B-IT** | ~18.4 GB | ~5.6 GB | **~6.6 GB** | ~12.5 GB | **Tam:** HF (`unsloth/gemma-2-9b-it-bnb-4bit`), GGUF, AWQ, Ollama (`gemma2:9b`) |
| **Gemma 3 1B-IT** | ~2.0 GB | ~0.8 GB | **~1.2 GB** | ~3.2 GB | **Tam:** Resmi Google QAT (`gemma-3-1b-it-qat-q4_0-gguf`), Unsloth 4-bit, Ollama (`gemma3:1b`) |
| **Gemma 3 4B-IT** | ~8.0 GB | ~2.6 GB | **~3.3 GB** | ~7.5 GB | **Tam:** Resmi Google QAT (`gemma-3-4b-it-qat-q4_0-gguf`), Unsloth 4-bit, Ollama (`gemma3:4b`) |
| **Gemma 4 E2B-IT** | 4.6 GB* | **0.8 – 1.5 GB** | **~1.6 – 2.1 GB** | ~5.5 GB | **Tam:** Resmi Google QAT (`Q4_0` ve Mobile QAT), GGUF (`llama.cpp`), Unsloth BNB-4bit |
| **Gemma 4 E4B-IT** | 9.0 GB* | **2.3 – 3.0 GB** | **~2.9 – 3.6 GB** | ~8.5 GB | **Tam:** Resmi Google QAT (`Q4_0`: 2.3 GB + 0.14 GB KV@32k), GGUF (`llama.cpp`), Unsloth |
| **Qwen 2.5 1.5B-Inst.** | ~3.1 GB | ~1.0 GB | **~1.5 GB** | ~3.8 GB | **Tam:** Resmi Qwen (`-GGUF`, `-AWQ`, `-GPTQ-Int4`), Unsloth, Ollama (`qwen2.5:1.5b`) |
| **Qwen 2.5 3B-Inst.** | ~6.2 GB | ~1.9 GB | **~2.5 GB** | ~5.8 GB | **Tam:** Resmi Qwen (`-GGUF`, `-AWQ`, `-GPTQ-Int4`), Unsloth, Ollama (`qwen2.5:3b`) |
| **Qwen 2.5 7B-Inst.** | ~15.2 GB | ~4.7 GB | **~5.6 GB** | ~10.5 GB | **Tam:** Resmi Qwen (`-GGUF`, `-AWQ`, `-GPTQ-Int4`), Unsloth, Ollama (`qwen2.5:7b`) |
| **Qwen 3 0.6B** | ~1.2 GB | ~0.5 GB | **~0.9 GB** | ~2.8 GB | **Tam:** Resmi Qwen (`Qwen3-0.6B-GGUF`, `-AWQ`, `-FP8`), Unsloth, Ollama (`qwen3:0.6b`) |
| **Qwen 3 1.7B** | ~3.4 GB | ~1.1 GB | **~1.7 GB** | ~4.2 GB | **Tam:** Resmi Qwen (`Qwen3-1.7B-GGUF`, `-AWQ`, `-FP8`), Unsloth, Ollama (`qwen3:1.7b`) |
| **Qwen 3 4B** | ~8.0 GB | ~2.5 GB | **~3.2 GB** | ~7.2 GB | **Tam:** Resmi Qwen (`Qwen3-4B-GGUF`, `-AWQ`, `-FP8`), Unsloth, Ollama (`qwen3:4b`) |
| **Qwen 3 8B** | ~16.4 GB | ~5.0 GB | **~6.0 GB** | ~11.5 GB | **Tam:** Resmi Qwen (`Qwen3-8B-GGUF`, `-AWQ`, `-FP8`), Unsloth, Ollama (`qwen3:8b`) |

> **\*Gemma 4 Resmi Bellek Tablosu Notu (`Gemma Team, 2026 - Table 3`):** Yalnızca metin (text-only) modunda `Gemma 4 E2B` BF16 ağırlığı 4.6 GB, QAT kuantize ağırlığı 0.8 GB ve 32K bağlamda int8 KV önbelleği yalnızca `+0.05 GB` yer kaplamaktadır. `Gemma 4 E4B` ise BF16'da 9.0 GB, QAT `Q4_0` kuantize sürümde **2.3 GB** ağırlık ve 32K bağlamda yalnızca **`+0.14 GB` KV önbelleği** tüketmektedir. Ayrıca Gemma 4, QAT sırasında her bloğa skaler ölçek (scalar scale) ekleyerek önceki Gemma sürümlerinde Tesla T4 gibi `fp16` donanımlarda görülen aktivasyon taşması (overflow/NaN) sorununu gidermiştir.

---

## 5. Proje Donanım Ortamlarıyla Uyum Matrisi (PC / Kaggle / Colab)

Projede kullanılan üç donanım ortamının özellikleri ve her modelin bu ortamlardaki çalışma durumu aşağıda eşleştirilmiştir:

1. **Kişisel Bilgisayar (PC):** AMD Ryzen 7 7840HS (8C/16T), 16 GB DDR5 RAM, **NVIDIA GeForce RTX 4050 Laptop GPU (6 GB VRAM, Ada Lovelace — `bf16` ve `fp16` tam destekli)**.
2. **Google Colab (Ücretsiz):** **1x NVIDIA Tesla T4 (16 GB VRAM, Turing — `fp16` destekli, doğal `bf16` donanım desteği yok)**, ~12.7 GB Sistem RAM.
3. **Kaggle Notebooks (Ücretsiz):** **2x NVIDIA Tesla T4 (Toplam 32 GB VRAM)** veya **1x Tesla P100 (16 GB VRAM)**, 29 GB Sistem RAM, haftalık ~30 saat GPU kotası.

| Model | PC (RTX 4050 — 6 GB VRAM) Yerel Çıkarım (Inference) | PC (RTX 4050 — 6 GB VRAM) QLoRA SFT | Google Colab (1x T4 — 16 GB) Çıkarım & QLoRA SFT | Kaggle (2x T4 — 32 GB) Çıkarım & QLoRA SFT |
| :--- | :--- | :--- | :--- | :--- |
| **Qwen 3 0.6B / 1.7B**<br>**Qwen 2.5 1.5B**<br>**Gemma 3 1B** | **Mükemmel (Tam GPU):** `bge-m3` + `reranker` GPU'da açıkken bile 4-bit/BF16 olarak 6 GB VRAM içinde çok hızlı (>50 tok/sn) çalışır. | **Uygun:** `batch_size=1`, `seq_len=1024-2048` ile yerel QLoRA eğitimi yapılabilir. | **Mükemmel:** Hem tam 16-bit çıkarım hem yüksek batch'li QLoRA eğitimi çok hızlı çalışır. | **Mükemmel:** Tek kartta dahi saniyeler içinde toplu değerlendirme ve SFT yapılır. |
| **Gemma 4 E2B-IT (2.3B)**<br>**Gemma 2 2B-IT**<br>**Qwen 2.5 3B-Inst.** | **Mükemmel (Tam GPU):** 4-bit (`Q4_K_M` / `QAT`) ile ~2.0–2.5 GB VRAM kullanır; `bge-m3` + `reranker` ile aynı anda 6 GB VRAM'e rahatça sığar (~35–45 tok/sn). | **Sınırda / Uygun:** Unsloth ile `seq_len=1024` altında yerel QLoRA yapılabilir; ancak bulut tercih edilmelidir. | **Mükemmel:** 16 GB T4 üzerinde QLoRA SFT (~5.5 GB VRAM) sorunsuz çalışır. | **Mükemmel:** Çoklu deney ve hiperparametre taraması için ideal. |
| **Qwen 3 4B**<br>**Gemma 4 E4B-IT (4.5B)**<br>**Gemma 3 4B-IT** | **Çok İyi (Tam GPU - Birincil Hedef):** 4-bit kuantize (`~2.8–3.5 GB`) olarak 6 GB VRAM'e tamamen sığar. Embedding/reranker CPU'da veya paylaşımlı tutulduğunda darboğaz olmadan ~25–35 tok/sn hız verir. | **Uygun Değil (VRAM Sınırı):** 6 GB VRAM'de QLoRA aktivasyonları taşma yapar; eğitim Colab/Kaggle'da yapılmalıdır. | **Çok İyi:** 16 GB T4 üzerinde 4-bit QLoRA SFT (~7.5–8.5 GB VRAM) rahatlıkla tamamlanır. | **Mükemmel:** 2x T4 üzerinde hem QLoRA eğitimi hem de 150 soruluk RAGAS değerlendirmesi hızlıca koşulur. |
| **Qwen 2.5 7B-Inst.**<br>**Qwen 3 8B** | **Sınırda (Kısmi Offload Gerekebilir):** 4-bit ağırlık (~4.8–5.0 GB) + KV önbelleği 6 GB sınırına dayanır. Ollama/GGUF ile 28–32 katman GPU'ya, kalan birkaç katman sistem RAM'ine (DDR5) verilerek ~12–18 tok/sn hızda çalıştırılabilir. | **Uygun Değil:** 6 GB VRAM yetersizdir. | **Uygun (Unsloth ile):** Tek T4 (16 GB) üzerinde Unsloth 4-bit QLoRA (~10.5–11.5 GB VRAM) ile `batch_size=1-2` eğitilebilir. | **Çok İyi:** 2x T4 (32 GB) ile `device_map="auto"` kullanılarak hem QLoRA hem BF16/FP16 karşılaştırma rahatça yapılır. |
| **Gemma 2 9B-IT** | **Sınırda (Kısmi CPU Offload):** 4-bit GGUF (~5.6 GB) 6 GB VRAM'i doldurur; 4–8 katmanın RAM'e offload edilmesi gerekir (~10–14 tok/sn). | **Uygun Değil:** 6 GB VRAM yetersizdir. | **Sınırda (Dikkat):** T4 üzerinde (~12.5 GB VRAM) Unsloth zorunludur ve `fp16` taşmasına karşı dikkatli olunmalıdır. | **Çok İyi:** 2x T4 (32 GB) ortamında bellek darboğazı olmadan eğitilir ve test edilir. |

---

## 6. Lisans ve Kullanım Koşulları Değerlendirmesi

1. **Apache 2.0 Lisansı (`Qwen 3 0.6B / 1.7B / 4B / 8B`, `Qwen 2.5 1.5B / 7B`):**
   * **Avantajı:** Tamamen açık, ticari ve kurumsal kullanıma, değiştirilmeye ve ince ayarlı ağırlıkların (LoRA adaptörleri veya birleştirilmiş modellerin) Hugging Face/GitHub üzerinden paylaşılmasına hiçbir kısıtlama olmaksızın izin verir.
   * **Not:** `Qwen 2.5 3B` modeli istisnai olarak *Qwen Research License* altındadır; ancak daha yeni ve üstün olan **`Qwen 3 4B` ve `Qwen 3 1.7B` modelleri Apache 2.0** lisanslıdır.
2. **Gemma Terms of Use (`Gemma 2`, `Gemma 3`, `Gemma 4`):**
   * **Avantajı:** Akademik araştırma, üniversite içi dağıtım, ince ayar (fine-tuning) ve türev model yayınlama için ücretsiz ve açıktır.
   * **Dikkat Edilecek Husus:** Hugging Face üzerinden ilk indirmede kullanıcı sözleşmesinin onaylanması (gated repo token) gerekir ve türev modeller dağıtılırken *"Gemma is provided under and subject to the Gemma Terms of Use"* ibaresinin korunması zorunludur.

---

## 7. Proje İçin Nihai Model Seçim Stratejisi ve Öneriler

Araştırma bulguları ve donanım kısıtlarımız doğrultusunda projede uygulanacak kademeli model stratejisi şu şekilde belirlenmiştir:

1. **Ana Yerel Üretim Modelleri (4B Sınıfı — Kalite / Donanım Optimumu):**
   * **`Qwen/Qwen3-4B` (4-bit AWQ / GGUF / BNB-4bit):** Apache 2.0 lisansı, 119 dilde 36T token ön eğitimi, `/no_think` ve `/think` hibrit modu, %71,4 MMMLU ve %56,3 INCLUDE başarımı ile ~3.2 GB VRAM'de RTX 4050 üzerinde tam GPU hızında çalışan **birincil Qwen adayımızdır**.
   * **`google/gemma-4-e4b-it` (QAT Q4_0 / BNB-4bit):** Etkin 4.5B parametresiyle `Gemma 3 27B` modelini geride bırakan (%69,4 MMLU-Pro, %76,6 MMMLU, %96,7 IFEval), yerleşik bağlam içi atıf (in-context attribution) eğitimi ve 32K bağlamda yalnızca `2.3 GB + 0.14 GB KV` bellek ayak izine sahip **birincil Gemma adayımızdır**.
2. **Hafif / Hızlı Baz Modeller (1.7B–2.3B Sınıfı — Düşük Gecikme Kıyaslaması):**
   * **`Qwen/Qwen3-1.7B`** ve **`google/gemma-4-e2b-it` (2.3B etkin):** RTX 4050 (6 GB VRAM) üzerinde embedding ve reranker GPU'da aktifken dahi toplam <4 GB VRAM altında saniyede >40 token üretebilen, yerel uç-cihaz (edge) karşılaştırma adaylarıdır.
3. **Üst Sınır (Upper-Bound) Bulut Kıyas Modelleri (7B–9B Sınıfı):**
   * **`Qwen/Qwen3-8B`** ve **`google/gemma-2-9b-it` (veya `Qwen2.5-7B-Instruct`):** Kaggle (2x T4 32 GB) ve Colab (T4 16 GB) üzerinde 4B sınıfı modellerin QLoRA ince ayarı sonrasında 8B–9B modellerin sıfır-atış (zero-shot) başarımına ne ölçüde yaklaştığını kanıtlamak amacıyla üst-sınır referans modelleri olarak kullanılacaktır.
