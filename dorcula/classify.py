"""Rule-based drum classification from audio features, with filename/folder hints as tiebreaker."""
from __future__ import annotations

import re

import numpy as np

from . import config as C

# Filename vocabulary: exact tokens (user's Octatrack/Rytm abbreviations, Deluge DRUMS folders)
# and whole words found inside longer names. Order matters: first match wins.
HINTS: tuple[tuple[str, set[str], tuple[str, ...]], ...] = (
    ("hat_open", {"OH", "HHO", "OHH", "HATO", "OPEN"}, ("open hat", "hat open", "hihat open", "openhat")),
    ("hat_closed", {"CH", "HHC", "CHH", "HATC", "CLOSED", "HAT", "HH", "HIHAT", "HATS"}, ("hat", "hihat")),
    ("kick", {"BD", "KICK", "KCK", "KIK", "KICKS"}, ("kick",)),
    ("snare", {"SD", "SNR", "SNARE", "SN", "SNARES"}, ("snare",)),
    ("clap", {"CP", "CLAP", "CLP", "CLAPS"}, ("clap",)),
    ("rim", {"RIM", "RS", "RIMSHOT"}, ("rim",)),
    ("tom", {"TOM", "TOML", "TOMM", "TOMH", "TOMS", "TIMP", "TIMPANI", "TIMPANY", "CONL", "CONM", "CONH", "CONGA"}, ("tom", "conga", "timpan")),
    ("cymbal", {"CRASH", "RIDE", "CYM", "CYMB", "CYMBAL", "CHINA", "SPLASH"}, ("crash", "ride", "china", "cymbal")),
    ("shaker", {"SHKR", "SHAKER", "SHK", "TAMB", "TAMBOURINE", "CABASA"}, ("shaker", "tambourine", "cabasa")),
    ("perc", {"PERC", "PRC", "COWBELL", "BLOCK", "CLAVE", "CLAVES", "GUIRO", "BELL", "BONGO", "AGOGO", "WOOD", "DRUM"},
     ("perc", "cowbell", "block", "clave", "guiro", "bell", "bongo", "agogo", "woodblock")),
    ("noise", {"NOISE", "NZ", "NOIZ", "STATIC", "HISS"}, ("noise",)),
    ("fx", {"FX", "SFX", "SWEEP", "RISER", "IMPACT", "ZAP", "LASER", "GLTCH", "GLITCH", "HIT"}, ("sweep", "riser", "impact", "glitch")),
    ("texture", {"TEX", "TEXTURE", "ATMO", "ATMOS", "DRONE", "AMB", "AMBIENT", "FIELD"}, ("drone", "texture", "atmos")),
    ("loop", {"LOOP", "LP", "BEAT", "BREAK", "GROOVE", "LOOPS"}, ("loop", "groove")),
    ("tonal", {"SYN", "SYNTH", "BASS", "MLDY", "PAD", "CHORD", "LEAD", "STAB", "KEY", "KEYS", "PLUCK", "ARP",
               "VOX", "VOCAL", "GTR", "GUIT", "GUITAR", "PIANO", "ORGAN", "CLAV", "STRINGS", "BRASS", "FLUTE", "ADD"},
     ("bass", "synth", "pad", "chord", "clav", "organ", "piano", "guitar", "string", "vocal", "choir", "melod")),
)
BPM_PREFIX = re.compile(r"^\d{2,3}_")  # user's loop convention: BPM-first names


def filename_hint(rel_path: str) -> str:
    """Category implied by folder or filename, or '' when the name says nothing."""
    parts = rel_path.split("/")
    name = parts[-1].rsplit(".", 1)[0]
    if BPM_PREFIX.match(name):
        return "loop"
    text = " ".join(parts[1:])  # drop the top-level folder
    tokens = {t.upper() for t in re.split(r"[\W_]+", text) if t}
    lowered = text.lower()
    for cat, exact, words in HINTS:
        if tokens & exact or any(w in lowered for w in words):
            return cat
    return ""


def _bump(x: float, lo: float, hi: float, softness: float = 0.5) -> float:
    """1 inside [lo, hi], decaying smoothly outside; softness is in log2 units (ratio)."""
    if x <= 0:
        return 0.0
    if lo <= x <= hi:
        return 1.0
    edge = lo if x < lo else hi
    dist = abs(np.log2(x / edge))
    return float(np.exp(-(dist / softness) ** 2))


def _lin(x: float, lo: float, hi: float) -> float:
    """0 at lo, 1 at hi, clipped."""
    return float(np.clip((x - lo) / (hi - lo), 0.0, 1.0))


