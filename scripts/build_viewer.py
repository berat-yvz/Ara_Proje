"""Dil modeli yanıtlarını incelemek için tek dosyalık HTML görüntüleyici üretir.

Çıktı: dokumanlar/raporlar/yanit_inceleme.html (internetsiz açılır)
Her soru için: soru, referans cevap, kanıt, beklenen davranış, bağlam chunk'ları ve tüm deneylerin yanıtları;
otomatik ölçütler ve (varsa) hakem puanları.

Kullanım:
    python scripts/build_viewer.py
    python scripts/build_viewer.py --dizin dil_modeli_167   # -> yanit_inceleme_167.html
"""
import json
import re
import sys
from pathlib import Path

import pandas as pd

import evaluate_answers as E
import llm_judge as J

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dokumanlar" / "raporlar" / "yanit_inceleme.html"


def kisa_ad(d):
    m = re.match(r"[a-z]?\d+_(.+?)_(full|4bit|8bit|q4km)_(.+)$", d)
    return f"{m.group(1)} {m.group(2)}" + ("" if m.group(3) == "bge-m3" else f" ({m.group(3)})")


def main():
    global OUT
    if "--dizin" in sys.argv:
        ad = sys.argv[sys.argv.index("--dizin") + 1]
        E.set_dizin(ad)
        J.DIR, J.OUT = E.DIR, E.DIR / "hakem.jsonl"
        OUT = OUT.with_name(f"yanit_inceleme{E.BAGLAM_EK}.html")
    questions, ans, ortak = J.load_answers()
    contexts = E.load_contexts()
    sb = pd.read_csv(J.DIR / "soru_bazli.csv")
    sb = sb.set_index(["deney", "id"])
    hakem = {}
    if J.OUT.exists():
        for l in open(J.OUT, encoding="utf-8"):
            r = json.loads(l)
            if r["hakem"] in J.HAKEMLER:  # ilk denemelerdeki hakemler (gemini, kimi) gösterilmez
                hakem.setdefault(r["id"], {})[r["hakem"]] = r["puanlar"]
    # bütün ana hakemlerin puanladığı sorularda hakemlerin ortalaması; gerekçeler hakem adıyla birleştirilir
    hakem = {q: {d: {"dogruluk": round(sum(v[h][d]["dogruluk"] for h in v) / len(v), 2),
                     "sadakat": round(sum(v[h][d]["sadakat"] for h in v) / len(v), 2),
                     "davranis": round(sum(v[h][d]["davranis"] for h in v) / len(v), 2),
                     "gerekce": " | ".join(f"{h.split('/')[-1].split('-')[0]} ({v[h][d]['dogruluk']}): {v[h][d].get('gerekce') or ''}" for h in v)}
                 for d in ans} for q, v in hakem.items() if len(v) == len(J.HAKEMLER)}
    deneyler = sorted(ans)
    data = {"deneyler": [{"id": d, "ad": kisa_ad(d)} for d in deneyler], "sorular": []}
    for qid in ortak:
        q = questions[qid]
        ctx = contexts[("bge-m3" + E.BAGLAM_EK, qid)]["baglam"][:J.TOP_N]
        yan = {}
        for d in deneyler:
            r = ans[d][qid]
            m = sb.loc[(d, qid)] if (d, qid) in sb.index else None
            f = lambda k: (None if m is None or pd.isna(m[k]) else float(m[k]))
            yan[d] = {"yanit": r["yanit"], "sure": r["sure_sn"], "token": r["cikti_token"],
                      "sayi": f("sayi_isabeti"), "anlamsal": f("anlamsal"), "ret": bool(m["model_ret"]) if m is not None else None,
                      "hakem": hakem.get(qid, {}).get(d)}
        data["sorular"].append({
            "id": qid, "soru": q["soru"], "davranis": q["beklenen_davranis"], "birim": q["birim"],
            "bicim": q.get("soru_bicimi"), "referans": q["dogru_cevap"], "link": q.get("beklenen_link"),
            "hedef": [{"baslik": h.get("baslik"), "madde": h.get("madde"), "kanit": h.get("kanit")} for h in q["hedef_etiketler"]],
            "skor": contexts[("bge-m3" + E.BAGLAM_EK, qid)]["top_skor"],
            "baglam": [{"baslik": c["baslik"], "madde": c.get("madde") or c.get("bolum") or "", "metin": c["metin"],
                        "skor": c["skor"]} for c in ctx],
            "yanitlar": yan,
        })
    html = TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    print(f"{len(ortak)} soru, {len(deneyler)} deney, hakem puanı olan soru: {len(hakem)} -> {OUT}")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Yanıt İnceleme</title>
