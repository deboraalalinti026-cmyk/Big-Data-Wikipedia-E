import os
import sqlite3

import pandas as pd
import plotly.express as px
import streamlit as st

import config as cfg

st.set_page_config(page_title="Tren Perhatian Publik - Wikipedia ID", layout="wide")

DB = os.environ.get("WIKI_DB", cfg.DB_PATH)


@st.cache_data(ttl=60)
def muat(sql: str, db: str = DB) -> pd.DataFrame:
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
        return pd.read_sql_query(sql, c)


def ada_tabel(nama: str) -> bool:
    return not muat(f"SELECT name FROM sqlite_master WHERE type='table' AND name='{nama}'").empty


st.title("Tren dan Lonjakan Perhatian Publik Indonesia")
st.caption("Sumber: Wikimedia Pageviews API (batch) dan EventStreams (streaming) · Penyimpanan: SQLite")

if not os.path.exists(DB) or not ada_tabel("hasil_ringkasan_topik"):
    st.error("Database/tabel hasil belum ada. Jalankan: collect_pageviews.py lalu analyze.py")
    st.stop()

pv = muat("SELECT tanggal, judul, views, rank FROM pageviews_top")
pv["tanggal"] = pd.to_datetime(pv["tanggal"])
pv["judul_bersih"] = pv["judul"].str.replace("_", " ", regex=False)
ring = muat("SELECT * FROM hasil_ringkasan_topik")
lonj = muat("SELECT * FROM hasil_lonjakan")
lonj["tanggal"] = pd.to_datetime(lonj["tanggal"])
pola = muat("SELECT * FROM hasil_pola_mingguan")
kat = muat("SELECT * FROM hasil_kategori_harian")
kat["tanggal"] = pd.to_datetime(kat["tanggal"])

tmin, tmax = pv["tanggal"].min().date(), pv["tanggal"].max().date()
rentang = st.sidebar.date_input("Rentang tanggal", (tmin, tmax), min_value=tmin, max_value=tmax)
if isinstance(rentang, tuple) and len(rentang) == 2:
    a, b = pd.Timestamp(rentang[0]), pd.Timestamp(rentang[1])
else:
    a, b = pd.Timestamp(tmin), pd.Timestamp(tmax)
kategori_pilihan = st.sidebar.multiselect("Kategori", sorted(ring["kategori"].unique()))

pv_f = pv[(pv["tanggal"] >= a) & (pv["tanggal"] <= b)]
lonj_f = lonj[(lonj["tanggal"] >= a) & (lonj["tanggal"] <= b)]
kat_f = kat[(kat["tanggal"] >= a) & (kat["tanggal"] <= b)]
if kategori_pilihan:
    lonj_f = lonj_f[lonj_f["kategori"].isin(kategori_pilihan)]
    kat_f = kat_f[kat_f["kategori"].isin(kategori_pilihan)]

m1, m2, m3, m4 = st.columns(4)
m1.metric("Hari data", pv_f["tanggal"].nunique())
m2.metric("Artikel unik", f"{pv_f['judul'].nunique():,}")
m3.metric("Total views top-1000", f"{pv_f['views'].sum()/1e6:,.1f} jt")
m4.metric("Lonjakan terdeteksi", len(lonj_f))

t1, t2, t3, t4, t5 = st.tabs(
    ["Topik terpopuler", "Tren artikel", "Lonjakan", "Kategori & pola mingguan", "Suntingan real-time"]
)

with t1:
    n = st.slider("Jumlah artikel", 5, 50, 20)
    agg = (pv_f.groupby("judul_bersih", as_index=False)["views"].sum()
           .sort_values("views", ascending=False).head(n).iloc[::-1])
    fig = px.bar(agg, x="views", y="judul_bersih", orientation="h", labels={"views": "Total views", "judul_bersih": ""})
    fig.update_layout(height=max(400, 22 * n))
    st.plotly_chart(fig, width='stretch')

with t2:
    default = ring["judul_bersih"].head(3).tolist()
    pilih = st.multiselect("Pilih artikel", sorted(pv["judul_bersih"].unique()), default=default)
    if pilih:
        d = pv_f[pv_f["judul_bersih"].isin(pilih)]
        fig = px.line(d, x="tanggal", y="views", color="judul_bersih", markers=True,
                      labels={"views": "Views harian", "tanggal": "", "judul_bersih": "Artikel"})
        st.plotly_chart(fig, width='stretch')
        st.caption("Hari tanpa titik = artikel tidak masuk 1000 teratas pada hari itu.")

with t3:
    st.write("Lonjakan = z-score ≥ ambang, views ≥ %d, dan ≥ %.1f× rata-rata %d hari sebelumnya."
             % (cfg.VIEWS_MINIMAL, cfg.RASIO_AMBANG, cfg.WINDOW_HARI))
    if lonj_f.empty:
        st.info("Tidak ada lonjakan pada filter ini.")
    else:
        tampil = lonj_f.sort_values("z", ascending=False)[
            ["tanggal", "judul_bersih", "kategori", "views", "rata2_7hari", "rasio", "z"]].copy()
        tampil["tanggal"] = tampil["tanggal"].dt.date
        st.dataframe(tampil.round(1), width='stretch', hide_index=True)
        per_hari = lonj_f.groupby("tanggal").size().reset_index(name="jumlah_lonjakan")
        st.plotly_chart(px.bar(per_hari, x="tanggal", y="jumlah_lonjakan", labels={"tanggal": ""}),
                        width='stretch')

with t4:
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Komposisi per kategori")
        st.plotly_chart(px.area(kat_f, x="tanggal", y="total_views", color="kategori", labels={"tanggal": ""}),
                        width='stretch')
    with c2:
        st.subheader("Rata-rata per hari dalam seminggu")
        st.plotly_chart(px.bar(pola, x="hari", y="rata2_total_views", color="jenis_hari",
                               category_orders={"hari": ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]},
                               labels={"rata2_total_views": "Rata-rata total views"}),
                        width='stretch')
    tot = kat_f.groupby("kategori", as_index=False)["total_views"].sum()
    st.plotly_chart(px.pie(tot, names="kategori", values="total_views", hole=0.45), width='stretch')

with t5:
    if not ada_tabel("hasil_suntingan_per_jam"):
        st.info("Belum ada data streaming. Jalankan collect_eventstream.py lalu analyze.py.")
    else:
        pj = muat("SELECT * FROM hasil_suntingan_per_jam")
        te = muat("SELECT * FROM hasil_topik_disunting")
        ir = muat("SELECT * FROM hasil_irisan_sunting_baca")
        st.subheader("Suntingan per jam (WITA)")
        st.plotly_chart(px.bar(pj, x="jam", y=["total_suntingan", "oleh_bot"], barmode="group",
                               labels={"value": "Jumlah", "jam": ""}), width='stretch')
        c1, c2 = st.columns(2)
        c1.subheader("Artikel paling banyak disunting (non-bot)")
        c1.dataframe(te.head(20), width='stretch', hide_index=True)
        c2.subheader("Disunting DAN banyak dibaca")
        c2.dataframe(ir.head(20), width='stretch', hide_index=True)