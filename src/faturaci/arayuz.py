"""Yerel sürükle-bırak arayüzü: `faturaci arayuz`

Yalnızca 127.0.0.1'i dinler; dosyalar bu bilgisayardan çıkmaz, diske yazılmaz.
"""
from __future__ import annotations

import base64
import json
import secrets
import tempfile
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .disa_aktar import html_yaz
from .dogrula import vkn_gecerli
from .excel import xlsx_yaz
from .okuyucu import Toplanan, bayt_oku
from .rapor import rapor_olustur, tutar_oku

AZAMI_BOYUT = 200 * 1024 * 1024  # 200 MB

SAYFA = """<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Faturacı</title>
<style>
:root{--bg:#f6f7f9;--kart:#fff;--yazi:#1c2430;--soluk:#677385;--vurgu:#2f7d5b;--cizgi:#d6dbe2}
@media(prefers-color-scheme:dark){:root{--bg:#12161c;--kart:#1b2129;--yazi:#e6e9ee;--soluk:#97a2b3;--cizgi:#2f3843}}
body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--yazi)}
main{max-width:620px;margin:8vh auto;padding:0 20px}h1{margin:0}p{color:var(--soluk)}
label{display:block;font-weight:600;margin:20px 0 6px}
input[type=text]{width:100%;box-sizing:border-box;font:inherit;padding:10px 12px;border:1px solid var(--cizgi);border-radius:8px;background:var(--kart);color:var(--yazi)}
#alan{margin-top:20px;border:2px dashed var(--cizgi);border-radius:14px;padding:40px 20px;text-align:center;background:var(--kart);cursor:pointer}
#alan.ustunde{border-color:var(--vurgu)}button{margin-top:20px;width:100%;font:inherit;font-weight:600;padding:12px;border:0;border-radius:10px;background:var(--vurgu);color:#fff;cursor:pointer}
button:disabled{opacity:.5;cursor:default}#durum{min-height:1.5em;margin-top:12px}.hata{color:#c2573a}a{color:var(--vurgu)}@media(prefers-color-scheme:dark){a{color:#6cc39a}.hata{color:#e58468}}small{color:var(--soluk)}
</style></head><body><main>
<h1>Faturacı</h1><p>e-Fatura / e-Arşiv XML'lerini veya GİB'den indirdiğiniz .zip dosyalarını bırakın. Hiçbir veri bu bilgisayardan çıkmaz.</p>
<label for="vkn">VKN / TCKN'niz</label><input id="vkn" type="text" inputmode="numeric" maxlength="11" autocomplete="off" placeholder="1234567890">
<label for="devreden">Önceki aydan devreden KDV <small>(isteğe bağlı)</small></label><input id="devreden" type="text" inputmode="decimal" autocomplete="off" placeholder="0,00">
<div id="alan" tabindex="0" role="button">Dosyaları buraya sürükleyin<br><small>ya da seçmek için tıklayın</small></div>
<input id="dosya" type="file" multiple accept=".xml,.zip" hidden>
<button id="git" disabled>Rapor oluştur</button><div id="durum" role="status"></div>
<script>
const TOKEN="__TOKEN__";let dosyalar=[];const $=i=>document.getElementById(i);
const yenile=()=>{$('git').disabled=!(dosyalar.length&&/^\\d{10,11}$/.test($('vkn').value));
 $('alan').innerHTML=dosyalar.length?`<b>${dosyalar.length} dosya</b> seçildi<br><small>eklemek için tekrar bırakın</small>`:'Dosyaları buraya sürükleyin<br><small>ya da seçmek için tıklayın</small>'};
const ekle=l=>{dosyalar.push(...[...l].filter(f=>/\\.(xml|zip)$/i.test(f.name)));yenile()};
$('alan').onclick=()=>$('dosya').click();$('alan').onkeydown=e=>{if(e.key==='Enter'||e.key===' ')$('dosya').click()};
$('dosya').onchange=e=>ekle(e.target.files);$('vkn').oninput=yenile;
['dragenter','dragover'].forEach(t=>$('alan').addEventListener(t,e=>{e.preventDefault();$('alan').classList.add('ustunde')}));
['dragleave','drop'].forEach(t=>$('alan').addEventListener(t,e=>{e.preventDefault();$('alan').classList.remove('ustunde')}));
$('alan').addEventListener('drop',e=>ekle(e.dataTransfer.files));
const b64=f=>new Promise((ok,hata)=>{const r=new FileReader();r.onload=()=>ok(r.result.split(',')[1]);r.onerror=hata;r.readAsDataURL(f)});
$('git').onclick=async()=>{$('git').disabled=true;$('durum').className='';$('durum').textContent='Okunuyor…';
 try{const veri=await Promise.all(dosyalar.map(async f=>({ad:f.name,icerik:await b64(f)})));
  const y=await fetch('/rapor',{method:'POST',headers:{'Content-Type':'application/json','X-Token':TOKEN},body:JSON.stringify({vkn:$('vkn').value,devreden:$('devreden').value,dosyalar:veri})});
  const j=await y.json();if(!y.ok)throw new Error(j.hata);
  $('durum').innerHTML=`${j.ozet} · <a href="/indir/${j.id}/rapor.xlsx">Excel'i indir</a>`;window.open('/indir/'+j.id+'/rapor.html','_blank');
 }catch(e){$('durum').className='hata';$('durum').textContent=e.message}finally{yenile()}};
</script></main></body></html>"""


