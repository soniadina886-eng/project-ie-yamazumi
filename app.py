import streamlit as st
import pandas as pd
import numpy as np
from difflib import SequenceMatcher
import re
import io

# ==========================================
# KONFIGURASI HALAMAN & TAMPILAN MODERN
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
        box-shadow: 0 1px 2px rgba(0,0,0,0.04);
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

# Posisi aktual di Yamazumi yang memang tidak ada di PFC (Water Spider, dll.)
ACTUAL_NON_PFC_KEYWORDS = (
    "water spider", "waterspider", "ws ", "ws-", "setting component",
    "indirect", "input assembling", "material handler"
)

def is_actual_non_pfc(proc_name, cat_name=""):
    combined = f"{proc_name} {cat_name}".lower().strip()
    if combined == "ws" or combined.startswith("ws "):
        return True
    return any(kw in combined for kw in ACTUAL_NON_PFC_KEYWORDS)

def hitung_harmonic_pph(pph_list):
    valid = [p for p in pph_list if p > 0]
    if not valid:
        return 0.0
    return 1.0 / sum(1.0 / p for p in valid)

# ==========================================
# 2. OTAK SEMANTIK PROSES SEPATU (PFC <-> YAMAZUMI)
# ==========================================
IE_SYNONYMS = {
    r'\b1st\b': 'first', r'\b2nd\b': 'second', r'\b3rd\b': 'third', r'\b4th\b': 'fourth',
    r'\bcutting\b': 'cut', r'\bcutt\b': 'cut', r'\bcuts\b': 'cut',
    r'\bplc\b': 'placement', r'\bplace\b': 'placement', r'\bputting\b': 'placement', r'\bput\b': 'placement',
    r'\bmed\b': 'medial', r'\blat\b': 'lateral',
    r'\brf\b': 'reinforcer', r'\breinf\b': 'reinforcer',
    r'\btriming\b': 'trimming', r'\btrim\b': 'trimming',
    r'\btunel\b': 'tunnel', r'\bprep\b': 'preparation',
    r'\bstch\b': 'stitch', r'\bstitching\b': 'stitch', r'\bsew\b': 'stitch', r'\bsewing\b': 'stitch',
    r'\bsurge\b': 'serge', r'\boverlock\b': 'serge',
    r'\bzg\b': 'zigzag', r'\bzig zag\b': 'zigzag',
    r'\bhm\b': 'hotmelt', r'\bhot melt\b': 'hotmelt',
    r'\bpull tab\b': 'pulltab', r'\btoe box\b': 'toebox', r'\bback part\b': 'backpart',
    r'\bheat set\b': 'heatset', r'\bheat setter\b': 'heatset',
    r'\balumunium\b': 'aluminum', r'\beye stay\b': 'eyestay',
    r'\b\d+\s*pin\b': '', r'\b\d+\s*mm\b': '', r'\b\d+\s*cm\b': '',
}

PROCESS_ACTIONS = {
    'cut', 'skiving', 'skive', 'split', 'splitting', 'emboss', 'deboss', 'screen', 'print',
    'printing', 'heat', 'heatset', 'press', 'pressing', 'mold', 'molding', 'stitch', 'serge',
    'zigzag', 'bartack', 'backtack', 'placement', 'attach', 'attaching', 'apply', 'cement',
    'cementing', 'primer', 'priming', 'buff', 'buffing', 'rough', 'roughing', 'clean', 'cleaning',
    'wash', 'washing', 'corona', 'uv', 'laser', 'punch', 'punching', 'perforation', 'fold',
    'folding', 'turn', 'turning', 'trimming', 'remove', 'peel', 'mark', 'marking', 'roll',
    'rolling', 'hammer', 'pound', 'pounding', 'lasting', 'lace', 'lacing', 'insert', 'pack',
    'packing', 'qc', 'check', 'inspect', 'inspection', 'cooling', 'chiller', 'dry', 'drying',
    'hotmelt', 'laminate', 'lamination', 'weld', 'welding', 'hf', 'frequency', 'first', 'second', 'third'
}

STOPWORDS_IE = {
    'on', 'to', 'and', 'the', 'of', 'with', 'in', 'at', 'for', 'a', 'an',
    'use', 'using', 'jig', 'tool', 'area', 'after', 'before', 'top', 'bottom',
    'extra', 'material', 'component', 'process', 'by', 'from', 'into', 'then',
    'part', 'name', 'description', 'upper', 'bol', 'outsole', 'left', 'right', 'pair'
}

def normalisasi_teks(teks):
    s = str(teks).lower().strip()
    for pat, rep in IE_SYNONYMS.items():
        s = re.sub(pat, rep, s)
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s

