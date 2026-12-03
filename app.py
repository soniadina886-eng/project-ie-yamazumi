import streamlit as st
import pandas as pd
import numpy as np
from difflib import SequenceMatcher
import re
import io

# ==========================================
# KONFIGURASI HALAMAN
# ==========================================
st.set_page_config(
    page_title="Update Yamazumi to New Season",
    page_icon="👟",
    layout="wide"
)

st.markdown("""
<style>
    .block-container { padding-top: 2rem; padding-bottom: 2rem; }
    div[data-testid="stMetric"] {
        background-color: #f8fafc;
        border: 1px solid #e2e8f0;
        padding: 1rem 1.2rem;
        border-radius: 12px;
    }
</style>
""", unsafe_allow_html=True)

# ==========================================
# 1. KONFIGURASI DEPARTEMEN YAMAZUMI
# ==========================================
DEPT_CONFIG = [
    {"dept": "Cutting", "sheet": "Cutting", "col_proc": 3, "col_mp": 14, "start_row": 7},
    {"dept": "Cut-Prep", "sheet": "Cut-Prep", "col_proc": 3, "col_mp": 9, "start_row": 7},
    {"dept": "Prep 1", "sheet": "Prep 1", "col_proc": 3, "col_mp": 12, "start_row": 7},
    {"dept": "DNS", "sheet": "DNS", "col_proc": 3, "col_mp": 14, "start_row": 7},
    {"dept": "CSC", "sheet": "CSC", "col_proc": 3, "col_mp": 12, "start_row": 7},
    {"dept": "Prep 2", "sheet": "Prep 2", "col_proc": 3, "col_mp": 12, "start_row": 7},
    {"dept": "Stitching", "sheet": "Stit", "col_proc": 2, "col_mp": 8, "start_row": 7},
    {"dept": "Corona Treatment", "sheet": "Corona Treatment", "col_proc": 2, "col_mp": 7, "start_row": 7},
    {"dept": "Assembly", "sheet": "Assy", "col_proc": 1, "col_mp": 6, "start_row": 7},
]

INTERNAL_LINE_SUPPORT = (
    "water spider", "waterspider", "ws ", "ws-", "setting component",
    "indirect", "input assembling", "material handler"
)

def is_line_support(proc_name, cat_name=""):
    combined = f"{proc_name} {cat_name}".lower().strip()
    if combined == "ws" or combined.startswith("ws "):
        return True
    return any(kw in combined for kw in INTERNAL_LINE_SUPPORT)

def hitung_harmonic_pph(pph_list):
    valid = [p for p in pph_list if p > 0]
    return (1.0 / sum(1.0 / p for p in valid)) if valid else 0.0

# ==========================================
# 2. PEMAHAMAN PROSES KERJA SEPATU (ACTION + PART + CHEMICAL)
# ==========================================
KAMUS_PERBAIKAN = {
    # Perbaikan typo yang sering muncul di PFC
    r'\bob\b': 'on',
    r'\bbuttom\b': 'bottom',
    r'\bhear\b': 'heat',
    r'\btunnerl\b': 'tunnel',
    r'\btunel\b': 'tunnel',
    r'\bareas\b': 'area',
    r'\btriming\b': 'trimming',
    r'\balumunium\b': 'aluminum',
    # Penyeragaman istilah kerja & singkatan
    r'\b1st\b': 'first', r'\b2nd\b': 'second', r'\b3rd\b': 'third', r'\b4th\b': 'fourth',
    r'\bcutting\b': 'cut', r'\bcutt\b': 'cut', r'\bcuts\b': 'cut',
    r'\bplc\b': 'placement', r'\bplace\b': 'placement', r'\bputting\b': 'placement', r'\bput\b': 'placement',
    r'\bmed\b': 'medial', r'\blat\b': 'lateral',
    r'\brf\b': 'reinforcer', r'\breinf\b': 'reinforcer',
    r'\bpriming\b': 'primer',
    r'\bcementing\b': 'cement',
    r'\bbuffing\b': 'buff',
    r'\broughing\b': 'rough',
    r'\bloading\b': 'load',
    r'\bpressing\b': 'press',
    r'\bmolding\b': 'mold',
    r'\bskiving\b': 'skive',
    r'\bstch\b': 'stitch', r'\bstitching\b': 'stitch', r'\bsew\b': 'stitch', r'\bsewing\b': 'stitch',
    r'\bhm\b': 'hotmelt', r'\bhot melt\b': 'hotmelt',
    r'\bheat set\b': 'heatset', r'\bheat setter\b': 'heatset',
    r'\bpull tab\b': 'pulltab', r'\btoe box\b': 'toebox', r'\bback part\b': 'backpart',
    r'\beye stay\b': 'eyestay',
}

