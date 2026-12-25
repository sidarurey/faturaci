"""CSV ve tek dosyalık HTML rapor üretimi (dış bağımlılık yok, çevrimdışı açılır)."""
from __future__ import annotations

import csv
import html
from collections import Counter
from decimal import Decimal
from pathlib import Path

from .okuyucu import Fatura
from .rapor import Rapor, karsilastirma, tl, yuzde


def csv_yaz(faturalar: list[Fatura], vkn: str, hedef: Path) -> None:
    with open(hedef, "w", newline="", encoding="utf-8-sig") as f:  # BOM: Excel Türkçe karakterleri doğru açsın
        w = csv.writer(f, delimiter=";")
        w.writerow(["Tarih", "Fatura No", "ETTN", "Yön", "Tip", "Karşı Taraf", "VKN/TCKN",
                    "Matrah", "KDV", "Tevkifat", "Ödenecek", "Para Birimi", "Dosya"])
        for x in sorted(faturalar, key=lambda x: x.tarih):
            gelir = x.yon(vkn) == "gelir"
            karsi_vkn, karsi_ad = x.karsi_taraf(vkn)
            w.writerow([
                x.tarih, x.no, x.ettn, "Gelir" if gelir else "Gider", x.tip,
                karsi_ad, karsi_vkn,
                *(_virgul(x.isaret * t) for t in (x.matrah, x.kdv, x.tevkif_edilen_kdv, x.odenecek)),
                x.para_birimi, x.kaynak,
            ])


def _virgul(d: Decimal) -> str:
    return f"{d:.2f}".replace(".", ",")


def _cubuk_grafik(r: Rapor) -> str:
    aylar = list(r.aylar.values())
    if not aylar:
        return "<p class='bos'>Grafik için veri yok.</p>"
    en_buyuk = max([max(a.gelir_matrah, a.gider_matrah) for a in aylar] + [Decimal(1)])
    gen, yuk, sol, alt = 760, 260, 10, 30
    grup = (gen - sol) / len(aylar)
    cubuk = min(28, grup / 2.6)
    parcalar = []
    for i, a in enumerate(aylar):
        x = sol + i * grup + grup / 2
        for j, (deger, sinif, ad) in enumerate(((a.gelir_matrah, "gelir", "Gelir"), (a.gider_matrah, "gider", "Gider"))):
            h = float(max(deger, Decimal(0)) / en_buyuk) * (yuk - alt - 10)
            cx = x - cubuk - 1 + j * (cubuk + 2)
            parcalar.append(
                f"<rect class='{sinif}' x='{cx:.1f}' y='{yuk - alt - h:.1f}' width='{cubuk:.1f}' height='{h:.1f}' rx='3'>"
                f"<title>{a.ay} {ad}: {tl(deger)}</title></rect>"
            )
        parcalar.append(f"<text x='{x:.1f}' y='{yuk - 10}' text-anchor='middle'>{a.ay}</text>")
    return (f"<svg viewBox='0 0 {gen} {yuk}' role='img' aria-label='Aylık gelir ve gider'>"
            f"<line x1='0' x2='{gen}' y1='{yuk - alt}' y2='{yuk - alt}' class='eksen'/>{''.join(parcalar)}</svg>")


def _tablo_satir(hucreler: list[str], baslik=False) -> str:
    t = "th" if baslik else "td"
    return "<tr>" + "".join(f"<{t}>{h}</{t}>" for h in hucreler) + "</tr>"


def _oran_tablosu(r: Rapor) -> str:
    if not r.oranlar:
        return "<p class='bos'>KDV satırı yok.</p>"
    satirlar = "".join(
        _tablo_satir(["Satış (hesaplanan)" if yon == "gelir" else "Alış (indirilecek)", f"%{oran}", tl(m), tl(k)])
        for (yon, oran), (m, k) in r.oranlar.items()
    )
    tablo = "<table class='duz'>" + _tablo_satir(["Yön", "Oran", "Matrah", "KDV"], True) + satirlar + "</table>"
    if r.diger_vergiler:
        tablo += ("<table class='duz' style='margin-top:16px'>" + _tablo_satir(["Diğer vergiler", "Yön", "Tutar"], True)
                  + "".join(_tablo_satir([html.escape(ad), "Satış" if yon == "gelir" else "Alış", tl(t)])
                            for (yon, ad), t in r.diger_vergiler.items())
                  + "</table><p class='bos' style='margin-top:8px;font-size:13px'>Bu vergiler gelir ve gider tutarlarına "
                  "dahil değildir; gider yazılıp yazılamayacağı vergiye göre değişir.</p>")
    return tablo


