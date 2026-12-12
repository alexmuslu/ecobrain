# main.py
import os
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify
import requests
import csv
from pathlib import Path
from sklearn.preprocessing import MinMaxScaler
import pandas as pd
import numpy as np
from simulator import simulate_heating, heat_capacity
from flask_socketio import SocketIO
from recommender import recommend
from physics_check import check_recommendation

load_dotenv()

# v2 ships the physics simulator; v1 asks GPT
if Path(__file__).with_name('recommender.py').exists():
    APP_VERSION = 'v3'  # regression + classification
elif Path(__file__).with_name('simulator.py').exists():
    APP_VERSION = 'v2'  # physics simulator
else:
    APP_VERSION = 'v1'  # GPT

app = Flask(__name__)
socketio = SocketIO(app)

OPENWEATHERMAP_API_KEY = os.getenv('OPENWEATHERMAP_API_KEY')
INDOOR_CSV_PATH = 'static/dataindoor.csv'
OUTDOOR_CSV_PATH = 'static/dataoutdoor.csv'
PROGRESSES_CSV_PATH = 'static/progresses.csv'

HOUSE_SIZE_M2 = 50
TARGET_TEMPERATURE = 18.0
FIRST_HOUR_KW = 0.25        # heater power in the first hour, doubled every hour
MAX_HEATER_KW = 35          # most the heater can give (a large combi boiler at full power)
MAX_HEATING_HOURS = 8
# Efficiency = energy spent per °C gained, compared with the home's heat capacity
# (the cost of 1 °C with zero heat loss). Lower is better.
HIGH_EFFICIENCY_RATIO = 1.25
MEDIUM_EFFICIENCY_RATIO = 1.75

def append_to_progress_csv(hour_duration, heater_kw, rising_heat, temperature_lack, humidity_lack, energy_kwh_total, efficiency):
    with open(PROGRESSES_CSV_PATH, mode='a', newline='') as file:
        writer = csv.writer(file)
        writer.writerow([hour_duration, heater_kw, rising_heat, temperature_lack, humidity_lack, energy_kwh_total, efficiency])

def append_to_csv(file_path, data_dict):
    file_exists = Path(file_path).exists()
    with open(file_path, mode='a', newline='') as file:
        fieldnames = ['temperature', 'humidity', 'date']
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerow(data_dict)

def add_noise_to_csv(csv_path):
    """Add small (±5 %) measurement noise to the numeric feature columns."""
    data = pd.read_csv(csv_path, skipinitialspace=True)
    data.columns = data.columns.str.strip()
    rng = np.random.default_rng()
    for column in ['heater_kw', 'rising_heat', 'temperature_lack', 'humidity_lack', 'energy_kwh_total']:
        data[column] = (data[column] * rng.normal(1.0, 0.05, len(data))).round(3)
    data.to_csv(csv_path, index=False)
    return True

@app.route('/start-heating-demo', methods=['POST'])
def start_heating_demo():
    most_recent_indoor_info = read_most_recent_from_csv(INDOOR_CSV_PATH)
    most_recent_outdoor_info = read_most_recent_from_csv(OUTDOOR_CSV_PATH)

    if not most_recent_indoor_info or not most_recent_outdoor_info:
        return jsonify({'status': 'error', 'message': 'Missing recent weather information.'})

    with open(PROGRESSES_CSV_PATH, mode='w', newline='') as file:
        file.write("duration, heater_kw, rising_heat, temperature_lack, humidity_lack, energy_kwh_total, efficiency\n")

    total_runs = 20
    for i in range(total_runs):
        percent = round(i / total_runs * 90)  # simulation = 0-90%, model training = 90-100%
        socketio.emit('progress_update', {'percent': percent, 'progress': f'Simulating heating run {i + 1}/{total_runs}'})
        socketio.sleep(0)

        indoor_temp = float(most_recent_indoor_info['temperature'])
        indoor_humidity = float(most_recent_indoor_info['humidity'])
        outdoor_temp = float(most_recent_outdoor_info['temperature'])
        capacity = heat_capacity(HOUSE_SIZE_M2, indoor_temp, indoor_humidity)

        temperature_lack = TARGET_TEMPERATURE - indoor_temp
        humidity_lack = 70 - int(most_recent_indoor_info['humidity'])
        append_to_progress_csv(0, 0, 0, format(temperature_lack, '.2f'), humidity_lack, 0, "'Low-Efficient'")

        x = FIRST_HOUR_KW * 2 ** (6 * i / (total_runs - 1))  # this run's first-hour power: 0.25 kW to 16 kW
        total_kwh = 0
        hour_duration = 1
        efficiency = None
        while temperature_lack > 0 and hour_duration <= MAX_HEATING_HOURS:
            temperature_difference = simulate_heating(x, HOUSE_SIZE_M2, indoor_temp, outdoor_temp, indoor_humidity)
            indoor_temp += temperature_difference
            temperature_lack -= temperature_difference
            total_kwh += x

            # kJ spent per °C gained, relative to the zero-loss ideal (= heat capacity)
            if temperature_difference <= 0:
                efficiency = "'Low-Efficient'"
            else:
                ratio = (x * 3600 / temperature_difference) / capacity  # kJ per °C vs. kJ per °C with no heat loss
                if ratio <= HIGH_EFFICIENCY_RATIO:
                    efficiency = "'High-Efficient'"
                elif ratio <= MEDIUM_EFFICIENCY_RATIO:
                    efficiency = "'Medium-Efficient'"
                else:
                    efficiency = "'Low-Efficient'"

            append_to_progress_csv(hour_duration, x, format(temperature_difference, '.2f'), format(temperature_lack, '.2f'), humidity_lack, total_kwh, efficiency)

            if temperature_lack <= 0:
                break

            x = min(x * 2, MAX_HEATER_KW)  # double the power, up to the heater's maximum
            hour_duration += 1

    socketio.emit('progress_update', {'percent': 90, 'progress': 'Training ML models'})
    socketio.sleep(0)

    # Gürültü ekleyerek veri setini güncelle
    add_noise_to_csv(PROGRESSES_CSV_PATH)

    # Regression finds the power that reaches 18 °C in one hour; the classifier labels its efficiency
    recommendation, log_messages = recommend(
        float(most_recent_indoor_info['temperature']),
        float(most_recent_indoor_info['humidity']),
        MAX_HEATER_KW,
    )
    optimum_energy = recommendation['recommended_kw']
    physics = check_recommendation(
        optimum_energy,
        float(most_recent_indoor_info['temperature']),
        float(most_recent_outdoor_info['temperature']),
        float(most_recent_indoor_info['humidity']),
    )
    socketio.emit('progress_update', {'percent': 100, 'progress': 'Completed'})

    return jsonify({
        'status': 'success', 
        'message': 'Heating demo completed.', 
        'total_kwh': round(total_kwh, 2),
        'hour_duration': hour_duration, 
        'recommended_kw': optimum_energy,
        'physics': physics,
        'efficiency': recommendation['efficiency'],
        'reaches_target_in_one_hour': recommendation['reaches_target_in_one_hour'],
        'models': {'regression': recommendation['regression_model'], 'classifier': recommendation['classifier']},
        'log_messages': log_messages
    })

