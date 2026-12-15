#!/usr/bin/env python3
"""Build db/traces.sqlite from data/20261214_dms_combined_trace.csv.

Verifies the CSV against data/checksum first (the data folder is read-only; see CLAUDE.md).

Usage:  python3 build_db.py
"""
import csv
import hashlib
import math
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CSV_PATH = ROOT / "data" / "20261214_dms_combined_trace.csv"
CHECKSUM_PATH = ROOT / "data" / "checksum"
DB_PATH = ROOT / "db" / "traces.sqlite"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def expected_checksum() -> str:
    for line in CHECKSUM_PATH.read_text().splitlines():
        digest, _, name = line.strip().partition("  ")
        if name == CSV_PATH.name:
            return digest
    sys.exit(f"No checksum for {CSV_PATH.name} in {CHECKSUM_PATH}")


def to_float(s: str):
    """CSV value -> float; non-finite (inf/nan) or blank -> NULL."""
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def main() -> None:
    t0 = time.time()
    digest = sha256(CSV_PATH)
    if digest != expected_checksum():
        sys.exit(f"Checksum mismatch for {CSV_PATH.name}; refusing to build.")
    print(f"checksum OK ({digest[:12]}…)")

    DB_PATH.parent.mkdir(exist_ok=True)
    tmp = DB_PATH.with_suffix(".sqlite.tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript("""
        PRAGMA journal_mode = OFF;
        PRAGMA synchronous = OFF;
        -- Names / experiments stored once and referenced by id (keeps the file small).
        CREATE TABLE names       (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);   -- e.g. 'KaiA_A102C,'
        CREATE TABLE experiments (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);   -- Low_growth / High_growth
        CREATE TABLE traces_raw (
            name_id        INTEGER NOT NULL REFERENCES names(id),
            experiment_id  INTEGER NOT NULL REFERENCES experiments(id),
            time_h         REAL NOT NULL,   -- Time_h
            count_norm     REAL             -- Barcode_count_norm (NULL if inf/nan in the CSV)
        );
        -- Same columns as the CSV, for ad-hoc queries.
        CREATE VIEW traces AS
            SELECT n.name AS name, e.name AS experiment, t.time_h, t.count_norm
            FROM traces_raw t JOIN names n ON n.id = t.name_id JOIN experiments e ON e.id = t.experiment_id;
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
    """)

    name_ids, exp_ids = {}, {}

    def ident(table, cache, value):
        if value not in cache:
            cache[value] = len(cache) + 1
            con.execute(f"INSERT INTO {table} (id, name) VALUES (?, ?)", (cache[value], value))
        return cache[value]

    n = 0
    with open(CSV_PATH, newline="") as f:
        reader = csv.DictReader(f)
        batch = []
        for row in reader:
            batch.append((ident("names", name_ids, row["Name"]), ident("experiments", exp_ids, row["Experiment"]),
                          float(row["Time_h"]), to_float(row["Barcode_count_norm"])))
            if len(batch) >= 100_000:
                con.executemany("INSERT INTO traces_raw VALUES (?, ?, ?, ?)", batch)
                n += len(batch)
                batch.clear()
        con.executemany("INSERT INTO traces_raw VALUES (?, ?, ?, ?)", batch)
        n += len(batch)

    con.execute("CREATE INDEX idx_traces_name ON traces_raw (name_id)")
    con.executemany("INSERT INTO meta VALUES (?, ?)", [
        ("source", CSV_PATH.name),
        ("source_sha256", digest),
        ("rows", str(n)),
        ("built", time.strftime("%Y-%m-%d %H:%M:%S")),
    ])
    con.commit()
    con.execute("VACUUM")
    con.close()
    tmp.replace(DB_PATH)
    print(f"wrote {n:,} rows to {DB_PATH.relative_to(ROOT)} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
