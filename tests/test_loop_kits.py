"""A tempo at the start of the file name makes a loop; a loop kit holds one tempo."""
from dorcula import config as C
from dorcula.loop_kits import build_loop_kits, deal_into_kits, filename_bpm, tempo_groups


def _loop(bpm, folder, i):
    return {"path": f"MYSAMPLES/{folder}/{bpm}_Loop_{i}.wav"}


def test_tempo_prefix_decides_loop_or_one_shot():
    assert filename_bpm("MYSAMPLES/Drum Loops/125_Drum_Top.wav") == 125
    assert filename_bpm("MYSAMPLES/Kicks/BD_DIST_909_SHRT.wav") == 0
    assert filename_bpm("MYSAMPLES/Fills/FILL_PERC_Fbtd_128_11.wav") == 0


def test_common_tempos_get_their_own_group_and_rare_ones_share_a_range():
    loops = [_loop(125, "Drum Loops", i) for i in range(C.LOOP_TEMPO_MIN_FILES)] + [_loop(61, "Percussion", 0),
                                                                                  _loop(88, "Hats", 0)]
    groups = tempo_groups(loops)
    assert [(name, len(rows)) for name, rows in groups] == [("125 BPM", C.LOOP_TEMPO_MIN_FILES), ("Slow Loops", 2)]


def test_a_big_group_is_split_evenly_and_keeps_every_loop():
    loops = [_loop(125, "Drum Loops", i) for i in range(30)] + [_loop(125, "Percussion", i) for i in range(5)]
    kits = deal_into_kits(loops, 16)
    assert sorted(len(k) for k in kits) == [11, 12, 12]
    assert sum(len(k) for k in kits) == 35


def test_loop_kits_are_named_by_tempo_and_rows_by_folder():
    loops = [_loop(140, "Drum Loops", i) for i in range(5)] + [_loop(140, "FX", 0), {"path": "MYSAMPLES/Kicks/BD_X.wav"},
                                                               _loop(140, "Breaks and Grooves", "B&S")]
    kits = build_loop_kits(loops)
    assert [k.name for k in kits] == ["140 BPM"]
    assert [r["slot"] for r in kits[0].rows] == ["DRM1", "DRM2", "DRM3", "DRM4", "DRM5", "FX1"]
