"""Динамічний аналіз Home Assistant: зведення вимірювань і графіки.

Вхідний каталог:
  startup/run*.json         час ініціалізації (журнал bootstrap) і час налаштування інтеграцій (API integration/setup_info)
  latency/scenario_runs.json 20 циклів сценарію MQTT -> датчик -> автоматизація -> вентилятор
  load/docker_stats_run*.csv  CPU і пам'ять контейнерів (docker stats кожні ~2 с)
  load/loadtest_log_run*.json межі ступенів навантаження
  load/latency_run2.json      затримка MQTT -> машина станів для кожного ступеня

Запуск: python dyn_analyze.py <вхідний каталог> <вихідний каталог>
"""
import csv
import json
import re
import statistics as st
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

IN, OUT = Path(sys.argv[1]), Path(sys.argv[2])
(OUT / "charts").mkdir(parents=True, exist_ok=True)

BLUE, ORANGE, AQUA, YELLOW = "#257de0", "#f47230", "#00b894", "#f2a600"
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10,
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlecolor": INK,
    "savefig.dpi": 200, "savefig.bbox": "tight",
})
summary = {}

# ---------- 1. Запуск ----------
runs = [json.loads(p.read_text()) for p in sorted((IN / "startup").glob("run*.json"))]
init = [r["init_s"] for r in runs]
normal = [x for x in init if x < 10]
domains = sorted({d for r in runs for d in r["top"]})
per_domain = {d: [r["top"].get(d) for r in runs] for d in domains}
top_domains = sorted(domains, key=lambda d: -st.median([v for v in per_domain[d] if v is not None]))[:8]
summary["startup"] = {
    "runs": len(runs),
    "integrations_loaded": runs[0]["n"],
    "init_s": init,
    "init_median_s": st.median(init),
    "init_mean_without_outlier_s": round(st.mean(normal), 2),
    "init_stdev_without_outlier_s": round(st.stdev(normal), 2),
    "outlier": {"run": init.index(max(init)) + 1, "init_s": max(init),
                "radio_browser_s": runs[init.index(max(init))]["top"]["radio_browser"]},
    "top_domains_median_s": {d: round(st.median([v for v in per_domain[d] if v is not None]), 4) for d in top_domains},
}

fig, ax = plt.subplots(figsize=(8, 3.8))
x = range(1, len(runs) + 1)
rb = [r["top"].get("radio_browser", 0) for r in runs]
rest = [i - b for i, b in zip(init, rb)]
ax.bar(x, rest, color=BLUE, width=0.55, label="решта запуску")
ax.bar(x, rb, bottom=rest, color=ORANGE, width=0.55, label="інтеграція radio_browser")
for xi, i in zip(x, init):
    ax.text(xi, i + 0.6, f"{i:.2f} с", ha="center", fontsize=9, color=INK)
ax.set_xticks(list(x), [f"запуск {i}" for i in x])
ax.set_ylabel("час ініціалізації, с")
ax.set_title("Час запуску Home Assistant (5 перезапусків)")
ax.legend(frameon=False, loc="upper left")
ax.grid(axis="x", visible=False)
ax.set_ylim(0, max(init) * 1.15)
fig.savefig(OUT / "charts" / "d1_startup.png")
plt.close(fig)

# ---------- 2. Сценарій ----------
sc = json.loads((IN / "latency" / "scenario_runs.json").read_text())
stages = {
    "публікація → оновлення датчика (MQTT → машина станів)": [r["sens_srv"] - r["tCall"] for r in sc],
    "датчик → спрацювання автоматизації (шина подій)": [r["at_srv"] - r["sens_srv"] for r in sc],
    "автоматизація → вентилятор увімкнено (реєстр сервісів)": [r["fan_srv"] - r["at_srv"] for r in sc],
    "усього на сервері": [r["fan_srv"] - r["tCall"] for r in sc],
    "до оновлення в інтерфейсі (WebSocket)": [r["fan_rcv"] - r["tCall"] for r in sc],
}
summary["scenario"] = {
    "cycles": len(sc),
    "stages_ms": {k: {"mean": round(st.mean(v), 2), "median": st.median(v), "min": min(v), "max": max(v)}
                  for k, v in stages.items()},
}
fig, ax = plt.subplots(figsize=(8.5, 2.4))
names = list(stages)[:3]
left = 0
for n, col in zip(names, [BLUE, ORANGE, AQUA]):
    m = st.mean(stages[n])
    ax.barh([0], [m], left=left, color=col, height=0.5, label=f"{n}: {m:.2f} мс")
    left += m
