import argparse
import json
import time
from datetime import datetime, timezone

import requests

from config import EVENTSTREAM_URL, EVENTSTREAM_WIKI, USER_AGENT
from db import init_db

BATCH_UKURAN = 20
BATCH_DETIK = 10


def ke_baris(e: dict):
    """Ubah satu kejadian recentchange menjadi tuple untuk tabel recent_changes."""
    meta = e.get("meta", {})
    event_id = meta.get("id")
    if not event_id:
        return None
    if "timestamp" in e:
        waktu = datetime.fromtimestamp(e["timestamp"], tz=timezone.utc).isoformat(timespec="seconds")
    else:
        waktu = meta.get("dt", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    ukuran = e.get("length") or {}
    return (
        event_id,
        waktu,
        e.get("title", ""),
        e.get("type"),
        e.get("namespace"),
        e.get("user"),
        int(bool(e.get("bot"))),
        int(bool(e.get("minor"))),
        (e.get("comment") or "")[:500],
        ukuran.get("old"),
        ukuran.get("new"),
    )


def tulis(conn, buf):
    if not buf:
        return 0
    conn.executemany("INSERT OR IGNORE INTO recent_changes VALUES (?,?,?,?,?,?,?,?,?,?,?)", buf)
    conn.commit()
    n = len(buf)
    buf.clear()
    return n


def alirkan(conn, batas_waktu):
    """Satu sesi koneksi SSE. Mengembalikan jumlah kejadian idwiki yang disimpan."""
    headers = {"User-Agent": USER_AGENT, "Accept": "text/event-stream"}
    buf, tersimpan, terakhir_tulis = [], 0, time.time()
    with requests.get(EVENTSTREAM_URL, headers=headers, stream=True, timeout=(15, 60)) as r:
        r.raise_for_status()
        print("Terhubung ke EventStreams. Menunggu kejadian idwiki...")
        for baris in r.iter_lines(decode_unicode=True):
            if batas_waktu and time.time() >= batas_waktu:
                break
            if baris and baris.startswith("data:"):
                try:
                    e = json.loads(baris[5:].strip())
                except json.JSONDecodeError:
                    continue
                if e.get("wiki") == EVENTSTREAM_WIKI:
                    b = ke_baris(e)
                    if b:
                        buf.append(b)
            if len(buf) >= BATCH_UKURAN or (buf and time.time() - terakhir_tulis >= BATCH_DETIK):
                tersimpan += tulis(conn, buf)
                terakhir_tulis = time.time()
                print(f"  total tersimpan: {tersimpan}", end="\r", flush=True)
    tersimpan += tulis(conn, buf)
    return tersimpan


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--menit", type=float, default=0, help="durasi pengambilan (0 = tanpa batas)")
    args = ap.parse_args()

    batas = time.time() + args.menit * 60 if args.menit > 0 else None
    conn = init_db()
    total = 0
    try:
        while not (batas and time.time() >= batas):
            try:
                total += alirkan(conn, batas)
            except (requests.RequestException, OSError) as e:
                print(f"\nKoneksi terputus ({e}); sambung ulang dalam 5 dtk...")
                time.sleep(5)
    except KeyboardInterrupt:
        print("\nDihentikan oleh pengguna.")
    jumlah = conn.execute("SELECT COUNT(*) FROM recent_changes").fetchone()[0]
    print(f"\nSelesai. Sesi ini: {total} kejadian | total di database: {jumlah}")
    conn.close()


if __name__ == "__main__":
    main()
