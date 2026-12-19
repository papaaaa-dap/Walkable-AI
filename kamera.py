"""Pembacaan media, inferensi dan penggambaran berjalan secara terpisah."""
import queue
from concurrent.futures import ThreadPoolExecutor
from ipaddress import IPv4Address
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import cv2
from cv2_enumerate_cameras import enumerate_cameras, supported_backends
from PIL import Image, ImageTk

from analisis_langsung import analyze
from gerak import Overlay
from media import PHOTOS, VIDEOS, source_image
from tampilan_langsung import compose


ANDROID_USB = "Android via USB (DroidCam)"


def usb_gateway():
    # Hanya baca gateway adaptor tethering USB aktif, tanpa mencoba router Wi-Fi.
    script = r"""
    $ErrorActionPreference = 'Stop'
    Get-CimInstance Win32_NetworkAdapter -Filter 'NetConnectionStatus=2' |
        Where-Object { $_.PNPDeviceID -like 'USB\*' -and
            ($_.ServiceName -match 'rndis|usbncm' -or $_.Name -match 'NDIS|USB NCM|USB tether') } |
        ForEach-Object {
            (Get-CimInstance Win32_NetworkAdapterConfiguration -Filter "Index=$($_.Index)").DefaultIPGateway
        }
    """
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=7, check=True,
            creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError("Gagal membaca adaptor USB Windows.") from exc
    gateways = set()
    for line in result.stdout.splitlines():
        try:
            address = IPv4Address(line.strip())
        except ValueError:
            continue
        if address.is_private and not (address.is_loopback or address.is_link_local or address.is_reserved or address.is_unspecified):
            gateways.add(str(address))
    if not gateways:
        raise OSError("Aktifkan tethering USB di HP, lalu pilih ulang di Sumber.")
    if len(gateways) > 1:
        raise OSError("Sisakan satu HP dengan tethering USB aktif.")
    return gateways.pop()


def camera_sources():
    # DirectShow juga mencakup kamera virtual yang tidak ada di Media Foundation.
    sources = []
    seen = set()
    for backend in sorted(supported_backends, key=lambda api: api != cv2.CAP_DSHOW):
        try:
            devices = enumerate_cameras(backend)
        except (OSError, RuntimeError, cv2.error):
            continue
        # Simpan kamera bernama sama pada satu backend, hindari entri ganda antar-backend.
        sources.extend(device for device in devices if device.name not in seen)
        seen.update(device.name for device in devices)
    return sources


def camera_key(device):
    # Nomor kamera bisa berubah setelah kabel USB dicabut.
    identity = device.path.casefold() if device.path else (device.name, device.index)
    return device.backend, identity


def open_camera(source):
    if source is None:
        return cv2.VideoCapture(0)
    if source == ANDROID_USB:
        return cv2.VideoCapture(f"http://{usb_gateway()}:4747/video", cv2.CAP_FFMPEG,
                                [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 4500,
                                 cv2.CAP_PROP_READ_TIMEOUT_MSEC, 2500])
    for device in enumerate_cameras(source.backend):
        if camera_key(device) == camera_key(source):
            return cv2.VideoCapture(device.index, device.backend)
    raise OSError("Kamera terputus. Pilih ulang di Sumber.")


def stream(path, stop, send, source=None):
    if path is not None and path.suffix.lower() in PHOTOS:
        image = source_image({"path":str(path.resolve()),"jenis":"foto"})
        image.thumbnail((1280,960),Image.Resampling.LANCZOS)
        send("preview", image)
        if not stop.is_set():
            send("frame", (analyze(image), None))
        return
    camera = path is None
    cap = open_camera(source) if camera else cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            if camera and source == ANDROID_USB:
                raise OSError("Buka DroidCam di HP (port 4747), lalu pilih ulang di Sumber.")
            raise OSError("Kamera belum tersedia. Periksa izin atau pilih Sumber." if camera else
                          "Video gagal dibuka. Pilih file video lain.")
        if camera and source != ANDROID_USB:
            if source is None:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 960)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 540)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not 0 < fps <= 240:
            fps = 30
        ahead=None if camera else cv2.VideoCapture(str(path))
        try:
            with ThreadPoolExecutor(max_workers=1,thread_name_prefix="Inferensi") as executor:
                play(cap,camera,fps,executor,stop,send,ahead)
        finally:
            if ahead is not None:
                ahead.release()
    finally:
        cap.release()


