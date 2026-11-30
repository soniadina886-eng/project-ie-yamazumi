import streamlit as st
import pandas as pd
import numpy as np
from streamlit_gsheets import GSheetsConnection
import plotly.express as px
from datetime import datetime
from difflib import SequenceMatcher
import re
import io

st.set_page_config(page_title="IE Measurement - Season Comparator & Productivity Engine", layout="wide")

# Koneksi ke Database Google Sheets
conn = st.connection("gsheets", type=GSheetsConnection)

# ==========================================
# 1. KONFIGURASI DEPARTEMEN YAMAZUMI & PFC
# ==========================================
DEPT_CONFIG = [
    {"dept": "Cutting", "sheet": "Cutting", "col_proc": 3, "col_gwt": 11, "col_mp": 14, "col_blc": 17, "start_row": 7},
    {"dept": "Cut-Prep", "sheet": "Cut-Prep", "col_proc": 3, "col_gwt": 8, "col_mp": 9, "col_blc": 15, "start_row": 7},
    {"dept": "Prep 1", "sheet": "Prep 1", "col_proc": 3, "col_gwt": 8, "col_mp": 12, "col_blc": 13, "start_row": 7},
    {"dept": "DNS", "sheet": "DNS", "col_proc": 3, "col_gwt": 10, "col_mp": 14, "col_blc": 17, "start_row": 7},
    {"dept": "CSC", "sheet": "CSC", "col_proc": 3, "col_gwt": 8, "col_mp": 12, "col_blc": 15, "start_row": 7},
    {"dept": "Prep 2", "sheet": "Prep 2", "col_proc": 3, "col_gwt": 8, "col_mp": 12, "col_blc": 13, "start_row": 7},
    {"dept": "Stitching", "sheet": "Stit", "col_proc": 2, "col_gwt": 7, "col_mp": 8, "col_blc": 12, "start_row": 7},
    {"dept": "Corona Treatment", "sheet": "Corona Treatment", "col_proc": 2, "col_gwt": 6, "col_mp": 7, "col_blc": 8, "start_row": 7},
    {"dept": "Assembly", "sheet": "Assy", "col_proc": 1, "col_gwt": 5, "col_mp": 6, "col_blc": 10, "start_row": 7},
]

# Mapping kode awalan sheet PFC Nike standar ke Departemen Yamazumi
PFC_DEPT_PREFIXES = {
    "Cutting": ("UP01", "UP02", "UP03", "UP04"),
    "Cut-Prep": ("UP05", "UP06", "UP07", "UP08", "UP09", "UP10", "UP11", "UP12", "UP13"),
    "DNS": ("UC03", "UC04", "UC05", "UE01"),
    "Prep 1": ("UC01", "UC02", "UE02", "UE03", "UE04", "UE05", "UE06", "UE07"),
    "CSC": ("UC06",),
    "Stitching": ("UC07",),
    "Corona Treatment": ("BE08",),
    "Assembly": ("AS01", "AS02", "AS03"),
}

def hitung_harmonic_pph(pph_series):
    valid = [p for p in pph_series if p > 0]
    if not valid:
        return 0.0
    return 1.0 / sum(1.0 / p for p in valid)

def bersihkan_teks(teks):
    s = str(teks).lower().strip()
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s

def hitung_kemiripan(teks1, teks2):
    t1 = bersihkan_teks(teks1)
    t2 = bersihkan_teks(teks2)
    if not t1 or not t2:
        return 0.0
    if t1 == t2:
        return 1.0
    # Cek jika salah satu merupakan bagian utama dari yang lain (misal "eyestay medial" di dalam "eyestay medial - first cut")
    if len(t1) >= 5 and (t1 in t2 or t2 in t1):
        return 0.90
    # Token overlap (Jaccard) + SequenceMatcher
    set1, set2 = set(t1.split()), set(t2.split())
    stop = {'on', 'to', 'and', 'the', 'of', 'with', 'in', 'at', 'for', 'a'}
    set1, set2 = set1 - stop, set2 - stop
    jaccard = len(set1 & set2) / len(set1 | set2) if (set1 | set2) else 0.0
    seq = SequenceMatcher(None, t1, t2).ratio()
    return max(seq, (0.6 * jaccard + 0.4 * seq))

