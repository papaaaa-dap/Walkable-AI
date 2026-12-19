# Panduan anotasi Kelompok 2

Satu lembar kerja mewakili satu foto atau satu frame video. Mulai dari jenis objek yang terlihat, tentukan hubungannya dengan jalur, lalu nilai sisa ruang berjalan. Gunakan deskripsi yang dapat diperiksa kembali pada piksel sumber.

## Pembagian lima anggota

| Anggota | Tugas | Hasil yang diserahkan |
|---|---|---|
| 1 · Pencatat media | Cocokkan file dengan sesi pengambilan. Isi ruas dan sesi di inventaris. Pastikan foto beruntun dan cuplikan video memiliki grup yang konsisten. | Inventaris dengan metadata lokasi/sesi yang dikonfirmasi. |
| 2 · Penanda area | Telusuri tepi trotoar, periksa orientasi, tandai area meragukan. Untuk kamera bergerak, periksa batas setiap sampel. | Poligon manual pada lembar pemeriksaan. |
| 3 · Pembuat acuan | Masuk ke Mode acuan sebelum melihat hasil model. Kotaki motor dan tentukan posisinya dari gambar. | Acuan motor tersimpan, termasuk sampel negatif yang selesai diperiksa. |
| 4 · Pemeriksa lapangan | Jalankan YOLO, tinjau motor dan orang, tandai kerusakan dan benda. Periksa setiap kategori sampai selesai. | Temuan, koreksi, status ruang dan alasan singkat. |
| 5 · Pemeriksa silang | Tinjau sumber asli untuk kasus ragu, sepakati batas dan acuan dengan penilai, periksa grup uji, lalu ekspor hasil. | CSV ringkasan, visual pilihan dan evaluasi dengan penyebut yang jelas. |

Peran dapat ditukar antar-sesi. Untuk satu sampel uji, jaga agar pembuat acuan menyelesaikan pemeriksaan independen sebelum membandingkannya dengan keluaran model.

## Keputusan di lapangan

| Yang terlihat | Cara mencatat |
|---|---|
| Dua orang dan satu gerobak menjorok | Dua kotak **Orang**, satu kotak **Gerobak** dengan relasi **Mengambil ruang jalur**. Panel menunjukkan **Orang terlihat: 2** dan **Penghalang lain: 1 — gerobak**. Matikan tampil orang untuk memeriksa batas benda. Hitungan gerobak tetap satu. |
| Gerobak di halaman toko | Beri relasi **Di luar jalur** jika seluruh gerobak berada di halaman. Jika bagian gerobak menjulur, tandai **Mengambil ruang jalur** dan jelaskan bagian yang menjorok. |
| Barang dagangan di satu lapak | Buat satu kotak **Lapak** mengelilingi kesatuan barang yang mengambil ruang. Catat orang di sekitarnya sebagai orang. Gunakan label berdasarkan objek yang terlihat. |
| Deretan motor dan kendaraan di jalan | Satu kotak per motor. Periksa roda atau titik kontak dengan paving, terutama pada motor bertumpuk atau terpotong. Motor di jalan diberi **Di luar jalur**. Dari foto tunggal gunakan **Motor di trotoar**. |
| Papan, kursi, pot, kardus atau material | Gunakan sublabel yang sesuai. Untuk objek lain, pilih **Penghalang lain** dan isi catatan. Pisahkan tumpukan material dari kerusakan permukaan di depannya. |
| Pohon atau tiang di tepi | Nilai bagian yang mengambil ruang. Jika lintasan tetap terbuka, status dapat tetap **Jalur bebas**. Bila terdapat penyempitan, sebutkan alas tiang, batang, atau bagian yang mengurangi ruang. |
| Ubin pecah di dekat penutup utilitas | Gambar kotak oranye rapat pada ubin yang pecah. Pisahkan bagian yang utuh dari area rusak. Kerusakan dan ruang bebas dapat muncul bersama. |
| Buram, tepi gambar terpotong atau batas area tertutup | Gunakan **Perlu ditinjau** untuk relasi benda/motor, atau **Batas area perlu ditinjau** untuk poligon. Pilih **Belum dapat dinilai** bila sisa ruang sulit diamati. Tuliskan penyebab keraguan. |

## Menyelesaikan lembar

- **Jalur bebas** berarti ruang berjalan yang terlihat masih terbuka. **Jalur menyempit** berarti masih ada ruang lewat yang tampak, dengan sebagian lebar terpakai. **Jalur tertutup** memerlukan alasan bahwa lintasan yang diamati tertutup. Gunakan penilaian visual tanpa mengarang lebar dalam meter.
- Contoh alasan yang dapat diperiksa kembali ialah “Gerobak menjorok dari sisi toko. Ruang lewat masih tampak di antara roda gerobak dan tepi jalan.”
- Centang **Selesai diperiksa** setelah menyisir seluruh frame untuk kategori tersebut. Nol dengan tanda selesai berbeda dari kategori yang belum diperiksa. Di mode acuan, centang penyelesaian motor secara terpisah.
- Sebelum menutup, simpan, buka kembali media/frame yang sama, dan periksa tepi kotak terhadap objek serta posisi poligon pada paving. Untuk video, laporkan jumlah cuplikan dan penyebut persentase. Gunakan frame dan ID saat membahas temuan dengan anggota lain.