ui = st.mean(stages["до оновлення в інтерфейсі (WebSocket)"])
ax.barh([0], [ui - left], left=left, color="#c9c9c9", height=0.5,
        label=f"доставка в інтерфейс через WebSocket: {ui - left:.2f} мс")
ax.set_yticks([])
ax.set_xlabel("мс від виклику mqtt.publish (середнє за 20 циклів)")
ax.set_title(f"Затримка сценарію «перегрів → вентилятор»: {ui:.1f} мс до інтерфейсу")
ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.35), fontsize=8.5, ncol=1)
ax.grid(axis="y", visible=False)
fig.savefig(OUT / "charts" / "d2_scenario.png")
plt.close(fig)


# ---------- 3. Навантаження: ресурси ----------
def read_stats(p):
    rows = []
    with p.open(encoding="utf-8-sig") as f:
        for r in csv.reader(f):
            if not r or r[0].startswith("time"):
                continue
            m = re.match(r"([\d.]+)(\w+)", r[3])
            mem = float(m.group(1)) * {"MiB": 1, "GiB": 1024, "KiB": 1 / 1024, "MB": 1, "kB": 1 / 1024}[m.group(2)]
            rows.append((int(r[0]) / 1000, r[1], float(r[2].rstrip("%")), mem))
    return rows


resources = {}
mem_by_run = {}
for k in (1, 2):
    rows = read_stats(IN / "load" / f"docker_stats_run{k}.csv")
    log = json.loads((IN / "load" / f"loadtest_log_run{k}.json").read_text())
    idle = [r for r in rows if r[0] < log[0]["start"] - 15]
    windows = [("простій", idle)] + [(s["rate"], [r for r in rows if s["start"] + 2 <= r[0] <= s["end"]]) for s in log]
    mem_by_run[k] = {str(label): round(st.mean([r[3] for r in sel if r[1] == "homeassistant"]), 1)
                     for label, sel in windows}
    after = [r[3] for r in rows if r[1] == "homeassistant" and r[0] > log[-1]["end"] + 3]
    mem_by_run[k]["після тесту"] = round(st.mean(after), 1) if after else None
    for label, sel in windows:
        for name in ("homeassistant", "mosquitto"):
            c = [r[2] for r in sel if r[1] == name]
            m = [r[3] for r in sel if r[1] == name]
            resources.setdefault(str(label), {}).setdefault(name, {"cpu": [], "mem": []})
            resources[str(label)][name]["cpu"] += c
            resources[str(label)][name]["mem"] += m

res_table = {}
for label, d in resources.items():
    res_table[label] = {name: {"samples": len(v["cpu"]),
                               "cpu_mean": round(st.mean(v["cpu"]), 2), "cpu_max": round(max(v["cpu"]), 2),
                               "mem_mean": round(st.mean(v["mem"]), 1), "mem_max": round(max(v["mem"]), 1)}
                        for name, v in d.items()}
summary["resources"] = res_table
summary["memory_by_run_mib"] = mem_by_run

# ---------- 4. Навантаження: затримка ----------
lat = json.loads((IN / "load" / "latency_run2.json").read_text())["out"]
logs = {k: json.loads((IN / "load" / f"loadtest_log_run{k}.json").read_text()) for k in (1, 2)}
sent = {str(s["rate"]): s["sent"] for s in logs[2]}
summary["load_latency_ms"] = {r: {**v, "sent": sent[r], "loss_pct": round(100 * (1 - v["unique"] / sent[r]), 3)}
                              for r, v in lat.items()}
rates = sorted(lat, key=int)

