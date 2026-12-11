import argparse
import os
import re

import numpy as np
import pandas as pd

import config as cfg
from db import init_db

NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]

def muat_pageviews(conn) -> pd.DataFrame:
    df = pd.read_sql_query("SELECT tanggal, judul, views, rank FROM pageviews_top", conn)
    if df.empty:
        raise SystemExit("Tabel pageviews_top kosong. Jalankan collect_pageviews.py dahulu.")
    df["tanggal"] = pd.to_datetime(df["tanggal"])
    return df


def bersihkan(df: pd.DataFrame) -> pd.DataFrame:
    """Buang halaman non-konten (Halaman Utama, Istimewa:, Wikipedia:, dst.)."""
    low = df["judul"].str.lower()
    buang = np.zeros(len(df), dtype=bool)
    for awalan in cfg.AWALAN_NON_KONTEN:
        buang |= low.str.startswith(awalan).to_numpy()
    out = df.loc[~buang].copy()
    out["judul_bersih"] = out["judul"].str.replace("_", " ", regex=False)
    return out


def _kompilasi_kategori():
    pola = []
    for kat, kata in cfg.KATEGORI_KATA_KUNCI.items():
        alt = "|".join(re.escape(k.strip().lower()) for k in kata)
        pola.append((kat, re.compile(r"(?<![a-z0-9])(?:" + alt + r")(?![a-z0-9])")))
    return pola


def beri_kategori(judul_bersih: pd.Series) -> pd.Series:
    """Kategori berbasis aturan kata kunci; kecocokan pertama menang."""
    pola = _kompilasi_kategori()
    cache = {}

    def f(j):
        if j in cache:
            return cache[j]
        jl = j.lower()
        hasil = cfg.KATEGORI_DEFAULT
        for kat, rx in pola:
            if rx.search(jl):
                hasil = kat
                break
        cache[j] = hasil
        return hasil

    return judul_bersih.map(f)

def deteksi_lonjakan(df: pd.DataFrame) -> pd.DataFrame:
    """z-score bergulir per artikel.

    z = (views - rata2_jendela) / simpangan_baku_jendela, dengan jendela = WINDOW_HARI hari
    SEBELUM hari yang dinilai (shift 1), agar lonjakan tidak 'mengotori' pembandingnya.
    Hari ketika artikel tidak masuk 1000 teratas diisi dengan views terendah hari itu
    (batas atas wajar), supaya artikel yang baru masuk daftar tidak otomatis dianggap lonjakan.
    """
    pv = df.pivot_table(index="tanggal", columns="judul", values="views", aggfunc="max")
    pv = pv.reindex(pd.date_range(pv.index.min(), pv.index.max(), freq="D"))
    nyata = pv.notna()

    min_harian = df.groupby("tanggal")["views"].min().reindex(pv.index)
    arr = pv.to_numpy(dtype=float)
    isi = np.broadcast_to(min_harian.to_numpy(dtype=float)[:, None], arr.shape)
    arr = np.where(np.isnan(arr), isi, arr)
    pv = pd.DataFrame(arr, index=pv.index, columns=pv.columns)

    w = cfg.WINDOW_HARI
    rata = pv.rolling(w, min_periods=max(3, w - 2)).mean().shift(1)
    sd = pv.rolling(w, min_periods=max(3, w - 2)).std().shift(1)
    sd_eff = np.maximum(sd, 0.1 * rata)
    z = (pv - rata) / sd_eff
    rasio = pv / rata

    hasil = pd.DataFrame({
        "views": pv.stack(),
        "rata2_7hari": rata.stack(),
        "sd_7hari": sd_eff.stack(),
        "z": z.stack(),
        "rasio": rasio.stack(),
        "tampil_nyata": nyata.stack(),
    }).reset_index()
    hasil.columns = ["tanggal", "judul", "views", "rata2_7hari", "sd_7hari", "z", "rasio", "tampil_nyata"]
    hasil = hasil[
        hasil["tampil_nyata"]
        & (hasil["z"] >= cfg.Z_AMBANG)
        & (hasil["rasio"] >= cfg.RASIO_AMBANG)
        & (hasil["views"] >= cfg.VIEWS_MINIMAL)
    ].drop(columns="tampil_nyata")
    hasil["judul_bersih"] = hasil["judul"].str.replace("_", " ", regex=False)
    hasil["kategori"] = beri_kategori(hasil["judul_bersih"])
    return hasil.sort_values(["tanggal", "z"], ascending=[True, False]).reset_index(drop=True)


