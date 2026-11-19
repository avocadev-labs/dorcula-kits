"""Kit curation: cluster kicks into sonic families, then fill each kit slot by compatibility."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
from scipy.cluster.vq import kmeans2

from . import config as C

XML_UNSAFE = "&<>\""
FOLDER_PREFERENCE = ("DRUMS", "OCTA", "RYTM", "Artists", "MULTISAMPLES", "RECORD", "RESAMPLE", "EXPORTS")
# Fallback pools when a slot's own class has nothing compatible left.
SLOT_FALLBACK = {"rim": ("perc", "snare"), "tom": ("perc",), "shaker": ("hat_closed", "perc"),
                 "noise": ("fx", "hat_open"), "tonal": ("perc", "tom"), "cymbal": ("hat_open",),
                 "clap": ("snare", "rim"), "hat_open": ("cymbal", "hat_closed")}
CHARACTER_WEIGHTS = {"slope": 0.6, "flat_top": 0.6, "crest": 0.6, "bandwidth": 1.0,
                     "attack": 0.8, "rel_length": 0.8, "rel_bright": 0.6, "level": 0.5, "width": 0.5}
COHERENCE_SIGMA = 1.3
# Words in a kick's file name that say nothing about which kick it is.
GENERIC_KICK_WORDS = {"DRUM", "KICK"}
DESCRIPTOR_TOKENS = {"SHRT", "MID", "LNG", "DRK", "BRT", "CRSP", "DIST", "MT", "SM", "A", "B", "C", "D", "E", "F", "G"}


@dataclass(frozen=True)
class Layout:
    """Which rows a kit has, which class fills each one, and what may stand in for or mask what."""
    slots: tuple            # (row name, class), bottom row first; the first one seeds the kit
    fallback: dict          # class -> other classes to draw from when it has nothing compatible left
    masking_groups: tuple   # sets of row names that share a register


AUDIO_LAYOUT = Layout(C.KIT_SLOTS, SLOT_FALLBACK, C.MASKING_GROUPS)
# Rows named after the folder they draw from and never filled from anywhere else.
FOLDER_LAYOUT = Layout(C.FOLDER_KIT_SLOTS, {}, C.FOLDER_MASKING_GROUPS)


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


def _folder_rank(row: dict) -> int:
    return FOLDER_PREFERENCE.index(row["folder"]) if row["folder"] in FOLDER_PREFERENCE else len(FOLDER_PREFERENCE)


def use_folder_classes(rows: list[dict]) -> list[dict]:
    """Class each sample by the subfolder it is filed in, trusting the curator over the audio verdict.

    The audio verdict still vetoes loops that are filed in a one-shot folder. Each sample also gets the `bpm`
    its file name starts with (0 if none), for matching loop rows.
    """
    filed = []
    for r in rows:
        parts = r["path"].split("/")
        if len(parts) < 3 or (r["category"] in C.NOT_ONESHOT_CLASSES and parts[1] not in C.LOOP_FOLDERS):
            continue
        filed.append({**r, "category": parts[1], "slot_fit": 0.5, "hint_agrees": False,
                      "bpm": filename_bpm(parts[-1])})
    return filed


def filename_bpm(file_name: str) -> int:
    """Tempo from a `125_Drum_Loop.wav` style name, or 0 when the name does not start with one."""
    match = re.match(r"(\d{2,3})_", file_name)
    return int(match.group(1)) if match else 0


def _tempo_clash(cand: dict, kit: Kit) -> float:
    """1 if this loop's tempo differs from the tempo the kit's loop rows already settled on, else 0."""
    kit_bpm = next((r["bpm"] for r in kit.rows if r.get("bpm")), 0)
    return float(bool(cand.get("bpm")) and bool(kit_bpm) and cand["bpm"] != kit_bpm)


def usable_oneshots(rows: list[dict], layout: Layout) -> list[dict]:
    """Quality gate + content de-duplication (RYTM mirrors OCTA; keep the preferred folder's copy)."""
    classes = {slot_class for _, slot_class in layout.slots}
    keep: dict[str, dict] = {}
    for r in rows:
        if r.get("error") or r.get("is_silent") or r["category"] not in classes:
            continue
        if any(ch in r["path"] for ch in XML_UNSAFE):   # Deluge's XML reader does not unescape entities
            continue
        limit = C.MAX_SECONDS_BY_CLASS.get(r["category"], C.MAX_ONESHOT_SECONDS)
        is_oneshot = (r["lead_silence_ms"] <= C.MAX_LEAD_SILENCE_MS and r["trimmed_ms"] <= limit * 1000
                      and r["onset_count"] <= 2)
        if r["peak_dbfs"] < C.MIN_PEAK_DBFS or not (is_oneshot or r["category"] in C.LOOP_FOLDERS):
            continue
        prev = keep.get(r["md5"])
        if prev is None or _folder_rank(r) < _folder_rank(prev):
            keep[r["md5"]] = r
    return list(keep.values())


CHARACTER_SOURCES = {
    "slope": lambda r: r["spectral_slope_db_oct"],
    "flat_top": lambda r: np.log1p(r["flat_top_ratio"] * 100),
    "crest": lambda r: -r["crest_db"],
    "bandwidth": lambda r: _clip_log(r["bandwidth_hz"], 500),
    "attack": lambda r: r["attack_body_db"],
    "rel_length": lambda r: _clip_log(r["decay_t40_ms"]),
    "rel_bright": lambda r: _clip_log(r["centroid_hz"], 20),
    "level": lambda r: r["peak_dbfs"],
    "width": lambda r: max(r["width_db"], -40.0),
}


def attach_character(rows: list[dict]) -> None:
    """Add `character` (z-vector relative to the sample's OWN class) and `bands` (7-band shape).

    Every feature is standardised within its class so that "a saturated, long, dark kick" sits
    next to "a saturated, long, dark snare": kit coherence is about where each sample lies among
    its peers, not about kicks and hats sharing absolute numbers.
    """
    cats = np.array([r["category"] for r in rows])
    vectors = np.zeros((len(rows), len(CHARACTER_SOURCES)))
    for cat in set(cats):
        idx = np.nonzero(cats == cat)[0]
        for j, (name, fn) in enumerate(CHARACTER_SOURCES.items()):
            vectors[idx, j] = _z(np.array([fn(rows[i]) for i in idx])) * CHARACTER_WEIGHTS[name]
    for i, r in enumerate(rows):
        r["character"] = vectors[i]
        bands = np.sqrt(np.array([r[f"band_{b}"] for b in C.BAND_NAMES]))
        r["bands"] = bands / (np.linalg.norm(bands) + 1e-9)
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
    words.append("Distorted" if sat > 0.4 else "Saturated" if sat > 0.1 else "Clean" if sat < -0.4 else "Warm")
    p_f0 = pct("f0_hz")
    words.append("Sub" if p_f0 < 0.25 else "Deep" if p_f0 < 0.6 else "Tuned" if p_f0 > 0.85 else "Mid")
    p_len = pct("decay_t40_ms")
    if p_len < 0.25:
        words.append("Tight")
    elif p_len > 0.75:
        words.append("Boomy")
    if pct("bandwidth_hz") < 0.2:
        words.append("Lofi")
    p_cent = pct("centroid_hz")
    if p_cent > 0.8 and "Distorted" not in words:
        words.append("Clicky")
    elif p_cent < 0.2:
        words.append("Dark")
    return " ".join(words)


def _masking(cand: dict, slot: str, kit: Kit, masking_groups: tuple) -> float:
    """Spectral overlap with rows that share this slot's register (0 = no masking)."""
    groups = [g for g in masking_groups if slot in g]
    pen = []
    for row in kit.rows:
        if any(row["slot"] in g for g in groups):
            pen.append(float(np.dot(cand["bands"], row["bands"])))
    # cosine of 7-band shapes is rarely below 0.5 even for distinct sounds; rescale 0.5..1 -> 0..1
    return float(np.clip((np.mean(pen) - 0.5) / 0.5, 0, 1)) if pen else 0.0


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


def _bump_f0(f0: float, lo: float, hi: float) -> float:
    if f0 <= 0:
        return 0.0
    if lo <= f0 <= hi:
        return 1.0
    return float(np.exp(-(np.log2(f0 / (lo if f0 < lo else hi)) / 0.5) ** 2))


def score(cand: dict, slot: str, kit: Kit, uses: dict[str, int], layout: Layout) -> tuple[float, dict]:
    d = np.linalg.norm(cand["character"] - kit.mean_character) if kit.character else 0.0
    coherence = float(np.exp(-(d / COHERENCE_SIGMA) ** 2 / 2))
    masking = _masking(cand, slot, kit, layout.masking_groups)
    pitch = _pitch_relation(cand, kit) if slot in ("TONE", "PRC1") else 0.0
    pack = 0.1 if cand["source"] and cand["source"] == kit.rows[0]["source"] else 0.0
    usage = 0.3 * uses.get(cand["md5"], 0)
    fit = cand.get("slot_fit", 0.5)
    confirmed = 0.15 if cand.get("hint_agrees") else 0.0   # name and audio agree: safer pick
    same_map = -0.5 if cand["folder"] == "MULTISAMPLES" and any(
        r["folder"] == "MULTISAMPLES" and r["path"].rsplit("/", 1)[0] == cand["path"].rsplit("/", 1)[0]
        for r in kit.rows) else 0.0
    register = 0.3 * _bump_f0(cand["f0_hz"], 40, 400) if slot == "TONE" else 0.0  # bass-register stabs
    tempo = C.TEMPO_MISMATCH_PENALTY * _tempo_clash(cand, kit)
    total = (0.8 * fit + 1.0 * coherence - 1.0 * masking + pitch + pack + confirmed + same_map + register - usage
             - tempo)
    return total, {"fit": fit, "coherence": coherence, "masking": masking, "pitch": pitch,
                   "pack": pack, "confirmed": confirmed, "usage": usage, "tempo": tempo}


def seed_counts(cluster_sizes: list[int], max_kits: int | None) -> list[int]:
    """How many kits each kick cluster seeds.

    By default a few per cluster, by its size. With max_kits, seeds are dealt one cluster at a time until that
    many kits are reached or the kicks run out, so every kick family keeps its share.
    """
    if max_kits is None:
        return [min(C.KITS_PER_CLUSTER_MAX, max(1, size // 4), size) for size in cluster_sizes]
    counts = [0] * len(cluster_sizes)
    while sum(counts) < min(max_kits, sum(cluster_sizes)):
        for i, size in enumerate(cluster_sizes):
            if counts[i] < size and sum(counts) < max_kits:
                counts[i] += 1
    return counts


def build_kits(rows: list[dict], layout: Layout = AUDIO_LAYOUT, max_kits: int | None = None) -> list[Kit]:
    pool = usable_oneshots(rows, layout)
    attach_character(pool)
    by_class: dict[str, list[dict]] = {}
    for r in pool:
        by_class.setdefault(r["category"], []).append(r)
    seed_slot, seed_class = layout.slots[0]
    kicks = sorted(by_class.get(seed_class, []), key=lambda r: r["path"])
    if len(kicks) < 2:
        raise RuntimeError("need at least two kicks to build kits")
    clusters = cluster_kicks(kicks, C.KICK_CLUSTERS)
    uses: dict[str, int] = {}
    kits: list[Kit] = []
    cluster_seeds = [[m for m in members if m["folder"] != "MULTISAMPLES"] or members for members in clusters]
    for seeds, n_kits in zip(cluster_seeds, seed_counts([len(s) for s in cluster_seeds], max_kits)):
        for seed in seeds[:n_kits]:
            kit = Kit(name="", family=describe_kick(seed, kicks))
            _add_row(kit, seed, seed_slot, {"fit": seed.get("slot_fit", 0.5)}, uses)
            for slot, cls in layout.slots[1:]:
                chosen = _pick(kit, slot, cls, by_class, uses, layout)
                if chosen is not None:
                    _add_row(kit, *chosen, uses)
            kits.append(kit)
    for i, kit in enumerate(kits, 1):
        kit.name = f"DRC {i:02d} {kit.family}"
    return kits


def kick_title(row: dict) -> str:
    """The seed kick's own word (`BD_DRK_FUNKSTORUNG_MID_2_KSHMR` -> `Funkstorung`), or "" if it has none."""
    tokens = re.split(r"[\W_]+", row["path"].split("/")[-1].rsplit(".", 1)[0])[1:]
    words = [t for t in tokens if t.isalpha() and len(t) >= 3
             and t.upper() not in DESCRIPTOR_TOKENS | GENERIC_KICK_WORDS]
    return words[0].title() if words else ""


def name_kits_by_kick(kits: list[Kit]) -> None:
    """Replace the `DRC NN` numbering with short unique names: the seed kick's word, else its first adjective."""
    taken: dict[str, int] = {}
    for kit in kits:
        base = kick_title(kit.rows[0]) or kit.family.split()[0]
        taken[base] = taken.get(base, 0) + 1
        kit.name = base if taken[base] == 1 else f"{base} {taken[base]}"


def _pick(kit: Kit, slot: str, cls: str, by_class: dict, uses: dict, layout: Layout):
    taken = {r["md5"] for r in kit.rows}
    for pool_cls in (cls, *layout.fallback.get(cls, ())):
        cands = [c for c in by_class.get(pool_cls, []) if c["md5"] not in taken and c.get("slot_fit", 0) >= 0.3]
        if not cands:
            continue
        scored = [(score(c, slot, kit, uses, layout), c) for c in cands]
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
