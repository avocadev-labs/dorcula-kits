"""Kits built from a single sample folder get short unique names from their seed kick."""
from dorcula.curate import Kit, kick_title, name_kits_by_kick


def _kit(kick_path, family):
    return Kit(name="", family=family, rows=[{"path": kick_path}])


def test_kick_title_skips_prefix_descriptors_and_notes():
    assert kick_title({"path": "MYSAMPLES/Kicks/BD_DRK_FUNKSTORUNG_MID_2_KSHMR.wav"}) == "Funkstorung"
    assert kick_title({"path": "MYSAMPLES/Kicks/BD_DRK_SHRT_G#1_4.wav"}) == ""
    assert kick_title({"path": "MYSAMPLES/Kicks/BD_DRUM_SHRT.wav"}) == ""


def test_names_are_short_and_unique():
    kits = [_kit("K/BD_ALIAS_SHRT.wav", "Warm Deep"), _kit("K/BD_ALIAS_MID.wav", "Clean Sub"),
            _kit("K/BD_DRK_B.wav", "Distorted Mid Tight")]
    name_kits_by_kick(kits)
    assert [k.name for k in kits] == ["Alias", "Alias 2", "Distorted"]
