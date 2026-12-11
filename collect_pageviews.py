import argparse
import json
import time
from datetime import date, datetime, timedelta, timezone

import requests

from config import PAGEVIEWS_TOP_URL, USER_AGENT
from db import init_db

JEDA_HARI = 2


def ambil_satu_hari(sesi: requests.Session, d: date, percobaan: int = 4):
    """Ambil JSON top artikel untuk satu tanggal. Mengembalikan dict atau None."""
    url = PAGEVIEWS_TOP_URL.format(y=d.year, m=d.month, d=d.day)
    for i in range(percobaan):
        try:
            r = sesi.get(url, timeout=30)
        except requests.RequestException as e:
            print(f"  [{d}] galat jaringan ({e}); coba lagi...")
            time.sleep(2 ** i)
            continue
        if r.status_code == 200:
            return r.json()
        if r.status_code == 404:
            print(f"  [{d}] belum tersedia (404)")
            return None
        if r.status_code in (429, 500, 502, 503, 504):
            tunggu = int(r.headers.get("Retry-After", 2 ** (i + 1)))
            print(f"  [{d}] status {r.status_code}; tunggu {tunggu} dtk")
            time.sleep(tunggu)
            continue
        print(f"  [{d}] status tak terduga {r.status_code}: {r.text[:120]}")
        return None
    return None


def simpan(conn, d: date, data: dict) -> int:
    tgl = d.isoformat()
    sekarang = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.execute(
        "INSERT OR REPLACE INTO pageviews_raw (tanggal, diambil_pada, json_mentah) VALUES (?,?,?)",
        (tgl, sekarang, json.dumps(data, ensure_ascii=False)),
    )
    artikel = data["items"][0]["articles"]
    baris = [(tgl, a["article"], int(a["views"]), int(a["rank"])) for a in artikel]
    conn.executemany(
        "INSERT OR REPLACE INTO pageviews_top (tanggal, judul, views, rank) VALUES (?,?,?,?)", baris
    )
    conn.commit()
    return len(baris)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hari", type=int, default=60, help="jumlah hari ke belakang (default 60)")
    ap.add_argument("--mulai", type=date.fromisoformat, help="tanggal mulai YYYY-MM-DD")
    ap.add_argument("--akhir", type=date.fromisoformat, help="tanggal akhir YYYY-MM-DD")
    ap.add_argument("--jeda-detik", type=float, default=0.3, help="jeda antar permintaan")
    ap.add_argument("--ulang", action="store_true", help="ambil ulang tanggal yang sudah ada")
    args = ap.parse_args()

    akhir = args.akhir or (datetime.now(timezone.utc).date() - timedelta(days=JEDA_HARI))
    mulai = args.mulai or (akhir - timedelta(days=args.hari - 1))
    if mulai > akhir:
        raise SystemExit("Tanggal mulai harus <= tanggal akhir.")

    conn = init_db()
    ada = {r[0] for r in conn.execute("SELECT tanggal FROM pageviews_raw")}

    sesi = requests.Session()
    sesi.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})

    total_hari = (akhir - mulai).days + 1
    print(f"Mengambil {total_hari} hari: {mulai} s.d. {akhir}")
    berhasil = dilewati = gagal = 0
    d = mulai
    while d <= akhir:
        if d.isoformat() in ada and not args.ulang:
            dilewati += 1
        else:
            data = ambil_satu_hari(sesi, d)
            if data and data.get("items"):
                n = simpan(conn, d, data)
                berhasil += 1
                print(f"  [{d}] {n} artikel tersimpan")
            else:
                gagal += 1
            time.sleep(args.jeda_detik)
        d += timedelta(days=1)

    total = conn.execute("SELECT COUNT(*) FROM pageviews_top").fetchone()[0]
    print(f"Selesai. berhasil={berhasil} dilewati={dilewati} gagal={gagal} | total baris pageviews_top={total}")
    conn.close()


if __name__ == "__main__":
    main()
