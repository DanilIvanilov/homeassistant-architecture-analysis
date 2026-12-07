"""Графіки для пояснювальної записки (PNG, світла тема, для друку).

Запуск: python charts.py <summary.json> <out_dir>
"""
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

S = json.loads(Path(sys.argv[1]).read_text())
OUT = Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)

# Категоріальна палітра (перевірена на розрізнення при дальтонізмі), фіксований порядок
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
SCOPE_COLORS = {"core": BLUE, "demo": ORANGE, "mqtt": AQUA}
SCOPE_NAMES = {"core": "Ядро (без інтеграцій)", "demo": "Інтеграція demo", "mqtt": "Інтеграція mqtt"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlecolor": INK,
    "savefig.dpi": 200, "savefig.bbox": "tight",
})


def save(fig, name):
    fig.savefig(OUT / name)
    plt.close(fig)


# 1. Розподіл функцій за рангами цикломатичної складності
ranks = ["A", "B", "C", "D", "E", "F"]
labels = ["A\n1–5", "B\n6–10", "C\n11–20", "D\n21–30", "E\n31–40", "F\n41+"]
fig, ax = plt.subplots(figsize=(8, 4.2))
x = np.arange(len(ranks))
w = 0.26
for i, scope in enumerate(["core", "demo", "mqtt"]):
    d = S["cc"][scope]
    pct = [100 * d["distribution"][r] / d["functions"] for r in ranks]
    bars = ax.bar(x + (i - 1) * w, [max(p, 0.001) for p in pct], w - 0.03,
                  color=SCOPE_COLORS[scope], label=f"{SCOPE_NAMES[scope]} (n={d['functions']})")
    for b, p in zip(bars, pct):
        if p > 0:
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() * 1.12,
                    f"{p:.1f}" if p >= 0.1 else f"{p:.2f}", ha="center", va="bottom", fontsize=7, color=INK2)
ax.set_yscale("log")
ax.set_ylim(0.05, 250)
ax.set_xticks(x, labels)
ax.set_ylabel("частка функцій, % (логарифмічна шкала)")
ax.set_xlabel("ранг складності radon (значення CC)")
ax.set_title("Розподіл функцій за цикломатичною складністю")
ax.legend(frameon=False, fontsize=9, loc="upper right")
ax.grid(axis="x", visible=False)
save(fig, "01_cc_distribution.png")

# 2. Обсяг коду ядра за підпакетами
parts = {k: v for k, v in S["core_parts"].items() if v["code"] > 0}
names = list(parts)[::-1]
vals = [parts[n]["code"] for n in names]
fig, ax = plt.subplots(figsize=(7.5, 3.6))
bars = ax.barh(names, vals, color=BLUE, height=0.6)
for b, v in zip(bars, vals):
    ax.text(v + max(vals) * 0.01, b.get_y() + b.get_height() / 2, f"{v:,}".replace(",", " "),
            va="center", fontsize=9, color=INK)
ax.set_xlabel("рядків коду Python (без коментарів і порожніх)")
ax.set_title("Обсяг коду ядра Home Assistant за підпакетами")
ax.grid(axis="y", visible=False)
ax.set_xlim(0, max(vals) * 1.15)
save(fig, "02_core_loc_parts.png")

# 3. Аферентна зв'язність: які модулі ядра використовують інтеграції
coup = [c for c in S["coupling"] if c["Ca_integrations"] > 0][:12][::-1]
fig, ax = plt.subplots(figsize=(8, 4.8))
bars = ax.barh([c["module"] for c in coup], [c["integrations_pct"] for c in coup], color=BLUE, height=0.6)
for b, c in zip(bars, coup):
    ax.text(b.get_width() + 1, b.get_y() + b.get_height() / 2,
            f"{c['integrations_pct']}%  ({c['Ca_integrations']})", va="center", fontsize=8.5, color=INK)
ax.set_xlim(0, 110)
ax.set_xlabel(f"частка з {S['integrations']['with_code']} інтеграцій з кодом, що імпортують модуль, %")
ax.set_title("Залежність інтеграцій від модулів ядра (аферентна зв'язність)")
ax.grid(axis="y", visible=False)
save(fig, "03_coupling_integrations.png")

