# Ecobrain

A smart home heating demo with three ways to work out the right heater power. Click the version badge next to the title to switch between them; each one simulates how a home warms up, trains machine learning models on the result and recommends a heater power, which the page checks against a scientific estimate.

This is the **v4-all-versions** branch: one app with every version. Each version also has its own branch:

| Version | Branch | How it simulates | How it recommends |
|---|---|---|---|
| **v1** | [v1-gpt-oriented](https://github.com/alexmuslu/ecobrain/tree/v1-gpt-oriented) | An OpenAI model estimates the temperature change | Average power of the hours a classifier calls High-Efficient |
| **v2** | [v2-science-oriented](https://github.com/alexmuslu/ecobrain/tree/v2-science-oriented) | A heat-balance formula | Average power of the hours a classifier calls High-Efficient |
| **v3** | [v3-regression](https://github.com/alexmuslu/ecobrain/tree/v3-regression) | The heat-balance formula, minute by minute, with varied starting powers | Regression finds the lowest power that reaches 18 °C in one hour; the classifier labels its efficiency |

v3 opens by default. The page remembers the version you chose. v1 needs an OpenAI API key; without one it is shown but cannot be chosen.

## Features

- Version picker: choose v1, v2 or v3 from the badge next to the title.
- Shows the indoor, target (18 °C) and outdoor temperature, with a scale that marks how far the room is from the target.
- Outdoor weather for your location: the browser asks for your position, and the simulation runs only once it is shared.
- One button runs the chosen version: a new indoor reading, 20 heating runs and model training.
- Live progress bar with a real percentage, sent from the server while the simulation runs.
- Result: the recommended heater power in kW, how long it takes to reach 18 °C, its efficiency label, the energy for that hour in kWh, the models used and an accuracy ring.

## How each version works

All three start the same way: the browser makes a representative indoor reading (temperature and humidity) and treats it as a real sensor value, and the server fetches the current outdoor weather from OpenWeatherMap. Every heating run starts at the indoor reading, doubles the heater power every hour, up to 35 kW, and stops when the room reaches 18 °C.

**v1, GPT simulation.** Each run starts with a 0.25 kW heater and asks an OpenAI model how many degrees a 50 m² home warms up in one hour with that heater and the outdoor weather, for up to 12 hours. The 20 runs ask in parallel, with the lowest reasoning effort the model accepts, so a demo takes seconds. Each hour is labelled by kWh spent per °C gained, ranked within the demo: the cheapest third is High-Efficient, the middle third Medium-Efficient, the rest Low-Efficient.

**v2, physics simulation.** Each run starts with a 0.25 kW heater, for up to 8 hours, and `simulator.py` calculates each hour in one step:

```
ΔT = (E − UA × (T_in − T_out) × 3.6) / C
```

| Symbol | Meaning | Value for a 50 m² home |
|---|---|---|
| `E` | Energy from the heater in one hour: power in kW × 3,600 | 0.25 kW → 900 kJ, doubling |
| `UA` | Heat lost through walls and windows per °C of difference | 100 W/K |
| `C` | Energy needed to warm the home by 1 °C: moist air plus walls and furniture | about 1,500 kJ/K |

Each hour is labelled by energy per °C gained, compared with `C`: up to 1.25× is High-Efficient, up to 1.75× Medium-Efficient, above that Low-Efficient.

**v1 and v2 recommendation.** Logistic Regression, Decision Tree and Random Forest learn the efficiency labels; the one with the best average of accuracy, precision, recall, F1 and ROC AUC labels the 40 most recent hours. The recommendation is the average power of the ones it calls High-Efficient.

**v3, regression.** The same formula, but each hour is simulated in one-minute steps so the heat loss follows the rising temperature, and each run starts at its own power, from 0.25 kW to 16 kW, so the models see many powers at today's reading. Linear Regression, Random Forest and Gradient Boosting learn the temperature gain of one hour from the heater power, the indoor temperature and the humidity, compared with 5-fold cross-validation. The chosen model is asked about every power from 0.05 kW to 35 kW, and the recommendation is the lowest one predicted to reach 18 °C in one hour. The efficiency classifier then labels it.

Every version adds ±5 % measurement noise to the saved hours before training.

## Scientific estimate and accuracy

Next to the recommendation, the page shows a scientific estimate: the heater power that warms this home to 18 °C in one hour, calculated directly from the heat-balance model in `physics_check.py`.

- **Accuracy** is `100 % − |recommended − scientific| ÷ scientific`. The ring is green from 80 %, amber between 50 % and 80 %, and red at 50 % or below.
- The time under the kW value shows how long the recommended power takes to reach 18 °C, simulated minute by minute.

Only v3 answers the same question as the scientific estimate, so it is the one expected to score high. v1 and v2 recommend the power of their most efficient hours instead, which is usually lower, so their accuracy shows how far that answer is from "18 °C in one hour".

## Units

- **kW (power):** the heater setting for each hour, and the recommended heater power. This is what you set on a heater.
- **kWh (energy):** energy used, as on a power bill. kJ appears only inside the physics formula. One hour at 1 kW uses 1 kWh.
- The heater goes up to **35 kW**, about a large combi boiler at full power.

## Architecture

```mermaid
flowchart LR
    user["Browser"] -->|"version, readings, start"| app["Flask app"]
    app -.->|"progress over Socket.IO"| user
    app -->|"outdoor weather"| owm["OpenWeatherMap"]
    app --> v1["v1: gpt_engine"]
    app --> v2["v2: physics_engine"]
    app --> v3["v3: regression_engine"]
    v1 -->|"temperature change"| openai["OpenAI API"]
    v2 --> sim["simulator.py"]
    v3 --> sim
    v1 --> clf["ecobrain.py: classifiers"]
    v2 --> clf
    v3 --> reg["recommender.py: regression"]
    reg --> clf
    app --> phys["physics_check.py: accuracy"]
```

## Technologies

| Area | What it uses |
|---|---|
| Runtime | Python 3.13, managed with `uv` |
| Web framework | Flask, Flask-SocketIO for live progress |
| AI model (v1) | OpenAI Chat Completions, model set in `OPENAI_MODEL` |
| Simulation (v2, v3) | Lumped heat-balance model: envelope heat loss, moist-air heat capacity |
| Weather | OpenWeatherMap Current Weather API, by coordinates |
| Machine learning | scikit-learn regression (Linear, Random Forest, Gradient Boosting) and classification (Logistic Regression, Decision Tree, Random Forest) |
| Data | pandas, NumPy, CSV files |
| Frontend | HTML, CSS and JavaScript with no build step, browser Geolocation API |
| Secrets | `.env` file loaded with python-dotenv, never committed |

## Design decisions

- **One app, three engines:** each version lives in its own module under `engines/` with the same `run()` function, so the page and the server do not change between versions.
- **Engines load when used:** v2 and v3 run without an OpenAI key; v1 is shown but cannot be chosen until a key is added.
- **Shared settings:** target temperature, home size, number of runs and the 35 kW limit live in one place, `engines/common.py`.
- **One simulator, two precisions:** `simulate_heating(steps=1)` is v2's one-step hour; `steps=60` is v3's minute-by-minute hour.
- **Same check for every version:** the scientific estimate and accuracy are calculated the same way whichever version runs, so the versions can be compared side by side.
- **Real location only:** the simulation waits for the browser location and stops with a clear message if it is not shared.
- **Secrets outside the code:** API keys and the model name live in `.env`.

## Assumptions

- `UA` and `C` are typical values for an insulated 50 m² apartment, not measured ones. Real homes can differ by 2–3 times.
- The physics model does not include sunlight, ventilation, heat from people and appliances, or heater efficiency.
- All 20 runs start from the same reading, so the models learn this home under today's weather, not every possible condition.

## Project layout

```
main.py                     Flask app: pages, weather lookup, version choice, progress over Socket.IO
engines/__init__.py         The three versions and how to run them
engines/common.py           Shared settings, the progress CSV and measurement noise
engines/gpt_engine.py       v1: OpenAI model, parallel runs, ranked efficiency labels
engines/physics_engine.py   v2: heat-balance runs and efficiency labels
engines/regression_engine.py  v3: minute-by-minute runs and the regression recommendation
simulator.py                Heat-balance model
gptapi.py                   Asks the OpenAI model for the temperature change (v1)
ecobrain.py                 Efficiency classifiers and the v1/v2 recommendation
recommender.py              Regression model and the v3 recommendation
physics_check.py            Scientific estimate and accuracy
static/                     main.js, main.css
templates/                  index.html
.env.example                The settings the app needs
pyproject.toml              Dependencies; uv.lock pins exact versions
```

Each run also writes the readings and results to CSV files in `static/`. They are not committed.

## Run it

You need [uv](https://docs.astral.sh/uv/) and a free OpenWeatherMap API key. An OpenAI API key with credit is needed only for v1.

```bash
cp .env.example .env    # then add your keys
uv run main.py
```

Open http://127.0.0.1:5000, choose a version from the badge next to the title, press **Run heating simulation** and allow location access.

## Settings

| Name | What for |
|---|---|
| `OPENWEATHERMAP_API_KEY` | Fetches the outdoor weather |
| `OPENAI_API_KEY` | Optional. Turns on v1 |
| `OPENAI_MODEL` | Optional. OpenAI model for v1, for example `gpt-6-luna` |
| `OPENAI_REASONING_EFFORT` | Optional. Reasoning effort for v1; by default the lowest one the model accepts |

The home size, target temperature, number of runs and heater limits are in `engines/common.py`. The building values are at the top of `simulator.py`.
