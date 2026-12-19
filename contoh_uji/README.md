# Hasil uji lapangan

Tiga foto dan satu video dari inventaris Surabaya diproses dengan YOLOv4-tiny pada CPU. Poligon, kotak benda dan kerusakan, status, serta alasan dibuat dari pemeriksaan visual. Angka di bawah adalah hasil pada sampel. Label acuan independen dari kelompok diperlukan untuk mengukur precision dan recall pada bagian uji.

| Media sumber | Temuan yang diperiksa | Status manual |
|---|---|---|
| [IMG_1131.HEIC · papan soto](papan-soto.jpg) | 1 orang terdeteksi, 3 motor terdeteksi masuk poligon. Papan soto diberi satu kotak benda penghalang. | Jalur menyempit. Lintasan masih terlihat antara papan dan motor. |
| [IMG_1105.HEIC · material](material-proyek.jpg) | Satu tumpukan material melintang dan satu area ubin pecah di depannya ditandai terpisah. YOLO menghasilkan nol kotak pada foto ini. Sosok kecil di kejauhan terlihat pada gambar. | Jalur menyempit dan terdapat kerusakan. |
| [IMG_20261201_131902_707.jpg · utilitas](penutup-utilitas.jpg) | 2 orang terdeteksi, termasuk orang di jalan. Satu motor di jalan berada di luar poligon. Empat area kerusakan ditandai, termasuk ubin tepat di kiri penutup utilitas. | Jalur bebas dan terdapat kerusakan. |
| [VID_20261201_134428.mp4 · frame 180](cuplikan-video.jpg) | Rekaman potret berdurasi 6,977 detik. Frame 0, 60, 120 dan 180 diproses dengan interval sekitar dua detik. Dua poligon dibuat secara terpisah pada frame 0 dan 180. | 0 bebas, 2 menyempit, 0 tertutup, 2 belum dapat dinilai. Persentase bebas 0% (0/2 cuplikan yang dapat dinilai). |

Pada video, frame 60 mengarah ke fasad dan sebagian tertutup orang. Pada frame 120, papan dan tiang mendominasi pandangan. Keduanya disimpan dengan alasan dan tanda batas perlu ditinjau. ID prediksi setiap frame merujuk ke video dan nomor frame yang sama dengan anotasinya.

**Bukti tersimpan.** [CSV tujuh lembar](ringkasan.csv), [prediksi mentah](prediksi/), [anotasi dan penilaian](penilaian/) serta [pengaturan video](video/) menyertai empat pratinjau di atas. Di laptop proyek, `hasil/visual/` berisi ketujuh visual berukuran asli dan `hasil/cuplikan/` berisi empat PNG tanpa overlay. Cari nama asli melalui **Buka media** untuk memuat penilaian tersimpan.

**Uji alur.** Editor membuka media, menerima titik dan kotak melalui handler mouse, menjalankan model asli, menyimpan, lalu memuat ulang koordinat pada ukuran jendela berbeda. Uji aturan dan editor dengan data buatan juga mencakup koreksi/hapus kotak, acuan independen, visibilitas dua orang dan satu gerobak, nol temuan sesudah diperiksa, pemisahan mode kamera, pembagian grup, IoU satu-ke-satu dan persentase 9/12. Enam pengujian otomatis lulus. Kamera bergerak diuji pada video lapangan; mekanisme kamera diam diuji pada video buatan bersudut tetap.

Untuk mengulang hasil dari salinan GitHub, tempatkan keempat sumber pada path inventaris lalu jalankan `uji_sampel.py` sesuai README utama. Untuk membuka contoh tersimpan tanpa menjalankan ulang YOLO, salin folder `prediksi`, `penilaian` dan `video` dari direktori ini ke direktori `hasil` yang masih kosong, lalu buka media yang sesuai.
