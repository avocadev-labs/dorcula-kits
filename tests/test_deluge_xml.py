"""The generated kit XML must keep the factory structure and point at card-relative paths."""
import numpy as np

from dorcula.curate import Kit
from dorcula.deluge_xml import kit_xml, safe_filename


def _row(slot, path, lead=0.0, trimmed=400.0):
    return {"slot": slot, "path": path, "lead_silence_ms": lead, "trimmed_ms": trimmed, "score_parts": {}}


def test_kit_xml_structure():
    kit = Kit(name="DRC 01 Test", family="Test", rows=[_row("KICK", "OCTA/BD_X.wav", 12.0, 500.0),
                                                       _row("SNAR", "DRUMS/Snare/S.wav")],
              character=[np.zeros(3), np.zeros(3)])
    xml = kit_xml(kit)
    assert xml.count("<sound>") == 2 and xml.count("</sound>") == 2
    assert "<fileName>SAMPLES/OCTA/BD_X.wav</fileName>" in xml
    assert "<startMilliseconds>12</startMilliseconds>" in xml
    assert "<endMilliseconds>513</endMilliseconds>" in xml
    assert xml.strip().endswith("</kit>")
    assert "{" not in xml


def test_safe_filename():
    assert safe_filename("DRC 01 Saturated Deep/Tight") == "DRC 01 Saturated DeepTight.XML"
