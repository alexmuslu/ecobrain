# Ecobrain

A smart home heating demo. It simulates how a home warms up with a physics model of heat gain and heat loss, then trains three classifiers on the results to recommend the most efficient heater power.

This is the **v2-science-oriented** branch: a physics formula calculates the temperature change. The [v1-gpt-oriented](https://github.com/alexmuslu/ecobrain/tree/v1-gpt-oriented) branch asks an OpenAI model instead.

## Features

- Shows the indoor, target (18 °C) and outdoor temperature, with a scale that marks how far the room is from the target.
- Outdoor weather for your location: the browser asks for your position, and the simulation runs only once it is shared.
- One button runs the whole simulation: a new indoor reading, 20 heating runs and model training, in a few seconds.
- Live progress bar with a real percentage, sent from the server while the simulation runs.
- Result: the recommended heater power in kW, the energy used in kWh, plus the model training log.
- No AI API key or cost: only a free weather key is needed.

## How the simulation works

1. The browser makes a representative indoor reading (temperature and humidity) and treats it as a real sensor value.
2. The server fetches the current outdoor temperature and humidity from OpenWeatherMap.
3. **20 heating runs.** Each run starts at the indoor reading and heats the home for one hour with a 0.25 kW heater. If the room is still below 18 °C, the heater power doubles for the next hour, up to 35 kW, for up to 8 hours.
4. Each hour, `simulator.py` calculates the temperature change:

   ```
   ΔT = (E − UA × (T_in − T_out) × 3.6) / C
   ```

   | Symbol | Meaning | Value for a 50 m² home |
   |---|---|---|
   | `E` | Energy from the heater in one hour: power in kW × 3,600 | 0.25 kW → 900 kJ, doubling |
   | `UA` | Heat lost through walls and windows per °C of difference | 100 W/K |
   | `3.6` | Turns watts over one hour into kJ | |
   | `C` | Energy needed to warm the home by 1 °C: moist air plus walls and furniture | about 1,500 kJ/K |

   Humid air holds slightly more heat, so `C` grows with the indoor humidity. When it is warmer outside than inside, heat flows in and the room warms faster. Each result varies by up to ±10 %, like a real thermometer.
5. Every hour is labelled by **energy spent per °C gained**, compared with `C`, the cost with no heat loss: up to 1.25× is `High-Efficient`, up to 1.75× is `Medium-Efficient`, above that or with no warming is `Low-Efficient`.
6. Small measurement noise (±5 %) is added, then Logistic Regression, Decision Tree and Random Forest are trained on an 80/20 split.
7. The model with the best average of accuracy, precision, recall, F1 and ROC AUC is retrained on all rows and labels the last 40.
8. The recommended heater power is the average power of the rows it labels `High-Efficient`.

## Physics check

Next to the recommendation, the page shows a scientific estimate: the heater power that warms this home to 18 °C in one hour. It comes from a heat-balance model (`physics_check.py`): the energy to warm the air, walls and furniture, plus the heat lost through the walls, or minus the heat gained when it is warmer outside.

- **Agreement** is `100 % − |recommended − physics| ÷ physics`, so 100 % means the two match.
- The page also shows how long the recommended power takes to reach 18 °C, simulated minute by minute.

## Units

- **kW (power):** the heater setting for each hour, and the recommended heater power. This is what you set on a heater.
- **kWh (energy):** energy used, as on a power bill. kJ appears only inside the physics formula. One hour at 1 kW uses 1 kWh.
- The heater goes up to **35 kW**, about a large combi boiler at full power.

## Architecture

```mermaid
flowchart LR
    user["Browser"] -->|"page, readings, start"| app["Flask app"]
    app -.->|"progress over Socket.IO"| user
    app -->|"outdoor weather"| owm["OpenWeatherMap"]
    app --> sim["simulator.py: heat balance"]
    app --> csv[("CSV files in static/")]
    app --> ml["scikit-learn classifiers"]
```

## Technologies

| Area | What it uses |
|---|---|
| Runtime | Python 3.13, managed with `uv` |
| Web framework | Flask, Flask-SocketIO for live progress |
| Simulation | Lumped heat-balance model: envelope heat loss, moist-air heat capacity |
| Weather | OpenWeatherMap Current Weather API, by coordinates or city |
| Machine learning | scikit-learn: Logistic Regression, Decision Tree, Random Forest |
| Data | pandas, NumPy, CSV files |
| Frontend | HTML, CSS and JavaScript with no build step, browser Geolocation API |
| Secrets | `.env` file loaded with python-dotenv, never committed |

## Design decisions

- **Physics instead of AI:** every temperature change follows energy balance, so results are consistent, explainable and free.
- **Indoor reading as the starting point:** the room's own temperature drives the heat loss, so a cold room and a nearly warm room behave differently.
- **Realistic power:** runs start with a 0.25 kW heater and double it each hour, up to a 35 kW combi boiler, so the data covers both too little and too much heating.
- **Efficiency relative to the home:** labels compare the energy per °C with the home's own heat capacity, so they work for any size and climate.
- **Small, realistic noise:** ±10 % on each measurement and ±5 % on the features, instead of capping values.
- **Three classifiers, best one wins:** the choice is made by the average of five metrics, not by accuracy alone.
- **Safe limits:** at most 8 heating hours per run, so a run always ends.
- **Real location only:** the simulation waits for the browser location and stops with a clear message if it is not shared, so the weather always matches where you are.

## Assumptions

- `UA` and `C` are typical values for an insulated 50 m² apartment, not measured ones. Real homes can differ by 2–3 times.
- The model does not include sunlight, ventilation, heat from people and appliances, or heater efficiency.
- Calibrating `UA` and `C` with a few days of real thermostat readings would make the results match a specific home.

## Project layout

```
main.py           Flask app: pages, weather lookup, heating runs, progress over Socket.IO
simulator.py      Heat-balance model of the home
ecobrain.py       Trains the three classifiers and picks the recommended heater power
physics_check.py  Scientific estimate and agreement shown next to the recommendation
static/           main.js, main.css, dataindoor.csv, dataoutdoor.csv
templates/        index.html
.env.example      The settings the app needs
pyproject.toml    Dependencies; uv.lock pins exact versions
```

Each run also writes `static/progresses.csv` and `static/predictions.csv`. They are not committed.

## Run it

You need [uv](https://docs.astral.sh/uv/) and a free OpenWeatherMap API key.

```bash
cp .env.example .env    # then add your key
uv run main.py
```

Open http://127.0.0.1:5000, press **Run heating simulation** and allow location access.

## Settings

| Name | What for |
|---|---|
| `OPENWEATHERMAP_API_KEY` | Fetches the outdoor weather |

The home size, target temperature, starting and maximum heater power and efficiency limits are constants at the top of `main.py`. The building values are at the top of `simulator.py`.
