"""CLI: `python -m dorcula scan|curate|all [--to-card]`."""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

from . import config as C
from .curate import FOLDER_LAYOUT, build_kits, name_kits_by_kick, use_folder_classes
from .deluge_xml import write_kits
from .report import classification_summary, kits_json, kits_markdown
from .scan import read_csv, scan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dorcula")
    ap.add_argument("command", choices=("scan", "curate", "all"))
    ap.add_argument("--features", type=Path, help="default: features.csv in the output folder")
    ap.add_argument("--source", default="", help="build only from this SAMPLES subfolder: rows are filled "
                    "by its subfolders, kits get short names and outputs go to out/<source>/")
    ap.add_argument("--kits", type=int, help="how many kits to build (default: a few per kick family)")
    ap.add_argument("--kits-folder", default=C.KITS_OUT_DIR.name, help="folder under KITS/ for --to-card")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--to-card", action="store_true", help="copy generated kits to KITS/DORCULA on the card")
    args = ap.parse_args(argv)
    out_dir = C.PROJECT_OUT / args.source
    features = args.features or out_dir / "features.csv"
    kits_out_dir = C.KITS_OUT_DIR.parent / args.kits_folder

    if args.command in ("scan", "all"):
        if not (C.SAMPLES_DIR / args.source).is_dir():
            print(f"{C.SAMPLES_DIR / args.source} not found (card mounted?)", file=sys.stderr)
            return 2
        rows = scan(features, args.workers, args.source)
        (out_dir / "scan_summary.md").write_text(classification_summary(rows))
        print(f"wrote {features} and scan_summary.md")
    if args.command in ("curate", "all"):
        rows = read_csv(features)
        if args.source:
            kits = build_kits(use_folder_classes(rows), FOLDER_LAYOUT, args.kits)
            name_kits_by_kick(kits)
        else:
            kits = build_kits(rows, max_kits=args.kits)
        kit_dir = out_dir / "kits"
        if kit_dir.exists():
            shutil.rmtree(kit_dir)
        paths = write_kits(kits, kit_dir)
        (out_dir / "kits.md").write_text(kits_markdown(kits))
        kits_json(kits, out_dir / "kits.json")
        print(f"built {len(kits)} kits -> {kit_dir}")
        if args.to_card:
            if not C.CARD_ROOT.is_dir():
                print("card not mounted; kits stay in out/kits", file=sys.stderr)
                return 2
            kits_out_dir.mkdir(parents=True, exist_ok=True)
            for stale in kits_out_dir.iterdir():      # only our own generated folder is touched
                stale.unlink(missing_ok=True)   # macOS drops the ._ sidecar with its file
            for p in paths:
                shutil.copyfile(p, kits_out_dir / p.name)
            for sidecar in kits_out_dir.glob("._*"):  # AppleDouble files confuse the Deluge browser
                sidecar.unlink(missing_ok=True)
            print(f"copied {len(paths)} kits to {kits_out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