def _fatura_listesi(r: Rapor) -> str:
    e = html.escape
    satirlar = []
    for f, yon in sorted(r.islenen, key=lambda x: x[0].tarih, reverse=True):
        karsi = f.karsi_taraf(r.vkn)[1]
        satirlar.append(
            f"<tr data-yon='{yon}'><td>{e(f.tarih)}</td><td>{e(f.no)}</td><td><span class='rozet {yon}'>"
            f"{'Gelir' if yon == 'gelir' else 'Gider'}</span> {e(f.tip)}</td><td class='sol'>{e(karsi)}</td>"
            + "".join(f"<td>{tl(f.isaret * f.tl(t))}</td>" for t in (f.matrah, f.kdv, f.odenecek)) + "</tr>"
        )
    return (
        "<div class='araclar'><input id='ara' type='search' placeholder='Ara: fatura no, firma, tarih…' aria-label='Faturalarda ara'>"
        "<select id='yon' aria-label='Yön'><option value=''>Tümü</option><option value='gelir'>Gelir</option>"
        "<option value='gider'>Gider</option></select></div>"
        "<table id='liste' class='duz'>"
        + _tablo_satir(["Tarih", "No", "Tür", "Karşı taraf", "Matrah", "KDV", "Ödenecek"], True)
        + "".join(satirlar) + "</table>"
        "<script>(()=>{const a=document.getElementById('ara'),y=document.getElementById('yon');"
        "const f=()=>{const q=a.value.toLocaleLowerCase('tr');for(const t of document.querySelectorAll('#liste tr[data-yon]'))"
        "t.hidden=!(t.textContent.toLocaleLowerCase('tr').includes(q)&&(!y.value||t.dataset.yon===y.value))};"
        "a.oninput=f;y.onchange=f})()</script>"
    )


def _ceyrek_tablosu(r: Rapor) -> str:
    c = r.ceyrekler
    if not c:
        return "<p class='bos'>Kayıt yok.</p>"
    def hucre(deger: str, d) -> str:
        if d is None:
            return deger
        sinif = "arti" if d >= 0 else "eksi"
        return f"{deger}<br><small class='{sinif}' title='önceki çeyreğe göre'>{yuzde(d)}</small>"

    satirlar = []
    for k in karsilastirma(r):
        a, o, g = k["ozet"], k["onceki"], k["gecen_yil"]
        yil = f" · geçen yıl {yuzde(g['gelir'])}" if g["gelir"] is not None else ""
        satirlar.append(_tablo_satir([f"{a.ay}<br><small>{yil.strip(' ·')}</small>" if yil else a.ay,
                                      hucre(tl(a.gelir_matrah), o["gelir"]), hucre(tl(a.gider_matrah), o["gider"]),
                                      hucre(tl(a.kar), o["kar"])]))
    return ("<table class='duz'>" + _tablo_satir(["Dönem", "Gelir", "Gider", "Kâr"], True) + "".join(satirlar)
            + "</table><p class='bos' style='margin-top:8px;font-size:13px'>Kâr, faturalı gelir ve giderden hesaplanır; "
            "amortisman, maaş ve faturasız giderler dahil değildir.</p>")


def _kategori_cubuklari(r: Rapor) -> str:
    if not r.kategoriler:
        return "<p class='bos'>Gider yok.</p>"
    toplam = sum(r.kategoriler.values()) or Decimal(1)
    satir = []
    for ad, deger in r.kategoriler.items():
        oran = max(Decimal(0), deger / toplam * 100)
        satir.append(f"<div class='kat'><div><span>{html.escape(ad)}</span><b>{tl(deger)}</b></div>"
                     f"<i style='width:{oran:.1f}%'></i></div>")
    return "".join(satir)