KATA_SAMBUNG = {
    'on', 'to', 'and', 'the', 'of', 'with', 'in', 'at', 'for', 'a', 'an',
    'by', 'from', 'into', 'then', 'after', 'before', 'use', 'using',
    'area', 'part', 'name', 'description', 'process', 'time', 'temp', 'sec', 'min'
}

def ekstrak_fitur_proses(teks):
    """Memecah kalimat proses menjadi: (1) kata inti tanpa urutan, (2) kode kimia/lem, (3) teks bersih."""
    s = str(teks).lower().strip()
    for pat, rep in KAMUS_PERBAIKAN.items():
        s = re.sub(pat, rep, s)

    # Satukan kode kimia/lem seperti "111 FT" -> "111ft", "111 GN" -> "111gn"
    s = re.sub(r'\b(\d{2,4})\s+([a-z]{1,3})\b', r'\1\2', s)

    # Ambil kode kimia/lem jika ada
    kode_kimia = set(re.findall(r'\b\d{2,4}[a-z]{1,3}\b', s))

    # Hapus parameter angka waktu/suhu seperti (time 3'-4', temp: 55-60°c) agar tidak mengganggu pencocokan inti
    s_tanpa_param = re.sub(r'\([^)]*(?:time|temp|sec|min|°c|psi|kg)[^)]*\)', ' ', s)
    s_clean = re.sub(r'[^a-z0-9\s]', ' ', s_tanpa_param)
    s_clean = re.sub(r'\s+', ' ', s_clean).strip()

    kata_inti = {w for w in s_clean.split() if len(w) > 1 and w not in KATA_SAMBUNG}
    return kata_inti, kode_kimia, s_clean

def kata_mirip(w1, w2):
    if w1 == w2:
        return True
    if len(w1) >= 4 and len(w2) >= 4:
        return SequenceMatcher(None, w1, w2).ratio() >= 0.84
    return False

def hitung_kesamaan_proses(teks_a, teks_b):
    kata_a, chem_a, clean_a = ekstrak_fitur_proses(teks_a)
    kata_b, chem_b, clean_b = ekstrak_fitur_proses(teks_b)

    if not kata_a or not kata_b:
        return 0.0
    if clean_a == clean_b:
        return 1.0

    # Jika keduanya menyebut kode lem spesifik (misal 111ft vs 111gn) dan kode lemnya berbeda, maka proses berbeda
    if chem_a and chem_b and chem_a != chem_b:
        return 0.30

    # Hitung kecocokan kata inti tanpa peduli urutan kata (bag-of-words fuzzy)
    cocok_a = sum(1 for wa in kata_a if any(kata_mirip(wa, wb) for wb in kata_b))
    cocok_b = sum(1 for wb in kata_b if any(kata_mirip(wb, wa) for wa in kata_a))

    presisi_a = cocok_a / len(kata_a)
    presisi_b = cocok_b / len(kata_b)
    skor_inti = 0.5 * presisi_a + 0.5 * presisi_b

    # Jika semua kata inti dari kalimat yang lebih pendek terkandung di kalimat yang lebih panjang
    if min(presisi_a, presisi_b) >= 0.85 and max(presisi_a, presisi_b) == 1.0:
        return 0.94

    skor_urutan = SequenceMatcher(None, clean_a, clean_b).ratio()
    return 0.78 * skor_inti + 0.22 * skor_urutan

