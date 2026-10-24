"""CLI: `python -m dorcula scan|curate|all [--to-card]`."""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import config as C
from .curate import build_kits
from .deluge_xml import write_kits
from .report import classification_summary, kits_json, kits_markdown
from .scan import read_csv, scan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dorcula")
    ap.add_argument("command", choices=("scan", "curate", "all"))
    ap.add_argument("--features", type=Path, default=C.PROJECT_OUT / "features.csv")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--to-card", action="store_true", help="copy generated kits to KITS/DORCULA on the card")
    args = ap.parse_args(argv)

    if args.command in ("scan", "all"):
        if not C.SAMPLES_DIR.is_dir():
            print(f"card not mounted at {C.CARD_ROOT}", file=sys.stderr)
            return 2
        rows = scan(args.features, args.workers)
        (C.PROJECT_OUT / "scan_summary.md").write_text(classification_summary(rows))
        print(f"wrote {args.features} and scan_summary.md")
    if args.command in ("curate", "all"):
        rows = read_csv(args.features)
        kits = build_kits(rows)
        kit_dir = C.PROJECT_OUT / "kits"
        if kit_dir.exists():
            shutil.rmtree(kit_dir)
        paths = write_kits(kits, kit_dir)
        (C.PROJECT_OUT / "kits.md").write_text(kits_markdown(kits))
        kits_json(kits, C.PROJECT_OUT / "kits.json")
        print(f"built {len(kits)} kits -> {kit_dir}")
        if args.to_card:
            if not C.CARD_ROOT.is_dir():
                print("card not mounted; kits stay in out/kits", file=sys.stderr)
                return 2
            C.KITS_OUT_DIR.mkdir(parents=True, exist_ok=True)
            for stale in C.KITS_OUT_DIR.iterdir():      # only our own generated folder is touched
                stale.unlink(missing_ok=True)   # macOS drops the ._ sidecar with its file
            for p in paths:
                shutil.copyfile(p, C.KITS_OUT_DIR / p.name)
            for sidecar in C.KITS_OUT_DIR.glob("._*"):  # AppleDouble files confuse the Deluge browser
                sidecar.unlink(missing_ok=True)
            print(f"copied {len(paths)} kits to {C.KITS_OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
