"""v3 recommendation: a regression model learns how much one hour of heating warms the home,
then finds the lowest heater power that reaches the target in one hour. The efficiency
classifier from ecobrain.py labels that power."""
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import KFold, cross_val_score

from ecobrain import train_efficiency_classifier

TARGET_TEMPERATURE = 18.0
PROGRESS_CSV = 'static/progresses.csv'
REGRESSION_FEATURES = ['heater_kw', 'indoor_before', 'humidity_lack']
POWER_STEP_KW = 0.05


def _heating_hours(df):
    """Rows for real heating hours, with the indoor temperature at the start of each hour."""
    hours = df[df['duration'] > 0].copy()
    hours['indoor_before'] = TARGET_TEMPERATURE - hours['temperature_lack'] - hours['rising_heat']
    return hours


def train_regressor(hours, log):
    """Compare three regression models on 'temperature gain in one hour' and keep the best.

    Models are scored with 5-fold cross-validation, which is steadier than one split. When two
    scores are within 0.005 R², the simpler model (listed first) wins.
    """
    X = hours[REGRESSION_FEATURES]
    y = hours['rising_heat']

    models = {
        'Linear Regression': LinearRegression(),
        'Random Forest Regressor': RandomForestRegressor(random_state=42),
        'Gradient Boosting Regressor': GradientBoostingRegressor(random_state=42),
    }
    folds = KFold(n_splits=5, shuffle=True, random_state=42)
    scores = []
    for name, model in models.items():
        r2 = cross_val_score(model, X, y, cv=folds, scoring='r2').mean()
        mae = -cross_val_score(model, X, y, cv=folds, scoring='neg_mean_absolute_error').mean()
        scores.append({'Model': name, 'R²': r2, 'MAE (°C)': mae})
    table = pd.DataFrame(scores)
    log("Regression models (temperature gain in one hour, 5-fold cross-validation):\n" + table.to_string(index=False))

    best_r2 = table['R²'].max()
    best_name = table.loc[table['R²'] >= best_r2 - 0.005, 'Model'].iloc[0]  # simplest of the near-best
    best = models[best_name]
    best.fit(X, y)  # retrain on every heating hour
    log(f"The chosen regression model is: {best_name}")
    return best, best_name


def lowest_power_for_gain(model, needed_gain, indoor_temp, humidity_lack, max_kw):
    """Lowest heater power (kW) whose predicted one-hour gain reaches `needed_gain`, or None."""
    powers = np.arange(POWER_STEP_KW, max_kw + POWER_STEP_KW / 2, POWER_STEP_KW)
    candidates = pd.DataFrame({
        'heater_kw': powers,
        'indoor_before': indoor_temp,
        'humidity_lack': humidity_lack,
    })
    gains = model.predict(candidates[REGRESSION_FEATURES])
    reaching = np.nonzero(gains >= needed_gain)[0]
    return float(powers[reaching[0]]) if len(reaching) else None


def recommend(indoor_temp, indoor_humidity, max_kw, debug_mode=True):
    """Recommended heater power for the current reading, its efficiency label and the training log."""
    log_messages = []

    def log(message):
        if debug_mode:
            print(message)
        log_messages.append(message)

    result = {'recommended_kw': None, 'reaches_target_in_one_hour': None, 'efficiency': None,
              'regression_model': None, 'classifier': None}

    if indoor_temp >= TARGET_TEMPERATURE:
        log("The room is already at the target temperature; no heating needed.")
        result.update(recommended_kw=0.0, reaches_target_in_one_hour=True)
        return result, log_messages

    df = pd.read_csv(PROGRESS_CSV)
    df.columns = df.columns.str.strip()
    log(f"Loaded {len(df)} rows from {PROGRESS_CSV}")

    # 1. Regression: how much power reaches 18 °C in one hour from the current reading?
    regressor, regressor_name = train_regressor(_heating_hours(df), log)
    needed_gain = TARGET_TEMPERATURE - indoor_temp
    humidity_lack = 70 - indoor_humidity
    power = lowest_power_for_gain(regressor, needed_gain, indoor_temp, humidity_lack, max_kw)
    reaches = power is not None
    if not reaches:
        power = max_kw
        log(f"Even {max_kw} kW is not predicted to reach {TARGET_TEMPERATURE} °C in one hour; recommending the maximum.")
    log(f"Recommended heater power: {power:.2f} kW (needs +{needed_gain:.2f} °C in one hour)")

    # 2. Classification: how efficient is that power?
    classifier, classifier_name = train_efficiency_classifier(df, log)
    efficiency = None
    if classifier is not None:
        planned_hour = pd.DataFrame([{
            'heater_kw': power,
            'rising_heat': needed_gain,
            'energy_kwh_total': power,  # one hour at `power` kW
            'temperature_lack': 0.0,
            'humidity_lack': humidity_lack,
        }])
        efficiency = str(classifier.predict(planned_hour)[0]).strip("'")
        log(f"Predicted efficiency of {power:.2f} kW: {efficiency}")

    result.update(recommended_kw=round(power, 2), reaches_target_in_one_hour=reaches, efficiency=efficiency,
                  regression_model=regressor_name, classifier=classifier_name)
    return result, log_messages