# ==========================================
# 2. PARSER YAMAZUMI MASTER LAMA
# ==========================================
def parse_yamazumi_full(file):
    xls = pd.ExcelFile(file)
    
    df_sum = pd.read_excel(xls, sheet_name='Summary', header=None)
    season = str(df_sum.iloc[3, 1]).strip()
    model_name = str(df_sum.iloc[4, 1]).strip()
    style = str(df_sum.iloc[5, 1]).strip()
    hourly_target = float(pd.to_numeric(df_sum.iloc[3, 5], errors='coerce'))
    
    df_prod = pd.read_excel(xls, sheet_name='Productivity', header=None)
    pph_commit_lama = float(pd.to_numeric(df_prod.iloc[5, 11], errors='coerce') or 0)
    pph_blc_lama = float(pd.to_numeric(df_prod.iloc[12, 11], errors='coerce') or 0)
    pph_std_lama = float(pd.to_numeric(df_prod.iloc[19, 11], errors='coerce') or 0)
    
    indirect_std_mp = 3.12
    indirect_blc_mp = 3.5
    if 'Indirect List' in xls.sheet_names:
        df_ind = pd.read_excel(xls, sheet_name='Indirect List', header=None)
        val_std = pd.to_numeric(df_ind.iloc[17, 5], errors='coerce')
        val_blc = pd.to_numeric(df_ind.iloc[17, 6], errors='coerce')
        if not np.isnan(val_std): indirect_std_mp = float(val_std)
        if not np.isnan(val_blc): indirect_blc_mp = float(val_blc)

    all_processes = []
    for cfg in DEPT_CONFIG:
        if cfg["sheet"] not in xls.sheet_names:
            continue
        df_d = pd.read_excel(xls, sheet_name=cfg["sheet"], header=None)
        for r in range(cfg["start_row"], len(df_d)):
            first_col = str(df_d.iloc[r, 0]).strip().lower()
            if first_col == 'total' or 'total' in str(df_d.iloc[r, cfg["col_proc"]]).strip().lower():
                break
            proc_name = df_d.iloc[r, cfg["col_proc"]]
            if pd.isna(proc_name):
                continue
            proc_str = str(proc_name).strip()
            if len(proc_str) < 3 or proc_str.lower() in ['process', 'component name', 'nan']:
                continue
            
            gwt = pd.to_numeric(df_d.iloc[r, cfg["col_gwt"]], errors='coerce')
            std_mp = pd.to_numeric(df_d.iloc[r, cfg["col_mp"]], errors='coerce')
            blc_mp = pd.to_numeric(df_d.iloc[r, cfg["col_blc"]], errors='coerce')
            
            gwt = 0.0 if pd.isna(gwt) else float(gwt)
            std_mp = 0.0 if pd.isna(std_mp) else float(std_mp)
            blc_mp = 0.0 if pd.isna(blc_mp) else float(blc_mp)
            
            if gwt > 0 or std_mp > 0:
                all_processes.append({
                    "Department": cfg["dept"],
                    "Process": proc_str,
                    "GWT": gwt,
                    "Standard_MP": std_mp,
                    "Blc_MP": blc_mp
                })
                
    df_all_proc = pd.DataFrame(all_processes)
    meta = {
        "season": season,
        "model_name": model_name,
        "style": style,
        "hourly_target": hourly_target,
        "pph_commit_lama": pph_commit_lama,
        "pph_blc_lama": pph_blc_lama,
        "pph_std_lama": pph_std_lama,
        "indirect_std_mp": indirect_std_mp,
        "indirect_blc_mp": indirect_blc_mp
    }
    return meta, df_all_proc

