# Ecobrain

A smart home heating demo. It asks an OpenAI model how much a home warms up with a given amount of energy, then trains three classifiers on the results to recommend the most efficient heating energy.

This is the **v1-gpt-oriented** branch: an AI model estimates the temperature change. The [v2-science-oriented](https://github.com/alexmuslu/ecobrain/tree/v2-science-oriented) branch replaces it with a physics formula.

## Features

- Shows the indoor, target (18 °C) and outdoor temperature, with a scale that marks how far the room is from the target.
- Outdoor weather for your location: the browser asks for your position once. If you say no, it uses the city in `WEATHER_CITY`.
- One button runs the whole simulation: a new indoor reading, 20 heating runs and model training, in about 10 seconds.
- Live progress bar with a real percentage, sent from the server while the simulation runs.
- Result: the recommended heating energy in kJ, plus the model training log.
- Clear messages when something fails, for example "Progress interrupted. Refresh the page and try again." if the server stops.

## How the simulation works

1. The browser makes a representative indoor reading (temperature and humidity) and treats it as a real sensor value.
2. The server fetches the current outdoor temperature and humidity from OpenWeatherMap.
3. **20 heating runs, in parallel.** Each run starts at 50 kJ and asks the model: "How many degrees does a 50 m² home warm up in one hour with this much energy, given the outdoor weather?" If the room is still below 18 °C, the energy doubles and the question is asked again, for up to 12 hours. The runs are independent, so all 20 run at the same time.
4. Every hour of every run is saved as a row with its energy, temperature gain, remaining gap, humidity gap and an efficiency label.
5. Noise is added to the rows, then Logistic Regression, Decision Tree and Random Forest are trained on an 80/20 split.
6. The model with the best average of accuracy, precision, recall, F1 and ROC AUC is retrained on all rows and labels the last 40.
7. The recommended energy is the average energy of the rows it labels `High-Efficient`.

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
- **Doubling energy:** each run starts small and doubles every hour, so the data covers both too little and too much heating.
- **20 runs:** the model's answers vary between calls, which gives the classifiers a varied dataset.
- **Parallel runs:** each run asks the model hour by hour, but the runs do not depend on each other, so they wait for their answers at the same time. A demo takes seconds instead of minutes.
- **Short thinking:** the answer is one number, so requests ask for the lowest reasoning effort the model supports.
- **Three classifiers, best one wins:** the choice is made by the average of five metrics, not by accuracy alone.
- **Secrets outside the code:** API keys and the model name live in `.env`, so the model can change without touching the code.
- **Location with a fallback:** the browser location is used when allowed; otherwise a configured city, so the demo always runs.
- **Steps in order:** the new indoor reading is saved before the simulation starts, so the simulation always uses it.

## Known limitations

- The model returns whole numbers only, so small temperature changes come back as 0.
- The question does not include the indoor temperature, so the model cannot account for heat loss.
- Every demo makes about 100 API calls, so each one costs a little.
- The noise step caps every feature at 5, which flattens the data.

The v2 branch addresses all four.

## Project layout

```
main.py           Flask app: pages, weather lookup, heating runs, progress over Socket.IO
gptapi.py         Asks the OpenAI model for the temperature change
ecobrain.py       Trains the three classifiers and picks the recommended energy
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

Open http://127.0.0.1:5000 and press **Run heating simulation**.

## Settings

| Name | What for |
|---|---|
| `OPENAI_API_KEY` | Calls the OpenAI model |
| `OPENAI_MODEL` | Which OpenAI model to use, for example `gpt-6-luna` |
| `OPENAI_REASONING_EFFORT` | Optional. Reasoning effort to request; by default the lowest one the model accepts |
| `OPENWEATHERMAP_API_KEY` | Fetches the outdoor weather |
| `WEATHER_CITY` | City used when the browser location is not shared, for example `Auckland,NZ` |
