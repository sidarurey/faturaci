# Faturacı

[![tests](https://github.com/sidarurey/faturaci/actions/workflows/test.yml/badge.svg)](https://github.com/sidarurey/faturaci/actions/workflows/test.yml)

**e-Fatura / e-Arşiv XML'lerinizden tek komutla gelir-gider ve KDV raporu.** Tamamen çevrimdışı çalışır: verileriniz bilgisayarınızdan çıkmaz.

Serbest çalışanlar ve küçük işletmeler her ay GİB portalından ya da entegratörden indirdikleri faturaları Excel'e elle geçiriyor. Faturacı bu XML'leri (UBL-TR) okur ve şunları çıkarır:

- Aylık **gelir, gider, kâr** ve **hesaplanan / indirilecek / net KDV** (tevkifat dahil)
- **KDV oranına göre döküm** (%1 / %10 / %20 …): beyannamedeki satırlarla aynı mantıkta
- **Ba-Bs hazırlığı:** aylık, firma bazında, eşiği aşan alış (Ba) ve satışlar (Bs), iadeler düşülmüş olarak
- **Çeyreklik özet ve karşılaştırma:** geçici vergi dönemlerine göre gelir, gider ve kâr; önceki çeyreğe ve geçen yılın aynı çeyreğine göre yüzde değişim
- **Klasör izleme:** `faturaci izle` komutu, klasöre yeni fatura düştükçe raporu kendiliğinden günceller
- **Gider kategorileri:** yazılım ve bulut, kira, iletişim, ulaşım… Kurallara göre otomatik atanır, kendi kurallarınızı da verebilirsiniz
- Aranabilir, süzülebilir **fatura listesi**
- En büyük müşteri ve tedarikçiler
- **Kontroller:** mükerrer faturalar (aynı ETTN), döviz faturaları, size ait olmayan faturalar, bozuk dosyalar,
  **hesabı tutmayan faturalar** (KDV × oran, matrah + vergi, ödenecek tutar) ve **geçersiz VKN/TCKN'ler**
- **Gerçek dosyalarla uyumlu:** GİB zarfları (bir dosyada birden çok fatura), iç içe zip'ler, BOM'lu dosyalar
- **Döviz faturaları** faturanın içindeki kurla TL'ye çevrilir. Kur bilgisi olmayan faturalar ayrıca listelenir
- Grafikli, tek dosyalık **HTML rapor** (koyu tema destekli, yazdırılabilir)
- Mali müşavirinize gönderebileceğiniz **Excel dosyası** (.xlsx): Özet, Çeyrekler, KDV Oranları, Gider Kategorileri, Ba-Bs, Faturalar ve Uyarılar sayfaları; sayılar toplanabilir, sütunlar süzülebilir
- Excel'de doğrudan açılan **CSV**
- Komut satırı bilmeyenler için **sürükle-bırak arayüz**


![Örnek faturalardan üretilmiş HTML rapor](docs/rapor.png)
<sub>Ekran görüntüsü depodaki örnek faturalardan (<code>tests/ornekler</code>) üretildi; tutarlar uydurmadır.</sub>

## Kurulum

```bash
pip install git+https://github.com/sidarurey/faturaci
```

Python 3.10+ yeterlidir; başka bağımlılık yoktur.

## Kullanım

### Arayüzle (en kolayı)

```bash
faturaci arayuz
```

Tarayıcıda bir sayfa açılır. VKN'nizi yazıp XML ya da .zip dosyalarınızı sürükleyin; rapor yeni sekmede açılır, Excel dosyası da indirilebilir. Sunucu yalnızca kendi bilgisayarınızdan (127.0.0.1) erişilebilir, her oturum için tek kullanımlık bir anahtarla korunur ve kapatıldığında geçici dosyalar silinir.

### Komut satırıyla

```bash
faturaci ~/Indirilenler/faturalar --vkn 1234567890 --ac
```

### Klasörü izleyerek

```bash
faturaci izle ~/Faturalar --vkn 1234567890 -o ~/Faturalar/rapor --aralik 5
```

Entegratörden indirdiğiniz dosyaları klasöre attıkça rapor birkaç saniye içinde güncellenir. Kopyalaması süren dosyalar beklenir, yarım hâlleri okunmaz.

Çıktı klasöründe `rapor.html`, `rapor.xlsx` ve `faturalar.csv` dosyaları oluşur. Klasörler alt klasörleriyle birlikte, `.zip` arşivleri ise içleriyle birlikte taranır. Birden fazla kaynak verebilirsiniz.

| Seçenek | Açıklama |
|---|---|
| `--vkn` | Sizin VKN'niz ya da TCKN'niz. Faturanın gelir mi gider mi olduğunu bununla belirler; sağlama hanesi de kontrol edilir |
| `-o` | Çıktı klasörü (varsayılan `faturaci-rapor/`) |
| `--ac` | Raporu tarayıcıda açar |
| `--ay 2026-11` | Yalnızca bir ay |
| `--baslangic` / `--bitis` | Tarih aralığı (YYYY-AA-GG, iki uç dahil) |
| `--kategoriler kurallar.json` | Kendi gider kuralları; varsayılanlardan önce denenir |
| `--babs-esik 5000` | Ba-Bs eşiği, KDV hariç TL. Mevzuatla değişebilir, güncel tutarı doğrulayın |
| `--json` | Özeti JSON olarak verir (başka araçlara bağlamak için) |

## Deneyin

```bash
python tests/ornek_uret.py
PYTHONPATH=src python -m faturaci tests/ornekler --vkn 1234567890 --ac
```

Örnek faturalar tamamen kurgusaldır.

## Kendi gider kategorileriniz

```json
{
  "Altyapı": ["sunucu", "aws", "hetzner"],
  "Eğitim": ["kurs", "udemy", "kitap"]
}
```

Kelimeler kalem adlarında ve satıcı adında aranır; Türkçe büyük/küçük harf farkı gözetilmez. Hiçbir kurala uymayan giderler "Diğer" olarak görünür.

## Kurallar

- İade faturaları (`IADE`) eksi olarak sayılır.
- Satışta alıcının tevkif ettiği KDV, ödenecek KDV'den düşülür.
- Döviz faturaları faturadaki `PricingExchangeRate` kuruyla TL'ye çevrilir. Kur yoksa TL toplamına katılmaz, ayrıca listelenir.
- **Net KDV yalnızca tahmindir:** devreden KDV ve istisnalar hesaba katılmaz. Beyanname için mali müşavirinize danışın.

## Geliştirme

### Test

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

### Yayınlama

`v*` etiketi itildiğinde [yayin](.github/workflows/yayin.yml) iş akışı testleri çalıştırır, paketi derler ve PyPI'a yükler. İlk yükleme öncesinde bir kez yapılması gerekenler:

1. pypi.org'da *Publishing → Add a new pending publisher*: proje `faturaci`, depo `sidarurey/faturaci`, iş akışı `yayin.yml`, ortam `pypi`
2. GitHub'da *Settings → Secrets and variables → Actions → Variables*: `PYPI_HAZIR` = `true`
3. `git tag v1.1.0 && git push --tags`

## Lisans

MIT
