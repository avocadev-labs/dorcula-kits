"""Write Deluge kit XML files in the factory-kit (3.x) format that the current firmware loads."""
from __future__ import annotations

from pathlib import Path

from . import config as C
from .curate import Kit

TEMPLATES = Path(__file__).parent / "templates"


def _template(name: str) -> str:
    return (TEMPLATES / name).read_text()


def row_zone_ms(row: dict) -> tuple[int, int]:
    """Playback zone: skip leading dead air, stop after the last audible sample."""
    start = int(row["lead_silence_ms"]) if row["lead_silence_ms"] > 2 else 0
    end = start + int(round(row["trimmed_ms"])) + 1
    return start, max(end, start + 10)


def kit_xml(kit: Kit) -> str:
    sound_tpl = _template("sound.xml")
    sounds = []
    for row in kit.rows:
        start, end = row_zone_ms(row)
        block = sound_tpl.format(name=row["slot"], file_name="SAMPLES/" + row["path"],
                                 end_ms=end, volume=C.ROW_VOLUME_HEX)
        block = block.replace("<startMilliseconds>0</startMilliseconds>",
                              f"<startMilliseconds>{start}</startMilliseconds>", 1)
        sounds.append(block)
    return _template("kit_head.xml") + "".join(sounds) + _template("kit_tail.xml")


def safe_filename(name: str) -> str:
    return "".join(ch for ch in name if ch.isalnum() or ch in " -_") + ".XML"


def write_kits(kits: list[Kit], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for kit in kits:
        p = out_dir / safe_filename(kit.name)
        p.write_text(kit_xml(kit), newline="\n")
        paths.append(p)
    return paths
