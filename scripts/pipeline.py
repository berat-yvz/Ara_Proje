"""Uçtan uca soru-cevap hattı: soru -> retrieval -> eşik kapısı -> dil modeli (Ollama, stream).

Deneylerdeki (uçtan uca test) ve uygulamadaki (app/ backend) akışın tek kaynağı. Backend bu modülü
doğrudan çağırır; böylece raporda ölçülen sistem ile demoda çalışan sistem aynı kod olur.

Akış:
    1. Retriever.search: bge-m3 (CPU) + BM25, RRF, bge-reranker-v2-m3 (GPU) -> sıralı chunk'lar
    2. Eşik kapısı: top-1 reranker skoru < ESIK ise dil modeli çağrılmaz, "bulunamadı" yanıtı döner
    3. Dil modeli: Ollama /api/chat, stream; ilk 5 chunk prompt'a girer (prompt.py)

Olaylar (Pipeline.sor bir generator'dır; UI SSE ile aynen iletebilir):
    {"tip": "retrieval", "kaynaklar": [...], "linkler": [...], "top_skor": .., "esik_gecti": .., "retrieval_sn": ..}
    {"tip": "token", "metin": "..."}                         (0 ya da daha çok)
    {"tip": "bitti", "yanit": .., "atiflar": [..], "linkler": [..], "kapi": "gecti" | "esik_alti", "sureler": {..}, ...}

Linkler (linkler.py): her soruda linkler.json ağacında arama yapılır, skoru LINK_ESIK'i geçen en çok 3 bağlantı
{"baslik", "url", "skor"} döner. UI bunları "İlgili bağlantılar" olarak gösterebilir. Eşik kapısı geçilemezse
ve link varsa yanıt "bulunamadı" + bu bağlantılar olur.

Model yönetimi (6 GB GPU'da aynı anda tek dil modeli):
    p.model_yukle("qwen35-4b")  -> diğer modelleri boşaltır, yenisini yükler, süreyi döner
    p.model_durumu()            -> Ollama'da yüklü modeller ve GPU payları

Kullanım:
    from pipeline import Pipeline
    p = Pipeline()                       # retriever ~25 sn'de yüklenir
    p.model_yukle()                      # varsayılan dil modeli (Gemma 4 E4B)
    for olay in p.sor("Kayıt dondurma kaç yarıyıl?"):
        ...
    sonuc = p.yanitla("...")             # stream gerekmiyorsa son olayı döner
"""
import json
import threading
import time

import requests

import linkler
import prompt as P
import retrieval

OLLAMA = "http://127.0.0.1:11434"  # "localhost" Windows'ta önce IPv6 denediği için her istekte ~2 sn ekliyor
MODELLER = {
    "gemma4-e4b": "hf.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M",
    "qwen35-4b": "hf.co/unsloth/Qwen3.5-4B-GGUF:Q4_K_M",
    "ministral3-3b": "hf.co/unsloth/Ministral-3-3B-Instruct-2512-GGUF:Q4_K_M",
    # Gemma'nın görsel modülsüz (mmproj'suz) kopyası: Ollama'nın kendi motorunda tamamen GPU'da çalışır
    # (3,2 GB, GPU payı 1,0, ~49 t/s; orijinal 5,7 GB, pay 0,56, ~40 t/s). Oluşturma: scripts/ollama_metin_modeli.py
    "gemma4-e4b-metin": "gemma4-e4b-metin:latest",
}
VARSAYILAN_MODEL = "gemma4-e4b-metin"  # uçtan uca testte orijinalle aynı kalite (1,67), 2,5 kat hızlı (bkz. calisma_notlari.md 6.9)
# Deneylerde en iyi prompt: Gemma v1 (v2 fark yaratmadı), Qwen v2 (sadakat %64 -> %69). Ministral v2 ile denenmedi.
PROMPT = {"gemma4-e4b": "v1", "qwen35-4b": "v2", "ministral3-3b": "v1", "gemma4-e4b-metin": "v1"}
BULUNAMADI = "Bu konuda elimdeki belgelerde bilgi bulunamadı."
TOP_N = 5
MAX_TOKEN = 400
NUM_CTX = 8192
KEEP_ALIVE = -1  # yüklenen model, başka model seçilene kadar bellekte kalır
SECENEKLER = {"temperature": 0, "top_k": 1, "seed": 0, "num_predict": MAX_TOKEN, "num_ctx": NUM_CTX}


