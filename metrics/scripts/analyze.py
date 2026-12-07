"""Статичний аналіз Home Assistant Core: зведення метрик для пояснювальної записки.

Вхід:  каталог raw/ з результатами cloc, radon (cc, mi, raw, hal) і lizard
       та шлях до клону репозиторію home-assistant/core.
Вихід: summary.json з усіма зведеними числами.

Запуск: python analyze.py <raw_dir> <ha_core_repo> <out_dir>
"""
import ast
import csv
import json
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

RAW, REPO, OUT = (Path(p) for p in sys.argv[1:4])
OUT.mkdir(parents=True, exist_ok=True)
HA = REPO / "homeassistant"
SCOPES = ["core", "demo", "mqtt"]


def load(name):
    return json.loads((RAW / name).read_text())


# ---------- 1. Обсяг коду (cloc) ----------
def cloc_summary(name):
    d = load(name)
    py = d.get("Python", {})
    return {
        "py_files": py.get("nFiles", 0),
        "py_code": py.get("code", 0),
        "py_comment": py.get("comment", 0),
        "py_blank": py.get("blank", 0),
        "all_files": d["SUM"]["nFiles"],
        "all_code": d["SUM"]["code"],
    }


size = {
    "whole_homeassistant": cloc_summary("cloc_homeassistant.json"),
    "core": cloc_summary("cloc_core.json"),
    "demo": cloc_summary("cloc_demo.json"),
    "mqtt": cloc_summary("cloc_mqtt.json"),
    "tests": cloc_summary("cloc_tests.json"),
}

byfile = load("cloc_core_byfile.json")
core_parts = defaultdict(lambda: {"files": 0, "code": 0, "comment": 0})
for f, v in byfile.items():
    if f in ("header", "SUM"):
        continue
    parts = f.lstrip("./").split("/")
    key = parts[0] if len(parts) > 1 else "кореневі модулі"
    core_parts[key]["files"] += 1
    core_parts[key]["code"] += v["code"]
    core_parts[key]["comment"] += v["comment"]
largest_core_files = sorted(
    ({"file": f.lstrip("./"), "code": v["code"]} for f, v in byfile.items()
     if f not in ("header", "SUM") and not f.startswith("./generated")),
    key=lambda x: -x["code"],
)[:10]


# ---------- 2. Цикломатична складність (radon cc) ----------
RANKS = [("A", 1, 5), ("B", 6, 10), ("C", 11, 20), ("D", 21, 30), ("E", 31, 40), ("F", 41, 10**9)]


def rank(cc):
    return next(r for r, lo, hi in RANKS if lo <= cc <= hi)


def flatten_blocks(blocks):
    for b in blocks:
        if b["type"] in ("function", "method"):
            yield b
        if b["type"] == "class":
            yield from flatten_blocks(b.get("methods", []))
        yield from flatten_blocks(b.get("closures", []))


def cc_summary(name):
    d = load(name)
    funcs, seen = [], set()
    for f, blocks in d.items():
        if isinstance(blocks, dict):  # помилка парсингу
            continue
        for b in flatten_blocks(blocks):
            # radon перелічує методи і всередині класу, і окремо: прибираємо дублікати
            key = (f, b["name"], b["lineno"])
            if key in seen:
                continue
            seen.add(key)
            name_ = f"{b['classname']}.{b['name']}" if b.get("classname") else b["name"]
            funcs.append({"file": f.lstrip("./"), "name": name_, "cc": b["complexity"], "line": b["lineno"]})
    ccs = [x["cc"] for x in funcs]
    dist = Counter(rank(c) for c in ccs)
    return {
        "functions": len(funcs),
        "cc_mean": round(st.mean(ccs), 2),
        "cc_median": st.median(ccs),
        "cc_max": max(ccs),
        "share_A_B": round(100 * (dist["A"] + dist["B"]) / len(ccs), 1),
        "distribution": {r: dist.get(r, 0) for r, *_ in RANKS},
        "top10": sorted(funcs, key=lambda x: -x["cc"])[:10],
    }


cc = {s: cc_summary(f"cc_{s}.json") for s in SCOPES}


