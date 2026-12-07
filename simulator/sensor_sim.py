"""Симулятор датчика температури та вологості для Home Assistant.

Кожні INTERVAL секунд публікує JSON у топік home/livingroom/climate:
    {"temperature": 24.7, "humidity": 48.2, "ts": 1765130000.123}

Температура плавно коливається за синусоїдою (базова 22 °C, амплітуда 5 °C,
період PERIOD секунд) з невеликим шумом, тож регулярно перетинає поріг 25 °C.

Ручне керування (для демонстрації на захисті):
    опублікувати число в home/livingroom/sim/override  -> зафіксувати температуру
    опублікувати "auto" у той самий топік               -> повернутися до синусоїди
"""
import json
import math
import os
import random
import time

import paho.mqtt.client as mqtt

BROKER = os.getenv("MQTT_HOST", "mosquitto")
PORT = int(os.getenv("MQTT_PORT", "1883"))
INTERVAL = float(os.getenv("INTERVAL", "5"))
PERIOD = float(os.getenv("PERIOD", "600"))

STATE_TOPIC = "home/livingroom/climate"
OVERRIDE_TOPIC = "home/livingroom/sim/override"

override = None


def on_connect(client, userdata, flags, reason_code, properties=None):
    print(f"Підключено до брокера {BROKER}:{PORT} (код {reason_code})", flush=True)
    client.subscribe(OVERRIDE_TOPIC)


def on_message(client, userdata, msg):
    global override
    payload = msg.payload.decode().strip()
    if payload.lower() == "auto":
        override = None
        print("Режим: автоматичний (синусоїда)", flush=True)
    else:
        try:
            override = float(payload)
            print(f"Режим: ручний, температура {override} °C", flush=True)
        except ValueError:
            print(f"Невідома команда: {payload!r}", flush=True)


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="livingroom-sensor-sim")
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(BROKER, PORT, keepalive=60)
    client.loop_start()

    start = time.time()
    while True:
        t = time.time() - start
        if override is None:
            temperature = 22 + 5 * math.sin(2 * math.pi * t / PERIOD) + random.uniform(-0.3, 0.3)
        else:
            temperature = override + random.uniform(-0.1, 0.1)
        humidity = 50 - 8 * math.sin(2 * math.pi * t / PERIOD) + random.uniform(-1, 1)

        payload = {
            "temperature": round(temperature, 2),
            "humidity": round(humidity, 1),
            "ts": round(time.time(), 3),
        }
        client.publish(STATE_TOPIC, json.dumps(payload), qos=0)
        print(json.dumps(payload), flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
