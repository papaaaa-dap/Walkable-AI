"""Uji alur mobile di Edge. Gunakan data sementara dan kamera simulasi dari dataset."""
import io
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from mobile import certificate, make_server
from mobile_data import decode
from media import ROOT, OUT


def run():
    target = OUT / "uji-mobile"
    target.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as pw:
        home = Path(temp)
        source = ROOT / "dataset/raw/foto/IMG_1131.HEIC"
        buf = io.BytesIO()
        decode(source.read_bytes(), True).save(buf, "JPEG")
        movie = home / "kamera.mjpeg"
        movie.write_bytes(buf.getvalue()*40)
        host = "127.0.0.1"
        server = make_server(host, 0, *certificate(host, home))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="msedge", headless=True, args=[
            "--use-fake-device-for-media-stream", "--use-file-for-fake-video-capture="+str(movie)])
        try:
            with patch("mobile_data.ARCHIVE", home / "uji"):
                context = browser.new_context(viewport={"width":390,"height":844},
                    is_mobile=True,has_touch=True,ignore_https_errors=True,
                    geolocation={"latitude":-7.27,"longitude":112.75,"accuracy":8},
                    permissions=["camera","geolocation"])
                page = context.new_page()
                errors = []
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.on("console",lambda msg:print(msg.type, msg.text[:140]) if msg.type=="error" else None)
                page.goto(server.url)
                try:
                    page.wait_for_selector('#stats[data-condition]:not([data-condition=""])',timeout=35000)
                except Exception:
                    print(page.locator("body").inner_text(), errors)
                    raise
                print('Direct', page.locator("#stats").inner_text(), flush=True)
                page.screenshot(path=target / "kamera.png")
                assert not list((home / "uji").rglob("*.jpg"))
                page.locator("#gps").click()
                page.wait_for_selector('#gps[aria-pressed="true"]')
                page.locator("#shutter").click()
                page.wait_for_selector("#detail")
                assert "-7.27" in page.locator("#place").inner_text()
                page.screenshot(path=target / "hasil.png")
                page.locator("#close").click()
                page.set_viewport_size({"width":844,"height":390})
                page.wait_for_selector('#stats[data-condition]:not([data-condition=""])')
                page.screenshot(path=target / "landscape.png")
                page.locator("#gps").click()
                page.locator("#picker").set_input_files(source)
                page.wait_for_selector("#detail")
                assert "tidak disertakan" in page.locator("#place").inner_text()
                print('Gallery', page.locator("#verdict").inner_text(), flush=True)
                page.locator("#close").click()
                page.set_viewport_size({"width":390,"height":844})
                page.locator("#history").click()
                page.wait_for_selector("#entries button")
                assert page.locator("#entries button").count()==2
                page.screenshot(path=target / "riwayat.png")
                for which in ["semua", "satu"]:
                    if which=="satu":
                        page.locator("#entries button").first.click()
                        page.wait_for_selector("#detail")
                    with page.expect_download() as req:
                        page.locator("#export").click()
                    pdf = target / (which+".pdf")
                    req.value.save_as(pdf)
                    assert pdf.read_bytes().startswith(b"%PDF-")
                page.locator("#back").click()
                page.wait_for_selector("#entries")
                other = browser.new_context(ignore_https_errors=True,permissions=[])
                second = other.new_page()
                second.goto(server.url)
                second.locator("#history").click()
                second.get_by_text("Belum ada pemeriksaan.", exact=False).wait_for()
                other.close()
                assert not errors, errors
                print("OK - kamera, GPS, galeri, riwayat terpisah, laporan per foto dan gabungan")
        finally:
            browser.close()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    run()
