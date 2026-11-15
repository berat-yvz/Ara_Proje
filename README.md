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
│   └── modeller/              # Gemma 3/4 ve Qwen 3 (1B–9B) dil modeli araştırma tablosu
├── rapor/                     # Overleaf uyumlu LaTeX ara rapor kaynak dosyaları (RDTemplate.tex, kaynaklar.bib)
├── veriseti/                  # Ham belgeler, işlenmiş veri seti, değerlendirme seti ve link ağacı
│   ├── islenmis/
│   │   └── belgeler.jsonl     # 279 resmi belgeden oluşan ana bilgi tabanı
│   ├── degerlendirme/
│   │   └── test_seti_1_parti.jsonl # 105 soruluk etiketli 1. parti test soru seti (80 kaynaklı + 10 karşılaştırma + 15 kapsam dışı)
│   ├── linkler.json           # 2000+ düğümlü web bağlantı ağacı
│   └── kaynaklar.json         # Belge URL ve meta verileri
├── scripts/                   # Veri kazıma, dönüştürme ve link ağacı betikleri
├── requirements.txt           # Python kütüphane bağımlılıkları
└── README.md
```

## Durum

- [x] Veri toplama ve dönüştürme (`veriseti/` - 279 resmi belge, 126 SSS)
- [x] Akademik literatür taraması ve kurumsal fizibilite analizi (26 makale, Ara Rapor Bölüm 1 & 2)
- [ ] Chunking ve embedding modeli karşılaştırması (BGE-M3, TR-MTEB / TurkColBERT, Türkçe MiniLM)
- [x] Test soru seti oluşturma — 1. Parti (`veriseti/degerlendirme/test_seti_1_parti.jsonl` - 80 standart soru + 10 lisans/lisansüstü farklı soru + 15 kapsam dışı soru = 105 soru)
- [ ] Test soru seti — 2. Parti (Staj, Erasmus ve FBE odaklı +50 soru ile ~155 soruya tamamlama)
- [ ] Retrieval + reranker (bge-reranker-v2-m3)
- [x] Dil modeli araştırma tablosu (`dokumanlar/modeller/dil_modeli_arastirma_tablosu.md` - Gemma 3/4 ve Qwen 3 1B–9B ailesi)
- [ ] Dil modeli seçimi ve QLoRA adaptasyonu (Gemma 4, Qwen 3)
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
| `veriseti/islenmis/belgeler.jsonl` | Bilgi tabanı; her satır bir belge. Embedding'e giden veri buradan üretilir. |
| `veriseti/degerlendirme/test_seti_1_parti.jsonl` | Etiketli değerlendirme test soru seti (1. parti, 105 soru): 80 belge/SSS kaynaklı soru, 10 lisans/lisansüstü cevabı farklı karşılaştırma sorusu ve 15 bilgi tabanında olmayan kapsam dışı soru; her soru için doğru cevap, kaynak belge ve madde numarası içerir (`test_seti.jsonl` ile eşleniktir). |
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
