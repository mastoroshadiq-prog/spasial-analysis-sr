# Perbaikan Issue Data WebODM vs Pipeline Python (Ringkas)

## Isu Utama
- Pipeline Python menampilkan warning: NDRE input bertipe `uint8` dengan 4 band (`RGBA`).
- RDS mensyaratkan input analitik: `DSM`, `DTM`, `NDRE` dalam **GeoTIFF single-band Float32**.
- File RGBA adalah **hasil render visual** (untuk tampilan peta), bukan nilai indeks ilmiah mentah.

## Dampak ke Hasil Analisis
- nDSM/NDRE menjadi tidak valid secara numerik jika memakai raster render (`uint8` RGBA).
- Klasifikasi `TM/TBM/Kenthosan/Suspect` berisiko salah karena ambang RDS berbasis nilai fisik (meter, NDRE -1..1).
- Output CSV tetap terbentuk, tetapi akurasi operasional dan acceptance test tidak dapat dipercaya.

## Yang Perlu Dilakukan di WebODM
- Ekspor ulang produk sebagai **raw analysis raster** (bukan styled map preview):
  - `DSM`: single-band, Float32, unit meter.
  - `DTM`: single-band, Float32, unit meter.
  - `NDRE`: single-band, Float32, rentang nilai indeks (idealnya -1..1).
- Hindari file yang teridentifikasi:
  - `colorinterp = red, green, blue, alpha`
  - `dtype = uint8`
- Pastikan ketiga raster memiliki:
  - CRS sama (mis. UTM zone proyek),
  - cakupan area sama,
  - resolusi/grid konsisten (pipeline tetap bisa align, tapi input konsisten lebih baik).

## Relevansi dengan Script Python
- Script saat ini memang bisa membaca multi-band (`--dsm-band`, `--dtm-band`, `--ndre-band`), tetapi itu hanya fallback teknis.
- Pipeline tetap memberi warning jika:
  - raster >1 band,
  - dtype bukan Float32.
- Warning tersebut adalah proteksi kualitas data agar user sadar bahwa hasil bisa invalid jika input bukan raw raster analitik.

## Checklist Validasi Sebelum Running
- Cek metadata cepat:
  - `count == 1`
  - `dtype == float32` (atau float64)
  - NDRE tidak dalam format RGBA.
- Jalankan contoh verifikasi:

```powershell
python -c "import rasterio; p='PATH_NDRE.tif'; s=rasterio.open(p); print('count=',s.count,'dtypes=',s.dtypes,'color=',[c.name for c in s.colorinterp]); s.close()"
```

Output yang diharapkan untuk NDRE valid:
- `count= 1`
- `dtypes= ('float32',)`
- `color` bukan `['red', 'green', 'blue', 'alpha']`

## Ringkasan Aksi
- Sumber masalah: input NDRE/DSM/DTM yang dipakai adalah raster visual RGBA.
- Solusi: ekspor ulang raw Float32 dari WebODM.
- Setelah input benar, pipeline Python v1.2 (multi-class) dapat dipakai untuk hasil yang sesuai RDS.