def _ps():
    return requests.get(f"{OLLAMA}/api/ps", timeout=10).json().get("models", [])


def _kaynak(c, skor):
    return {"chunk_id": c["chunk_id"], "belge_id": c.get("belge_id"), "baslik": c["baslik"], "birim": c["birim"],
            "bolum": c.get("bolum"), "madde": c.get("madde"), "url": c.get("kaynak_url") or c.get("sayfa_url"),
            "skor": round(float(skor), 4) if skor is not None else None, "metin": c["metin"],
            "sayfa": c.get("sayfa"), "yuklenen": bool(c.get("yuklenen"))}


YENIDEN_YAZ_SISTEM = (
    "Bir üniversite öğrenci işleri sohbet asistanı için soru yeniden yazıcısısın. Sohbet geçmişine bakarak "
    "kullanıcının son sorusunu, geçmişi görmeyen biri tarafından anlaşılacak tek başına bir soruya çevir. "
    "Kurallar: 1) Son soru zaten kendi konusunu içerip tek başına anlaşılıyorsa ya da yeni bir konuya "
    "geçiyorsa geçmişten hiçbir koşul, kişisel durum veya ayrıntı ekleme. 2) Yalnızca son soruda \"o, bu, "
    "orada, aynı\" gibi göndermeler varsa ya da konunun/programın adı eksik olduğu için tek başına "
    "anlaşılmıyorsa, geçmişten yalnızca eksik olan temel konu ya da program adını ekle; son soruda açıkça "
    "atıf yapılmayan önceki kişisel durumları ve özel koşulları yeni soruya taşıma. 3) Geçmişte ya da son "
    "soruda geçmeyen bilgi ekleme; özellikle öğrencinin lisans mı lisansüstü mü olduğunu yalnızca açıkça "
    "belliyse yaz. 4) Her durumda hitap, selamlaşma ve dolgu sözcüklerini çıkar; ağız ya da argo yazımı ve "
    "yazım hatalarını düzelt, gündelik kısaltmaları açık adıyla yaz; sorunun anlamını değiştirme. "
    "Soruyu yanıtlama; yalnızca yeniden yazılmış soruyu tek satır olarak yaz.")

# Geçmiş olmayan ilk soru için: yalnızca dil düzeltmesi. Gündelik ifadeler reranker skorunu düşürüyor
# (ör. soruya eklenen tek bir hitap sözcüğü skoru 0,93'ten 0,42'ye indirdi).
SORU_DUZELT_SISTEM = (
    "Bir üniversite öğrenci işleri sohbet asistanı için soru düzelticisisin. Kullanıcının sorusunu, resmi "
    "belgelerde arama yapmaya uygun, düzgün Türkçe bir soruya çevir. Kurallar: 1) Hitap, selamlaşma ve dolgu "
    "sözcüklerini çıkar. 2) Ağız ya da argo yazımı ve yazım hatalarını düzelt; gündelik kısaltmaları ve "
    "takma adları açık adıyla yaz. 3) Soruda geçmeyen bilgi ekleme; sorunun anlamını ve kapsamını değiştirme. "
    "4) Soru zaten düzgünse hiç değiştirmeden aynen yaz. "
    "Soruyu yanıtlama; yalnızca düzeltilmiş soruyu tek satır olarak yaz.")
GECMIS_TUR = 2  # yeniden yazımda kullanılan son soru-cevap turu sayısı
GECMIS_YANIT_KAR = 400  # geçmişteki yanıtlar kısaltılır


def _gecerli_gecmis(gecmis):
    """Bilgi bulunamayan (ret) turları yeniden yazım geçmişinden ayıklar."""
    return [
        t for t in (gecmis or [])
        if "belgelerde bilgi bulunamad" not in (t.get("yanit") or "").lower()
    ]


