"""Synthetic-signal sanity checks for the feature extractor and classifier."""
import numpy as np

from dorcula.classify import class_scores, filename_hint
from dorcula.features import _analyse_signal

SR = 44100


def _env(n, tau):
    return np.exp(-np.arange(n) / (tau * SR))


def synth_kick():
    n = int(0.6 * SR)
    t = np.arange(n) / SR
    f = 50 + 120 * np.exp(-t / 0.02)
    return (np.sin(2 * np.pi * np.cumsum(f) / SR) * _env(n, 0.18)).astype(np.float32)[:, None]


def synth_hat(length_s):
    rng = np.random.default_rng(0)
    n = int(length_s * SR)
    noise = rng.standard_normal(n)
    hp = np.convolve(noise, [1, -0.95], mode="same")  # crude high-pass
    return (0.5 * hp / np.abs(hp).max() * _env(n, length_s / 4)).astype(np.float32)[:, None]


def test_kick_is_kick():
    f = _analyse_signal(synth_kick(), SR)
    s = class_scores(f)
    assert max(s, key=s.get) == "kick", s
    assert 40 < f["f0_hz"] < 70


def test_closed_hat_and_open_hat():
    s_c = class_scores(_analyse_signal(synth_hat(0.08), SR))
    s_o = class_scores(_analyse_signal(synth_hat(0.9), SR))
    assert max(s_c, key=s_c.get) == "hat_closed", s_c
    assert max(s_o, key=s_o.get) == "hat_open", s_o


def test_filename_hints():
    assert filename_hint("OCTA/BD_DRK_ALIAS_SHRT_KSHMR.wav") == "kick"
    assert filename_hint("DRUMS/HatC/Closed Hat 1.wav") == "hat_closed"
    assert filename_hint("OCTA/090_LUN_Coff.wav") == "loop"
    assert filename_hint("Artists/Totems/PAD-LosAngeles92.wav") == "tonal"
    assert filename_hint("Artists/X/Mystery.wav") == ""