def ekstrak_konsep_proses(teks):
    clean = normalisasi_teks(teks)
    tokens = [w for w in clean.split() if len(w) > 1 and w not in STOPWORDS_IE]
    actions = {w for w in tokens if w in PROCESS_ACTIONS}
    return " ".join(tokens), set(tokens), actions

def word_fuzzy_match(w1, w2):
    if w1 == w2:
        return 1.0
    if len(w1) >= 4 and len(w2) >= 4 and (w1 in w2 or w2 in w1):
        return 0.90
    return SequenceMatcher(None, w1, w2).ratio()

def hitung_kecocokan_proses(teks_a, teks_b):
    clean_a, tok_a, act_a = ekstrak_konsep_proses(teks_a)
    clean_b, tok_b, act_b = ekstrak_konsep_proses(teks_b)

    if not tok_a or not tok_b:
        return 0.0
    if clean_a == clean_b:
        return 1.0
    if len(clean_a) >= 5 and (clean_a in clean_b or clean_b in clean_a):
        return 0.95

    skor_a = sum(
        max(word_fuzzy_match(wa, wb) for wb in tok_b)
        for wa in tok_a
        if max(word_fuzzy_match(wa, wb) for wb in tok_b) >= 0.80
    ) / len(tok_a)

    skor_b = sum(
        max(word_fuzzy_match(wb, wa) for wa in tok_a)
        for wb in tok_b
        if max(word_fuzzy_match(wb, wa) for wa in tok_a) >= 0.80
    ) / len(tok_b)

    action_bonus = 0.0
    if act_a and act_b:
        irisan_act = act_a & act_b
        if irisan_act:
            action_bonus = 0.12 * (len(irisan_act) / max(len(act_a), len(act_b)))

    seq_sim = SequenceMatcher(None, clean_a, clean_b).ratio()
    skor_inti = 0.5 * skor_a + 0.5 * skor_b
    return min(1.0, 0.78 * skor_inti + 0.22 * seq_sim + action_bonus)

# ==========================================
# 3. PARSER PROSES PFC (FOKUS PADA PROSES KERJA)
# ==========================================
def baca_proses_pfc(file):
    """Membaca khusus aktivitas/deskripsi proses dari file PFC."""
    xls = pd.ExcelFile(file)
    records = []
    seen = set()

    skip_sheets = ('LAYOUT', 'SKETCH', 'SPEC', 'CSS', 'INDEX', 'COVER', 'CHECKLIST', 'WEIGHT', 'CHEMICAL', 'OVERVIEW')
    header_labels = {
        'part name', 'description', 'process', 'nan', 'no', 'bol',
        'comments', 'process information', 'material', 'jig type',
        'needle', 'thread', 'stitch', 'spi', 'page', 'upper bol', 'outsole bol', 'bottom bol'
    }

    for sheet in xls.sheet_names:
        s_up = sheet.strip().upper()
        if any(sk in s_up for sk in skip_sheets):
            continue

        df_s = pd.read_excel(xls, sheet_name=sheet, header=None)
        max_r, max_c = df_s.shape

        for r in range(max_r):
            for c in range(min(50, max_c)):
                val = str(df_s.iloc[r, c]).strip() if pd.notna(df_s.iloc[r, c]) else ""
                val_up = val.upper()

                if val_up == "PART NAME":
                    part_val, desc_val = "", ""
                    for cc in range(c + 1, min(c + 12, max_c)):
                        v = df_s.iloc[r, cc]
                        if pd.notna(v) and str(v).strip() and str(v).strip().lower() not in header_labels:
                            part_val = re.sub(r'\s+', ' ', str(v)).strip()
                            break
                    if r + 1 < max_r:
                        for cc in range(c + 1, min(c + 15, max_c)):
                            v = df_s.iloc[r + 1, cc]
                            if pd.notna(v) and str(v).strip() and str(v).strip().lower() not in header_labels:
                                desc_val = re.sub(r'\s+', ' ', str(v)).strip()
                                break

                    if not desc_val:
                        continue

                    label_proses = f"{part_val} - {desc_val}" if part_val else desc_val
                    key = (sheet, label_proses.lower())
                    if key not in seen:
                        seen.add(key)
                        records.append({
                            "Sheet_PFC": sheet,
                            "Deskripsi_Proses": desc_val,
                            "Proses_PFC": label_proses,
                            "Normalized": normalisasi_teks(label_proses)
                        })

                elif val_up == "PROCESS" and c <= 6:
                    for rr in range(r + 1, max_r):
                        no_v = str(df_s.iloc[rr, 1]).strip() if pd.notna(df_s.iloc[rr, 1]) else ""
                        proc_v = str(df_s.iloc[rr, c]).strip() if pd.notna(df_s.iloc[rr, c]) else ""
                        if no_v.isdigit() and len(proc_v) >= 3 and proc_v.lower() not in header_labels:
                            proc_clean = re.sub(r'\s+', ' ', proc_v).strip()
                            key = (sheet, proc_clean.lower())
                            if key not in seen:
                                seen.add(key)
                                records.append({
                                    "Sheet_PFC": sheet,
                                    "Deskripsi_Proses": proc_clean,
                                    "Proses_PFC": proc_clean,
                                    "Normalized": normalisasi_teks(proc_clean)
                                })

    return pd.DataFrame(records)

