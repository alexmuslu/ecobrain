# main.py
"""Ecobrain v4: one app with all three engines. The version picker next to the title chooses
which one runs: v1 (GPT), v2 (physics) or v3 (regression)."""
import csv
import os
from pathlib import Path

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from flask_socketio import SocketIO

load_dotenv()

import engines  # noqa: E402  (engines read .env when they load)
from engines.common import HOUSE_SIZE_M2, TARGET_TEMPERATURE  # noqa: E402
from physics_check import check_recommendation  # noqa: E402

app = Flask(__name__)
socketio = SocketIO(app)

OPENWEATHERMAP_API_KEY = os.getenv('OPENWEATHERMAP_API_KEY')
INDOOR_CSV_PATH = 'static/dataindoor.csv'
OUTDOOR_CSV_PATH = 'static/dataoutdoor.csv'


def append_to_csv(file_path, data_dict):
    file_exists = Path(file_path).exists()
    with open(file_path, mode='a', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=['temperature', 'humidity', 'date'])
        if not file_exists:
            writer.writeheader()
        writer.writerow(data_dict)


def read_most_recent_from_csv(file_path):
    try:
        with open(file_path, mode='r', newline='') as file:
            rows = list(csv.DictReader(file))
            return rows[-1] if rows else None
    except FileNotFoundError:
        return None


def version_choices():
    """Versions for the picker, with whether each can run right now."""
    return {
        key: {**{k: v for k, v in info.items() if k != 'module'}, 'available': engines.available(key)}
        for key, info in engines.VERSIONS.items()
    }


@app.route('/start-heating-demo', methods=['POST'])
def start_heating_demo():
    version = (request.get_json(silent=True) or {}).get('version', engines.DEFAULT_VERSION)
    if version not in engines.VERSIONS:
        return jsonify({'status': 'error', 'message': f'Unknown version: {version}'}), 400
    if not engines.available(version):
        return jsonify({'status': 'error', 'message': f'{version} needs an OpenAI API key in .env. Choose v2 or v3, or add OPENAI_API_KEY.'}), 400

    indoor = read_most_recent_from_csv(INDOOR_CSV_PATH)
    outdoor = read_most_recent_from_csv(OUTDOOR_CSV_PATH)
    if not indoor or not outdoor:
        return jsonify({'status': 'error', 'message': 'Missing recent weather information.'}), 400

    def progress(percent, text):
        socketio.emit('progress_update', {'percent': percent, 'progress': text})
        socketio.sleep(0)

    result = engines.run(version, indoor, outdoor, progress)
    physics = check_recommendation(
        result['recommended_kw'],
        float(indoor['temperature']),
        float(outdoor['temperature']),
        float(indoor['humidity']),
        house_size_m2=HOUSE_SIZE_M2,
        target=TARGET_TEMPERATURE,
    )
    progress(100, 'Completed')

    return jsonify({
        'status': 'success',
        'message': 'Heating demo completed.',
        'version': version,
        'recommended_kw': result['recommended_kw'],
        'efficiency': result['efficiency'],
        'models': result['models'],
        'physics': physics,
        'log_messages': result['log_messages'],
    })


@app.route('/update-data', methods=['POST'])
def update_indoor_outdoor_data():
    indoor_data = request.json
    # Outdoor weather for the browser's location; there is no default city
    lat = indoor_data.pop('lat', None)
    lon = indoor_data.pop('lon', None)
    if lat is None or lon is None:
        return jsonify({'status': 'error', 'message': 'Location required: allow location access in your browser and run the simulation again.'}), 400
    params = {'appid': OPENWEATHERMAP_API_KEY, 'units': 'metric', 'lat': lat, 'lon': lon}
    response = requests.get('https://api.openweathermap.org/data/2.5/weather', params=params, timeout=10)
    outdoor_data = response.json()
    if response.status_code != 200 or 'main' not in outdoor_data:
        return jsonify({'status': 'error', 'message': f"Weather service error: {outdoor_data.get('message', response.status_code)}"}), 502

    append_to_csv(INDOOR_CSV_PATH, indoor_data)
    append_to_csv(OUTDOOR_CSV_PATH, {
        'temperature': outdoor_data['main']['temp'],
        'humidity': outdoor_data['main']['humidity'],
        'date': indoor_data['date'],
    })
    return jsonify({'status': 'success', 'message': 'Data updated successfully.', 'location': outdoor_data.get('name')})


@app.route('/')
def home():
    indoor = read_most_recent_from_csv(INDOOR_CSV_PATH)
    outdoor = read_most_recent_from_csv(OUTDOOR_CSV_PATH)
    if indoor:
        indoor['temperature'] = float(indoor['temperature'])
        indoor['humidity'] = int(float(indoor['humidity']))
    if outdoor:
        outdoor['temperature'] = float(outdoor['temperature'])
        outdoor['humidity'] = int(float(outdoor['humidity']))

    return render_template('index.html',
                           versions=version_choices(),
                           default_version=engines.DEFAULT_VERSION,
                           most_recent_indoor_info=indoor or {'error': "Failed to fetch indoor weather information."},
                           most_recent_outdoor_info=outdoor or {'error': "Failed to fetch outdoor weather information."})


@app.route('/fetch-recent-data')
def fetch_recent_data():
    return jsonify({
        'status': 'success',
        'indoor_info': read_most_recent_from_csv(INDOOR_CSV_PATH) or {'error': 'Failed to fetch indoor data'},
        'outdoor_info': read_most_recent_from_csv(OUTDOOR_CSV_PATH) or {'error': 'Failed to fetch outdoor data'},
    })


if __name__ == '__main__':
    socketio.run(app, debug=True)
