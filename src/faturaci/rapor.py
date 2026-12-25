"""Faturalardan aylık gelir/gider ve KDV özeti üretir."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Iterable

from .dogrula import fatura_denetle, sade_oran
from .kategori import Kategorileyici
from .okuyucu import BaskaBelge, Fatura, UygulamaYaniti

SIFIR = Decimal(0)


@dataclass
class AyOzeti:
    ay: str
    gelir_matrah: Decimal = SIFIR
    gider_matrah: Decimal = SIFIR
    hesaplanan_kdv: Decimal = SIFIR  # satışlarda tahsil edilen
    indirilecek_kdv: Decimal = SIFIR  # alışlardaki KDV (bizim tevkif ettiğimiz kısım dahil)
    kdv2: Decimal = SIFIR  # alışlarda bizim tevkif ettiğimiz, 2 No.lu beyannameyle ödenecek KDV
    tevkifat: Decimal = SIFIR  # alıcı tarafından tevkif edilen (satışlarımızda)
    fatura_sayisi: int = 0
    onceki_devir: Decimal = SIFIR  # önceki aydan gelen devreden KDV
    odenecek_kdv: Decimal = SIFIR  # devir düşüldükten sonra 1 No.lu beyanname tahmini
    devreden_kdv: Decimal = SIFIR  # sonraki aya kalan

    @property
    def net_kdv(self) -> Decimal:
        """Yalnızca bu ayın farkı; önceki aydan devir hariç."""
        return self.hesaplanan_kdv - self.tevkifat - self.indirilecek_kdv

    @property
    def kar(self) -> Decimal:
        return self.gelir_matrah - self.gider_matrah


@dataclass
class Rapor:
    vkn: str
    aylar: dict[str, AyOzeti] = field(default_factory=dict)
    tedarikciler: dict[str, Decimal] = field(default_factory=dict)
    musteriler: dict[str, Decimal] = field(default_factory=dict)
    ilgisiz: list[Fatura] = field(default_factory=list)  # VKN'yi içermeyenler
    mukerrer: list[tuple[Fatura, Fatura]] = field(default_factory=list)
    doviz: list[Fatura] = field(default_factory=list)
    kategoriler: dict[str, Decimal] = field(default_factory=dict)
    fatura_kategori: dict[int, str] = field(default_factory=dict)  # id(fatura) -> kategori
    reddedilen: list[tuple[Fatura, UygulamaYaniti]] = field(default_factory=list)
    baska: list[BaskaBelge] = field(default_factory=list)
    diger_vergiler: dict[tuple[str, str], Decimal] = field(default_factory=dict)  # (yön, vergi adı) -> tutar
    kurla_cevrilen: list[Fatura] = field(default_factory=list)
    tutarsiz: list[tuple[Fatura, list[str]]] = field(default_factory=list)
    islenen: list[tuple[Fatura, str]] = field(default_factory=list)  # (fatura, "gelir"|"gider")
    # (yön, oran) -> [matrah, kdv]; KDV beyannamesindeki oran bazlı satırlar için
    oranlar: dict[tuple[str, Decimal], list[Decimal]] = field(default_factory=dict)

    @property
    def ceyrekler(self) -> dict[str, AyOzeti]:
        """Geçici vergi dönemleri: Ç1 Ocak-Mart, Ç2 Nisan-Haziran, Ç3 Temmuz-Eylül, Ç4 Ekim-Aralık."""
        c: dict[str, AyOzeti] = {}
        for a in self.aylar.values():
            if len(a.ay) != 7:
                continue
            ad = f"{a.ay[:4]}-Ç{(int(a.ay[5:]) - 1) // 3 + 1}"
            t = c.setdefault(ad, AyOzeti(ay=ad))
            for alan in ("gelir_matrah", "gider_matrah", "hesaplanan_kdv", "indirilecek_kdv", "tevkifat", "kdv2", "fatura_sayisi"):
                setattr(t, alan, getattr(t, alan) + getattr(a, alan))
        return c

    @property
    def toplam(self) -> AyOzeti:
        t = AyOzeti(ay="TOPLAM")
        for a in self.aylar.values():
            t.gelir_matrah += a.gelir_matrah
            t.gider_matrah += a.gider_matrah
            t.hesaplanan_kdv += a.hesaplanan_kdv
            t.indirilecek_kdv += a.indirilecek_kdv
            t.tevkifat += a.tevkifat
            t.kdv2 += a.kdv2
            t.odenecek_kdv += a.odenecek_kdv
            t.devreden_kdv = a.devreden_kdv  # toplanmaz: son ayın devri geçerlidir
            t.fatura_sayisi += a.fatura_sayisi
        return t


def rapor_olustur(faturalar: list[Fatura], vkn: str, kategorileyici: Kategorileyici | None = None,
                  devreden: Decimal = SIFIR, yanitlar: Iterable[UygulamaYaniti] = (),
                  baska: Iterable[BaskaBelge] = ()) -> Rapor:
    r = Rapor(vkn=vkn, baska=list(baska))
    retler = [y for y in yanitlar if y.kod == "RED"]
    kat = kategorileyici or Kategorileyici()
    kats: dict[str, Decimal] = defaultdict(Decimal)
    gorulen: dict[str, Fatura] = {}
    ted: dict[str, Decimal] = defaultdict(Decimal)
    mus: dict[str, Decimal] = defaultdict(Decimal)

    for f in sorted(faturalar, key=lambda x: (x.tarih, x.no)):
        anahtar = f.ettn or f"{f.satici_vkn}/{f.no}"
        if anahtar in gorulen:
            r.mukerrer.append((gorulen[anahtar], f))
            continue
        gorulen[anahtar] = f

        yon = f.yon(vkn)
        if yon is None:
            r.ilgisiz.append(f)
            continue
        # Yanıt faturayı ETTN'siyle ya da numarasıyla gösterir. Numara tek başına yetmez: başka firmanın
        # aynı numaralı faturasıyla karışmaması için yanıtı verenin faturanın alıcısı olması aranır.
        ret = next((y for y in retler if y.gonderen_vkn == f.alici_vkn
                    and y.belge.lower() in (f.ettn.lower(), f.no.lower())), None)
        if ret:
            r.reddedilen.append((f, ret))
            continue
        if f.para_birimi not in ("TRY", "TL", "TRL"):
            if f.kur == 1:
                # Faturada kur yok: TL toplamına katmıyoruz, ayrıca listelenir.
                r.doviz.append(f)
                continue
            r.kurla_cevrilen.append(f)

        sorunlar = fatura_denetle(f)
        if sorunlar:
            r.tutarsiz.append((f, sorunlar))
        r.islenen.append((f, yon))
        isaret = f.isaret
        karsi_vkn, karsi_ad = f.karsi_taraf(vkn)
        ay = f.tarih[:7] or "tarihsiz"
        a = r.aylar.setdefault(ay, AyOzeti(ay=ay))
        a.fatura_sayisi += 1
        for v in f.vergiler:
            if v.kod != "0015":
                if v.tutar:
                    k = (yon, v.ad or v.kod)
                    r.diger_vergiler[k] = r.diger_vergiler.get(k, SIFIR) + isaret * f.tl(v.tutar)
            else:
                k = r.oranlar.setdefault((yon, sade_oran(v.oran)), [SIFIR, SIFIR])
                k[0] += isaret * f.tl(v.matrah)
                k[1] += isaret * (SIFIR if f.kdv_tahsil_edilmedi else f.tl(v.tutar))
        if yon == "gelir":
            a.gelir_matrah += isaret * f.tl(f.matrah)
            a.hesaplanan_kdv += isaret * f.tl(f.kdv)
            a.tevkifat += isaret * f.tl(f.tevkif_edilen_kdv)
            mus[karsi_ad or karsi_vkn] += isaret * f.tl(f.matrah)
        else:
            a.gider_matrah += isaret * f.tl(f.matrah)
            a.indirilecek_kdv += isaret * f.tl(f.kdv)
            a.kdv2 += isaret * f.tl(f.tevkif_edilen_kdv)
            ted[karsi_ad or karsi_vkn] += isaret * f.tl(f.matrah)
            k = kat.bul(f, karsi_ad)
            r.fatura_kategori[id(f)] = k
            kats[k] += isaret * f.tl(f.matrah)

    r.aylar = dict(sorted(r.aylar.items()))
    for a in r.aylar.values():
        a.onceki_devir = devreden
        fark = a.net_kdv - devreden
        a.odenecek_kdv, a.devreden_kdv = max(fark, SIFIR), max(-fark, SIFIR)
        devreden = a.devreden_kdv
    r.oranlar = dict(sorted(r.oranlar.items(), key=lambda kv: (kv[0][0] != "gelir", -kv[0][1])))
    r.tedarikciler = dict(sorted(ted.items(), key=lambda kv: -kv[1]))
    r.musteriler = dict(sorted(mus.items(), key=lambda kv: -kv[1]))
    r.kategoriler = dict(sorted(kats.items(), key=lambda kv: -kv[1]))
    return r


def degisim(simdi: Decimal, once: Decimal | None) -> Decimal | None:
    """Yüzde değişim; karşılaştırılacak dönem yoksa ya da sıfırsa None."""
    if once is None or once == 0:
        return None
    return ((simdi - once) / abs(once) * 100).quantize(Decimal("0.1"))


def onceki_ceyrek(ad: str) -> str:
    yil, c = int(ad[:4]), int(ad[-1])
    return f"{yil - 1}-Ç4" if c == 1 else f"{yil}-Ç{c - 1}"


def gecen_yil(ad: str) -> str:
    return f"{int(ad[:4]) - 1}{ad[4:]}"


def karsilastirma(r: "Rapor") -> list[dict]:
    """Her çeyrek için önceki çeyreğe ve geçen yılın aynı çeyreğine göre değişim."""
    c = r.ceyrekler
    sonuc = []
    for ad, a in c.items():
        satir = {"donem": ad, "ozet": a}
        for anahtar, hedef in (("onceki", onceki_ceyrek(ad)), ("gecen_yil", gecen_yil(ad))):
            o = c.get(hedef)
            satir[anahtar] = {
                "donem": hedef,
                "gelir": degisim(a.gelir_matrah, o.gelir_matrah if o else None),
                "gider": degisim(a.gider_matrah, o.gider_matrah if o else None),
                "kar": degisim(a.kar, o.kar if o else None),
            }
        sonuc.append(satir)
    return sonuc


def yuzde(x: Decimal | None) -> str:
    if x is None:
        return "—"
    return ("+" if x > 0 else "") + f"{x}".replace(".", ",") + "%"


def tutar_oku(s: str) -> Decimal:
    """'1.250,50', '1250.50' ve '1.250' biçimlerini okur; negatifse ya da sayı değilse ValueError verir."""
    s = s.strip().replace(" ", "")
    if "," in s or re.fullmatch(r"\d{1,3}(\.\d{3})+", s):  # Türkçe yazım: nokta binlik ayırıcıdır
        s = s.replace(".", "").replace(",", ".")
    try:
        d = Decimal(s)
    except InvalidOperation:
        raise ValueError(s) from None
    if not d.is_finite() or d < 0:
        raise ValueError(s)
    return d


def tl(x: Decimal) -> str:
    """1234567.8 -> '1.234.567,80 ₺'"""
    s = f"{x.quantize(Decimal('0.01')):,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " ₺"
