from __future__ import annotations

import json
from pathlib import Path
import sqlite3
from datetime import datetime
from typing import Any

import pandas as pd
import rasterio
import streamlit as st

from src.config import PipelineConfig
from src.runner import run_pipeline


APP_DIR = Path(".app_state")
HISTORY_DB = APP_DIR / "history.db"
OUTPUT_DIR = Path("outputs")


def inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        :root {
            --bg-soft: #f4f7fb;
            --card: #ffffff;
            --text-main: #0f172a;
            --text-sub: #475569;
            --border-soft: rgba(15, 23, 42, 0.12);
        }
        .stApp {
            background:
                radial-gradient(1200px 400px at 10% -10%, rgba(14, 165, 233, 0.10), transparent 60%),
                radial-gradient(900px 500px at 95% 0%, rgba(16, 185, 129, 0.10), transparent 55%),
                var(--bg-soft);
        }
        .block-container {
            max-width: 1280px;
            padding-top: 1rem;
            padding-bottom: 2rem;
        }
        .hero {
            background: linear-gradient(135deg, #0f766e 0%, #0369a1 100%);
            color: #ffffff;
            border-radius: 16px;
            padding: 18px 20px;
            margin-bottom: 14px;
            box-shadow: 0 10px 24px rgba(2, 6, 23, 0.18);
        }
        .hero h1 {
            margin: 0;
            font-size: 1.55rem;
            font-weight: 700;
            letter-spacing: 0.2px;
        }
        .hero p {
            margin: 6px 0 0 0;
            opacity: 0.95;
            font-size: 0.96rem;
        }
        .kpi-card {
            border: 1px solid var(--border-soft);
            border-radius: 12px;
            padding: 12px 14px;
            background: linear-gradient(180deg, rgba(255,255,255,0.92) 0%, rgba(255,255,255,1) 100%);
            margin-bottom: 8px;
            box-shadow: 0 3px 12px rgba(2, 6, 23, 0.06);
        }
        .kpi-title {
            font-size: 0.82rem;
            color: var(--text-sub);
            margin: 0;
        }
        .kpi-value {
            font-size: 1.45rem;
            font-weight: 700;
            margin: 0;
            color: var(--text-main);
        }
        .section-chip {
            display: inline-block;
            font-size: 0.75rem;
            color: #0f172a;
            border: 1px solid rgba(15, 23, 42, 0.15);
            border-radius: 999px;
            padding: 2px 9px;
            margin-right: 6px;
            background: rgba(255, 255, 255, 0.8);
        }
        div[data-testid="stTabs"] button[role="tab"] {
            border-radius: 10px;
            padding: 0.5rem 0.8rem;
        }
        div[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {
            background: rgba(3, 105, 161, 0.12);
        }
        div.stButton > button {
            border-radius: 10px;
            border: 1px solid rgba(2, 132, 199, 0.3);
            transition: all 0.18s ease;
        }
        div.stButton > button:hover {
            transform: translateY(-1px);
            box-shadow: 0 6px 16px rgba(14, 116, 144, 0.18);
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_hero() -> None:
    st.markdown(
        """
        <div class="hero">
            <h1>Sistem Analisis Spasial Misi Cincin Api</h1>
            <p>TM/TBM/Kenthosan intelligence • Suspect screening • High-volume mission processing</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def kpi_card(title: str, value: str) -> None:
    st.markdown(
        f"""
        <div class="kpi-card">
            <p class="kpi-title">{title}</p>
            <p class="kpi-value">{value}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def init_storage() -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(HISTORY_DB) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,
                dsm_path TEXT,
                dtm_path TEXT,
                ndre_path TEXT,
                output_csv TEXT,
                summary_json TEXT,
                config_json TEXT,
                error_text TEXT
            )
            """
        )
        cols = [row[1] for row in conn.execute("PRAGMA table_info(runs)").fetchall()]
        if "config_json" not in cols:
            conn.execute("ALTER TABLE runs ADD COLUMN config_json TEXT")
        conn.commit()


def save_history(
    run_id: str,
    status: str,
    dsm_path: str,
    dtm_path: str,
    ndre_path: str,
    output_csv: str,
    summary: dict[str, Any] | None,
    config_data: dict[str, Any] | None,
    error_text: str | None,
) -> None:
    with sqlite3.connect(HISTORY_DB) as conn:
        conn.execute(
            """
            INSERT INTO runs (run_id, created_at, status, dsm_path, dtm_path, ndre_path, output_csv, summary_json, config_json, error_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                datetime.now().isoformat(timespec="seconds"),
                status,
                dsm_path,
                dtm_path,
                ndre_path,
                output_csv,
                json.dumps(summary, ensure_ascii=True) if summary is not None else None,
                json.dumps(config_data, ensure_ascii=True) if config_data is not None else None,
                error_text,
            ),
        )
        conn.commit()


def load_history() -> pd.DataFrame:
    with sqlite3.connect(HISTORY_DB) as conn:
        df = pd.read_sql_query(
            "SELECT run_id, created_at, status, dsm_path, dtm_path, ndre_path, output_csv, summary_json, config_json, error_text FROM runs ORDER BY created_at DESC",
            conn,
        )
    return df


def render_technical_panel(summary: dict[str, Any], config_data: dict[str, Any] | None = None) -> None:
    with st.expander("Technical Diagnostics (Config & Performance)", expanded=False):
        st.caption("Panel teknis untuk konfigurasi dan performa engine. Tidak memengaruhi dashboard spasial utama.")
        tech = {
            "runtime_seconds": summary.get("runtime_seconds"),
            "detection_mode": summary.get("detection_mode"),
            "workers": summary.get("workers"),
            "min_tree_distance_m": summary.get("min_tree_distance_m"),
            "height_artifact_pixels_filtered": summary.get("height_artifact_pixels_filtered"),
            "dsm_band": summary.get("dsm_band"),
            "dtm_band": summary.get("dtm_band"),
            "ndre_band": summary.get("ndre_band"),
        }
        st.json(tech)
        if config_data is not None:
            st.markdown("**Config Snapshot**")
            st.json(config_data)


def inspect_raster(path: str) -> dict[str, Any]:
    with rasterio.open(path) as src:
        return {
            "path": path,
            "count": src.count,
            "dtypes": ",".join(src.dtypes),
            "crs": str(src.crs),
            "shape": f"{src.height}x{src.width}",
            "nodata": src.nodata,
            "colorinterp": ",".join(ci.name for ci in src.colorinterp),
        }


def build_config_form() -> PipelineConfig:
    st.subheader("RDS v1.2 Configuration")
    c1, c2, c3 = st.columns(3)
    with c1:
        class_a_tm_min_h_gt = st.number_input(
            "TM height >",
            min_value=0.0,
            value=4.5,
            step=0.1,
            help="Ambang tinggi minimum untuk kelas TM (pohon dewasa produktif). Pohon dengan tinggi di atas nilai ini diklasifikasikan sebagai TM.",
        )
        tbm_min_h_gte = st.number_input(
            "TBM min height >=",
            min_value=0.0,
            value=2.5,
            step=0.1,
            help="Batas bawah tinggi khusus TBM/sisipan. Di bawah nilai ini objek tidak dianggap TBM.",
        )
    with c2:
        tbm_max_h_lte = st.number_input(
            "TBM max height <=",
            min_value=0.0,
            value=4.5,
            step=0.1,
            help="Batas atas tinggi khusus TBM/sisipan. Jika lebih tinggi dari nilai ini akan masuk kelas TM.",
        )
        ndre_tm_suspect_lte = st.number_input(
            "TM suspect NDRE <=",
            min_value=-1.0,
            max_value=1.0,
            value=0.38,
            step=0.01,
            help="Ambang NDRE untuk TM suspect Ganoderma. TM dengan NDRE <= nilai ini diberi status Suspect.",
        )
    with c3:
        ndre_tbm_healthy_gt = st.number_input(
            "TBM healthy NDRE >",
            min_value=-1.0,
            max_value=1.0,
            value=0.30,
            step=0.01,
            help="Ambang NDRE minimum agar kandidat TBM dianggap sehat. Jika <= nilai ini, kandidat diturunkan menjadi Kenthosan/Abnormal.",
        )
        dedup_radius_m = st.number_input(
            "Dedup radius (m)",
            min_value=0.1,
            value=6.0,
            step=0.1,
            help="Radius minimum antar centroid pohon untuk menghindari double counting. Semakin besar nilainya, jumlah deteksi cenderung lebih sedikit.",
        )

    c4, c5, c6 = st.columns(3)
    with c4:
        kenthosan_min_h_gte = st.number_input(
            "Kenthosan min height >=",
            min_value=0.0,
            value=1.5,
            step=0.1,
            help="Batas bawah tinggi Kenthosan (pohon stunting).",
        )
    with c5:
        kenthosan_max_h_lte = st.number_input(
            "Kenthosan max height <",
            min_value=0.0,
            value=2.5,
            step=0.1,
            help="Batas atas tinggi Kenthosan. Objek antara min Kenthosan dan nilai ini diperlakukan sebagai stunting.",
        )
    with c6:
        local_max_window_m = st.number_input(
            "Local maxima window (m)",
            min_value=0.5,
            value=5.0,
            step=0.5,
            help="Ukuran jendela pencarian puncak lokal pada nDSM. Jendela lebih besar membantu menekan puncak ganda dalam satu tajuk.",
        )

    c10, c11, c12 = st.columns(3)
    with c10:
        tbm_context_radius_m = st.number_input(
            "TBM context radius (m)",
            min_value=1.0,
            value=12.0,
            step=1.0,
            help="Radius lingkungan untuk membaca konteks blok saat membedakan TBM vs Kenthosan.",
        )
    with c11:
        tbm_context_tm_ratio_for_kenthosan = st.number_input(
            "Kenthosan TM ratio",
            min_value=0.1,
            max_value=1.0,
            value=0.60,
            step=0.05,
            help="Rasio minimum tetangga TM dalam radius konteks agar kandidat Class B diperlakukan sebagai Kenthosan.",
        )
    with c12:
        pass

    c7, c8, c9 = st.columns(3)
    with c7:
        apply_ndsm_median_filter = st.checkbox(
            "Apply nDSM median filter",
            value=True,
            help="Menghaluskan nDSM untuk mengurangi spike/noise lokal sebelum deteksi centroid.",
        )
    with c8:
        ndsm_median_size_px = int(
            st.number_input(
                "Median kernel (px)",
                min_value=1,
                value=3,
                step=2,
                help="Ukuran kernel median (pixel). Nilai ganjil seperti 3/5 disarankan.",
            )
        )
    with c9:
        max_height_plausible_m = st.number_input(
            "Max plausible height (m)",
            min_value=5.0,
            value=20.0,
            step=1.0,
            help="Batas atas tinggi yang dianggap masuk akal. Nilai di atas ini diperlakukan sebagai artefak dan tidak dipakai untuk deteksi.",
        )

    block_name = st.text_input(
        "Block name",
        value="AME II",
        help="Nama blok kebun yang akan ditulis ke kolom Block_Name pada CSV output untuk sinkronisasi dengan peta master.",
    )

    st.markdown("---")
    st.caption("Performance Settings")
    p1, p2, p3, p4 = st.columns(4)
    with p1:
        enable_tiled_detection = st.checkbox(
            "Enable tiled detection",
            value=True,
            help="Memecah deteksi centroid menjadi tile agar lebih cepat pada raster besar.",
        )
    with p2:
        tile_size_px = int(
            st.number_input(
                "Tile size (px)",
                min_value=512,
                value=4096,
                step=256,
                help="Ukuran tile piksel. Nilai terlalu kecil menambah overhead, terlalu besar menambah beban per tile.",
            )
        )
    with p3:
        tile_overlap_m = st.number_input(
            "Tile overlap (m)",
            min_value=1.0,
            value=8.0,
            step=1.0,
            help="Overlap antar tile untuk mencegah objek di batas tile hilang atau terduplikasi.",
        )
    with p4:
        num_workers = int(
            st.number_input(
                "Workers",
                min_value=0,
                value=0,
                step=1,
                help="Jumlah worker paralel. 0 = otomatis (CPU core - 2).",
            )
        )

    return PipelineConfig(
        class_a_tm_min_h_gt=class_a_tm_min_h_gt,
        tbm_min_h_gte=tbm_min_h_gte,
        tbm_max_h_lte=tbm_max_h_lte,
        kenthosan_min_h_gte=kenthosan_min_h_gte,
        kenthosan_max_h_lte=kenthosan_max_h_lte,
        class_c_noise_h_lt=kenthosan_min_h_gte,
        ndre_tm_suspect_lte=ndre_tm_suspect_lte,
        ndre_tbm_healthy_gt=ndre_tbm_healthy_gt,
        local_max_window_m=local_max_window_m,
        dedup_radius_m=dedup_radius_m,
        tbm_context_radius_m=tbm_context_radius_m,
        tbm_context_tm_ratio_for_kenthosan=tbm_context_tm_ratio_for_kenthosan,
        apply_ndsm_median_filter=apply_ndsm_median_filter,
        ndsm_median_size_px=ndsm_median_size_px,
        max_height_plausible_m=max_height_plausible_m,
        enable_tiled_detection=enable_tiled_detection,
        tile_size_px=tile_size_px,
        tile_overlap_m=tile_overlap_m,
        num_workers=num_workers,
        block_name=block_name,
        dsm_band=1,
        dtm_band=1,
        ndre_band=1,
        action_tm_suspect="Circle_5m",
        action_tm_healthy="None",
        action_tbm_abnormal="Field_Verification",
        action_tbm_healthy="None",
        output_crs_epsg=4326,
    )


def render_summary(summary: dict[str, Any], output_csv: str, config_data: dict[str, Any] | None = None) -> None:
    st.success("Processing completed")
    st.markdown(
        '<span class="section-chip">Result</span><span class="section-chip">Dashboard</span><span class="section-chip">History Ready</span>',
        unsafe_allow_html=True,
    )

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        kpi_card("Total Trees", str(int(summary.get("total_trees", 0))))
    with m2:
        kpi_card("TM", str(int(summary.get("tm_trees", 0))))
    with m3:
        kpi_card("TBM", str(int(summary.get("tbm_trees", 0))))
    with m4:
        kpi_card("Kenthosan", str(int(summary.get("kenthosan_trees", 0))))

    s1, s2, s3, s4 = st.columns(4)
    with s1:
        kpi_card("Healthy", str(int(summary.get("healthy_trees", 0))))
    with s2:
        kpi_card("Suspect", str(int(summary.get("suspect_trees", 0))))
    with s3:
        kpi_card("Block", str(config_data.get("block_name", "-")) if isinstance(config_data, dict) else "-")
    with s4:
        kpi_card("SPH TM+TBM", str(int(summary.get("sph_tm_tbm", 0))))
    render_technical_panel(summary, config_data)

    out_path = Path(output_csv)
    if out_path.exists():
        df = pd.read_csv(out_path)

        tab_overview, tab_charts, tab_table = st.tabs(["Overview", "Charts", "Preview Table"])

        with tab_overview:
            if df.empty:
                st.info("Output CSV kosong.")
            else:
                class_counts = df["Classification"].value_counts().rename_axis("Classification").reset_index(name="Count")
                health_series = df.loc[df["Health_Status"].isin(["Healthy", "Suspect"]), "Health_Status"]
                health_counts = health_series.value_counts().rename_axis("Health_Status").reset_index(name="Count")
                block_counts = df["Block_Name"].value_counts().rename_axis("Block_Name").reset_index(name="Count")

                o1, o2 = st.columns(2)
                with o1:
                    st.markdown("**Jumlah per Classification**")
                    st.dataframe(class_counts, use_container_width=True)
                with o2:
                    st.markdown("**Jumlah per Health_Status**")
                    st.dataframe(health_counts, use_container_width=True)

                st.markdown("**Distribusi per Block**")
                st.dataframe(block_counts, use_container_width=True)

        with tab_charts:
            if df.empty:
                st.info("Tidak ada data untuk divisualisasi.")
            else:
                c1, c2 = st.columns(2)
                with c1:
                    st.markdown("**Classification Count**")
                    st.bar_chart(df["Classification"].value_counts())
                with c2:
                    st.markdown("**Health Status Count (Healthy/Suspect)**")
                    health_series_plot = df.loc[df["Health_Status"].isin(["Healthy", "Suspect"]), "Health_Status"]
                    health_plot = health_series_plot.value_counts()
                    st.bar_chart(health_plot)

                c3, c4 = st.columns(2)
                with c3:
                    st.markdown("**TM vs TBM vs Kenthosan vs Suspect (Derived)**")
                    derived = pd.Series(
                        {
                            "TM": int((df["Classification"] == "TM").sum()),
                            "TBM": int((df["Classification"] == "TBM").sum()),
                            "Kenthosan": int((df["Classification"] == "Kenthosan").sum()),
                            "Suspect": int((df["Health_Status"] == "Suspect").sum()),
                        }
                    )
                    st.bar_chart(derived)
                with c4:
                    st.markdown("**Height Distribution by Classification**")
                    hist_df = df[["Height_m", "Classification"]].copy()
                    hist_df["Height_Bin"] = pd.cut(hist_df["Height_m"], bins=12)
                    piv = (
                        hist_df.groupby(["Height_Bin", "Classification"], observed=False)
                        .size()
                        .unstack(fill_value=0)
                    )
                    piv.index = piv.index.astype(str)
                    st.bar_chart(piv)

        with tab_table:
            st.subheader("Result Preview")
            preview_limit = int(st.number_input("Preview rows", min_value=50, max_value=2000, value=100, step=50))
            st.caption(
                "Preview hanya menampilkan sebagian data untuk performa UI. Seluruh data tetap tersimpan di file CSV output."
            )
            st.dataframe(df.head(preview_limit), use_container_width=True)

        st.download_button(
            label="Download Output CSV",
            data=out_path.read_bytes(),
            file_name=out_path.name,
            mime="text/csv",
            use_container_width=True,
        )


def run_tab() -> None:
    st.header("Process Mission")

    with st.expander("Restore previous result (tanpa re-run)", expanded=False):
        hist_df = load_history()
        success_df = hist_df[hist_df["status"] == "success"].copy() if not hist_df.empty else pd.DataFrame()
        if success_df.empty:
            st.info("Belum ada hasil sukses yang tersimpan di history.")
        else:
            success_df = success_df.reset_index(drop=True)
            labels = [
                f"{row['run_id']} | {row['created_at']} | {Path(str(row['output_csv'])).name}"
                for _, row in success_df.iterrows()
            ]
            idx = st.selectbox("Pilih hasil yang ingin ditampilkan", range(len(labels)), format_func=lambda i: labels[i])
            if st.button("Load selected result", key="load_selected_result", use_container_width=True):
                row = success_df.iloc[int(idx)]
                summary = json.loads(row["summary_json"]) if pd.notna(row["summary_json"]) else None
                config_data = json.loads(row["config_json"]) if pd.notna(row.get("config_json")) else None
                output_csv = str(row["output_csv"])
                if summary is None:
                    st.warning("Summary tidak tersedia, tetapi CSV masih bisa diunduh dari tab History.")
                elif not Path(output_csv).exists():
                    st.warning(f"File output tidak ditemukan: {output_csv}")
                else:
                    render_summary(summary, output_csv, config_data)

    st.info("Input mode menggunakan path lokal untuk stabilitas proses file GeoTIFF besar.")

    dsm_path = st.text_input("DSM .tif", value="images_tiff/AME-II-09042026-dsm.tif")
    dtm_path = st.text_input("DTM .tif", value="images_tiff/AME-II-09042026-dtm.tif")
    ndre_path = st.text_input("NDRE .tif", value="images_tiff/AME-II-09042026-orthophoto-NDRE.tif")

    output_name = st.text_input(
        "Output CSV Name",
        value=f"output_trees_v12_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
    )
    output_csv = str(OUTPUT_DIR / output_name)

    with st.expander("Processing Parameters", expanded=False):
        config = build_config_form()

    if st.button("Validate Input", use_container_width=True):
        if not dsm_path or not dtm_path or not ndre_path:
            st.error("Please provide DSM, DTM, and NDRE files first.")
        else:
            try:
                meta = [inspect_raster(dsm_path), inspect_raster(dtm_path), inspect_raster(ndre_path)]
                st.dataframe(pd.DataFrame(meta), use_container_width=True)
            except Exception as exc:
                st.error(f"Validation failed: {exc}")

    if st.button("Start Processing", use_container_width=True, type="primary"):
        if not dsm_path or not dtm_path or not ndre_path:
            st.error("Please provide DSM, DTM, and NDRE files first.")
            return

        run_id = datetime.now().strftime("RUN-%Y%m%d-%H%M%S")
        progress = st.progress(0.0, text="Queued")
        status_box = st.empty()

        def progress_cb(p: float, msg: str) -> None:
            progress.progress(float(max(0.0, min(1.0, p))), text=msg)
            status_box.info(msg)

        try:
            summary = run_pipeline(
                dsm_path=dsm_path,
                dtm_path=dtm_path,
                ndre_path=ndre_path,
                output_csv=output_csv,
                config=config,
                progress_callback=progress_cb,
            )
            save_history(
                run_id=run_id,
                status="success",
                dsm_path=dsm_path,
                dtm_path=dtm_path,
                ndre_path=ndre_path,
                output_csv=output_csv,
                summary=summary,
                config_data=config.to_dict(),
                error_text=None,
            )
            render_summary(summary, output_csv, config.to_dict())
        except Exception as exc:
            progress.progress(1.0, text="Failed")
            status_box.error(str(exc))
            save_history(
                run_id=run_id,
                status="failed",
                dsm_path=dsm_path,
                dtm_path=dtm_path,
                ndre_path=ndre_path,
                output_csv=output_csv,
                summary=None,
                config_data=config.to_dict(),
                error_text=str(exc),
            )

def history_tab() -> None:
    st.header("Processing History")
    df = load_history()
    if df.empty:
        st.info("No history available yet.")
        return

    st.dataframe(df[["run_id", "created_at", "status", "output_csv"]], use_container_width=True)
    run_ids = df["run_id"].tolist()
    selected = st.selectbox("Select Run", run_ids)

    selected_row = df[df["run_id"] == selected].iloc[0]
    st.write(f"Status: **{selected_row['status']}**")

    if selected_row["status"] == "success" and pd.notna(selected_row["summary_json"]):
        if st.button("Show dashboard for this run", key="show_history_dashboard", use_container_width=True):
            output_csv = str(selected_row["output_csv"])
            summary = json.loads(selected_row["summary_json"])
            config_data = json.loads(selected_row["config_json"]) if pd.notna(selected_row.get("config_json")) else None
            if Path(output_csv).exists():
                render_summary(summary, output_csv, config_data)
            else:
                st.warning(f"File output tidak ditemukan: {output_csv}")

    st.code(
        json.dumps(
            {
                "run_id": selected_row["run_id"],
                "created_at": selected_row["created_at"],
                "dsm_path": selected_row["dsm_path"],
                "dtm_path": selected_row["dtm_path"],
                "ndre_path": selected_row["ndre_path"],
                "output_csv": selected_row["output_csv"],
                "summary": json.loads(selected_row["summary_json"]) if pd.notna(selected_row["summary_json"]) else None,
                "config": json.loads(selected_row["config_json"]) if pd.notna(selected_row.get("config_json")) else None,
                "error_text": selected_row["error_text"],
            },
            indent=2,
        ),
        language="json",
    )

    output_csv = Path(str(selected_row["output_csv"]))
    if output_csv.exists() and output_csv.suffix.lower() == ".csv":
        st.download_button(
            label="Download CSV From History",
            data=output_csv.read_bytes(),
            file_name=output_csv.name,
            mime="text/csv",
            use_container_width=True,
        )


def main() -> None:
    st.set_page_config(
        page_title="RDS Spatial Analysis",
        page_icon="🌴",
        layout="wide",
    )
    inject_custom_css()
    render_hero()
    st.caption("Misi Cincin Api v1.2 • Streamlit Ops UI • Local path processing mode")

    with st.sidebar:
        st.markdown("### Control Panel")
        st.markdown("Gunakan path lokal `.tif` untuk kestabilan file berukuran besar.")
        st.markdown("#### Workflow")
        st.markdown("1. Isi path DSM / DTM / NDRE")
        st.markdown("2. Validate Input")
        st.markdown("3. Start Processing")
        st.markdown("4. Review dashboard & history")
        st.divider()
        st.markdown("#### Runtime Tips")
        st.markdown("- Aktifkan tiled detection")
        st.markdown("- Set worker sesuai core CPU")
        st.markdown("- Simpan hasil dengan nama misi yang jelas")

    init_storage()

    tab1, tab2 = st.tabs(["Run", "History"])
    with tab1:
        run_tab()
    with tab2:
        history_tab()


if __name__ == "__main__":
    main()
