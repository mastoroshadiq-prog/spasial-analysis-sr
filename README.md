# Drone Analysis - RDS Stage 1

Implementasi pipeline analisis spasial sesuai RDS "Sistem Analisis Spasial Misi Cincin Api (Tahap 1)".

## Fitur yang diimplementasikan

- nDSM: `nDSM = DSM - DTM`
- Segmentasi tinggi multi-kelas (RDS v1.2):
  - `TM`: `h > 4.5 m`
  - `TBM/Kenthosan`: `1.5 m <= h <= 4.5 m`
  - `Noise`: `h < 1.5 m` (tidak diekspor ke daftar pohon)
- Deteksi centroid tajuk dengan local maxima (`window default 5.0 m`)
- Dedup centroid (anti double-counting) dengan radius default `6.0 m`
- Fine-tuning kontekstual TBM vs Kenthosan berbasis komposisi tetangga (radius konteks default `12 m`)
- QA konsistensi tinggi: median filter nDSM + pembatasan tinggi plausible (`<= 20 m`)
- Klasifikasi NDRE berbasis kelas:
  - Kelas `TM`: `NDRE <= 0.35 => Suspect`, `> 0.35 => Healthy`
  - Kelas `TBM/Kenthosan`: `NDRE <= 0.30 => Abnormal/Kenthosan`, `> 0.30 => Healthy TBM`
- Ekspor CSV schema v1.2:
  - `Tree_ID, Longitude, Latitude, Height_m, NDRE_Value, Classification, Health_Status, Action, Block_Name`

## Struktur

- `src/io_geo.py`: baca raster, align ke grid DSM, valid mask strict
- `src/preprocess.py`: hitung nDSM
- `src/masking.py`: masking tinggi
- `src/detect.py`: local maxima + dedup radius
- `src/classify.py`: sampling NDRE + klasifikasi
- `src/export.py`: transform koordinat dan ekspor CSV
- `src/runner.py`: CLI pipeline
- `config/default.json`: parameter default terkunci

## Instalasi

```bash
pip install -r requirements.txt
```

## Menjalankan pipeline

Panduan lengkap full mission via core-engine: `docs/panduan-running-full-core-engine.md`

```bash
python -m src.runner \
  --dsm "images_tiff/Seruat-Dua-2-28-2026-dsm.tif" \
  --dtm "images_tiff/Seruat-Dua-2-28-2026-dtm.tif" \
  --ndre "images_tiff/Seruat-Dua-2-28-2026-orthophoto-NDRE.tif" \
  --out "output_trees.csv" \
  --config "config/default.json"
```

Jika file memiliki multi-band, pilih band dengan argumen opsional:

```bash
python -m src.runner ... --dsm-band 1 --dtm-band 1 --ndre-band 1
```

Catatan: RDS mensyaratkan raster analitis single-band Float32. Jika input berupa RGBA (`uint8`), pipeline tetap bisa membaca band yang dipilih, tetapi hasil numerik berpotensi tidak valid untuk nDSM/NDRE.

Output CLI menampilkan ringkasan JSON termasuk `tm_trees`, `tbm_trees`, `kenthosan_trees`, `sph_tm_tbm`, `healthy_trees`, `suspect_trees`, `abnormal_trees`, dan `runtime_seconds`.

Override parameter secara dinamis tanpa edit file config:

```bash
python -m src.runner \
  --dsm "images_tiff/AME-II-09042026-dsm.tif" \
  --dtm "images_tiff/AME-II-09042026-dtm.tif" \
  --ndre "images_tiff/AME-II-09042026-orthophoto-NDRE.tif" \
  --out "output_dynamic.csv" \
  --config "config/default.json" \
  --set dedup_radius_m=7.0 \
  --set ndre_tm_suspect_lte=0.40 \
  --set block_name="AME II"
```

Parameter performa penting untuk dataset besar:
- `enable_tiled_detection=true|false`
- `tile_size_px` (default `4096`)
- `tile_overlap_m` (default `8.0`)
- `num_workers` (default `0` = auto)

Contoh tuning performa:

```bash
python -m src.runner \
  --dsm "images_tiff/AME-II-09042026-dsm.tif" \
  --dtm "images_tiff/AME-II-09042026-dtm.tif" \
  --ndre "images_tiff/AME-II-09042026-orthophoto-NDRE.tif" \
  --out "output_fast.csv" \
  --config "config/default.json" \
  --set enable_tiled_detection=true \
  --set tile_size_px=4096 \
  --set tile_overlap_m=8 \
  --set num_workers=20
```

## Menjalankan aplikasi Streamlit

```bash
streamlit run streamlit_app.py
```

Catatan input data:
- UI Streamlit memakai path lokal agar stabil untuk GeoTIFF berukuran besar.
- Pastikan file sudah tersedia di disk server/mesin yang menjalankan Streamlit.

Fitur UI:
- Input `.tif` via path lokal (path mode only)
- Validasi metadata raster sebelum proses
- Progress bar per tahap proses
- Status sukses/gagal dengan error message
- Dashboard hasil klasifikasi (`TM/TBM/Kenthosan`, `Healthy/Suspect/Abnormal`)
- Riwayat pengolahan tersimpan ke SQLite lokal (`.app_state/history.db`)
