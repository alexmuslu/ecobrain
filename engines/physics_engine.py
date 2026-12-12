"""v2: a heat-balance formula simulates each hour.

Every hour is labelled by energy per °C gained, compared with the home's heat capacity, and the
recommendation is the average power of the hours the classifier calls High-Efficient.
"""
from ecobrain import average_of_high_efficient
from engines.common import (FIRST_HOUR_KW, HIGH, HOUSE_SIZE_M2, LOW, MAX_HEATER_KW, MEDIUM,
                            TARGET_HUMIDITY, TARGET_TEMPERATURE, TOTAL_RUNS, make_logger, save_rows, start_row)
from simulator import heat_capacity, simulate_heating

MAX_HEATING_HOURS = 8
HIGH_EFFICIENCY_RATIO = 1.25    # kJ per °C, compared with the kJ per °C with no heat loss
MEDIUM_EFFICIENCY_RATIO = 1.75


def heating_run(indoor, outdoor, first_kw=FIRST_HOUR_KW, steps=1):
    """One run from the indoor reading: double the power every hour until the room reaches 18 °C."""
    indoor_temp = float(indoor['temperature'])
    humidity = float(indoor['humidity'])
    outdoor_temp = float(outdoor['temperature'])
    capacity = heat_capacity(HOUSE_SIZE_M2, indoor_temp, humidity)

    temperature_lack = TARGET_TEMPERATURE - indoor_temp
    humidity_lack = TARGET_HUMIDITY - int(humidity)
    rows = [start_row(temperature_lack, humidity_lack)]
    power = first_kw
    total_kwh = 0
    hour = 1
    while temperature_lack > 0 and hour <= MAX_HEATING_HOURS:
        gained = simulate_heating(power, HOUSE_SIZE_M2, indoor_temp, outdoor_temp, humidity, steps=steps)
        indoor_temp += gained
        temperature_lack -= gained
        total_kwh += power

        if gained <= 0:
            label = LOW
        else:
            ratio = (power * 3600 / gained) / capacity
            label = HIGH if ratio <= HIGH_EFFICIENCY_RATIO else MEDIUM if ratio <= MEDIUM_EFFICIENCY_RATIO else LOW
        rows.append((hour, power, format(gained, '.2f'), format(temperature_lack, '.2f'), humidity_lack, total_kwh, label))

        if temperature_lack <= 0:
            break
        power = min(power * 2, MAX_HEATER_KW)
        hour += 1
    return rows


def run(indoor, outdoor, progress):
    rows = []
    for i in range(TOTAL_RUNS):
        progress(round(i / TOTAL_RUNS * 90), f'Simulating heating run {i + 1}/{TOTAL_RUNS}')
        rows.extend(heating_run(indoor, outdoor))

    progress(90, 'Training ML models')
    log_messages = []
    data = save_rows(rows)
    power, classifier = average_of_high_efficient(data, make_logger(log_messages))
    return {
        'recommended_kw': power,
        'efficiency': 'High-Efficient' if power is not None else None,  # average of the High-Efficient hours
        'models': {'regression': None, 'classifier': classifier},
        'log_messages': log_messages,
    }
