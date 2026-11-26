# Ara_Proje

**Yıldız Teknik Üniversitesi Bilgisayar Mühendisliği Bölümü**  
**BLM3010 Bilgisayar Projesi (2024–2025 Güz)**

* **Proje Başlığı:** RAG ve Dil Modeli Destekli Öğrenci İşleri Chatbot Uygulaması
* **Danışman:** Öğr. Gör. Dr. Ahmet ELBİR
* **Geliştiriciler:**
  * Berat YAVUZ (23011097)
  * Muhammet Sezai İNCE (23011013)

---

Chatbot, öğrencilerin ders kaydı, sınav, staj, proje, mezuniyet, yatay geçiş, Erasmus gibi konulardaki sorularını üniversitenin resmî dokümanlarına dayanarak ve kaynak göstererek yanıtlar.

### Planlanan Mimari

```
belgeler.jsonl -> chunking -> embedding -> vektör arama -> reranker -> dil modeli -> yanıt + kaynaklar
                                                                          ^
                                         linkler.json (bilgi tabanında olmayan belge/form/sayfa bağlantıları)
```

## Dizin Yapısı

```
Ara_Proje/
├── dokumanlar/
│   ├── literatur/             # 26 makalelik doğrulanmış literatür taraması (Excel, CSV, README)
│   ├── mimari/                # 3 katmanlı RAG sistem mimarisi ve geri dönüş diyagramları
│   ├── modeller/              # Gemma 3/4 ve Qwen 3 (1B–9B) dil modeli araştırma tablosu
│   └── calisma_notlari.md     # Parçalama, embedding, reranker ve dil modeli teknik çalışma notları
├── notebooks/                 # Deney ve karşılaştırma defterleri (chunking, retrieval, Colab LLM)
├── rapor/                     # Overleaf uyumlu LaTeX ara rapor kaynak dosyaları (RDTemplate.tex, kaynaklar.bib)
├── veriseti/                  # Ham belgeler, işlenmiş veri seti, değerlendirme seti, SFT seti ve link ağacı
│   ├── islenmis/
│   │   ├── belgeler.jsonl     # 279 resmi belgeden oluşan ana bilgi tabanı
│   │   ├── chunks.jsonl       # Belge türüne duyarlı parçalanmış 2.678 bilgi parçası (chunk)
│   │   └── embeddings/        # 5 embedding modeli için önceden hesaplanmış vektör matrisleri (.npy)
│   ├── degerlendirme/
│   │   ├── test_seti_1_parti.jsonl # 105 soruluk 1. parti test soru seti (TS-001..TS-105)
│   │   ├── test_seti_2_parti.jsonl # 62 soruluk 2. parti test soru seti (TS-106..TS-167)
│   │   └── test_seti.jsonl         # 167 soruluk birleştirilmiş tam altın standart değerlendirme seti
│   ├── sft/
│   │   └── sft_taslak.jsonl   # Sıfır veri sızıntılı 70 SSS sorusundan üretilmiş 187 örneklik SFT veri seti
│   ├── linkler.json           # 2000+ düğümlü web bağlantı ağacı
│   └── kaynaklar.json         # Belge URL ve meta verileri
├── scripts/                   # Veri kazıma, dönüştürme, parçalama, embedding, retrieval ve yanıt üretim betikleri
├── requirements.txt           # Python kütüphane bağımlılıkları
└── README.md
```

## Durum

- [x] Veri toplama ve dönüştürme (`veriseti/` - 279 resmi belge, 126 SSS)
- [x] Akademik literatür taraması ve kurumsal fizibilite analizi (26 makale, Ara Rapor Bölüm 1 & 2)
- [x] Chunking ve embedding modeli karşılaştırması (`veriseti/islenmis/chunks.jsonl` - 2.678 chunk; `bge-m3`, `e5-instruct`, `gemma2`, `qwen3-0.6b`, `cosmos-tr`)
- [x] Test soru seti oluşturma — 1. Parti (`veriseti/degerlendirme/test_seti_1_parti.jsonl` - 80 standart soru + 10 lisans/lisansüstü farklı soru + 15 kapsam dışı/link soru = 105 soru)
- [x] Test soru seti — 2. Parti (`veriseti/degerlendirme/test_seti_2_parti.jsonl` - 62 yeni soru; toplam **167 soruluk** `test_seti.jsonl`: 118 kaynaklı, 15 lisans/lisansüstü ayrımlı, 23 bulunamadı, 11 link yönlendirme)
- [x] Retrieval + reranker (`bge-m3 + BM25 (RRF)` + `bge-reranker-v2-m3`, karar eşiği $\tau = 0.83$)
- [x] Dil modeli araştırma tablosu (`dokumanlar/modeller/dil_modeli_arastirma_tablosu.md` - Gemma 3/4 ve Qwen 3 1B–9B ailesi)
- [x] İnce ayar (SFT) veri seti taslağı (`veriseti/sft/sft_taslak.jsonl` - test setinde kullanılmayan 70 SSS sorusundan çoğaltılmış 187 `(bağlam, soru, cevap)` ve `messages` örneği)
- [x] Ara Rapor-2 Sistem Tasarımı yazımı (`rapor/RDTemplate.tex` - Bölüm 3.1 Sistemin Genel Görünümü ve Önerilen Metot, Bölüm 3.2 Materyal ve Veri Kümesi)
- [ ] Dil modeli seçimi ve QLoRA adaptasyonu (Gemma 3/4, Qwen 3)
- [ ] Backend servisi ve sohbet arayüzü
- [ ] Uçtan uca değerlendirme (RAGAS metrikleri ve insan değerlendirmesi)

