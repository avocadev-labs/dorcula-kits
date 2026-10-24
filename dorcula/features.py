"""Per-sample audio analysis. One function, `analyse`, returns a flat dict of features."""
from __future__ import annotations

import hashlib
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from scipy.ndimage import median_filter
from scipy.signal import butter, find_peaks, sosfiltfilt

from . import config as C

EPS = 1e-12


def _db(x: float) -> float:
    return float(20.0 * np.log10(max(x, EPS)))


def _envelope_db(mono: np.ndarray, sr: int) -> tuple[np.ndarray, int]:
    """Peak envelope in dBFS at 1 ms hops; returns (env_db, hop_samples)."""
    hop = max(1, int(sr * C.ENV_HOP_MS / 1000))
    n = len(mono) // hop * hop
    frames = np.abs(mono[:n]).reshape(-1, hop).max(axis=1)
    return 20.0 * np.log10(np.maximum(frames, EPS)), hop


def _trim_bounds(env_db: np.ndarray) -> tuple[int, int]:
    above = np.nonzero(env_db > C.SILENCE_DBFS)[0]
    if above.size == 0:
        return 0, len(env_db)
    return int(above[0]), int(above[-1]) + 1


def _decay_times(env_db: np.ndarray, peak_frame: int) -> dict[str, float]:
    """Milliseconds after the peak until the envelope has dropped 20/40/60 dB."""
    tail = env_db[peak_frame:] - env_db[peak_frame]
    out = {}
    for drop in (20, 40, 60):
        hit = np.nonzero(tail < -drop)[0]
        out[f"decay_t{drop}_ms"] = float(hit[0] if hit.size else len(tail)) * C.ENV_HOP_MS
    return out


def _band_fractions(freqs: np.ndarray, power: np.ndarray) -> dict[str, float]:
    total = power.sum() + EPS
    out = {}
    for name, lo, hi in zip(C.BAND_NAMES, C.BAND_EDGES_HZ[:-1], C.BAND_EDGES_HZ[1:]):
        mask = (freqs >= lo) & (freqs < hi)
        out[f"band_{name}"] = float(power[mask].sum() / total)
    return out


