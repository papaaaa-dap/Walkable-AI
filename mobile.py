"""Server HTTPS lokal dan jendela pemindai QR untuk Walkable AI."""
import argparse
import hmac
import ipaddress
import json
import re
import secrets
import socket
import ssl
import threading
import tkinter as tk
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tkinter import messagebox

import cv2
import qrcode
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from PIL import ImageTk

from media import ROOT
from mobile_data import folder, history, inspect_photo, inspect_video, report

WEB = ROOT / "mobile_web"
MIME = {"/": ("index.html", "text/html; charset=utf-8"),
        "/icon.svg": ("icon.svg", "image/svg+xml"),
        "/app.js": ("app.js", "text/javascript; charset=utf-8"),
        "/app.css": ("app.css", "text/css; charset=utf-8")}
MAX_IMAGE = 16 * 1024 * 1024
MAX_VIDEO = 200 * 1024 * 1024


def local_ip():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            # Pemilihan rute lokal saja, tidak mengirim paket.
            sock.connect(("192.0.2.1", 80))
            ip = ipaddress.IPv4Address(sock.getsockname()[0])
            if ip.is_private:
                return str(ip)
        except OSError:
            pass
    return "127.0.0.1"


def certificate(address, home):
    home.mkdir(parents=True, exist_ok=True)
    cert, key = home / f"{address}.pem", home / f"{address}.key"
    now = datetime.now(timezone.utc)
    if cert.exists() and key.exists():
        old = x509.load_pem_x509_certificate(cert.read_bytes())
        if old.not_valid_after_utc > now + timedelta(days=1):
            return cert, key
    private = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Walkable AI lokal")])
    leaf = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(private.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(minutes=10)).not_valid_after(now+timedelta(days=90))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(address))]), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .sign(private, hashes.SHA256()))
    key.write_bytes(private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    cert.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    return cert, key


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, status, data, mime="application/json", filename=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Permissions-Policy", "camera=(self), geolocation=(self), microphone=()")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; "
                         "media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def fail(self, status, message):
        self.close_connection = True
        self.reply(status, {"error": message})

    def authorized(self):
        token = self.headers.get("X-Session", "")
        self.device = self.headers.get("X-Device", "")
        if (not hmac.compare_digest(token.encode(), self.server.token.encode())
                or not re.fullmatch("[a-f0-9]{48}", self.device)):
            self.fail(401, "Sesi berakhir. Pindai ulang QR di laptop.")
            return False
        return True

    def do_GET(self):
        if self.path in MIME:
            name, mime = MIME[self.path]
            self.reply(200, (WEB / name).read_bytes(), mime)
            return
        if not self.authorized():
            return
        if self.path == "/api/session":
            self.server.connected.set()
            self.reply(200, {"ready":True})
        elif self.path == "/api/history":
            self.reply(200, history(self.device))
        elif match := re.fullmatch(r"/api/photo/([a-f0-9]{24})", self.path):
            path = folder(self.device) / (match[1]+".jpg")
            if path.is_file():
                self.reply(200, path.read_bytes(), "image/jpeg")
            else:
                self.fail(404, "Foto tidak tersedia.")
        elif match := re.fullmatch(r"/api/report/(all|[a-f0-9]{24})", self.path):
            rows = [r for r in history(self.device) if match[1] in ("all", r["id"])]
            if not rows:
                return self.fail(404, "Belum ada pemeriksaan.")
            self.reply(200, report(self.device, rows), "application/pdf", "Walkable-AI.pdf")
        else:
            self.fail(404, "Tidak ditemukan.")

    def do_POST(self):
        if not self.authorized():
            return
        if self.path not in ("/api/live", "/api/camera", "/api/gallery", "/api/video-record", "/api/video-gallery"):
            return self.fail(404, "Tidak ditemukan.")
        is_video = self.path.startswith("/api/video-")
        limit = MAX_VIDEO if is_video else MAX_IMAGE
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if not 0 < size <= limit:
            return self.fail(413, "Video melebihi batas 200 MB. Coba klip lebih pendek." if is_video else "Pilih gambar hingga 16 MB.")
        if is_video:
            import os, tempfile
            mime = self.headers.get("Content-Type", "")
            suffix = ".webm" if "webm" in mime.lower() else ".mov" if "quicktime" in mime.lower() else ".mp4"
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                remaining = size
                while remaining > 0:
                    chunk = self.rfile.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    tmp.write(chunk)
                    remaining -= len(chunk)
                tmp_path = tmp.name
            if remaining != 0:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                return self.fail(400, "Data tidak lengkap.")
        else:
            data = self.rfile.read(size)
            if len(data) != size:
                return self.fail(400, "Data tidak lengkap.")
        live = self.path == "/api/live"
        if not self.server.model.acquire(timeout=0 if live else 25):
            if is_video:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            return self.fail(429, "Model sedang dipakai. Coba lagi sebentar.")
        try:
            if is_video:
                result = inspect_video(self.device, Path(tmp_path), self.path[5:],
                                       self.headers.get("X-Location"),
                                       self.headers.get("Content-Type", ""))
            else:
                result = inspect_photo(self.device, data, self.path[5:], self.headers.get("X-Location"))
        except ValueError as exc:
            return self.fail(400, str(exc))
        except Exception:
            return self.fail(500, "Analisis gagal. Periksa model dan penyimpanan di laptop.")
        finally:
            self.server.model.release()
            if is_video:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
        self.reply(200, result)


class LocalServer(ThreadingHTTPServer):
    # TLS handshake dijalankan di thread klien agar koneksi lambat tidak menahan klien lain.
    def finish_request(self, request, client_address):
        request.settimeout(60)
        try:
            with self.context.wrap_socket(request, server_side=True) as conn:
                super().finish_request(conn, client_address)
        except (ssl.SSLError, ConnectionError, TimeoutError):
            pass


def make_server(address, port, cert, key):
    cv2.setNumThreads(2)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    server = LocalServer((address, port), Handler)
    server.context = context
    server.model = threading.Lock()
    server.connected = threading.Event()
    server.token = secrets.token_urlsafe(24)
    server.url = f"https://{address}:{server.server_port}/#{server.token}"
    return server


def qr_window(root, server, cert):
    root.title("Walkable AI Mobile")
    root.configure(bg="#0b2022")
    root.resizable(False, False)
    def line(value, size=11, color="white", bold=False, pad=4):
        label = tk.Label(root, text=value, fg=color, bg="#0b2022", justify="center",
                         font=("Segoe UI", size, "bold" if bold else "normal"))
        label.pack(padx=26, pady=pad)
        return label
    line("Walkable AI  /  Mobile", 18, "#83f5d6", True, (20, 4))
    line("Sambungkan HP ke Wi-Fi yang sama,\nlalu pindai dengan kamera HP.")
    qr = qrcode.make(server.url, box_size=7, border=4).get_image().convert("RGB")
    image = ImageTk.PhotoImage(qr)
    tk.Label(root, image=image, bd=0).pack(pady=12)
    state = line("Menunggu HP", 11, "#83f5d6", True)
    line(server.url.split("#")[0], 11)
    def copy():
        root.clipboard_clear()
        root.clipboard_append(server.url)
        button.config(text="Tautan disalin")
        root.after(2000, lambda: button.config(text="Salin tautan sesi"))
    button = tk.Button(root, text="Salin tautan sesi", command=copy, bg="#83f5d6",
                       fg="#092523", relief="flat", font=("Segoe UI", 10, "bold"), padx=20, pady=6)
    button.pack(pady=5)
    if server.server_address[0] == "127.0.0.1":
        line("Wi-Fi belum terdeteksi. Sambungkan dan buka ulang.", color="#ffda88")
    digest = x509.load_pem_x509_certificate(Path(cert).read_bytes()).fingerprint(hashes.SHA256()).hex()
    line("Sidik jari sertifikat lokal · SHA-256\n"+digest[:32]+"\n"+digest[32:], 9, "#b1cac7")
    line("Jaga QR tetap pribadi. Tutup jendela untuk mengakhiri sesi.", 9, "#b1cac7", pad=(5, 16))
    def update():
        if server.connected.is_set():
            state.config(text="QR berhasil dipindai")
        else:
            root.after(600, update)
    update()
    root.deiconify()
    root.mainloop()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ip", default=local_ip())
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--cert", type=Path)
    parser.add_argument("--key", type=Path)
    args = parser.parse_args()
    address = ipaddress.IPv4Address(args.ip)
    if not address.is_private or address.is_unspecified or address.is_reserved:
        parser.error("Pilih alamat IPv4 lokal laptop.")
    if bool(args.cert) != bool(args.key):
        parser.error("Sertakan --cert dan --key bersama.")
    root = tk.Tk()
    root.withdraw()
    try:
        cert, key = ((args.cert, args.key) if args.cert else
                     certificate(str(address), ROOT / ".mobile-tls"))
        server = make_server(str(address), args.port, cert, key)
    except (OSError, ValueError) as exc:
        messagebox.showerror("Walkable AI Mobile", f"Tidak bisa membuka server lokal.\n{exc}", parent=root)
        root.destroy()
        return
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        qr_window(root, server, cert)
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
