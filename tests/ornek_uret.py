"""Sahte (kurgusal) UBL-TR faturaları üretir. Gerçek firma/kişi verisi içermez.

Kullanım: python tests/ornek_uret.py  ->  tests/ornekler/ klasörünü doldurur
"""
from __future__ import annotations

import zipfile
from decimal import Decimal
from pathlib import Path

BIZ = ("1234567890", "Örnek Yazılım Ltd. Şti.")  # sağlama hanesi geçerli kurgusal VKN
MUSTERI_A = ("9876543217", "Deneme Ticaret A.Ş.")
MUSTERI_B = ("1111111114", "Test Kamu Kurumu")
TEDARIKCI = ("2222222224", "Hayali Bulut Hizmetleri A.Ş.")
YABANCI = ("3333333339", "Başka Firma")


def fatura_xml(no, ettn, tarih, satici, alici, kalemler, kdv_orani=20, tip="SATIS",
               para="TRY", tevkifat_orani=None, profil="TICARIFATURA", kur=None) -> str:
    matrah = sum(Decimal(m) * Decimal(f) for _, m, f in kalemler)
    kdv = (matrah * Decimal(kdv_orani) / 100).quantize(Decimal("0.01"))
    tevkif = (kdv * Decimal(tevkifat_orani) / 10).quantize(Decimal("0.01")) if tevkifat_orani else Decimal(0)
    odenecek = matrah + kdv - tevkif
    satirlar = "".join(f"""
  <cac:InvoiceLine><cbc:ID>{i+1}</cbc:ID>
    <cbc:InvoicedQuantity unitCode="C62">{m}</cbc:InvoicedQuantity>
    <cbc:LineExtensionAmount currencyID="{para}">{Decimal(m)*Decimal(f):.2f}</cbc:LineExtensionAmount>
    <cac:Item><cbc:Name>{ad}</cbc:Name></cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="{para}">{Decimal(f):.2f}</cbc:PriceAmount></cac:Price>
  </cac:InvoiceLine>""" for i, (ad, m, f) in enumerate(kalemler))
    tevkif_xml = f"""
  <cac:WithholdingTaxTotal><cbc:TaxAmount currencyID="{para}">{tevkif:.2f}</cbc:TaxAmount>
    <cac:TaxSubtotal><cbc:TaxableAmount currencyID="{para}">{kdv:.2f}</cbc:TaxableAmount>
      <cbc:TaxAmount currencyID="{para}">{tevkif:.2f}</cbc:TaxAmount><cbc:Percent>{tevkifat_orani*10}</cbc:Percent>
      <cac:TaxCategory><cac:TaxScheme><cbc:Name>KDV Tevkifatı</cbc:Name><cbc:TaxTypeCode>9015</cbc:TaxTypeCode></cac:TaxScheme></cac:TaxCategory>
    </cac:TaxSubtotal></cac:WithholdingTaxTotal>""" if tevkifat_orani else ""

    def taraf(t):
        return f"""<cac:Party><cac:PartyIdentification><cbc:ID schemeID="VKN">{t[0]}</cbc:ID></cac:PartyIdentification>
      <cac:PartyName><cbc:Name>{t[1]}</cbc:Name></cac:PartyName></cac:Party>"""

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
  xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
  xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:UBLVersionID>2.1</cbc:UBLVersionID><cbc:CustomizationID>TR1.2</cbc:CustomizationID>
  <cbc:ProfileID>{profil}</cbc:ProfileID><cbc:ID>{no}</cbc:ID><cbc:UUID>{ettn}</cbc:UUID>
  <cbc:IssueDate>{tarih}</cbc:IssueDate><cbc:InvoiceTypeCode>{tip}</cbc:InvoiceTypeCode>
  <cbc:DocumentCurrencyCode>{para}</cbc:DocumentCurrencyCode>
  {f'<cac:PricingExchangeRate><cbc:SourceCurrencyCode>{para}</cbc:SourceCurrencyCode><cbc:TargetCurrencyCode>TRY</cbc:TargetCurrencyCode><cbc:CalculationRate>{kur}</cbc:CalculationRate></cac:PricingExchangeRate>' if kur else ''}
  <cac:AccountingSupplierParty>{taraf(satici)}</cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty>{taraf(alici)}</cac:AccountingCustomerParty>
  <cac:TaxTotal><cbc:TaxAmount currencyID="{para}">{kdv:.2f}</cbc:TaxAmount>
    <cac:TaxSubtotal><cbc:TaxableAmount currencyID="{para}">{matrah:.2f}</cbc:TaxableAmount>
      <cbc:TaxAmount currencyID="{para}">{kdv:.2f}</cbc:TaxAmount><cbc:Percent>{kdv_orani}</cbc:Percent>
      <cac:TaxCategory><cac:TaxScheme><cbc:Name>KDV</cbc:Name><cbc:TaxTypeCode>0015</cbc:TaxTypeCode></cac:TaxScheme></cac:TaxCategory>
    </cac:TaxSubtotal></cac:TaxTotal>{tevkif_xml}
  <cac:LegalMonetaryTotal>
    <cbc:LineExtensionAmount currencyID="{para}">{matrah:.2f}</cbc:LineExtensionAmount>
    <cbc:TaxExclusiveAmount currencyID="{para}">{matrah:.2f}</cbc:TaxExclusiveAmount>
    <cbc:TaxInclusiveAmount currencyID="{para}">{matrah+kdv:.2f}</cbc:TaxInclusiveAmount>
    <cbc:PayableAmount currencyID="{para}">{odenecek:.2f}</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>{satirlar}