# ==========================================
# 3. PARSER DINAMIS SELURUH SHEET PFC NIKE
# ==========================================
def parse_pfc_dinamis(file):
    xls = pd.ExcelFile(file)
    pfc_records = []
    seen = set()

    ignore_exact = {
        'part name', 'description', 'process', 'upper bol', 'outsole bol',
        'counter', 'strobel', 'nan', 'no', 'bol', 'comments', 'process information'
    }

    for sheet_name in xls.sheet_names:
        s_upper = sheet_name.strip().upper()
        # Abaikan sheet layout/sketch/spec/cover yang bukan daftar operasi
        if any(skip in s_upper for skip in ['LAYOUT', 'SKETCH', 'SPEC', 'CSS', 'INDEX', 'COVER', 'PROCESS FLOW CHART', 'CHECKLIST', 'WEIGHT', 'EXCEPTION', 'BOL LIST', 'CHEMICAL']):
            continue

        # Deteksi departemen berdasarkan kode awalan sheet PFC Nike
        detected_dept = None
        for dept_name, prefixes in PFC_DEPT_PREFIXES.items():
            if s_upper.startswith(prefixes):
                detected_dept = dept_name
                break
        if not detected_dept:
            continue

        df_s = pd.read_excel(xls, sheet_name=sheet_name, header=None)
        max_r = len(df_s)
        max_c = min(55, df_s.shape[1])  # Abaikan kolom referensi paling kanan (>= col 60)

        for r in range(3, max_r):
            for c in range(max_c):
                val = str(df_s.iloc[r, c]).strip() if pd.notna(df_s.iloc[r, c]) else ""
                val_up = val.upper()

                # Pola 1: Format Block Nike (UP01, UC07, dll.) -> ada label PART NAME & DESCRIPTION
                if val_up == "PART NAME":
                    part_val = ""
                    desc_val = ""
                    # Cari nilai PART NAME di sebelah kanan baris yang sama
                    for cc in range(c + 1, min(c + 12, max_c)):
                        v = df_s.iloc[r, cc]
                        if pd.notna(v) and str(v).strip() and str(v).strip().upper() not in ignore_exact:
                            part_val = str(v).strip()
                            break
                    # Cari nilai DESCRIPTION di baris tepat di bawahnya
                    if r + 1 < max_r:
                        for cc in range(c + 1, min(c + 12, max_c)):
                            v = df_s.iloc[r + 1, cc]
                            if pd.notna(v) and str(v).strip() and str(v).strip().upper() not in ignore_exact:
                                desc_val = str(v).strip()
                                break
                    
                    if part_val and part_val.lower() not in ignore_exact:
                        combined = f"{part_val} ({desc_val})" if desc_val else part_val
                        key = (detected_dept, combined.lower())
                        if key not in seen:
                            seen.add(key)
                            pfc_records.append({
                                "Department": detected_dept,
                                "Sheet_PFC": sheet_name,
                                "Part_Name": part_val,
                                "PFC_Process": combined
                            })

                # Pola 2: Format Tabel Urut (AS02-Assembly, BE08-Corona Treatment, SF01) -> Header 'PROCESS' di kolom 3
                elif val_up == "PROCESS" and c <= 5:
                    for rr in range(r + 1, max_r):
                        no_val = str(df_s.iloc[rr, 1]).strip() if pd.notna(df_s.iloc[rr, 1]) else ""
                        proc_v = str(df_s.iloc[rr, c]).strip() if pd.notna(df_s.iloc[rr, c]) else ""
                        if no_val.isdigit() and len(proc_v) >= 3 and proc_v.lower() not in ignore_exact:
                            key = (detected_dept, proc_v.lower())
                            if key not in seen:
                                seen.add(key)
                                pfc_records.append({
                                    "Department": detected_dept,
                                    "Sheet_PFC": sheet_name,
                                    "Part_Name": proc_v,
                                    "PFC_Process": proc_v
                                })

    return pd.DataFrame(pfc_records)

# ==========================================
# 4. ANTARMUKA WEBSITE IE MEASUREMENT
# ==========================================
st.title("👟 IE Measurement: Auto-Compare PFC & Productivity Engine")
st.markdown("Otomatisasi *compare* **PFC Season Lama vs Baru** (berbasis kode *sheet* standar PFC & *Smart Fuzzy Matching*), kalkulasi ulang **M/P per Departemen**, hingga **Total PPH (Harmonic Formula)**.")

tab1, tab2 = st.tabs(["⚙️ 1. Compare Season & Update Productivity", "☁️ 2. Database Online Tim IE (Export SPSS)"])

