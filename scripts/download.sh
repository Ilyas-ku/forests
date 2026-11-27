#!/usr/bin/env bash
# Скачивает исходные данные в папку raw/ (не коммитится).
set -euo pipefail
mkdir -p raw && cd raw
curl -sSfo lu.zip "https://bulks-faostat.fao.org/production/Inputs_LandUse_E_All_Data_(Normalized).zip"
unzip -oq lu.zip
curl -sSfo wb_km.json "https://api.worldbank.org/v2/country/all/indicator/AG.LND.FRST.K2?format=json&per_page=20000&date=1990:2024"
API="https://data-api.globalforestwatch.org/dataset"
V="v20260424"
curl -sSfo gfw_summary.csv -G "$API/gadm__tcl__iso_summary/$V/download/csv" --data-urlencode \
  "sql=SELECT iso, SUM(umd_tree_cover_extent_2000__ha) AS ext2000, SUM(umd_tree_cover_gain__ha) AS gain, SUM(umd_tree_cover_loss__ha) AS loss FROM data WHERE umd_tree_cover_density_2000__threshold=30 GROUP BY iso"
curl -sSfo gfw_loss.csv -G "$API/gadm__tcl__iso_change/$V/download/csv" --data-urlencode \
  "sql=SELECT iso, umd_tree_cover_loss__year AS y, SUM(umd_tree_cover_loss__ha) AS loss FROM data WHERE umd_tree_cover_density_2000__threshold=30 GROUP BY iso, umd_tree_cover_loss__year"
