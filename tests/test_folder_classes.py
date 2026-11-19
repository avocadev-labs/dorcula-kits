"""From a curated folder, a sample's class is the subfolder it is filed in - never the audio guess."""
from dorcula.curate import FOLDER_LAYOUT, Kit, _tempo_clash, filename_bpm, use_folder_classes


def _row(path, audio_class):
    return {"path": path, "category": audio_class}


def test_folder_overrides_the_audio_verdict():
    filed = use_folder_classes([_row("MYSAMPLES/Claps/CP_X.wav", "snare")])
    assert [r["category"] for r in filed] == ["Claps"]


def test_loops_and_unfiled_samples_are_left_out():
    filed = use_folder_classes([_row("MYSAMPLES/Kicks/125_Kick_Loop.wav", "loop"), _row("MYSAMPLES/loose.wav", "kick")])
    assert filed == []


def test_loops_stay_in_loop_folders_with_their_tempo():
    filed = use_folder_classes([_row("MYSAMPLES/Drum Loops/125_Drum_Top.wav", "loop")])
    assert [(r["category"], r["bpm"]) for r in filed] == [("Drum Loops", 125)]
    assert filename_bpm("BD_909_SHRT.wav") == 0


def test_loop_rows_are_held_to_the_kit_tempo():
    kit = Kit(name="", family="", rows=[{"bpm": 0}, {"bpm": 125}])
    assert _tempo_clash({"bpm": 140}, kit) == 1.0
    assert _tempo_clash({"bpm": 125}, kit) == 0.0
    assert _tempo_clash({"bpm": 0}, kit) == 0.0


def test_no_row_borrows_from_another_folder():
    assert FOLDER_LAYOUT.fallback == {}
    assert dict(FOLDER_LAYOUT.slots)["SNAR"] == "Snares"