fig, ax = plt.subplots(figsize=(8, 4))
xs = range(len(rates))
p50 = [lat[r]["p50"] for r in rates]
p95 = [lat[r]["p95"] for r in rates]
p99 = [lat[r]["p99"] for r in rates]
mx = [lat[r]["max"] for r in rates]
ax.plot(xs, p50, marker="o", color=BLUE, linewidth=2, label="медіана")
ax.plot(xs, p95, marker="o", color=ORANGE, linewidth=2, label="95-й перцентиль")
ax.plot(xs, p99, marker="o", color=AQUA, linewidth=2, label="99-й перцентиль")
ax.plot(xs, mx, marker="o", color=INK2, linewidth=1.5, linestyle="--", label="максимум (поодинокі сплески)")
ax.set_yscale("log")
ax.set_xticks(list(xs), [f"{r}/с" for r in rates])
ax.set_xlabel("частота повідомлень MQTT")
ax.set_ylabel("затримка, мс (логарифмічна шкала)")
ax.set_title("Затримка MQTT → машина станів під навантаженням (без втрат)")
ax.legend(frameon=False, fontsize=9, loc="upper left")
ax.grid(axis="x", visible=False)
fig.savefig(OUT / "charts" / "d3_load_latency.png")
plt.close(fig)

fig, (a1, a2) = plt.subplots(1, 2, figsize=(9.5, 3.8))
labels = ["простій"] + rates
cpu_ha = [res_table[label]["homeassistant"]["cpu_mean"] for label in labels]
cpu_mq = [res_table[label]["mosquitto"]["cpu_mean"] for label in labels]
mem_ha = [res_table[label]["homeassistant"]["mem_mean"] for label in labels]
xl = ["0\n(простій)"] + rates
a1.plot(range(len(labels)), cpu_ha, marker="o", color=BLUE, linewidth=2, label="homeassistant")
a1.plot(range(len(labels)), cpu_mq, marker="o", color=AQUA, linewidth=2, label="mosquitto")
for i, v in enumerate(cpu_ha):
    a1.text(i, v + 0.8, f"{v:.1f}", ha="center", fontsize=8, color=INK)
a1.set_xticks(range(len(labels)), xl)
a1.set_xlabel("повідомлень/с (шкала нерівномірна)")
a1.set_ylabel("CPU, % одного ядра")
a1.set_title("Завантаження процесора")
a1.legend(frameon=False, fontsize=9)
a1.grid(axis="x", visible=False)
allm = []
for k, col in ((1, BLUE), (2, ORANGE)):
    ys = [mem_by_run[k][label] for label in labels]
    allm += ys
    a2.plot(range(len(labels)), ys, marker="o", color=col, linewidth=2, label=f"прогін {k}")
    a2.text(len(labels) - 1 + 0.15, ys[-1], f"{ys[-1]:.0f}", va="center", fontsize=8, color=INK)
    a2.text(-0.15, ys[0], f"{ys[0]:.0f}", va="center", ha="right", fontsize=8, color=INK)
a2.legend(frameon=False, fontsize=9, loc="upper left")
mem_ha = allm
a2.set_xticks(range(len(labels)), xl)
a2.set_xlabel("повідомлень/с (шкала нерівномірна)")
a2.set_ylabel("пам'ять контейнера homeassistant, МіБ")
a2.set_title("Використання пам'яті")
a2.set_ylim(min(mem_ha) - 10, max(mem_ha) + 15)
a2.set_xlim(-0.8, len(labels) - 0.2)
a2.grid(axis="x", visible=False)
fig.tight_layout()
fig.savefig(OUT / "charts" / "d4_resources.png")
plt.close(fig)

# лінійна оцінка вартості одного повідомлення
pts = [(int(r), res_table[r]["homeassistant"]["cpu_mean"] - res_table["простій"]["homeassistant"]["cpu_mean"])
       for r in rates]
num = sum(x * y for x, y in pts)
den = sum(x * x for x, _ in pts)
slope = num / den  # % CPU на 1 повід./с
summary["cpu_cost"] = {"pct_core_per_msg_per_s": round(slope, 4),
                       "cpu_ms_per_message": round(slope * 10, 3),
                       "est_max_msgs_per_s_one_core": round(100 / slope)}
(OUT / "dynamic_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
print(json.dumps(summary, ensure_ascii=False, indent=1))