# ==========================================
# 4. PARSER YAMAZUMI (EXACT MP & PPH)
# ==========================================
def baca_yamazumi_exact(file):
    xls = pd.ExcelFile(file)
    df_sum = pd.read_excel(xls, sheet_name='Summary', header=None)
    season = str(df_sum.iloc[3, 1]).strip()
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
                "Is_Actual_Non_PFC": is_actual_non_pfc(proc_str, cat_str),
                "Standard_MP": std_mp
            })

    meta = {
        "season": season,
        "model": model_name,
        "style": style,
        "hourly_target": hourly_target,
        "pph_sheet_lama": pph_sheet_lama,
        "indirect_std_mp": indirect_std_mp
    }
    return meta, pd.DataFrame(rows)

# ==========================================
# 5. ANTARMUKA WEBSITE (ALUR 3 LANGKAH)
# ==========================================
st.title("👟 Update Yamazumi to New Season")
st.caption("Fokus pada **Aktivitas Proses**: **1) Compare Proses PFC Lama vs PFC Baru** $\rightarrow$ **2) Cek & Hapus Proses di Yamazumi** $\rightarrow$ **3) Update Otomatis M/P & PPH**")

col1, col2, col3 = st.columns(3)
with col1:
    file_pfc_lama = st.file_uploader("1️⃣ Upload PFC LAMA (.xlsx)", type=["xlsx"])
with col2:
    file_pfc_baru = st.file_uploader("2️⃣ Upload PFC BARU (.xlsx)", type=["xlsx"])
with col3:
    file_ymz = st.file_uploader("3️⃣ Upload Yamazumi (.xlsx)", type=["xlsx"])