# ---------- 3. Індекс підтримуваності (radon mi) ----------
def mi_summary(name):
    d = load(name)
    vals = [(f.lstrip("./"), v["mi"], v["rank"]) for f, v in d.items() if "mi" in v]
    mis = [v for _, v, _ in vals]
    return {
        "files": len(vals),
        "mi_mean": round(st.mean(mis), 1),
        "mi_median": round(st.median(mis), 1),
        "mi_min": round(min(mis), 1),
        "ranks": dict(Counter(r for *_, r in vals)),
        "lowest5": [{"file": f, "mi": round(m, 1)} for f, m, _ in sorted(vals, key=lambda x: x[1])[:5]],
    }


mi = {s: mi_summary(f"mi_{s}.json") for s in SCOPES}


# ---------- 4. Сирі метрики (radon raw) ----------
def raw_summary(name):
    d = load(name)
    keys = ["loc", "lloc", "sloc", "comments", "multi", "blank", "single_comments"]
    tot = {k: sum(v[k] for v in d.values() if "loc" in v) for k in keys}
    tot["comment_ratio_pct"] = round(100 * (tot["comments"] + tot["multi"]) / tot["loc"], 1)
    return tot


raw = {s: raw_summary(f"raw_{s}.json") for s in SCOPES}


# ---------- 5. Метрики Холстеда (radon hal) ----------
def hal_summary(name):
    d = load(name)
    tot = defaultdict(float)
    n = 0
    for v in d.values():
        if "total" not in v:
            continue
        t = v["total"]
        n += 1
        for k in ("volume", "effort", "bugs", "time"):
            tot[k] += t[k]
        tot["difficulty_sum"] += t["difficulty"]
    return {
        "files": n,
        "volume": round(tot["volume"]),
        "effort": round(tot["effort"]),
        "time_hours": round(tot["time"] / 3600, 1),
        "bugs": round(tot["bugs"], 1),
        "avg_difficulty": round(tot["difficulty_sum"] / n, 1),
    }


hal = {s: hal_summary(f"hal_{s}.json") for s in SCOPES}


# ---------- 6. Функції: довжина та параметри (lizard) ----------
def lizard_summary(name):
    rows = list(csv.reader((RAW / name).open()))
    nloc = [int(r[0]) for r in rows]
    params = [int(r[3]) for r in rows]
    ccn = [int(r[1]) for r in rows]
    return {
        "functions": len(rows),
        "nloc_mean": round(st.mean(nloc), 1),
        "nloc_max": max(nloc),
        "params_mean": round(st.mean(params), 2),
        "long_functions_gt50": sum(1 for x in nloc if x > 50),
        "many_params_gt5": sum(1 for x in params if x > 5),
        "ccn_gt15": sum(1 for x in ccn if x > 15),
    }


liz = {s: lizard_summary(f"lizard_{s}.csv") for s in SCOPES}


# ---------- 7. Зв'язність модулів ядра (імпорти) ----------
CORE_MODULES = ["core", "config_entries", "loader", "setup", "bootstrap", "config",
                "core_config", "data_entry_flow", "exceptions", "const", "requirements", "runner"]
HELPERS = ["entity", "entity_platform", "entity_component", "entity_registry", "device_registry",
           "config_validation", "event", "service", "template", "script", "update_coordinator",
           "dispatcher", "storage", "selector", "aiohttp_client"]
TRACKED = [f"homeassistant.{m}" for m in CORE_MODULES] + [f"homeassistant.helpers.{h}" for h in HELPERS]


def module_name(path: Path) -> str:
    rel = path.relative_to(REPO).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def imports_of(path: Path, modname: str):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return set()
    pkg = modname if path.name == "__init__.py" else modname.rsplit(".", 1)[0]
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = pkg.split(".")
                base = base[: len(base) - (node.level - 1)]
                mod = ".".join(base + ([node.module] if node.module else []))
            else:
                mod = node.module or ""
            out.add(mod)
            out.update(f"{mod}.{a.name}" for a in node.names)
    return out


def resolve(imps):
    """Залишити лише відстежувані модулі ядра."""
    return {t for t in TRACKED for i in imps if i == t}


