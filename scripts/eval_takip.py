"""Takip sorusu (çok turlu sohbet) değerlendirmesi.

Test setinden iki turlu sohbetler: 1. tur bir test sorusu (yanıtı uçtan uca testteki gerçek Gemma yanıtı), 2. tur
geçmişe dayanan bir takip sorusu; takip sorusunun tek başına hali başka bir test sorusuna karşılık gelir, doğru
belge o sorunun hedef_etiketler'inden alınır. Ayrıca 4 konu değişimi kontrolü (2. tur zaten tek başına anlaşılır).

Retrieval üç yolla karşılaştırılır:
  ham       : takip sorusu olduğu gibi
  birlesik  : önceki soru + takip sorusu art arda (dil modeli çağrısı yok)
  yeniden   : pipeline.yeniden_yaz ile tek başına anlaşılır hale getirilmiş soru
Ölçütler: doğru belge ilk 1/5'te mi, top-1 reranker skoru eşiği (0,83) geçiyor mu (geçmezse sistem "bulunamadı" der).
Ardından "yeniden" ile uçtan uca yanıtlar üretilir (elle okumak için).

    python scripts/eval_takip.py --deney takip_sorulari
"""
import argparse
import json
import statistics as st
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
import pipeline  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DEG = ROOT / "veriseti" / "degerlendirme"
ONCEKI_YANITLAR = ROOT / "deneyler" / "uctan_uca_v1" / "gemma4-e4b-metin_v1.jsonl"

# (1. tur test sorusu, takip sorusu, hedef test sorusu, tür)
SOHBETLER = [
    ("TS-001", "peki çift anadal öğrencileri için bu sınır ne?", "TS-006", "takip"),
    ("TS-011", "mezuniyet sınavı için de aynı şart mı geçerli?", "TS-014", "takip"),
    ("TS-012", "o sınav dönemin hangi haftasında yapılıyor?", "TS-013", "takip"),
    ("TS-014", "orada DC ya da DD alırsam notum düşer mi?", "TS-016", "takip"),
    ("TS-021", "yan dal için durum nasıl?", "TS-022", "takip"),
    ("TS-019", "merkezi yerleştirme puanıyla olanı bahar döneminde yapılabiliyor mu?", "TS-023", "takip"),
    ("TS-036", "tezsizde nasıl?", "TS-037", "takip"),
    ("TS-039", "bu sınavın jürisi kaç kişiden oluşuyor?", "TS-143", "takip"),
    ("TS-046", "doktorada makaleden oluşan tez için hangi yayınlar gerekiyor?", "TS-045", "takip"),
    ("TS-052", "eğitim dönemi devam ederken yapabilir miyim?", "TS-053", "takip"),
    ("TS-053", "defterler kaç yıl saklanıyor?", "TS-054", "takip"),
    ("TS-140", "staj sırasında iş kazası olursa ne kadar sürede bildirilmesi gerekiyor?", "TS-135", "takip"),
    ("TS-062", "bunun dışında yeşil seyahat diye bir destek var mı, şartı ne?", "TS-063", "takip"),
    ("TS-066", "ödeme için hangi bankada hesap açmam lazım?", "TS-123", "takip"),
    ("TS-065", "başvurular hangi tarihlerde yapılıyor?", "TS-116", "takip"),
    ("TS-124", "gitmeden önce yaptıracağım sağlık sigortası neyi kapsamalı?", "TS-125", "takip"),
    ("TS-030", "kaybedersem ikinci nüsha ücreti ne kadar?", "TS-118", "takip"),
    ("TS-131", "diplomamın hazır olup olmadığını nereden sorgularım?", "TS-130", "takip"),
    ("TS-009", "hastalık gibi öngörülemeyen nedenlerde ne oluyor?", "TS-010", "takip"),
    ("TS-017", "lisansüstünde de süre aynı mı?", "TS-082", "takip"),
    ("TS-049", "ara rapor teslimlerinde hangi bölümler olmalı?", "TS-051", "takip"),
    ("TS-058", "lisansüstündeki makine öğrenmesi dersi ne zaman?", "TS-059", "takip"),
    ("TS-004", "daha önce kaldığım bir dersi tekrar alırsam yine devam zorunluluğu var mı?", "TS-003", "takip"),
    ("TS-037", "tezsizden aynı isimli tezliye geçebilir miyim?", "TS-042", "takip"),
    ("TS-001", None, "TS-063", "konu_degisimi"),   # None: 2. tur hedef sorunun kendisi
    ("TS-052", None, "TS-032", "konu_degisimi"),
    ("TS-036", None, "TS-025", "konu_degisimi"),
    ("TS-124", None, "TS-083", "konu_degisimi"),
]

