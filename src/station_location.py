"""Phase 2 – where is the station relative to the Sentinel-2 pixel grid, land and the harbour?

Fetches true-colour chips on the native S2 10 m UTM grid (EPSG:32634) with ee.data.computePixels,
draws the 10 m grid, the 3×3 extraction window and 30/60 m radii around the station and any
candidate sample points, and builds an interactive folium map.

Run: uv run python -m src.station_location
"""
from __future__ import annotations

import ee
import folium
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, Rectangle
from pyproj import Transformer

from src import config as C

SCENES = [  # clear summer scenes (Cloud Score+ min ≥ 0.89 within 1.5 km), tile T34UDG
    "COPERNICUS/S2_SR_HARMONIZED/20220907T095549_20220907T095552_T34UDG",
    "COPERNICUS/S2_SR_HARMONIZED/20240829T095031_20240829T095026_T34UDG",
    "COPERNICUS/S2_SR_HARMONIZED/20250908T100041_20250908T100040_T34UDG",
]
TO_UTM = Transformer.from_crs("EPSG:4326", "EPSG:32634", always_xy=True)
TO_LL = Transformer.from_crs("EPSG:32634", "EPSG:4326", always_xy=True)


def fetch(image_id: str, cx: float, cy: float, half: int, bands=("B4", "B3", "B2", "B8", "B11")) -> np.ndarray:
    """Array (H, W, bands) on the native 10 m grid, window of ±half metres around (cx, cy)."""
    x0 = np.floor((cx - half) / 10) * 10
    y0 = np.ceil((cy + half) / 10) * 10
    n = int(2 * half / 10)
    img = ee.Image(image_id).select(list(bands))
    arr = ee.data.computePixels({
        "expression": img,
        "fileFormat": "NUMPY_NDARRAY",
        "grid": {"dimensions": {"width": n, "height": n},
                 "affineTransform": {"scaleX": 10, "shearX": 0, "translateX": float(x0),
                                     "shearY": 0, "scaleY": -10, "translateY": float(y0)},
                 "crsCode": "EPSG:32634"},
    })
    a = np.stack([arr[b].astype(float) for b in bands], axis=-1)
    return a, (x0, x0 + n * 10, y0 - n * 10, y0)


def stretch(a: np.ndarray, idx=(0, 1, 2), lo: float = 2, hi: float = 98) -> np.ndarray:
    """Composite of bands `idx` with one common 2–98 % stretch (keeps the colour balance)."""
    x = a[..., list(idx)]
    p0, p1 = np.nanpercentile(x, [lo, hi])
    return np.clip((x - p0) / (p1 - p0), 0, 1) ** (1 / 1.2)


def rgb(a: np.ndarray) -> np.ndarray:  # true colour B4, B3, B2
    return stretch(a, (0, 1, 2))


def nir_false_colour(a: np.ndarray) -> np.ndarray:  # B8, B4, B3: water black, vegetation red
    return stretch(a, (3, 0, 1))


def to_uint8(x: np.ndarray) -> np.ndarray:
    """folium rescales float images per channel to their max – hand it uint8 RGBA instead."""
    return np.dstack([(x * 255).round().astype(np.uint8), np.full(x.shape[:2], 255, np.uint8)])


def mark(ax, x, y, color, label, extent_m):
    ax.plot(x, y, "+", color=color, ms=12, mew=2, label=label)
    for r, ls in ((30, "-"), (60, "--")):
        ax.add_patch(Circle((x, y), r, fill=False, ec=color, ls=ls, lw=1.2))
    # 3×3 extraction window = the 3×3 native pixels centred on the pixel containing the point
    px, py = np.floor(x / 10) * 10, np.floor(y / 10) * 10
    ax.add_patch(Rectangle((px - 10, py - 10), 30, 30, fill=False, ec=color, lw=1.8, ls=":"))


def station_pixel_stats(image_id: str, x: float, y: float) -> dict:
    a, ext = fetch(image_id, x, y, 30)  # 6×6 pixels around point
    # pixel containing the point and its 3×3 neighbourhood
    col = int((np.floor(x / 10) * 10 - ext[0]) / 10)
    row = int((ext[3] - (np.floor(y / 10) * 10 + 10)) / 10)
    win = a[row - 1:row + 2, col - 1:col + 2]
    ndwi = (win[..., 1] - win[..., 3]) / (win[..., 1] + win[..., 3])  # (B3 − B8)/(B3 + B8)
    return {"ndwi_center": float(ndwi[1, 1]), "ndwi_3x3_min": float(ndwi.min()), "ndwi_3x3_max": float(ndwi.max())}


