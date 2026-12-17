"""Klasör izleme: `faturaci izle <klasör> --vkn ...`

Klasöre yeni bir fatura düştüğünde ya da biri değiştiğinde raporu yeniden üretir.
Bağımlılık olmaması için dosya imzalarını aralıklı olarak karşılaştırır (polling).
"""
from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from typing import Callable


def imza(kaynaklar: list[str]) -> tuple:
    """XML/zip dosyalarının (yol, boyut, değişiklik zamanı) kümesi."""
    sonuc = []
    for k in kaynaklar:
        p = Path(k)
        dosyalar = [p] if p.is_file() else (x for x in p.rglob("*") if x.is_file())
        for d in dosyalar:
            if d.suffix.lower() in (".xml", ".zip"):
                try:
                    st = d.stat()
                except OSError:
                    continue  # tam o sırada silinmiş/kopyalanıyor olabilir
                sonuc.append((str(d), st.st_size, st.st_mtime_ns))
    return tuple(sorted(sonuc))


def izle(kaynaklar: list[str], uret: Callable[[], int], aralik: float = 3.0,
         sakin: float = 1.0, tur_siniri: int | None = None) -> None:
    """Değişiklik olunca `uret`i çağırır.

    sakin: değişiklikten sonra dosyaların kopyalanması bitsin diye beklenen süre.
    tur_siniri: test için; None ise Ctrl+C'ye kadar çalışır.
    """
    son = None
    tur = 0
    try:
        while tur_siniri is None or tur < tur_siniri:
            tur += 1
            simdi = imza(kaynaklar)
            if simdi != son:
                time.sleep(sakin)
                if imza(kaynaklar) != simdi:
                    continue  # hâlâ kopyalanıyor; bir sonraki turda tekrar bak
                print(f"\n[{datetime.now():%H:%M:%S}] {len(simdi)} dosya — rapor güncelleniyor…", flush=True)
                uret()
                son = simdi
            time.sleep(aralik)
    except KeyboardInterrupt:
        print("\nİzleme durduruldu.")
