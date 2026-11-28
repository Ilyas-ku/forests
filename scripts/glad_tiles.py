"""Обработка тайлов GLAD GLCLU 2000–2020 (Potapov et al. 2022, Landsat, 30 м).

Лес = деревья высотой >= 5 м (коды 27–48 суша, 127–148 водно-болотные угодья).
Для каждого пикселя: 1 — лес в 2000 и 2020 (сохранившийся), 2 — только в 2020 (новый),
3 — только в 2000 (утраченный).

Выход для каждого тайла:
  stats/<tile>.json  — площадь классов по странам (га), полное разрешение;
  grid/<tile>.npz    — число пикселей классов в ячейках 10x10 пикселей (~280 м) для карт.

Запуск: python3 scripts/glad_tiles.py <work_dir> <ne_10m_admin_0_countries.shp> <tile> [<tile> ...]
"""
import json
import os
import subprocess
import sys
import time

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin
from shapely.geometry import box

BASE = "https://storage.googleapis.com/earthenginepartners-hansen/GLCLU2000-2020/v2"
N = 40000
RES = 0.00025
AGG = 10
CHUNK = 1000
R = 6371.0072  # км, аутентичный радиус


def forest(a):
    return ((a >= 27) & (a <= 48)) | ((a >= 127) & (a <= 148))


def load_countries(shp):
    g = gpd.read_file(shp)
    g["iso"] = np.where(g["ISO_A3_EH"] != "-99", g["ISO_A3_EH"], g["ADM0_A3"])
    # Франция в FAO — только метрополия (Французская Гвиана и др. учитываются отдельно)
    fr = g["iso"] == "FRA"
    g.loc[fr, "geometry"] = g.loc[fr, "geometry"].intersection(box(-6, 41, 10, 52))
    g = g[~g.geometry.is_empty].reset_index(drop=True)
    g["cid"] = np.arange(1, len(g) + 1)
    return g


def tile_bounds(tile):
    lat = int(tile[:2]) * (1 if tile[2] == "N" else -1)
    lon = int(tile[4:7]) * (1 if tile[7] == "E" else -1)
    return lon, lat  # левый верхний угол


def process(work, g, tile):
    st_path = os.path.join(work, "stats", tile + ".json")
    if os.path.exists(st_path):
        return
    t0 = time.time()
    lon0, lat0 = tile_bounds(tile)
    sub = g[g.intersects(box(lon0, lat0 - 10, lon0 + 10, lat0))]
    files = {}
    procs = []
    for y in ("2000", "2020"):
        f = os.path.join(work, "dl", f"{y}_{tile}.tif")
        files[y] = f
        procs.append(subprocess.Popen(["curl", "-sSf", "--retry", "5", "-o", f, f"{BASE}/{y}/{tile}.tif"]))
    if any(p.wait() for p in procs):
        raise RuntimeError("download failed " + tile)
    t1 = time.time()
    ncid = len(g) + 1
    acc = np.zeros((ncid, 4))
    grid = np.zeros((3, N // AGG, N // AGG), np.uint8)
    shapes = list(zip(sub.geometry, sub.cid)) if len(sub) else []
    with rasterio.open(files["2000"]) as a, rasterio.open(files["2020"]) as b:
        assert a.width == N and abs(a.transform.c - lon0) < 1e-9 and abs(a.transform.f - lat0) < 1e-9
        for r0 in range(0, N, CHUNK):
            w = rasterio.windows.Window(0, r0, N, CHUNK)
            f0 = forest(a.read(1, window=w))
            f1 = forest(b.read(1, window=w))
            cls = np.zeros(f0.shape, np.uint8)
            cls[f0 & f1] = 1
            cls[~f0 & f1] = 2
            cls[f0 & ~f1] = 3
            for k in range(3):
                m = (cls == k + 1).reshape(CHUNK // AGG, AGG, N // AGG, AGG).sum(axis=(1, 3))
                grid[k, r0 // AGG:(r0 + CHUNK) // AGG] = m
            if not shapes or not cls.any():
                continue
            tr = from_origin(lon0, lat0 - r0 * RES, RES, RES)
            cid = rasterize(shapes, out_shape=cls.shape, transform=tr, fill=0, dtype="uint16")
            for s0 in range(0, CHUNK, 100):
                lat_top = lat0 - (r0 + s0) * RES
                lat_bot = lat_top - 100 * RES
                # площадь одного пикселя (га) в полосе 100 строк
                area = R**2 * np.radians(RES) * (np.sin(np.radians(lat_top)) - np.sin(np.radians(lat_bot))) / 100 * 100
                idx = cid[s0:s0 + 100].astype(np.int64) * 4 + cls[s0:s0 + 100]
                acc += np.bincount(idx.ravel(), minlength=ncid * 4).reshape(ncid, 4) * area
    names = dict(zip(g.cid, g.iso))
    out = {names[c]: dict(stable=acc[c, 1], new=acc[c, 2], lost=acc[c, 3])
           for c in range(1, ncid) if acc[c, 1:].sum() > 0}
    np.savez_compressed(os.path.join(work, "grid", tile + ".npz"), grid=grid, lon0=lon0, lat0=lat0)
    with open(st_path, "w") as fh:
        json.dump(out, fh)
    for f in files.values():
        os.remove(f)
    print(f"{tile} dl {t1 - t0:.0f}s proc {time.time() - t1:.0f}s countries {len(out)}", flush=True)


if __name__ == "__main__":
    work, shp, tiles = sys.argv[1], sys.argv[2], sys.argv[3:]
    for d in ("stats", "grid", "dl"):
        os.makedirs(os.path.join(work, d), exist_ok=True)
    g = load_countries(shp)
    for t in tiles:
        process(work, g, t)
