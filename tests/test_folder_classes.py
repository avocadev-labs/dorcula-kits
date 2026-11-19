"""From a curated folder, a sample's class is the subfolder it is filed in - never the audio guess."""
from dorcula.curate import FOLDER_LAYOUT, use_folder_classes


def _row(path, audio_class):
    return {"path": path, "category": audio_class}


def test_folder_overrides_the_audio_verdict():
    filed = use_folder_classes([_row("MYSAMPLES/Claps/CP_X.wav", "snare")])
    assert [r["category"] for r in filed] == ["Claps"]


def test_loops_and_unfiled_samples_are_left_out():
    filed = use_folder_classes([_row("MYSAMPLES/Kicks/125_Kick_Loop.wav", "loop"), _row("MYSAMPLES/loose.wav", "kick")])
    assert filed == []


def test_no_row_borrows_from_another_folder():
    assert FOLDER_LAYOUT.fallback == {}
    assert dict(FOLDER_LAYOUT.slots)["SNAR"] == "Snares"