def yeniden_yaz_mesajlari(soru, gecmis):
    """gecmis: [{"soru", "yanit"}, ...] eskiden yeniye. Geçmiş boşsa yalnızca dil düzeltmesi yapılır."""
    gecmis = _gecerli_gecmis(gecmis)
    if not gecmis:
        return [{"role": "system", "content": SORU_DUZELT_SISTEM},
                {"role": "user", "content": f"Soru: {soru}\n\nDüzeltilmiş soru:"}]
    satirlar = []
    for t in gecmis[-GECMIS_TUR:]:
        y = " ".join(t.get("yanit", "").split())
        satirlar += [f"Kullanıcı: {t['soru']}", f"Asistan: {y[:GECMIS_YANIT_KAR]}{'…' if len(y) > GECMIS_YANIT_KAR else ''}"]
    user = "Sohbet geçmişi:\n" + "\n".join(satirlar) + f"\n\nSon soru: {soru}\n\nYeniden yazılmış soru:"
    return [{"role": "system", "content": YENIDEN_YAZ_SISTEM}, {"role": "user", "content": user}]


BELGE_NOTU = ("\n\nNot: \"Yüklenen belge\" etiketli belge, kullanıcının bu sohbette yüklediği dosyadır; YTÜ'ye ait "
              "olmayabilir. YTÜ kuralları sorulduğunda yüklenen belgedeki başka kurumların kurallarını YTÜ'ye ait sayma.")


def baglam_sec(hits, belge_baglam, belge, top_n):
    """Prompt'a girecek [(chunk, skor)]. Yüklenen belge varsa her zaman bağlamda (kısaysa tamamı, uzunsa ~5.000
    token'lık en ilgili parçaları, bkz. belge_yukle.PDF_BUTCE); yanında bilgi tabanının ilk 2 chunk'ı."""
    if belge is None:
        return hits[:top_n]
    # tam metin (skor yok) başta; parçalar ve bilgi tabanı chunk'ları reranker skoruna göre: en ilgili [1] olur
    return sorted(belge_baglam + hits[:2], key=lambda x: -(x[1] if x[1] is not None else 2.0))


