"""Сборка таблицы изменения площади лесов 1995–2025 по странам.

Источники (скачать в папку raw/ — см. scripts/download.sh):
  - FAOSTAT Land Use (Inputs_LandUse_E_All_Data_(Normalized).csv) — ряды FRA 2025.
  - World Bank AG.LND.FRST.K2 (wb_km.json) — только для сопоставления кодов стран с ISO3.
  - GFW / Hansen: gfw_summary.csv (прирост 2000–2020, экстент 2000), gfw_loss.csv (потери по годам).

Запуск: python3 scripts/build.py raw data/fao_forest_change_1995_2025.csv
"""
import collections
import csv
import json
import os
import sys

raw, out_path = sys.argv[1], sys.argv[2]

KEYS = {
    ("Forest land", "Area"), ("Planted Forest", "Area"),
    ("Naturally regenerating forest", "Area"), ("Primary Forest", "Area"),
    ("Forest land", "Carbon stock in living biomass"), ("Land area", "Area"),
}
# Дубли Китая: материковый Китай, Тайвань, Гонконг, Макао входят в "China" (351)
SKIP = {41, 214, 96, 128}

D = collections.defaultdict(dict)
names = {}
with open(os.path.join(raw, "Inputs_LandUse_E_All_Data_(Normalized).csv"), encoding="latin-1") as f:
    for row in csv.DictReader(f):
        code = int(row["Area Code"])
        if code >= 5000 or code in SKIP or row["Value"] == "" or "Africa" in row["Area"] and "Sub-Saharan" in row["Area"]:
            continue
        key = (row["Item"], row["Element"])
        if key in KEYS:
            D[code][(key, int(row["Year"]))] = float(row["Value"])
            names[code] = row["Area"].encode("latin-1").decode("utf-8", "replace")


def g(c, item, el, y):
    return D[c].get(((item, el), y))


# FAO code -> ISO3: ряды ВБ = ряды FRA 2025, сопоставляем по площади лесов 2000 и 2020
wb = json.load(open(os.path.join(raw, "wb_km.json")))[1]
W = collections.defaultdict(dict)
for e in wb:
    if e["value"] is not None:
        W[e["countryiso3code"]][int(e["date"])] = e["value"]
idx = collections.defaultdict(list)
for iso, v in W.items():
    if len(iso) == 3 and 2000 in v and 2020 in v:
        idx[(round(v[2000]), round(v[2020]))].append(iso)

gfw = {x["iso"]: x for x in csv.DictReader(open(os.path.join(raw, "gfw_summary.csv")))}
gfw_loss = collections.defaultdict(float)
for x in csv.DictReader(open(os.path.join(raw, "gfw_loss.csv"))):
    if x["y"] and 2001 <= int(x["y"]) <= 2020:
        gfw_loss[x["iso"]] += float(x["loss"])


def diff(a, b):
    return None if a is None or b is None else round(b - a, 1)


rows = []
for c in D:
    F = {y: g(c, "Forest land", "Area", y) for y in (1995, 2000, 2005, 2015, 2020, 2025)}
    L95 = g(c, "Land area", "Area", 1995)
    L24 = g(c, "Land area", "Area", 2024) or g(c, "Land area", "Area", 2023)
    if None in F.values() or not L95 or not L24:
        continue
    cand = idx.get((round(F[2000] * 10), round(F[2020] * 10)), [])
    iso = cand[0] if len(cand) == 1 else ""
    G = gfw.get(iso)
    steps = [F[2005] - F[1995], F[2015] - F[2005], F[2025] - F[2015]]
    rows.append({
        "country": names[c], "iso3": iso,
        "forest_1995_kha": F[1995], "forest_2000_kha": F[2000], "forest_2025_kha": F[2025],
        "share_1995_pct": round(F[1995] / L95 * 100, 2), "share_2025_pct": round(F[2025] / L24 * 100, 2),
        "change_1995_2025_kha": round(F[2025] - F[1995], 1),
        "change_1995_2025_pct": round((F[2025] / F[1995] - 1) * 100, 1) if F[1995] else "",
        "change_1995_2025_pp": round(F[2025] / L24 * 100 - F[1995] / L95 * 100, 2),
        "change_2000_2025_kha": round(F[2025] - F[2000], 1),
        "grew_every_decade": all(s > 0 for s in steps),
        "planted_change_2000_2025_kha": diff(g(c, "Planted Forest", "Area", 2000), g(c, "Planted Forest", "Area", 2025)),
        "natreg_change_2000_2025_kha": diff(g(c, "Naturally regenerating forest", "Area", 2000),
                                            g(c, "Naturally regenerating forest", "Area", 2025)),
        "primary_2000_kha": g(c, "Primary Forest", "Area", 2000), "primary_2025_kha": g(c, "Primary Forest", "Area", 2025),
        "carbon_2000_Mt": g(c, "Forest land", "Carbon stock in living biomass", 2000),
        "carbon_2025_Mt": g(c, "Forest land", "Carbon stock in living biomass", 2025),
        "fao_change_2000_2020_kha": round(F[2020] - F[2000], 1),
        "gfw_gain_2000_2020_kha": round(float(G["gain"]) / 1000, 1) if G else "",
        "gfw_loss_2001_2020_kha": round(gfw_loss[iso] / 1000, 1) if G else "",
    })

rows.sort(key=lambda r: -r["change_1995_2025_kha"])
os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
with open(out_path, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(len(rows), "countries ->", out_path)
