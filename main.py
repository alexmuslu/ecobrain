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
from gptapi import ask_ai
from flask_socketio import SocketIO
from ecobrain import calculate_optimum_energy  # Import the function

load_dotenv()

# v2 ships the physics simulator; v1 asks GPT
APP_VERSION = 'v2' if Path(__file__).with_name('simulator.py').exists() else 'v1'

app = Flask(__name__)
socketio = SocketIO(app)

OPENWEATHERMAP_API_KEY = os.getenv('OPENWEATHERMAP_API_KEY')
INDOOR_CSV_PATH = 'static/dataindoor.csv'
OUTDOOR_CSV_PATH = 'static/dataoutdoor.csv'
PROGRESSES_CSV_PATH = 'static/progresses.csv'

def append_to_progress_csv(hour_duration, kilojoules, rising_heat, temperature_lack, humidity_lack, total_kilojoules, efficiency):
    with open(PROGRESSES_CSV_PATH, mode='a', newline='') as file:
        writer = csv.writer(file)
        writer.writerow([hour_duration, kilojoules, rising_heat, temperature_lack, humidity_lack, total_kilojoules, efficiency])

def append_to_csv(file_path, data_dict):
    file_exists = Path(file_path).exists()
    with open(file_path, mode='a', newline='') as file:
        fieldnames = ['temperature', 'humidity', 'date']
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerow(data_dict)

def add_noise_to_csv(csv_path):
    # Veri setini oku
    data = pd.read_csv(csv_path, skipinitialspace=True)

    # "efficiency" sütununu ayır
    efficiency_column = data['efficiency']
    X = data.drop('efficiency', axis=1)

    # Her bir sütun için rastgele seçilen %20'lik bir kısma 1 ile 6 arasında rastgele sayılar ekle
    for column in X.columns:
        noise_indices = np.random.choice(X.index, size=int(0.6 * len(X)), replace=False)
        noise_values = np.random.randint(1, 6, size=len(noise_indices))
        X.loc[noise_indices, column] += noise_values

    # Elde edilen veri setinde 5'ten büyük değerleri 5 ile değiştir
    X = X.map(lambda x: min(x, 5))

    # "efficiency" sütununu normalleştirilmiş veri setine geri ekle
    noisy_data = pd.concat([X, efficiency_column], axis=1)

    # Gürültülü veri setini CSV dosyasına kaydet
    noisy_data.to_csv(csv_path, index=False)

    return True

@app.route('/start-heating-demo', methods=['POST'])
def start_heating_demo():
    most_recent_indoor_info = read_most_recent_from_csv(INDOOR_CSV_PATH)
    most_recent_outdoor_info = read_most_recent_from_csv(OUTDOOR_CSV_PATH)

    if not most_recent_indoor_info or not most_recent_outdoor_info:
        return jsonify({'status': 'error', 'message': 'Missing recent weather information.'})

    with open(PROGRESSES_CSV_PATH, mode='w', newline='') as file:
        file.write("duration, kilojoules, rising_heat, temperature_lack, humidity_lack, kilojoules_total, efficiency\n")

    total_runs = 21
    for i in range(total_runs):
        percent = round(i / total_runs * 90)  # simulation = 0-90%, model training = 90-100%
        socketio.emit('progress_update', {'percent': percent, 'progress': f'Simulating heating run {i + 1}/{total_runs}'})
        socketio.sleep(0)

        temperature_lack = 18.00 - float(most_recent_indoor_info['temperature'])
        humidity_lack = 70 - int(most_recent_indoor_info['humidity'])
        append_to_progress_csv(0, 0, 0, format(temperature_lack, '.2f'), humidity_lack, 0, "'Low-Efficient'")

        x = 50
        total_joules = 0
        hour_duration = 1
        efficiency = None
        while temperature_lack > 0:
            ai_response = ask_ai(str(x), '50', most_recent_outdoor_info['temperature'], most_recent_outdoor_info['humidity'])
            try:
                temperature_difference = float(ai_response)
                temperature_lack -= temperature_difference
                total_joules += x

                if temperature_difference != 0:
                    ratio = x / temperature_difference
                else:
                    ratio = x

                if ratio <= 50:
                    efficiency =  "'Low-Efficient'"
                elif ratio <= 100:
                    efficiency =  "'Medium-Efficient'"
                else:
                    efficiency = "'High-Efficient'"

                append_to_progress_csv(hour_duration, x, format(temperature_difference, '.2f'), format(temperature_lack, '.2f'), humidity_lack, total_joules, efficiency)

                if temperature_lack <= 0:
                    break

                x *= 2
                hour_duration += 1
            except ValueError:
                print(f"Invalid response from AI: {ai_response}")
                break

    socketio.emit('progress_update', {'percent': 90, 'progress': 'Training ML models'})
    socketio.sleep(0)

    # Gürültü ekleyerek veri setini güncelle
    add_noise_to_csv(PROGRESSES_CSV_PATH)

    # Call the function from ecobrain.py
    optimum_energy, log_messages = calculate_optimum_energy()
    socketio.emit('progress_update', {'percent': 100, 'progress': 'Completed'})

    return jsonify({
        'status': 'success', 
        'message': 'Heating demo completed.', 
        'total_joules': total_joules, 
        'hour_duration': hour_duration, 
        'optimum_energy': optimum_energy,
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
    # Browser location (if the user allowed it); otherwise fall back to WEATHER_CITY
    lat = indoor_data.pop('lat', None)
    lon = indoor_data.pop('lon', None)
    params = {'appid': OPENWEATHERMAP_API_KEY, 'units': 'metric'}
    if lat is not None and lon is not None:
        params.update({'lat': lat, 'lon': lon})
    else:
        params['q'] = os.getenv('WEATHER_CITY', 'Auckland,NZ')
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

