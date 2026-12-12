# Ecobrain

A smart home heating demo. It asks an OpenAI model how much a home warms up with a given amount of energy, then trains three classifiers on the results to recommend the most efficient heater power.

This is the **v1-gpt-oriented** branch: an AI model estimates the temperature change. The [v2-science-oriented](https://github.com/alexmuslu/ecobrain/tree/v2-science-oriented) branch replaces it with a physics formula.

## Features

- Shows the indoor, target (18 °C) and outdoor temperature, with a scale that marks how far the room is from the target.
- Outdoor weather for your location: the browser asks for your position, and the simulation runs only once it is shared.
- One button runs the whole simulation: a new indoor reading, 20 heating runs and model training, in about 10 seconds.
- Live progress bar with a real percentage, sent from the server while the simulation runs.
- Result: the recommended heater power in kW, the energy used in kWh, plus the model training log.
- Clear messages when something fails, for example "Progress interrupted. Refresh the page and try again." if the server stops.

## How the simulation works

1. The browser makes a representative indoor reading (temperature and humidity) and treats it as a real sensor value.
2. The server fetches the current outdoor temperature and humidity from OpenWeatherMap.
3. **20 heating runs, in parallel.** Each run starts with a 0.25 kW heater and asks the model how many degrees a 50 m² home warms up in one hour with that heater and the outdoor weather. The model replies with one number, decimals allowed, and 0 when the heater is too weak. If the room is still below 18 °C, the heater power doubles, up to 35 kW, and the question is asked again, for up to 12 hours. The runs are independent, so all 20 run at the same time.
4. Every hour of every run is saved as a row with its heater power, temperature gain, remaining gap, humidity gap and energy used so far. Each hour is then labelled by kWh spent per °C gained, ranked within the demo: the cheapest third is `High-Efficient`, the middle third `Medium-Efficient`, the rest and hours with no warming `Low-Efficient`.
5. Small measurement noise (±5 %) is added, then Logistic Regression, Decision Tree and Random Forest are trained on an 80/20 split.
6. The model with the best average of accuracy, precision, recall, F1 and ROC AUC is retrained on all rows and labels the last 40.
7. The recommended heater power is the average power of the rows it labels `High-Efficient`.

## Physics check

Next to the recommendation, the page shows a scientific estimate: the heater power that warms this home to 18 °C in one hour. It comes from a heat-balance model (`physics_check.py`): the energy to warm the air, walls and furniture, plus the heat lost through the walls, or minus the heat gained when it is warmer outside.

- **Agreement** is `100 % − |recommended − physics| ÷ physics`, so 100 % means the two match.
- The page also shows how long the recommended power takes to reach 18 °C, simulated minute by minute.

## Units

- **kW (power):** the heater setting for each hour, and the recommended heater power. This is what you set on a heater.
- **kWh (energy):** energy used, as on a power bill. One hour at 1 kW uses 1 kWh.
- The heater goes up to **35 kW**, about a large combi boiler at full power.

## Architecture

```mermaid
flowchart LR
    user["Browser"] -->|"page, readings, start"| app["Flask app"]
    app -.->|"progress over Socket.IO"| user
    app -->|"outdoor weather"| owm["OpenWeatherMap"]
    app -->|"temperature change per run"| openai["OpenAI API"]
    app --> csv[("CSV files in static/")]
    app --> ml["scikit-learn classifiers"]
```

## Technologies

| Area | What it uses |
|---|---|
| Runtime | Python 3.13, managed with `uv` |
| Web framework | Flask, Flask-SocketIO for live progress |
| AI model | OpenAI Chat Completions, model set in `OPENAI_MODEL` |
| Weather | OpenWeatherMap Current Weather API, by coordinates or city |
| Machine learning | scikit-learn: Logistic Regression, Decision Tree, Random Forest |
| Data | pandas, NumPy, CSV files |
| Frontend | HTML, CSS and JavaScript with no build step, browser Geolocation API |
| Secrets | `.env` file loaded with python-dotenv, never committed |

## Design decisions

- **AI as the sensor:** there is no real heater or thermometer, so the model's answer stands in for a measured temperature change.
- **Doubling power:** each run starts with a small heater and doubles it every hour, up to 35 kW, so the data covers both too little and too much heating.
- **20 runs:** the model's answers vary between calls, which gives the classifiers a varied dataset.
- **Parallel runs:** each run asks the model hour by hour, but the runs do not depend on each other, so they wait for their answers at the same time. A demo takes seconds instead of minutes.
- **Relative efficiency labels:** the model's answers have no fixed scale, so each demo ranks its own heating hours instead of using fixed limits.
- **Short thinking:** the answer is one number, so requests ask for the lowest reasoning effort the model supports.
- **Three classifiers, best one wins:** the choice is made by the average of five metrics, not by accuracy alone.
- **Secrets outside the code:** API keys and the model name live in `.env`, so the model can change without touching the code.
- **Real location only:** the simulation waits for the browser location and stops with a clear message if it is not shared, so the weather always matches where you are.
- **Steps in order:** the new indoor reading is saved before the simulation starts, so the simulation always uses it.

## Known limitations

- The question does not include the indoor temperature, so the model cannot account for heat loss.
- Every demo makes about 100 API calls, so each one costs a little.
- The noise step caps every feature at 5, which flattens the data.

The v2 branch addresses both.

## Project layout

```
main.py           Flask app: pages, weather lookup, heating runs, progress over Socket.IO
gptapi.py         Asks the OpenAI model for the temperature change
ecobrain.py       Trains the three classifiers and picks the recommended heater power
physics_check.py  Scientific estimate and agreement shown next to the recommendation
static/           main.js, main.css, dataindoor.csv, dataoutdoor.csv
templates/        index.html
.env.example      The settings the app needs
pyproject.toml    Dependencies; uv.lock pins exact versions
```

Each run also writes `static/progresses.csv` and `static/predictions.csv`. They are not committed.

## Run it

You need [uv](https://docs.astral.sh/uv/), an OpenAI API key with credit and a free OpenWeatherMap API key.

```bash
cp .env.example .env    # then add your keys
uv run main.py
```

Open http://127.0.0.1:5000, press **Run heating simulation** and allow location access.

## Settings

| Name | What for |
|---|---|
| `OPENAI_API_KEY` | Calls the OpenAI model |
| `OPENAI_MODEL` | Which OpenAI model to use, for example `gpt-6-luna` |
| `OPENAI_REASONING_EFFORT` | Optional. Reasoning effort to request; by default the lowest one the model accepts |
| `OPENWEATHERMAP_API_KEY` | Fetches the outdoor weather |
