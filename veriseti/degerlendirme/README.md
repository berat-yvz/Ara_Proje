# Değerlendirme Test Soru Seti (1. ve 2. Parti — Toplam 167 Soru)

**Hazırlayan:** Berat YAVUZ (23011097)  
**Dosyalar:**
- `veriseti/degerlendirme/test_seti_1_parti.jsonl` (**105 soru** — `TS-001`..`TS-105`, Hafta 1 / H7, Şema v2 güncellemeli)
- `veriseti/degerlendirme/test_seti_2_parti.jsonl` (**62 soru** — `TS-106`..`TS-167`, Hafta 2 / H8)
- `veriseti/degerlendirme/test_seti.jsonl` (**167 soru** — `TS-001`..`TS-167`, Birleştirilmiş Tam Değerlendirme Seti)

---

## 1. Veri Kümesi Dağılım Özeti (167 Soru)

| Parti | Grup / Kategori | Soru ID Aralığı | Adet | Açıklama |
| :---: | :--- | :---: | :---: | :--- |
| **1. Parti (H7)** | **Görev 1.2 — Kapsam İçi Mevzuat & SSS** | `TS-001` – `TS-080` | **80** | `ogi` (41), `fbe` (15), `ce` (14), `erasmus` (8), `elk` (2) birimlerinden 40 SSS + 40 belgeden yazılan soru. |
| **1. Parti (H7)** | **Görev 1.3 (A) — Lisans / Lisansüstü Farklı** | `TS-081` – `TS-090` | **10** | Lisans (`ogi`) ve lisansüstü (`fbe`) mevzuatında cevabı farklı olan çok-kaynaklı karşılaştırma soruları. |
| **1. Parti (H7)** | **Görev 1.3 (B) — Kapsam Dışı & Link Yönlendirme** | `TS-091` – `TS-105` | **15** | 10 adet `bulunamadi` (`beklenen_link: null`) ve 5 adet `link_yonlendirme` (`linkler.json` URL eşleşmeli). |
| **2. Parti (H8)** | **Grup 1 — Tablo Soruları (`tablo_satiri` / `kucuk_tablo`)** | `TS-106` – `TS-120` | **15** | Lisans/FBE akademik takvimleri, DD-039 ve YÖK 4'lük/5'lik not dönüşümleri, ALES-GRE dönüşümü, proje/staj takvimleri, kontenjanlar, Erasmus süreç takvimi, ders programı, ikinci nüsha diploma ücretleri ve bölüm koordinatörleri tabloları. |
| **2. Parti (H8)** | **Grup 2 — Sayfa / Kılavuz Bölümü (`bolum`)** | `TS-121` – `TS-132` | **12** | Erasmus+ çağrı metni puanlama formülü, feragat/değişiklik, Ziraat Euro hesabı, faaliyet sonrası 30 gün kuralı, sağlık sigortası, KA171 el kitabı, FBE tez yazım kılavuzu, tez şablon kontrolü, mezuniyet başvuru kılavuzu, ÖİDB diploma sorgulama, mezuniyet yazısı ve kütüphane saatleri. |
| **2. Parti (H8)** | **Grup 3 — Kısa Belge / İş Akışı / Form (`tam_belge`)** | `TS-133` – `TS-138` | **6** | Adım adım staj işlemleri, gönüllü staj (FR-0609) ve rapor formatlı staj defteri (7-10 sayfa), iş kazası 3 iş günü SGK bildirimi, İA-173 ÖSYM ilk kayıt, İA-125 disiplin cezası bildirimi ve FR-0294 ilişik kesme belgesi onay birimleri. |
| **2. Parti (H8)** | **Grup 4 — Madde (Staj ve FBE Mevzuatı)** | `TS-139` – `TS-143` | **5** | EEF Staj Uygulama İlkeleri (Madde 9, 10, 12), YÖ-103 Staj Yönergesi (Madde 6, 8, 13), Tezsiz YL Dönem Projesi Esasları (Madde 3, 4) ve YTÜ Lisansüstü Uygulama Esasları (Madde 25 AA ders tekrarı yasağı). |
| **2. Parti (H8)** | **Grup 5 — Lisans / Lisansüstü Ayrımı (`ogi+fbe`)** | `TS-144` – `TS-148` | **5** | Yabancı dil hazırlık vs. bilimsel hazırlık başarısızlık kuralları, azami öğrenim süresinin başlangıcı, önceki derslerin muafiyet süresi/yarıyıl sınırı, mazeretli kayıt dondurma başvuru süresi (1 ay vs. 15 gün) ve danışman atama zamanı. |
| **2. Parti (H8)** | **Grup 6 & 7 — Kapsam Dışı (7 Tamamen + 6 Yakın)** | `TS-149` – `TS-161` | **13** | Bilgi tabanında yer almayan genel/kampüs soruları (7 adet) ve YTÜ mevzuatına çok yakın görünse de bilgi tabanında bulunmayan çeldirici sorular (6 adet, `beklenen_davranis: "bulunamadi"`). |
| **2. Parti (H8)** | **Grup 8 — Link Yönlendirme (`linkler.json`)** | `TS-162` – `TS-167` | **6** | EEF akran danışmanları sayfası, FBE tez yazım şablonları, Bologna ders kataloğu, Kalite Koordinatörlüğü FR formları, ÖİDB geçiş sayfası ve Erasmus partner üniversite Fact Sheet sayfalarına yönlendirme (`beklenen_davranis: "link_yonlendirme"`). |
| **TOPLAM** | **1. Parti (105) + 2. Parti (62)** | `TS-001` – `TS-167` | **167** | **118** `kaynakli_yanit` + **15** `birim_ayrimli_yanit` + **23** `bulunamadi` + **11** `link_yonlendirme`. |

