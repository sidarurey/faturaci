import sys, unittest, tempfile
from decimal import Decimal
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from ornek_uret import uret
from faturaci.okuyucu import dosyalari_oku, FaturaHatasi
from faturaci.rapor import rapor_olustur, tl
from faturaci.cli import vkn_gecerli, main

class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp()); uret(cls.d)
        s = list(dosyalari_oku(cls.d))
        cls.f = [x for x in s if not isinstance(x, FaturaHatasi)]
        cls.h = [x for x in s if isinstance(x, FaturaHatasi)]
        cls.r = rapor_olustur(cls.f, "1234567890")
    def test_okuma(self): self.assertEqual(len(self.h), 1); self.assertEqual(len(self.f), 13)
    def test_kontroller(self):
        self.assertEqual(len(self.r.mukerrer), 1); self.assertEqual(len(self.r.doviz), 1); self.assertEqual(len(self.r.ilgisiz), 1)
    def test_kasim(self):
        k = self.r.aylar["2026-11"]
        self.assertEqual(k.gelir_matrah, Decimal("59500"))  # 27000 + 40000 - 7500 iade
        self.assertEqual(k.tevkifat, Decimal("5600.00"))
        self.assertEqual(k.gider_matrah, Decimal("13000"))  # 3500 + 10000 - 500 iade
    def test_tl(self): self.assertEqual(tl(Decimal("1234567.8")), "1.234.567,80 ₺")
    def test_vkn(self): self.assertTrue(vkn_gecerli("1234567890")); self.assertFalse(vkn_gecerli("1234567891"))
    def test_cli(self):
        o = self.d / "out"
        self.assertEqual(main([str(self.d), "--vkn", "1234567890", "-o", str(o)]), 0)
        self.assertIn("Ödenecek KDV", (o / "rapor.html").read_text())


class Saglamlik(unittest.TestCase):
    def test_oran_dokumu(self):
        d = Path(tempfile.mkdtemp()); uret(d)
        f = [x for x in dosyalari_oku(d) if not isinstance(x, FaturaHatasi)]
        r = rapor_olustur(f, "1234567890")
        m, k = r.oranlar[("gelir", Decimal("20"))]
        self.assertEqual(m, Decimal("109500.00"))
        self.assertEqual(k, Decimal("21900.00"))

    def test_earsiv_tckn_kucuk_harf_scheme(self):
        from ornek_uret import fatura_xml, BIZ
        from faturaci.okuyucu import xml_oku
        x = fatura_xml("E1", "e1", "2026-12-02", BIZ, ("10000000146", "Ali Veli"), [("Ürün", 1, "100")],
                       kdv_orani=10, profil="EARSIVFATURA").replace('schemeID="VKN">10000000146', 'schemeID="tckn">10000000146')
        f = xml_oku(x.encode())
        self.assertEqual(f.alici_vkn, "10000000146")
        self.assertEqual(f.kdv, Decimal("10.00"))

    def test_gecersiz_vkn_reddedilir(self):
        with self.assertRaises(SystemExit):
            main(["tests", "--vkn", "1234567891"])

    def test_tckn(self):
        self.assertTrue(vkn_gecerli("10000000146")); self.assertFalse(vkn_gecerli("10000000147"))


class Denetim(unittest.TestCase):
    def test_tutarsiz_kdv_yakalanir(self):
        from ornek_uret import fatura_xml, BIZ, MUSTERI_A
        from faturaci.okuyucu import xml_oku
        from faturaci.dogrula import fatura_denetle
        x = fatura_xml("T1", "t1", "2026-12-02", BIZ, MUSTERI_A, [("x", 1, "1000")])
        self.assertEqual(fatura_denetle(xml_oku(x.encode())), [])
        bozuk = x.replace('<cbc:TaxAmount currencyID="TRY">200.00</cbc:TaxAmount><cbc:Percent>', '<cbc:TaxAmount currencyID="TRY">180.00</cbc:TaxAmount><cbc:Percent>')
        s = fatura_denetle(xml_oku(bozuk.encode()))
        self.assertTrue(any("KDV hesabı tutmuyor" in m for m in s), s)

    def test_ornekler_temiz(self):
        d = Path(tempfile.mkdtemp()); uret(d)
        f = [x for x in dosyalari_oku(d) if not isinstance(x, FaturaHatasi)]
        self.assertEqual(rapor_olustur(f, "1234567890").tutarsiz, [])

    def test_ay_filtresi(self):
        import io, json, contextlib
        d = Path(tempfile.mkdtemp()); uret(d)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main([str(d), "--vkn", "1234567890", "--ay", "2026-10", "--json"])
        self.assertEqual(list(json.loads(buf.getvalue())["aylar"]), ["2026-10"])


