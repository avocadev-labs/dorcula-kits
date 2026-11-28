# CLAUDE.md — Dorcula kit builder

Python CLI that analyses every sample on a Synthstrom Deluge SD card, classifies each from its audio
(filename only breaks ties), and builds drum kits whose rows are picked for sonic compatibility.
It writes factory-format kit XML and can copy the kits to `KITS/DORCULA/` on the card.

## Commands

No package manifest; nothing to install. Use the existing venv (Python 3.11 with numpy, scipy,
soundfile, librosa): `PY=~/.venvs/rekordbox-ai/bin/python`.

| Task | Command |
|---|---|
| Scan card | `$PY -m dorcula scan` → `out/features.csv`, `out/scan_summary.md` (needs card mounted) |
| Build kits | `$PY -m dorcula curate` → `out/kits/*.XML`, `out/kits.md`, `out/kits.json` |
| Build + copy to card | `$PY -m dorcula curate --to-card` (or `all --to-card` to rescan first) |
| CLI options | `$PY -m dorcula --help` (`--features PATH`, `--workers N`, `--to-card`) |
| Tests | pytest is **not** installed in the venv; run the test functions directly: |

```sh
$PY -c "import importlib
for m in ('tests.test_classify','tests.test_deluge_xml'):
    mod = importlib.import_module(m)
    [getattr(mod, n)() for n in dir(mod) if n.startswith('test_')]"
```

The card mounts at `/Volumes/DELUGE CARD` only when the Deluge is in SD-card (USB drive) mode.
`curate` works offline from an existing `out/features.csv`. There is no linter, formatter or CI.

## Structure

- `dorcula/__main__.py` — argparse CLI (`scan|curate|all`) and card copy; thin wiring only.
- `dorcula/config.py` — every tunable: card paths, analysis windows, bands, classes, kit slots.
- `dorcula/features.py` — `analyse()`: per-file audio features as a flat dict.
- `dorcula/classify.py` — soft rule-based class scores, filename `HINTS` as tiebreaker.
- `dorcula/scan.py` — discovery, multiprocessing analysis, CSV write/read.
- `dorcula/curate.py` — `Kit` dataclass, kick clustering (kmeans), slot-by-slot compatibility search.
- `dorcula/deluge_xml.py` — fills `dorcula/templates/*.xml` to write kit XML.
- `dorcula/report.py` — Markdown/JSON reports.
- `tests/` — synthetic-signal classifier checks and XML structure checks.
- `out/` — generated; only `kits.md` and `scan_summary.md` are tracked (csv, json, `kits/` ignored).

## Conventions

- Logic modules use `from __future__ import annotations` and type hints; sample rows are plain `dict`s.
- Every module starts with a one-line docstring saying what it does.
- Config is imported as `from . import config as C`; tunables live there, not inline.
- Private helpers are `_prefixed`; comments explain *why* (firmware quirks, user rules).
- Progress goes to stderr; output files go under `out/` (`C.PROJECT_OUT`).
- Tests use synthetic numpy signals, never the card, and are plain `test_*` functions.
- Card safety: only `KITS/DORCULA/` is ever written or cleared; `._*` AppleDouble sidecars
  are removed because they confuse the Deluge browser. Never touch anything else on the card.
- Kit rows run bottom-first in the order of `C.KIT_SLOTS`; kit XML must keep the factory
  structure and use card-relative `SAMPLES/...` paths.
