# Decisions log

Every processing choice with a one-line reason. Feeds the thesis methods chapter.
Status: **provisional** = waiting for confirmation from the data provider (L. Nesteckytė, KU).

## Environment
- **D-ENV-1** Python 3.12, uv, exact pins in `pyproject.toml` + `uv.lock` – reproducibility.
- **D-ENV-2** Earth Engine project `turbidity-515518`; auth via gcloud ADC with only the `earthengine` + `cloud-platform` scopes (2026-11-22) – the default `earthengine authenticate` flow also requests the Drive scope, which Google now blocks for gcloud's default client; Drive is not needed (no Drive exports).

## In-situ parsing (Phase 1)
- **D-IS-1** Turbidity variable: `Turb_ss_Avg` (FNU) for the new station (2022-06-30 →); `Turb_bs` (FBU) ignored – different optical channel; 2024–25 "Secchi" column ignored – derived, not measured.
- **D-IS-2** Old station kept but flagged `suspect`: 2020–21 labelled "Drumstumas, NTU", 2022-01/02 file labelled "Turbidity, FBU" (matches metadata docx); values 120–1000 all year are implausible as NTU. Unit stored as labelled in each file.
- **D-IS-3** Turbidity ≤ 0 → NaN – zeros mean "no data" (sensor off/ice periods are all-zero).
- **D-IS-4** `NaN`/`NAN` strings and other non-numeric cells → NaN; blank trailing rows skipped.
- **D-TZ** (provisional) **New-station logger clock = fixed UTC+3 all year, no DST.** Converted with `time_utc = clock − 3 h`. Evidence: (a) on every DST switch day 2022–2026 the files have exactly 30 evenly spaced 10-min records 01:00–06:00 – no missing spring hour, no repeated autumn hour, no duplicate stamps; (b) correlating diurnal anomalies (minus 24 h rolling mean) of station air temperature and wind speed with ERA5 hourly at the station, the best offset is +3.33 h (air) / +2.67 h (wind), the same in summer and winter and in every year (2.8–3.7 h); (c) the same method applied to the old station (documented UTC) gives +0.00 h, so the method has no bias. Precision ≈ ±0.5 h (broad correlation peak). This contradicts the metadata ("local time with DST"). Script: `src/check_timezone.py`, figure `00_timezone_offset_check.png`.
- **D-TZ-2** Old station 2020–21: UTC (documented and confirmed by D-TZ (c)). Old station 2022-01/02 file: assumed UTC – no air temperature to test; flagged suspect anyway.
- **D-IS-5** Overlapping timestamps between files (year boundaries, 3,683 rows): first file kept. New-station overlaps are identical in value after the UTC+3 conversion (also confirms all new files share one clock). Old 2020/2021 overlap (2020-12-31) differs slightly (median 0.6) – irrelevant, suspect data.
- **D-IS-6** Station wind: 10-min mean > 30 m/s → NaN – error codes (335/852/1000) and isolated 30–56 m/s glitches next to data gaps (p99.9 = 15 m/s). Station wind is secondary; ERA5 will be used for wind.