def read_most_recent_from_csv(file_path):
    try:
        with open(file_path, mode='r', newline='') as file:
            reader = csv.DictReader(file)
            rows = list(reader)
            if rows:
                return rows[-1]  # Assuming the last entry is the most recent
    except FileNotFoundError:
        return None  # File not found
    return None  # No data available

@app.route('/update-data', methods=['POST'])
def update_indoor_outdoor_data():
    indoor_data = request.json
    # Outdoor weather for the browser's location; there is no default city
    lat = indoor_data.pop('lat', None)
    lon = indoor_data.pop('lon', None)
    params = {'appid': OPENWEATHERMAP_API_KEY, 'units': 'metric'}
    if lat is None or lon is None:
        return jsonify({'status': 'error', 'message': 'Location required: allow location access in your browser and run the simulation again.'}), 400
    params.update({'lat': lat, 'lon': lon})
    response = requests.get('https://api.openweathermap.org/data/2.5/weather', params=params, timeout=10)
    outdoor_data = response.json()
    if response.status_code != 200 or 'main' not in outdoor_data:
        return jsonify({'status': 'error', 'message': f"Weather service error: {outdoor_data.get('message', response.status_code)}"}), 502

    outdoor_weather_info = {
        'temperature': outdoor_data['main']['temp'],
        'humidity': outdoor_data['main']['humidity'],
        'date': indoor_data['date']
    }

    # Append data to CSV files
    append_to_csv(INDOOR_CSV_PATH, indoor_data)
    append_to_csv(OUTDOOR_CSV_PATH, outdoor_weather_info)

    return jsonify({'status': 'success', 'message': 'Data updated successfully.',
                    'location': outdoor_data.get('name'), 'used_browser_location': lat is not None})

@app.route('/')
def home():
    most_recent_indoor_info = read_most_recent_from_csv(INDOOR_CSV_PATH)
    most_recent_outdoor_info = read_most_recent_from_csv(OUTDOOR_CSV_PATH)

    # Convert string data back to appropriate types if not None
    if most_recent_indoor_info:
        most_recent_indoor_info['temperature'] = float(most_recent_indoor_info['temperature'])
        most_recent_indoor_info['humidity'] = int(most_recent_indoor_info['humidity'])
    if most_recent_outdoor_info:
        most_recent_outdoor_info['temperature'] = float(most_recent_outdoor_info['temperature'])
        most_recent_outdoor_info['humidity'] = int(most_recent_outdoor_info['humidity'])

    return render_template('index.html',
                           app_version=APP_VERSION,
                           most_recent_indoor_info=most_recent_indoor_info or {'error': "Failed to fetch indoor weather information."},
                           most_recent_outdoor_info=most_recent_outdoor_info or {'error': "Failed to fetch outdoor weather information."})

@app.route('/fetch-recent-data')
def fetch_recent_data():
    most_recent_indoor_info = read_most_recent_from_csv(INDOOR_CSV_PATH)
    most_recent_outdoor_info = read_most_recent_from_csv(OUTDOOR_CSV_PATH)

    # Return the most recent indoor and outdoor data as JSON
    return jsonify({
        'status': 'success',
        'indoor_info': most_recent_indoor_info or {'error': 'Failed to fetch indoor data'},
        'outdoor_info': most_recent_outdoor_info or {'error': 'Failed to fetch outdoor data'}
    })

if __name__ == '__main__':
    socketio.run(app, debug=True)

