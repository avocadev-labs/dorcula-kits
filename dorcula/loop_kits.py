"""Loop kits: a file whose name starts with a tempo (`125_Drum_Top.wav`) is a loop, and a kit holds one tempo."""
from __future__ import annotations

import re

from . import config as C
from .curate import XML_UNSAFE, Kit


def filename_bpm(path: str) -> int:
    """Tempo a file name starts with, or 0 when it has none - which makes the file a one-shot."""
    match = re.match(r"(\d{2,3})_", path.rsplit("/", 1)[-1])
    return int(match.group(1)) if match else 0


def _subfolder(row: dict) -> str:
    parts = row["path"].split("/")
    return parts[1] if len(parts) > 2 else ""


def tempo_groups(loops: list[dict]) -> list[tuple[str, list[dict]]]:
    """Named groups of loops that belong in the same kits.

    A tempo with enough loops gets its own group (`125 BPM`). The stragglers are collected into the tempo ranges
    of `C.LOOP_TEMPO_RANGES`, slowest first, so no loop is dropped.
    """
    by_tempo: dict[int, list[dict]] = {}
    for row in loops:
        by_tempo.setdefault(filename_bpm(row["path"]), []).append(row)
    groups = [(f"{bpm} BPM", rows) for bpm, rows in sorted(by_tempo.items()) if len(rows) >= C.LOOP_TEMPO_MIN_FILES]
    for name, low, high in C.LOOP_TEMPO_RANGES:
        stragglers = [row for bpm, rows in sorted(by_tempo.items())
                      if len(rows) < C.LOOP_TEMPO_MIN_FILES and low <= bpm < high for row in rows]
        if stragglers:
            groups.append((name, stragglers))
    return groups


def deal_into_kits(loops: list[dict], rows_per_kit: int) -> list[list[dict]]:
    """Split one group over as few kits as fit, dealing folder by folder so each kit gets a mix of kinds."""
    n_kits = -(-len(loops) // rows_per_kit)
    ordered = sorted(loops, key=lambda r: (_subfolder(r), r["path"]))
    return [ordered[i::n_kits] for i in range(n_kits)]


def _labelled(loops: list[dict]) -> list[dict]:
    """Rows named after their folder and numbered within the kit: DRM1, DRM2, PRC1..."""
    seen: dict[str, int] = {}
    rows = []
    for row in loops:
        label = C.LOOP_ROW_LABELS.get(_subfolder(row), _subfolder(row)[:3].upper())
        seen[label] = seen.get(label, 0) + 1
        rows.append({**row, "slot": f"{label}{seen[label]}", "score_parts": {}})
    return rows


def build_loop_kits(rows: list[dict]) -> list[Kit]:
    """Every readable loop under the scanned folder, in kits of a single tempo (or tempo range)."""
    loops = [r for r in rows if filename_bpm(r["path"]) and not r.get("error") and not r.get("is_silent")
             and not any(ch in r["path"] for ch in XML_UNSAFE)]   # Deluge's XML reader does not unescape entities
    kits = []
    for name, group in tempo_groups(loops):
        for i, kit_loops in enumerate(deal_into_kits(group, C.LOOP_KIT_ROWS), 1):
            kits.append(Kit(name=name if i == 1 else f"{name} {i}", family=name, rows=_labelled(kit_loops)))
    return kits