if file_pfc_lama and file_pfc_baru and file_ymz:
    with st.spinner("Membandingkan daftar proses PFC Lama vs PFC Baru, lalu mengecek dampaknya ke Yamazumi..."):
        df_pfc_old = baca_proses_pfc(file_pfc_lama)
        df_pfc_new = baca_proses_pfc(file_pfc_baru)
        meta, df_ymz = baca_yamazumi_exact(file_ymz)

    if df_pfc_old.empty or df_pfc_new.empty:
        st.error("Gagal membaca daftar proses pada salah satu file PFC. Pastikan file PFC yang diunggah valid.")
        st.stop()

    st.markdown("---")
    st.subheader(f"📦 Model: {meta['model']} | Style: {meta['style']} | Hourly Target: {int(meta['hourly_target'])} pairs/jam")

    # ==========================================
    # TAHAP 1: COMPARE PROSES PFC LAMA VS PFC BARU
    # ==========================================
    new_norm_set = set(df_pfc_new['Normalized'])
    old_norm_set = set(df_pfc_old['Normalized'])

    pfc_hilang_list = []
    for _, r_old in df_pfc_old.iterrows():
        if r_old['Normalized'] in new_norm_set:
            continue
        best_sim = max(
            (hitung_kecocokan_proses(r_old['Proses_PFC'], r_new['Proses_PFC']) for _, r_new in df_pfc_new.iterrows()),
            default=0.0
        )
        if best_sim < 0.82:
            pfc_hilang_list.append({
                "Sheet_PFC": r_old['Sheet_PFC'],
                "Proses_PFC_Dihapus": r_old['Proses_PFC'],
                "Kemiripan_Terdekat_%": round(best_sim * 100, 1)
            })

    pfc_baru_list = []
    for _, r_new in df_pfc_new.iterrows():
        if r_new['Normalized'] in old_norm_set:
            continue
        best_sim = max(
            (hitung_kecocokan_proses(r_new['Proses_PFC'], r_old['Proses_PFC']) for _, r_old in df_pfc_old.iterrows()),
            default=0.0
        )
        if best_sim < 0.82:
            pfc_baru_list.append({
                "Sheet_PFC": r_new['Sheet_PFC'],
                "Proses_PFC_Baru": r_new['Proses_PFC']
            })

    df_pfc_hilang = pd.DataFrame(pfc_hilang_list)
    df_pfc_baru = pd.DataFrame(pfc_baru_list)

    st.markdown("### 🔍 Tahap 1: Hasil Compare Proses (PFC Lama vs PFC Baru)")
    c_p1, c_p2, c_p3 = st.columns(3)
    c_p1.metric("Total Proses di PFC Lama", f"{len(df_pfc_old)} proses")
    c_p2.metric("🔴 Proses Hilang di PFC Baru", f"{len(df_pfc_hilang)} proses")
    c_p3.metric("➕ Proses Baru di PFC Baru", f"{len(df_pfc_baru)} proses")

    col_t1, col_t2 = st.columns(2)
    with col_t1:
        st.error(f"🗑️ Proses di PFC Lama yang Dihapus di PFC Baru ({len(df_pfc_hilang)} proses)")
        if not df_pfc_hilang.empty:
            st.dataframe(df_pfc_hilang, use_container_width=True, height=220)
        else:
            st.success("Tidak ada proses yang dihapus antara PFC Lama dan PFC Baru!")

    with col_t2:
        st.info(f"➕ Proses Baru yang Muncul di PFC Baru ({len(df_pfc_baru)} proses)")
        if not df_pfc_baru.empty:
            st.dataframe(df_pfc_baru, use_container_width=True, height=220)
        else:
            st.success("Tidak ada penambahan proses baru di PFC Baru.")

    # ==========================================
    # TAHAP 2: CEK PROSES DI YAMAZUMI
    # ==========================================
    st.markdown("---")
    st.markdown("### 🏭 Tahap 2: Cek Proses di Yamazumi (Hapus Proses yang Hilang)")
    st.caption("Sistem mencocokkan proses PFC yang hilang ke dalam Yamazumi. Posisi **Water Spider / Aktual Lini** otomatis dipertahankan (`Stay`) karena memang tidak ada di PFC dan disesuaikan kondisi aktual lapangan.")

    ymz_rows = []
    for _, r_y in df_ymz.iterrows():
        dept = r_y['Department']
        proc = r_y['Process']
        mp = r_y['Standard_MP']

        if r_y['Is_Actual_Non_PFC']:
            ymz_rows.append({
                "Hapus_Proses?": False,
                "Status": "🛡️ Aktual Yamazumi (Non-PFC)",
                "Department": dept,
                "Proses_di_Yamazumi": proc,
                "Pemicu_dari_PFC": "Water Spider / Suplai Aktual (Tidak ada di PFC)",
                "Kecocokan_%": 0.0,
                "Standard_MP": mp
            })
            continue

        best_score = 0.0
        best_trigger = "-"
        if not df_pfc_hilang.empty:
            for _, r_h in df_pfc_hilang.iterrows():
                sc = hitung_kecocokan_proses(proc, r_h['Proses_PFC_Dihapus'])
                if sc > best_score:
                    best_score = sc
                    best_trigger = f"[{r_h['Sheet_PFC']}] {r_h['Proses_PFC_Dihapus']}"

        harus_hapus = best_score >= 0.55
        ymz_rows.append({
            "Hapus_Proses?": harus_hapus,
            "Status": "🔴 Hapus dari Yamazumi" if harus_hapus else "🟢 Tetap Stay",
            "Department": dept,
            "Proses_di_Yamazumi": proc,
            "Pemicu_dari_PFC": best_trigger if best_score >= 0.40 else "-",
            "Kecocokan_%": round(best_score * 100, 1),
            "Standard_MP": mp
        })

    df_ymz_eval = pd.DataFrame(ymz_rows)

    f_mode = st.radio(
        "Tampilkan baris Yamazumi:",
        ["🔴 Hanya yang Terdeteksi Dihapus & Kandidat Terdekat", "📋 Semua Proses Yamazumi"],
        horizontal=True
    )

    if f_mode.startswith("🔴"):
        df_view = df_ymz_eval[(df_ymz_eval['Hapus_Proses?'] == True) | (df_ymz_eval['Kecocokan_%'] >= 35.0)].copy()
        if df_view.empty:
            df_view = df_ymz_eval.copy()
    else:
        df_view = df_ymz_eval.copy()

    edited_ymz = st.data_editor(
        df_view,
        column_config={
            "Hapus_Proses?": st.column_config.CheckboxColumn("Hapus?", default=False),
            "Kecocokan_%": st.column_config.ProgressColumn("Kecocokan Proses", min_value=0, max_value=100, format="%.0f%%"),
            "Standard_MP": st.column_config.NumberColumn("Std M/P", format="%.4f")
        },
        disabled=["Status", "Department", "Proses_di_Yamazumi", "Pemicu_dari_PFC", "Kecocokan_%", "Standard_MP"],
        use_container_width=True,
        height=340
    )

    df_ymz_eval.update(edited_ymz)
    df_stay = df_ymz_eval[df_ymz_eval['Hapus_Proses?'] == False].copy()
    df_dihapus = df_ymz_eval[df_ymz_eval['Hapus_Proses?'] == True].copy()

    # ==========================================
    # TAHAP 3: DAMPAK KE MANPOWER & PPH (EXACT FORMULA)
    # ==========================================
    st.markdown("---")
    st.markdown("### 📈 Tahap 3: Dampak Penghapusan Proses terhadap Manpower & PPH")

    target = meta['hourly_target']
    ind_mp = meta['indirect_std_mp']

    rekap_dept = []
    for cfg in DEPT_CONFIG:
        d = cfg["dept"]
        mp_lama = df_ymz_eval[df_ymz_eval['Department'] == d]['Standard_MP'].sum()
        mp_baru = df_stay[df_stay['Department'] == d]['Standard_MP'].sum()
        pph_lama = target / mp_lama if mp_lama > 0 else 0.0
        pph_baru = target / mp_baru if mp_baru > 0 else 0.0

        rekap_dept.append({
            "Department": d,
            "Proses_Dihapus": int((df_dihapus['Department'] == d).sum()),
            "Std_MP_Lama": round(mp_lama, 4),
            "Std_MP_Baru": round(mp_baru, 4),
            "Selisih_MP": round(mp_baru - mp_lama, 4),
            "PPH_Lama": round(pph_lama, 2),
            "PPH_Baru": round(pph_baru, 2),
            "Kenaikan_PPH": round(pph_baru - pph_lama, 2)
        })

    rekap_dept.append({
        "Department": "Indirect Manpower",
        "Proses_Dihapus": 0,
        "Std_MP_Lama": round(ind_mp, 4),
        "Std_MP_Baru": round(ind_mp, 4),
        "Selisih_MP": 0.0,
        "PPH_Lama": round(target / ind_mp, 2),
        "PPH_Baru": round(target / ind_mp, 2),
        "Kenaikan_PPH": 0.0
    })

    df_rekap = pd.DataFrame(rekap_dept)

    total_mp_lama = df_ymz_eval['Standard_MP'].sum() + ind_mp
    total_mp_baru = df_stay['Standard_MP'].sum() + ind_mp

    total_pph_lama = meta['pph_sheet_lama'] if meta['pph_sheet_lama'] > 0 else hitung_harmonic_pph(df_rekap['PPH_Lama'])
    total_pph_baru = hitung_harmonic_pph([
        (target / r['Std_MP_Baru']) if r['Std_MP_Baru'] > 0 else 0.0
        for _, r in df_rekap.iterrows()
    ])

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Proses Yamazumi Dihapus", f"{len(df_dihapus)} proses")
    m2.metric("Total Std M/P Baru", f"{total_mp_baru:.2f}", delta=f"{total_mp_baru - total_mp_lama:+.2f}", delta_color="inverse")
    m3.metric("Total PPH Lama", f"{total_pph_lama:.4f}")
    m4.metric("Total PPH Baru (Naik)", f"{total_pph_baru:.4f}", delta=f"{total_pph_baru - total_pph_lama:+.4f}")

    st.dataframe(df_rekap, use_container_width=True)

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine='openpyxl') as writer:
        df_rekap.to_excel(writer, index=False, sheet_name='1_Update_Productivity_PPH')
        df_dihapus[['Department', 'Proses_di_Yamazumi', 'Pemicu_dari_PFC', 'Standard_MP']].to_excel(
            writer, index=False, sheet_name='2_Proses_Yamazumi_Dihapus'
        )
        df_stay[['Status', 'Department', 'Proses_di_Yamazumi', 'Standard_MP']].to_excel(
            writer, index=False, sheet_name='3_Proses_Yamazumi_Stay'
        )
        df_pfc_hilang.to_excel(writer, index=False, sheet_name='4_Compare_PFC_Hilang')
        df_pfc_baru.to_excel(writer, index=False, sheet_name='5_Compare_PFC_Baru')

    st.download_button(
        label="📥 Download Hasil Update Yamazumi & PPH (.xlsx)",
        data=buf.getvalue(),
        file_name=f"Update_Yamazumi_{meta['model'][:25]}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        type="primary",
        use_container_width=True
    )