class Doviz(unittest.TestCase):
    def test_kurla_cevrilir(self):
        d = Path(tempfile.mkdtemp()); uret(d)
        f = [x for x in dosyalari_oku(d) if not isinstance(x, FaturaHatasi)]
        r = rapor_olustur(f, "1234567890")
        self.assertEqual(len(r.kurla_cevrilen), 1)
        self.assertEqual(r.aylar["2026-12"].gelir_matrah, Decimal("40250.00"))  # 1000 EUR × 40,25


class Excel(unittest.TestCase):
    def test_xlsx_gecerli(self):
        import zipfile
        import xml.etree.ElementTree as ET
        d = Path(tempfile.mkdtemp()); uret(d); o = d / "out"
        main([str(d), "--vkn", "1234567890", "-o", str(o)])
        with zipfile.ZipFile(o / "rapor.xlsx") as z:
            for ad in z.namelist():
                if ad.endswith((".xml", ".rels")):
                    ET.fromstring(z.read(ad))  # her parça iyi biçimli XML olmalı
            self.assertIn("xl/worksheets/sheet6.xml", z.namelist())
            self.assertIn("40250.00", z.read("xl/worksheets/sheet5.xml").decode())


class Arayuz(unittest.TestCase):
    def test_uctan_uca(self):
        import base64, json, threading, urllib.request, urllib.error
        from http.server import ThreadingHTTPServer
        from faturaci.arayuz import isleyici_olustur
        d = Path(tempfile.mkdtemp()); uret(d)
        sunucu = ThreadingHTTPServer(("127.0.0.1", 0), isleyici_olustur("gizli", d / "depo"))
        (d / "depo").mkdir()
        threading.Thread(target=sunucu.serve_forever, daemon=True).start()
        adres = f"http://127.0.0.1:{sunucu.server_address[1]}"
        try:
            self.assertIn(b"Faturac", urllib.request.urlopen(adres + "/").read())
            govde = json.dumps({"vkn": "1234567890", "dosyalar": [
                {"ad": "gib-indirme.zip", "icerik": base64.b64encode((d / "gib-indirme.zip").read_bytes()).decode()}]}).encode()
            # token olmadan reddedilmeli
            with self.assertRaises(urllib.error.HTTPError) as h:
                urllib.request.urlopen(urllib.request.Request(adres + "/rapor", govde, {"Content-Type": "application/json"}))
            self.assertEqual(h.exception.code, 403)
            yanit = json.loads(urllib.request.urlopen(urllib.request.Request(
                adres + "/rapor", govde, {"Content-Type": "application/json", "X-Token": "gizli"})).read())
            self.assertIn("2 fatura", yanit["ozet"])
            self.assertIn("Ödenecek KDV".encode(), urllib.request.urlopen(f"{adres}/indir/{yanit['id']}/rapor.html").read())
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(f"{adres}/indir/..%2f..%2fetc/rapor.html")
        finally:
            sunucu.shutdown()


class GercekDosyalar(unittest.TestCase):
    def test_zarf_ve_ic_ice_zip(self):
        import io, zipfile
        from ornek_uret import fatura_xml, BIZ, MUSTERI_A
        from faturaci.okuyucu import bayt_oku
        govde = lambda n: fatura_xml(f"Z{n}", f"z{n}", "2026-12-05", BIZ, MUSTERI_A, [("x", 1, "100")]).split("?>", 1)[1]
        zarf = ('﻿<?xml version="1.0" encoding="UTF-8"?><sh:StandardBusinessDocument '
                'xmlns:sh="http://www.unece.org/cefact/namespaces/StandardBusinessDocumentHeader">'
                f'<sh:StandardBusinessDocumentHeader/><ef:Package xmlns:ef="http://gib.gov.tr/vedop3/eFatura">'
                f'<Elements>{govde(1)}{govde(2)}</Elements></ef:Package></sh:StandardBusinessDocument>').encode()
        ic = io.BytesIO()
        with zipfile.ZipFile(ic, "w") as z:
            z.writestr("zarf.xml", zarf); z.writestr("__MACOSX/._zarf.xml", b"junk")
        dis = io.BytesIO()
        with zipfile.ZipFile(dis, "w") as z:
            z.writestr("ic.zip", ic.getvalue())
        sonuc = list(bayt_oku("dis.zip", dis.getvalue()))
        self.assertEqual(sorted(f.no for f in sonuc), ["Z1", "Z2"])

    def test_fatura_olmayan_xml(self):
        from faturaci.okuyucu import bayt_oku
        [h] = list(bayt_oku("a.xml", b"<baska/>"))
        self.assertIsInstance(h, FaturaHatasi)


