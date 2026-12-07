#!/usr/bin/env bash
# Збір сирих метрик для Home Assistant Core.
# Потрібно: Python >= 3.14 з radon і lizard (код HA 2026.12 використовує синтаксис 3.14), cloc.
# Запуск: bash collect.sh <шлях до home-assistant/core> <каталог для raw>
set -euo pipefail
REPO=$(realpath "$1"); R=$(realpath -m "$2"); mkdir -p "$R"
cd "$REPO/homeassistant"

# 1. Обсяг коду
cloc --quiet --json .                                   > "$R/cloc_homeassistant.json"
cloc --quiet --json --exclude-dir=components .          > "$R/cloc_core.json"
cloc --quiet --by-file --json --include-lang=Python --exclude-dir=components . > "$R/cloc_core_byfile.json"
cloc --quiet --json components/demo                     > "$R/cloc_demo.json"
cloc --quiet --json components/mqtt                     > "$R/cloc_mqtt.json"
cloc --quiet --json ../tests                            > "$R/cloc_tests.json"

# 2. radon: складність, підтримуваність, сирі метрики, Холстед
for m in cc mi raw hal; do
  radon $m -j -i components,generated .  > "$R/${m}_core.json"
  radon $m -j components/demo             > "$R/${m}_demo.json"
  radon $m -j components/mqtt             > "$R/${m}_mqtt.json"
done

# 3. lizard: довжина функцій і кількість параметрів
lizard -l python --csv -x "./components/*" -x "./generated/*" . > "$R/lizard_core.csv" 2>/dev/null || true
lizard -l python --csv components/demo > "$R/lizard_demo.csv" 2>/dev/null || true
lizard -l python --csv components/mqtt > "$R/lizard_mqtt.csv" 2>/dev/null || true
echo "Готово: $R"