# Bağımsız set: prompt ayarlanırken hiç bakılmamış sohbetler (ilk tur ve hedef soruların hiçbiri yukarıda yok).
# Prompt ve yedek arama bu sete göre değiştirilmedi; tek seferlik ölçüm.
SOHBETLER_YENI = [
    ("TS-086", "peki başarısız olduğum dersler ortalamaya katılıyor mu?", "TS-087", "takip"),
    ("TS-087", "notunu yükseltmek için geçtiğim dersi tekrar alırsam hangisi sayılıyor?", "TS-144", "takip"),
    ("TS-084", "onur öğrencisi olmak için kaç olmalı?", "TS-008", "takip"),
    ("TS-026", "en fazla kaç dönem ve kaç ders alabiliyorlar?", "TS-085", "takip"),
    ("TS-029", "bunları da kullanıp bitiremezsem kaydım siliniyor mu?", "TS-090", "takip"),
    ("TS-089", "aynı anda hem buna hem çift anadala başvurabilir miyim?", "TS-020", "takip"),
    ("TS-020", "çift anadala kaydolduktan sonra tekrar başvuru yapabiliyor muyum?", "TS-024", "takip"),
    ("TS-081", "başvuruyu hangi birime ve ne zamana kadar yapıyorum?", "TS-148", "takip"),
    ("TS-038", "kayıt aşamasında da birden fazla programa kaydolabilir miyim?", "TS-043", "takip"),
    ("TS-079", "savunmadan önce alınan benzerlik raporunda sınır kaç?", "TS-044", "takip"),
    ("TS-044", "savunmayı geçince şablon kontrolü için tezi nereye yüklüyorum?", "TS-128", "takip"),
    ("TS-128", "kılavuza göre kenar boşlukları ve punto kaç olmalı?", "TS-127", "takip"),
    ("TS-129", "peki savunma tez jüriye verildikten sonra en geç ne zaman yapılıyor?", "TS-120", "takip"),
    ("TS-133", "gönüllü olarak yapacaksam hangi dilekçeyi dolduruyorum, defter kaç sayfa olmalı?", "TS-134", "takip"),
    ("TS-141", "koop için başvururken AGNO şartı var mı?", "TS-072", "takip"),
    ("TS-055", "peki EEF'de en fazla kaç iş günü üniversite laboratuvarında yapılabilir?", "TS-139", "takip"),
    ("TS-064", "imkanı kısıtlı öğrencilere bunun üstüne ek destek veriliyor mu, ne kadar?", "TS-067", "takip"),
    ("TS-121", "kazandıktan sonra vazgeçersem ya da dönemi değiştirmek istersem ne yapmalıyım?", "TS-122", "takip"),
    ("TS-119", "başvuruda hangi otomasyon sistemlerini kullanıyoruz?", "TS-069", "takip"),
    ("TS-106", "peki ders kayıtları sınıflara göre hangi günler?", "TS-107", "takip"),
    ("TS-107", "final ve bütünleme ne zaman?", "TS-108", "takip"),
    ("TS-109", "bilgisayar mühendisliği doktorada kaç kontenjan var?", "TS-114", "takip"),
    ("TS-080", "siber güvenlik ve kriptografide seminer hangi gün?", "TS-117", "takip"),
    ("TS-077", "o belgede hangi birimlerden onay almam lazım?", "TS-138", "takip"),
    ("TS-145", "danışmanın görevleri neler?", "TS-073", "takip"),
    ("TS-086", None, "TS-033", "konu_degisimi"),
    ("TS-107", None, "TS-061", "konu_degisimi"),
    ("TS-064", None, "TS-111", "konu_degisimi"),
    ("TS-133", None, "TS-018", "konu_degisimi"),
    ("TS-079", None, "TS-110", "konu_degisimi"),
]