with tab1:
    c1, c2 = st.columns(2)
    with c1:
        file_ymz = st.file_uploader("1️⃣ Upload File Yamazumi Master LAMA (.xlsx)", type=["xlsx"])
    with c2:
        file_pfc = st.file_uploader("2️⃣ Upload File PFC Season BARU (.xlsx)", type=["xlsx"])

    if file_ymz and file_pfc:
        try:
            with st.spinner("Membaca seluruh sheet Yamazumi & kode operasi PFC..."):
                meta, df_old = parse_yamazumi_full(file_ymz)
                df_pfc_new = parse_pfc_dinamis(file_pfc)

            if df_pfc_new.empty:
                st.warning("Tidak ditemukan sheet berkode standar PFC (UP01, UC07, AS02, dll.) pada file PFC yang diunggah.")
                st.stop()

            st.markdown("---")
            st.subheader(f"📦 Model: {meta['model_name']} | Style: {meta['style']}")

            col_s1, col_s2, col_s3, col_s4 = st.columns(4)
            with col_s1:
                season_baru = st.text_input("Season Baru", value="SU27")
            with col_s2:
                target_baru = st.number_input("Hourly Target Baru (Pairs/Jam)", value=int(meta['hourly_target']), step=10)
            with col_s3:
                takt_time_baru = 3600.0 / target_baru
                st.metric("Takt Time Baru", f"{takt_time_baru:.2f} detik")
            with col_s4:
                threshold_sim = st.slider("Sensitivitas Kemiripan Nama (%)", min_value=40, max_value=90, value=60, step=5) / 100.0

            # ==========================================
            # SMART FUZZY MATCHING PER DEPARTEMEN
            # ==========================================
            matched_rows = []
            matched_pfc_indices = set()

            for idx_old, row_old in df_old.iterrows():
                dept_old = row_old['Department']
                proc_old = row_old['Process']

                # Prioritaskan pencarian di departemen yang sama, lalu seluruh PFC sebagai cadangan
                sub_pfc = df_pfc_new[df_pfc_new['Department'] == dept_old]
                if sub_pfc.empty:
                    sub_pfc = df_pfc_new

                best_score = 0.0
                best_pfc_idx = None
                best_pfc_name = "-"

                for idx_pfc, row_pfc in sub_pfc.iterrows():
                    s1 = hitung_kemiripan(proc_old, row_pfc['Part_Name'])
                    s2 = hitung_kemiripan(proc_old, row_pfc['PFC_Process'])
                    score = max(s1, s2)
                    if score > best_score:
                        best_score = score
                        best_pfc_idx = idx_pfc
                        best_pfc_name = row_pfc['PFC_Process']

                is_match = best_score >= threshold_sim
                if is_match and best_pfc_idx is not None:
                    matched_pfc_indices.add(best_pfc_idx)

                matched_rows.append({
                    "Tetap_Dipakai": is_match,
                    "Department": dept_old,
                    "Proses_Yamazumi_Lama": proc_old,
                    "Padanan_di_PFC_Baru": best_pfc_name if best_score >= 0.40 else "(Tidak ditemukan)",
                    "Kemiripan_%": round(best_score * 100, 1),
                    "GWT": row_old['GWT'],
                    "Standard_MP_Lama": row_old['Standard_MP'],
                    "Blc_MP_Lama": row_old['Blc_MP']
                })

            df_compare_all = pd.DataFrame(matched_rows)

            st.markdown("### 🔍 Verifikasi Pencocokan Proses (Yamazumi Lama vs PFC Baru)")
            st.caption("Centang **Tetap_Dipakai** jika nama proses berbeda tapi sebenarnya sama. Uncheck jika proses tersebut benar-benar dihapus di season baru.")
            
            edited_compare = st.data_editor(
                df_compare_all,
                column_config={
                    "Tetap_Dipakai": st.column_config.CheckboxColumn("Tetap Dipakai?", default=True),
                    "Kemiripan_%": st.column_config.ProgressColumn("Kemiripan Nama", min_value=0, max_value=100, format="%.0f%%"),
                    "GWT": st.column_config.NumberColumn("GWT (detik)", format="%.2f")
                },
                disabled=["Department", "Proses_Yamazumi_Lama", "Padanan_di_PFC_Baru", "Kemiripan_%", "Standard_MP_Lama", "Blc_MP_Lama"],
                use_container_width=True,
                height=320
            )

            df_retained = edited_compare[edited_compare['Tetap_Dipakai'] == True].copy()
            df_deleted = edited_compare[edited_compare['Tetap_Dipakai'] == False].copy()

            df_retained['Standard_MP_Baru'] = df_retained['GWT'] / takt_time_baru
            df_retained['Blc_MP_Baru'] = np.ceil(df_retained['Standard_MP_Baru'])

            # Proses di PFC Baru yang belum terpasang dengan Yamazumi Lama
            unmatched_pfc = df_pfc_new.drop(index=list(matched_pfc_indices), errors='ignore').copy()

            col_d1, col_d2 = st.columns(2)
            with col_d1:
                st.error(f"🗑️ Proses Dihapus / Tidak Dipakai ({len(df_deleted)} proses)")
                st.dataframe(df_deleted[['Department', 'Proses_Yamazumi_Lama', 'GWT', 'Standard_MP_Lama']], use_container_width=True, height=240)

            with col_d2:
                st.success(f"➕ Kandidat Proses Baru dari PFC ({len(unmatched_pfc)} item)")
                if len(unmatched_pfc) > 0:
                    dept_options = [c["dept"] for c in DEPT_CONFIG]
                    df_added_init = pd.DataFrame({
                        "Tambah_Proses": [False] * len(unmatched_pfc),
                        "Department": unmatched_pfc['Department'].tolist(),
                        "Process": unmatched_pfc['PFC_Process'].tolist(),
                        "GWT": [15.0] * len(unmatched_pfc)
                    })
                    edited_added_raw = st.data_editor(
                        df_added_init,
                        column_config={
                            "Tambah_Proses": st.column_config.CheckboxColumn("Masukkan?", default=False),
                            "Department": st.column_config.SelectboxColumn("Departemen", options=dept_options, required=True),
                            "GWT": st.column_config.NumberColumn("Estimasi GWT (detik)", min_value=0.1, step=0.5)
                        },
                        use_container_width=True,
                        height=240
                    )
                    edited_added = edited_added_raw[edited_added_raw['Tambah_Proses'] == True].copy()
                    edited_added['Standard_MP_Baru'] = edited_added['GWT'] / takt_time_baru
                    edited_added['Blc_MP_Baru'] = np.ceil(edited_added['Standard_MP_Baru'])
                else:
                    edited_added = pd.DataFrame(columns=["Department", "Process", "GWT", "Standard_MP_Baru", "Blc_MP_Baru"])
                    st.info("Semua operasi PFC sudah tercocokkan dengan Yamazumi lama.")

            # Gabungkan seluruh proses aktif Season Baru
            df_ret_clean = df_retained[['Department', 'Proses_Yamazumi_Lama', 'GWT', 'Standard_MP_Baru', 'Blc_MP_Baru']].rename(columns={'Proses_Yamazumi_Lama': 'Process'})
            df_new_all = pd.concat([
                df_ret_clean,
                edited_added[['Department', 'Process', 'GWT', 'Standard_MP_Baru', 'Blc_MP_Baru']]
            ], ignore_index=True)

            # Rekap per Departemen sesuai struktur sheet 'Productivity'
            dept_order = [c["dept"] for c in DEPT_CONFIG]
            rekap_rows = []
            for d in dept_order:
                sub = df_new_all[df_new_all['Department'] == d]
                std_mp = sub['Standard_MP_Baru'].sum()
                blc_mp = sub['Blc_MP_Baru'].sum()
                pph_std = target_baru / std_mp if std_mp > 0 else 0
                pph_blc = target_baru / blc_mp if blc_mp > 0 else 0
                rekap_rows.append({
                    "Department": d,
                    "Total_GWT": round(sub['GWT'].sum(), 2),
                    "Standard_MP": round(std_mp, 2),
                    "Blc_MP": int(blc_mp),
                    "PPH_Standard": round(pph_std, 2),
                    "PPH_Blc": round(pph_blc, 2)
                })
            
            rekap_rows.append({
                "Department": "Indirect Manpower",
                "Total_GWT": 0.0,
                "Standard_MP": round(meta['indirect_std_mp'], 2),
                "Blc_MP": meta['indirect_blc_mp'],
                "PPH_Standard": round(target_baru / meta['indirect_std_mp'], 2),
                "PPH_Blc": round(target_baru / meta['indirect_blc_mp'], 2)
            })
            df_rekap_dept = pd.DataFrame(rekap_rows)

            total_std_mp_baru = df_rekap_dept['Standard_MP'].sum()
            pph_std_baru = hitung_harmonic_pph(df_rekap_dept['PPH_Standard'])
            pph_blc_baru = hitung_harmonic_pph(df_rekap_dept['PPH_Blc'])

            pph_std_lama = meta['pph_std_lama'] if meta['pph_std_lama'] > 0 else (meta['hourly_target'] / (df_old['Standard_MP'].sum() + meta['indirect_std_mp']))
            pph_blc_lama = meta['pph_blc_lama'] if meta['pph_blc_lama'] > 0 else (meta['hourly_target'] / (df_old['Blc_MP'].sum() + meta['indirect_blc_mp']))
            selisih_pph_std = pph_std_baru - pph_std_lama
            selisih_pph_blc = pph_blc_baru - pph_blc_lama

            st.markdown("---")
            st.subheader("📊 Perbandingan Sheet Productivity (Lama vs Baru)")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("PPH Standard Lama", f"{pph_std_lama:.4f}")
            m2.metric("PPH Standard Baru", f"{pph_std_baru:.4f}", delta=f"{selisih_pph_std:+.4f}")
            m3.metric("PPH Blc Lama", f"{pph_blc_lama:.4f}")
            m4.metric("PPH Blc Baru", f"{pph_blc_baru:.4f}", delta=f"{selisih_pph_blc:+.4f}")

            st.dataframe(df_rekap_dept, use_container_width=True)

            b1, b2 = st.columns(2)
            with b1:
                if st.button("☁️ Simpan Rekap ke Google Sheets (Untuk SPSS)", type="primary", use_container_width=True):
                    existing_data = conn.read(ttl=0)
                    new_row = pd.DataFrame([{
                        "tanggal": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "model_name": meta['model_name'],
                        "season_lama": meta['season'],
                        "season_baru": season_baru,
                        "hourly_target": target_baru,
                        "pph_lama": round(pph_std_lama, 4),
                        "pph_baru": round(pph_std_baru, 4),
                        "selisih_pph": round(selisih_pph_std, 4),
                        "mp_lama": round(df_old['Standard_MP'].sum() + meta['indirect_std_mp'], 2),
                        "mp_baru": round(total_std_mp_baru, 2),
                        "proses_dihapus": len(df_deleted),
                        "proses_ditambah": len(edited_added)
                    }])
                    updated_df = pd.concat([existing_data, new_row], ignore_index=True)
                    conn.update(data=updated_df)
                    st.success("✅ Tersimpan ke database Google Sheets!")

            with b2:
                buf = io.BytesIO()
                with pd.ExcelWriter(buf, engine='openpyxl') as writer:
                    df_rekap_dept.to_excel(writer, index=False, sheet_name='Productivity_Baru')
                    df_new_all.to_excel(writer, index=False, sheet_name='Summary_Yamazumi_Baru')
                    df_deleted.to_excel(writer, index=False, sheet_name='Proses_Dihapus')
                st.download_button(
                    label="📥 Download Hasil Yamazumi & Productivity (.xlsx)",
                    data=buf.getvalue(),
                    file_name=f"Yamazumi_{season_baru}_{meta['model_name'][:20]}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True
                )

        except Exception as e:
            st.error(f"Terjadi kesalahan pembacaan file: {e}")

with tab2:
    st.subheader("☁️ Database Riwayat Tim IE (Google Sheets)")
    try:
        df_db = conn.read(ttl=0)
        if not df_db.empty:
            st.dataframe(df_db, use_container_width=True)
            fig = px.bar(
                df_db, x='model_name', y=['pph_lama', 'pph_baru'],
                barmode='group', title="Perbandingan PPH Lama vs PPH Baru",
                labels={'value': 'Total PPH (Harmonic)', 'model_name': 'Model Sepatu'}
            )
            st.plotly_chart(fig, use_container_width=True)
            
            buf_spss = io.BytesIO()
            with pd.ExcelWriter(buf_spss, engine='openpyxl') as writer:
                df_db.to_excel(writer, index=False, sheet_name='Data_SPSS')
            st.download_button(
                label="📥 Export ke Excel untuk Uji Paired Sample t-Test (SPSS)",
                data=buf_spss.getvalue(),
                file_name="Data_SPSS_IE_Measurement.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            st.info("Database masih kosong. Silakan lakukan compare di Tab 1 terlebih dahulu.")
    except Exception:
        st.warning("Pastikan pengaturan Secrets Google Sheets sudah dihubungkan di Streamlit Cloud.")