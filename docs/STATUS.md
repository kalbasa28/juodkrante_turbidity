# Status / handoff (last updated 2026-12-05)

Read this first, then `PLAN.md` (the task) and `docs/decisions.md` (every choice made, with reasons).

## Goal
How many cloud-free Sentinel-2 scenes over the Juodkrantė station coincide with trustworthy in-situ
turbidity? The answer decides between training an own ML model and validating an existing algorithm
(Magrì et al. had 222 match-ups from 31 stations). No model training in this repo.

## Working with Rokas
- Talk in English. Stop and ask about every blocker (auth, data surprises, deviations that change
  results). Don't build workarounds yourself.
- `~/Documents/kursinis/03_data_raw/` is READ-ONLY. Data outputs go in `data/` (gitignored), code in
  `src/`, figures in `outputs/figures/`. Pin dependency versions. Log every choice in
  `docs/decisions.md`. Commit after each phase.

## Environment
- `uv sync`; run modules as `uv run python -m src.<module>`. Python 3.12, exact pins.
- Earth Engine project `turbidity-515518`, auth via gcloud ADC (works now). If it expires, have Rokas run:
  `gcloud auth application-default login --scopes=https://www.googleapis.com/auth/earthengine,https://www.googleapis.com/auth/cloud-platform`
  Plain `earthengine authenticate` fails: Google blocks the Drive scope for gcloud's client.
- `data/` is not in git. If it's missing, regenerate it with `src.parse_juodkrante` (slow first run,
  reads the xlsx files).

## Done
| Phase | What | Code | Outputs |
|---|---|---|---|
| 0 | uv project, config, decisions log | `src/config.py` | – |
| 1 | All station xlsx files → one clean UTC table with QC flags | `src/parse_juodkrante.py` | `data/processed/juodkrante_turbidity.parquet` (329,026 rows; 75,262 good) |
| 1 | Logger clock check vs ERA5 → new station is **fixed UTC+3**, not local time with DST as the metadata says (provisional) | `src/check_timezone.py` | fig 00 |
| 1 | In-situ figures: timeline, monthly median + % missing, plausible-period zoom | `src/plot_insitu.py` | figs 01–03, `data/processed/juodkrante_monthly.csv` |
| 2 | Station location vs S2 grid. The logged coordinate (55.5520 N, 21.1285 E, taken from imagery, not GPS) sits in the harbour entrance → mixed pixels. **Provisional sample point 100 m E: 55.551998 N, 21.130085 E** (alt. 150 m E) | `src/station_location.py` | fig 04, `outputs/station_map.html` (Esri + embedded S2 true/NIR layers) |
| extra | Preliminary contrast check: S2 at low/med/high turbidity on one common stretch, plus scatter of all clear overpasses | `src/turbidity_contrast.py` | fig 04b |
| side | Nemunas plume exploration: scene scan 2017–2026 (sediment vs bloom), showcase of 3 spring scenes, plume metrics, station turbidity vs wind (D-PLUME-1…9). Not Phase 3. | `src/plume_explore.py`, `src/plume_showcase.py` | figs 10, 10b, 10c, 11, 12, `outputs/plume_summary.md`, `data/processed/plume_metrics.csv` |

Preliminary result (fig 04b, L2A only, cs_cdf ≥ 0.8, ±1 h): **74 clear match-ups**. Red B4 and red-edge
B5 rise with turbidity (Spearman ρ 0.54 / 0.62) but with large scatter. Most match-ups are at 5–40 FNU.
Scenes at 1.4 / 10.6 / 94 FNU are clearly different by eye; the high one is a late-summer bloom.
Rokas found this promising. Current lean: validate an existing algorithm (Nechad / Dogliotti),
possibly with a light local calibration, rather than an own ML model. Phase 4 decides.

Plume result (see `outputs/plume_summary.md`): the clearest Nemunas plume (2018-04-08) reaches
~11.5 km from the mouths and stays ~16 km south of the sensor; no selected plume reaches it. Station
water is brighter than the lagoon median mostly under E/SE winds (median ratio 1.3) and close to it
under W/NW winds (1.0) – correlation only, single ERA5 point.

## QC rules already agreed with Rokas (details in decisions.md)
- `qc_flag` = good only for the new station inside the plausible periods (2022-06-30→2023-01-31,
  2023-08-01→10-31, 2025-12-01→2026-09-14).
- Values > 1000 FNU → `artifact=True`, value kept. These are periodic ~1220 FNU readings, mostly at
  minute :40, from 2025-11 on.
- Values < 1 FNU → suspect (sensor under ice, cold winter 2026).
- `spike` is a separate flag. Use good & ~artifact & ~spike for match-ups.
- Ice in S2: 2026-03-14 had a partly frozen lagoon that passed the cloud and in-situ checks. The
  interim screen is 3×3 median B2 > 0.08 → excluded. Phase 3 needs a proper ice check.
- Use the 3×3 **median** (scattered zero-value pixels in 2022 L2A).

## Next (not started)
1. **Phase 3**, scene inventory 2017-01-01→2026-09-14:
   - L1C `COPERNICUS/S2_HARMONIZED` + L2A `COPERNICUS/S2_SR_HARMONIZED`.
   - Cloud Score+ cs_cdf at the point + 3×3 mean, clear if ≥ 0.6.
   - Ice/snow check. Dedupe the T34UDG/T34UEG tile duplicates (one per day).
   - Outputs: `data/processed/s2_scene_inventory.csv`, figs 05–06.
   - `src/turbidity_contrast.py` (`window_geom`, `candidates`) is a starting point.
2. **Phase 4**, match-ups:
   - ±1 h median of ≥ 3 values; sensitivity ±30 min / ±1 h / ±3 h, plus 100 m vs 150 m point.
   - Bands B1–B8A, B11, B12, 3×3 median + std, L1C and L2A.
   - Outputs: `matchups.csv`, figs 07 funnel, 08 scatter (B4, B5, B4/B3), 09 thumbnails.
3. **Phase 5** (optional): ERA5 wind (`ECMWF/ERA5/HOURLY`; ERA5-Land is masked over the lagoon).
   Fig 10, plus wind at match-ups.
4. **Phase 6**: `outputs/summary.md` with key numbers, figures, open questions, recommendation.

Rokas said it's fine to run Phases 3–6 without stopping, except for real contradictions.

## Open questions for Laura (data provider)
Listed at the end of `docs/decisions.md`:
- sensor GPS/depth and which side of the mole;
- logger clock;
- calibration/maintenance log;
- old-station units;
- the :40 artifact;
- ice;
- start of the 2023-08 plausible period.

Station position, clock offset and periods are config values in `src/config.py`. If Laura answers,
change them there and rerun.