def belge_sirasi(hits, hedef):
    docs = {h["belge_id"] for h in hedef["hedef_etiketler"]}
    return next((i + 1 for i, (c, _) in enumerate(hits) if c["belge_id"] in docs), None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deney", default="takip_sorulari")
    ap.add_argument("--set", choices=["ayar", "yeni"], default="ayar",
                    help="ayar: prompt'un düzeltildiği 28 sohbet, yeni: bağımsız 30 sohbet")
    a = ap.parse_args()
    sohbetler = SOHBETLER_YENI if a.set == "yeni" else SOHBETLER
    out = ROOT / "deneyler" / a.deney
    if out.exists():
        sys.exit(f"{out} zaten var; başka bir --deney adı verin.")
    T = {r["id"]: r for r in map(json.loads, open(DEG / "test_seti.jsonl", encoding="utf-8"))}
    Y = {r["id"]: r["yanit"] for r in map(json.loads, open(ONCEKI_YANITLAR, encoding="utf-8"))}
    p = pipeline.Pipeline(link=False)
    p.model_yukle()

    kayitlar = []
    for ilk, takip, hedef_id, tur in sohbetler:
        hedef = T[hedef_id]
        takip = takip or hedef["soru"]
        gecmis = [{"soru": T[ilk]["soru"], "yanit": Y[ilk]}]
        yeni, t_yaz = p.yeniden_yaz(takip, gecmis)
        kayit = {"ilk": ilk, "hedef": hedef_id, "tur": tur, "onceki_soru": T[ilk]["soru"], "takip": takip,
                 "yeniden": yeni, "yeniden_yazim_sn": round(t_yaz, 3)}
        for ad, q in (("ham", takip), ("birlesik", T[ilk]["soru"] + " " + takip), ("yeniden", yeni)):
            hits = p.retriever.search(q, top_n=10)
            kayit[ad] = {"belge_sira": belge_sirasi(hits, hedef), "top_skor": round(hits[0][1], 4)}
        # pipeline'daki yedek: yeniden yazılmış soru eşiğin altındaysa birleşik sorgunun sonucu (eşiği geçiyorsa)
        y, c = kayit["yeniden"], kayit["birlesik"]
        kayit["yeniden_yedek"] = c if y["top_skor"] < p.esik and c["top_skor"] >= p.esik else y
        r = p.yanitla(takip, gecmis=gecmis)
        kayit["yanit"], kayit["kapi"], kayit["yedek_arama"] = r["yanit"], r["kapi"], r["yedek_arama"]
        kayit["sureler"] = r["sureler"]
        kayit["dogru_cevap"] = hedef["dogru_cevap"]
        kayitlar.append(kayit)
        print(f"[{tur[:6]}] {ilk}->{hedef_id} | {takip}\n   yeniden ({t_yaz:.2f}s): {yeni}\n   "
              + "  ".join(f"{ad}: sıra={kayit[ad]['belge_sira']} skor={kayit[ad]['top_skor']:.2f}"
                          for ad in ("ham", "birlesik", "yeniden")), flush=True)

    out.mkdir(parents=True)
    with open(out / "sonuclar.jsonl", "w", encoding="utf-8") as f:
        for k in kayitlar:
            f.write(json.dumps(k, ensure_ascii=False) + "\n")
    ozet = {}
    for tur in ("takip", "konu_degisimi"):
        g = [k for k in kayitlar if k["tur"] == tur]
        ozet[tur] = {"sohbet": len(g)}
        for ad in ("ham", "birlesik", "yeniden", "yeniden_yedek"):
            ozet[tur][ad] = {"belge@1": sum(k[ad]["belge_sira"] == 1 for k in g),
                             "belge@5": sum((k[ad]["belge_sira"] or 99) <= 5 for k in g),
                             "esik_gecti": sum(k[ad]["top_skor"] >= p.esik for k in g)}
    ozet["yedek_arama_kullanilan"] = sum(k["yedek_arama"] for k in kayitlar)
    ozet["yanit_kapi"] = {kp: sum(k["kapi"] == kp for k in kayitlar) for kp in {k["kapi"] for k in kayitlar}}
    ozet["yeniden_yazim_sn_medyan"] = round(st.median(k["yeniden_yazim_sn"] for k in kayitlar), 3)
    ozet["ilk_token_sn_medyan"] = round(st.median(k["sureler"]["ilk_token_sn"] for k in kayitlar), 3)
    (out / "ozet.json").write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "ayarlar.json").write_text(json.dumps({"set": a.set, "model": p.model, "gecmis_tur": pipeline.GECMIS_TUR,
                                                  "gecmis_yanit_kar": pipeline.GECMIS_YANIT_KAR, "esik": p.esik,
                                                  "onceki_yanitlar": str(ONCEKI_YANITLAR.relative_to(ROOT)),
                                                  "tarih": time.strftime("%Y-%m-%d %H:%M")}, indent=2),
                                      encoding="utf-8")
    print(json.dumps(ozet, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
