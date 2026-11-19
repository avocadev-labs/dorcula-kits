"""Discover audio files on the card, analyse them in parallel, classify, and persist a CSV."""
from __future__ import annotations

import csv
import sys
from multiprocessing import Pool
from pathlib import Path

from . import config as C
from .classify import classify
from .features import analyse


def discover(samples_dir: Path) -> list[Path]:
    """All audio files under SAMPLES, skipping AppleDouble sidecars and excluded folders."""
    files = []
    for p in sorted(samples_dir.rglob("*")):
        if not p.is_file() or p.name.startswith("._") or p.suffix.lower() not in C.AUDIO_EXTENSIONS:
            continue
        if p.relative_to(samples_dir).parts[0] in C.EXCLUDED_FOLDERS:
            continue
        files.append(p)
    return files


def _work(path: Path) -> dict:
    rec = analyse(path, C.SAMPLES_DIR)
    rec.update(classify(rec))
    return rec


def scan(out_csv: Path, workers: int = 8, source: str = "") -> list[dict]:
    """Analyse SAMPLES, or only its `source` subfolder; paths stay relative to SAMPLES either way."""
    files = discover(C.SAMPLES_DIR / source)
    print(f"analysing {len(files)} files with {workers} workers", file=sys.stderr)
    with Pool(workers) as pool:
        rows = []
        for i, rec in enumerate(pool.imap_unordered(_work, files, chunksize=8), 1):
            rows.append(rec)
            if i % 250 == 0:
                print(f"  {i}/{len(files)}", file=sys.stderr)
    rows.sort(key=lambda r: r["path"])
    write_csv(rows, out_csv)
    return rows


def write_csv(rows: list[dict], out_csv: Path) -> None:
    keys: list[str] = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    with path.open() as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        for k, v in r.items():
            if k in ("path", "folder", "subtype", "md5", "error", "audio_class", "hint",
                     "category", "score_top2"):
                continue
            if v in ("True", "False"):
                r[k] = v == "True"
            else:
                try:
                    r[k] = float(v) if v != "" else 0.0
                except ValueError:
                    pass
    return rows
