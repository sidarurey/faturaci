"""Komut satırı: faturaci <klasör|zip> --vkn 1234567890"""
from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from datetime import date
from pathlib import Path

from . import __version__
from .disa_aktar import csv_yaz, html_yaz
from .excel import xlsx_yaz
from .okuyucu import Toplanan, dosyalari_oku
from .dogrula import vkn_gecerli
from .rapor import karsilastirma, rapor_olustur, tl, tutar_oku


def _tarih_mi(s: str) -> bool:
    try:
        date.fromisoformat(s)
        return True
    except ValueError:
        return False


def _aralikta(tarih: str, a) -> bool:
    if a.ay and not tarih.startswith(a.ay):
        return False
    if a.baslangic and tarih < a.baslangic:
        return False
    if a.bitis and tarih > a.bitis:
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["izle"]:
        kalan = argv[1:]
        aralik = 3.0
        if "--aralik" in kalan:
            i = kalan.index("--aralik")
            try:
                aralik = max(0.5, float(kalan[i + 1]))
            except (IndexError, ValueError):
                print("--aralik saniye olmalı, örn. --aralik 5", file=sys.stderr)
                return 2
            del kalan[i:i + 2]
        if "--json" in kalan or "--ac" in kalan:
            print("izle ile --json ve --ac kullanılamaz", file=sys.stderr)
            return 2
        main(kalan + ["--kontrol"])  # bağımsız değişkenleri bir kez doğrula, çıkış üretmeden
        kaynaklar = [k for k in kalan if not k.startswith("-") and Path(k).exists()]
        from .izle import izle
        print(f"İzleniyor: {', '.join(kaynaklar)} (her {aralik:g} sn, durdurmak için Ctrl+C)")
        izle(kaynaklar, lambda: main(kalan), aralik)
        return 0
    if argv[:1] == ["arayuz"]:
        ap = argparse.ArgumentParser(prog="faturaci arayuz", description="Sürükle-bırak yerel arayüzü açar.")
        ap.add_argument("--port", type=int, default=0, help="Dinlenecek port (varsayılan: boş bir port)")
        ap.add_argument("--tarayici-acma", action="store_true", help="Tarayıcıyı otomatik açma")
        b = ap.parse_args(argv[1:])
        from .arayuz import calistir
        calistir(b.port, not b.tarayici_acma)
        return 0
    p = argparse.ArgumentParser(
        prog="faturaci",
        description="e-Fatura / e-Arşiv XML'lerinden gelir-gider ve KDV raporu çıkarır. Tamamen çevrimdışı.",
    )
    p.add_argument("kaynak", nargs="+", help="XML dosyası, klasör veya .zip (birden fazla verilebilir)")
    p.add_argument("--vkn", required=True, help="Sizin VKN veya TCKN'niz (gelir/gider yönünü belirler)")
    p.add_argument("-o", "--cikti", default="faturaci-rapor", help="Çıktı klasörü (varsayılan: faturaci-rapor)")
    p.add_argument("--json", action="store_true", help="Özeti JSON olarak stdout'a yaz")
    p.add_argument("--ac", action="store_true", help="HTML raporu tarayıcıda aç")
    p.add_argument("--vkn-kontrolu-yok", action="store_true", help="VKN/TCKN sağlama kontrolünü atla")
    p.add_argument("--kategoriler", metavar="JSON", help='Kendi gider kategori kurallarınız: {"Kategori": ["kelime", ...]}')
    p.add_argument("--devreden", default="0", metavar="TL", help="İlk aydan önceki dönemden devreden KDV (son beyannamenizden)")
    p.add_argument("--ay", help="Yalnızca bu ay, örn. 2026-11")
    p.add_argument("--baslangic", help="Bu tarihten itibaren (YYYY-AA-GG)")
    p.add_argument("--bitis", help="Bu tarihe kadar, dahil (YYYY-AA-GG)")
    p.add_argument("--kontrol", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--version", action="version", version=f"faturaci {__version__}")
    a = p.parse_args(argv)

    if not a.vkn_kontrolu_yok and not vkn_gecerli(a.vkn):
        p.error(f"'{a.vkn}' geçerli bir VKN/TCKN değil (sağlama hanesi tutmuyor). Emin iseniz --vkn-kontrolu-yok ekleyin.")

    if a.kontrol:
        for k in a.kaynak:
            if not Path(k).exists():
                p.error(f"Bulunamadı: {k}")
        return 0

    toplanan = Toplanan()
    for k in a.kaynak:
        if not Path(k).exists():
            p.error(f"Bulunamadı: {k}")
        toplanan.ekle(dosyalari_oku(k))
    faturalar, hatalar = toplanan.faturalar, toplanan.hatalar

    for ad, deger in (("--baslangic", a.baslangic), ("--bitis", a.bitis)):
        if deger and not _tarih_mi(deger):
            p.error(f"{ad} YYYY-AA-GG biçiminde olmalı: {deger}")
    if a.ay and not _tarih_mi(a.ay + "-01"):
        p.error(f"--ay YYYY-AA biçiminde olmalı: {a.ay}")
    faturalar = [f for f in faturalar if _aralikta(f.tarih, a)]

    if not faturalar:
        print("Hiç fatura okunamadı." + (f" {len(hatalar)} hata:\n  " + "\n  ".join(hatalar) if hatalar else ""), file=sys.stderr)
        return 2

    from .kategori import Kategorileyici
    try:
        kat = Kategorileyici.dosyadan(a.kategoriler) if a.kategoriler else Kategorileyici()
    except ValueError as e:
        p.error(str(e))
    try:
        devreden = tutar_oku(a.devreden)
    except ValueError:
        p.error(f"--devreden sıfır ya da pozitif bir tutar olmalı: {a.devreden}")
    r = rapor_olustur(faturalar, a.vkn, kat, devreden=devreden, yanitlar=toplanan.yanitlar, baska=toplanan.baska)
    t = r.toplam

    if a.json:
        print(json.dumps({
            "vkn": r.vkn,
            "aylar": {k: {"gelir": str(v.gelir_matrah), "gider": str(v.gider_matrah),
                          "hesaplanan_kdv": str(v.hesaplanan_kdv), "indirilecek_kdv": str(v.indirilecek_kdv),
                          "tevkifat": str(v.tevkifat), "net_kdv": str(v.net_kdv),
                          "onceki_devir": str(v.onceki_devir), "odenecek_kdv": str(v.odenecek_kdv),
                          "devreden_kdv": str(v.devreden_kdv), "kdv2": str(v.kdv2), "fatura": v.fatura_sayisi}
                      for k, v in r.aylar.items()},
            "mukerrer": [b.kaynak for _, b in r.mukerrer],
            "doviz": [f.no for f in r.doviz],
            "reddedilen": [f.no for f, _ in r.reddedilen],
            "fatura_olmayan": {b.kaynak: b.tur for b in r.baska},
            "diger_vergiler": [{"yon": y, "vergi": ad, "tutar": str(t)} for (y, ad), t in r.diger_vergiler.items()],
            "ilgisiz": [f.no for f in r.ilgisiz],
            "ceyrekler": {k["donem"]: {"gelir": str(k["ozet"].gelir_matrah), "gider": str(k["ozet"].gider_matrah),
                                       "kar": str(k["ozet"].kar),
                                       "degisim_onceki_ceyrek": {a: (None if v is None else str(v)) for a, v in k["onceki"].items() if a != "donem"},
                                       "degisim_gecen_yil": {a: (None if v is None else str(v)) for a, v in k["gecen_yil"].items() if a != "donem"}}
                          for k in karsilastirma(r)},
            "gider_kategorileri": {k: str(v) for k, v in r.kategoriler.items()},
            "tutarsiz": {f.no: sorun for f, sorun in r.tutarsiz},
            "kdv_oranlari": [{"yon": y, "oran": str(o), "matrah": str(m), "kdv": str(k)}
                             for (y, o), (m, k) in r.oranlar.items()],
            "hatalar": hatalar,
        }, ensure_ascii=False, indent=2))
        return 0

    cikti = Path(a.cikti)
    cikti.mkdir(parents=True, exist_ok=True)
    html_yol = cikti / "rapor.html"
    html_yaz(r, html_yol, hatalar)
    ilgili = [f for f in faturalar if a.vkn in (f.satici_vkn, f.alici_vkn)]
    csv_yaz(ilgili, a.vkn, cikti / "faturalar.csv")
    xlsx_yaz(r, cikti / "rapor.xlsx", hatalar)

    print(f"{len(faturalar)} fatura okundu, {t.fatura_sayisi} tanesi hesaba katıldı.")
    print(f"  Gelir  : {tl(t.gelir_matrah):>20}")
    print(f"  Gider  : {tl(t.gider_matrah):>20}")
    print(f"  Kâr    : {tl(t.kar):>20}")
    print(f"  KDV    : {tl(t.odenecek_kdv):>20}  (ödenecek, tahmini; sonraki aya devreden {tl(t.devreden_kdv)})")
    if t.kdv2:
        print(f"  KDV2   : {tl(t.kdv2):>20}  (tevkif ettiğiniz, 2 No.lu beyanname)")
    uyari = len(r.mukerrer) + len(r.doviz) + len(r.ilgisiz) + len(r.reddedilen) + len(r.tutarsiz) + len(hatalar)
    if uyari:
        print(f"  ⚠ {uyari} uyarı var — rapordaki 'Kontroller' bölümüne bakın.")
    if r.baska:
        print(f"  {len(r.baska)} belge fatura değil (irsaliye, yanıt vb.), atlandı.")
    print(f"Rapor: {html_yol.resolve()}")
    print(f"Excel: {(cikti / 'rapor.xlsx').resolve()}")
    if a.ac:
        webbrowser.open(html_yol.resolve().as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
