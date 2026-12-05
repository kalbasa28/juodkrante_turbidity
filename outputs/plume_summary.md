# Nemunas plume exploration – summary (2026-12-05)

Side analysis. It is not PLAN.md Phase 3. The choices are logged as D-PLUME-1…9 in `docs/decisions.md`.
The code is in `src/plume_explore.py` (scene scan, figs 10, 10b, 11) and `src/plume_showcase.py`
(figs 10c and 12, `data/processed/plume_metrics.csv`).

## What was done
- **Scan of all Sentinel-2 L2A days, 2017–2026.**
  - 987 daily mosaics were scanned over the lagoon AOI.
  - 164 of them are ≥ 85 % clear and free of ice.
  - Each scene is classed as sediment-like or bloom-like with a red-edge bloom index (D-PLUME-3). 67 of the 164 are bloom-like, almost all in summer.
  - The two kinds are ranked separately: fig 10 for sediment, fig 10b for bloom. Each candidate also has its own image in `outputs/figures/plume/`.
- **AOI check (fig 10c).**
  - The AOI contains no Baltic Sea pixels.
  - It contains the sensor sample point, close to its western edge.
  - It leaves out ~27 km² of lagoon along the spit south of ~55.45 N.
- **Showcase (fig 12).**
  - Three spring scenes are shown, each in true colour and as a B4 map.
  - Each map marks the Nemunas mouths and the sensor, with the 24 h ERA5 wind arrow and the plume outline.

## Chosen scenes and plume metrics
The plume is the area with B4 ≥ 0.06 that is connected to a mouth (D-PLUME-5).

| Scene | Type | Wind (24 h, from) | Plume area | Main direction from Atmata | Max dist. from mouths | Closest to sensor |
|---|---|---|---|---|---|---|
| **2018-04-08** | Turbid Nemunas plume, clearest case | SSE 5.4 m/s | 48 km² | W (277°), tongue bending NW along the spit | 11.5 km | 16.2 km |
| 2018-04-13 | Same flood, 5 days later, diffuse | E 6.9 m/s | 22 km² | S (190°) | 8.9 km | 22.4 km |
| 2019-04-03 | Contrast: wind-mixed band along the spit; delta water is clearer | SE 8.0 m/s | 26 km² | S (189°) | 6.8 km | 24.0 km |

- **Threshold sensitivity.** Plume area at B4 thresholds of 0.05 / 0.06 / 0.07:

  | Scene | 0.05 | 0.06 | 0.07 |
  |---|---|---|---|
  | 2018-04-08 | 170 km² | 48 km² | 28 km² |
  | 2018-04-13 | 424 km² | 22 km² | 7 km² |
  | 2019-04-03 | 406 km² | 26 km² | 10 km² |

  The areas are only an indication. At 0.05 the "plume" covers most of the lagoon.
- **2018-04-08 has a second bright lobe.** The lobe lies at 55.45–55.52 N, NE of the plume and toward the sensor. At 0.06 it is not connected to the mouths, so it is not counted as plume. In all, 81 km² of open lagoon is above 0.06 on that day. The nearest such pixel is ~1 km from the sensor, but the water at the sensor itself is clear (B4 0.036).
- **How the plume moves with the wind.**
  - On 2018-04-08 the wind was from SSE, and the plume went W/NW from Atmata into the central lagoon.
  - Five days later the wind had turned to E. The plume was smaller and lay S/SW of the mouths.
- **2019-04-03 is not a river plume.** Turbid water lies along the whole spit, including Juodkrantė (station B4 0.085 vs lagoon median 0.063), while the water at the delta is clearer. This looks like resuspension by wind, not river input.

## Does turbid water reach the Juodkrantė sensor, and under which winds?
**The Nemunas plume itself does not reach the sensor in any of the chosen scenes.** Even the clearest plume stops ~16 km short of it.
The sensor water is still often more turbid than the rest of the lagoon, and that depends on the wind direction.

**Data and measure (fig 11).**
- 179 clear (≥ 70 %), ice-free scenes.
- `st_rel` = S2 B4 at the sensor point divided by the lagoon median B4.
- Wind = ERA5 10 m wind, 24 h mean, giving the direction it blows *from*.

| Wind from | n | median st_rel | share > 1 | share > 1.2 | median speed (m/s) |
|---|---|---|---|---|---|
| N  | 21 | 1.15 | 86 % | 43 % | 2.8 |
| NE | 23 | 1.23 | 87 % | 57 % | 3.3 |
| **E**  | 21 | **1.33** | 100 % | **81 %** | 3.8 |
| **SE** | 31 | **1.29** | 97 % | **71 %** | 4.2 |
| S  | 12 | 1.25 | 75 % | 58 % | 3.3 |
| SW | 15 | 1.22 | 87 % | 53 % | 3.4 |
| W  | 32 | 1.02 | 53 % | 28 % | 3.9 |
| NW | 24 | 1.00 | 50 % | 33 % | 3.9 |

- **E/SE winds:** the sensor water is ~30 % brighter in B4 than the lagoon median. These winds blow across the lagoon toward the spit.
- **W/NW winds:** the sensor water is about the same as the lagoon. These winds blow off the spit.
- **Robustness:** the pattern holds when bloom-like scenes are removed (n = 109: E 1.37, SE 1.34, W 0.99, NW 0.99). With wind ≥ 5 m/s only 44 scenes remain and the sectors are small, but the E/SE vs W/NW split stays.
- **Interpretation:** turbid water piles up on the downwind (spit) shore, or the water there is stirred up, rather than a plume travelling ~20 km north from the delta.

## Caveats
- **Correlation only.** No currents, no transport model, and one snapshot per day around 09:50 UTC.
- **Wind is a single ERA5 point** (lagoon centre, ~25 km grid). It is not the station wind and does not resolve local effects.
- **The station is near the shore.** Even at the 100 m point, bottom reflectance, shallow resuspension and harbour influence can raise B4 there. The baseline st_rel is > 1 in most sectors, so read the *difference between sectors*, not the absolute values.
- **The B4 threshold (0.06) and the bloom index threshold (0.5) were set by eye.** Areas depend strongly on the threshold.
- **The mouth positions are approximate** (±300 m).
- **This is reflectance, not turbidity in FNU.** No algorithm is applied; that is Phase 4.

## Figures
- `outputs/figures/10_plume_candidates.png`: top 24 sediment-like scenes.
- `outputs/figures/10b_bloom_candidates.png`: top 12 bloom-like scenes.
- `outputs/figures/10c_aoi_check.png`: AOI vs sea, lagoon and sample point.
- `outputs/figures/11_station_vs_wind.png`: station/lagoon B4 ratio vs wind direction.
- `outputs/figures/12_plume_showcase.png`: the three chosen scenes with plume outlines.
- `outputs/figures/plume/<date>.png`: one image per candidate.

## Open questions
- Should the B4 threshold be tied to in-situ FNU once Phase 4 gives a calibration?
- Is it worth a second sensor point further offshore (e.g. 400 m) to separate shore effects from lagoon water (see D-LOC-4)?
- Should the Type B scenes (dark river water, e.g. 2017-11-24, 2023-04-02) be looked at with another band (CDOM, B2/B3 ratio)?
