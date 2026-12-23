"""Карта страны: сохранившийся, новый и утраченный лес 2000–2020 (GLAD).

Каждая ячейка карты окрашивается по классу, занимающему в ней наибольшую площадь
(среди трёх лесных классов). Ячейки, где лесные классы занимают < 5% площади, — фон.
Площади в легенде — из полного разрешения 30 м (stats), а не из ячеек карты.

Запуск: python3 scripts/glad_map.py <work_dir> <shp> <ISO3> <k> <out.png> "<название>" [ru|en] [light|dark]
  k — сколько ячеек сетки 0.0025° объединять в одну ячейку карты (делитель 4000).
"""
import collections
import glob
import json
import math
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from rasterio.features import rasterize  # noqa: E402
from rasterio.transform import from_origin  # noqa: E402
from shapely.geometry import MultiPolygon  # noqa: E402

sys.path.insert(0, os.path.dirname(__file__))
from glad_tiles import load_countries  # noqa: E402

G = 0.0025  # шаг сетки grid/*.npz

work, shp, iso, k, out, title = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5], sys.argv[6]
LANG = sys.argv[7] if len(sys.argv) > 7 else "ru"
THEME = sys.argv[8] if len(sys.argv) > 8 else "light"
# Палитры проверены dataviz/validate_palette.js (CVD, контраст с фоном)
THEMES = {
    "light": dict(stable="#008a17", new="#257de0", lost="#e24d8b", land="#ececec", bg="#ffffff",
                  text="#191919", text2="#666666", border="#666666", font="DejaVu Sans"),
    "dark": dict(stable="#00a888", new="#9887ef", lost="#e76624", land="#262a33", bg="#14161b",
                 text="#efefef", text2="#9c9c9c", border="#4a505c", font="Inter"),
}
T = THEMES[THEME]
COL = {"stable": T["stable"], "new": T["new"], "lost": T["lost"]}
LAND, TEXT, TEXT2 = T["land"], T["text"], T["text2"]
plt.rcParams["font.family"] = T["font"]
L = {
    "ru": dict(head="{t}: лес 2000 → 2020 по Landsat (GLAD)", big="млн га", small="тыс. га", sep=" ",
               stable="Сохранившийся лес", new="Новый лес", lost="Утраченный лес", ret="сохранилось {r:.1f}% леса 2000 г.",
               foot="Лес — деревья ≥ 5 м. Ячейка карты ≈ {c:.1f} км, цвет — преобладающий класс; "
                    "площади — по пикселям 30 м.\nИсточник: Potapov et al. 2022, GLAD GLCLU 2000–2020."),
    "en": dict(head="{t}: forest change 2000 → 2020 (Landsat, GLAD)", big="Mha", small="kha", sep=",",
               stable="Stable forest", new="New forest", lost="Lost forest", ret="{r:.1f}% of 2000 forest retained",
               foot="Forest = trees ≥ 5 m tall. Map cell ≈ {c:.1f} km, coloured by its dominant class; "
                    "areas from 30 m pixels.\nSource: Potapov et al. 2022, GLAD Global Land Cover and Land Use Change 2000–2020."),
}[LANG]
assert 4000 % k == 0
g = load_countries(shp)
geom = g[g.iso == iso].geometry.union_all()
parts = list(geom.geoms) if isinstance(geom, MultiPolygon) else [geom]
main = max(parts, key=lambda p: p.area)
# убрать части за антимеридианом и мелкие удалённые острова (только для экстента карты)
keep = [p for p in parts if (p.centroid.x > 0) == (main.centroid.x > 0) and
        (p.area > main.area * 0.0005 or p.distance(main) < 3)]