def preview_image(pixels):
    h,w=pixels.shape[:2]
    scale=min(1,960/w,720/h)
    if scale<1:
        pixels=cv2.resize(pixels,(max(1,round(w*scale)),max(1,round(h*scale))),interpolation=cv2.INTER_AREA)
    return Image.fromarray(cv2.cvtColor(pixels,cv2.COLOR_BGR2RGB))


def analyze_ahead(reader,index):
    started=time.monotonic()
    if reader.set(cv2.CAP_PROP_POS_FRAMES,index):
        ok,pixels=reader.read()
        if ok:
            return analyze(preview_image(pixels),live=True),time.monotonic()-started
    return None,0


def play(cap,camera,fps,executor,stop,send,ahead):
    index=0
    started=time.monotonic()
    pending=overlay=image=None
    total=0 if camera else int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    lookahead=ahead is not None and ahead.isOpened() and total>1
    lead=1.
    analysis_stamp=None
    while not stop.is_set():
        ok, pixels = cap.read()
        if not ok:
            if camera or index == 0:
                raise OSError("Periksa koneksi kamera lalu pilih ulang di Sumber." if camera else "Frame video gagal dibaca.")
            break
        image=preview_image(pixels)
        stamp=time.monotonic() if camera else index/fps
        if index==0 and not camera:
            send("live",(image,None))
            first=analyze(image,live=True)
            lead=min(1.6,max(.4,time.monotonic()-started))
            overlay=Overlay(first,stamp)
            started=time.monotonic()
        if pending is not None and pending.done() and stamp>=analysis_stamp:
            measured=pending.result()
            if lookahead:
                measured,elapsed=measured
                lead=max(.20,min(2,elapsed*1.12))
            if measured is not None:
                overlay=Overlay(measured,analysis_stamp)
            else:
                lookahead=False
            pending=None
        if pending is None and not stop.is_set():
            if lookahead:
                target=min(total-1,index+max(1,round(lead*fps)))
                if target>index:
                    analysis_stamp=target/fps
                    pending=executor.submit(analyze_ahead,ahead,target)
            else:
                analysis_stamp=stamp
                pending=executor.submit(analyze,image,live=True)
        result=overlay.project(image,stamp) if overlay else None
        send("live",(image,result))
        index += 1
        if not camera:
            target = max(index, int((time.monotonic()-started)*fps))
            while index < target and not stop.is_set():
                if not cap.grab():
                    break
                index += 1
            stop.wait(max(0, started+index/fps-time.monotonic()))
    if not camera and not stop.is_set() and image is not None:
        # Pada akhir video, periksa gambar terakhir persis seperti foto.
        if pending is not None:
            pending.result()
        if not stop.is_set():
            result=overlay.result if overlay is not None and overlay.stamp==stamp else analyze(image,live=True)
            send("live",(image,result))


