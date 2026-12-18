#!/usr/bin/env bash
# Régénère les images du modèle UML (uml/export) à partir des sources (uml/src).
# Prérequis : graphviz (dot), @mermaid-js/mermaid-cli (mmdc), playwright (python).
set -e
cd "$(dirname "$0")/../uml/export"
PP=${PUPPETEER_CONFIG:-}   # fichier JSON {"args":["--no-sandbox"]} si nécessaire
M="mmdc ${PP:+-p $PP}"
dot -Tpng -Gdpi=130 ../src/01_cas_utilisation.dot -o 01_cas_utilisation.png
dot -Tsvg ../src/01_cas_utilisation.dot -o 01_cas_utilisation.svg
for f in 02a_sss_preparer_scenario 02b_sss_simuler 03_classes 04_sequence_detaillee 05_etats_robot; do
  $M -i ../src/$f.mmd -o $f.png -s 2 -b white
  $M -i ../src/$f.mmd -o $f.svg -b white
done
python3 - <<'PY'
import os
from playwright.sync_api import sync_playwright
src = "file://" + os.path.abspath("../src/06_croquis_ihm.html")
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1040, "height": 800}, device_scale_factor=2)
    pg.goto(src); pg.screenshot(path="06_croquis_ihm.png", full_page=True); b.close()
PY