class CeyrekKategori(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp()); uret(d)
        self.f = [x for x in dosyalari_oku(d) if not isinstance(x, FaturaHatasi)]

    def test_ceyrek(self):
        r = rapor_olustur(self.f, "1234567890")
        self.assertEqual(list(r.ceyrekler), ["2026-Ç4"])
        self.assertEqual(r.ceyrekler["2026-Ç4"].gelir_matrah, r.toplam.gelir_matrah)

    def test_varsayilan_kategori(self):
        r = rapor_olustur(self.f, "1234567890")
        self.assertEqual(set(r.kategoriler), {"Yazılım ve bulut", "Temizlik ve bakım"})  # "Sunucu kirası", "Yedekleme"

    def test_kullanici_kurali_once_gelir(self):
        from faturaci.kategori import Kategorileyici
        r = rapor_olustur(self.f, "1234567890", Kategorileyici({"Altyapı": ["SUNUCU"]}))
        self.assertIn("Altyapı", r.kategoriler)

    def test_turkce_buyuk_harf(self):
        from faturaci.kategori import Kategorileyici, _kucuk
        self.assertEqual(_kucuk("KIRTASİYE"), "kırtasiye")


class Karsilastirma(unittest.TestCase):
    def test_ceyrek_ve_yil(self):
        from ornek_uret import fatura_xml, BIZ, MUSTERI_A
        from faturaci.okuyucu import xml_oku
        from faturaci.rapor import karsilastirma, onceki_ceyrek, yuzde
        f = [xml_oku(fatura_xml(f"K{i}", f"k{i}", t, BIZ, MUSTERI_A, [("x", 1, tutar)]).encode())
             for i, (t, tutar) in enumerate([("2025-11-01", "1000"), ("2026-08-01", "2000"), ("2026-11-01", "3000")])]
        k = {x["donem"]: x for x in karsilastirma(rapor_olustur(f, "1234567890"))}
        self.assertEqual(k["2026-Ç4"]["onceki"]["gelir"], Decimal("50.0"))
        self.assertEqual(k["2026-Ç4"]["gecen_yil"]["gelir"], Decimal("200.0"))
        self.assertIsNone(k["2025-Ç4"]["onceki"]["gelir"])
        self.assertEqual(onceki_ceyrek("2026-Ç1"), "2025-Ç4")
        self.assertEqual(yuzde(Decimal("-12.5")), "-12,5%")


class Izleme(unittest.TestCase):
    def test_degisince_uretir(self):
        from faturaci.izle import izle, imza
        d = Path(tempfile.mkdtemp())
        sayac = []
        def uret():
            sayac.append(1)
            if len(sayac) == 1:
                (d / "yeni.xml").write_text("<a/>")  # ilk üretimden sonra yeni dosya gelsin
            return 0
        izle([str(d)], uret, aralik=0, sakin=0, tur_siniri=3)
        self.assertEqual(len(sayac), 2)  # başlangıçta bir, yeni dosyada bir
        self.assertEqual(len(imza([str(d)])), 1)

    def test_izle_hatali_kaynak(self):
        with self.assertRaises(SystemExit):
            main(["izle", "/yok/boyle/klasor", "--vkn", "1234567890"])


