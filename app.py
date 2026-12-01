import streamlit as st
import pandas as pd
import plotly.express as px
import glob
import re
import io

# ---------------------------------------------------
# 1. KONFIGURASI HALAMAN & TAMPILAN
# ---------------------------------------------------
st.set_page_config(
    page_title="Dashboard Target Operasi & Potensi Terkutip",
    page_icon="📍",
    layout="wide"
)

# ---------------------------------------------------
# 2. FUNGSI EKSTRAKSI WILAYAH & PEMUATAN DATA AMAN
# ---------------------------------------------------
def extract_gampong_desa(address):
    if pd.isna(address):
        return 'UNKNOWN'
    match = re.search(
        r'(?:KEL\.?|DESA|GAMPONG|GP\.?|DSN\.?|DUSUN)\s+([A-Z\s]+?)(?=\s+KEC|\s+KAB|\s+KOTA|$)',
        str(address).upper()
    )
    return match.group(1).strip() if match else 'UNKNOWN'

def extract_kecamatan(address):
    if pd.isna(address):
        return 'TIDAK DIKETAHUI'
    match = re.search(
        r'(?:KEC\.?|KECAMATAN)\s+([A-Z\s]+?)(?=\s+KAB|\s+KOTA|$)',
        str(address).upper()
    )
    return match.group(1).strip() if match else 'TIDAK DIKETAHUI'

@st.cache_data(ttl=600)
def load_and_combine_data():
    file_list = glob.glob("*.csv")
    file_list = [
        f for f in file_list
        if "Kode Plat" not in f
        and "Query result" not in f
        and "filtered" not in f
    ]

    if not file_list:
        return pd.DataFrame()

    df_list = []
    for file in file_list:
        try:
            df_temp = pd.read_csv(file, sep=";", on_bad_lines='skip', low_memory=True)
            if df_temp.shape[1] <= 1:
                df_temp = pd.read_csv(file, sep=",", on_bad_lines='skip', low_memory=True)
            df_list.append(df_temp)
        except Exception as e:
            st.warning(f"⚠️ Gagal membaca file {file}: {e}")

    if df_list:
        df_combined = pd.concat(df_list, ignore_index=True)

        # Standarisasi nama kolom Samsat
        if 'samsat_asal_nama' in df_combined.columns and 'nama_samsat' not in df_combined.columns:
            df_combined = df_combined.rename(columns={'samsat_asal_nama': 'nama_samsat'})

        # Ekstraksi Gampong / Desa dari alamat pemilik
        if 'alamat_pemilik_terakhir' in df_combined.columns:
            df_combined['Desa_Kelurahan'] = df_combined['alamat_pemilik_terakhir'].apply(extract_gampong_desa)
        else:
            df_combined['Desa_Kelurahan'] = 'UNKNOWN'

        # Rapikan kolom Kecamatan (ambil dari alamat jika kolom alamat_kecamatan berisi '-')
        if 'alamat_kecamatan' in df_combined.columns:
            kec_clean = df_combined['alamat_kecamatan'].fillna('').astype(str).str.strip().str.upper()
            mask_kosong = kec_clean.isin(['', '-', "'-", 'NAN', 'NONE', 'TIDAK DIKETAHUI'])
            if 'alamat_pemilik_terakhir' in df_combined.columns:
                kec_ekstrak = df_combined['alamat_pemilik_terakhir'].apply(extract_kecamatan)
                df_combined['Kecamatan_Fix'] = kec_clean.where(~mask_kosong, kec_ekstrak)
            else:
                df_combined['Kecamatan_Fix'] = kec_clean.replace({'': 'TIDAK DIKETAHUI', '-': 'TIDAK DIKETAHUI', "'-": 'TIDAK DIKETAHUI'})
        elif 'alamat_pemilik_terakhir' in df_combined.columns:
            df_combined['Kecamatan_Fix'] = df_combined['alamat_pemilik_terakhir'].apply(extract_kecamatan)
        else:
            df_combined['Kecamatan_Fix'] = 'TIDAK DIKETAHUI'

        # Rapikan No. Polisi
        if 'no_polisi' in df_combined.columns:
            df_combined['no_polisi'] = df_combined['no_polisi'].fillna('').astype(str).str.strip().str.upper()

        # Konversi nominal_potensi (satuan ribuan di CSV dikalikan 1.000 menjadi Rupiah penuh)
        if 'nominal_potensi' in df_combined.columns:
            nom_raw = pd.to_numeric(df_combined['nominal_potensi'], errors='coerce').fillna(0)
            # Jika nilai rata-rata < 10.000, berarti satuan dalam ribuan (misal 43.0 = Rp 43.000)
            df_combined['nominal_rupiah'] = nom_raw * 1000 if nom_raw.median() < 10000 else nom_raw
        else:
            df_combined['nominal_rupiah'] = 0.0

        return df_combined
    return pd.DataFrame()

