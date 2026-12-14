"""UBL-TR (GİB e-Fatura / e-Arşiv) XML okuyucu.

Yalnızca Python standart kütüphanesi kullanır; hiçbir veri dışarı gönderilmez.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field, asdict
from decimal import Decimal
from pathlib import Path
from typing import Iterator

NS = {
    "inv": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}

# GİB vergi kodları (en sık kullanılanlar)
VERGI_ADLARI = {
    "0015": "KDV",
    "0003": "Gelir Vergisi Stopajı",
    "0011": "Kurumlar Vergisi Stopajı",
    "4080": "ÖİV",
    "4171": "ÖTV (Petrol)",
    "0071": "ÖTV (I. Liste)",
    "9015": "KDV Tevkifatı",
}


class FaturaHatasi(ValueError):
    """Dosya geçerli bir UBL-TR faturası değil."""


@dataclass
class VergiSatiri:
    kod: str
    ad: str
    oran: Decimal
    matrah: Decimal
    tutar: Decimal


@dataclass
class Fatura:
    no: str
    ettn: str
    tarih: str  # YYYY-AA-GG
    profil: str  # TEMELFATURA, TICARIFATURA, EARSIVFATURA ...
    tip: str  # SATIS, IADE, TEVKIFAT, ISTISNA ...
    para_birimi: str
    satici_vkn: str
    satici_ad: str
    alici_vkn: str
    alici_ad: str
    matrah: Decimal  # TaxExclusiveAmount
    vergiler_dahil: Decimal  # TaxInclusiveAmount
    odenecek: Decimal  # PayableAmount
    vergiler: list[VergiSatiri] = field(default_factory=list)
    tevkifatlar: list[VergiSatiri] = field(default_factory=list)
    kalemler: list[dict] = field(default_factory=list)
    kaynak: str = ""
    kur: Decimal = Decimal(1)  # 1 birim döviz = kur TL (faturadaki PricingExchangeRate)

    def tl(self, x: Decimal) -> Decimal:
        return (x * self.kur).quantize(Decimal("0.01"))

    @property
    def kdv(self) -> Decimal:
        return sum((v.tutar for v in self.vergiler if v.kod == "0015"), Decimal(0))

    @property
    def tevkif_edilen_kdv(self) -> Decimal:
        return sum((v.tutar for v in self.tevkifatlar), Decimal(0))

    @property
    def iade_mi(self) -> bool:
        return self.tip == "IADE"

    def sozluk(self) -> dict:
        d = asdict(self)
        d["kdv"] = self.kdv
        d["tevkif_edilen_kdv"] = self.tevkif_edilen_kdv
        return _jsonla(d)


def _jsonla(o):
    if isinstance(o, Decimal):
        return str(o)
    if isinstance(o, dict):
        return {k: _jsonla(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_jsonla(v) for v in o]
    return o


def _metin(el, yol: str, varsayilan: str = "") -> str:
    if el is None:
        return varsayilan
    bulunan = el.find(yol, NS)
    return (bulunan.text or "").strip() if bulunan is not None and bulunan.text else varsayilan


def _sayi(el, yol: str) -> Decimal:
    t = _metin(el, yol)
    try:
        if t and "," in t and "." not in t:
            t = t.replace(",", ".")
        return Decimal(t) if t else Decimal(0)
    except Exception as e:
        raise FaturaHatasi(f"Sayı okunamadı: {yol}={t!r}") from e


def _taraf(party) -> tuple[str, str]:
    if party is None:
        return "", ""
    vkn = ""
    for pid in party.findall("cac:PartyIdentification/cbc:ID", NS):
        if (pid.get("schemeID") or "").strip().upper() in ("VKN", "TCKN") and pid.text:
            vkn = pid.text.strip()
            break
    ad = _metin(party, "cac:PartyName/cbc:Name")
    if not ad:
        ad = " ".join(
            x for x in (_metin(party, "cac:Person/cbc:FirstName"), _metin(party, "cac:Person/cbc:FamilyName")) if x
        )
    return vkn, ad


def _vergi_satirlari(kok, etiket: str) -> list[VergiSatiri]:
    sonuc = []
    for toplam in kok.findall(etiket, NS):
        for alt in toplam.findall("cac:TaxSubtotal", NS):
            kod = _metin(alt, "cac:TaxCategory/cac:TaxScheme/cbc:TaxTypeCode")
            ad = _metin(alt, "cac:TaxCategory/cac:TaxScheme/cbc:Name") or VERGI_ADLARI.get(kod, kod)
            sonuc.append(
                VergiSatiri(
                    kod=kod,
                    ad=VERGI_ADLARI.get(kod, ad),
                    oran=_sayi(alt, "cbc:Percent"),
                    matrah=_sayi(alt, "cbc:TaxableAmount"),
                    tutar=_sayi(alt, "cbc:TaxAmount"),
                )
            )
    return sonuc


def xml_oku(veri: bytes, kaynak: str = "") -> Fatura:
    try:
        kok = ET.fromstring(veri)
    except ET.ParseError as e:
        raise FaturaHatasi(f"{kaynak}: XML bozuk ({e})") from e
    if kok.tag != f"{{{NS['inv']}}}Invoice":
        raise FaturaHatasi(f"{kaynak}: UBL Invoice değil (kök: {kok.tag})")

    satici_vkn, satici_ad = _taraf(kok.find("cac:AccountingSupplierParty/cac:Party", NS))
    alici_vkn, alici_ad = _taraf(kok.find("cac:AccountingCustomerParty/cac:Party", NS))
    tutar = kok.find("cac:LegalMonetaryTotal", NS)

    kalemler = []
    for satir in kok.findall("cac:InvoiceLine", NS):
        kalemler.append(
            {
                "ad": _metin(satir, "cac:Item/cbc:Name"),
                "miktar": _sayi(satir, "cbc:InvoicedQuantity"),
                "birim_fiyat": _sayi(satir, "cac:Price/cbc:PriceAmount"),
                "tutar": _sayi(satir, "cbc:LineExtensionAmount"),
            }
        )

    return Fatura(
        no=_metin(kok, "cbc:ID"),
        ettn=_metin(kok, "cbc:UUID"),
        tarih=_metin(kok, "cbc:IssueDate"),
        profil=_metin(kok, "cbc:ProfileID"),
        tip=_metin(kok, "cbc:InvoiceTypeCode", "SATIS").upper(),
        para_birimi=_metin(kok, "cbc:DocumentCurrencyCode", "TRY"),
        satici_vkn=satici_vkn,
        satici_ad=satici_ad,
        alici_vkn=alici_vkn,
        alici_ad=alici_ad,
        matrah=_sayi(tutar, "cbc:TaxExclusiveAmount") or _sayi(tutar, "cbc:LineExtensionAmount"),
        vergiler_dahil=_sayi(tutar, "cbc:TaxInclusiveAmount"),
        odenecek=_sayi(tutar, "cbc:PayableAmount"),
        vergiler=_vergi_satirlari(kok, "cac:TaxTotal"),
        tevkifatlar=_vergi_satirlari(kok, "cac:WithholdingTaxTotal"),
        kalemler=kalemler,
        kaynak=kaynak,
        kur=_sayi(kok, "cac:PricingExchangeRate/cbc:CalculationRate") or Decimal(1),
    )


def dosyalari_oku(yol: str | Path) -> Iterator[Fatura | FaturaHatasi]:
    """Bir dosyayı, klasörü (alt klasörler dahil) veya .zip arşivini tarar.

    Okunamayan dosyalar FaturaHatasi olarak döner; tarama durmaz.
    """
    yol = Path(yol)
    dosyalar = [yol] if yol.is_file() else sorted(p for p in yol.rglob("*") if p.is_file())
    for p in dosyalar:
        ek = p.suffix.lower()
        if ek == ".xml":
            try:
                yield xml_oku(p.read_bytes(), str(p))
            except FaturaHatasi as e:
                yield e
        elif ek == ".zip":
            try:
                with zipfile.ZipFile(p) as z:
                    for ad in sorted(z.namelist()):
                        if ad.lower().endswith(".xml"):
                            try:
                                yield xml_oku(z.read(ad), f"{p}!{ad}")
                            except FaturaHatasi as e:
                                yield e
            except zipfile.BadZipFile as e:
                yield FaturaHatasi(f"{p}: zip bozuk ({e})")
