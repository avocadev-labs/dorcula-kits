# Project Dorcula — Deluge kit builder

Analyses every sample on the Synthstrom Deluge SD card (`/Volumes/DELUGE CARD/SAMPLES`), classifies
each one from its audio (filename only breaks ties), and assembles drum kits whose rows are chosen for
sonic compatibility: shared texture/attack/decay character, complementary spectra within a register,
consonant tuning between kick and tonal rows.

## Run

```sh
PY=~/.venvs/rekordbox-ai/bin/python        # has numpy, scipy, soundfile, librosa — nothing to install
$PY -m dorcula scan                        # -> out/features.csv, out/scan_summary.md (~3,400 files)
$PY -m dorcula curate --to-card            # -> out/kits/*.XML, out/kits.md, copies to KITS/DORCULA/
$PY -m dorcula all --to-card
$PY -m dorcula all --source MYSAMPLES --kits-folder "My Kits" --to-card   # one sample folder, named kits
$PY -m dorcula curate --source MYSAMPLES --kits-folder "My Kits" --kits 20 --to-card   # ask for a kit count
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

Generated kits live in `KITS/DORCULA/` on the card (or the `--kits-folder` given) and can be deleted as
a folder; nothing else on the card is modified. With `--source`, only that `SAMPLES/` subfolder is
analysed, reports go to `out/<source>/`, and kits get a short name from their seed kick instead of `DRC NN`.
In that mode a row is filled only from the subfolder that names its kind (`FOLDER_KIT_SLOTS` in `config.py`:
KICK from `Kicks`, CLAP from `Claps`, ...), never from another one, so a row that would have no real
candidate is left out rather than mislabelled. Audio analysis only ranks candidates there.

What is a loop is decided by the file name alone: a name that starts with a tempo (`125_Drum_Top.wav`) is a
loop, anything else is a one-shot. Loops never enter the one-shot kits; `loop_kits.py` puts them in their own
kits (`KITS/LOOPS`), one tempo per kit, with rare tempos sharing a Slow / Mid / Fast kit.
