"""Settings and helpers shared by the three engines."""
import csv

import numpy as np
import pandas as pd

PROGRESS_CSV = 'static/progresses.csv'
PROGRESS_COLUMNS = ['duration', 'heater_kw', 'rising_heat', 'temperature_lack', 'humidity_lack', 'energy_kwh_total', 'efficiency']

HOUSE_SIZE_M2 = 50
TARGET_TEMPERATURE = 18.0
TARGET_HUMIDITY = 70
TOTAL_RUNS = 20
FIRST_HOUR_KW = 0.25   # heater power in the first hour, doubled every hour
MAX_HEATER_KW = 35     # most the heater can give (a large combi boiler at full power)

HIGH = "'High-Efficient'"
MEDIUM = "'Medium-Efficient'"
LOW = "'Low-Efficient'"


def start_row(temperature_lack, humidity_lack):
    """The 'hour 0' row every run starts with: no heating yet."""
    return (0, 0, 0, format(temperature_lack, '.2f'), humidity_lack, 0, LOW)


def save_rows(rows):
    """Write all heating hours to the progress CSV, then add ±5 % measurement noise to the features."""
    with open(PROGRESS_CSV, 'w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(PROGRESS_COLUMNS)
        writer.writerows(rows)

    data = pd.read_csv(PROGRESS_CSV)
    rng = np.random.default_rng()
    for column in ['heater_kw', 'rising_heat', 'temperature_lack', 'humidity_lack', 'energy_kwh_total']:
        data[column] = (data[column] * rng.normal(1.0, 0.05, len(data))).round(3)
    data.to_csv(PROGRESS_CSV, index=False)
    return data


def make_logger(log_messages):
    def log(message):
        print(message)
        log_messages.append(message)
    return log