## In-situ QC (Phase 1)
- **D-QC-1** (provisional) Period flag from the first-pass QC in AGENTS.md: `good` = new station inside 2022-06-30→2023-01-31, 2023-08-01→2023-10-31, 2025-12-01→2026-09-14 and value present; everything else `suspect`; no value → `missing`. Column `qc_reason` says why.
- **D-QC-2** Values **> 1000 FNU → `artifact = True`**, value kept (Rokas' decision 2026-11-22). From 2025-11 on, isolated single readings of ~1170–1250 FNU (and ~1780–1840) appear mostly at minute :40 of every hour (4,994 of 6,552; rest at :20/:30) between neighbours of 0.1–20 FNU – a periodic sensor artifact (wiper cycle / error code?). Excluded from spike statistics, monthly medians and match-up medians.
- **D-QC-3** Values **< 1 FNU inside plausible periods → `suspect`** (reason "likely under ice"). Jan–Mar 2026 has 18 / 65 / 54 % of readings below 1 FNU (many 0.003–0.3) – sensor under ice in the unusually cold 2026 winter (Rokas, 2026-11-22).
- **D-QC-4** Automatic spike flag (separate column `spike`, does not change `qc_flag`): |x − rolling median| > max(5 × 1.4826 × rolling MAD, 5 FNU), centred 3 h window, ≥ 5 values; artifacts excluded. Flags 0.9 % of good values; result insensitive to k = 5–8 and 3–6 h window.

## ERA5 (used so far for the clock check)
- **D-ERA-1** `ECMWF/ERA5/HOURLY` at the station point. `ECMWF/ERA5_LAND/HOURLY` is masked (no values) over the lagoon pixel at the station → ERA5-Land is not usable there.

## Station location (Phase 2)
- **D-LOC-1** (provisional) Logged station position 55.5520 N, 21.1285 E lies on the shoreline / harbour structures: its 3×3 S2 window has NDWI(B3,B8) min −0.5…−0.6 and centre −0.01…0.13 on three clear summer scenes (2022-09-07, 2024-08-29, 2025-09-08) → mixed land/water pixels, unusable. **Satellite sample point = 100 m due east, 55.551998 N, 21.130085 E**: nearest point on an eastward transect whose whole 3×3 window is open water on all three scenes (NDWI min 0.61–0.67, same as water 200 m out). Alternative 150 m east (55.551997 N, 21.130878 E) kept for sensitivity. Script `src/station_location.py`, figure `04_station_location.png`, map `outputs/station_map.html`.
- **D-LOC-2** Extraction window = 3×3 native 10 m pixels (EPSG:32634 grid) centred on the pixel containing the sample point – per plan; 20 m bands are taken on the same grid (each 20 m pixel spans 2×2 of the 10 m grid).
- **D-LOC-3** Water check = NDWI (B3 − B8)/(B3 + B8) > 0.5 across the 3×3 window; JRC GSW occurrence at the logged position is only 54 % (consistent with a shoreline pixel).

## Preliminary contrast check (figure 04b, before Phase 3)
- **D-PRE-1** Quick look only, not the Phase 4 result: L2A, 3×3 **median** (single zero-value pixels seen in 2022 L2A water would bias a mean), Cloud Score+ cs_cdf ≥ 0.8 in the window, good/non-artifact/non-spike in-situ median ±60 min (≥ 3 values), one scene per day (T34UDG preferred over T34UEG duplicate).
- **D-PRE-2** Ice/snow screen: 3×3 median B2 > 0.08 → excluded. Lagoon water here has B2 < 0.06; 2026-03-14 (partly frozen lagoon, B4 = 0.12) passed cloud and in-situ QC (1.15 FNU) and would otherwise be a false "low turbidity" point. Phase 3 needs a proper ice check.

- **D-LOC-4** (preliminary, fig 04c, `src/distance_check.py`) Offshore distance test on 66 clear, ice-free L2A overpasses with good in-situ ±1 h (3×3 medians 100–1000 m due east of the logged position). On average the water is the same out to 1 km (median B4 ratio to 100 m: 0.97–1.03), but single scenes differ ±10–15 % at 250 m and −22…+31 % at 1 km. Spearman ρ with in-situ: B4 0.57 / 0.59 / 0.58 / 0.48 / 0.50 / 0.43 and B5 0.65 / 0.69 / 0.66 / 0.57 / 0.53 / 0.40 at 100 / 150 / 250 / 400 / 600 / 1000 m → the link holds to ~250 m and weakens beyond 400 m. Sample point not changed yet (Rokas to decide).

## Plume exploration (side analysis, not PLAN.md Phase 3; `src/plume_explore.py`, `src/plume_showcase.py`)
- **D-PLUME-1** Scene scan: one daily S2 L2A mosaic per date (2017–2026, 987 days), linked to Cloud Score+; reduceRegion at 120 m over the scan AOI ∩ JRC GSW occurrence ≥ 90 %. `clear_frac` = share of **all** AOI water pixels that are both covered by the swath and cs_cdf ≥ 0.6 (counting uncovered pixels as not clear – otherwise swath slivers ranked top). Candidates need clear_frac ≥ 0.85; the wind figure 11 uses ≥ 0.7.
- **D-PLUME-2** Ice/glint screen: scene dropped when > 2 % of clear water pixels have B2 > 0.08 or median B2 > 0.08 (same B2 limit as D-PRE-2); bright pixels are also masked before percentiles. Zero-reflectance pixels are masked.
- **D-PLUME-3** Bloom vs sediment: BLI = B5 − (B4 + B6)/2 (705 nm red-edge peak of chlorophyll/cyanobacteria). `bli_rel` = BLI p90 / B4 p90 ≥ 0.5 → `bloom_like` (ranked separately, fig 10b). 67 of 164 good scenes are bloom-like, almost all June–September. Threshold set by eye on the contact sheets, not calibrated.
- **D-PLUME-4** Ranking = `spread` = B4 p90 − p10. The p90/p10 ratio was dropped: it rewards dark, clear lagoons (2018-04-08 ranked #372 by ratio, #4 by spread).
- **D-PLUME-5** Plume extraction on a 60 m EPSG:32634 grid: open lagoon = JRC water ≥ 90 %, eroded 2 px (removes river channels and shore pixels), flood-filled from the lagoon centre, cut at 55.70 N. Plume = 8-connected region with **B4 ≥ 0.06** grown from pixels within 5 km of a Nemunas mouth. 0.06 lies between the 2018-04-08 background (lagoon B4 p50 0.045, p75 0.055) and the plume tongue (0.07–0.09). Sensitivity (area km² at 0.05 / 0.06 / 0.07): 2018-04-08 170 / 48 / 28; 2018-04-13 424 / 22 / 7; 2019-04-03 406 / 26 / 10 – 0.05 floods most of the lagoon, so areas are threshold-dependent and are given only as an indication.
- **D-PLUME-6** Mouth positions read by eye off S2 imagery (approximate, ±300 m): Atmata 55.335 N 21.240 E, Pakalnė 55.310 N 21.280 E, Skirvytė 55.260 N 21.270 E.
- **D-PLUME-7** Showcase scenes: 2018-04-08 (clearest turbid Nemunas plume; matches the parallel visual scan), 2018-04-13 (same flood 5 days later, diffuse) and 2019-04-03 as a contrast (turbid band hugging the spit up to Juodkrantė while delta water is clearer → wind resuspension, not a river plume). "Type B" darker river water scenes (e.g. 2017-11-24, 2023-04-02) are not plumes in B4 and were not used.
- **D-PLUME-8** AOI check (fig 10c): the scan AOI contains 0 Baltic Sea pixels and contains the sample point (close to its western edge); it leaves out ~27 km² of lagoon along the spit south of ~55.45 N (456 km² of lagoon inside). Config not changed.
- **D-PLUME-9** Station-vs-wind (fig 11): `st_rel` = S2 B4 at the sample point (3×3 window) / lagoon B4 median, against the 24 h mean ERA5 10 m wind at 55.45 N 21.22 E, 8 sectors of 45°. Correlation only.

## Open questions for the data provider
1. Logger clock: is the new station really on fixed UTC+3 (summer time all year)? (D-TZ)
2. Exact GPS position and depth of the turbidity sensor; open lagoon or harbour basin side? The logged coordinate is on the shoreline – our provisional satellite point is 100 m east (D-LOC-1).
3. Maintenance / cleaning / calibration log 2022–2026 (explains the 2023-11→2025-11 rise and the 2025-12 drop).
4. Meaning and unit of old-station 2020–22 turbidity (NTU vs FBU, 120–1000 range).
5. What are the periodic ~1220 FNU readings at minute :40 since 2025-11 (wiper cycle?)? (D-QC-2)
6. Was the sensor under ice in Jan–Mar 2026? (D-QC-3)
7. 2023-08-01→03 starts at ~160 FNU, decaying – tail of the July 2023 anomaly? Should the plausible period start later?
