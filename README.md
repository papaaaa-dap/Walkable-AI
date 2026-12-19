# Walkable AI

Aplikasi deteksi objek dan kondisi penghambat pejalan kaki di trotoar Surabaya (proyek UAS Forensik Digital Kelompok 2, Universitas Airlangga). Berjalan lokal di CPU menggunakan Python, OpenCV, ONNX Runtime, dan Tkinter.

![Tampilan deteksi desktop terbaru](contoh_uji/desktop-detail.jpg)

Lihat seluruh contoh hasil uji desktop dan mobile (termasuk panel detail, video 6 sampel, dan laporan PDF) di [contoh_uji/README.md](contoh_uji/README.md).

## Fitur Utama

- **Fokus area trotoar saja** — Objek yang berada di luar area trotoar (misalnya mobil/motor di jalan raya atau terpotong di tepi jalan) tidak ditampilkan.
- **Status deteksi sederhana** — Menampilkan **`Deteksi berhasil`** (jika trotoar terdeteksi) atau **`Trotoar tidak terdeteksi`**, tanpa persentase kelayakan atau perhitungan sisa lebar.
- **Fokus objek & kondisi penghambat pejalan kaki**:
  - Kendaraan & benda di trotoar: `Motor`, `Mobil`, `Sepeda`, `Bus`, `Truk`, `Bangku`, `Payung`, `Kursi`, `Meja`, `Tanaman pot`, `Papan`, `Tiang`, `Kotak`, `Dugaan lapak`, `Tempat sampah`.
  - Kerusakan permukaan: `Dugaan retak`, `Dugaan lubang` (YOLOv8 RDD).
  - Kondisi air: `Dugaan genangan air` (kelas air ADE20K yang bersentuhan dengan trotoar).
  - Pejalan kaki (`Orang`) yang berada di trotoar ditandai sebagai non-hambatan.
- **Keterangan potensi hambatan** — Setiap temuan dilengkapi label dan keterangan (misalnya *Berpotensi menghambat pejalan kaki*, *Berpotensi menghambat (kerusakan trotoar)*, *Berpotensi menghambat (genangan air)*).
- **Walkable AI Mobile via Wi-Fi** — Mendukung pratinjau kamera langsung, ambil foto, **rekam video langsung** (hingga 30 detik), **upload foto/video** (video maks. **200 MB**, foto maks. **16 MB**), GPS opsional, riwayat per perangkat, dan **ekspor PDF**.

## Menjalankan di Windows

Gunakan Python 3.11–3.13 64-bit dengan Tcl/Tk. Dari PowerShell di folder proyek:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Mode Desktop (Kamera Langsung / Foto / Video Lokal)

```powershell
.\.venv\Scripts\python.exe app.py
```

Atau buka langsung sebuah foto/video:

```powershell
.\.venv\Scripts\python.exe app.py dataset/raw/video/VID_20261201_134428.mp4
```

Kontrol pintas:
- **Galeri** — Pilih foto atau video lokal.
- **Sumber** — Pilih webcam laptop atau kamera HP via USB (Android Webcam/DroidCam, iPhone Camo).
- **D** — Tampilkan/sembunyikan panel detail daftar objek & keterangan potensi hambatan.
- **K** — Matikan/nyalakan kamera.
- **F11 / Esc** — Masuk/keluar layar penuh.

### Mode Walkable AI Mobile (HP via Wi-Fi)

1. Sambungkan HP dan laptop ke jaringan Wi-Fi yang sama.
2. Klik dua kali **`Walkable Mobile.bat`** atau jalankan:
   ```powershell
   .\.venv\Scripts\python.exe mobile.py
   ```
3. Pindai kode QR di jendela laptop menggunakan browser HP.
4. Izinkan akses kamera (dan GPS jika ingin menyertakan lokasi).
5. Gunakan tombol:
   - **Shutter (bulat)** — Ambil foto dan analisis.
   - **Rekam / Stop** — Rekam video langsung (otomatis berhenti di 30 detik) dan analisis hingga 6 sampel frame.
   - **Galeri** — Pilih foto (maks. 16 MB) atau video MP4/MOV/WebM (maks. 200 MB).
   - **Riwayat & Ekspor PDF** — Lihat hasil pemeriksaan tersimpan dan unduh laporan PDF.

### Mode Editor Anotasi & Evaluasi UAS

```powershell
.\.venv\Scripts\python.exe app.py --editor
```

## Model yang Digunakan

Pada penggunaan pertama, bobot model diunduh otomatis dan diverifikasi SHA-256 ke folder `models/` (tidak disertakan di repositori Git):
- **SegFormer-B2 ADE20K (INT8 ONNX)** — Segmentasi area trotoar, jalan raya, air (genangan), lapak, papan, tiang, kotak, dan tempat sampah.
- **YOLOv4-tiny (COCO)** — Deteksi kendaraan, orang, bangku, kursi, meja, payung, dan tanaman pot.
- **YOLOv8 RDD (ONNX)** — Deteksi kandidat retak dan lubang pada area trotoar.

> **Catatan:** Model bawaan belum memiliki kelas khusus untuk *pedagang/gerobak kaki lima* atau *sampah berserakan* (saat ini diwakili pendekatan `Dugaan lapak`/`Payung`/`Meja`/`Kursi` dan `Tempat sampah`). Deteksi genangan air menggunakan kelas `water` ADE20K sehingga genangan tipis/pantulan paving dapat terlewat.

## Pengujian

```powershell
# Unit test (analisis, mobile API/video, aturan, editor)
.\.venv\Scripts\python.exe -m unittest -v test_langsung test_mobile test_aturan test_antarmuka

# Uji inferensi otomatis pada media sampel (menghasilkan hasil/langsung/)
.\.venv\Scripts\python.exe uji_langsung.py
```

## Struktur Proyek

| File / Folder | Fungsi |
|---|---|
| `app.py` | Entry point utama & antarmuka editor anotasi UAS |
| `kamera.py` | Pemutar kamera/video lokal & pemilihan sumber USB |
| `analisis_langsung.py` | Pipeline segmentasi, deteksi objek, filter trotoar & genangan air |
| `tampilan_langsung.py` | Penggambaran mask trotoar, kotak objek, status & panel detail |
| `gerak.py` | Pelacakan pergeseran overlay antar-frame |
| `detektor.py` | Wrapper inferensi YOLOv4-tiny & unduh model |
| `mobile.py` & `mobile_data.py` | Server HTTPS + QR, analisis foto/video mobile, riwayat & PDF |
| `mobile_web/` | Antarmuka web mobile (`index.html`, `app.css`, `app.js`) |
| `Walkable Mobile.bat` | Pintasan Windows untuk menjalankan server mobile |
| `penilaian.py`, `evaluasi.py`, `media.py`, `dialogs.py` | Utilitas editor anotasi, evaluasi & inventaris dataset |
| `test_*.py`, `uji_*.py` | Pengujian otomatis |

## Catatan Repositori

Sesuai `.gitignore`, folder berikut **tidak di-push** ke GitHub:
- `dataset/raw/` (foto/video mentah)
- `models/` (`*.onnx`, `*.weights`, `*.pt`)
- `hasil/` (arsip hasil pemeriksaan)
- `.mobile-tls/` (kunci privat HTTPS lokal)
- `.venv/` dan `__pycache__/`
