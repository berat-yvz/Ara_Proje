# Değerlendirme Test Soru Seti (1. Parti — 105 Soru)

**Hazırlayan:** Berat YAVUZ (23011097)  
**Dosyalar:** `veriseti/degerlendirme/test_seti_1_parti.jsonl` ve `veriseti/degerlendirme/test_seti.jsonl`  
**Kapsam:** Hafta 1 (H7) — Görev 1.2 (Cevabı bilgi tabanında olan 80 soru: 40 SSS + 40 belgeden yazılan) + Görev 1.3 (Lisans/Lisansüstü cevabı farklı olan 10 karşılaştırmalı soru + Cevabı bilgi tabanında olmayan 15 kapsam dışı soru) = **Toplam 105 Doğrulanmış Soru**.

---

## 1. Veri Kümesi Dağılım Özeti

| Grup | Soru ID Aralığı | Adet | Açıklama |
| :--- | :---: | :---: | :--- |
| **Görev 1.2 — Cevabı Bilgi Tabanında Olan Sorular** | `TS-001` – `TS-080` | **80** | `ogi` (41), `fbe` (15), `ce` (14), `erasmus` (8), `elk` (2) birimlerinden **40 adet SSS kaynaklı** (`sss_ogi`: 25, `sss_ce`: 10, `sss_elk`: 5) ve **40 adet doğrudan resmi mevzuat belgelerinden** (`belgeden_yazilan`) üretilmiş, belge kimliği ve madde numarası doğrulanmış sorular. |
| **Görev 1.3 (A) — Lisans / Lisansüstü Cevabı Farklı Sorular** | `TS-081` – `TS-090` | **10** | İzinli sayılma (kayıt dondurma) süresi, sınav sonucuna itiraz süresi, normal/azami öğrenim süreleri, mezuniyet AGNO/yayın şartı, özel öğrencilik sınırları, dersten başarılı sayılma harf notu (`CC`/`DC` vs `CB`/`BB`), başarısız derslerin AGNO hesabına etkisi, bütünleme/mezuniyet sınavı hakkı, yatay geçiş dönemi/ders saydırma sınırı ve azami süre sonunda ilişik kesme kuralları gibi lisans (`ogi`) ile lisansüstü (`fbe`) mevzuatında farklı kurallara tabi olan çok-kaynaklı sorular. |
| **Görev 1.3 (B) — Cevabı Bilgi Tabanında Olmayan Sorular** | `TS-091` – `TS-105` | **15** | Benzerlik eşiği (threshold) ve `"bulunamadı"` + `linkler.json` yönlendirme dalını (`FG-5`) test etmek amacıyla hazırlanmış; kişisel OBS verileri, yemekhane/yurt/ring/otopark ücretleri ve bilgi tabanı kapsamı dışında bırakılmış büyük tablo/şablonlara ilişkin sorular. |
| **TOPLAM** | `TS-001` – `TS-105` | **105** | 2. Parti (Hafta 2 / H8) çalışmasında Staj, Erasmus ve FBE ağırlıklı ~50 soru daha eklenerek toplam ~155 soruya tamamlanacaktır. |

---

## 2. JSONL Kayıt Şeması (Retrieval ve Üretim Değerlendirme Uyumlu)

`test_seti_1_parti.jsonl` içindeki her satır aşağıdaki alanları içerir. Hem tekil etiket bekleyen betikler (`kaynak_belge_id`, `belge_kodu`, `kaynak_dosya`, `madde_no`) hem de çoklu geçerli kaynak kabul eden retrieval değerlendirme betikleri (`hedef_etiketler` listesi) ile doğrudan uyumludur:

```json
{
  "id": "TS-001",
  "soru_kaynagi": "sss_ogi | sss_elk | sss_ce | belgeden_yazilan | lisans_lisansustu_karsilastirma | kapsam_disi",
  "birim": "ogi | fbe | ce | erasmus | elk | ogi+fbe | yok",
  "kategori": "ders_kayit | sinav | gecis_cap_yandal | lisansustu_mevzuat | proje | staj | ...",
  "beklenen_davranis": "kaynakli_yanit | birim_ayrimli_yanit | bulunamadi_ve_link_yonlendirme",
  "soru": "Öğrencinin doğal dilde sorduğu Türkçe soru",
  "dogru_cevap": "Resmi mevzuat maddesine dayanan referans doğru yanıt",
  "kaynak_belge_id": "veriseti/islenmis/belgeler.jsonl içindeki birincil 'id' alanı (kapsam dışında null)",
  "belge_kodu": "YÖ-075, DD-125 vb. resmi belge kodu (yoksa null)",
  "kaynak_dosya": "veriseti/islenmis/belgeler.jsonl içindeki birincil 'dosya' alanı (kapsam dışında null)",
  "madde_no": "Madde 20, Madde 4.2, Tablo 1 vb. (kapsam dışında null)",
  "hedef_etiketler": [
    {
      "belge_id": "yonetmelik-ytu-onlisans-ve-lisans-egitim-ogretim-yonetmeligi",
      "belge_kodu": null,
      "baslik": "YTÜ Önlisans ve Lisans Eğitim-Öğretim Yönetmeliği",
      "birim": "ogi",
      "dosya": "ogi.yildiz.edu.tr/mevzuat/yonetmelik/YTÜ Önlisans ve Lisans Eğitim-Öğretim Yönetmeliği.pdf",
      "madde": "Madde 20",
      "url": "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=10256&MevzuatTur=8&MevzuatTertip=5"
    }
  ]
}
```

### Retrieval Değerlendirme (`Hit@k` / `Recall@k` / `MRR`) Kullanım Notu
* **`beklenen_davranis == "kaynakli_yanit"` (80 soru):** Getirilen üst-$k$ chunk'tan en az birinin `belge_id` (veya `dosya`) değeri `hedef_etiketler` listesindeki belgelerden biriyle eşleştiğinde belge düzeyinde isabet (`Doc-Hit@k`), ilgili chunk metni aynı zamanda `madde` bilgisini içerdiğinde ise madde düzeyinde isabet (`Article-Hit@k`) sayılır.
* **`beklenen_davranis == "birim_ayrimli_yanit"` (10 soru):** Hem `ogi` (lisans) hem de `fbe` (lisansüstü) hedef belgelerinin üst-$k$ içinde yer alması (`Multi-Doc Recall@k`) beklenir.
* **`beklenen_davranis == "bulunamadi_ve_link_yonlendirme"` (15 soru):** `hedef_etiketler` listesi boştur (`[]`); sistemin benzerlik eşiği altında kalarak veya dil modeli kararıyla sorunun bilgi tabanında yer almadığını belirtmesi (False Positive / Halüsinasyon oranı kontrolü) beklenir.