class LiveView:
    def __init__(self, root):
        cv2.setNumThreads(2)
        self.root = root
        root.title("Walkable AI")
        unit=max(1,min(80,(root.winfo_screenwidth()-50)//16,(root.winfo_screenheight()-85)//9))
        root.geometry(f"{16*unit}x{9*unit}")
        root.minsize(320,180)
        self.canvas = tk.Canvas(root, bg="#10191C", highlightthickness=0)
        self.canvas.pack(fill="both",expand=True)
        self.frame_item=self.canvas.create_image(0,0,anchor="nw")
        self.actions=tk.Frame(root,bg="#183436")
        self.actions.place(relx=1,x=-10,y=10,anchor="ne")
        button_style=dict(font=("Segoe UI",10,"bold"),relief="flat",bd=0,
                          padx=12,pady=5,cursor="hand2",activebackground="#B1EFDF",activeforeground="#103633")
        self.gallery=tk.Button(self.actions,text="Galeri",command=self.choose,
                               bg="#C9F3E6",fg="#103633",**button_style)
        self.gallery.pack(side="right")
        self.source = None
        self.source_choice = tk.IntVar(root, value=-1)
        self.sources = tk.Menubutton(self.actions, text="Sumber ▾", bg="#183436", fg="white",
                                    **button_style)
        self.source_menu = tk.Menu(self.sources, tearoff=False, postcommand=self.refresh_sources)
        self.sources.configure(menu=self.source_menu)
        self.sources.pack(side="right")
        self.to_camera=tk.Button(self.actions,text="Kamera",command=lambda:self.start(None),
                                 bg="#183436",fg="white",**button_style)
        self.detail=tk.BooleanVar(root,value=False)
        self.menu=tk.Menu(root,tearoff=False)
        self.menu.add_command(label="Buka kamera",accelerator="K",command=self.camera_toggle)
        self.menu.add_command(label="Buka file…",accelerator="Ctrl+O",command=self.choose)
        self.menu.add_command(label="Ulangi video",state="disabled",command=lambda:self.start(self.path))
        self.menu.add_separator()
        self.menu.add_checkbutton(label="Detail deteksi",variable=self.detail,accelerator="D",command=self.invalidate)
        self.menu.add_command(label="Layar penuh",accelerator="F11",command=lambda:self.screen(not self.fullscreen))
        self.menu.add_command(label="Walkable AI Mobile · Tampilkan QR", command=self.mobile)
        self.mobile_process = None
        self.requests = queue.Queue()
        self.events = queue.Queue(maxsize=4)
        self.live_lock=threading.Lock()
        self.latest_live=None
        self.cancel = threading.Event()
        self.job = 0
        self.path = None
        self.camera_active = False
        self.closing=False
        self.image = self.result = None
        self.message="Membuka kamera…"
        self.needs_draw = True
        self.fullscreen = False
        self.canvas.bind("<Configure>",lambda _: self.invalidate())
        self.canvas.bind("<Button-3>",self.popup)
        root.bind("<k>",lambda _:self.camera_toggle())
        root.bind("<d>",self.toggle_detail)
        root.bind("<Control-o>",lambda _:self.choose())
        root.bind("<F11>",lambda _:self.screen(not self.fullscreen))
        root.bind("<Escape>",lambda _:self.screen(False))
        root.protocol("WM_DELETE_WINDOW",self.close)
        self.worker=threading.Thread(target=self.work,daemon=True)
        self.worker.start()
        self.tick=root.after(20,self.poll)

    def invalidate(self):
        self.needs_draw=True

    def mobile(self):
        if self.mobile_process is not None and self.mobile_process.poll() is None:
            messagebox.showinfo("Walkable AI Mobile", "Jendela QR sudah terbuka.", parent=self.root)
            return
        if self.camera_active:
            self.reset("Mode HP aktif. Tekan K untuk membuka kamera laptop.")
        self.mobile_process = subprocess.Popen([sys.executable, str(Path(__file__).with_name("mobile.py"))])

    def popup(self,event):
        try:
            self.menu.tk_popup(event.x_root,event.y_root)
        finally:
            self.menu.grab_release()

    def toggle_detail(self,event):
        self.detail.set(not self.detail.get())
        self.invalidate()

    def screen(self,value):
        self.fullscreen=value
        self.root.attributes("-fullscreen",value)

    def choose(self):
        patterns=" ".join("*"+ext for ext in sorted(PHOTOS|VIDEOS))
        path=filedialog.askopenfilename(parent=self.root,title="Galeri · Pilih foto atau video",
                                        initialdir=self.path.parent if self.path else None,
                                        filetypes=[("Foto dan video",patterns),("Semua file","*.*")])
        if path:
            self.start(Path(path))

    def camera_toggle(self):
        if self.camera_active:
            self.reset("Kamera dimatikan")
        else:
            self.start(None)

    def refresh_sources(self):
        menu = self.source_menu
        menu.delete(0, "end")
        menu.add_radiobutton(label="Kamera utama", variable=self.source_choice, value=-1,
                             command=lambda: self.select_source(None))
        menu.add_radiobutton(label=ANDROID_USB, variable=self.source_choice, value=-3,
                             command=lambda: self.select_source(ANDROID_USB))
        devices = camera_sources()
        selected = -1 if self.source is None else -2
        if self.source == ANDROID_USB:
            selected = -3
        names = [device.name for device in devices]
        for i, device in enumerate(devices):
            if self.source not in (None, ANDROID_USB) and camera_key(device) == camera_key(self.source):
                selected = i
            label = device.name
            if names.count(label) > 1:
                label += f" ({device.index + 1})"
            menu.add_radiobutton(label=label, variable=self.source_choice, value=i,
                                 command=lambda item=device: self.select_source(item))
        if selected == -2:
            menu.add_command(label=f"{self.source.name} · terputus", state="disabled")
        self.source_choice.set(selected)
        menu.add_separator()
        menu.add_command(label="Sambungkan HP via USB…", command=self.usb_help)

    def select_source(self, device):
        self.source = device
        self.start(None)

    def usb_help(self):
        messagebox.showinfo("Kamera HP via USB",
            "Gunakan kabel data dan buka kunci HP.\n\n"
            "Android\nPilih Webcam di notifikasi USB jika tersedia. "
            "Buka lagi Sumber dan pilih nama kamera HP.\n\n"
            "Android tanpa mode Webcam\nBuka DroidCam di HP dan izinkan kamera. "
            "Aktifkan Tethering USB di Setelan HP, lalu pilih Android via USB (DroidCam) "
            "di Sumber. Laptop bisa memakai kuota HP.\n\n"
            "iPhone\nBuka Camo Camera di iPhone dan Camo Studio di laptop. "
            "Tunggu gambar muncul di Camo Studio, lalu pilih Camo di Sumber.\n\n"
            "Buka ulang Sumber untuk memperbarui daftar kamera.", parent=self.root)

    def reset(self,message):
        self.cancel.set()
        self.job+=1
        self.image=self.result=None
        self.message=message
        self.camera_active=False
        self.to_camera.pack(side="left")
        self.menu.entryconfigure(0,label="Buka kamera")
        self.menu.entryconfigure(2,state="disabled")
        self.invalidate()

    def start(self,path):
        self.reset("Membuka kamera…" if path is None else "Membuka media…")
        if path is None and self.source == ANDROID_USB:
            self.message = "Menghubungkan DroidCam lewat tethering USB…"
        self.path=Path(path).resolve() if path is not None else None
        self.camera_active=path is None
        if self.camera_active:
            self.to_camera.pack_forget()
        self.menu.entryconfigure(0,label="Matikan kamera" if self.camera_active else "Buka kamera")
        self.cancel=threading.Event()
        self.requests.put((self.job,self.path,self.cancel,self.source))

    def work(self):
        while True:
            request=self.requests.get()
            if request is None:
                return
            job,path,stop,source=request
            if stop.is_set():
                continue
            def send(kind,value=None):
                if kind=="live":
                    with self.live_lock:
                        self.latest_live=(job,value)
                    return
                while not stop.is_set():
                    try:
                        self.events.put((job,kind,value),timeout=.06)
                        break
                    except queue.Full:
                        continue
            try:
                stream(path,stop,send,source)
                send("end")
            except Exception as exc:
                send("error",str(exc))

    def poll(self):
        started=time.monotonic()
        with self.live_lock:
            live,self.latest_live=self.latest_live,None
        if live is not None and live[0]==self.job:
            self.image,self.result=live[1]
            self.invalidate()
        while not self.events.empty():
            job,kind,value=self.events.get_nowait()
            if job!=self.job:
                continue
            if kind=="preview":
                self.image=value
                self.message="Mendeteksi trotoar dan objek…"
            elif kind=="frame":
                self.result,_=value
                self.image=self.result.image
            elif kind=="error":
                self.result=self.image=None
                self.message=value
                self.camera_active=False
                self.to_camera.pack(side="left")
                self.menu.entryconfigure(0,label="Buka kamera")
            elif self.path and self.path.suffix.lower() in VIDEOS:
                self.menu.entryconfigure(2,state="normal")
            self.invalidate()
        if self.needs_draw:
            w,h=self.canvas.winfo_width(),self.canvas.winfo_height()
            if min(w,h)>1:
                frame=compose((w,h),self.image,self.result,self.message,detail=self.detail.get())
                self.shown=ImageTk.PhotoImage(frame)
                self.canvas.itemconfigure(self.frame_item,image=self.shown)
                self.needs_draw=False
        self.tick=self.root.after(max(2,round(16-(time.monotonic()-started)*1000)),self.poll)

    def close(self):
        if self.closing:
            return
        self.closing=True
        self.cancel.set()
        self.requests.put(None)
        self.root.after_cancel(self.tick)
        self.root.withdraw()
        self.finish_close()

    def finish_close(self):
        if self.worker.is_alive():
            self.root.after(30,self.finish_close)
        else:
            self.root.destroy()


def launch(root, path=None):
    view=LiveView(root)
    view.start(path)
    return view