df = load_and_combine_data()

# ---------------------------------------------------
# 3. HEADER DASHBOARD
# ---------------------------------------------------
col_logo, col_title = st.columns([1, 8])
with col_logo:
    st.markdown("<h1>📍</h1>", unsafe_allow_html=True)
with col_title:
    st.title("Dashboard Target Operasi, Potensi & Kutipan per Gampong")
    st.markdown("Filter berdasarkan **Kantor Samsat**, **Kecamatan**, **Desa/Gampong**, dan **Nomor Polisi (Nopol)**.")

st.markdown("---")

# ---------------------------------------------------
# 4. PANEL FILTER SIDEBAR (SAMSAT, KECAMATAN, DESA, NOPOL)
# ---------------------------------------------------
if df.empty:
    st.error("⚠️ Data CSV tidak ditemukan atau gagal dibaca. Pastikan file CSV berada di folder yang sama dengan app.py.")
else:
    st.sidebar.header("🔍 Filter Wilayah & Nopol")

    hanya_gampong_valid = st.sidebar.checkbox("Sembunyikan Alamat Tanpa Gampong (UNKNOWN)", value=True)

    df_step = df.copy()
    if hanya_gampong_valid:
        df_step = df_step[df_step['Desa_Kelurahan'] != 'UNKNOWN']

    # 1. Filter Kantor Samsat
    if 'nama_samsat' in df_step.columns:
        val_samsat = ["Semua Samsat"] + sorted([str(x) for x in df_step['nama_samsat'].dropna().unique()])
        selected_samsat = st.sidebar.selectbox("1. Kantor Samsat:", val_samsat)
        if selected_samsat != "Semua Samsat":
            df_step = df_step[df_step['nama_samsat'] == selected_samsat]
    else:
        selected_samsat = "Semua Samsat"

    # 2. Filter Lokasi Kecamatan
    val_kec = ["Semua Kecamatan"] + sorted([str(x) for x in df_step['Kecamatan_Fix'].dropna().unique()])
    selected_kec = st.sidebar.selectbox("2. Lokasi Kecamatan:", val_kec)
    if selected_kec != "Semua Kecamatan":
        df_step = df_step[df_step['Kecamatan_Fix'] == selected_kec]

    # 3. Filter Lokasi Desa / Gampong
    val_desa = ["Semua Desa / Gampong"] + sorted([str(x) for x in df_step['Desa_Kelurahan'].dropna().unique()])
    selected_desa = st.sidebar.selectbox("3. Lokasi Desa / Gampong:", val_desa)
    if selected_desa != "Semua Desa / Gampong":
        df_step = df_step[df_step['Desa_Kelurahan'] == selected_desa]

    # 4. Filter Daftar Nomor Polisi (Nopol)
    st.sidebar.markdown("---")
    st.sidebar.subheader("🚘 Filter Nomor Polisi (Nopol)")
    if 'no_polisi' in df_step.columns:
        daftar_nopol_tersedia = sorted([x for x in df_step['no_polisi'].unique() if x != ''])
        selected_nopol = st.sidebar.multiselect(
            "Pilih Satu / Beberapa Nopol:",
            options=daftar_nopol_tersedia,
            placeholder="Pilih dari daftar Nopol..."
        )
        cari_nopol_teks = st.sidebar.text_input("Atau Ketik Sebagian Nopol (Contoh: BL 4119):")

        if selected_nopol:
            df_step = df_step[df_step['no_polisi'].isin(selected_nopol)]
        if cari_nopol_teks:
            df_step = df_step[df_step['no_polisi'].str.contains(cari_nopol_teks.upper().strip(), case=False, na=False)]
    else:
        selected_nopol = []

    df_filtered = df_step.copy()

    # ---------------------------------------------------
    # 5. KALKULASI POTENSI & POTENSI SUDAH TERKUTIP
    # ---------------------------------------------------
    total_kendaraan = len(df_filtered)
    total_potensi_data = df_filtered['nominal_rupiah'].sum()

    if 'status_bayar' in df_filtered.columns:
        s_bayar = df_filtered['status_bayar'].astype(str).str.strip().str.upper()
        cond_blm_lunas = s_bayar.str.contains('BELUM LUNAS|BELUM BAYAR|BLM BAYAR', na=False)
        cond_lunas = s_bayar.str.contains('LUNAS|SUDAH BAYAR|SDH BAYAR', na=False) & ~cond_blm_lunas

        df_lunas = df_filtered[cond_lunas]
        df_blm_lunas = df_filtered[cond_blm_lunas]

        unit_terkutip = len(df_lunas)
        unit_belum_terkutip = len(df_blm_lunas)

        potensi_terkutip = df_lunas['nominal_rupiah'].sum()
        potensi_belum_terkutip = df_blm_lunas['nominal_rupiah'].sum()
    else:
        unit_terkutip = unit_belum_terkutip = 0
        potensi_terkutip = potensi_belum_terkutip = 0.0

    persen_terkutip = (potensi_terkutip / total_potensi_data * 100) if total_potensi_data > 0 else 0.0
    persen_sisa = (potensi_belum_terkutip / total_potensi_data * 100) if total_potensi_data > 0 else 0.0

    label_judul = selected_desa if selected_desa != "Semua Desa / Gampong" else (
        selected_kec if selected_kec != "Semua Kecamatan" else selected_samsat
    )

    # ---------------------------------------------------
    # 6. MATRIKS POTENSI MANUAL & POTENSI SUDAH TERKUTIP
    # ---------------------------------------------------
    st.subheader(f"💰 Matriks Potensi & Realisasi Terkutip — {label_judul}")

    # Input Manual Target Potensi (Opsional untuk pembandingan target lapangan)
    with st.expander("⚙️ Pengaturan Input Target Potensi Manual (Klik untuk mengisi/ubah target manual)", expanded=True):
        col_in1, col_in2 = st.columns([2, 3])
        with col_in1:
            target_manual = st.number_input(
                "Input Target Potensi Manual (Rp):",
                min_value=0.0,
                value=float(total_potensi_data),
                step=100000.0,
                format="%.0f",
                help="Secara otomatis terisi sesuai total potensi data terfilter. Ubah angka ini jika Anda memiliki target manual tersendiri."
            )
        with col_in2:
            persen_capaian_manual = (potensi_terkutip / target_manual * 100) if target_manual > 0 else 0.0
            selisih_target_manual = target_manual - potensi_terkutip
            st.info(
                f"📌 **Evaluasi Target Manual:** Dari target manual sebesar **Rp {target_manual:,.0f}**, "
                f"potensi yang sudah terkutip mencapai **Rp {potensi_terkutip:,.0f}** (**{persen_capaian_manual:.2f}%**). "
                f"Sisa target yang perlu dikejar: **Rp {max(selisih_target_manual, 0):,.0f}**."
            )

    # Kartu Metrik Utama (4 Kolom)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric(
        "Total Potensi (Data)",
        f"Rp {total_potensi_data:,.0f}",
        f"{total_kendaraan:,} Unit"
    )
    m2.metric(
        "Potensi Sudah Terkutip (Lunas)",
        f"Rp {potensi_terkutip:,.0f}",
        f"{persen_terkutip:.2f}% ({unit_terkutip:,} Unit)"
    )
    m3.metric(
        "Sisa Potensi Belum Terkutip",
        f"Rp {potensi_belum_terkutip:,.0f}",
        f"{persen_sisa:.2f}% ({unit_belum_terkutip:,} Unit)",
        delta_color="inverse"
    )
    m4.metric(
        "Capaian vs Target Manual",
        f"{persen_capaian_manual:.2f}%",
        f"Target: Rp {target_manual:,.0f}"
    )

    # Tabel Ringkasan Matriks Potensi & Kutipan per Wilayah (Gampong / Kecamatan)
    if not df_filtered.empty:
        df_filtered['Potensi_Terkutip_Rp'] = df_filtered['nominal_rupiah'].where(cond_lunas, 0.0) if 'status_bayar' in df_filtered.columns else 0.0
        df_filtered['Potensi_Belum_Terkutip_Rp'] = df_filtered['nominal_rupiah'].where(cond_blm_lunas, 0.0) if 'status_bayar' in df_filtered.columns else 0.0
        df_filtered['Unit_Lunas'] = cond_lunas.astype(int) if 'status_bayar' in df_filtered.columns else 0

        group_cols = ['Kecamatan_Fix', 'Desa_Kelurahan']
        agg_desa = (
            df_filtered.groupby(group_cols)
            .agg(
                Total_Unit=('no_polisi', 'count'),
                Unit_Terkutip=('Unit_Lunas', 'sum'),
                Total_Potensi=('nominal_rupiah', 'sum'),
                Potensi_Terkutip=('Potensi_Terkutip_Rp', 'sum'),
                Sisa_Belum_Terkutip=('Potensi_Belum_Terkutip_Rp', 'sum'),
                Daftar_Nopol=('no_polisi', lambda x: ', '.join(sorted(x.dropna().astype(str).unique())))
            )
            .reset_index()
            .sort_values(by='Sisa_Belum_Terkutip', ascending=False)
        )
        agg_desa['Persen_Terkutip'] = (
            (agg_desa['Potensi_Terkutip'] / agg_desa['Total_Potensi'] * 100)
            .fillna(0.0)
        )
        agg_desa.rename(columns={'Kecamatan_Fix': 'Kecamatan'}, inplace=True)

        st.markdown("##### 📊 Tabel Matriks Potensi & Realisasi Terkutip per Gampong / Desa")
        st.dataframe(
            agg_desa[[
                'Kecamatan', 'Desa_Kelurahan', 'Total_Unit', 'Unit_Terkutip',
                'Total_Potensi', 'Potensi_Terkutip', 'Sisa_Belum_Terkutip', 'Persen_Terkutip'
            ]].style.format({
                "Total_Potensi": "Rp {:,.0f}",
                "Potensi_Terkutip": "Rp {:,.0f}",
                "Sisa_Belum_Terkutip": "Rp {:,.0f}",
                "Persen_Terkutip": "{:.1f}%"
            }),
            use_container_width=True,
            hide_index=True
        )

        st.markdown("---")

        # ---------------------------------------------------
        # 7. VISUALISASI GRAFIK POTENSI VS TERKUTIP
        # ---------------------------------------------------
        st.subheader("📈 Grafik Perbandingan Potensi Terkutip vs Sisa Tunggakan (Top 10 Gampong)")
        top10 = agg_desa.head(10)
        df_melt = top10.melt(
            id_vars=['Desa_Kelurahan'],
            value_vars=['Potensi_Terkutip', 'Sisa_Belum_Terkutip'],
            var_name='Kategori',
            value_name='Nominal_Rp'
        )
        fig_bar = px.bar(
            df_melt,
            x='Nominal_Rp',
            y='Desa_Kelurahan',
            color='Kategori',
            orientation='h',
            barmode='stack',
            color_discrete_map={
                'Potensi_Terkutip': '#2E8B57',
                'Sisa_Belum_Terkutip': '#D9534F'
            },
            labels={'Nominal_Rp': 'Nominal (Rp)', 'Desa_Kelurahan': 'Gampong / Desa'}
        )
        fig_bar.update_layout(yaxis={'categoryorder': 'total ascending'})
        st.plotly_chart(fig_bar, use_container_width=True)

        st.markdown("---")

        # ---------------------------------------------------
        # 8. TABEL DETAIL KENDARAAN BERDASARKAN NOPOL
        # ---------------------------------------------------
        st.subheader("🚘 Daftar Detail Kendaraan Berdasarkan Nopol")

        kolom_tampilan = [c for c in [
            'no_polisi', 'nama_pemilik_terakhir', 'alamat_pemilik_terakhir',
            'Desa_Kelurahan', 'Kecamatan_Fix', 'nama_samsat',
            'kode_jenis_kendaraan_deskripsi', 'tgl_mati_yad', 'nomor_hp',
            'nominal_rupiah', 'status_bayar'
        ] if c in df_filtered.columns]

        df_nopol_view = df_filtered[kolom_tampilan].rename(columns={
            'Kecamatan_Fix': 'Kecamatan',
            'nominal_rupiah': 'Nominal_Potensi_Rp'
        })
        if 'no_polisi' in df_nopol_view.columns:
            df_nopol_view = df_nopol_view.sort_values(by='no_polisi')

        st.dataframe(
            df_nopol_view.style.format({"Nominal_Potensi_Rp": "Rp {:,.0f}"}),
            use_container_width=True,
            hide_index=True
        )

        # ---------------------------------------------------
        # 9. DOWNLOAD FILE EXCEL (.XLSX) & CSV (.CSV)
        # ---------------------------------------------------
        st.markdown("---")
        st.markdown("### 📥 Cetak / Download Laporan Excel per Nopol & Matriks Potensi")
        dl1, dl2 = st.columns(2)
        nama_file_bersih = label_judul.replace(' ', '_').replace('/', '_')

        with dl1:
            try:
                buffer = io.BytesIO()
                with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                    # Sheet 1: Daftar Detail per Nopol
                    df_nopol_view.to_excel(writer, index=False, sheet_name='Daftar_Per_Nopol')
                    # Sheet 2: Matriks Potensi & Realisasi Terkutip per Gampong
                    agg_desa.to_excel(writer, index=False, sheet_name='Matriks_Potensi_Gampong')
                    # Sheet 3: Ringkasan Target Manual vs Realisasi
                    df_ringkasan_manual = pd.DataFrame([{
                        'Wilayah_Filter': label_judul,
                        'Target_Potensi_Manual_Rp': target_manual,
                        'Total_Potensi_Data_Rp': total_potensi_data,
                        'Potensi_Sudah_Terkutip_Rp': potensi_terkutip,
                        'Sisa_Belum_Terkutip_Rp': potensi_belum_terkutip,
                        'Persentase_Terkutip_Dari_Data': round(persen_terkutip, 2),
                        'Persentase_Capaian_Target_Manual': round(persen_capaian_manual, 2)
                    }])
                    df_ringkasan_manual.to_excel(writer, index=False, sheet_name='Ringkasan_Target_Manual')

                st.download_button(
                    label="📊 Download Excel Lengkap (.xlsx)",
                    data=buffer.getvalue(),
                    file_name=f"Potensi_dan_Nopol_{nama_file_bersih}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
            except Exception as e:
                st.warning(f"Pustaka 'openpyxl' diperlukan untuk ekspor Excel. Detail: {e}")

        with dl2:
            csv_data = df_nopol_view.to_csv(index=False).encode('utf-8')
            st.download_button(
                label="📄 Download CSV Daftar Nopol (.csv)",
                data=csv_data,
                file_name=f"Data_Nopol_{nama_file_bersih}.csv",
                mime="text/csv"
            )
    else:
        st.warning("Tidak ada data kendaraan/Nopol yang sesuai dengan kombinasi filter yang dipilih.")

# ---------------------------------------------------
# 10. COPYRIGHT FOOTER
# ---------------------------------------------------
st.markdown("---")
st.markdown(
    "<p style='text-align: center; color: gray;'>© 2026 JRLXFikri - Cabang Lhokseumawe. All rights reserved.</p>",
    unsafe_allow_html=True
)
