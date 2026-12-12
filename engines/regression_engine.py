"""v3: the physics simulation, then a regression model for the power that reaches 18 °C in one hour
and the efficiency classifier for its label.

Each run starts at its own power (0.25 kW to 16 kW) and is simulated in one-minute steps, so the
models see many powers at today's reading.
"""
from engines.common import FIRST_HOUR_KW, MAX_HEATER_KW, TOTAL_RUNS, save_rows
from engines.physics_engine import heating_run
from recommender import recommend


def run(indoor, outdoor, progress):
    rows = []
    for i in range(TOTAL_RUNS):
        progress(round(i / TOTAL_RUNS * 90), f'Simulating heating run {i + 1}/{TOTAL_RUNS}')
        first_kw = FIRST_HOUR_KW * 2 ** (6 * i / (TOTAL_RUNS - 1))  # 0.25 kW to 16 kW
        rows.extend(heating_run(indoor, outdoor, first_kw=first_kw, steps=60))

    progress(90, 'Training ML models')
    save_rows(rows)
    result, log_messages = recommend(float(indoor['temperature']), float(indoor['humidity']), MAX_HEATER_KW)
    return {
        'recommended_kw': result['recommended_kw'],
        'efficiency': result['efficiency'],
        'models': {'regression': result['regression_model'], 'classifier': result['classifier']},
        'log_messages': log_messages,
    }