def main(candidates: dict[str, tuple[float, float]] | None = None):
    ee.Initialize(project=C.EE_PROJECT)
    candidates = candidates or {}
    sx, sy = TO_UTM.transform(C.STATION_LON, C.STATION_LAT)
    pts = {"station (approx.)": (sx, sy, "red")}
    colors = ["cyan", "yellow", "magenta"]
    for (name, (lat, lon)), c in zip(candidates.items(), colors):
        x, y = TO_UTM.transform(lon, lat)
        pts[name] = (x, y, c)

    n = len(SCENES)
    fig, axes = plt.subplots(2, n, figsize=(6 * n, 12))
    for j, sid in enumerate(SCENES):
        date = sid.split("/")[-1][:8]
        for i, half in enumerate((1500, 250)):
            ax = axes[i, j]
            a, ext = fetch(sid, sx, sy, half)
            e = (ext[0] - sx, ext[1] - sx, ext[2] - sy, ext[3] - sy)  # metres relative to station
            ax.imshow(rgb(a), extent=e, origin="upper", interpolation="nearest")
            for name, (x, y, c) in pts.items():
                mark(ax, x - sx, y - sy, c, name, half)
            if half <= 300:  # draw 10 m pixel grid
                x0 = ext[0] - sx
                y0 = ext[2] - sy
                for k in range(int((ext[1] - ext[0]) / 10) + 1):
                    ax.axvline(x0 + 10 * k, color="w", lw=0.25, alpha=0.5)
                for k in range(int((ext[3] - ext[2]) / 10) + 1):
                    ax.axhline(y0 + 10 * k, color="w", lw=0.25, alpha=0.5)
            ax.set_xlim(-half, half)
            ax.set_ylim(-half, half)
            ax.set_xlabel("easting from station, m (UTM 34N)")
            ax.set_ylabel("northing from station, m")
            ax.set_title(f"S2 L2A {date[:4]}-{date[4:6]}-{date[6:]}  –  {'3 km context' if half > 300 else '500 m, 10 m pixel grid'}", fontsize=10)
            if i == 1 and j == 0:
                ax.legend(loc="lower left", fontsize=8)
    fig.suptitle("Station position vs Sentinel-2 grid. Solid circle 30 m, dashed 60 m radius, dotted square = 3×3 pixel extraction window",
                 fontsize=11)
    fig.tight_layout()
    fig.savefig(C.FIGURES / "04_station_location.png", dpi=130)
    plt.close(fig)

    for name, (x, y, _) in pts.items():
        stats = [station_pixel_stats(s, x, y) for s in SCENES]
        print(name, "NDWI (B3,B8) per scene:", [{k: round(v, 2) for k, v in s.items()} for s in stats])

    # Interactive map (static basemaps only – EE tile URLs expire)
    # No OpenStreetMap layer: its tile servers return 403 to pages opened from file:// (no Referer).
    # Esri imagery here only exists up to zoom 18 -> max_native_zoom=18, deeper zooms upscale those tiles.
    m = folium.Map(location=[C.STATION_LAT, C.STATION_LON], zoom_start=17, max_zoom=20, tiles=None)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attr="Esri World Imagery", name="Esri imagery (online)", max_zoom=20,
                     max_native_zoom=18).add_to(m)
    # Sentinel-2 chips embedded in the HTML (no tile server needed). The UTM chip is placed by its lat/lon
    # corner bounds; grid convergence here is ~0.1°, so the misplacement over 500 m is < 1 m.
    for k, sid in enumerate(SCENES):
        date = sid.split("/")[-1][:8]
        a, ext = fetch(sid, sx, sy, 250)
        lo0, la0 = TO_LL.transform(ext[0], ext[2])
        lo1, la1 = TO_LL.transform(ext[1], ext[3])
        label = f"{date[:4]}-{date[4:6]}-{date[6:]}"
        # mercator_project not needed: over 500 m the lat/lon -> Web Mercator stretch is < 0.1 m
        for kind, img in (("true colour", rgb(a)), ("NIR false colour B8/B4/B3", nir_false_colour(a))):
            folium.raster_layers.ImageOverlay(
                image=to_uint8(img), bounds=[[la0, lo0], [la1, lo1]], opacity=1.0,
                name=f"S2 L2A {label} {kind} (10 m pixels)", show=(k == 0 and kind == "true colour"),
                pixelated=True, overlay=True,
            ).add_to(m)
    for name, (x, y, c) in pts.items():
        lon, lat = TO_LL.transform(x, y)
        folium.Marker([lat, lon], tooltip=f"{name}: {lat:.5f} N, {lon:.5f} E").add_to(m)
        for r in (30, 60):
            folium.Circle([lat, lon], radius=r, color=c, fill=False, weight=2, tooltip=f"{name} {r} m").add_to(m)
        px, py = np.floor(x / 10) * 10, np.floor(y / 10) * 10
        corners = [TO_LL.transform(px - 10 + dx, py - 10 + dy) for dx, dy in ((0, 0), (30, 0), (30, 30), (0, 30))]
        folium.Polygon([[la, lo] for lo, la in corners], color=c, weight=1, dash_array="4", fill=False,
                       tooltip=f"{name} 3×3 S2 pixel window").add_to(m)
    folium.LayerControl().add_to(m)
    m.save(str(C.REPO / "outputs" / "station_map.html"))
    print("saved figure + map")


if __name__ == "__main__":
    main({"sample point (100 m E, provisional)": (C.SAMPLE_LAT, C.SAMPLE_LON),
          "alt. sample point (150 m E)": (C.ALT_SAMPLE_LAT, C.ALT_SAMPLE_LON)})