class Pipeline:
    def __init__(self, model=VARSAYILAN_MODEL, esik=retrieval.ESIK, top_n=TOP_N, retriever=None, link=True):
        self.model = model
        self.esik = esik
        self.top_n = top_n
        self.retriever = retriever or retrieval.Retriever("bge-m3", "bge-v2-m3")
        self.link = linkler.LinkArama(self.retriever) if link else None
        self.kilit = threading.Lock()  # tek GPU: retrieval + üretim ve model değişimi sırayla

    # ------------------------------------------------------------ model yönetimi

    def model_durumu(self):
        """Ollama'da yüklü modeller: [{"ad", "model", "gpu_payi", "boyut_gb"}]."""
        ters = {v: k for k, v in MODELLER.items()}
        return [{"ad": ters.get(m["model"], m["model"]), "model": m["model"],
                 "gpu_payi": round(m["size_vram"] / m["size"], 3) if m["size"] else None,
                 "boyut_gb": round(m["size"] / 1e9, 2)} for m in _ps()]

    def model_yukle(self, ad=None):
        """Seçilen dil modelini yükler; başka yüklü dil modelleri önce boşaltılır.
        Döner: {"ad", "bosaltma_sn", "yukleme_sn", "zaten_yuklu", "gpu_payi"}"""
        ad = ad or self.model
        hedef = MODELLER[ad]
        with self.kilit:
            yuklu = [m["model"] for m in _ps()]
            if hedef in yuklu and len(yuklu) == 1:
                self.model = ad
                return {"ad": ad, "bosaltma_sn": 0.0, "yukleme_sn": 0.0, "zaten_yuklu": True,
                        "gpu_payi": self.model_durumu()[0]["gpu_payi"]}
            t0 = time.time()
            for m in yuklu:
                if m != hedef:
                    requests.post(f"{OLLAMA}/api/generate", json={"model": m, "keep_alive": 0}, timeout=120)
            while any(m["model"] != hedef for m in _ps()):  # boşaltma eşzamansız; bitmesini bekle
                time.sleep(0.2)
            bosaltma = time.time() - t0
            t0 = time.time()
            for deneme in range(2):  # Ollama yeni açıldıysa ilk yükleme ara sıra "CUDA error" ile düşüyor; ikincisi tutuyor
                r = requests.post(f"{OLLAMA}/api/generate", json={"model": hedef, "keep_alive": KEEP_ALIVE,
                                                                   "options": {"num_ctx": NUM_CTX}}, timeout=600)
                if r.ok:
                    break
                time.sleep(3)
            if not r.ok:
                raise RuntimeError(f"Ollama model yükleyemedi ({r.status_code}): {r.text[:300]}")
            self.model = ad
            pay = next((m["gpu_payi"] for m in self.model_durumu() if m["model"] == hedef), None)
            return {"ad": ad, "bosaltma_sn": round(bosaltma, 2), "yukleme_sn": round(time.time() - t0, 2),
                    "zaten_yuklu": False, "gpu_payi": pay}

    # ------------------------------------------------------------ soru-cevap

    def yeniden_yaz(self, soru, gecmis, model=None):
        """Takip sorusunu geçmişe bakarak tek başına anlaşılır hale getirir (yüklü dil modeliyle, ~0,5-1 sn).
        Geçmiş yoksa ya da model boş dönerse soru aynen döner. Döner: (yeni_soru, sure_sn)"""
        gecmis = _gecerli_gecmis(gecmis)
        if not gecmis:
            return soru, 0.0
        t0 = time.time()
        body = {"model": MODELLER[model or self.model], "messages": yeniden_yaz_mesajlari(soru, gecmis),
                "stream": False, "think": False, "keep_alive": KEEP_ALIVE,
                "options": {**SECENEKLER, "num_predict": 80}}
        r = requests.post(f"{OLLAMA}/api/chat", json=body, timeout=120)
        if r.status_code == 400 and "think" in r.text:
            body.pop("think")
            r = requests.post(f"{OLLAMA}/api/chat", json=body, timeout=120)
        r.raise_for_status()
        yeni = P.clean_answer(r.json()["message"]["content"]).splitlines()
        yeni = yeni[0].strip().strip('"').strip() if yeni else ""
        return (yeni or soru), time.time() - t0

    def sor(self, soru, model=None, belge=None, gecmis=None):
        """Olay üreteci (bkz. modül açıklaması). model verilmezse son yüklenen model kullanılır.
        belge: belge_yukle.OturumBelgesi (sohbete yüklenen PDF; bilgi tabanına girmez).
        gecmis: [{"soru", "yanit"}, ...] önceki turlar; varsa soru önce tek başına anlaşılır hale getirilir ve
        retrieval ile yanıt bu soruyla yapılır."""
        ad = model or self.model
        surum = PROMPT[ad]
        with self.kilit:
            t0 = time.time()
            asil_soru = soru
            gecmis = _gecerli_gecmis(gecmis)
            soru, t_yaz = self.yeniden_yaz(soru, gecmis, ad)
            if gecmis:
                yield {"tip": "yeniden_yazim", "soru": asil_soru, "yeni_soru": soru, "sure_sn": round(t_yaz, 3)}
            t_r0 = time.time()
            hits = self.retriever.search(soru, top_n=max(self.top_n, 10))
            yedek = False
            if gecmis and (not hits or hits[0][1] < self.esik):
                # yeniden yazılmış soru eşiğin altında kaldıysa önceki soru + takip sorusuyla bir kez daha ara
                # (takip testinde eşik geçen 21-23/24 -> 24/24); yanıt yine yeniden yazılmış soruya verilir
                hits2 = self.retriever.search(gecmis[-1]["soru"] + " " + asil_soru, top_n=max(self.top_n, 10))
                if hits2 and hits2[0][1] >= self.esik:
                    hits, yedek = hits2, True
            belge_baglam = belge.baglam(soru) if belge else []
            t_ret = time.time() - t_r0
            top_skor = hits[0][1] if hits else 0.0
            esik_gecti = belge is not None or top_skor >= self.esik  # PDF yüklüyse eşik kapısı yok
            baglam = baglam_sec(hits, belge_baglam, belge, self.top_n)
            kaynaklar = [_kaynak(c, s) for c, s in baglam]
            t_l = time.time()
            oneriler = self.link.oneriler(soru) if self.link else []
            t_link = time.time() - t_l
            yield {"tip": "retrieval", "kaynaklar": kaynaklar, "linkler": oneriler, "top_skor": round(top_skor, 4),
                   "esik": self.esik, "esik_gecti": esik_gecti, "retrieval_sn": round(t_ret, 3),
                   "link_sn": round(t_link, 3)}
            sonuc = {"tip": "bitti", "soru": asil_soru, "yeni_soru": soru, "yedek_arama": yedek, "model": ad, "prompt": surum, "top_skor": round(top_skor, 4),
                     "esik_gecti": esik_gecti, "baglam_chunk_ids": [k["chunk_id"] for k in kaynaklar],
                     "linkler": oneriler}
            if not esik_gecti:  # eşik kapısı: dil modeli çağrılmaz
                metin = BULUNAMADI
                if oneriler:
                    metin += " Şu sayfalar işinize yarayabilir:\n" + "\n".join(f"- {l['baslik']}: {l['url']}"
                                                                           for l in oneriler)
                yield {"tip": "token", "metin": metin}
                yield {**sonuc, "yanit": metin, "yanit_ham": metin, "atiflar": [],
                       "kapi": "esik_alti_link" if oneriler else "esik_alti",
                       "sureler": {"yeniden_yazim_sn": round(t_yaz, 3), "retrieval_sn": round(t_ret, 3), "ilk_token_sn": round(time.time() - t0, 3),
                                   "llm_sn": 0.0, "toplam_sn": round(time.time() - t0, 3)},
                       "girdi_token": 0, "cikti_token": 0, "token_sn": None, "bitis": "esik_alti"}
                return
            msgs = P.build_messages(soru, [c for c, _ in baglam], len(baglam), surum)
            if belge:
                msgs[1]["content"] += BELGE_NOTU
            body = {"model": MODELLER[ad], "messages": msgs, "stream": True, "think": False,
                    "keep_alive": KEEP_ALIVE, "options": SECENEKLER}
            t1 = time.time()
            r = requests.post(f"{OLLAMA}/api/chat", json=body, stream=True, timeout=600)
            if r.status_code == 400 and "think" in r.text:  # düşünme modunu desteklemeyen modeller
                body.pop("think")
                r = requests.post(f"{OLLAMA}/api/chat", json=body, stream=True, timeout=600)
            r.raise_for_status()
            parcalar, ilk, son = [], None, {}
            for satir in r.iter_lines():
                if not satir:
                    continue
                d = json.loads(satir)
                metin = d.get("message", {}).get("content", "")
                if metin:
                    if ilk is None:
                        ilk = time.time()
                    parcalar.append(metin)
                    yield {"tip": "token", "metin": metin}
                if d.get("done"):
                    son = d
            ham = "".join(parcalar)
            yanit = P.clean_answer(ham)
            n_out = son.get("eval_count", 0)
            gen_s = son.get("eval_duration", 0) / 1e9
            yield {**sonuc, "yanit": yanit, "yanit_ham": ham, "atiflar": P.cited(yanit), "kapi": "gecti",
                   "sureler": {"yeniden_yazim_sn": round(t_yaz, 3), "retrieval_sn": round(t_ret, 3),
                               "ilk_token_sn": round((ilk or time.time()) - t0, 3),
                               "llm_sn": round(time.time() - t1, 3), "toplam_sn": round(time.time() - t0, 3),
                               "prompt_isleme_sn": round(son.get("prompt_eval_duration", 0) / 1e9, 3)},
                   "girdi_token": son.get("prompt_eval_count"), "cikti_token": n_out,
                   "token_sn": round(n_out / gen_s, 1) if gen_s else None, "bitis": son.get("done_reason")}

    def yanitla(self, soru, model=None, belge=None, gecmis=None):
        """Stream gerekmiyorsa: son ("bitti") olayı döner."""
        son = None
        for olay in self.sor(soru, model, belge, gecmis):
            son = olay
        return son
