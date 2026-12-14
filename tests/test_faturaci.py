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
    def test_okuma(self): self.assertEqual(len(self.h), 1); self.assertEqual(len(self.f), 10)
    def test_kontroller(self):
        self.assertEqual(len(self.r.mukerrer), 1); self.assertEqual(len(self.r.doviz), 1); self.assertEqual(len(self.r.ilgisiz), 1)
    def test_kasim(self):
        k = self.r.aylar["2026-11"]
        self.assertEqual(k.gelir_matrah, Decimal("59500"))  # 27000 + 40000 - 7500 iade
        self.assertEqual(k.tevkifat, Decimal("5600.00"))
        self.assertEqual(k.gider_matrah, Decimal("3500"))
    def test_tl(self): self.assertEqual(tl(Decimal("1234567.8")), "1.234.567,80 ₺")
    def test_vkn(self): self.assertTrue(vkn_gecerli("1234567890")); self.assertFalse(vkn_gecerli("1234567891"))
    def test_cli(self):
        o = self.d / "out"
        self.assertEqual(main([str(self.d), "--vkn", "1234567890", "-o", str(o)]), 0)
        self.assertIn("Net KDV", (o / "rapor.html").read_text())
if __name__ == "__main__": unittest.main()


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