<style>
:root{--bg:#f7f7f5;--panel:#fff;--ink:#1d1d1b;--mute:#6b6b66;--line:#e3e2dc;--acc:#2f5d8a;--good:#2e7d4f;--mid:#b7791f;--bad:#b23b3b;--chip:#eef1f5}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#17181a;--panel:#202226;--ink:#e8e6e1;--mute:#9a988f;--line:#34363b;--acc:#7fb0e0;--good:#5cc28a;--mid:#e0a84a;--bad:#e07070;--chip:#2a2d33}}
:root[data-theme=dark]{--bg:#17181a;--panel:#202226;--ink:#e8e6e1;--mute:#9a988f;--line:#34363b;--acc:#7fb0e0;--good:#5cc28a;--mid:#e0a84a;--bad:#e07070;--chip:#2a2d33}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
.wrap{display:grid;grid-template-columns:300px 1fr;height:100vh}
aside{border-right:1px solid var(--line);display:flex;flex-direction:column;background:var(--panel);min-height:0}
.filters{padding:12px;border-bottom:1px solid var(--line);display:grid;gap:8px}
input,select{width:100%;padding:6px 8px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--ink);font:inherit}
.list{overflow:auto;flex:1}.item{padding:8px 12px;border-bottom:1px solid var(--line);cursor:pointer}
.item:hover{background:var(--chip)}.item.on{background:var(--chip);border-left:3px solid var(--acc);padding-left:9px}
.item .id{font-weight:600;font-size:12px;color:var(--mute)}.item .t{font-size:13px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
main{overflow:auto;padding:20px 24px;min-width:0}
h1{font-size:18px;margin:0 0 6px}.chips{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0 14px}
.chip{background:var(--chip);border-radius:20px;padding:2px 10px;font-size:12px;color:var(--mute)}
.box{background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:12px 14px;margin-bottom:12px}
.lbl{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--mute);margin-bottom:4px}
details summary{cursor:pointer;color:var(--acc)}pre{white-space:pre-wrap;font:12px/1.5 ui-monospace,Consolas,monospace;margin:6px 0 0}
.models{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0 12px}.models label{font-size:12px;background:var(--chip);padding:3px 8px;border-radius:6px;cursor:pointer}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:12px}
.ans h3{font-size:13px;margin:0 0 6px;display:flex;justify-content:space-between;gap:8px;align-items:baseline}
.ans .txt{white-space:pre-wrap;font-size:13px}.meta{font-size:11px;color:var(--mute);margin-top:8px;display:flex;gap:10px;flex-wrap:wrap}
.score{font-weight:700;border-radius:4px;padding:1px 6px;font-size:12px;color:#fff}.s2{background:var(--good)}.s1{background:var(--mid)}.s0{background:var(--bad)}
.why{font-size:12px;color:var(--mute);margin-top:6px;border-top:1px dashed var(--line);padding-top:6px}
.top{display:flex;justify-content:space-between;align-items:center;gap:8px}button{font:inherit;border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:6px;padding:4px 10px;cursor:pointer}
@media (max-width:760px){.wrap{grid-template-columns:1fr;height:auto}aside{max-height:45vh}main{padding:16px}}
</style></head><body>
<div class="wrap">
<aside><div class="filters">
<input id="q" placeholder="Soru ara…">
<select id="dav"><option value="">Tüm davranışlar</option></select>
<select id="sort"><option value="id">Sıra: soru no</option><option value="hakem">Sıra: hakem puanı (düşükten)</option><option value="fark">Sıra: modeller arası fark</option></select>
</div><div class="list" id="list"></div></aside>
<main id="main"></main></div>
<script>
const D=__DATA__;
const E=D.deneyler, Q=D.sorular; let cur=Q[0].id; let shown=new Set(E.map(e=>e.id));
const $=s=>document.querySelector(s);
const esc=s=>(s??"").toString().replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
const hk=q=>{const v=E.map(e=>q.yanitlar[e.id].hakem?.dogruluk).filter(x=>x!=null);return v.length?v.reduce((a,b)=>a+b,0)/v.length:null};
const fark=q=>{const v=E.map(e=>q.yanitlar[e.id].hakem?.dogruluk).filter(x=>x!=null);return v.length?Math.max(...v)-Math.min(...v):-1};
[...new Set(Q.map(q=>q.davranis))].forEach(d=>$("#dav").insertAdjacentHTML("beforeend",`<option>${d}</option>`));
function list(){const t=$("#q").value.toLowerCase(),dv=$("#dav").value,so=$("#sort").value;
 let L=Q.filter(q=>(!dv||q.davranis==dv)&&(!t||(q.soru+q.id).toLowerCase().includes(t)));
 if(so=="hakem")L.sort((a,b)=>(hk(a)??9)-(hk(b)??9)); if(so=="fark")L.sort((a,b)=>fark(b)-fark(a));
 $("#list").innerHTML=L.map(q=>{const h=hk(q);return `<div class="item ${q.id==cur?"on":""}" data-id="${q.id}"><div class="id">${q.id} · ${q.davranis}${h!=null?` · hakem ${h.toFixed(2)}`:""}</div><div class="t">${esc(q.soru)}</div></div>`}).join("");
 document.querySelectorAll(".item").forEach(el=>el.onclick=()=>{cur=el.dataset.id;list();show()})}
function show(){const q=Q.find(x=>x.id==cur);
 const hed=q.hedef.map(h=>`<div>• ${esc(h.baslik)} ${esc(h.madde||"")}${h.kanit?`<br><i>“${esc(h.kanit)}”</i>`:""}</div>`).join("")||"<div>(hedef belge yok)</div>";
 const ctx=q.baglam.map((c,i)=>`<details><summary>[${i+1}] ${esc(c.baslik)} ${esc(c.madde)} — skor ${c.skor.toFixed(3)}</summary><pre>${esc(c.metin)}</pre></details>`).join("");
 const ans=E.filter(e=>shown.has(e.id)).map(e=>{const a=q.yanitlar[e.id],h=a.hakem;
  return `<div class="box ans"><h3><span>${esc(e.ad)}</span>${h?`<span class="score s${Math.round(h.dogruluk)}">${h.dogruluk}/2</span>`:""}</h3>
  <div class="txt">${esc(a.yanit)}</div>
  <div class="meta"><span>sayı isabeti: ${a.sayi==null?"–":a.sayi.toFixed(2)}</span><span>anlamsal: ${a.anlamsal==null?"–":a.anlamsal.toFixed(3)}</span><span>${a.sure} sn · ${a.token} token</span>${a.ret?"<span>ret</span>":""}${h?`<span>sadakat ${h.sadakat} · davranış ${h.davranis}</span>`:""}</div>
  ${h?.gerekce?`<div class="why">Hakem: ${esc(h.gerekce)}</div>`:""}</div>`}).join("");
 $("#main").innerHTML=`<div class="top"><h1>${q.id}</h1><button id="th">Tema</button></div><div class="box"><div class="lbl">Soru</div>${esc(q.soru)}</div>
 <div class="chips"><span class="chip">${q.davranis}</span><span class="chip">birim: ${q.birim}</span>${q.bicim?`<span class="chip">${q.bicim}</span>`:""}<span class="chip">reranker top-1: ${q.skor.toFixed(3)}</span></div>
 <div class="box"><div class="lbl">Referans cevap</div>${esc(q.referans)}${q.link?`<div style="margin-top:6px">Beklenen bağlantı: ${esc(q.link)}</div>`:""}</div>
 <div class="box"><div class="lbl">Hedef belge ve kanıt</div>${hed}</div>
 <div class="box"><div class="lbl">Modele verilen bağlam (ilk 5 chunk)</div>${ctx}</div>
 <div class="lbl">Gösterilen modeller</div><div class="models">${E.map(e=>`<label><input type="checkbox" data-e="${e.id}" ${shown.has(e.id)?"checked":""} style="width:auto"> ${esc(e.ad)}</label>`).join("")}</div>
 <div class="grid">${ans}</div>`;
 document.querySelectorAll("[data-e]").forEach(c=>c.onchange=()=>{c.checked?shown.add(c.dataset.e):shown.delete(c.dataset.e);show()});
 $("#th").onclick=()=>{const r=document.documentElement;r.dataset.theme=r.dataset.theme=="dark"?"light":"dark"};}
["#q","#dav","#sort"].forEach(s=>$(s).oninput=list);
document.addEventListener("keydown",e=>{if(e.target.tagName=="INPUT")return;const ids=[...document.querySelectorAll(".item")].map(x=>x.dataset.id),i=ids.indexOf(cur);
 if(e.key=="ArrowDown"&&i<ids.length-1){cur=ids[i+1];list();show()} if(e.key=="ArrowUp"&&i>0){cur=ids[i-1];list();show()}});
list();show();
</script></body></html>"""

if __name__ == "__main__":
    main()