## Literatür Taraması ve Ara Rapor

Proje kapsamında danışman hocamızın gereksinimlerine uygun olarak 6 ana tema altında **26 hakemli akademik makale** incelenmiş ve doğrulanmıştır:
1. **RAG Mimarisi ve Evrimi** (Lewis vd., Gao vd., Arslan vd., Jiang vd.)
2. **Yükseköğretim Chatbotları** (Topallı / EkoBot, Neupane vd. / BARK-PLUG, Budak ve Aslan / UniROBO, Özer vd., Swacha, Németh vd.)
3. **Yoğun Bilgi Erişimi ve Türkçe Temsil Modelleri** (Karpukhin vd. / DPR, Baysan vd. / TR-MTEB, Ezerceli vd. / TurkColBERT, Chen vd. / BGE-M3)
4. **Yeniden Sıralama (Reranking) Stratejileri** (Al-Ammar vd., Wang vd., Atagün vd., Çetin)
5. **Açık Kaynaklı Dil Modelleri ve PEFT/QLoRA** (Gemma 4, Qwen 3, Hu vd. / LoRA, Dettmers vd. / QLoRA, Bilgin ve Bozdemir)
6. **RAG Değerlendirme ve Sadakat Metrikleri** (Es vd. / RAGAS, Yu vd., Liu vd. / Lost in the Middle)

Detaylı 9 sütunlu özet tablosuna [`dokumanlar/literatur/Literatür özet.xlsx`](dokumanlar/literatur/Literatür%20özet.xlsx), tam metin PDF dosyalarına [`dokumanlar/literatur/Kaynaklar/`](dokumanlar/literatur/Kaynaklar/) ve detaylı açıklamaya [`dokumanlar/literatur/README.md`](dokumanlar/literatur/README.md) üzerinden erişilebilir.  
Overleaf üzerinde hazırlanan ara rapor kaynak dosyaları ise [`rapor/`](rapor/) dizininde yer almaktadır.

## Veri seti

### Kaynaklar

| Klasör | Site | İçerik | Belge |
|---|---|---|---|
| `ogi.yildiz.edu.tr` | Öğrenci İşleri Daire Başkanlığı | yönetmelik, yönergeler, esaslar, af esasları, iş akışları, akademik takvim, bilgilendirmeler | 70 |
| `fbe.yildiz.edu.tr` | Fen Bilimleri Enstitüsü | lisansüstü yönetmelik ve esaslar, başvuru, mezuniyet, tez kuralları, kılavuzlar, akademik takvim | 61 |
| `elk.yildiz.edu.tr` | Elektrik-Elektronik Fakültesi | iletişim, YTÜ Öğrenci Rehberi | 2 |
| `ce.yildiz.edu.tr` | Bilgisayar Mühendisliği | ara/bitirme projesi, staj belgeleri, ders programları, çok disiplinli tasarım projesi | 24 |
| `erasmus.yildiz.edu.tr` | Erasmus+ Program Birimi | KA131/KA171 öğrenim ve staj hareketliliği süreçleri, hibe, formlar, el kitapları | 122 |

Toplam **279 belge**. Ham dosyalar (pdf, docx, html, xlsx) site klasörlerinde, işlenmiş hâlleri `veriseti/islenmis/` altındadır.

### Çıktı dosyaları

| Dosya | Açıklama |
|---|---|
| `veriseti/islenmis/belgeler.jsonl` | Bilgi tabanı; her satır bir belge (279 belge). Parçalama hattına giden veri buradan üretilir. |
| `veriseti/islenmis/chunks.jsonl` | Belge türüne duyarlı parçalanmış 2.678 bilgi parçası (`bolum`: 1.073, `madde`: 947, `tablo_satiri`: 475, `tam_belge`: 126, `soru_cevap`: 44, `kucuk_tablo`: 13). |
| `veriseti/degerlendirme/test_seti.jsonl` | Altın standart değerlendirme test soru seti (**167 soru**: 1. parti `test_seti_1_parti.jsonl` 105 soru + 2. parti `test_seti_2_parti.jsonl` 62 soru; 118 kaynaklı yanıt, 15 lisans/lisansüstü ayrımlı yanıt, 23 bulunamadı, 11 link yönlendirme). Her soru için birebir `kanit` metni, `madde`, `soru_bicimi` ve `beklenen_link` alanlarını içerir. |
| `veriseti/sft/sft_taslak.jsonl` | İnce ayar (SFT) veri seti taslağı (**187 örnek**): test setine alınmayan 70 SSS sorusundan çoğaltılmış 141 kaynaklı yanıt, 34 çekimser kalma (`bulunamadi`) ve 12 link yönlendirme örneği; üst-5 hibrit arama bağlamı ve `scripts/prompt.py` uyumlu `messages` içerir. |
| `veriseti/linkler.json` | Sitelerin link ağacı (~2000 düğüm): site > menü > sayfa > dosya/dış bağlantı/e-posta. Chatbot cevabı bilgi tabanında bulamadığında ya da bir belgenin nereden alınacağı sorulduğunda bağlantı önermek için. |
| `veriseti/kaynaklar.json` | Her ham dosyanın kaynak URL'si, bulunduğu sayfa ve başlığı. |
| `veriseti/*/sikca sorulan sorular/sss.jsonl` | Sıkça sorulan sorular (ogi 73, elk 12, ce 41). Bilgi tabanına **dahil edilmez**; SFT ve test seti için ayrı tutulur. |
| `dokumanlar/modeller/dil_modeli_arastirma_tablosu.md` | Gemma 3/4 ve Qwen 3 (1B–9B) modellerinin Türkçe/çok dilli kıyaslama skorları, FP16/INT8/NF4 VRAM gereksinimleri, lisansları, kuantize sürümleri ve RTX 4050 (6 GB) / Colab T4 (16 GB) / Kaggle 2xT4 (32 GB) donanım uyumluluk analizi. |

