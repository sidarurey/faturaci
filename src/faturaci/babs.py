"""Ba-Bs formu hazırlığı.

Form Ba (alışlar) ve Form Bs (satışlar): bir ay içinde aynı firmayla yapılan,
KDV hariç toplamı eşiği aşan işlemler firma bazında bildirilir. Eşik ve
kapsam mevzuatla değişebildiği için varsayılan eşik yalnızca bir başlangıçtır:
güncel tutarı mali müşavirinizden doğrulayın ve --babs-esik ile verin.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

VARSAYILAN_ESIK = Decimal("5000")


@dataclass
class BabsSatiri:
    form: str  # "Ba" | "Bs"
    ay: str
    vkn: str
    unvan: str
    belge_sayisi: int
    matrah: Decimal


def babs_hesapla(islenen, esik: Decimal = VARSAYILAN_ESIK) -> list[BabsSatiri]:
    """islenen: [(Fatura, "gelir"|"gider"), ...] — rapor_olustur'un ürettiği liste."""
    toplam: dict[tuple, list] = defaultdict(lambda: [0, Decimal(0), ""])
    for f, yon in islenen:
        if len(f.tarih) < 7:
            continue
        form = "Bs" if yon == "gelir" else "Ba"
        vkn, unvan = (f.alici_vkn, f.alici_ad) if yon == "gelir" else (f.satici_vkn, f.satici_ad)
        k = toplam[(form, f.tarih[:7], vkn)]
        isaret = -1 if f.iade_mi else 1
        k[0] += isaret
        k[1] += isaret * f.tl(f.matrah)
        k[2] = k[2] or unvan
    satirlar = [
        BabsSatiri(form, ay, vkn, unvan, max(sayi, 0), matrah)
        for (form, ay, vkn), (sayi, matrah, unvan) in toplam.items()
        if matrah >= esik
    ]
    return sorted(satirlar, key=lambda s: (s.ay, s.form, -s.matrah))