class VergiMantigi(unittest.TestCase):
    BIZ = "1234567890"

    def _f(self, no, tarih, satici, alici, tutar, **k):
        from ornek_uret import fatura_xml
        from faturaci.okuyucu import xml_oku
        return xml_oku(fatura_xml(no, no, tarih, satici, alici, [("x", 1, tutar)], **k).encode())

    def test_iade_yonu(self):
        from ornek_uret import BIZ, MUSTERI_A, TEDARIKCI
        r = rapor_olustur([
            self._f("1", "2026-01-01", BIZ, MUSTERI_A, "1000"),
            self._f("2", "2026-01-02", MUSTERI_A, BIZ, "300", tip="IADE"),   # satıştan iade
            self._f("3", "2026-01-03", TEDARIKCI, BIZ, "500"),
            self._f("4", "2026-01-04", BIZ, TEDARIKCI, "200", tip="IADE"),   # alıştan iade
        ], self.BIZ)
        a = r.aylar["2026-01"]
        self.assertEqual((a.gelir_matrah, a.gider_matrah), (700, 300))
        self.assertEqual((a.hesaplanan_kdv, a.indirilecek_kdv), (140, 60))
        self.assertEqual(r.musteriler, {MUSTERI_A[1]: 700})
        self.assertEqual(r.tedarikciler, {TEDARIKCI[1]: 300})

    def test_eksi_tutarli_iade_ters_cevrilmez(self):
        from ornek_uret import BIZ, MUSTERI_A
        r = rapor_olustur([self._f("1", "2026-01-02", MUSTERI_A, BIZ, "-300", tip="IADE")], self.BIZ)
        self.assertEqual(r.aylar["2026-01"].gelir_matrah, -300)

    def test_alista_tevkifat(self):
        from ornek_uret import BIZ, TEDARIKCI
        r = rapor_olustur([self._f("1", "2026-01-02", TEDARIKCI, BIZ, "1000", tip="TEVKIFAT", tevkifat_orani=9)], self.BIZ)
        a = r.aylar["2026-01"]
        self.assertEqual((a.indirilecek_kdv, a.kdv2, a.tevkifat), (200, 180, 0))

    def test_devreden_zinciri(self):
        from ornek_uret import BIZ, MUSTERI_A, TEDARIKCI
        f = [self._f("1", "2026-01-01", TEDARIKCI, BIZ, "1000"),   # 200 devreder
             self._f("2", "2026-02-01", BIZ, MUSTERI_A, "500"),    # 100; devirden karşılanır
             self._f("3", "2026-03-01", BIZ, MUSTERI_A, "1000")]   # 200 - 100 devir
        r = rapor_olustur(f, self.BIZ)
        self.assertEqual([a.odenecek_kdv for a in r.aylar.values()], [0, 0, 100])
        self.assertEqual([a.devreden_kdv for a in r.aylar.values()], [200, 100, 0])
        self.assertEqual(rapor_olustur(f, self.BIZ, devreden=Decimal(100)).toplam.odenecek_kdv, 0)

    def test_csv_iade(self):
        import csv
        d = Path(tempfile.mkdtemp()); uret(d); o = d / "out"
        self.assertEqual(main([str(d), "--vkn", self.BIZ, "--devreden", "1.000,50", "-o", str(o)]), 0)
        with open(o / "faturalar.csv", encoding="utf-8-sig") as fp:
            s = {x["Fatura No"]: x for x in csv.DictReader(fp, delimiter=";")}
        self.assertEqual((s["DNM2026000000004"]["Yön"], s["DNM2026000000004"]["Matrah"]), ("Gelir", "-7500,00"))
        self.assertEqual((s["ORN2026000000007"]["Yön"], s["ORN2026000000007"]["Karşı Taraf"]), ("Gider", "Hayali Bulut Hizmetleri A.Ş."))

    def test_yabanci_host_reddedilir(self):
        import http.client, threading
        from http.server import ThreadingHTTPServer
        from faturaci.arayuz import isleyici_olustur
        s = ThreadingHTTPServer(("127.0.0.1", 0), isleyici_olustur("gizli", Path(tempfile.mkdtemp())))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            c = http.client.HTTPConnection("127.0.0.1", s.server_address[1])
            c.request("GET", "/", headers={"Host": "kotu.example"})
            y = c.getresponse()
            self.assertEqual(y.status, 403); self.assertNotIn(b"gizli", y.read())
        finally:
            s.shutdown(); s.server_close()