# 4. Розмір інтеграцій
locs = np.array([v for v in S["all_loc_by_integration"].values() if v > 0])
fig, ax = plt.subplots(figsize=(8, 4))
bins = np.logspace(np.log10(locs.min()), np.log10(locs.max()), 40)
ax.hist(locs, bins=bins, color=BLUE, edgecolor="white", linewidth=1)
ax.set_xscale("log")
med = S["integrations"]["loc_median"]
for val, lab, col in [(med, f"медіана {med:g}", INK2),
                      (S["all_loc_by_integration"]["demo"], f"demo {S['all_loc_by_integration']['demo']}", ORANGE),
                      (S["all_loc_by_integration"]["mqtt"], f"mqtt {S['all_loc_by_integration']['mqtt']}", AQUA)]:
    ax.axvline(val, color=col, linewidth=2, linestyle="--" if col == INK2 else "-")
    ax.text(val * 0.92, ax.get_ylim()[1] * 0.97, lab, color=INK, fontsize=9, va="top", ha="right",
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 1})
ax.set_xlabel("рядків коду в інтеграції (логарифмічна шкала)")
ax.set_ylabel("кількість інтеграцій")
ax.set_title(f"Розмір {S['integrations']['with_code']} інтеграцій з кодом "
             f"(без {S['integrations']['virtual']} віртуальних)")
ax.grid(axis="x", visible=False)
save(fig, "04_integrations_size.png")

# 5. Класи IoT-взаємодії інтеграцій
IOT_UA = {"local_polling": "local_polling — локальне опитування",
          "cloud_polling": "cloud_polling — опитування хмари",
          "local_push": "local_push — локальні повідомлення",
          "cloud_push": "cloud_push — повідомлення з хмари",
          "calculated": "calculated — обчислювані",
          "assumed_state": "assumed_state — припущений стан",
          "—": "не вказано (віртуальні, системні)"}
iot = S["integrations"]["iot_class"]
items = sorted(iot.items(), key=lambda x: x[1])
fig, ax = plt.subplots(figsize=(8, 3.6))
bars = ax.barh([IOT_UA.get(k, k) for k, _ in items], [v for _, v in items], color=BLUE, height=0.6)
total = sum(iot.values())
for b, (_, v) in zip(bars, items):
    ax.text(v + 5, b.get_y() + b.get_height() / 2, f"{v} ({100 * v / total:.0f}%)", va="center", fontsize=9, color=INK)
ax.set_xlim(0, max(iot.values()) * 1.2)
ax.set_xlabel("кількість інтеграцій")
ax.set_title("Інтеграції за способом взаємодії з пристроями (iot_class)")
ax.grid(axis="y", visible=False)
save(fig, "05_iot_class.png")

# 6. Індекс підтримуваності по файлах
fig, ax = plt.subplots(figsize=(8, 3.8))
data, names = [], []
for scope in ["core", "demo", "mqtt"]:
    d = json.loads((Path(sys.argv[1]).parent.parent / "raw" / f"mi_{scope}.json").read_text())
    data.append([v["mi"] for v in d.values() if "mi" in v])
    names.append(f"{SCOPE_NAMES[scope]}\n({len(data[-1])} файлів)")
bp = ax.boxplot(data, orientation="horizontal", patch_artist=True, widths=0.5,
                medianprops={"color": INK, "linewidth": 2}, flierprops={"markersize": 4})
for patch, scope in zip(bp["boxes"], ["core", "demo", "mqtt"]):
    patch.set_facecolor(SCOPE_COLORS[scope])
    patch.set_alpha(0.85)
ax.set_yticks([1, 2, 3], names)
ax.axvspan(0, 9.5, color="#ec4647", alpha=0.08)
ax.axvspan(9.5, 19.5, color="#f2a600", alpha=0.08)
ax.text(4.7, 3.45, "C\n<10", ha="center", fontsize=8, color=INK2)
ax.text(14.5, 3.45, "B\n10–19", ha="center", fontsize=8, color=INK2)
ax.text(30, 3.45, "A ≥ 20", ha="left", fontsize=8, color=INK2)
ax.set_xlim(0, 100)
ax.set_ylim(0.5, 3.8)
ax.set_xlabel("індекс підтримуваності MI (radon), 0–100")
ax.set_title("Індекс підтримуваності файлів")
ax.grid(axis="y", visible=False)
save(fig, "06_maintainability_index.png")

print("ok", sorted(p.name for p in OUT.glob("*.png")))
