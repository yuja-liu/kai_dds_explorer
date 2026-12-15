#!/usr/bin/env python3
"""Serve the explorer and answer time-trace queries from db/traces.sqlite.

    python3 build_db.py     # once, creates db/traces.sqlite
    python3 server.py       # then open http://127.0.0.1:8765/web/index.html

Static files are served from the project root (so the page can still load ../data/*_fit.csv).
API:
    POST /api/traces   body: {"names": ["KaiA_A102C,", ...]}   (at most MAX_NAMES)
    -> {"KaiA_A102C,": {"High_growth": {"t": [...], "c": [...]}, "Low_growth": {...}}, ...}
       c values are null where the CSV had inf/nan.
"""
import argparse
import json
import sqlite3
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "db" / "traces.sqlite"
MAX_NAMES = 200
MAX_BODY = 1 << 20


def query_traces(names):
    out = {n: {} for n in names}
    if not names:
        return out
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        marks = ",".join("?" * len(names))
        rows = con.execute(
            f"SELECT n.name, e.name, t.time_h, t.count_norm "
            f"FROM names n JOIN traces_raw t ON t.name_id = n.id JOIN experiments e ON e.id = t.experiment_id "
            f"WHERE n.name IN ({marks}) ORDER BY n.name, e.name, t.time_h",
            names,
        )
        for name, exp, t, c in rows:
            d = out[name].setdefault(exp, {"t": [], "c": []})
            d["t"].append(t)
            d["c"].append(c)
    finally:
        con.close()
    return out


class Handler(SimpleHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/api/traces":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length > MAX_BODY:
                raise ValueError("request too large")
            names = json.loads(self.rfile.read(length) or b"{}").get("names", [])
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                raise ValueError("names must be a list of strings")
            if len(names) > MAX_NAMES:
                raise ValueError(f"at most {MAX_NAMES} names per request")
        except (ValueError, json.JSONDecodeError) as e:
            self.send_error(400, str(e))
            return
        body = json.dumps(query_traces(list(dict.fromkeys(names)))).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    if not DB_PATH.exists():
        raise SystemExit(f"{DB_PATH.relative_to(ROOT)} not found; run: python3 build_db.py")
    server = ThreadingHTTPServer((args.host, args.port), partial(Handler, directory=str(ROOT)))
    print(f"Serving http://{args.host}:{args.port}/web/index.html  (Ctrl-C to stop)")
    server.serve_forever()


if __name__ == "__main__":
    main()
