"""Tunable constants: paths, analysis windows, classification bands, kit layout."""
from pathlib import Path

CARD_ROOT = Path("/Volumes/DELUGE CARD")
SAMPLES_DIR = CARD_ROOT / "SAMPLES"
KITS_OUT_DIR = CARD_ROOT / "KITS" / "DORCULA"
# Single-cycle waveforms, not drum material; scanned for metadata only.
EXCLUDED_FOLDERS = {"Wavetables"}
AUDIO_EXTENSIONS = {".wav", ".aif", ".aiff"}
PROJECT_OUT = Path(__file__).resolve().parent.parent / "out"

# Analysis
MAX_ANALYSIS_SECONDS = 10.0       # long pads are analysed on their head only
SILENCE_DBFS = -60.0              # below this = dead air (matches user's "trim" rule)
ENV_HOP_MS = 1.0
N_FFT = 2048
BODY_START_MS = 15                # skip the click when estimating fundamental
BODY_END_MS = 200
F0_MIN_HZ, F0_MAX_HZ = 30.0, 1500.0
BAND_EDGES_HZ = (0, 60, 150, 400, 1500, 5000, 10000, 24000)
BAND_NAMES = ("sub", "low", "lowmid", "mid", "himid", "high", "air")

# Classification
DRUM_CLASSES = (
    "kick", "snare", "clap", "hat_closed", "hat_open", "tom", "rim",
    "cymbal", "shaker", "perc", "noise", "fx", "tonal", "loop", "texture",
)
CONFIDENT_MARGIN = 0.20           # audio verdict wins over filename hint above this

# Curation — Deluge kit rows, bottom row first.
KIT_SLOTS = (
    ("KICK", "kick"),
    ("SNAR", "snare"),
    ("CLAP", "clap"),
    ("RIM", "rim"),
    ("HATC", "hat_closed"),
    ("HATO", "hat_open"),
    ("PRC1", "tom"),
    ("PRC2", "perc"),
    ("PRC3", "shaker"),
    ("CYMB", "cymbal"),
    ("NOIZ", "noise"),
    ("TONE", "tonal"),
)
# Slots sharing a register: overlapping spectra there is masking, not layering.
MASKING_GROUPS = (
    {"SNAR", "CLAP", "RIM"},
    {"PRC1", "PRC2", "PRC3"},
    {"HATC", "PRC3", "NOIZ"},
    {"KICK", "PRC1", "TONE"},
)
# Kits built from one curated folder (--source). A file whose name starts with a tempo is a loop and goes to the
# loop kits; everything else is a one-shot. Every one-shot row draws only from the subfolder that names its kind,
# so a row's label is always true. A row whose subfolder has no usable one-shot is left out of the kit.
FOLDER_KIT_SLOTS = (
    ("KICK", "Kicks"),
    ("SNAR", "Snares"),
    ("CLAP", "Claps"),
    ("HATC", "Closed Hats"),
    ("HATO", "Open Hats"),
    ("SHKR", "Shakers"),
    ("PERC", "Percussion"),
    ("METL", "Metal Hits"),
    ("RIDE", "Rides"),
    ("CRSH", "Crashes"),
    ("VOX", "Vocals"),
    ("REC", "Recordings"),
    ("FILL", "Fills"),
    ("BRK", "Breaks and Grooves"),
    ("MULT", "Multisamples"),
    ("REVW", "To Review"),
)
FOLDER_MASKING_GROUPS = (
    {"SNAR", "CLAP"},
    {"PERC", "METL"},
    {"HATC", "SHKR"},
    {"HATO", "RIDE", "CRSH"},
)
# Loop kits: one tempo per kit. Tempos with fewer loops than this share a kit with the rest of their range.
LOOP_TEMPO_MIN_FILES = 6
LOOP_TEMPO_RANGES = (("Slow Loops", 0, 100), ("Mid Loops", 100, 135), ("Fast Loops", 135, 1000))
LOOP_KIT_ROWS = 16
LOOP_KITS_FOLDER = "LOOPS"
LOOP_ROW_LABELS = {"Drum Loops": "DRM", "Percussion": "PRC", "Breaks and Grooves": "BRK", "Hats": "HAT",
                   "Melodic": "MEL", "To Review": "REV", "Claps": "CLP", "Snares": "SNR", "FX": "FX"}
KICK_CLUSTERS = 7
KITS_PER_CLUSTER_MAX = 3
MIN_PEAK_DBFS = -18.0
MAX_LEAD_SILENCE_MS = 40.0
MAX_ONESHOT_SECONDS = 4.0
MAX_CYMBAL_SECONDS = 7.0
MAX_TONAL_SECONDS = 3.0
MAX_SECONDS_BY_CLASS = {"cymbal": MAX_CYMBAL_SECONDS, "noise": MAX_CYMBAL_SECONDS, "tonal": MAX_TONAL_SECONDS,
                        "Crashes": MAX_CYMBAL_SECONDS, "Rides": MAX_CYMBAL_SECONDS}
ROW_VOLUME_HEX = "0x50000000"     # factory kit drum default
