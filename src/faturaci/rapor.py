"""Faturalardan aylık gelir/gider ve KDV özeti üretir."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from .dogrula import fatura_denetle
from .okuyucu import Fatura

SIFIR = Decimal(0)


@dataclass
class AyOzeti:
    ay: str
    gelir_matrah: Decimal = SIFIR
    gider_matrah: Decimal = SIFIR
    hesaplanan_kdv: Decimal = SIFIR  # satışlarda tahsil edilen
    indirilecek_kdv: Decimal = SIFIR  # alışlarda ödenen
    tevkifat: Decimal = SIFIR  # alıcı tarafından tevkif edilen (satışlarımızda)
    fatura_sayisi: int = 0

    @property
    def net_kdv(self) -> Decimal:
        """Pozitifse ödenecek, negatifse devreden KDV (kaba tahmin)."""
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
    kurla_cevrilen: list[Fatura] = field(default_factory=list)
    tutarsiz: list[tuple[Fatura, list[str]]] = field(default_factory=list)
    islenen: list[tuple[Fatura, str]] = field(default_factory=list)  # (fatura, "gelir"|"gider")
    # (yön, oran) -> [matrah, kdv]; KDV beyannamesindeki oran bazlı satırlar için
    oranlar: dict[tuple[str, Decimal], list[Decimal]] = field(default_factory=dict)

    @property
    def toplam(self) -> AyOzeti:
        t = AyOzeti(ay="TOPLAM")
        for a in self.aylar.values():
            t.gelir_matrah += a.gelir_matrah
            t.gider_matrah += a.gider_matrah
            t.hesaplanan_kdv += a.hesaplanan_kdv
            t.indirilecek_kdv += a.indirilecek_kdv
            t.tevkifat += a.tevkifat
            t.fatura_sayisi += a.fatura_sayisi
        return t


def rapor_olustur(faturalar: list[Fatura], vkn: str) -> Rapor:
    r = Rapor(vkn=vkn)
    gorulen: dict[str, Fatura] = {}
    ted: dict[str, Decimal] = defaultdict(Decimal)
    mus: dict[str, Decimal] = defaultdict(Decimal)

    for f in sorted(faturalar, key=lambda x: (x.tarih, x.no)):
        anahtar = f.ettn or f"{f.satici_vkn}/{f.no}"
        if anahtar in gorulen:
            r.mukerrer.append((gorulen[anahtar], f))
            continue
        gorulen[anahtar] = f

        if f.satici_vkn == vkn:
            yon = "gelir"
        elif f.alici_vkn == vkn:
            yon = "gider"
        else:
            r.ilgisiz.append(f)
            continue
        if f.para_birimi not in ("TRY", "TL"):
            if f.kur == 1:
                # Faturada kur yok: TL toplamına katmıyoruz, ayrıca listelenir.
                r.doviz.append(f)
                continue
            r.kurla_cevrilen.append(f)

        sorunlar = fatura_denetle(f)
        if sorunlar:
            r.tutarsiz.append((f, sorunlar))
        r.islenen.append((f, yon))
        isaret = Decimal(-1) if f.iade_mi else Decimal(1)
        ay = f.tarih[:7] or "tarihsiz"
        a = r.aylar.setdefault(ay, AyOzeti(ay=ay))
        a.fatura_sayisi += 1
        for v in f.vergiler:
            if v.kod == "0015":
                k = r.oranlar.setdefault((yon, v.oran.normalize()), [SIFIR, SIFIR])
                k[0] += isaret * f.tl(v.matrah)
                k[1] += isaret * f.tl(v.tutar)
        if yon == "gelir":
            a.gelir_matrah += isaret * f.tl(f.matrah)
            a.hesaplanan_kdv += isaret * f.tl(f.kdv)
            a.tevkifat += isaret * f.tl(f.tevkif_edilen_kdv)
            mus[f.alici_ad or f.alici_vkn] += isaret * f.tl(f.matrah)
        else:
            a.gider_matrah += isaret * f.tl(f.matrah)
            a.indirilecek_kdv += isaret * f.tl(f.kdv - f.tevkif_edilen_kdv)
            ted[f.satici_ad or f.satici_vkn] += isaret * f.tl(f.matrah)

    r.aylar = dict(sorted(r.aylar.items()))
    r.oranlar = dict(sorted(r.oranlar.items(), key=lambda kv: (kv[0][0] != "gelir", -kv[0][1])))
    r.tedarikciler = dict(sorted(ted.items(), key=lambda kv: -kv[1]))
    r.musteriler = dict(sorted(mus.items(), key=lambda kv: -kv[1]))
    return r


def tl(x: Decimal) -> str:
    """1234567.8 -> '1.234.567,80 ₺'"""
    s = f"{x.quantize(Decimal('0.01')):,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " ₺"
