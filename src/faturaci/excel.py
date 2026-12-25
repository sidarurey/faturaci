"""Bağımlılıksız, çok sayfalı .xlsx yazıcı (Office Open XML).

Sayılar gerçek sayı hücresi olarak yazılır; Excel'de toplanabilir, süzülebilir.
"""
from __future__ import annotations

import zipfile
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from .rapor import Rapor, karsilastirma

# stil 0: normal, 1: kalın başlık, 2: #.##0,00 para
_STILLER = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFE8EEF4"/></patternFill></fill></fills>
<borders count="1"><border/></borders>
<cellStyleXfs count="1"><xf/></cellStyleXfs>
<cellXfs count="3"><xf/><xf fontId="1" fillId="2" applyFont="1" applyFill="1"/><xf numFmtId="164" applyNumberFormat="1"/></cellXfs>
</styleSheet>"""


def _sutun(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, k = divmod(i - 1, 26)
        s = chr(65 + k) + s
    return s


def _sayfa(satirlar: list[list]) -> str:
    xml = []
    for r, satir in enumerate(satirlar, 1):
        hucreler = []
        for c, v in enumerate(satir):
            ref = f"{_sutun(c)}{r}"
            if isinstance(v, (Decimal, int, float)) and not isinstance(v, bool):
                hucreler.append(f'<c r="{ref}" s="2"><v>{v}</v></c>')
            elif v is not None and v != "":
                stil = ' s="1"' if r == 1 else ""
                hucreler.append(f'<c r="{ref}" t="inlineStr"{stil}><is><t>{escape(str(v))}</t></is></c>')
        xml.append(f'<row r="{r}">{"".join(hucreler)}</row>')
    genislik = max((len(s) for s in satirlar), default=1)
    cols = "".join(f'<col min="{i+1}" max="{i+1}" width="{18 if i else 14}" customWidth="1"/>' for i in range(genislik))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/></sheetView></sheetViews>'
            f'<cols>{cols}</cols><sheetData>{"".join(xml)}</sheetData>'
            + (f'<autoFilter ref="A1:{_sutun(genislik - 1)}{len(satirlar)}"/>' if len(satirlar) > 1 else "")
            + '</worksheet>')


def xlsx_yaz(r: Rapor, hedef: Path, hatalar: list[str]) -> None:
    ozet = [["Ay", "Gelir", "Gider", "Kâr", "Hesaplanan KDV", "Tevkifat", "İndirilecek KDV",
             "Önceki aydan devir", "Ödenecek KDV", "Devreden KDV", "2 No.lu KDV", "Fatura"]]
    for a in list(r.aylar.values()) + [r.toplam]:
        ozet.append([a.ay, a.gelir_matrah, a.gider_matrah, a.kar, a.hesaplanan_kdv, a.tevkifat,
                     a.indirilecek_kdv, a.onceki_devir if a.ay != "TOPLAM" else None,
                     a.odenecek_kdv, a.devreden_kdv, a.kdv2, a.fatura_sayisi])

    ceyrek = [["Dönem", "Gelir", "Gider", "Kâr", "Hesaplanan KDV", "İndirilecek KDV", "Fatura",
               "Gelir değişimi % (önceki çeyrek)", "Kâr değişimi % (önceki çeyrek)", "Gelir değişimi % (geçen yıl)"]]
    for k in karsilastirma(r):
        a = k["ozet"]
        ceyrek.append([a.ay, a.gelir_matrah, a.gider_matrah, a.kar, a.hesaplanan_kdv, a.indirilecek_kdv, a.fatura_sayisi,
                       k["onceki"]["gelir"], k["onceki"]["kar"], k["gecen_yil"]["gelir"]])

    kategori = [["Gider kategorisi", "Matrah (TL)"]] + [[k, v] for k, v in r.kategoriler.items()]

    oranlar = [["Yön", "KDV oranı (%) / diğer vergi", "Matrah", "Vergi"]]
    for (yon, oran), (m, k) in r.oranlar.items():
        oranlar.append(["Satış" if yon == "gelir" else "Alış", oran, m, k])
    for (yon, ad), t in r.diger_vergiler.items():
        oranlar.append(["Satış" if yon == "gelir" else "Alış", ad, None, t])

    fat = [["Tarih", "Fatura No", "ETTN", "Yön", "Tip", "Karşı taraf", "VKN/TCKN", "Para birimi", "Kur",
            "Matrah (TL)", "KDV (TL)", "Tevkifat (TL)", "Ödenecek (TL)", "Kategori", "Dosya"]]
    for f, yon in sorted(r.islenen, key=lambda x: x[0].tarih):
        gelir = yon == "gelir"
        isaret = f.isaret
        karsi_vkn, karsi_ad = f.karsi_taraf(r.vkn)
        fat.append([f.tarih, f.no, f.ettn, "Gelir" if gelir else "Gider", f.tip,
                    karsi_ad, karsi_vkn,
                    f.para_birimi, f.kur, isaret * f.tl(f.matrah), isaret * f.tl(f.kdv),
                    isaret * f.tl(f.tevkif_edilen_kdv), isaret * f.tl(f.odenecek),
                    r.fatura_kategori.get(id(f), ""), f.kaynak])

    uyari = [["Tür", "Fatura", "Açıklama"]]
    uyari += [["Mükerrer", b.no, f"{a.kaynak} ile aynı"] for a, b in r.mukerrer]
    uyari += [["Reddedildi", f.no, y.aciklama or "alıcı reddetti, hesaba katılmadı"] for f, y in r.reddedilen]
    uyari += [["Fatura değil", "", f"{b.tur}: {b.kaynak}"] for b in r.baska]
    uyari += [["Kursuz döviz", f.no, f"{f.odenecek} {f.para_birimi} TL toplamına katılmadı"] for f in r.doviz]
    uyari += [["Tutarsız", f.no, "; ".join(s)] for f, s in r.tutarsiz]
    uyari += [["İlgisiz", f.no, f.kaynak] for f in r.ilgisiz]
    uyari += [["Okunamadı", "", h] for h in hatalar]

    sayfalar = [("Özet", ozet), ("Çeyrekler", ceyrek), ("KDV Oranları", oranlar), ("Gider Kategorileri", kategori), ("Faturalar", fat), ("Uyarılar", uyari)]
    with zipfile.ZipFile(hedef, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(1, len(sayfalar) + 1))
                   + '</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                   '</Relationships>')
        z.writestr("xl/workbook.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{escape(ad)}" sheetId="{i}" r:id="rId{i}"/>' for i, (ad, _) in enumerate(sayfalar, 1))
                   + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, len(sayfalar) + 1))
                   + f'<Relationship Id="rId{len(sayfalar)+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                   '</Relationships>')
        z.writestr("xl/styles.xml", _STILLER)
        for i, (_, satirlar) in enumerate(sayfalar, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sayfa(satirlar))