def ringkasan_topik(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(["judul", "judul_bersih", "kategori"], as_index=False).agg(
        total_views=("views", "sum"),
        hari_di_top=("tanggal", "nunique"),
        rata2_rank=("rank", "mean"),
        puncak_views=("views", "max"),
    )
    g["rata2_rank"] = g["rata2_rank"].round(1)
    return g.sort_values("total_views", ascending=False).reset_index(drop=True)


def pola_mingguan(df: pd.DataFrame) -> pd.DataFrame:
    harian = df.groupby("tanggal", as_index=False)["views"].sum().rename(columns={"views": "total_views"})
    harian["no_hari"] = harian["tanggal"].dt.dayofweek
    harian["hari"] = harian["no_hari"].map(lambda i: NAMA_HARI[i])
    harian["jenis_hari"] = np.where(harian["no_hari"] >= 5, "Akhir pekan", "Hari kerja")
    out = harian.groupby(["no_hari", "hari", "jenis_hari"], as_index=False)["total_views"].mean()
    out["total_views"] = out["total_views"].round(0)
    return out.rename(columns={"total_views": "rata2_total_views"}).sort_values("no_hari").reset_index(drop=True)


def kategori_harian(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(["tanggal", "kategori"], as_index=False)["views"].sum()
    return g.rename(columns={"views": "total_views"})


def analisis_suntingan(conn, df_pv: pd.DataFrame):
    """Analisis aliran suntingan (jika collector streaming sudah dijalankan)."""
    rc = pd.read_sql_query("SELECT * FROM recent_changes", conn)
    if rc.empty:
        return None, None, None
    rc["waktu"] = pd.to_datetime(rc["waktu"], utc=True, format="ISO8601")
    rc["waktu_wita"] = rc["waktu"].dt.tz_convert("Asia/Makassar")
    rc["jam"] = rc["waktu_wita"].dt.floor("h").dt.tz_localize(None)

    per_jam = rc.groupby("jam", as_index=False).agg(
        total_suntingan=("event_id", "count"),
        oleh_bot=("is_bot", "sum"),
        pengguna_unik=("pengguna", "nunique"),
    )
    per_jam["persen_bot"] = (per_jam["oleh_bot"] / per_jam["total_suntingan"] * 100).round(1)

    art = rc[(rc["namespace"] == 0) & (rc["is_bot"] == 0) & (rc["tipe"].isin(["edit", "new"]))].copy()
    topik = art.groupby("judul", as_index=False).agg(
        jumlah_suntingan=("event_id", "count"),
        penyunting_unik=("pengguna", "nunique"),
    )
    sel = (art["ukuran_baru"].fillna(0) - art["ukuran_lama"].fillna(0)).groupby(art["judul"]).sum()
    topik["perubahan_bersih_byte"] = topik["judul"].map(sel).fillna(0).astype(int)
    topik = topik.sort_values("jumlah_suntingan", ascending=False).head(50).reset_index(drop=True)

    akhir = df_pv["tanggal"].max()
    pv7 = df_pv[df_pv["tanggal"] > akhir - pd.Timedelta(days=7)]
    pv7 = pv7.assign(judul_kunci=pv7["judul"].str.replace("_", " ", regex=False))
    rata_baca = pv7.groupby("judul_kunci")["views"].mean().round(0)
    topik["rata2_views_harian_7hari"] = topik["judul"].map(rata_baca)
    irisan = topik.dropna(subset=["rata2_views_harian_7hari"]).reset_index(drop=True)
    return per_jam, topik, irisan

def simpan(conn, nama: str, tabel: pd.DataFrame):
    t = tabel.copy()
    for c in t.columns:
        if str(t[c].dtype).startswith("datetime"):
            t[c] = t[c].dt.strftime("%Y-%m-%d %H:%M:%S")
    t.to_sql(nama, conn, if_exists="replace", index=False)
    os.makedirs(cfg.OUTPUT_DIR, exist_ok=True)
    t.to_csv(os.path.join(cfg.OUTPUT_DIR, f"{nama}.csv"), index=False, encoding="utf-8-sig")


def buat_grafik(ring, lonj, pola, kat_h):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    os.makedirs(cfg.OUTPUT_DIR, exist_ok=True)
    warna = "#2a6f97"
    plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "font.size": 10})

    top = ring.head(15).iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, 6))
    ax.barh(top["judul_bersih"], top["total_views"] / 1e6, color=warna)
    ax.set_xlabel("Total views (juta)")
    ax.set_title("15 artikel paling banyak dibaca (Wikipedia Indonesia)")
    fig.tight_layout()
    fig.savefig(os.path.join(cfg.OUTPUT_DIR, "grafik_topik_teratas.png"), dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4))
    cols = [("#e07a5f" if j == "Akhir pekan" else warna) for j in pola["jenis_hari"]]
    ax.bar(pola["hari"], pola["rata2_total_views"] / 1e6, color=cols)
    ax.set_ylabel("Rata-rata total views top-1000 (juta)")
    ax.set_title("Pola membaca per hari dalam seminggu")
    fig.tight_layout()
    fig.savefig(os.path.join(cfg.OUTPUT_DIR, "grafik_pola_mingguan.png"), dpi=150)
    plt.close(fig)

    pv = kat_h.pivot_table(index="tanggal", columns="kategori", values="total_views", aggfunc="sum").fillna(0)
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.stackplot(pv.index, (pv.T / 1e6).values, labels=pv.columns)
    ax.legend(loc="upper left", fontsize=8, ncol=2, frameon=False)
    ax.set_ylabel("Views (juta)")
    ax.set_title("Komposisi perhatian publik per kategori")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(os.path.join(cfg.OUTPUT_DIR, "grafik_kategori_harian.png"), dpi=150)
    plt.close(fig)

    if not lonj.empty:
        t = lonj.sort_values("z", ascending=False).head(12).iloc[::-1]
        label = t["judul_bersih"] + " (" + t["tanggal"].dt.strftime("%d %b") + ")"
        fig, ax = plt.subplots(figsize=(9, 5))
        ax.barh(label, t["z"], color="#e07a5f")
        ax.set_xlabel("z-score lonjakan")
        ax.set_title("Lonjakan perhatian terkuat")
        fig.tight_layout()
        fig.savefig(os.path.join(cfg.OUTPUT_DIR, "grafik_lonjakan.png"), dpi=150)
        plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=None, help="path database SQLite (default: config.DB_PATH)")
    ap.add_argument("--tanpa-grafik", action="store_true")
    args = ap.parse_args()

    conn = init_db(args.db)
    df = bersihkan(muat_pageviews(conn))
    df["kategori"] = beri_kategori(df["judul_bersih"])
    print(f"Data bersih: {len(df):,} baris | {df['judul'].nunique():,} artikel | "
          f"{df['tanggal'].min():%Y-%m-%d} s.d. {df['tanggal'].max():%Y-%m-%d}")

    ring = ringkasan_topik(df)
    lonj = deteksi_lonjakan(df)
    pola = pola_mingguan(df)
    kat_h = kategori_harian(df)

    simpan(conn, "hasil_ringkasan_topik", ring)
    simpan(conn, "hasil_lonjakan", lonj)
    simpan(conn, "hasil_pola_mingguan", pola)
    simpan(conn, "hasil_kategori_harian", kat_h)

    per_jam, topik_edit, irisan = analisis_suntingan(conn, df)
    if per_jam is not None:
        simpan(conn, "hasil_suntingan_per_jam", per_jam)
        simpan(conn, "hasil_topik_disunting", topik_edit)
        simpan(conn, "hasil_irisan_sunting_baca", irisan)
    conn.commit()

    print("\n== 10 artikel terpopuler ==")
    print(ring[["judul_bersih", "kategori", "total_views", "hari_di_top"]].head(10).to_string(index=False))
    print(f"\n== Lonjakan terdeteksi: {len(lonj)} kejadian; 10 terkuat ==")
    if not lonj.empty:
        kuat = lonj.sort_values("z", ascending=False).head(10).copy()
        kuat["tanggal"] = kuat["tanggal"].dt.strftime("%Y-%m-%d")
        kolom_num = ["views", "rata2_7hari", "z"]
        kuat[kolom_num] = kuat[kolom_num].round(1)
        print(kuat[["tanggal", "judul_bersih", "views", "rata2_7hari", "z", "kategori"]].to_string(index=False))
    print("\n== Pola mingguan ==")
    print(pola[["hari", "rata2_total_views"]].to_string(index=False))
    if per_jam is not None:
        print(f"\n== Suntingan real-time: {int(per_jam['total_suntingan'].sum())} kejadian, "
              f"{len(irisan)} artikel yang disunting juga ada di daftar baca ==")

    if not args.tanpa_grafik:
        buat_grafik(ring, lonj, pola, kat_h)
        print(f"\nGrafik & CSV disimpan di: {cfg.OUTPUT_DIR}")
    conn.close()


if __name__ == "__main__":
    main()
