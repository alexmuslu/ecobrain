# Ecobrain

A smart home heating demo. It simulates how a home warms up with a physics model, then uses two machine learning models: a **regression** model works out the heater power that brings the room to 18 °C in one hour, and a **classifier** says how efficient that power is.

This is the **v3-regression** branch. The other branches:

- [v1-gpt-oriented](https://github.com/alexmuslu/ecobrain/tree/v1-gpt-oriented): an OpenAI model estimates the temperature change.
- [v2-science-oriented](https://github.com/alexmuslu/ecobrain/tree/v2-science-oriented): a physics formula estimates it, and the recommendation is the average power of the most efficient hours.

## Features

- Shows the indoor, target (18 °C) and outdoor temperature, with a scale that marks how far the room is from the target.
- Outdoor weather for your location: the browser asks for your position, and the simulation runs only once it is shared.
- One button runs the whole simulation: a new indoor reading, 20 heating runs and model training, in a few seconds.
- Live progress bar with a real percentage, sent from the server while the simulation runs.
- Result: the recommended heater power in kW, how long it takes to reach 18 °C, its efficiency label, and an accuracy ring that compares it with a scientific estimate.
- No AI API key or cost: only a free weather key is needed.

## How it works

1. The browser makes a representative indoor reading (temperature and humidity) and treats it as a real sensor value.
2. The server fetches the current outdoor temperature and humidity from OpenWeatherMap.
3. **20 heating runs.** Each run starts at the indoor reading with its own heater power, spread from 0.25 kW to 16 kW across the runs, and heats the home for one hour. If the room is still below 18 °C, the heater power doubles for the next hour, up to 35 kW, for up to 8 hours.
4. Each hour, `simulator.py` calculates the temperature change minute by minute with a heat-balance formula, so the heat loss follows the rising indoor temperature:

   ```
   ΔT = (E − UA × (T_in − T_out) × 3.6) / C
   ```

   | Symbol | Meaning | Value for a 50 m² home |
   |---|---|---|
   | `E` | Energy from the heater in one hour: power in kW × 3,600 | 0.25 kW → 900 kJ, doubling |
   | `UA` | Heat lost through walls and windows per °C of difference | 100 W/K |
   | `3.6` | Turns watts over one hour into kJ | |
   | `C` | Energy needed to warm the home by 1 °C: moist air plus walls and furniture | about 1,500 kJ/K |

   Each result varies by up to ±10 %, like a real thermometer, and ±5 % noise is added to the saved features.
5. Every hour is labelled by **energy spent per °C gained**, compared with `C`: up to 1.25× is `High-Efficient`, up to 1.75× is `Medium-Efficient`, above that or with no warming is `Low-Efficient`.
6. **Regression.** Linear Regression, Random Forest and Gradient Boosting learn the temperature gain of one hour from the heater power, the indoor temperature at the start of the hour and the humidity. They are scored with 5-fold cross-validation; the best R² wins, and when two are within 0.005 the simpler one does. The winner is retrained on every hour.
7. **Recommendation.** The regression model is asked about every power from 0.05 kW to 35 kW in 0.05 kW steps, for the current indoor reading. The recommendation is the lowest power predicted to reach 18 °C in one hour. If none does, it is 35 kW.
8. **Classification.** Logistic Regression, Decision Tree and Random Forest learn the efficiency labels. The one with the best average of accuracy, precision, recall, F1 and ROC AUC labels the recommended power.

## Physics check

Next to the recommendation, the page shows a scientific estimate: the heater power that warms this home to 18 °C in one hour, calculated directly from the heat-balance model in `physics_check.py`.

- **Accuracy** is `100 % − |recommended − physics| ÷ physics`. The ring is green from 80 %, amber between 50 % and 80 %, and red at 50 % or below.
- The time under the kW value shows how long the recommended power takes to reach 18 °C, simulated minute by minute.

Both answer the same question, so a high accuracy shows that the regression model has learned the physics from the simulated data.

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
    csv --> reg["recommender.py: regression"]
    csv --> clf["ecobrain.py: classifier"]
    reg --> clf
    app --> phys["physics_check.py: accuracy"]
```

## Technologies

| Area | What it uses |
|---|---|
| Runtime | Python 3.13, managed with `uv` |
| Web framework | Flask, Flask-SocketIO for live progress |
| Simulation | Lumped heat-balance model: envelope heat loss, moist-air heat capacity |
| Weather | OpenWeatherMap Current Weather API, by coordinates |
| Machine learning | scikit-learn regression (Linear, Random Forest, Gradient Boosting) and classification (Logistic Regression, Decision Tree, Random Forest) |
| Data | pandas, NumPy, CSV files |
| Frontend | HTML, CSS and JavaScript with no build step, browser Geolocation API |
| Secrets | `.env` file loaded with python-dotenv, never committed |

## Design decisions

- **Two models, two questions:** regression answers "how much power?", classification answers "how efficient is it?". Neither has to stand in for the other.
- **A recommendation with a clear meaning:** the lowest power that reaches 18 °C in one hour, so it can be checked against physics and acted on.
- **Varied starting powers:** each run starts at a different power, so the models see many powers at today's reading and can interpolate instead of guess.
- **Search instead of a formula:** the recommendation is found by asking the regression model about every power in small steps, so any model type works.
- **Best model wins:** regression models are compared with 5-fold cross-validation and classifiers on a held-out 20 %; each winner is retrained on all data.
- **Accuracy you can read:** the same question is answered by the physics model, and the gap is shown as a coloured ring.
- **Physics instead of AI for the data:** every temperature change follows energy balance, so results are consistent, explainable and free.
- **Real location only:** the simulation waits for the browser location and stops with a clear message if it is not shared, so the weather always matches where you are.

## Assumptions

- `UA` and `C` are typical values for an insulated 50 m² apartment, not measured ones. Real homes can differ by 2–3 times.
- The model does not include sunlight, ventilation, heat from people and appliances, or heater efficiency.
- All 20 runs start from the same reading, so the models learn this home under today's weather, not every possible condition.

## Project layout

```
main.py           Flask app: pages, weather lookup, heating runs, progress over Socket.IO
simulator.py      Heat-balance model used to simulate the heating runs
recommender.py    Regression model and the recommended heater power
ecobrain.py       Efficiency classifiers that label the recommendation
physics_check.py  Scientific estimate and accuracy shown next to the recommendation
static/           main.js, main.css
templates/        index.html
.env.example      The settings the app needs
pyproject.toml    Dependencies; uv.lock pins exact versions
```

Each run also writes the readings and results to CSV files in `static/`. They are not committed.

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