# ==========================================
# 3. PEMBACAAN FILE PFC
# ==========================================
def baca_proses_pfc(file):
    xls = pd.ExcelFile(file)
    records = []
    seen = set()

    skip_sheets = ('LAYOUT', 'SKETCH', 'SPEC', 'CSS', 'INDEX', 'COVER', 'CHECKLIST', 'WEIGHT', 'CHEMICAL', 'OVERVIEW')
    header_labels = {
        'part name', 'description', 'process', 'nan', 'no', 'bol', 'comments',
        'process information', 'material', 'jig type', 'needle', 'thread',
        'stitch', 'spi', 'page', 'upper bol', 'outsole bol', 'bottom bol'
    }

    for sheet in xls.sheet_names:
        if any(sk in sheet.strip().upper() for sk in skip_sheets):
            continue

        df_s = pd.read_excel(xls, sheet_name=sheet, header=None)
        max_r, max_c = df_s.shape

        for r in range(max_r):
            for c in range(min(45, max_c)):
                val = str(df_s.iloc[r, c]).strip() if pd.notna(df_s.iloc[r, c]) else ""
                val_up = val.upper()

                # Format 1: Blok PART NAME + DESCRIPTION
                if val_up == "PART NAME" and r + 1 < max_r:
                    part_val, desc_val = "", ""
                    for cc in range(c + 1, min(c + 10, max_c)):
                        v = df_s.iloc[r, cc]
                        if pd.notna(v):
                            txt = re.sub(r'\s+', ' ', str(v)).strip()
                            if len(txt) >= 2 and txt.lower() not in header_labels:
                                part_val = txt
                                break
                    for cc in range(c + 1, min(c + 15, max_c)):
                        v = df_s.iloc[r + 1, cc]
                        if pd.notna(v):
                            txt = re.sub(r'\s+', ' ', str(v)).strip()
                            if len(txt) >= 3 and txt.lower() not in header_labels:
                                desc_val = txt
                                break

                    if desc_val:
                        # Hindari pengulangan jika part_val sudah tertulis di dalam desc_val
                        if part_val and part_val.lower() not in desc_val.lower():
                            nama_proses = f"{part_val} - {desc_val}"
                        else:
                            nama_proses = desc_val

                        _, _, clean_key = ekstrak_fitur_proses(nama_proses)
                        if (sheet, clean_key) not in seen and len(clean_key) >= 4:
                            seen.add((sheet, clean_key))
                            records.append({
                                "Sheet_PFC": sheet,
                                "Nama_Proses": nama_proses,
                                "Clean_Key": clean_key
                            })

                # Format 2: Tabel dengan kolom PROCESS (Assembly / Stockfit)
                elif val_up == "PROCESS" and c <= 6:
                    for rr in range(r + 1, max_r):
                        no_v = str(df_s.iloc[rr, 1]).strip() if pd.notna(df_s.iloc[rr, 1]) else ""
                        proc_v = str(df_s.iloc[rr, c]).strip() if pd.notna(df_s.iloc[rr, c]) else ""
                        if no_v.isdigit() and len(proc_v) >= 3 and proc_v.lower() not in header_labels:
                            proc_clean = re.sub(r'\s+', ' ', proc_v).strip()
                            _, _, clean_key = ekstrak_fitur_proses(proc_clean)
                            if (sheet, clean_key) not in seen:
                                seen.add((sheet, clean_key))
                                records.append({
                                    "Sheet_PFC": sheet,
                                    "Nama_Proses": proc_clean,
                                    "Clean_Key": clean_key
                                })

    return pd.DataFrame(records)

# ==========================================
# 4. PEMBACAAN FILE YAMAZUMI
# ==========================================
def baca_yamazumi_exact(file):
    xls = pd.ExcelFile(file)
    df_sum = pd.read_excel(xls, sheet_name='Summary', header=None)
    model_name = str(df_sum.iloc[4, 1]).strip()
    style = str(df_sum.iloc[5, 1]).strip()
    hourly_target = float(pd.to_numeric(df_sum.iloc[3, 5], errors='coerce'))

    df_prod = pd.read_excel(xls, sheet_name='Productivity', header=None)
    pph_sheet_lama = float(pd.to_numeric(df_prod.iloc[19, 11], errors='coerce') or 0)

    indirect_std_mp = 3.115015
    if 'Indirect List' in xls.sheet_names:
        df_ind = pd.read_excel(xls, sheet_name='Indirect List', header=None)
        val_std = pd.to_numeric(df_ind.iloc[17, 5], errors='coerce')
        if not np.isnan(val_std):
            indirect_std_mp = float(val_std)

    rows = []
    for cfg in DEPT_CONFIG:
        if cfg["sheet"] not in xls.sheet_names:
            continue
        df_d = pd.read_excel(xls, sheet_name=cfg["sheet"], header=None)
        for r in range(cfg["start_row"], len(df_d)):
            first_col = str(df_d.iloc[r, 0]).strip().lower()
            proc_val = df_d.iloc[r, cfg["col_proc"]]
            if first_col == 'total' or 'total' in str(proc_val).strip().lower():
                break
            if pd.isna(proc_val):
                continue
            proc_str = str(proc_val).strip()
            if len(proc_str) < 3 or proc_str.lower() in ['process', 'component name', 'nan']:
                continue
            cat_str = str(df_d.iloc[r, 2]).strip() if cfg["col_proc"] > 2 and pd.notna(df_d.iloc[r, 2]) else ""
            std_mp = pd.to_numeric(df_d.iloc[r, cfg["col_mp"]], errors='coerce')
            std_mp = 0.0 if pd.isna(std_mp) else float(std_mp)
            rows.append({
                "Department": cfg["dept"],
                "Process": proc_str,
                "Is_Support": is_line_support(proc_str, cat_str),
                "Standard_MP": std_mp
            })

    meta = {
        "model": model_name,
        "style": style,
        "hourly_target": hourly_target,
        "pph_sheet_lama": pph_sheet_lama,
        "indirect_std_mp": indirect_std_mp
    }
    return meta, pd.DataFrame(rows)

