# CLAUDE.md — dorcula-kits

Coding guidelines: @~/private-projects/claude-infra/global/guidelines/python.md, @~/private-projects/claude-infra/global/guidelines/hardware.md

Project Dorcula kit builder: analyses every sample on the Synthstrom Deluge SD card, classifies each from
its audio (filename only breaks ties), clusters kicks into families and assembles 12-row drum kits by
coherence/masking/tuning scores, written as factory-format kit XML to `KITS/DORCULA/` on the card.
Stack: Python 3 (numpy, scipy, soundfile, librosa), run from the shared venv `~/.venvs/rekordbox-ai`.

Team rules come from the global `CLAUDE.md`; this file only adds project specifics.

## Commands

| Task | Command |
|---|---|
| Scan card | `~/.venvs/rekordbox-ai/bin/python -m dorcula scan 2>&1 \| tail -n 40` |
| Curate + copy to card | `~/.venvs/rekordbox-ai/bin/python -m dorcula curate --to-card 2>&1 \| tail -n 40` |
| Scan + curate | `~/.venvs/rekordbox-ai/bin/python -m dorcula all --to-card 2>&1 \| tail -n 40` |
| Tests | `PYTHONPATH=. ~/.venvs/rekordbox-ai/bin/python -m pytest -q tests 2>&1 \| tail -n 40` (tests also run as plain functions) |

Without `--to-card` kits are only written to `out/kits/`.

## Architecture (one line)

scan (features.py + classify.py -> out/features.csv) -> curate (kick clustering + slot search) -> deluge_xml (templates) -> report.

## Where things live

```
dorcula/   __main__.py CLI, scan, features, classify, curate, deluge_xml, report, config (all tunables), templates/
tests/     test_classify.py, test_deluge_xml.py
out/       generated reports (kits.md, scan_summary.md); features.csv and kits/ are regenerated
```

## Conventions specific to this project

- All tunables (paths, analysis windows, class bands, kit layout) live in `dorcula/config.py`.
- `curate --to-card` wipes and rewrites only `KITS/DORCULA/`; nothing else on the card is modified.
- Never write `&` in a kit XML fileName (the Deluge reader does not unescape it).
- Delete `._` sidecars (FAT32 copies) with `missing_ok`.

## Branches

Only `master` (0959c29), which is also the most advanced; no remote noted.

## Workflow

- Plan/decisions: `docs/PLAN.md` and `docs/DECISIONS.md` once created by /plan-project.

## Gotchas

- The Deluge must be in SD-card (USB drive) mode for the card to mount; flashing/rebooting it drops the volume mid-job.
- Known weak rows: TONE (only 4 tonal one-shots pass filters, so they repeat) and CLAP (35 real claps).
- 69% agreement between audio classification and filenames; Wavetables folder is skipped.
- User has not auditioned the 21 kits yet. Report: ~/Documents/Research/reports/Project Dorcula - Deluge kit builder 2026-10-24.md.
- Same name as the planned Deluge DRUM firmware instrument but a separate repo.
