"""VKN/TCKN sağlama ve fatura tutar tutarlılığı denetimleri."""
from __future__ import annotations

from decimal import Decimal

from .okuyucu import Fatura

TOLERANS = Decimal("0.05")  # kuruş yuvarlamaları için


def sade_oran(oran: Decimal) -> Decimal:
    """20.00 -> 20, 0.50 -> 0.5; normalize() tek başına 20'yi 2E+1 yazar."""
    n = oran.normalize()
    return n.quantize(Decimal(1)) if n == n.to_integral_value() else n


def vkn_gecerli(vkn: str) -> bool:
    """10 haneli VKN (GİB algoritması) veya 11 haneli TCKN kontrolü."""
    if not vkn.isdigit():
        return False
    d = [int(c) for c in vkn]
    if len(d) == 10:
        toplam = 0
        for i in range(9):
            t = (d[i] + 9 - i) % 10
            v = (t * 2 ** (9 - i)) % 9
            if t != 0 and v == 0:
                v = 9
            toplam += v
        return (10 - toplam % 10) % 10 == d[9]
    if len(d) == 11:
        if d[0] == 0:
            return False
        d10 = ((sum(d[0:9:2]) * 7) - sum(d[1:8:2])) % 10
        return d10 == d[9] and sum(d[:10]) % 10 == d[10]
    return False


def fatura_denetle(f: Fatura) -> list[str]:
    """Faturadaki tutarların kendi içinde tutup tutmadığını kontrol eder."""
    sorunlar = []
    for ad, vkn in (("satıcı", f.satici_vkn), ("alıcı", f.alici_vkn)):
        if vkn and not vkn_gecerli(vkn):
            sorunlar.append(f"{ad} VKN/TCKN'si geçersiz görünüyor ({vkn})")
    if f.kalemler:
        kalem_toplam = sum((k["tutar"] for k in f.kalemler), Decimal(0))
        # iskonto/artırım olabileceği için yalnızca kalemler matrahtan KÜÇÜKSE uyarırız
        if kalem_toplam + f.masraf < f.matrah - TOLERANS:
            sorunlar.append(f"kalem toplamı ({kalem_toplam}) matrahtan ({f.matrah}) küçük")
    vergi = sum((v.tutar for v in f.vergiler if v.kod != "0015"), Decimal(0)) + f.kdv
    if f.tip == "OZELMATRAH":
        sorunlar.append("özel matrah: KDV satış tutarının içinde olabilir, bu faturayı elle kontrol edin")
    # stopaj (0003, 0011) toplama eklenmez, düşülür; bu faturalarda toplam denetlenmez
    elif f.vergiler_dahil and not any(v.kod in ("0003", "0011") for v in f.vergiler) and abs(f.matrah + vergi - f.vergiler_dahil) > TOLERANS:
        sorunlar.append(f"matrah + vergiler ({f.matrah + vergi}) vergiler dahil tutarı ({f.vergiler_dahil}) tutmuyor")
    for v in f.vergiler:
        # tevkifatlı iadede yalnızca tevkif edilmeyen KDV yazılır; oran × matrah tutmaz
        if v.kod == "0015" and v.oran and "TEVKIFATIADE" not in f.tip and abs(v.matrah * v.oran / 100 - v.tutar) > TOLERANS:
            sorunlar.append(f"%{sade_oran(v.oran)} KDV hesabı tutmuyor: {v.matrah} × %{sade_oran(v.oran)} ≠ {v.tutar}")
    # komisyoncu faturasında ödenecekten hal rüsumu, navlun vb. düşülür
    if f.odenecek and f.vergiler_dahil and "KOMISYONCU" not in f.tip and abs(f.vergiler_dahil - f.tevkif_edilen_kdv - f.odenecek) > TOLERANS:
        sorunlar.append(f"ödenecek tutar ({f.odenecek}) beklenenle ({f.vergiler_dahil - f.tevkif_edilen_kdv}) tutmuyor")
    if not f.tarih:
        sorunlar.append("tarih yok")
    return sorunlar
