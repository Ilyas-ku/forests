"""Сводка GLAD 2000–2020 по странам и сравнение с ФАО (FRA 2025).

Запуск: python3 scripts/glad_summary.py <work_dir> data/fao_forest_change_1995_2025.csv data/glad_vs_fao_2000_2020.csv
"""
import collections
import csv
import glob
import json
import os
import sys

work, fao_csv, out_csv = sys.argv[1:4]
tot = collections.defaultdict(lambda: collections.Counter())
for f in glob.glob(os.path.join(work, "stats", "*.json")):
    for iso, v in json.load(open(f)).items():
        tot[iso].update(v)

fao = {r["iso3"]: r for r in csv.DictReader(open(fao_csv, encoding="utf-8")) if r["iso3"]}
rows = []
for iso, v in tot.items():
    f00 = (v["stable"] + v["lost"]) / 1000  # тыс. га
    f20 = (v["stable"] + v["new"]) / 1000
    r = fao.get(iso, {})
    fao00 = float(r["forest_2000_kha"]) if r else None
    fao_d = float(r["fao_change_2000_2020_kha"]) if r else None
    rows.append({
        "iso3": iso, "country": r.get("country", ""),
        "glad_stable_kha": round(v["stable"] / 1000, 1),
        "glad_new_kha": round(v["new"] / 1000, 1),
        "glad_lost_kha": round(v["lost"] / 1000, 1),
        "glad_forest_2000_kha": round(f00, 1), "glad_forest_2020_kha": round(f20, 1),
        "glad_net_2000_2020_kha": round(f20 - f00, 1),
        "glad_net_2000_2020_pct": round((f20 / f00 - 1) * 100, 1) if f00 > 0 else "",
        "fao_forest_2000_kha": fao00,
        "fao_net_2000_2020_kha": fao_d,
        "fao_net_2000_2020_pct": round(fao_d / fao00 * 100, 1) if fao00 else "",
        "same_direction": "" if fao_d is None else ((f20 - f00) > 0) == (fao_d > 0),
    })
rows.sort(key=lambda r: -r["glad_net_2000_2020_kha"])
with open(out_csv, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print(len(rows), "countries ->", out_csv)