core_files = [p for p in HA.rglob("*.py") if "components" not in p.parts and "generated" not in p.parts]
comp_files = list((HA / "components").rglob("*.py"))

ca_core = Counter()     # скільки модулів ядра імпортують модуль
ce_core = Counter()     # скільки відстежуваних модулів імпортує модуль
for p in core_files:
    m = module_name(p)
    deps = resolve(imports_of(p, m)) - {m}
    for d in deps:
        ca_core[d] += 1
    if m in TRACKED:
        ce_core[m] = len(deps)

comp_users = defaultdict(set)  # модуль ядра -> множина інтеграцій, що його імпортують
for p in comp_files:
    m = module_name(p)
    integration = p.relative_to(HA / "components").parts[0]
    for d in resolve(imports_of(p, m)):
        comp_users[d].add(integration)

n_integrations = len([d for d in (HA / "components").iterdir() if (d / "manifest.json").exists()])
n_code_integrations = len([
    d for d in (HA / "components").iterdir() if (d / "manifest.json").exists()
    and json.loads((d / "manifest.json").read_text()).get("integration_type") != "virtual"])
coupling = []
for t in TRACKED:
    ca = ca_core[t] + len(comp_users[t])
    ce = ce_core[t]
    coupling.append({
        "module": t.replace("homeassistant.", ""),
        "Ca_core_modules": ca_core[t],
        "Ca_integrations": len(comp_users[t]),
        "integrations_pct": round(100 * len(comp_users[t]) / n_code_integrations, 1),
        "Ce": ce,
        "instability": round(ce / (ca + ce), 3) if ca + ce else None,
    })
coupling.sort(key=lambda x: -x["Ca_integrations"])


# ---------- 8. Екосистема інтеграцій (manifest.json) ----------
iot, itype, quality = Counter(), Counter(), Counter()
loc_by_integration = {}
virtual = set()
for d in (HA / "components").iterdir():
    mf = d / "manifest.json"
    if not mf.exists():
        continue
    m = json.loads(mf.read_text())
    if m.get("integration_type") == "virtual":
        virtual.add(d.name)  # лише manifest.json, перенаправляє на іншу інтеграцію
    iot[m.get("iot_class", "—")] += 1
    itype[m.get("integration_type", "integration")] += 1
    quality[m.get("quality_scale", "не вказано")] += 1
    loc_by_integration[d.name] = sum(
        sum(1 for line in f.read_text(encoding="utf-8", errors="ignore").splitlines()
            if line.strip() and not line.strip().startswith("#"))
        for f in d.rglob("*.py"))
locs = sorted(v for k, v in loc_by_integration.items() if k not in virtual)
integrations = {
    "count": n_integrations,
    "virtual": len(virtual),
    "with_code": n_integrations - len(virtual),
    "iot_class": dict(iot.most_common()),
    "integration_type": dict(itype.most_common()),
    "quality_scale": dict(quality.most_common()),
    "loc_median": st.median(locs),
    "loc_mean": round(st.mean(locs)),
    "loc_p90": locs[int(0.9 * len(locs))],
    "largest10": sorted(loc_by_integration.items(), key=lambda x: -x[1])[:10],
    "demo_loc_rank": sorted(loc_by_integration, key=lambda k: -loc_by_integration[k]).index("demo") + 1,
    "mqtt_loc_rank": sorted(loc_by_integration, key=lambda k: -loc_by_integration[k]).index("mqtt") + 1,
}

summary = {
    "version": "2026.12.1",
    "size": size,
    "core_parts": dict(sorted(core_parts.items(), key=lambda x: -x[1]["code"])),
    "largest_core_files": largest_core_files,
    "cc": cc, "mi": mi, "raw": raw, "halstead": hal, "lizard": liz,
    "coupling": coupling,
    "integrations": integrations,
    "all_loc_by_integration": {k: v for k, v in loc_by_integration.items() if k not in virtual},
}
(OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
print(json.dumps({k: v for k, v in summary.items() if k != "all_loc_by_integration"},
                 ensure_ascii=False, indent=1)[:9000])
