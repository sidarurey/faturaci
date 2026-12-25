"""Kurala dayalı gider kategorileri.

Varsayılan kurallar küçük işletmelerde en sık görülen giderleri kapsar; kendi
kurallarınızı JSON ile verebilirsiniz: {"Kategori": ["anahtar", "kelime"], ...}
Eşleşme kalem adlarında ve satıcı adında, büyük/küçük harf duyarsız aranır.
Kullanıcı kuralları varsayılanlardan önce denenir. Her iki grupta da önce kalem
adlarına, hiçbiri uymazsa satıcı adına bakılır: "X Bulut A.Ş."nin temizlik
faturası yazılım gideri sayılmasın.
"""
from __future__ import annotations

import json
from pathlib import Path

from .okuyucu import Fatura

DIGER = "Diğer"

VARSAYILAN: dict[str, list[str]] = {
    "Yazılım ve bulut": ["sunucu", "hosting", "bulut", "cloud", "lisans", "abonelik", "domain", "alan adı", "yazılım", "saas", "yedekleme"],
    "İletişim": ["internet", "gsm", "telefon hattı", "telefon faturası", "fiber", "hat ", "turkcell", "vodafone", "türk telekom"],
    "Kira ve aidat": ["kira", "aidat", "ofis"],
    "Temizlik ve bakım": ["temizlik", "bakım", "onarım", "tamir"],
    "Enerji": ["elektrik", "doğalgaz", "doğal gaz", "su bedeli", "enerji"],
    "Ulaşım ve araç": ["akaryakıt", "benzin", "motorin", "otopark", "köprü", "otoyol", "taksi", "uçak", "bilet", "araç"],
    "Yeme-içme ve temsil": ["yemek", "restoran", "kafe", "catering", "ikram"],
    "Donanım ve demirbaş": ["bilgisayar", "laptop", "monitör", "telefon cihazı", "yazıcı", "donanım", "demirbaş"],
    "Danışmanlık ve hizmet": ["müşavir", "muhasebe", "danışmanlık", "avukat", "hukuk", "noter"],
    "Reklam ve pazarlama": ["reklam", "ilan", "pazarlama", "sponsorlu", "baskı", "matbaa"],
    "Kırtasiye ve sarf": ["kırtasiye", "kağıt", "toner", "kartuş", "sarf"],
}


def _kucuk(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


class Kategorileyici:
    def __init__(self, kurallar: dict[str, list[str]] | None = None, varsayilanlar: bool = True):
        self.gruplar: list[list[tuple[str, list[str]]]] = [
            [(ad, [_kucuk(k) for k in kelimeler if k.strip()]) for ad, kelimeler in kaynak.items()]
            for kaynak in ((kurallar or {}), (VARSAYILAN if varsayilanlar else {}))
        ]

    @classmethod
    def dosyadan(cls, yol: str | Path) -> "Kategorileyici":
        try:
            veri = json.loads(Path(yol).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ValueError(f"Kategori dosyası okunamadı: {e}") from e
        if not isinstance(veri, dict) or not all(isinstance(v, list) for v in veri.values()):
            raise ValueError('Kategori dosyası {"Kategori": ["kelime", ...]} biçiminde olmalı')
        return cls(veri)

    def bul(self, f: Fatura, karsi_ad: str | None = None) -> str:
        kalemler = _kucuk(" ".join(k["ad"] for k in f.kalemler))
        satici = _kucuk(f.satici_ad if karsi_ad is None else karsi_ad)
        for grup in self.gruplar:
            for metin in (kalemler, satici):
                for ad, kelimeler in grup:
                    if any(k in metin for k in kelimeler):
                        return ad
        return DIGER
