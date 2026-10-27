# Ara_Proje

RAG ve dil modeli destekli öğrenci işleri chatbot'u.

## Veri seti hazırlama

```
pip install -r requirements.txt

python scripts/scrape_sss.py       # SSS -> veriseti/.../sikca sorulan sorular/sss.{txt,jsonl}
python scripts/scrape_site.py      # bilgilendirmeler, iş akışları, akademik takvim, iletişim... + veriseti/kaynaklar.json
python scripts/scrape_fbe_elk.py   # fbe.yildiz.edu.tr (lisansüstü) ve elk.yildiz.edu.tr sayfaları, ekleri, SSS
python scripts/scrape_erasmus.py   # erasmus.yildiz.edu.tr öğrenci hareketliliği sayfaları ve ekleri
python scripts/scrape_ce.py        # ce için elle indirilen belgeleri kaydeder + proje sitesi (Google Sites)
python scripts/prepare_office.py   # .doc/.xls/.htm -> .docx/.xlsx, otomatik numaralandırmayı metne gömer (Windows + MS Office)
python scripts/convert.py          # hepsi -> veriseti/islenmis/belgeler.jsonl
python scripts/build_link_tree.py  # sitelerin link ağacı -> veriseti/linkler.json
```

Mevzuat dosyaları (`veriseti/ogi.yildiz.edu.tr/mevzuat/`) https://ogi.yildiz.edu.tr/mevzuat adresinden elle indirilmiştir.

`belgeler.jsonl` her satırda bir belge içerir: `metin` alanında belgenin tamamı (tablolar
markdown tablo olarak), `tablolar` alanında veri tablolarının yapısal hâli ve kaynak
gösterimi için `kaynak_url`, `belge_kodu`, `revizyon_tarihi` gibi metadata.
SSS bilgi tabanına dahil edilmez; SFT ve test seti için ayrı tutulur.
