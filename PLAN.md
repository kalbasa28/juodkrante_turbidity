# PLAN.md – Juodkrantė turbidity: first data pipeline

Instructions for the coding agent working in this repo (`~/Repos/juodkrante_turbidity`).
Owner: Rokas (bachelor coursework, VU MIF). Talk to him in English.

## Goal of this round
Answer one question with numbers and pictures:
**How many cloud-free Sentinel-2 scenes over the Juodkrantė station coincide with trustworthy in-situ turbidity measurements?**
That count decides whether Model 1 is our own ML regression (enough match-ups) or an existing
turbidity algorithm that the in-situ data only validates (too few). Do not train any models yet.

Every phase must end with **figures saved to `outputs/figures/`** that Rokas can open and check.

## Context – read before writing code
Project folder (on the same Mac): `~/Documents/kursinis/`
- `AGENTS.md` – project briefing, agreed 8-step plan, data pitfalls. **Read fully first.**
- `README.md` – file index + first-pass data-quality table for Juodkrantė turbidity.
- `03_data_raw/in_situ_stations/Coastal_Station_Data_Metadata.docx` – parameters, units, time zones per station/period. Read before parsing.
- `03_data_raw/in_situ_stations/Juodkrante_2020-2026_TURBIDITY/` – **the only turbidity ground truth** (10-min data):
  - `Automatinės stoties hidro duomenys Juodkrantė 2020 metai.xlsx`, `... 2021 metai.xlsx` (old station; `meteo` files hold wind incl. direction)
  - `Juodkrantė 2022_Table10min_2022-01-01-2022-02-28_sena_stotis.xlsx` (old station)
  - `Juodkrantė_2022_Table10min_2022-06-30-2022-12-31.xlsx` (new station from here on)
  - `2023_Juodkrantė.xlsx`
  - `Juodkrante_2024-01-01_2025-01-01_Table10min.xlsx`
  - `Juodkrante_2025_Table10min.xlsx`
  - `Juodkrantė_Table10min_2026-01-01_2026-09-14.xlsx`
- `01_literature/core_papers/` – Magrì et al. 2023 (ML turbidity from S2 L1C: band choice, match-up window, model setup) is the template for later Model 1. Text extracts fine with `pdftotext`.
- `02_code_refs/` – reference only; do **not** reuse its `env.yaml`.

Hard rules:
- `~/Documents/kursinis/03_data_raw/` is **read-only**. Read from it by path; never copy raw files into this repo or modify them.
- Data outputs go to `data/` (gitignored). Code in `src/`, notebooks in `notebooks/`, figures in `outputs/figures/` (figures may be committed).
- Pin dependency versions (`pyproject.toml` with uv, or `requirements.txt`). Python 3.11+.
- Log every choice (thresholds, buffers, time windows, QC rules) in `docs/decisions.md` with a one-line reason – it feeds the thesis methods chapter.
- Commit after each phase with a clear message.

## Key facts about the in-situ data (from AGENTS.md – verify, don't trust blindly)
- Use `Turb_ss_Avg` (FNU) from the new station (2022-06-30 onward). `Turb_bs` is FBU, a different channel. The 2024–25 "Secchi" column is derived – ignore.
- Zeros in turbidity = no data → NaN. Wind speed has error values (335, 852, 1000 m/s) → NaN.
- Time zones: 2020–21 Juodkrantė files are UTC; the rest are Lithuanian local time **with DST** (per metadata). Convert everything to UTC. Check the DST switch days for duplicated/missing hours to confirm.
- Header layouts vary: 0–6 preamble rows, English + Lithuanian header rows, `NaN`/`NAN` strings, column names change between years. Each xlsx takes ~30–60 s to read – cache to parquet.
- First-pass QC (unconfirmed, waiting on the data provider):
  - plausible: 2022-06-30→2023-01-31, 2023-08-01→2023-10-31, 2025-12-01→2026-09-14
  - suspect: 2020-01→2022-02 (old station, 180–800 "NTU"), 2023-07 spike, 2023-11→2025-11 (rises to ~350–400 FNU, plateau → fouling/drift)
  - off/zeros: 2023-02→2023-06; gap: 2022-03→2022-06-29
- Station position (approximate, unconfirmed): southern mole of the Juodkrantė fishing harbour, ≈ **55.5520 N, 21.1285 E**. It may sit on land or in the harbour basin at 10–20 m pixels – see Phase 2.

## Phase 0 – Setup (short)
1. Project skeleton: `src/`, `notebooks/`, `data/{interim,processed}/`, `outputs/figures/`, `docs/decisions.md`, add `data/` to `.gitignore`.
2. Dependencies: pandas, openpyxl, pyarrow, numpy, matplotlib, earthengine-api, geemap or folium, xarray (later).
3. `src/config.py` with the raw-data root path (`~/Documents/kursinis/03_data_raw/in_situ_stations`), station coordinates, plausible periods.
4. **Earth Engine auth needs Rokas:** stop and ask him to run `earthengine authenticate` and give you his Google Cloud project ID (registered for non-commercial use). Do Phase 1 while waiting.

