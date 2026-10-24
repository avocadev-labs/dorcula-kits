"""Markdown + JSON reports for the scan and the curated kits."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .curate import Kit


def classification_summary(rows: list[dict]) -> str:
    ok = [r for r in rows if not r.get("error")]
    cats = Counter(r["category"] for r in ok)
    hinted = [r for r in ok if r["hint"]]
    agree = sum(1 for r in hinted if r["hint_agrees"])
    folders = Counter(r["folder"] for r in rows)
    lines = ["# Scan summary", "",
             f"Files analysed: {len(ok)} (errors: {len(rows) - len(ok)})", "",
             "| folder | files |", "|---|---|"]
    lines += [f"| {f} | {n} |" for f, n in sorted(folders.items())]
    lines += ["", "| category | files |", "|---|---|"]
    lines += [f"| {c} | {n} |" for c, n in cats.most_common()]
    lines += ["", f"Filename hint available for {len(hinted)} files; audio verdict agreed with the name "
              f"for {agree} of them ({100 * agree / max(1, len(hinted)):.0f}%).", ""]
    flags = {
        "clipping (>0.1% samples at full scale)": sum(1 for r in ok if r.get("clip_ratio", 0) > 0.001),
        "quiet (peak below -18 dBFS)": sum(1 for r in ok if r.get("peak_dbfs", 0) < -18),
        "leading silence > 40 ms": sum(1 for r in ok if r.get("lead_silence_ms", 0) > 40),
        "DC offset > 5% of peak": sum(1 for r in ok if abs(r.get("dc_offset", 0)) > 0.05),
        "stereo file with mono content": sum(1 for r in ok if r.get("channels", 1) == 2 and r.get("width_db", 0) < -40),
        "silent": sum(1 for r in ok if r.get("is_silent")),
    }
    lines += ["## Quality flags", "", "| flag | files |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in flags.items()]
    errors = [r for r in rows if r.get("error")]
    if errors:
        lines += ["", "## Unreadable files", ""] + [f"- `{r['path']}` — {r['error']}" for r in errors]
    return "\n".join(lines) + "\n"


def _row_line(r: dict) -> str:
    f0 = f"{r['f0_hz']:.0f} Hz" if r["harmonicity"] >= 0.4 and r["f0_hz"] > 0 else "—"
    parts = r["score_parts"]
    fb = f" (from {parts['fallback_from']} pool)" if "fallback_from" in parts else ""
    return (f"| {r['slot']} | `{r['path']}` | {r['category']}{fb} | {f0} | {r['centroid_hz'] / 1000:.1f} k "
            f"| {r['decay_t40_ms']:.0f} | {r['peak_dbfs']:.1f} | {parts.get('coherence', 1):.2f} | {parts.get('masking', 0):.2f} |")


def kits_markdown(kits: list[Kit]) -> str:
    lines = ["# Dorcula kits", "",
             "Each kit is seeded by a kick; every further row is the sample that best matches the kit's "
             "texture, attack, decay character, bandwidth and level while overlapping least with rows in "
             "the same register. Rows are listed bottom-to-top as they appear on the Deluge.", ""]
    for kit in kits:
        coh = [r["score_parts"].get("coherence", 1) for r in kit.rows[1:]]
        mask = [r["score_parts"].get("masking", 0) for r in kit.rows[1:]]
        lines += [f"## {kit.name}", "",
                  f"Rows: {len(kit.rows)} · mean coherence {sum(coh) / max(1, len(coh)):.2f} · "
                  f"mean masking {sum(mask) / max(1, len(mask)):.2f}", "",
                  "| row | sample | class | f0 | centroid | T40 ms | peak dBFS | coherence | masking |",
                  "|---|---|---|---|---|---|---|---|---|"]
        lines += [_row_line(r) for r in kit.rows]
        lines.append("")
    return "\n".join(lines)


def kits_json(kits: list[Kit], path: Path) -> None:
    data = []
    for kit in kits:
        rows = []
        for r in kit.rows:
            rows.append({k: v for k, v in r.items() if k not in ("character", "bands")})
        data.append({"name": kit.name, "family": kit.family, "rows": rows})
    path.write_text(json.dumps(data, indent=1, default=float))
