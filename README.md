# juodkrante_turbidity

Data pipeline: Juodkrantė in-situ turbidity (KU coastal station) × Sentinel-2 match-ups.
Plan: `PLAN.md`. Every processing choice: `docs/decisions.md`. **Current status / handoff: `docs/STATUS.md`.**

Raw data are read (read-only) from `~/Documents/kursinis/03_data_raw/in_situ_stations/` (see `src/config.py`).

```bash
uv sync
uv run python -m src.parse_juodkrante      # -> data/processed/juodkrante_turbidity.parquet
uv run python -m src.check_timezone        # logger clock check vs ERA5 (needs Earth Engine)
uv run python -m src.plot_insitu           # figures 01–03
```

Earth Engine: project `turbidity-515518`, auth via
`gcloud auth application-default login --scopes=https://www.googleapis.com/auth/earthengine,https://www.googleapis.com/auth/cloud-platform`.