# ==========================================
# 5. TAMPILAN WEB
# ==========================================
st.title("👟 Update Yamazumi to New Season")

col1, col2, col3 = st.columns(3)
with col1:
    file_pfc_lama = st.file_uploader("1. Upload PFC Season Lama (.xlsx)", type=["xlsx"])
with col2:
    file_pfc_baru = st.file_uploader("2. Upload PFC Season Baru (.xlsx)", type=["xlsx"])
with col3:
    file_ymz = st.file_uploader("3. Upload Yamazumi (.xlsx)", type=["xlsx"])

if file_pfc_lama and file_pfc_baru and file_ymz:
    df_pfc_old = baca_proses_pfc(file_pfc_lama)
    df_pfc_new = baca_proses_pfc(file_pfc_baru)
    meta, df_ymz = baca_yamazumi_exact(file_ymz)

    if df_pfc_old.empty or df_pfc_new.empty:
        st.error("Data proses pada file PFC tidak terbaca. Pastikan format file sudah sesuai.")
        st.stop()

    st.markdown(f"**Model:** `{meta['model']}` | **Style:** `{meta['style']}` | **Target:** `{int(meta['hourly_target'])} pairs/jam`")
    st.markdown("---")

    # 1. COMPARE PFC LAMA VS PFC BARU (DICARI DI SELURUH SHEET PFC)
    new_keys = set(df_pfc_new['Clean_Key'])
    old_keys = set(df_pfc_old['Clean_Key'])

    hilang_rows = []
    for _, r in df_pfc_old.iterrows():
        if r['Clean_Key'] in new_keys:
            continue
        best = max((hitung_kesamaan_proses(r['Nama_Proses'], x) for x in df_pfc_new['Nama_Proses']), default=0.0)
        if best < 0.72:
            hilang_rows.append({
                "Sheet PFC": r['Sheet_PFC'],
                "Proses yang Hilang": r['Nama_Proses']
            })

    nambah_rows = []
    for _, r in df_pfc_new.iterrows():
        if r['Clean_Key'] in old_keys:
            continue
        best = max((hitung_kesamaan_proses(r['Nama_Proses'], x) for x in df_pfc_old['Nama_Proses']), default=0.0)
        if best < 0.72:
            nambah_rows.append({
                "Sheet PFC": r['Sheet_PFC'],
                "Proses yang Nambah": r['Nama_Proses']
            })

    df_hilang = pd.DataFrame(hilang_rows)
    df_nambah = pd.DataFrame(nambah_rows)

    st.subheader("1. Perbandingan Proses PFC Lama vs PFC Baru")
    c_left, c_right = st.columns(2)
    with c_left:
        st.error(f"Proses yang Hilang ({len(df_hilang)})")
        if not df_hilang.empty:
            st.dataframe(df_hilang, use_container_width=True, hide_index=True)
        else:
            st.info("Tidak ada proses yang hilang.")

    with c_right:
        st.success(f"Proses yang Nambah ({len(df_nambah)})")
        if not df_nambah.empty:
            st.dataframe(df_nambah, use_container_width=True, hide_index=True)
        else:
            st.info("Tidak ada proses yang nambah.")

    # 2. CEK PROSES DI YAMAZUMI & HITUNG M/P + PPH
    st.markdown("---")
    st.subheader("2. Pengecekan Proses di Yamazumi & Perhitungan M/P dan PPH")

    ymz_eval = []
    for _, r_y in df_ymz.iterrows():
        if r_y['Is_Support']:
            ymz_eval.append({
                "Hapus": False,
                "Department": r_y['Department'],
                "Proses di Yamazumi": r_y['Process'],
                "Referensi Sheet PFC": "-",
                "Std M/P": r_y['Standard_MP'],
                "Skor": 0.0
            })
            continue

        best_sc = 0.0
        best_info = "-"
        if not df_hilang.empty:
            for _, r_h in df_hilang.iterrows():
                sc = hitung_kesamaan_proses(r_y['Process'], r_h['Proses yang Hilang'])
                if sc > best_sc:
                    best_sc = sc
                    best_info = f"[{r_h['Sheet PFC']}] {r_h['Proses yang Hilang']}"

        ymz_eval.append({
            "Hapus": best_sc >= 0.48,
            "Department": r_y['Department'],
            "Proses di Yamazumi": r_y['Process'],
            "Referensi Sheet PFC": best_info if best_sc >= 0.32 else "-",
            "Std M/P": r_y['Standard_MP'],
            "Skor": best_sc
        })

    df_ymz_eval = pd.DataFrame(ymz_eval)

    tampil_semua = st.checkbox("Tampilkan seluruh baris proses Yamazumi", value=False)
    if tampil_semua:
        df_tampil = df_ymz_eval.drop(columns=["Skor"]).copy()
    else:
        df_tampil = df_ymz_eval[(df_ymz_eval['Hapus'] == True) | (df_ymz_eval['Skor'] >= 0.32)].drop(columns=["Skor"]).copy()
        if df_tampil.empty:
            df_tampil = df_ymz_eval.drop(columns=["Skor"]).copy()

    edited = st.data_editor(
        df_tampil,
        column_config={
            "Hapus": st.column_config.CheckboxColumn("Hapus Proses", default=False),
            "Std M/P": st.column_config.NumberColumn("Std M/P", format="%.4f")
        },
        disabled=["Department", "Proses di Yamazumi", "Referensi Sheet PFC", "Std M/P"],
        use_container_width=True,
        hide_index=True
    )

    df_ymz_eval.update(edited)
    df_stay = df_ymz_eval[df_ymz_eval['Hapus'] == False]
    df_hapus = df_ymz_eval[df_ymz_eval['Hapus'] == True]

    target = meta['hourly_target']
    ind_mp = meta['indirect_std_mp']

    rekap = []
    for cfg in DEPT_CONFIG:
        d = cfg["dept"]
        mp_lama = df_ymz_eval[df_ymz_eval['Department'] == d]['Std M/P'].sum()
        mp_baru = df_stay[df_stay['Department'] == d]['Std M/P'].sum()
        rekap.append({
            "Department": d,
            "Dihapus": int((df_hapus['Department'] == d).sum()),
            "Std M/P Lama": round(mp_lama, 4),
            "Std M/P Baru": round(mp_baru, 4),
            "PPH Lama": round(target / mp_lama, 2) if mp_lama > 0 else 0.0,
            "PPH Baru": round(target / mp_baru, 2) if mp_baru > 0 else 0.0,
        })

    rekap.append({
        "Department": "Indirect Manpower",
        "Dihapus": 0,
        "Std M/P Lama": round(ind_mp, 4),
        "Std M/P Baru": round(ind_mp, 4),
        "PPH Lama": round(target / ind_mp, 2),
        "PPH Baru": round(target / ind_mp, 2),
    })

    df_rekap = pd.DataFrame(rekap)
    tot_mp_lama = df_ymz_eval['Std M/P'].sum() + ind_mp
    tot_mp_baru = df_stay['Std M/P'].sum() + ind_mp
    tot_pph_lama = meta['pph_sheet_lama'] if meta['pph_sheet_lama'] > 0 else hitung_harmonic_pph(df_rekap['PPH Lama'])
    tot_pph_baru = hitung_harmonic_pph([(target / r['Std M/P Baru']) for _, r in df_rekap.iterrows() if r['Std M/P Baru'] > 0])

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Proses Dihapus", f"{len(df_hapus)} proses")
    k2.metric("Total Std M/P Baru", f"{tot_mp_baru:.2f}", delta=f"{tot_mp_baru - tot_mp_lama:+.2f}", delta_color="inverse")
    k3.metric("Total PPH Lama", f"{tot_pph_lama:.4f}")
    k4.metric("Total PPH Baru", f"{tot_pph_baru:.4f}", delta=f"{tot_pph_baru - tot_pph_lama:+.4f}")

    st.dataframe(df_rekap, use_container_width=True, hide_index=True)

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        df_hilang.to_excel(writer, index=False, sheet_name='PFC_Proses_Hilang')
        df_nambah.to_excel(writer, index=False, sheet_name='PFC_Proses_Nambah')
        df_hapus[['Department', 'Proses di Yamazumi', 'Referensi Sheet PFC', 'Std M/P']].to_excel(writer, index=False, sheet_name='Yamazumi_Dihapus')
        df_rekap.to_excel(writer, index=False, sheet_name='Update_MP_PPH')

    st.download_button(
        label="Download Hasil Update Yamazumi (.xlsx)",
        data=buf.getvalue(),
        file_name=f"Update_Yamazumi_{meta['model'][:25]}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        use_container_width=True
    )