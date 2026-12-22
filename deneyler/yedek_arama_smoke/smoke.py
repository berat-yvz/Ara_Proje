"""Yedek arama smoke test: test setindeki kapsam içi soruların gündelik dille yazılmış halleri.
A) özgün soru, yeniden yazım yok (mock backend)  B) yeniden yazılmış soru tek başına (mock)  C) uygulamanın tam akışı (Gemma)."""
import json, sys, httpx
sys.stdout.reconfigure(encoding="utf-8")
URL = "http://127.0.0.1:8000/api/chat"
S = [  # (kaynak TS, hedef belge öneki, gündelik soru)
 ("TS-001", "yonetmelik-ytu-onlisans-ve-lisans", "kanka bi dönemde max kaç kredi alabiliyoz ortalaması yüksek olana fazladan veriyolar mı"),
 ("TS-004", "yonetmelik-ytu-onlisans-ve-lisans", "devamsızlık sınırı yüzde kaç ya ilk defa aldığım derslerde"),
 ("TS-011", "yonetmelik-ytu-onlisans-ve-lisans", "büte hangi notlarla girebiliyoz"),
 ("TS-012", "esas-ve-ilkeler-dd-007", "hastaydım vizeye giremedim rapor kaç günlük olmalı ki mazerete girebileyim"),
 ("TS-014", "esas-ve-ilkeler-dd-015", "tek ders sınavına kimler girebiliyo"),
 ("TS-017", "esas-ve-ilkeler-dd-042", "notuma itiraz etcem kaç gün sürem var"),
 ("TS-018", "yonerge-yo-075", "sınava geç kalırsam kaç dk içinde alıyolar içeri"),
 ("TS-021", "yonerge-yo-098", "çap a ne zaman başvurulur abi"),
 ("TS-022", "yonerge-yo-098", "yandal başvurusu kaçıncı dönemde yapılıyor söylesene"),
 ("TS-025", "yonerge-yo-007", "yaz okulu kaç hafta sürüyo"),
 ("TS-029", "yonerge-yo-096", "azami süreyi doldurdum ek sınav hakkım var mı kaç tane"),
 ("TS-030", "yonerge-yo-119", "edevlette mezun gözüktüm diploma ne zaman hazır olur"),
 ("TS-033", "bilgilendirme-ogrenci-isleri-daire", "öğrenci işleri kaçta açık kaçta kapanıyo"),
 ("TS-052", "staj-eef-staj-uygulama-ilkeleri", "bilgisayar mühendisliğinde zorunlu staj kaç gün"),
 ("TS-053", "staj-eef-staj-uygulama-ilkeleri", "dönem içinde okul devam ederken staj yapabiliyo muyuz"),
 ("TS-061", "bilgilendirme-eki-ytu-akredite", "bölümümüzün müdek'i var mı"),
 ("TS-065", "erasmus-eki-cagri-metni", "erasmus için ortalamam en az kaç olmalı"),
 ("TS-066", "erasmus-sayfa-hibe-odeme", "erasmus parası tek seferde mi yatıyo"),
 ("TS-083", "yonetmelik-ytu-onlisans-ve-lisans", "okulu en fazla kaç yılda bitirmem lazım atılmamak için"),
 ("TS-084", "yonetmelik-ytu-onlisans-ve-lisans", "mezun olmak için ortalama kaç olmalı"),
 ("TS-086", "yonetmelik-ytu-onlisans-ve-lisans", "dersi geçmek için en düşük harf notu ne"),
 ("TS-087", "yonetmelik-ytu-onlisans-ve-lisans", "kaldığım dersler ortalamamı düşürüyo mu"),
 ("TS-107", "akademik-takvim-ytu-2026-2027", "reis güz ders kayıtları hangi gün benim sınıf için"),
 ("TS-108", "akademik-takvim-ytu-2026-2027", "güz finalleri ne zaman başlıyo hocam"),
 ("TS-123", "erasmus-sayfa-banka-hesabi", "erasmus hibesi için hangi bankada hesap açmam lazım"),
 ("TS-132", "rehber-ytu-ogrenci-rehberi", "kütüphane kaça kadar açık"),
 ("TS-133", "staj-adim-adim-staj-islemleri", "staj başvurusunda hangi formları doldurmam lazım bana hızlıca söyle"),
 ("TS-140", "staj-eef-staj-uygulama-ilkeleri", "sgk evrakını stajdan kaç gün önce vermem lazım"),
 ("TS-144", "yonetmelik-ytu-onlisans-ve-lisans", "geçtiğim dersi ortalama yükseltmek için tekrar alabilir miyim"),
 ("TS-145", "yonetmelik-ytu-onlisans-ve-lisans", "danışman hocam ne zaman atanıyo"),
]
def sor(q, backend):
    o = {"llm_backend": backend}
    if backend == "ollama": o["ollama_model"] = "gemma4-e4b-metin:latest"
    return httpx.post(URL, json={"soru": q, "options": o}, timeout=300, trust_env=False).json()
def skor(r): t = r.get("telemetri", {}); return t.get("top_skor", r.get("top_skor"))
def hedef_sira(r, onek):
    for i, k in enumerate(r.get("kaynaklar", [])[:5], 1):
        if (k.get("chunk_id") or "").startswith(onek): return i
    return None
out = []
for ts, onek, q in S:
    a = sor(q, "mock")
    c = sor(q, "ollama")
    yeni = c.get("yeni_soru") or q
    b = sor(yeni, "mock") if yeni != q else a
    d = dict(ts=ts, soru=q, yeni_soru=c.get("yeni_soru"),
             ozgun_skor=skor(a), ozgun_sira=hedef_sira(a, onek),
             yazim_skor=skor(b), yazim_sira=hedef_sira(b, onek),
             son_skor=skor(c), son_sira=hedef_sira(c, onek), yedek=c.get("yedek_arama"),
             esik_gecti=c.get("esik_gecti"), bulunamadi=c.get("bulunamadi"), yanit=c.get("yanit"))
    out.append(d)
    print(f"{ts} öz {d['ozgun_skor']:.2f}/{d['ozgun_sira']}  yaz {d['yazim_skor']:.2f}/{d['yazim_sira']}  son {d['son_skor']:.2f}/{d['son_sira']} yedek {d['yedek']} | {q} -> {d['yeni_soru']}", flush=True)
json.dump(out, open("C:/Users/sezai/AppData/Local/Temp/claude/s/233244171940/scratchpad/yedek/sonuc.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
