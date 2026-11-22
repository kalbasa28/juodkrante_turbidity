"""Central configuration: paths, station position, QC periods, Earth Engine project."""
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

# Raw data (READ-ONLY, outside the repo)
RAW_ROOT = Path("~/Documents/kursinis/03_data_raw/in_situ_stations").expanduser()
JUODKRANTE_DIR = RAW_ROOT / "Juodkrante_2020-2026_TURBIDITY"
METADATA_DOCX = RAW_ROOT / "Coastal_Station_Data_Metadata.docx"

# Repo outputs
DATA_INTERIM = REPO / "data" / "interim"
DATA_PROCESSED = REPO / "data" / "processed"
FIGURES = REPO / "outputs" / "figures"
for _p in (DATA_INTERIM, DATA_PROCESSED, FIGURES):
    _p.mkdir(parents=True, exist_ok=True)

# Earth Engine
EE_PROJECT = "turbidity-515518"

# Station (approximate, unconfirmed: southern mole of Juodkrantė fishing harbour)
STATION_LAT = 55.5520
STATION_LON = 21.1285

# Provisional satellite sample point (Phase 2, docs/decisions.md D-LOC-1): logged position sits on the
# shoreline/harbour structures; 100 m due east is the nearest point whose 3×3 S2 window is all open water.
SAMPLE_LAT = 55.551998
SAMPLE_LON = 21.130085
ALT_SAMPLE_LAT = 55.551997  # 150 m east, sensitivity check
ALT_SAMPLE_LON = 21.130878

# First-pass QC periods (inclusive dates, UTC). Unconfirmed – awaiting data provider.
PLAUSIBLE_PERIODS = [
    ("2022-06-30", "2023-01-31"),
    ("2023-08-01", "2023-10-31"),
    ("2025-12-01", "2026-09-14"),
]
SUSPECT_PERIODS = [
    ("2020-01-01", "2022-02-28"),  # old station, unit unclear
    ("2023-07-01", "2023-07-31"),  # spike month
    ("2023-11-01", "2025-11-30"),  # rising plateau, fouling/drift?
]
NEW_STATION_START = "2022-06-30"

# In-situ QC thresholds (see docs/decisions.md)
ARTIFACT_FNU = 1000.0  # values above = periodic sensor artifact (flag, keep value)
UNDER_ICE_FNU = 1.0  # values below inside plausible periods -> suspect (sensor under ice, winter 2026)
WIND_MAX_MS = 30.0  # 10-min mean wind above = logger error (335/852/1000 m/s codes; 30–56 m/s glitches next to gaps)