</Invoice>
"""


FATURALAR = {
    # ad: (no, ettn, tarih, satici, alici, kalemler, ekstra)
    "satis-ekim.xml": ("ORN2026000000001", "a1000000-0000-4000-8000-000000000001", "2026-10-05", BIZ, MUSTERI_A,
                       [("Mobil uygulama geliştirme", 1, "50000")], {}),
    "satis-kasim.xml": ("ORN2026000000002", "a1000000-0000-4000-8000-000000000002", "2026-11-12", BIZ, MUSTERI_A,
                        [("Bakım hizmeti", 2, "7500"), ("Danışmanlık (saat)", 10, "1200")], {}),
    "satis-tevkifatli.xml": ("ORN2026000000003", "a1000000-0000-4000-8000-000000000003", "2026-11-20", BIZ, MUSTERI_B,
                             [("Yazılım hizmeti", 1, "40000")], {"tip": "TEVKIFAT", "tevkifat_orani": 7}),
    "alis-bulut.xml": ("HBH2026000000101", "b2000000-0000-4000-8000-000000000101", "2026-10-01", TEDARIKCI, BIZ,
                       [("Sunucu kirası", 1, "3000")], {}),
    "alis-bulut-kasim.xml": ("HBH2026000000102", "b2000000-0000-4000-8000-000000000102", "2026-11-01", TEDARIKCI, BIZ,
                             [("Sunucu kirası", 1, "3000"), ("Yedekleme", 1, "500")], {}),
    # İadeyi malı/hizmeti geri veren alıcı düzenler: müşterinin bize kestiği iade satışımızı azaltır
    "satistan-iade.xml": ("DNM2026000000004", "a1000000-0000-4000-8000-000000000004", "2026-11-25", MUSTERI_A, BIZ,
                       [("Bakım hizmeti iadesi", 1, "7500")], {"tip": "IADE"}),
    # bizim tedarikçiye kestiğimiz iade giderimizi azaltır
    "alistan-iade.xml": ("ORN2026000000007", "a1000000-0000-4000-8000-000000000007", "2026-11-26", BIZ, TEDARIKCI,
                         [("Yedekleme iadesi", 1, "500")], {"tip": "IADE"}),
    "alis-tevkifatli.xml": ("HBH2026000000104", "b2000000-0000-4000-8000-000000000104", "2026-11-27", TEDARIKCI, BIZ,
                            [("Temizlik hizmeti", 1, "10000")], {"tip": "TEVKIFAT", "tevkifat_orani": 9}),
    "doviz.xml": ("ORN2026000000005", "a1000000-0000-4000-8000-000000000005", "2026-11-28", BIZ, MUSTERI_A,
                  [("Export service", 1, "1000")], {"para": "USD", "kdv_orani": 0}),
    "doviz-kurlu.xml": ("ORN2026000000006", "a1000000-0000-4000-8000-000000000006", "2026-12-10", BIZ, MUSTERI_A,
                        [("Export service", 2, "500")], {"para": "EUR", "kdv_orani": 0, "kur": "40.25"}),
    "baskasinin.xml": ("XXX2026000000001", "c3000000-0000-4000-8000-000000000001", "2026-11-03", YABANCI, MUSTERI_A,
                       [("Alakasız", 1, "100")], {}),
}


def uret(hedef: Path) -> None:
    hedef.mkdir(parents=True, exist_ok=True)
    for ad, (no, ettn, tarih, s, a, k, ekstra) in FATURALAR.items():
        (hedef / ad).write_text(fatura_xml(no, ettn, tarih, s, a, k, **ekstra), encoding="utf-8")
    # aynı faturanın zip içinde tekrar gelmesi (mükerrer) + bozuk dosya
    with zipfile.ZipFile(hedef / "gib-indirme.zip", "w") as z:
        z.write(hedef / "satis-ekim.xml", "kopya/satis-ekim.xml")
        z.writestr("aralik/alis.xml", fatura_xml("HBH2026000000103", "b2000000-0000-4000-8000-000000000103",
                                                  "2026-12-01", TEDARIKCI, BIZ, [("Sunucu kirası", 1, "3000")]))
    (hedef / "bozuk.xml").write_text("<Invoice><yarim", encoding="utf-8")


if __name__ == "__main__":
    uret(Path(__file__).parent / "ornekler")
    print("ok")
