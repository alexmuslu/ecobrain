"""v1: an OpenAI model estimates how much the home warms up each hour.

The 20 runs ask the model in parallel. Each hour is labelled by kWh per °C gained, ranked within
the demo, and the recommendation is the average power of the hours the classifier calls High-Efficient.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed

from ecobrain import average_of_high_efficient
from engines.common import (FIRST_HOUR_KW, HIGH, HOUSE_SIZE_M2, LOW, MAX_HEATER_KW, MEDIUM,
                            TARGET_HUMIDITY, TARGET_TEMPERATURE, TOTAL_RUNS, make_logger, save_rows, start_row)
from gptapi import ask_ai

MAX_HEATING_HOURS = 12  # stops a run if the model keeps answering 0


def heating_run(indoor, outdoor):
    """One run: double the power every hour until the room reaches 18 °C. Rows have no label yet."""
    temperature_lack = TARGET_TEMPERATURE - float(indoor['temperature'])
    humidity_lack = TARGET_HUMIDITY - int(float(indoor['humidity']))
    rows = [start_row(temperature_lack, humidity_lack)]
    power = FIRST_HOUR_KW
    total_kwh = 0
    hour = 1
    while temperature_lack > 0 and hour <= MAX_HEATING_HOURS:
        answer = ask_ai(str(power), str(HOUSE_SIZE_M2), str(outdoor['temperature']), str(outdoor['humidity']))
        try:
            gained = float(answer)
        except ValueError:
            print(f"Invalid response from AI: {answer}")
            break
        temperature_lack -= gained
        total_kwh += power
        rows.append((hour, power, format(gained, '.2f'), format(temperature_lack, '.2f'), humidity_lack, total_kwh, None))
        if temperature_lack <= 0:
            break
        power = min(power * 2, MAX_HEATER_KW)
        hour += 1
    return rows


def label_by_rank(rows):
    """Rank the heating hours by kWh per °C gained: cheapest third High, middle third Medium, rest Low."""
    def kwh_per_degree(row):
        hour, power, gained = row[0], row[1], float(row[2])
        return power / gained if hour > 0 and gained > 0 else None

    costs = sorted(c for c in map(kwh_per_degree, rows) if c is not None)
    high_limit = costs[len(costs) // 3] if costs else 0
    medium_limit = costs[2 * len(costs) // 3] if costs else 0
    labelled = []
    for row in rows:
        cost = kwh_per_degree(row)
        label = LOW if cost is None or cost > medium_limit else MEDIUM if cost > high_limit else HIGH
        labelled.append((*row[:6], label))
    return labelled


def run(indoor, outdoor, progress):
    progress(0, f'Running {TOTAL_RUNS} heating runs')
    rows = []
    with ThreadPoolExecutor(max_workers=TOTAL_RUNS) as pool:
        futures = [pool.submit(heating_run, indoor, outdoor) for _ in range(TOTAL_RUNS)]
        for done, future in enumerate(as_completed(futures), start=1):
            rows.extend(future.result())
            progress(round(done / TOTAL_RUNS * 90), f'Finished heating run {done}/{TOTAL_RUNS}')

    progress(90, 'Training ML models')
    log_messages = []
    data = save_rows(label_by_rank(rows))
    power, classifier = average_of_high_efficient(data, make_logger(log_messages))
    return {
        'recommended_kw': power,
        'efficiency': 'High-Efficient' if power is not None else None,  # average of the High-Efficient hours
        'models': {'regression': None, 'classifier': classifier},
        'log_messages': log_messages,
    }
