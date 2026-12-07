# Аналіз архітектури Home Assistant

Атестаційне завдання, зимовий семестр 2026–2027. Об'єкт аналізу — платформа домашньої автоматизації [Home Assistant Core](https://github.com/home-assistant/core) версії **2026.12.1** (ліцензія Apache 2.0).

Репозиторій містить робочий стенд (Home Assistant у Docker з імітацією пристроїв), UML-діаграми та опис архітектури мовою Acme ADL, а також скрипти і результати статичного й динамічного аналізу.

## Структура

| Каталог | Вміст |
|---|---|
| `config/` | конфігурація Home Assistant: `configuration.yaml`, `automations.yaml`, `scripts.yaml` |
| `dashboard/` | дашборд «Курсова: клімат» (експорт із Home Assistant) |
| `simulator/` | `sensor_sim.py` — симулятор датчика температури й вологості (MQTT); `loadtest.py` — генератор навантаження |
| `diagrams/` | UML-діаграми (PlantUML) і опис архітектури мовою Acme ADL: `src/`, `png/`, `svg/` |
| `metrics/METRICS.md` | статичний аналіз: обсяг коду, цикломатична складність, індекс підтримуваності, метрики Холстеда, зв'язність модулів |
| `metrics/dynamic/` | динамічний аналіз: час запуску, затримки сценарію, навантажувальний тест, CPU і пам'ять (`DYNAMIC.md`, графіки, сирі дані) |
| `metrics/scripts/` | скрипти збору й обробки метрик |

## Запуск стенду

Потрібен Docker (Docker Desktop або Docker Engine). Команди для PowerShell:

```powershell
docker network create ha-net

docker run -d --name homeassistant --restart unless-stopped --network ha-net `
  -p 8123:8123 -e TZ=Europe/Kyiv `
  -v ${PWD}\config:/config homeassistant/home-assistant:2026.12.1

docker run -d --name mosquitto --restart unless-stopped --network ha-net `
  -p 1883:1883 eclipse-mosquitto:2 mosquitto -c /mosquitto-no-auth.conf

docker run -d --name sensor-sim --restart unless-stopped --network ha-net `
  -v ${PWD}\simulator:/app python:3.12-slim `
  sh -c "pip install -q paho-mqtt && python -u /app/sensor_sim.py"
```

Далі:

1. Відкрити `http://localhost:8123`, створити обліковий запис.
2. «Налаштування → Пристрої та служби → Додати інтеграцію → MQTT», брокер `mosquitto`, порт `1883`.
3. Створити дашборд і вставити вміст `dashboard/kursova_klimat.json` у режимі редагування (необов'язково).

Кнопки «Перегрів 28°», «Прохолода 20°» і «Авто» на дашборді керують симулятором через топік `home/livingroom/sim/override`.

## Основні результати

- Ядро — 5 % коду Python (66,5 тис. рядків із 1,33 млн); модуль `core.py` імпортують 99,7 % інтеграцій.
- 96 % функцій ядра мають цикломатичну складність ≤ 10; залежності спрямовані до стабільних модулів (I ≈ 0 для `core`, `const`, `exceptions`).
- Сценарій «перегрів → вентилятор»: 3,5 мс на сервері, ~14 мс до оновлення в інтерфейсі.
- Навантаження до 500 повідомлень MQTT/с: 0 втрат, 99 % повідомлень ≤ ~1 мс, ~0,46 мс CPU на повідомлення.

## Відтворення метрик

```bash
git clone --depth 1 --branch 2026.12.1 https://github.com/home-assistant/core.git ha-core
uv venv -p 3.14 venv && uv pip install -p venv radon lizard matplotlib numpy
npm install -g cloc
export PATH=$PWD/venv/bin:$PATH
bash metrics/scripts/collect.sh ha-core raw
python metrics/scripts/analyze.py raw ha-core out
python metrics/scripts/charts.py out/summary.json out/charts
python metrics/scripts/dyn_analyze.py metrics/dynamic/data out-dyn
```

Діаграми: `java -jar plantuml.jar -tpng -o ../png diagrams/src/*.puml`.