def _spectrum(x: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    """Mean power spectrum over up to 2 s of signal."""
    x = x[: int(2 * sr)]
    n_fft = min(C.N_FFT, max(256, 2 ** int(np.log2(max(len(x), 256)))))
    S = np.abs(librosa.stft(x, n_fft=n_fft, hop_length=n_fft // 4)) ** 2
    return librosa.fft_frequencies(sr=sr, n_fft=n_fft), S.mean(axis=1)


def _noisiness(freqs: np.ndarray, power: np.ndarray, bandwidth_hz: float) -> tuple[float, float]:
    """(flatness, peakiness_db) over the occupied band only, so empty top bins don't fake tonality.

    Flatness: geometric/arithmetic mean of power (1 = white noise). Peakiness: how far the
    sharpest 5% of bins stand above a running median of the dB spectrum — harmonic sounds
    show tall narrow lines (>15 dB), noise shows a smooth ridge (<6 dB).
    """
    m = (freqs >= 30) & (freqs <= max(bandwidth_hz, 2000))
    p = power[m]
    if p.size < 16 or p.max() <= 0:
        return 0.0, 0.0
    p = p + p.max() * 1e-9
    flat = float(np.exp(np.mean(np.log(p))) / p.mean())
    db = 10.0 * np.log10(p)
    resid = db - median_filter(db, size=max(9, p.size // 20), mode="nearest")
    return flat, float(np.percentile(resid, 95))


def _centroid(freqs: np.ndarray, power: np.ndarray) -> float:
    return float((freqs * power).sum() / (power.sum() + EPS))


def _rolloff(freqs: np.ndarray, power: np.ndarray, frac: float) -> float:
    cum = np.cumsum(power) / (power.sum() + EPS)
    return float(freqs[min(int(np.searchsorted(cum, frac)), len(freqs) - 1)])


def _spectral_slope_db_oct(freqs: np.ndarray, power: np.ndarray) -> float:
    """dB per octave between 500 Hz and 8 kHz; shallower = harsher/more distorted."""
    def band_db(lo: float, hi: float) -> float:
        m = (freqs >= lo) & (freqs < hi)
        return 10.0 * np.log10(power[m].mean() + EPS) if m.any() else -120.0
    lo, hi = band_db(400, 700), band_db(6000, 10000)
    return float((hi - lo) / np.log2(8000 / 550))


def _fundamental(x: np.ndarray, sr: int) -> tuple[float, float]:
    """Autocorrelation pitch of a low-passed window. Returns (f0_hz, harmonicity 0..1)."""
    if len(x) < int(sr / C.F0_MIN_HZ) * 2:
        return 0.0, 0.0
    sos = butter(4, C.F0_MAX_HZ, btype="low", fs=sr, output="sos")
    y = sosfiltfilt(sos, x)
    y = y - y.mean()
    if np.abs(y).max() < 1e-5:
        return 0.0, 0.0
    ac = np.correlate(y, y, mode="full")[len(y) - 1:]
    ac = ac / (ac[0] + EPS)
    lag_min, lag_max = int(sr / C.F0_MAX_HZ), min(int(sr / C.F0_MIN_HZ), len(ac) - 2)
    if lag_max <= lag_min:
        return 0.0, 0.0
    seg = ac[lag_min:lag_max]
    # Real periodicity shows as a prominent peak after the autocorrelation has dipped; the tiny
    # ripple the anti-alias filter leaves near lag 0 must not count. Prefer the earliest peak
    # that is nearly as tall as the tallest (avoids sub-octave errors).
    peaks, props = find_peaks(seg, prominence=0.15, height=0.3)
    if peaks.size == 0:
        return _zero_crossing_f0(x, sr)
    tallest = props["peak_heights"].max()
    idx = int(peaks[np.nonzero(props["peak_heights"] >= 0.85 * tallest)[0][0]])
    lag = idx + lag_min
    return float(sr / lag), float(max(0.0, min(1.0, seg[idx])))


def _rms_env_db(x: np.ndarray, sr: int, win_ms: float = 6.0, hop_ms: float = 2.0) -> np.ndarray:
    """Smoothed RMS envelope in dB; immune to the cycle-by-cycle wobble of a 1 ms peak envelope."""
    win, hop = max(2, int(sr * win_ms / 1000)), max(1, int(sr * hop_ms / 1000))
    if len(x) < win:
        return np.array([20.0 * np.log10(np.sqrt((x ** 2).mean()) + EPS)])
    idx = np.arange(0, len(x) - win + 1, hop)[:, None] + np.arange(win)[None, :]
    return 10.0 * np.log10((x[idx] ** 2).mean(axis=1) + EPS)


def _count_hits(x: np.ndarray, sr: int, max_ms: float | None, prominence_db: float, floor_db: float,
                win_ms: float = 6.0) -> int:
    """Number of distinct strikes: envelope peaks separated by a dip of `prominence_db`."""
    seg = x[: int(max_ms * sr / 1000)] if max_ms else x
    env = _rms_env_db(seg, sr, win_ms=win_ms)
    peaks, _ = find_peaks(env, prominence=prominence_db, height=env.max() - floor_db, distance=5)
    return int(max(1, len(peaks)))


def _zero_crossing_f0(x: np.ndarray, sr: int) -> tuple[float, float]:
    """Fallback for pitch-sweeping sub kicks: period from zero crossings of the <300 Hz content.

    Harmonicity is 1 minus the spread of the crossing intervals, so a steady tone scores high and
    a sweep or noise scores low.
    """
    sos = butter(4, 300.0, btype="low", fs=sr, output="sos")
    y = sosfiltfilt(sos, x)
    if np.abs(y).max() < 1e-4:
        return 0.0, 0.0
    crossings = np.nonzero(np.diff(np.signbit(y)))[0]
    if crossings.size < 4:
        return 0.0, 0.0
    periods = np.diff(crossings) * 2 / sr
    f0 = float(1.0 / np.median(periods))
    spread = float(np.std(periods) / (np.mean(periods) + EPS))
    if not (C.F0_MIN_HZ <= f0 <= 300.0):
        return 0.0, 0.0
    return f0, float(np.clip(1.0 - spread, 0.0, 0.8))


def _multi_transients(x: np.ndarray, sr: int) -> int:
    """Strikes within the first 100 ms (claps and flams have several)."""
    return _count_hits(x, sr, 100, prominence_db=6.0, floor_db=14.0)


def _onsets(x: np.ndarray, sr: int) -> int:
    """Strikes over the whole sample; loops and rolls score high, one-shots score 1."""
    # 30 ms window: longer than one cycle of the lowest sub kick, so pitch does not read as strikes
    return _count_hits(x, sr, None, prominence_db=10.0, floor_db=30.0, win_ms=30.0)


def _stereo(y: np.ndarray) -> dict[str, float]:
    if y.shape[1] < 2:
        return {"width_db": -120.0, "lr_correlation": 1.0}
    left, right = y[:, 0], y[:, 1]
    mid, side = (left + right) / 2, (left - right) / 2
    width = 10.0 * np.log10((side ** 2).sum() / ((mid ** 2).sum() + EPS) + EPS)
    if left.std() < EPS or right.std() < EPS:
        corr = 1.0
    else:
        corr = float(np.corrcoef(left, right)[0, 1])
    return {"width_db": float(width), "lr_correlation": corr}


def analyse(path: Path, root: Path) -> dict:
    """Analyse one audio file; never raises — errors are returned in the `error` field."""
    rec: dict = {"path": str(path.relative_to(root)), "folder": path.relative_to(root).parts[0]}
    try:
        info = sf.info(str(path))
        rec.update(sr=info.samplerate, channels=info.channels, subtype=info.subtype,
                   duration_s=float(info.frames / info.samplerate), size_bytes=path.stat().st_size)
        frames = min(info.frames, int(C.MAX_ANALYSIS_SECONDS * info.samplerate))
        y, sr = sf.read(str(path), frames=frames, dtype="float32", always_2d=True)
        rec["md5"] = hashlib.md5(y.tobytes()).hexdigest()
        rec.update(_analyse_signal(y, sr))
        rec["error"] = ""
    except Exception as exc:  # noqa: BLE001 — one bad file must not stop the scan
        rec["error"] = f"{type(exc).__name__}: {exc}"
    return rec


def _analyse_signal(y: np.ndarray, sr: int) -> dict:
    mono = y.mean(axis=1)
    peak = float(np.abs(mono).max())
    if peak < 10 ** (C.SILENCE_DBFS / 20):
        return {"peak_dbfs": _db(peak), "is_silent": True}
    env_db, hop = _envelope_db(mono, sr)
    start_f, end_f = _trim_bounds(env_db)
    x = mono[start_f * hop: end_f * hop]
    peak_f = int(np.argmax(env_db[start_f:end_f]))
    rms = float(np.sqrt((x ** 2).mean() + EPS))
    decay = _decay_times(env_db[start_f:end_f], peak_f)
    freqs, power = _spectrum(x, sr)
    bandwidth = _rolloff(freqs, power, 0.995)
    flat, peakiness = _noisiness(freqs, power, bandwidth)
    attack_len = int(0.02 * sr)
    att_f, att_p = _spectrum(x[: max(attack_len, 256)], sr)
    body = x[int(C.BODY_START_MS * sr / 1000): int(C.BODY_END_MS * sr / 1000)]
    f0, harm = _fundamental(body, sr)
    early_f0, _ = _fundamental(x[int(0.005 * sr): int(0.045 * sr)], sr)
    late_f0, _ = _fundamental(x[int(0.06 * sr): int(0.25 * sr)], sr)
    pitch_drop = 12 * np.log2(early_f0 / late_f0) if early_f0 > 0 and late_f0 > 0 else 0.0
    pk = peak_f * hop
    hit = x[max(0, pk - int(0.002 * sr)): pk + int(0.003 * sr)]
    body_win = x[pk + int(0.02 * sr): pk + int(0.06 * sr)]
    if len(body_win) < 8:                      # sample ends within 60 ms of the hit: a pure click
        body_win = x[pk + int(0.02 * sr):]
    attack_body_db = (_db(np.sqrt((hit ** 2).mean() + EPS)) - _db(np.sqrt((body_win ** 2).mean() + EPS))
                      if len(body_win) > 8 and len(hit) > 8 else 30.0)
    loud = np.abs(x) > 0.1 * peak
    rec = {
        "is_silent": False,
        "peak_dbfs": _db(peak),
        "rms_dbfs": _db(rms),
        "crest_db": _db(peak) - _db(rms),
        "dc_offset": float(mono.mean() / peak),
        "lead_silence_ms": start_f * C.ENV_HOP_MS,
        "trail_silence_ms": (len(env_db) - end_f) * C.ENV_HOP_MS,
        "trimmed_ms": (end_f - start_f) * C.ENV_HOP_MS,
        "attack_ms": peak_f * C.ENV_HOP_MS,
        "attack_body_db": float(attack_body_db),
        "transient_count": _multi_transients(x, sr),
        "onset_count": _onsets(x, sr),
        "clip_ratio": float((np.abs(x) >= 0.999).mean()),
        "flat_top_ratio": float((np.abs(x[loud]) > 0.95 * peak).mean()) if loud.any() else 0.0,
        "centroid_hz": _centroid(freqs, power),
        "attack_centroid_hz": _centroid(att_f, att_p),
        "rolloff85_hz": _rolloff(freqs, power, 0.85),
        "bandwidth_hz": bandwidth,
        "flatness": flat,
        "peakiness_db": peakiness,
        "spectral_slope_db_oct": _spectral_slope_db_oct(freqs, power),
        "f0_hz": f0,
        "harmonicity": harm,
        "pitch_drop_semitones": float(pitch_drop),
    }
    rec.update(decay)
    rec.update(_band_fractions(freqs, power))
    rec.update(_stereo(y))
    return rec