def class_scores(f: dict) -> dict[str, float]:
    """Soft membership 0..1 for each class, from audio features alone."""
    dur = max(f["decay_t40_ms"], 1.0)           # perceived length: time to drop 40 dB
    full = max(f["trimmed_ms"], 1.0)
    cent, flat, f0, harm = f["centroid_hz"], f["flatness"], f["f0_hz"], f["harmonicity"]
    lows = f["band_sub"] + f["band_low"]
    lowmids = f["band_low"] + f["band_lowmid"]
    body = f["band_lowmid"] + f["band_mid"]
    highs = f["band_high"] + f["band_air"]
    onsets, flams = f["onset_count"], f["transient_count"]
    attack = f["attack_body_db"]
    noisy = max(_lin(flat, 0.08, 0.4), 1.0 - _lin(f["peakiness_db"], 6.0, 16.0))
    tonal = _lin(harm, 0.35, 0.8) * (1 - noisy * 0.5)
    sharp = _lin(attack, 0, 10)
    one_shot = 1.0 - _lin(onsets, 3, 8)

    body_lows = f["band_low"] + f["band_lowmid"]      # 60-400 Hz: snare/tom body, absent in claps/hats
    s = {
        "kick": _bump(f0, 35, 110, 0.4) * _lin(lows, 0.3, 0.6) * _bump(cent, 40, 1000, 0.6)
                * _bump(dur, 50, 1200, 0.8) * (0.4 + 0.6 * tonal) * one_shot,
        "tom": _bump(f0, 95, 400, 0.35) * _lin(lowmids, 0.2, 0.5) * _bump(cent, 150, 3000, 0.7)
               * _bump(dur, 60, 1500, 0.8) * (0.3 + 0.7 * tonal) * (1 - _lin(lows, 0.55, 0.8)) * one_shot,
        "snare": _bump(cent, 700, 6000, 0.6) * (0.3 + 0.7 * noisy) * _bump(dur, 40, 700, 0.8)
                 * _lin(body, 0.15, 0.4) * (0.3 + 0.7 * _lin(body_lows, 0.03, 0.15))
                 * (1 - _lin(flams, 1.5, 3)) * (1 - 0.5 * tonal) * one_shot,
        "clap": _bump(cent, 1200, 6000, 0.6) * noisy * _bump(dur, 30, 700, 0.8)
                * _lin(flams, 1, 2.5) * (1 - 0.7 * _lin(body_lows, 0.08, 0.25)) * one_shot,
        "hat_closed": _bump(cent, 3500, 15000, 0.5) * noisy * _bump(dur, 5, 220, 0.5)
                      * (0.4 + 0.6 * sharp) * (1 - _lin(lows, 0.05, 0.2)) * one_shot,
        "hat_open": _bump(cent, 3500, 15000, 0.5) * noisy * _bump(dur, 220, 1500, 0.5)
                    * (1 - _lin(lows, 0.05, 0.2)) * one_shot,
        "cymbal": _bump(cent, 2000, 12000, 0.7) * (0.3 + 0.7 * noisy) * _bump(dur, 700, 8000, 0.8)
                  * (1 - _lin(lows, 0.05, 0.2)) * one_shot,
        "shaker": _bump(cent, 2500, 12000, 0.6) * noisy * _bump(dur, 30, 400, 0.6)
                  * (1 - 0.6 * sharp) * (1 - _lin(lows, 0.05, 0.2)) * one_shot,
        "rim": _bump(cent, 400, 7000, 0.6) * _bump(dur, 5, 110, 0.6) * (0.3 + 0.7 * tonal)
               * sharp * (1 - _lin(lows, 0.1, 0.3)) * one_shot,
        "perc": _bump(cent, 250, 6000, 0.9) * _bump(dur, 20, 900, 0.9) * (1 - _lin(lows, 0.3, 0.6))
                * (0.4 + 0.45 * tonal) * one_shot,
        "noise": noisy * _bump(dur, 250, 10000, 0.9) * (1 - sharp) * (1 - tonal)
                 * (1 - _lin(lows, 0.3, 0.6)) * 0.9,
        "fx": _bump(full, 300, 12000, 0.9) * (0.3 + 0.7 * _lin(abs(f["pitch_drop_semitones"]), 4, 24))
              * (1 - tonal * 0.5) * 0.8,
        "tonal": tonal * _lin(f["decay_t20_ms"], 80, 300) * (1 - noisy) * _bump(full, 120, 20000, 1.0)
                 * (1 - 0.6 * _lin(f0, 30, 100) * _lin(lows, 0.5, 0.8) * _lin(f["pitch_drop_semitones"], 2, 12)),
        "loop": _lin(onsets, 3, 8) * _bump(full, 1200, 60000, 0.8),
        "texture": _bump(full, 2500, 120000, 0.6) * (1 - _lin(onsets, 2, 6)) * (noisy * 0.6 + (1 - harm) * 0.4)
                   * (1 - _lin(lows, 0.3, 0.6)),
    }
    return {k: float(np.clip(v, 0, 1)) for k, v in s.items()}


def classify(f: dict) -> dict:
    """Return audio_class, confidence, hint, final class and whether they agree."""
    hint = filename_hint(f["path"])
    if f.get("error") or f.get("is_silent"):
        return {"audio_class": "other", "audio_conf": 0.0, "hint": hint,
                "category": hint or "other", "hint_agrees": False}
    scores = class_scores(f)
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    (best, s1), (_, s2) = ranked[0], ranked[1]
    margin = s1 - s2
    audio_class = best if s1 > 0.15 else "other"
    if margin >= C.CONFIDENT_MARGIN or not hint:
        final = audio_class
    elif scores.get(hint, 0.0) >= 0.25 * s1:
        final = hint                      # audio is ambiguous and the name's class is plausible
    else:
        final = audio_class
    return {"audio_class": audio_class, "audio_conf": float(margin), "hint": hint,
            "category": final, "hint_agrees": bool(hint == audio_class),
            "score_top2": f"{ranked[0][0]}:{s1:.2f} {ranked[1][0]}:{s2:.2f}",
            "slot_fit": float(scores.get(final, 0.0))}