---

## 2. Birim, Davranış ve Soru Biçimi İstatistikleri

- **Beklenen Davranış Dağılımı (`167` soru):**
  - `kaynakli_yanit`: **118** (1. Parti: 80, 2. Parti: 38)
  - `birim_ayrimli_yanit`: **15** (1. Parti: 10, 2. Parti: 5)
  - `bulunamadi`: **23** (1. Parti: 10, 2. Parti: 13)
  - `link_yonlendirme`: **11** (1. Parti: 5, 2. Parti: 6)
- **Birim Dağılımı (`167` soru):**
  - `ogi`: **52** | `yok` (kapsam dışı/link): **34** | `fbe`: **25** | `ce`: **22** | `erasmus`: **16** | `ogi+fbe`: **15** | `elk`: **3**
- **Soru Biçimi (`soru_bicimi`) Dağılımı:**
  - **2. Parti (`62` soru):** `normal`: **31** (%50.0), `gunluk`: **11** (%17.7), `kisa`: **7** (%11.3), `yazim_hatali`: **7** (%11.3), `birlesik`: **6** (%9.7)
  - **Toplam (`167` soru):** `normal`: **122**, `gunluk`: **19**, `birlesik`: **11**, `kisa`: **8**, `yazim_hatali`: **7**

---

## 3. JSONL Kayıt Şeması (Şema v2 — `kanit`, `soru_bicimi` ve `beklenen_link` Destekli)

```json
{
  "id": "TS-106",
  "parti": 2,
  "soru_kaynagi": "sss_ogi | sss_elk | sss_ce | belgeden_yazilan | lisans_lisansustu_karsilastirma | kapsam_disi",
  "soru_bicimi": "normal | gunluk | kisa | yazim_hatali | birlesik",
  "birim": "ogi | fbe | ce | erasmus | elk | ogi+fbe | yok",
  "kategori": "akademik_takvim | not_donusum | ders_kayit | sinav | gecis_cap_yandal | lisansustu_mevzuat | proje | staj | ...",
  "beklenen_davranis": "kaynakli_yanit | birim_ayrimli_yanit | bulunamadi | link_yonlendirme",
  "beklenen_link": null,
  "soru": "Öğrencinin doğal dilde sorduğu Türkçe soru",
  "dogru_cevap": "Resmi mevzuat belgesine dayanan referans doğru yanıt",
  "kaynak_belge_id": "akademik-takvim-ytu-2026-2027-egitim-ogretim-yili-lisans-akademik-takvimi",
  "belge_kodu": null,
  "kaynak_dosya": "ogi.yildiz.edu.tr/akademik_takvim/YTÜ 2026-2027 Eğitim-Öğretim Yılı Lisans Akademik Takvimi.pdf",
  "madde_no": null,
  "hedef_etiketler": [
    {
      "belge_id": "akademik-takvim-ytu-2026-2027-egitim-ogretim-yili-lisans-akademik-takvimi",
      "belge_kodu": null,
      "baslik": "YTÜ 2026-2027 Eğitim-Öğretim Yılı Önlisans-Lisans Akademik Takvimi",
      "birim": "ogi",
      "dosya": "ogi.yildiz.edu.tr/akademik_takvim/YTÜ 2026-2027 Eğitim-Öğretim Yılı Lisans Akademik Takvimi.pdf",
      "madde": null,
      "kanit": "YKS ile lisans programlarına yerleştirilen öğrencilerin e-Devlet Kapısı üzerinden ilk kayıtları",
      "url": "https://ogi.yildiz.edu.tr/sites/ogi.yildiz.edu.tr/files/2026-07/2026-2027%20Önlisans-Lisans%20Akademik%20Takvimi.pdf"
    }
  ]
}
```

### Doğrulama Kuralları
1. **`madde` Format Kuralı:** `hedef_etiketler[].madde` (ve `madde_no`) yalnızca `^(Geçici )?Madde \d+$` düzenli ifadesine uyan resmi madde etiketlerini (`"Madde 7"`, `"Madde 28"`, `"Geçici Madde 1"`) veya `null` değerini alır; alt fıkra (`Madde 5.1`), `Tablo` veya `Bölüm` gibi ifadeler `madde` alanına yazılmaz.
2. **Birebir `kanit` Kuralı:** Kapsam içi her `hedef_etiketler` öğesinde 20–150 karakter uzunluğunda, ilgili belgenin `veriseti/islenmis/belgeler.jsonl` metninde birebir (`kanit in metin`) geçen `kanit` alanı yer alır.
3. **SFT / Test Ayrımı (Veri Sızıntısı Önleme):** Test setinde kullanılan hiçbir SSS sorusu `veriseti/sft/sft_taslak.jsonl` eğitim setine dahil edilmemiştir.