## Phase 1 – Parse Juodkrantė turbidity → one clean UTC table
- `src/parse_juodkrante.py`: read all files above → `data/processed/juodkrante_turbidity.parquet`
  with columns `time_utc, turbidity, unit, sensor (old/new), qc_flag, source_file`.
- `qc_flag`: `good` (in plausible periods, value > 0), `suspect` (suspect periods), `missing`. Also add a simple automatic spike flag (e.g. rolling-median deviation) but keep it separate from the period flag.
- Keep the old-station 2020–22 values but flag them `suspect` – their unit is unclear.
- Also save wind speed from the same files if it's easy (same parsing); wind direction is not needed from stations.

**Figures:**
- `01_turbidity_timeline.png` – full 2020–2026 series, coloured by `qc_flag`, plausible periods shaded.
- `02_turbidity_monthly_median.png` – monthly median + % missing per month (reproduces the README table – check it matches).
- `03_turbidity_plausible_zoom.png` – one panel per plausible period.

## Phase 2 – Station location check (Earth Engine)
- Show the station point on 2–3 clear Sentinel-2 true-colour scenes (summer) with the 10 m pixel grid / a 30 m and 60 m buffer drawn.
- If the point is on land or inside the harbour basin, propose a nearby **open-lagoon** sample point (e.g. 50–150 m offshore from the mole) and log it in `docs/decisions.md` as provisional until the data provider confirms the GPS position.

**Figure:** `04_station_location.png` (and an interactive `outputs/station_map.html` via folium/geemap).

## Phase 3 – Sentinel-2 scene inventory over the station
- Collections: `COPERNICUS/S2_HARMONIZED` (L1C) and `COPERNICUS/S2_SR_HARMONIZED` (L2A), 2017-01-01 → 2026-09-14. Link `GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED` for cloud masking.
- For every scene intersecting the sample point: acquisition time (UTC), tile, L1C/L2A available, Cloud Score+ `cs_cdf` at the point and the mean over a 3×3 (30 m) window, a "clear" flag (start with `cs_cdf ≥ 0.6`; log threshold), and a rough ice/snow check (e.g. NDSI or month filter, logged).
- Save `data/processed/s2_scene_inventory.csv`.

**Figures:**
- `05_s2_scenes_timeline.png` – all scenes vs clear scenes over time, with the in-situ plausible periods shaded behind.
- `06_s2_clear_per_month.png` – clear scenes per year/month (shows seasonality and ice).

## Phase 4 – Match-ups (the main result)
- For each clear scene, find in-situ turbidity within **±1 h** of overpass (median of 10-min values; require ≥ 3 values). Run a sensitivity table for ±30 min, ±1 h, ±3 h.
- Extract band values (B1–B8A, B11, B12; both L1C and L2A) as the 3×3 median at the sample point; keep the std too.
- Save `data/processed/matchups.csv` with QC flag of the in-situ value.
- Report counts: all scenes → clear → clear & in-situ available → clear & `good` in-situ, per window size and per plausible period.

**Figures:**
- `07_matchup_counts.png` – funnel/bar chart of the counts above.
- `08_matchup_scatter.png` – turbidity vs red (B4), red-edge (B5) and B4/B3 ratio, L1C and L2A, good vs suspect marked. Just to eyeball whether a relationship exists – no fitting beyond a simple trend line.
- `09_matchup_thumbnails.png` – grid of true-colour chips (~2 km) of each good match-up with the point marked and the turbidity value in the title.

## Phase 5 – Wind (optional, if time allows)
- ERA5 hourly (`ECMWF/ERA5/HOURLY`) u10/v10 at the station point for the plausible periods; compute speed + direction. Check ERA5-Land coverage over the lagoon before preferring it (land model; may lag ~3 months).
- **Figure:** `10_wind_rose.png` per plausible period; add wind speed/direction at match-up times to `matchups.csv`.

## Phase 6 – Summary for Rokas
`outputs/summary.md` (or `notebooks/00_summary.ipynb` executed): the key numbers, all figures inline, the decisions made, open questions for the data provider (station GPS/depth, calibration log, meaning of 2020–22 values, time zones). End with a one-paragraph recommendation: own ML model vs existing algorithm + validation, based on the match-up count (Magrì et al. had 222 match-ups from 31 stations for reference).

## When to stop and ask Rokas
- Earth Engine credentials / project ID.
- Anything in the data that contradicts the facts above (units, time zones, periods).
- Before deviating from this plan in a way that changes the result (e.g. different sensor, dropping L1C).
