"""Генератор навантаження для динамічного аналізу Home Assistant.

Публікує в топік home/loadtest/sensor повідомлення {"ts": <час відправлення>, "seq": n, "rate": r}
ступенями зі зростаючою частотою. Home Assistant записує ts у стан датчика
sensor.navantazhuvalnii_test, тож затримка = час події state_changed - ts.

Змінні середовища: RATES (через кому, повідомлень/с), STEP (секунд на ступінь), PAUSE (пауза між ступенями).
"""
import json
import os
import time

import paho.mqtt.client as mqtt

RATES = [int(r) for r in os.getenv("RATES", "1,10,50,100,200,500").split(",")]
STEP = float(os.getenv("STEP", "30"))
PAUSE = float(os.getenv("PAUSE", "10"))
TOPIC = "home/loadtest/sensor"

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="loadtest-generator")
client.connect(os.getenv("MQTT_HOST", "mosquitto"), 1883)
client.loop_start()

seq = 0
log = []
for rate in RATES:
    period = 1.0 / rate
    start = time.time()
    sent = 0
    next_t = start
    print(f"=== ступінь {rate} повід./с, {STEP} с", flush=True)
    while time.time() - start < STEP:
        seq += 1
        client.publish(TOPIC, json.dumps({"ts": round(time.time(), 6), "seq": seq, "rate": rate}), qos=0)
        sent += 1
        next_t += period
        delay = next_t - time.time()
        if delay > 0:
            time.sleep(delay)
    real = sent / (time.time() - start)
    log.append({"rate": rate, "sent": sent, "start": start, "end": time.time(), "real_rate": round(real, 1)})
    print(f"    відправлено {sent}, фактична частота {real:.1f}/с", flush=True)
    time.sleep(PAUSE)

client.loop_stop()
with open("/app/loadtest_log.json", "w") as f:
    json.dump(log, f, indent=1)
print("ГОТОВО", flush=True)
