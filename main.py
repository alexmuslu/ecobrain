# main.py
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify
import requests
import csv
from pathlib import Path
from sklearn.preprocessing import MinMaxScaler
import pandas as pd
import numpy as np
from gptapi import ask_ai
from flask_socketio import SocketIO
from ecobrain import calculate_optimum_energy  # Import the function
from physics_check import check_recommendation

load_dotenv()

# v2 ships the physics simulator; v1 asks GPT
APP_VERSION = 'v2' if Path(__file__).with_name('simulator.py').exists() else 'v1'

app = Flask(__name__)
socketio = SocketIO(app)

OPENWEATHERMAP_API_KEY = os.getenv('OPENWEATHERMAP_API_KEY')
INDOOR_CSV_PATH = 'static/dataindoor.csv'
OUTDOOR_CSV_PATH = 'static/dataoutdoor.csv'
PROGRESSES_CSV_PATH = 'static/progresses.csv'
MAX_HEATER_KW = 35  # most the heater can give (a large combi boiler at full power)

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
    max_heating_hours = 12  # safety limit: stops a run if the model keeps answering 0
    indoor_temperature = float(most_recent_indoor_info['temperature'])
    indoor_humidity = int(most_recent_indoor_info['humidity'])

    def run_heating(_):
        """One heating run: double the energy every hour until the room reaches 18 °C."""
        temperature_lack = 18.00 - indoor_temperature
        humidity_lack = 70 - indoor_humidity
        rows = [(0, 0, 0, format(temperature_lack, '.2f'), humidity_lack, 0, "'Low-Efficient'")]
        x = 0.25  # heater power in kW for the first hour, doubled every hour; one hour at x kW uses x kWh
        total_kwh = 0
        hour_duration = 1
        while temperature_lack > 0 and hour_duration <= max_heating_hours:
            ai_response = ask_ai(str(x), '50', most_recent_outdoor_info['temperature'], most_recent_outdoor_info['humidity'])
            try:
                temperature_difference = float(ai_response)
            except ValueError:
                print(f"Invalid response from AI: {ai_response}")
                break
            temperature_lack -= temperature_difference
            total_kwh += x

            efficiency = None  # set after all runs finish

            rows.append((hour_duration, x, format(temperature_difference, '.2f'), format(temperature_lack, '.2f'), humidity_lack, total_kwh, efficiency))

            if temperature_lack <= 0:
                break
            x = min(x * 2, MAX_HEATER_KW)  # double the power, up to the heater's maximum
            hour_duration += 1
        return rows, total_kwh, hour_duration

    # All runs are independent, so their model calls can wait at the same time
    socketio.emit('progress_update', {'percent': 0, 'progress': f'Running {total_runs} heating runs'})
    socketio.sleep(0)
    results = []
    with ThreadPoolExecutor(max_workers=total_runs) as pool:
        futures = [pool.submit(run_heating, i) for i in range(total_runs)]
        for done, future in enumerate(as_completed(futures), start=1):
            results.append(future.result())
            socketio.emit('progress_update', {'percent': round(done / total_runs * 90), 'progress': f'Finished heating run {done}/{total_runs}'})
            socketio.sleep(0)

    # Label efficiency relative to this demo: less energy per °C gained is better.
    # The cheapest third of the heating hours is High, the middle third Medium, the rest Low.
    all_rows = [row for rows, _, _ in results for row in rows]
    def kwh_per_degree(row):
        hour, heater_kw, gained = row[0], row[1], float(row[2])
        return heater_kw / gained if hour > 0 and gained > 0 else None  # one hour at heater_kw = heater_kw kWh
    costs = sorted(c for c in map(kwh_per_degree, all_rows) if c is not None)
    high_limit = costs[len(costs) // 3] if costs else 0
    medium_limit = costs[2 * len(costs) // 3] if costs else 0
    for row in all_rows:
        cost = kwh_per_degree(row)
        if cost is None or cost > medium_limit:
            efficiency = "'Low-Efficient'"
        elif cost > high_limit:
            efficiency = "'Medium-Efficient'"
        else:
            efficiency = "'High-Efficient'"
        append_to_progress_csv(*row[:6], efficiency)
    _, total_kwh, hour_duration = results[-1]

    socketio.emit('progress_update', {'percent': 90, 'progress': 'Training ML models'})
    socketio.sleep(0)

    # Gürültü ekleyerek veri setini güncelle
    add_noise_to_csv(PROGRESSES_CSV_PATH)

    # Call the function from ecobrain.py
    optimum_energy, log_messages, classifier_name = calculate_optimum_energy()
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
        'efficiency': 'High-Efficient' if optimum_energy is not None else None,  # average of the High-Efficient hours
        'models': {'regression': None, 'classifier': classifier_name},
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