`belgeler.jsonl` alanları:

| Alan | Açıklama |
|---|---|
| `id`, `baslik`, `belge_kodu` | ör. `YÖ-075`, `DD-125`, `İA-134` |
| `kategori` | `yonetmelik`, `yonerge`, `lisansustu_mevzuat`, `staj`, `erasmus_sayfa` ... |
| `birim` | `ogi`, `fbe`, `elk`, `ce`, `erasmus`; lisans ve lisansüstü kurallarını ayırt etmek için |
| `kaynak_url`, `sayfa_url`, `yayin_tarihi`, `revizyon_tarihi` | kaynak gösterimi |
| `metin` | belgenin tamamı, markdown. Madde/fıkra numaraları korunur, tablolar markdown tablo, köprüler `metin (url)` olarak yerindedir. |
| `tablolar` | veri tablolarının yapısal hâli `{baslik, sutunlar, satirlar}`; chunking'de satır bazlı embedding metni üretmek için |
| `baglantilar` | belgedeki köprüler `{metin, url}` |

### Bilgi tabanına alınmayanlar

- Yürürlükten kaldırılmış belgeler (ogi kaldırılan yönergeler, fbe `/mevzuat/arsiv`), eski sürümler (el kitapları, sunumlar, takvimler)
- Kişisel veri içerenler: Erasmus sınav sonuçları, hibe/yerleştirme listeleri, akran danışmanı listesi
- Doldurulacak şablonlar (Word/LaTeX tez şablonları), EYK kararları, jüri listeleri, personele yönelik süreçler
- Çok büyük ya da güvenilir ayrıştırılamayan tablolar: fbe tüm anabilim dalları müfredatı, YÖK program eşdeğerlikleri (bağlantıları `linkler.json`'da)
- Partner üniversite fact sheet'leri ve bölüm anlaşma dosyaları (bağlantıları `linkler.json`'da)
- kalite.yildiz.edu.tr belgeleri (form bağlantıları `linkler.json`'da)

## Veri setini yeniden oluşturma

Gereksinimler: Python 3, Windows + Microsoft Office (`.doc`/`.xls` dönüşümü ve Word otomatik numaralandırmasının metne gömülmesi için).

```
pip install -r requirements.txt

python scripts/scrape_sss.py       # ogi SSS -> sss.{txt,jsonl}
python scripts/scrape_site.py      # ogi bilgilendirmeler, iş akışları, akademik takvim, iletişim + kaynaklar.json
python scripts/scrape_fbe_elk.py   # fbe ve elk sayfaları, ekleri, elk SSS
python scripts/scrape_erasmus.py   # erasmus öğrenci hareketliliği sayfaları ve ekleri
python scripts/scrape_ce.py        # ce: elle indirilen belgeleri kaydeder, proje sitesi (Google Sites), ce SSS
python scripts/prepare_office.py   # .doc/.xls/.htm -> .docx/.xlsx (build/office/)
python scripts/convert.py          # hepsi -> veriseti/islenmis/belgeler.jsonl
python scripts/build_link_tree.py  # link ağacı -> veriseti/linkler.json
```

Elle yapılan adımlar:

- **ogi mevzuat**: `veriseti/ogi.yildiz.edu.tr/mevzuat/` altındaki belgeler https://ogi.yildiz.edu.tr/mevzuat adresinden elle indirildi.
- **ce.yildiz.edu.tr**: site içeriğini tarayıcıda bir API'den yüklediği için otomatik çekilemiyor. Belgeler
  `veriseti/ce.yildiz.edu.tr/<klasör>/` altına elle indirilir; klasörlerin kaynak sayfaları `scripts/scrape_ce.py`
  içindeki `SOURCES` sözlüğündedir. SSS sayfası tarayıcıdan "Web sayfası, tamamı" olarak `veriseti/ce.yildiz.edu.tr/sss/` altına kaydedilir.
