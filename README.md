# Faturacı

**e-Fatura / e-Arşiv XML'lerinizden tek komutla gelir-gider ve KDV raporu.** Tamamen çevrimdışı çalışır: verileriniz bilgisayarınızdan çıkmaz.

Serbest çalışanlar ve küçük işletmeler her ay GİB portalından ya da entegratörden indirdikleri faturaları Excel'e elle geçiriyor. Faturacı bu XML'leri (UBL-TR) okur ve şunları çıkarır:

- Aylık **gelir, gider, kâr** ve **hesaplanan / indirilecek / net KDV** (tevkifat dahil)
- **KDV oranına göre döküm** (%1 / %10 / %20 …): beyannamedeki satırlarla aynı mantıkta
- Aranabilir, süzülebilir **fatura listesi**
- En büyük müşteri ve tedarikçiler
- **Kontroller:** mükerrer faturalar (aynı ETTN), döviz faturaları, size ait olmayan faturalar, bozuk dosyalar,
  **hesabı tutmayan faturalar** (KDV × oran, matrah + vergi, ödenecek tutar) ve **geçersiz VKN/TCKN'ler**
- Grafikli, tek dosyalık **HTML rapor** (koyu tema destekli) ve Excel'de doğrudan açılan **CSV**

## Kurulum

```bash
pip install git+https://github.com/<kullanici>/faturaci
```

Python 3.10+ yeterlidir; başka bağımlılık yoktur.

## Kullanım

```bash
faturaci ~/Indirilenler/faturalar --vkn 1234567890 --ac
```

Klasörler alt klasörleriyle birlikte, `.zip` arşivleri ise içleriyle birlikte taranır. Birden fazla kaynak verebilirsiniz.

| Seçenek | Açıklama |
|---|---|
| `--vkn` | Sizin VKN'niz ya da TCKN'niz. Faturanın gelir mi gider mi olduğunu bununla belirler; sağlama hanesi de kontrol edilir |
| `-o` | Çıktı klasörü (varsayılan `faturaci-rapor/`) |
| `--ac` | Raporu tarayıcıda açar |
| `--ay 2026-11` | Yalnızca bir ay |
| `--baslangic` / `--bitis` | Tarih aralığı (YYYY-AA-GG, iki uç dahil) |
| `--json` | Özeti JSON olarak verir (başka araçlara bağlamak için) |

## Deneyin

```bash
python tests/ornek_uret.py
PYTHONPATH=src python -m faturaci tests/ornekler --vkn 1234567890 --ac
```

Örnek faturalar tamamen kurgusaldır.

## Kurallar

- İade faturaları (`IADE`) eksi olarak sayılır.
- Satışta alıcının tevkif ettiği KDV, ödenecek KDV'den düşülür.
- Döviz cinsinden faturalar TL toplamına katılmaz, ayrıca listelenir.
- **Net KDV yalnızca tahmindir:** devreden KDV ve istisnalar hesaba katılmaz. Beyanname için mali müşavirinize danışın.

## Test

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## Lisans

MIT
