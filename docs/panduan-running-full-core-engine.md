# Panduan Menjalankan Full Mission via Core-Engine (CLI)

Dokumen ini khusus untuk menjalankan **full area** langsung lewat core-engine (`python -m src.runner`) tanpa Streamlit.

## 1) Prinsip Penting
- Core-engine **tidak dibedakan** antara mode clip/full. Engine-nya sama.
- Yang berbeda hanya ukuran input raster:
  - **Clip**: kecil, untuk QA cepat.
  - **Full mission**: ukuran besar, untuk hasil final operasional.
- Untuk full mission, gunakan mode performa: `enable_tiled_detection=true` + `num_workers` sesuai CPU.

## 2) Prasyarat
- Python environment aktif (direkomendasikan virtual env).
- Dependency terpasang: `pip install -r requirements.txt`.
- Input harus raster analitik valid:
  - `DSM`: single-band `float32`
  - `DTM`: single-band `float32`
  - `NDRE`: single-band `float32`

## 3) Validasi Input (Wajib)
Jalankan sekali sebelum proses full:

```powershell
python -c "import rasterio; fs=['images_tiff/AME-II-09042026-dsm.tif','images_tiff/AME-II-09042026-dtm.tif','images_tiff/AME-II-09042026-orthophoto-NDRE.tif'];
for f in fs:
 s=rasterio.open(f); print(f, 'count=',s.count, 'dtype=',s.dtypes, 'crs=',s.crs, 'color=', [c.name for c in s.colorinterp]); s.close()"
```

Target yang benar:
- `count=1`
- `dtype=('float32',)`
- `color=['gray']` (atau single-band non-RGBA)

## 4) Jalankan Full Mission (Baseline)

```powershell
python -m src.runner `
  --dsm "images_tiff/AME-II-09042026-dsm.tif" `
  --dtm "images_tiff/AME-II-09042026-dtm.tif" `
  --ndre "images_tiff/AME-II-09042026-orthophoto-NDRE.tif" `
  --out "outputs/output_full_AME-II.csv" `
  --config "config/default.json"
```

Output ringkasan JSON akan menampilkan metrik utama seperti:
- `tm_trees`, `tbm_trees`, `kenthosan_trees`
- `healthy_trees`, `suspect_trees`, `abnormal_trees`
- `sph_tm_tbm`, `min_tree_distance_m`
- `detection_mode`, `workers`, `runtime_seconds`

## 5) Rekomendasi Tuning Performa (PC Monster)
Dengan Core i9 + 128GB RAM + SSD NVMe, gunakan override berikut:

```powershell
python -m src.runner `
  --dsm "images_tiff/AME-II-09042026-dsm.tif" `
  --dtm "images_tiff/AME-II-09042026-dtm.tif" `
  --ndre "images_tiff/AME-II-09042026-orthophoto-NDRE.tif" `
  --out "outputs/output_full_AME-II_fast.csv" `
  --config "config/default.json" `
  --set enable_tiled_detection=true `
  --set tile_size_px=4096 `
  --set tile_overlap_m=8 `
  --set num_workers=20
```

Jika masih lambat:
- Coba `--set num_workers=24` atau `28`.
- Jika RAM spike tinggi, turunkan tile: `--set tile_size_px=3072`.

## 6) Tuning Parameter Analisis Tanpa Edit JSON
Contoh tuning cepat per misi:

```powershell
python -m src.runner `
  --dsm "images_tiff/AME-II-09042026-dsm.tif" `
  --dtm "images_tiff/AME-II-09042026-dtm.tif" `
  --ndre "images_tiff/AME-II-09042026-orthophoto-NDRE.tif" `
  --out "outputs/output_full_AME-II_tuned.csv" `
  --config "config/default.json" `
  --set ndre_tm_suspect_lte=0.40 `
  --set dedup_radius_m=6.5 `
  --set tbm_min_h_gte=2.7 `
  --set kenthosan_max_h_lte=2.4 `
  --set block_name="AME II"
```

## 7) Arti "Clip" vs "Full" (Agar Tidak Bingung)
- **Clip run** dipakai untuk verifikasi cepat (hitungan menit/detik).
- **Full run** dipakai untuk hasil produksi.
- Keduanya menjalankan **engine yang sama** (`src.runner`), bukan dua core-engine berbeda.

## 8) Troubleshooting Singkat
- **Masih muncul warning uint8/RGBA**
  - Input bukan raster analitik. Ekspor ulang dari WebODM sebagai single-band Float32.
- **Runtime sangat lama**
  - Pastikan `enable_tiled_detection=true` dan `num_workers` sudah diset.
  - Gunakan file via path lokal SSD (bukan upload browser).
- **Output terlalu padat (indikasi overcount)**
  - Naikkan `dedup_radius_m` atau `local_max_window_m`.
- **TBM terlalu banyak, Kenthosan sedikit**
  - Naikkan `tbm_min_h_gte` atau turunkan `kenthosan_max_h_lte` sesuai konteks blok.

## 9) Lokasi Output
- CSV output disimpan sesuai nilai `--out`, contoh:
  - `outputs/output_full_AME-II_fast.csv`
