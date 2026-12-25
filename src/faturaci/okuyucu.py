"""UBL-TR (GİB e-Fatura / e-Arşiv) XML okuyucu.

Yalnızca Python standart kütüphanesi kullanır; hiçbir veri dışarı gönderilmez.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
import io
import zipfile
from dataclasses import dataclass, field, asdict
from decimal import Decimal
from pathlib import Path
from typing import Iterable, Iterator, Union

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


# GİB kod listesindeki (UBL-TR_Codelist) bütün iade tipleri
IADE_TIPLERI = {"IADE", "TEVKIFATIADE", "YTBIADE", "YTBTEVKIFATIADE"}

DIGER_BELGELER = {
    "DespatchAdvice": "e-İrsaliye",
    "ReceiptAdvice": "irsaliye yanıtı",
    "ApplicationResponse": "uygulama/sistem yanıtı",
    "CreditNote": "e-Müstahsil makbuzu ya da alacak dekontu",
    "ProcessUserAccount": "kullanıcı açma belgesi",
    "CancelUserAccount": "kullanıcı silme belgesi",
}


class FaturaHatasi(ValueError):
    """Dosya geçerli bir UBL-TR faturası değil."""


@dataclass
class UygulamaYaniti:
    """Alıcının ticari faturaya verdiği yanıt (KABUL, RED, IADE)."""
    kod: str
    belge: str  # yanıtlanan faturanın ETTN'si ya da numarası
    gonderen_vkn: str
    aciklama: str = ""
    kaynak: str = ""


@dataclass
class BaskaBelge:
    """Geçerli ama fatura olmayan belge: hata değildir, yalnızca hesaba girmez."""
    tur: str
    kaynak: str = ""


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
    masraf: Decimal = Decimal(0)  # ChargeTotalAmount (navlun, sigorta...)
    kur: Decimal = Decimal(1)  # 1 birim döviz = kur TL (faturadaki PricingExchangeRate)

    def tl(self, x: Decimal) -> Decimal:
        return (x * self.kur).quantize(Decimal("0.01"))

    @property
    def kdv(self) -> Decimal:
        if self.kdv_tahsil_edilmedi:
            return Decimal(0)
        return sum((v.tutar for v in self.vergiler if v.kod == "0015"), Decimal(0))

    @property
    def kdv_tahsil_edilmedi(self) -> bool:
        """Yatırım teşvik istisnasında KDV bilgi olarak yazılır ama toplama eklenmez."""
        return self.tip in ("ISTISNA", "YTBISTISNA") and self.vergiler_dahil == self.matrah

    @property
    def tevkif_edilen_kdv(self) -> Decimal:
        return sum((v.tutar for v in self.tevkifatlar), Decimal(0))

    @property
    def iade_mi(self) -> bool:
        return self.tip in IADE_TIPLERI

    @property
    def isaret(self) -> int:
        """İadeler toplamdan düşer. Bazı programlar iadeyi zaten eksi tutarla yazar; onları ters çevirmeyiz."""
        return -1 if self.iade_mi and self.matrah >= 0 else 1

    def yon(self, vkn: str) -> str | None:
        """Faturanın bizim için "gelir" mi "gider" mi olduğu; taraf değilsek None.

        İade faturasını malı geri veren ALICI düzenler. Bu yüzden iadede yön terstir:
        bizim kestiğimiz iade bir alışımızı, bize kesilen iade bir satışımızı azaltır.
        """
        if vkn == self.satici_vkn:
            return "gider" if self.iade_mi else "gelir"
        if vkn == self.alici_vkn:
            return "gelir" if self.iade_mi else "gider"
        return None

    def karsi_taraf(self, vkn: str) -> tuple[str, str]:
        """(VKN, unvan)"""
        return (self.alici_vkn, self.alici_ad) if vkn == self.satici_vkn else (self.satici_vkn, self.satici_ad)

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
        if "," in t:  # "1,234.56" (GİB kurda binlik virgüle izin verir) ya da "1234,56"
            t = t.replace(",", "") if "." in t else t.replace(",", ".")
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
            oran, matrah, tutar = (_sayi(alt, f"cbc:{x}") for x in ("Percent", "TaxableAmount", "TaxAmount"))
            if not _metin(alt, "cbc:Percent") and matrah and tutar:
                oran = (tutar / matrah * 100).quantize(Decimal(1))  # oran yazılmamışsa tutardan bulunur
            sonuc.append(VergiSatiri(kod=kod, ad=ad, oran=oran, matrah=matrah, tutar=tutar))
    return sonuc


def xml_oku(veri: bytes, kaynak: str = "") -> Fatura:
    faturalar = xml_coklu_oku(veri, kaynak)
    return faturalar[0]


FATURA_ETIKETI = f"{{{NS['inv']}}}Invoice"


def xml_coklu_oku(veri: bytes, kaynak: str = "") -> list[Fatura]:
    """Yalnızca faturaları döndürür; dosyada fatura yoksa FaturaHatasi verir."""
    faturalar = [x for x in belgeleri_oku(veri, kaynak) if isinstance(x, Fatura)]
    if not faturalar:
        raise FaturaHatasi(f"{kaynak}: içinde UBL fatura yok")
    return faturalar


def _yerel_ad(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def belgeleri_oku(veri: bytes, kaynak: str = "") -> list[Fatura | UygulamaYaniti | BaskaBelge]:
    """Tek fatura ya da içinde birden çok fatura taşıyan GİB zarfı (StandardBusinessDocument)."""
    if veri[:3] == b"\xef\xbb\xbf":
        veri = veri[3:]
    veri = veri.lstrip(b" \t\r\n")  # bazı dosyalarda XML bildiriminden önce boş satır var
    try:
        kok = ET.fromstring(veri)
    except ET.ParseError as e:
        raise FaturaHatasi(f"{kaynak}: XML bozuk ({e})") from e
    if kok.tag == FATURA_ETIKETI:
        return [_fatura_kur(kok, kaynak)]
    bulunan = list(kok.iter(FATURA_ETIKETI))
    if not bulunan:
        yanitlar = [y for el in kok.iter() if _yerel_ad(el) == "ApplicationResponse" for y in _yanit_kur(el, kaynak)]
        if yanitlar:
            return yanitlar
        for el in kok.iter():
            if _yerel_ad(el) in DIGER_BELGELER:
                return [BaskaBelge(DIGER_BELGELER[_yerel_ad(el)], kaynak)]
        raise FaturaHatasi(f"{kaynak}: içinde UBL fatura yok (kök: {kok.tag.split('}')[-1]})")
    return [_fatura_kur(f, f"{kaynak}#{i + 1}" if len(bulunan) > 1 else kaynak) for i, f in enumerate(bulunan)]


def _yanit_kur(kok, kaynak: str) -> list[UygulamaYaniti]:
    gonderen, _ = _taraf(kok.find("cac:SenderParty", NS))
    sonuc = []
    for d in kok.findall("cac:DocumentResponse", NS):
        kod = _metin(d, "cac:Response/cbc:ResponseCode").upper()
        belge = _metin(d, "cac:DocumentReference/cbc:ID")
        if kod in ("KABUL", "RED", "IADE") and belge:
            aciklama = _metin(d, "cac:LineResponse/cac:Response/cbc:Description") or _metin(d, "cac:Response/cbc:Description")
            sonuc.append(UygulamaYaniti(kod, belge, gonderen, aciklama, kaynak))
    return sonuc


def _fatura_kur(kok, kaynak: str) -> Fatura:
    satici_vkn, satici_ad = _taraf(kok.find("cac:AccountingSupplierParty/cac:Party", NS))
    alici_vkn, alici_ad = _taraf(kok.find("cac:AccountingCustomerParty/cac:Party", NS))
    profil = _metin(kok, "cbc:ProfileID").upper()
    if profil == "IHRACAT":  # alıcı alanında Gümrük Bakanlığı yazar; gerçek müşteri BuyerCustomerParty'dedir
        gercek = kok.find("cac:BuyerCustomerParty/cac:Party", NS)
        alici_ad = _metin(gercek, "cac:PartyLegalEntity/cbc:RegistrationName") or _taraf(gercek)[1] or alici_ad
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
        profil=profil,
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
        masraf=_sayi(tutar, "cbc:ChargeTotalAmount"),
        kur=_sayi(kok, "cac:PricingExchangeRate/cbc:CalculationRate") or Decimal(1),
    )


Sonuc = Union[Fatura, UygulamaYaniti, BaskaBelge, FaturaHatasi]


@dataclass
class Toplanan:
    faturalar: list[Fatura] = field(default_factory=list)
    yanitlar: list[UygulamaYaniti] = field(default_factory=list)
    baska: list[BaskaBelge] = field(default_factory=list)
    hatalar: list[str] = field(default_factory=list)

    def ekle(self, sonuclar: Iterable[Sonuc]) -> "Toplanan":
        for s in sonuclar:
            if isinstance(s, Fatura):
                self.faturalar.append(s)
            elif isinstance(s, UygulamaYaniti):
                self.yanitlar.append(s)
            elif isinstance(s, BaskaBelge):
                self.baska.append(s)
            else:
                self.hatalar.append(str(s))
        return self


def bayt_oku(ad: str, veri: bytes, derinlik: int = 0) -> Iterator[Sonuc]:
    """Bir XML'i ya da (iç içe olabilen) bir zip'i baytlarından okur."""
    if ad.lower().endswith(".zip"):
        if derinlik > 3:
            yield FaturaHatasi(f"{ad}: çok derin iç içe zip, atlandı")
            return
        try:
            with zipfile.ZipFile(io.BytesIO(veri)) as z:
                for alt in sorted(z.namelist()):
                    if alt.lower().endswith((".xml", ".zip")) and not alt.startswith("__MACOSX/"):
                        yield from bayt_oku(f"{ad}!{alt}", z.read(alt), derinlik + 1)
        except zipfile.BadZipFile as e:
            yield FaturaHatasi(f"{ad}: zip bozuk ({e})")
        return
    try:
        yield from belgeleri_oku(veri, ad)
    except FaturaHatasi as e:
        yield e


def dosyalari_oku(yol: str | Path) -> Iterator[Sonuc]:
    """Bir dosyayı, klasörü (alt klasörler dahil) veya .zip arşivini (iç içe dahil) tarar.

    Okunamayan dosyalar FaturaHatasi olarak döner; tarama durmaz.
    """
    yol = Path(yol)
    dosyalar = [yol] if yol.is_file() else sorted(p for p in yol.rglob("*") if p.is_file())
    for p in dosyalar:
        if p.suffix.lower() in (".xml", ".zip"):
            yield from bayt_oku(str(p), p.read_bytes())
