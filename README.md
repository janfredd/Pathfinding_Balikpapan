# Pathfinding Balikpapan

Aplikasi peta interaktif untuk mencari dan membandingkan rute kendaraan di Balikpapan menggunakan algoritma **A\***, **Dijkstra**, dan **Greedy Best-First Search**.

Aplikasi mempertimbangkan:

- profil kendaraan (batas tinggi, berat, dan penalti jalan sempit),
- hambatan yang bisa dipilih langsung dengan mengklik peta,
- hambatan bawaan dari file CSV (misalnya banjir atau kemacetan).

Setiap pencarian selalu menampilkan **perbandingan rute tanpa hambatan dan dengan hambatan** dalam satu peta dan satu tabel.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.67-FF4B4B?logo=streamlit&logoColor=white)
![OSMnx](https://img.shields.io/badge/OSMnx-2.2-4C8CBF)

---

## Fitur Utama

- Peta interaktif berbasis **Streamlit + Folium**.
- Pilih **Start** dan **End** hanya dengan mengklik peta.
- Tambah **titik hambatan langsung dari peta** dengan mode `Hambatan`.
- Atur **severity** dan **radius** setiap hambatan manual.
- Hambatan manual ditampilkan sebagai lingkaran oranye dan bisa dihapus.
- Bandingkan rute **tanpa hambatan** vs **dengan hambatan** secara otomatis.
- Bandingkan performa **A\***, **Dijkstra**, dan **Greedy**.
- Dua profil kendaraan: `default` dan `oversize`.
- CLI untuk menjalankan pencarian rute tanpa membuka Streamlit.
- Sudah menyertakan graph jalan Balikpapan, sehingga bisa langsung dijalankan.

---

## Alur Penggunaan

```mermaid
flowchart LR
    A[Pilih Start dan End] --> B[Tambah hambatan opsional]
    B --> C[Pilih profil kendaraan]
    C --> D[Klik Cari Rute]
    D --> E[Skenario tanpa hambatan]
    D --> F[Skenario dengan hambatan]
    E --> G[Peta dan tabel perbandingan]
    F --> G
```

---

## Teknologi

| Komponen | Keterangan |
|---|---|
| Python | Bahasa pemrograman utama |
| Streamlit | Antarmuka web interaktif |
| Folium / streamlit-folium | Peta interaktif |
| OSMnx | Pengambilan dan pemrosesan graph jalan dari OpenStreetMap |
| NetworkX | Struktur graph dan algoritma pencarian |
| Pandas | Pengolahan data hambatan dan tabel hasil |

---

## Struktur Proyek

```text
Pathfinding_Balikpapan/
├── app.py                     # Aplikasi Streamlit utama
├── download_graph.py          # Script opsional untuk mengunduh ulang graph OSM
├── requirements.txt           # Daftar dependensi
├── config/
│   └── vehicle_profile.json   # Profil kendaraan
├── data/
│   ├── balikpapan_drive.graphml  # Graph jalan Balikpapan (sudah disertakan)
│   ├── obstacles.csv             # Hambatan bawaan
│   └── test_cases.json           # Contoh skenario pengujian
├── src/
│   ├── algorithms/
│   │   ├── a_star.py
│   │   ├── dijkstra.py
│   │   ├── greedy.py
│   │   └── _common.py
│   ├── cost.py                # Model biaya edge
│   ├── graph_loader.py        # Loader graph OSMnx
│   ├── main.py                # Entry point CLI
│   └── visualize.py           # Render rute ke HTML
└── tests/
    └── test_cost.py           # Unit test model biaya
```

---

## Instalasi

### Prasyarat

- Python **3.10+**
- Koneksi internet (untuk tile peta OpenStreetMap)
- Git

### Windows (PowerShell)

```powershell
git clone https://github.com/janfredd/Pathfinding_Balikpapan.git
cd Pathfinding_Balikpapan
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Jika PowerShell menolak aktivasi virtual environment:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\venv\Scripts\Activate.ps1
```

### Linux / macOS

```bash
git clone https://github.com/janfredd/Pathfinding_Balikpapan.git
cd Pathfinding_Balikpapan
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

---

## Menjalankan Aplikasi

Dari folder utama proyek:

```bash
streamlit run app.py
```

Browser akan terbuka otomatis. Jika tidak, buka alamat yang muncul di terminal, biasanya:

```text
http://localhost:8501
```

---

## Cara Memakai Aplikasi

1. **Pilih Start dan End**
   - Pastikan mode klik peta berada di `Rute (Start/End)`.
   - Klik peta sekali untuk Start (hijau), lalu klik lagi untuk End (merah).
   - Klik berikutnya akan memulai rute baru.

2. **Tambahkan hambatan (opsional)**
   - Ubah mode klik peta menjadi `Hambatan`.
   - Atur **Tingkat hambatan (severity)** dan **Radius hambatan (meter)**.
   - Klik peta pada titik yang ingin dijadikan hambatan.
   - Hambatan manual akan muncul di sidebar dan bisa dihapus satu per satu.

3. **Pilih profil kendaraan**
   - `default`: truk engkel/bus, tinggi maks. 4 m, berat 20 ton.
   - `oversize`: truk trailer/kontainer, tinggi maks. 4.5 m, berat 40 ton.

4. **Atur hambatan bawaan**
   - Centang `Sertakan hambatan bawaan (CSV)` jika ingin memakai data hambatan dari `data/obstacles.csv`.

5. **Klik `Cari Rute`**
   - Sistem menjalankan ketiga algoritma untuk dua skenario: tanpa hambatan dan dengan hambatan.

6. **Baca hasil perbandingan**
   - Garis **abu-abu putus-putus** = rute tanpa hambatan.
   - Garis **berwarna** = rute dengan hambatan.
   - Ringkasan cost, jarak, ETA, dan jumlah node ditampilkan untuk kedua skenario.
   - Tabel perbandingan menunjukkan selisih cost dan apakah rute berubah.
   - Buka `Detail performa algoritma` untuk melihat waktu komputasi dan jumlah node yang dieksplorasi.

---

## Model Biaya

Biaya setiap edge dihitung dari panjang jalan (meter) yang dikalikan beberapa faktor:

```text
cost = length × highway_multiplier × narrow_penalty × obstacle_multiplier
```

- `highway_multiplier` memberi bobot sesuai kelas jalan (misalnya jalan arteri lebih murah daripada jalan perumahan).
- `narrow_penalty` memberi penalti untuk jalan sempit seperti `residential`, `living_street`, dan `service`.
- `obstacle_multiplier` adalah nilai severity terbesar dari hambatan yang radiusnya mencakup titik tengah edge.
- Edge yang melanggar batas tinggi atau berat kendaraan diberi biaya tak terhingga sehingga tidak dilewati.

Hambatan tidak menutup jalan secara permanen, tetapi menaikkan biaya sehingga algoritma cenderung mencari jalur alternatif. Nilai severity dan radius dapat diatur sesuai skenario.

---

## CLI (Opsional)

Selain aplikasi Streamlit, tersedia entry point CLI:

```bash
python src/main.py --origin "-1.2379,116.8529" --dest "-1.2650,116.8310"
```

Contoh dengan profil kendaraan dan tanpa hambatan:

```bash
python src/main.py --origin "-1.2379,116.8529" --dest "-1.2650,116.8310" --profile oversize --ignore-obstacles
```

Opsi lain:

```bash
python src/main.py --help
```

Hasil CLI akan disimpan sebagai file HTML di folder `results/`. Rute terbaik akan dibuka otomatis di browser.

---

## Data dan Konfigurasi

### `data/balikpapan_drive.graphml`

Graph jalan Balikpapan dari OpenStreetMap:

- kurang lebih **18.441 node** dan **43.852 edge**,
- sudah disertakan di repository sehingga tidak perlu mengunduh ulang (ukuran file sekitar 20 MB).

Jika ingin memperbarui graph:

1. Hapus atau pindahkan file `data/balikpapan_drive.graphml`.
2. Jalankan:

```bash
python download_graph.py
```

### `data/obstacles.csv`

Hambatan bawaan dengan kolom:

| Kolom | Keterangan |
|---|---|
| `id` | ID hambatan |
| `lat`, `lon` | Koordinat hambatan |
| `type` | Jenis hambatan, misalnya `flood` atau `congestion` |
| `severity` | Tingkat pengaruh hambatan |
| `radius_m` | Radius pengaruh dalam meter |
| `road_name` | Nama jalan (informasi) |
| `source` | Sumber data/asumsi |
| `assumption` | Catatan asumsi |

Contoh menambahkan hambatan permanen:

```csv
5,-1.2400,116.8450,congestion,8,250,Jl. Contoh,Data manual,Asumsi skenario
```

### `config/vehicle_profile.json`

Berisi profil kendaraan:

```json
{
  "default": {
    "max_height_m": 4.0,
    "max_weight_ton": 20.0,
    "max_width_m": 2.5,
    "penalty_narrow": 5.0,
    "penalty_congestion": 10.0
  },
  "oversize": {
    "max_height_m": 4.5,
    "max_weight_ton": 40.0,
    "max_width_m": 3.0,
    "penalty_narrow": 10.0,
    "penalty_congestion": 15.0
  }
}
```

Profil baru bisa ditambahkan dengan mengikuti struktur yang sama.

### `data/test_cases.json`

Berisi contoh skenario pengujian untuk origin, destination, profil kendaraan, dan penggunaan hambatan.

---

## Algoritma

| Algoritma | Sifat | Keterangan |
|---|---|---|
| A\* | Optimal dengan heuristic admissible | Menggunakan jarak Haversine yang diskalakan dengan multiplier biaya minimum |
| Dijkstra | Optimal | Menjamin biaya terendah, biasanya mengeksplorasi lebih banyak node |
| Greedy Best-First | Cepat, tidak selalu optimal | Hanya memprioritaskan heuristic menuju tujuan |

Karena A\* dan Dijkstra sama-sama optimal, keduanya biasanya menghasilkan rute dengan cost yang sama. Greedy bisa lebih cepat tetapi berpotensi melewati hambatan atau memilih rute dengan cost lebih tinggi.

---

## Pengujian

Jalankan unit test:

```bash
python -m unittest discover -v
```

Test yang tersedia mencakup:

- penalti jalan sempit,
- jalan yang tidak bisa dilalui karena batas tinggi/berat,
- pengaruh hambatan di dalam dan di luar radius,
- fallback panjang edge menggunakan jarak Haversine,
- nilai `min_multiplier` untuk heuristic A\*.

---

## Troubleshooting

| Masalah | Solusi |
|---|---|
| `streamlit: command not found` | Pastikan virtual environment aktif, lalu jalankan `pip install -r requirements.txt` |
| Graph tidak ditemukan | Pastikan `data/balikpapan_drive.graphml` ada, atau jalankan `python download_graph.py` |
| Peta tidak menampilkan tile | Tile OpenStreetMap membutuhkan koneksi internet |
| Pencarian terasa lambat | Setiap pencarian menjalankan 6 proses (3 algoritma × 2 skenario) pada graph ±43 ribu edge |
| Peta tidak merespons klik | Tunggu proses render selesai, lalu klik ulang |
| Ingin menghapus hambatan | Gunakan tombol `×` di sidebar atau `Hapus semua hambatan` |

---

## Catatan

- Data hambatan merupakan **titik simulasi** untuk kebutuhan demonstrasi dan bukan data banjir/kemacetan real-time.
- Hasil rute bergantung pada graph OpenStreetMap dan model biaya yang digunakan.
- Aplikasi ini cocok untuk eksperimen pathfinding, perbandingan algoritma, dan simulasi rute kendaraan besar.

---

## Kontribusi

Kontribusi, perbaikan bug, atau penambahan fitur dipersilakan.

1. Fork repository.
2. Buat branch baru: `git checkout -b fitur-baru`.
3. Commit perubahan: `git commit -m "Tambahkan fitur baru"`.
4. Push branch: `git push origin fitur-baru`.
5. Buka Pull Request.
