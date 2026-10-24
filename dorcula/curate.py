"""Kit curation: cluster kicks into sonic families, then fill each kit slot by compatibility."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
from scipy.cluster.vq import kmeans2

from . import config as C

FOLDER_PREFERENCE = ("DRUMS", "OCTA", "RYTM", "Artists", "MULTISAMPLES", "RECORD", "RESAMPLE")
ONESHOT_CLASSES = {slot_class for _, slot_class in C.KIT_SLOTS}
SLOT_CLASS = dict(C.KIT_SLOTS)
# Fallback pools when a slot's own class has nothing compatible left.
SLOT_FALLBACK = {"rim": ("perc", "snare"), "tom": ("perc",), "shaker": ("hat_closed", "perc"),
                 "noise": ("fx", "hat_open"), "tonal": ("perc", "tom"), "cymbal": ("hat_open",),
                 "clap": ("snare", "rim"), "hat_open": ("cymbal", "hat_closed")}
CHARACTER_WEIGHTS = {"slope": 0.6, "flat_top": 0.6, "crest": 0.6, "bandwidth": 1.0,
                     "attack": 0.8, "rel_length": 0.8, "rel_bright": 0.6, "level": 0.5, "width": 0.5}
COHERENCE_SIGMA = 1.3
DESCRIPTOR_TOKENS = {"SHRT", "MID", "LNG", "DRK", "BRT", "CRSP", "DIST", "MT", "SM", "A", "B", "C", "D", "E", "F", "G"}


@dataclass
class Kit:
    name: str
    family: str
    rows: list[dict] = field(default_factory=list)
    character: list[np.ndarray] = field(default_factory=list)

    @property
    def mean_character(self) -> np.ndarray:
        return np.mean(self.character, axis=0)


def _z(values: np.ndarray) -> np.ndarray:
    sd = values.std()
    return (values - values.mean()) / sd if sd > 1e-9 else np.zeros_like(values)


def _clip_log(v: float, lo: float = 1.0) -> float:
    return float(np.log(max(v, lo)))


def source_tag(row: dict) -> str:
    """Pack/artist the sample came from, used as a weak cohesion bonus."""
    parts = row["path"].split("/")
    if parts[0] == "Artists" and len(parts) > 2:
        return parts[1]
    tokens = [t for t in re.split(r"[\W_]+", parts[-1].rsplit(".", 1)[0]) if t]
    tail = [t for t in tokens[1:] if t.isalpha() and len(t) >= 4 and t.upper() not in DESCRIPTOR_TOKENS]
    return tail[-1].upper() if tail else ""


def usable_oneshots(rows: list[dict]) -> list[dict]:
    """Quality gate + content de-duplication (RYTM mirrors OCTA; keep the preferred folder's copy)."""
    keep: dict[str, dict] = {}
    for r in rows:
        if r.get("error") or r.get("is_silent") or r["category"] not in ONESHOT_CLASSES:
            continue
        limit = C.MAX_CYMBAL_SECONDS if r["category"] in ("cymbal", "noise") else C.MAX_ONESHOT_SECONDS
        if (r["peak_dbfs"] < C.MIN_PEAK_DBFS or r["lead_silence_ms"] > C.MAX_LEAD_SILENCE_MS
                or r["trimmed_ms"] > limit * 1000 or r["onset_count"] > 2):
            continue
        prev = keep.get(r["md5"])
        if prev is None or FOLDER_PREFERENCE.index(r["folder"]) < FOLDER_PREFERENCE.index(prev["folder"]):
            keep[r["md5"]] = r
    return list(keep.values())


def attach_character(rows: list[dict]) -> None:
    """Add `character` (corpus/class-relative z-vector) and `bands` (7-band shape) to each row."""
    def col(key, fn=float):
        return np.array([fn(r[key]) for r in rows])
    corpus = {
        "slope": _z(col("spectral_slope_db_oct")),
        "flat_top": _z(np.log1p(col("flat_top_ratio") * 100)),
        "crest": -_z(col("crest_db")),
        "bandwidth": _z(np.array([_clip_log(r["bandwidth_hz"], 500) for r in rows])),
        "level": _z(col("peak_dbfs")),
        "width": _z(np.array([max(r["width_db"], -40.0) for r in rows])),
    }
    within = {k: np.zeros(len(rows)) for k in ("attack", "rel_length", "rel_bright")}
    cats = col("category", str)
    for cat in set(cats):
        idx = np.nonzero(cats == cat)[0]
        within["attack"][idx] = _z(np.array([rows[i]["attack_body_db"] for i in idx]))
        within["rel_length"][idx] = _z(np.array([_clip_log(rows[i]["decay_t40_ms"]) for i in idx]))
        within["rel_bright"][idx] = _z(np.array([_clip_log(rows[i]["centroid_hz"], 20) for i in idx]))
    for i, r in enumerate(rows):
        vec = [(corpus[k][i] if k in corpus else within[k][i]) * w for k, w in CHARACTER_WEIGHTS.items()]
        r["character"] = np.array(vec)
        bands = np.array([r[f"band_{b}"] for b in C.BAND_NAMES])
        r["bands"] = np.sqrt(bands) / (np.linalg.norm(np.sqrt(bands)) + 1e-9)
        r["source"] = source_tag(r)


def _kick_matrix(kicks: list[dict]) -> np.ndarray:
    feats = np.array([[_clip_log(k["f0_hz"], 20), _clip_log(k["centroid_hz"], 20), _clip_log(k["decay_t40_ms"]),
                       k["spectral_slope_db_oct"], np.log1p(k["flat_top_ratio"] * 100),
                       _clip_log(k["bandwidth_hz"], 500), k["attack_body_db"], k["pitch_drop_semitones"]]
                      for k in kicks])
    return np.column_stack([_z(feats[:, j]) for j in range(feats.shape[1])])


def cluster_kicks(kicks: list[dict], k: int, seed: int = 7) -> list[list[dict]]:
    """k-means over kick character; returns clusters ordered from deepest to highest kick."""
    X = _kick_matrix(kicks)
    k = min(k, len(kicks))
    _, labels = kmeans2(X, k, minit="++", seed=seed)
    centroids = np.array([X[labels == c].mean(axis=0) for c in range(k)])
    clusters = []
    for c in range(k):
        members = [kicks[i] for i in np.nonzero(labels == c)[0]]
        if not members:
            continue
        members.sort(key=lambda r: np.linalg.norm(_kick_matrix_row(r, X, kicks) - centroids[c]))
        clusters.append(members)
    clusters.sort(key=lambda m: np.median([r["f0_hz"] for r in m]))
    return clusters


def _kick_matrix_row(row: dict, X: np.ndarray, kicks: list[dict]) -> np.ndarray:
    return X[kicks.index(row)]


def describe_kick(kick: dict, kicks: list[dict]) -> str:
    """Human adjectives for a kit family, from the seed kick's position within all kicks."""
    def pct(key, fn=lambda v: v):
        vals = np.array([fn(k[key]) for k in kicks])
        return float((vals < fn(kick[key])).mean())
    sat = pct("spectral_slope_db_oct") + pct("flat_top_ratio") - 1.0   # -1..1
    words = []
    words.append("Distorted" if sat > 0.6 else "Saturated" if sat > 0.2 else "Clean" if sat < -0.5 else "Warm")
    p_f0 = pct("f0_hz")
    words.append("Sub" if p_f0 < 0.25 else "Deep" if p_f0 < 0.6 else "Tuned" if p_f0 > 0.85 else "Mid")
    p_len = pct("decay_t40_ms")
    if p_len < 0.25:
        words.append("Tight")
    elif p_len > 0.75:
        words.append("Boomy")
    if kick["bandwidth_hz"] < 12000:
        words.append("Lofi")
    p_cent = pct("centroid_hz")
    if p_cent > 0.8 and "Distorted" not in words:
        words.append("Clicky")
    elif p_cent < 0.2:
        words.append("Dark")
    return " ".join(words)


def _masking(cand: dict, slot: str, kit: Kit) -> float:
    """Spectral overlap with rows that share this slot's register (0 = no masking)."""
    groups = [g for g in C.MASKING_GROUPS if slot in g]
    pen = []
    for row in kit.rows:
        if any(row["slot"] in g for g in groups):
            pen.append(float(np.dot(cand["bands"], row["bands"])))
    return float(np.mean(pen)) if pen else 0.0


def _pitch_relation(cand: dict, kit: Kit) -> float:
    """Bonus for consonant, penalty for clashing fundamentals against the kick (tonal rows only)."""
    kick = next((r for r in kit.rows if r["slot"] == "KICK"), None)
    if kick is None or cand["f0_hz"] <= 0 or kick["f0_hz"] <= 0 or cand["harmonicity"] < 0.4:
        return 0.0
    semis = (12 * np.log2(cand["f0_hz"] / kick["f0_hz"])) % 12
    consonant = min(abs(semis - t) for t in (0, 3, 4, 5, 7, 9, 12))
    dissonant = min(abs(semis - t) for t in (1, 6, 11))
    if consonant < 0.35:
        return 0.3
    if dissonant < 0.35:
        return -0.4
    return 0.0


def score(cand: dict, slot: str, kit: Kit, uses: dict[str, int]) -> tuple[float, dict]:
    d = np.linalg.norm(cand["character"] - kit.mean_character) if kit.character else 0.0
    coherence = float(np.exp(-(d / COHERENCE_SIGMA) ** 2 / 2))
    masking = _masking(cand, slot, kit)
    pitch = _pitch_relation(cand, kit) if slot in ("TONE", "PRC1") else 0.0
    pack = 0.1 if cand["source"] and cand["source"] == kit.rows[0]["source"] else 0.0
    usage = 0.15 * uses.get(cand["md5"], 0)
    fit = cand.get("slot_fit", 0.5)
    total = 0.5 * fit + 1.0 * coherence - 0.8 * masking + pitch + pack - usage
    return total, {"fit": fit, "coherence": coherence, "masking": masking, "pitch": pitch,
                   "pack": pack, "usage": usage}


def build_kits(rows: list[dict]) -> list[Kit]:
    pool = usable_oneshots(rows)
    attach_character(pool)
    by_class: dict[str, list[dict]] = {}
    for r in pool:
        by_class.setdefault(r["category"], []).append(r)
    kicks = sorted(by_class.get("kick", []), key=lambda r: r["path"])
    if len(kicks) < 2:
        raise RuntimeError("need at least two kicks to build kits")
    clusters = cluster_kicks(kicks, C.KICK_CLUSTERS)
    uses: dict[str, int] = {}
    kits: list[Kit] = []
    for members in clusters:
        n_kits = min(C.KITS_PER_CLUSTER_MAX, max(1, len(members) // 4))
        for seed in members[:n_kits]:
            kit = Kit(name="", family=describe_kick(seed, kicks))
            _add_row(kit, seed, "KICK", {"fit": seed.get("slot_fit", 0.5)}, uses)
            for slot, cls in C.KIT_SLOTS[1:]:
                chosen = _pick(kit, slot, cls, by_class, uses)
                if chosen is not None:
                    _add_row(kit, *chosen, uses)
            kits.append(kit)
    for i, kit in enumerate(kits, 1):
        kit.name = f"DRC {i:02d} {kit.family}"
    return kits


def _pick(kit: Kit, slot: str, cls: str, by_class: dict, uses: dict):
    taken = {r["md5"] for r in kit.rows}
    for pool_cls in (cls, *SLOT_FALLBACK.get(cls, ())):
        cands = [c for c in by_class.get(pool_cls, []) if c["md5"] not in taken]
        if not cands:
            continue
        scored = [(score(c, slot, kit, uses), c) for c in cands]
        (total, parts), best = max(scored, key=lambda t: t[0][0])
        if pool_cls != cls:
            parts["fallback_from"] = pool_cls
        return best, slot, parts
    return None


def _add_row(kit: Kit, sample: dict, slot: str, parts: dict, uses: dict) -> None:
    row = dict(sample)
    row["slot"] = slot
    row["score_parts"] = parts
    kit.rows.append(row)
    kit.character.append(sample["character"])
    uses[sample["md5"]] = uses.get(sample["md5"], 0) + 1