class GibPaketi(unittest.TestCase):
    """GİB'in resmî UBL-TR örnekleriyle sınarken bulunan durumlar."""
    VKN = "1234567890"

    def _xml(self, tip="SATIS", tutar="1000", **k):
        from ornek_uret import fatura_xml, BIZ, MUSTERI_A
        return fatura_xml("ABC2026000000001", "aaaa-1", "2026-01-05", k.pop("satici", BIZ), k.pop("alici", MUSTERI_A),
                          [("x", 1, tutar)], tip=tip, **k)

    def _rapor(self, *belgeler, vkn=VKN):
        from faturaci.okuyucu import Toplanan, bayt_oku
        t = Toplanan()
        for i, b in enumerate(belgeler):
            t.ekle(bayt_oku(f"{i}.xml", b.encode()))
        self.assertEqual(t.hatalar, [])
        return rapor_olustur(t.faturalar, vkn, yanitlar=t.yanitlar, baska=t.baska)

    def _yanit(self, kod, belge, gonderen="9876543217"):
        return f"""<ApplicationResponse xmlns="urn:oasis:names:specification:ubl:schema:xsd:ApplicationResponse-2"
          xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
          xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
          <cac:SenderParty><cac:PartyIdentification><cbc:ID schemeID="VKN">{gonderen}</cbc:ID></cac:PartyIdentification></cac:SenderParty>
          <cac:DocumentResponse><cac:Response><cbc:ResponseCode>{kod}</cbc:ResponseCode></cac:Response>
          <cac:DocumentReference><cbc:ID>{belge}</cbc:ID></cac:DocumentReference></cac:DocumentResponse></ApplicationResponse>"""

    def test_butun_iade_tipleri(self):
        for tip in ("IADE", "TEVKIFATIADE", "YTBIADE", "YTBTEVKIFATIADE"):
            t = self._rapor(self._xml(tip)).toplam
            self.assertEqual((t.gelir_matrah, t.gider_matrah), (0, -1000), tip)

    def test_reddedilen_fatura_sayilmaz(self):
        for belge in ("AAAA-1", "ABC2026000000001"):
            r = self._rapor(self._xml(), self._yanit("RED", belge))
            self.assertEqual((len(r.reddedilen), r.toplam.gelir_matrah), (1, 0))
        self.assertEqual(self._rapor(self._xml(), self._yanit("KABUL", "aaaa-1")).toplam.gelir_matrah, 1000)
        # yanıtı faturanın alıcısı vermemişse dikkate alınmaz
        self.assertEqual(self._rapor(self._xml(), self._yanit("RED", "aaaa-1", "1111111114")).toplam.gelir_matrah, 1000)

    def test_tahsil_edilmeyen_istisna_kdvsi(self):
        x = self._xml("YTBISTISNA").replace(">1200.00</cbc:TaxInclusiveAmount>", ">1000.00</cbc:TaxInclusiveAmount>") \
            .replace(">1200.00</cbc:PayableAmount>", ">1000.00</cbc:PayableAmount>")
        r = self._rapor(x)
        self.assertEqual((r.toplam.hesaplanan_kdv, r.tutarsiz), (0, []))
        self.assertEqual(list(r.oranlar.values()), [[1000, 0]])

    def test_trl_dovizde_sayilmaz(self):
        self.assertEqual(self._rapor(self._xml(para="TRL")).toplam.gelir_matrah, 1000)

    def test_yazilmamis_oran_tutardan_bulunur(self):
        r = self._rapor(self._xml().replace("<cbc:Percent>20</cbc:Percent>", ""))
        self.assertEqual(list(r.oranlar), [("gelir", Decimal(20))])

    def test_kdv_disi_vergi_ayri_toplanir(self):
        x = self._xml().replace("<cbc:Name>KDV</cbc:Name><cbc:TaxTypeCode>0015<", "<cbc:Name>ÖİV</cbc:Name><cbc:TaxTypeCode>4080<")
        r = self._rapor(x)
        self.assertEqual((r.diger_vergiler, r.toplam.hesaplanan_kdv), ({("gelir", "ÖİV"): 200}, 0))

    def test_irsaliye_hata_degildir(self):
        r = self._rapor("\n<DespatchAdvice/>", self._xml())
        self.assertEqual([b.tur for b in r.baska], ["e-İrsaliye"])

    def test_tutar_oku(self):
        from faturaci.rapor import tutar_oku
        for g, b in (("1.250,50", "1250.50"), ("1250.50", "1250.50"), ("1.250", "1250"), ("0", "0")):
            self.assertEqual(tutar_oku(g), Decimal(b))
        for kotu in ("-5", "abc", "nan", ""):
            with self.assertRaises(ValueError):
                tutar_oku(kotu)

    @unittest.skipUnless(__import__("os").environ.get("GIB_PAKETI"), "GIB_PAKETI=<GİB örnek XML klasörü> ile çalışır")
    def test_resmi_paket(self):
        import os
        from faturaci.okuyucu import Toplanan
        t = Toplanan().ekle(dosyalari_oku(os.environ["GIB_PAKETI"]))
        self.assertTrue(t.faturalar)
        for f in t.faturalar:
            self.assertTrue(f.tarih and f.satici_vkn and f.odenecek, f.kaynak)


class SadeOranTest(unittest.TestCase):
    def test_tam_sayi_oranlar_bilimsel_gosterimle_yazilmaz(self):
        from decimal import Decimal
        from faturaci.dogrula import sade_oran
        for girdi, beklenen in [("20.00", "20"), ("10", "10"), ("1.00", "1"), ("0", "0"), ("0.50", "0.5"), ("18", "18")]:
            self.assertEqual(str(sade_oran(Decimal(girdi))), beklenen)


if __name__ == "__main__": unittest.main()