def html_yaz(r: Rapor, hedef: Path, hatalar: list[str]) -> None:
    e = html.escape
    t = r.toplam
    ay_satirlari = "".join(
        _tablo_satir([a.ay, tl(a.gelir_matrah), tl(a.gider_matrah), tl(a.kar), tl(a.hesaplanan_kdv),
                      tl(a.tevkifat), tl(a.indirilecek_kdv),
                      f"<b class='{'eksi' if a.odenecek_kdv > 0 else ''}'>{tl(a.odenecek_kdv)}</b>", tl(a.devreden_kdv),
                      tl(a.kdv2), str(a.fatura_sayisi)])
        for a in list(r.aylar.values()) + [t]
    )

    def ilk10(d: dict) -> str:
        if not d:
            return "<p class='bos'>Kayıt yok.</p>"
        return "<table>" + "".join(_tablo_satir([e(k), tl(v)]) for k, v in list(d.items())[:10]) + "</table>"

    uyarilar = []
    for a, b in r.mukerrer:
        uyarilar.append(f"Mükerrer fatura: <b>{e(a.no)}</b> ({e(a.kaynak)} ve {e(b.kaynak)}) — yalnızca bir kez sayıldı.")
    for f, y in r.reddedilen:
        uyarilar.append(f"Alıcı reddetti, hesaba katılmadı: <b>{e(f.no)}</b> {e(y.aciklama)}")
    for f in r.doviz:
        uyarilar.append(f"Döviz faturası TL toplamına katılmadı: <b>{e(f.no)}</b> {f.odenecek} {e(f.para_birimi)}")
    for f in r.kurla_cevrilen:
        uyarilar.append(f"Döviz faturası faturadaki kurla çevrildi: <b>{e(f.no)}</b> {f.odenecek} {e(f.para_birimi)} × {f.kur} = {tl(f.tl(f.odenecek))}")
    for f in r.ilgisiz:
        uyarilar.append(f"VKN {e(r.vkn)} bu faturada yok, atlandı: <b>{e(f.no)}</b> ({e(f.kaynak)})")
    for f, sorunlar in r.tutarsiz:
        uyarilar.append(f"Tutarsız fatura <b>{e(f.no)}</b>: " + "; ".join(e(x) for x in sorunlar))
    if r.baska:
        turler = Counter(b.tur for b in r.baska)
        uyarilar.append("Fatura olmayan belgeler atlandı: " + ", ".join(f"{n} {e(t)}" for t, n in turler.items()))
    uyarilar += [f"Okunamadı: {e(h)}" for h in hatalar]
    uyari_html = ("<ul class='uyari'>" + "".join(f"<li>{u}</li>" for u in uyarilar) + "</ul>") if uyarilar \
        else "<p class='bos'>Sorun bulunmadı. ✓</p>"

    kartlar = [("Toplam gelir", t.gelir_matrah, ""), ("Toplam gider", t.gider_matrah, ""),
               ("Kâr (KDV hariç)", t.kar, "arti" if t.kar >= 0 else "eksi"),
               ("Ödenecek KDV (tahmini)", t.odenecek_kdv, "eksi" if t.odenecek_kdv > 0 else "")]
    if t.devreden_kdv:
        kartlar.append(("Sonraki aya devreden KDV", t.devreden_kdv, "arti"))
    if t.kdv2:
        kartlar.append(("2 No.lu KDV (tevkif ettiğiniz)", t.kdv2, "eksi"))
    kart_html = "".join(f"<div class='kart'><span>{a}</span><strong class='{s}'>{tl(v)}</strong></div>" for a, v, s in kartlar)

    sayfa = f"""<!DOCTYPE html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Faturacı Raporu — {e(r.vkn)}</title>
<style>
:root{{--bg:#f6f7f9;--kart:#fff;--yazi:#1c2430;--soluk:#677385;--gelir:#2f7d5b;--gider:#c2573a;--cizgi:#e3e6eb}}
@media(prefers-color-scheme:dark){{:root{{--bg:#12161c;--kart:#1b2129;--yazi:#e6e9ee;--soluk:#97a2b3;--cizgi:#2a323d}}}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--yazi)}}
main{{max-width:1280px;margin:0 auto;padding:32px 20px}}h1{{margin:0 0 4px;font-size:26px}}h2{{font-size:17px;margin:32px 0 12px}}
.alt{{color:var(--soluk);margin:0 0 24px}}.kartlar{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}}
.kart,section.kutu{{background:var(--kart);border:1px solid var(--cizgi);border-radius:12px;padding:16px}}
.kart span{{color:var(--soluk);font-size:13px;display:block}}.kart strong{{font-size:22px;font-variant-numeric:tabular-nums}}
.arti{{color:var(--gelir)}}.eksi{{color:var(--gider)}}table{{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}}
th,td{{padding:7px 8px;border-bottom:1px solid var(--cizgi);text-align:right;white-space:nowrap}}th:first-child,td:first-child{{text-align:left}}
th{{color:var(--soluk);font-weight:600;font-size:13px}}tr:last-child td{{font-weight:700;border-bottom:0}}
.ikili{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}@media(max-width:720px){{.ikili{{grid-template-columns:1fr}}}}.tablo{{overflow-x:auto}}.ikili>*{{min-width:0}}
.ikili table tr:last-child td,table.duz tr:last-child td{{font-weight:400}}svg{{width:100%;height:auto}}svg text{{fill:var(--soluk);font-size:11px}}
rect.gelir{{fill:var(--gelir)}}rect.gider{{fill:var(--gider)}}.eksen{{stroke:var(--cizgi)}}
.lejant span{{display:inline-flex;align-items:center;gap:6px;margin-right:16px;color:var(--soluk);font-size:13px}}
.lejant i{{width:10px;height:10px;border-radius:2px;display:inline-block}}.uyari{{margin:0;padding-left:20px}}.uyari li{{margin:4px 0}}
.bos{{color:var(--soluk);margin:0}}.kat{{margin:0 0 10px}}.kat div{{display:flex;justify-content:space-between;font-size:14px}}.kat b{{font-variant-numeric:tabular-nums;font-weight:600}}.kat i{{display:block;height:6px;border-radius:3px;background:var(--gider);margin-top:4px;opacity:.8}}td.sol{{text-align:left;white-space:normal}}
.araclar{{display:flex;gap:8px;margin-bottom:12px}}.araclar input,.araclar select{{font:inherit;padding:7px 10px;border:1px solid var(--cizgi);border-radius:8px;background:var(--bg);color:var(--yazi)}}
.araclar input{{flex:1}}.rozet{{font-size:12px;padding:1px 7px;border-radius:99px;color:#fff}}.rozet.gelir{{background:var(--gelir)}}.rozet.gider{{background:var(--gider)}}
@media print{{.araclar{{display:none}}body{{background:#fff}}}}footer{{color:var(--soluk);font-size:12px;margin-top:32px}}
</style></head><body><main>
<h1>Gelir · Gider · KDV Özeti</h1>
<p class="alt">VKN/TCKN {e(r.vkn)} · {t.fatura_sayisi} fatura · {e(', '.join([next(iter(r.aylar), '—'), next(reversed(r.aylar), '—')]))}</p>
<div class="kartlar">{kart_html}</div>
<h2>Aylık gelir ve gider</h2>
<section class="kutu"><div class="lejant"><span><i style="background:var(--gelir)"></i>Gelir</span><span><i style="background:var(--gider)"></i>Gider</span></div>{_cubuk_grafik(r)}</section>
<h2>Aylık döküm</h2>
<section class="kutu tablo"><table>{_tablo_satir(['Ay','Gelir','Gider','Kâr','Hesaplanan KDV','Tevkifat','İndirilecek KDV','Ödenecek KDV','Devreden KDV','2 No.lu KDV','Fatura'], True)}{ay_satirlari}</table></section>
<h2>KDV oranlarına göre döküm</h2>
<section class="kutu tablo">{_oran_tablosu(r)}</section>
<div class="ikili"><div><h2>Çeyreklik özet (geçici vergi dönemleri)</h2>
<section class="kutu tablo">{_ceyrek_tablosu(r)}</section></div>
<div><h2>Gider kategorileri</h2><section class="kutu">{_kategori_cubuklari(r)}</section></div></div>
<div class="ikili"><div><h2>En büyük müşteriler</h2><section class="kutu">{ilk10(r.musteriler)}</section></div>
<div><h2>En büyük tedarikçiler</h2><section class="kutu">{ilk10(r.tedarikciler)}</section></div></div>
<h2>Faturalar</h2>
<section class="kutu tablo">{_fatura_listesi(r)}</section>
<h2>Kontroller ve uyarılar</h2><section class="kutu">{uyari_html}</section>
<footer>Faturacı ile bilgisayarınızda üretildi; hiçbir veri dışarı gönderilmedi. Ödenecek KDV bir tahmindir:
istisnalar, KKEG ve beyanname düzeltmeleri hesaba katılmaz; tevkif ettiğiniz KDV'nin 2 No.lu beyannameyle zamanında ödendiği varsayılır. Beyan için mali müşavirinize danışın.</footer>
</main></body></html>"""
    hedef.write_text(sayfa, encoding="utf-8")