geom_show = MultiPolygon(keep) if len(keep) > 1 else keep[0]
minx, miny, maxx, maxy = geom_show.bounds
step = G * k
x0, y1 = math.floor(minx / step) * step, math.ceil(maxy / step) * step
W, H = math.ceil((maxx - x0) / step), math.ceil((y1 - miny) / step)
cnt = np.zeros((3, H, W), np.float32)
for f in glob.glob(os.path.join(work, "grid", "*.npz")):
    z = np.load(f)
    lon0, lat0 = float(z["lon0"]), float(z["lat0"])
    if lon0 + 10 <= x0 or lon0 >= x0 + W * step or lat0 <= y1 - H * step or lat0 - 10 >= y1:
        continue
    a = z["grid"].astype(np.float32)
    a = a.reshape(3, 4000 // k, k, 4000 // k, k).sum(axis=(2, 4))
    c0, r0 = round((lon0 - x0) / step), round((y1 - lat0) / step)
    n = 4000 // k
    cs, rs = max(0, -c0), max(0, -r0)
    ce, re = min(n, W - c0), min(n, H - r0)
    if ce > cs and re > rs:
        cnt[:, r0 + rs:r0 + re, c0 + cs:c0 + ce] += a[:, rs:re, cs:ce]

tr = from_origin(x0, y1, step, step)
inside = rasterize([(geom_show, 1)], out_shape=(H, W), transform=tr, fill=0, dtype="uint8").astype(bool)
cellpix = (k * 10) ** 2
frac = cnt.sum(0) / cellpix
cls = np.argmax(cnt, 0)
img = np.ones((H, W, 3)) * np.array(matplotlib.colors.to_rgb(T["bg"]))
# озёра (Natural Earth 10m lakes, если файл указан в NE_LAKES) — не суша
lakes_shp = os.environ.get("NE_LAKES")
water = np.zeros((H, W), bool)
if lakes_shp:
    import geopandas as gpd
    lk = gpd.read_file(lakes_shp, bbox=(x0, y1 - H * step, x0 + W * step, y1))
    if len(lk):
        water = rasterize([(gg, 1) for gg in lk.geometry], out_shape=(H, W), transform=tr, fill=0,
                          dtype="uint8").astype(bool)
img[inside & ~water] = matplotlib.colors.to_rgb(LAND)
for i, name in enumerate(("stable", "new", "lost")):
    img[inside & (frac >= 0.05) & (cls == i)] = matplotlib.colors.to_rgb(COL[name])

st = collections.Counter()
for f in glob.glob(os.path.join(work, "stats", "*.json")):
    st.update(json.load(open(f)).get(iso, {}))
f00, f20 = st["stable"] + st["lost"], st["stable"] + st["new"]
BIG = max(f00, f20) >= 5e6
UNIT = L["big"] if BIG else L["small"]


def mha(x):
    return f"{x / 1e6:,.2f}".replace(",", L["sep"]) if BIG else f"{x / 1e3:,.0f}".replace(",", L["sep"])

lat_mid = (y1 + y1 - H * step) / 2
aspect = 1 / math.cos(math.radians(lat_mid))
fig_w = 10
fig_h = fig_w * H * aspect / W + 1.6
fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=200)
ax.imshow(img, extent=(x0, x0 + W * step, y1 - H * step, y1), aspect=aspect, interpolation="nearest")
for p in keep:
    xs, ys = p.exterior.xy
    ax.plot(xs, ys, color=T["border"], lw=0.4)
ax.set_axis_off()
net = f20 - f00
pct = f"{net / f00 * 100:+.1f}%".replace("-", "−")
fig.text(0.01, 1 - 0.12 / fig_h, L["head"].format(t=title), color=TEXT, fontsize=13, ha="left", va="top",
         fontweight="semibold")
fig.text(0.01, 1 - 0.40 / fig_h,
         f"{mha(f00)} → {mha(f20)} {UNIT}, {'+' if net >= 0 else '−'}{mha(abs(net))} {UNIT} ({pct}) · "
         + L["ret"].format(r=st["stable"] / f00 * 100).replace(".", "," if LANG == "ru" else "."),
         color=TEXT2, fontsize=11, ha="left", va="top")
leg = [Patch(color=COL["stable"], label=f"{L['stable']} — {mha(st['stable'])} {UNIT}"),
       Patch(color=COL["new"], label=f"{L['new']} — {mha(st['new'])} {UNIT}"),
       Patch(color=COL["lost"], label=f"{L['lost']} — {mha(st['lost'])} {UNIT}")]
fig.legend(handles=leg, loc="upper left", bbox_to_anchor=(0.0, 1 - 0.68 / fig_h), ncol=3, frameon=False,
           fontsize=9, labelcolor=TEXT)
cell_m = step * 111320 * math.cos(math.radians(lat_mid))
fig.text(0.01, 0.005, L["foot"].format(c=cell_m / 1000), ha="left", va="bottom", fontsize=6.5, color=TEXT2)
fig.subplots_adjust(left=0.01, right=0.99, top=1 - 1.15 / fig_h, bottom=0.4 / fig_h)
fig.patch.set_facecolor(T["bg"])
fig.savefig(out, facecolor=T["bg"])
print(out, W, H)
