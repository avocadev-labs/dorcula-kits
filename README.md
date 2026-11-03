# Project Dorcula — Deluge kit builder

Analyses every sample on the Synthstrom Deluge SD card (`/Volumes/DELUGE CARD/SAMPLES`), classifies
each one from its audio (filename only breaks ties), and assembles drum kits whose rows are chosen for
sonic compatibility: shared texture/attack/decay character, complementary spectra within a register,
consonant tuning between kick and tonal rows.

Status: 21 kits (`DRC 01-21`) were written to the card on 2026-10-24; not yet auditioned by ear.
Requires Python 3.10+ with numpy, scipy, soundfile, librosa and the Deluge SD card mounted at `/Volumes/DELUGE CARD`.

## Run

```sh
PY=~/.venvs/rekordbox-ai/bin/python        # has numpy, scipy, soundfile, librosa — nothing to install
$PY -m dorcula scan                        # -> out/features.csv, out/scan_summary.md (~3,400 files)
$PY -m dorcula curate --to-card            # -> out/kits/*.XML, out/kits.md, copies to KITS/DORCULA/
$PY -m dorcula all --to-card
PYTHONPATH=. $PY -m pytest -q tests        # if pytest is installed; tests also run as plain functions
```

The Deluge must be in SD-card (USB drive) mode for the card to be mounted.

## Layout

- `dorcula/features.py` — per-file audio analysis (levels, envelope, spectrum, f0, transients, stereo).
- `dorcula/classify.py` — soft rule-based class scores + filename vocabulary tiebreaker.
- `dorcula/scan.py` — discovery, parallel analysis, CSV persistence.
- `dorcula/curate.py` — kick clustering into families, slot-by-slot compatibility search.
- `dorcula/deluge_xml.py` — writes factory-format kit XML from `templates/`.
- `dorcula/report.py` — Markdown/JSON reports. `dorcula/config.py` — all tunables.

Generated kits live in `KITS/DORCULA/` on the card and can be deleted as a folder; nothing else on the
card is modified.