def isleyici_olustur(token: str, depo: Path):
    class Isleyici(BaseHTTPRequestHandler):
        def log_message(self, *a):  # sessiz
            pass

        def _gonder(self, kod: int, govde: bytes, tur: str, ek: dict | None = None):
            self.send_response(kod)
            self.send_header("Content-Type", tur)
            self.send_header("Content-Length", str(len(govde)))
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (ek or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(govde)

        def _json(self, kod: int, veri: dict):
            self._gonder(kod, json.dumps(veri, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _yerel_mi(self) -> bool:
            # Kötü niyetli bir site alan adını 127.0.0.1'e yönlendirip anahtarı okuyamasın (DNS rebinding).
            return (self.headers.get("Host") or "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

        def do_GET(self):
            if not self._yerel_mi():
                return self._gonder(403, b"Yetkisiz", "text/plain")
            if self.path == "/":
                return self._gonder(200, SAYFA.replace("__TOKEN__", token).encode(), "text/html; charset=utf-8")
            parca = self.path.strip("/").split("/")
            if len(parca) == 3 and parca[0] == "indir" and parca[2] in ("rapor.html", "rapor.xlsx") and parca[1].isalnum():
                yol = depo / parca[1] / parca[2]
                if yol.is_file():
                    tur = "text/html; charset=utf-8" if parca[2].endswith("html") else \
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    ek = {"Content-Disposition": 'attachment; filename="faturaci-rapor.xlsx"'} if parca[2].endswith("xlsx") else {}
                    return self._gonder(200, yol.read_bytes(), tur, ek)
            self._gonder(404, b"Bulunamadi", "text/plain")

        def do_POST(self):
            if not self._yerel_mi() or self.path != "/rapor" or self.headers.get("X-Token") != token:
                return self._json(403, {"hata": "Yetkisiz istek"})
            uzunluk = int(self.headers.get("Content-Length") or 0)
            if uzunluk > AZAMI_BOYUT:
                return self._json(413, {"hata": "Dosyalar çok büyük (en fazla 200 MB)"})
            try:
                istek = json.loads(self.rfile.read(uzunluk))
                vkn = str(istek["vkn"]).strip()
                dosyalar = istek["dosyalar"]
            except Exception:
                return self._json(400, {"hata": "İstek okunamadı"})
            if not vkn_gecerli(vkn):
                return self._json(400, {"hata": f"{vkn} geçerli bir VKN/TCKN değil"})

            try:
                devreden = tutar_oku(str(istek.get("devreden") or "0"))
            except ValueError:
                return self._json(400, {"hata": "Devreden KDV sıfır ya da pozitif bir tutar olmalı"})

            t = Toplanan()
            for d in dosyalar:
                t.ekle(bayt_oku(d["ad"], base64.b64decode(d["icerik"])))
            faturalar, hatalar = t.faturalar, t.hatalar
            if not faturalar:
                return self._json(400, {"hata": "Hiç fatura okunamadı"})

            r = rapor_olustur(faturalar, vkn, devreden=devreden, yanitlar=t.yanitlar, baska=t.baska)
            kimlik = secrets.token_hex(8)
            klasor = depo / kimlik
            klasor.mkdir()
            html_yaz(r, klasor / "rapor.html", hatalar)
            xlsx_yaz(r, klasor / "rapor.xlsx", hatalar)
            self._json(200, {"id": kimlik, "ozet": f"{len(faturalar)} fatura okundu, {r.toplam.fatura_sayisi} tanesi hesaba katıldı"})

    return Isleyici


def calistir(port: int = 0, tarayici: bool = True) -> None:
    token = secrets.token_urlsafe(16)
    with tempfile.TemporaryDirectory(prefix="faturaci-") as gecici:
        sunucu = ThreadingHTTPServer(("127.0.0.1", port), isleyici_olustur(token, Path(gecici)))
        adres = f"http://127.0.0.1:{sunucu.server_address[1]}/"
        print(f"Faturacı arayüzü: {adres}  (kapatmak için Ctrl+C)")
        if tarayici:
            webbrowser.open(adres)
        try:
            sunucu.serve_forever()
        except KeyboardInterrupt:
            print("\nKapatıldı; geçici raporlar silindi.")
        finally:
            sunucu.server_close()
