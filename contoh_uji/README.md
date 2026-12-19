# Contoh Hasil Uji Walkable AI

Seluruh berkas di folder ini merupakan hasil pengujian **versi terbaru** (fokus deteksi objek & kondisi penghambat pejalan kaki **di area trotoar saja**, tanpa persentase kelayakan atau sisa lebar).

Data terstruktur hasil pengujian tersimpan di [hasil-uji.json](hasil-uji.json).

## 1. Pengujian Desktop

### Deteksi Foto (`IMG_1131.HEIC`)
- Status: **Deteksi berhasil**
- Ringkasan: **Ditemukan: Motor** (mobil di jalan raya otomatis tidak ditampilkan)

![Hasil deteksi desktop foto](desktop-foto.jpg)

### Panel Detail Desktop (Tombol `D`)
Menampilkan daftar objek di area trotoar beserta keterangan potensi hambatan bagi pejalan kaki.

![Panel detail desktop](desktop-detail.jpg)

### Deteksi Foto Tanpa Hambatan (`IMG_1105.HEIC`)
- Status: **Deteksi berhasil**
- Ringkasan: **Tidak ada hambatan terdeteksi**

![Hasil deteksi desktop foto 2](desktop-foto-2.jpg)

### Deteksi Frame Video (`VID_20261201_134428.mp4`, frame 0)
- Status: **Deteksi berhasil**
- Ringkasan: **Tidak ada hambatan terdeteksi**

![Hasil deteksi desktop video](desktop-video.jpg)

## 2. Pengujian Mobile

### Foto Mobile (`IMG_1131.HEIC`)
- Status: **Deteksi berhasil**
- Ringkasan: **Ditemukan: Motor**

![Hasil deteksi mobile foto](mobile-foto.jpg)

### Upload / Rekam Video Mobile (`VID_20261201_134428.mp4`, 6 sampel frame)
- Status: **Deteksi berhasil**
- Ringkasan: **Ditemukan: Motor**

![Hasil deteksi mobile video](mobile-video.jpg)

### Laporan PDF Mobile
Contoh ekspor PDF gabungan (foto & video) tersedia di [mobile-laporan.pdf](mobile-laporan.pdf).
