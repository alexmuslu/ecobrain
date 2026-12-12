"""Physics-based room heating model.

Treats the home as a single thermal mass that gains heat from the heater and loses
(or gains) heat through its envelope, depending on the indoor/outdoor temperature difference.

    dT/dt = (P_heater − UA × (T_in − T_out)) / C

P_heater  heater power (kW)
UA        heat loss coefficient of the building envelope (kW/K)
C         effective heat capacity of the home (kJ/K): moist air plus the
          walls and furniture that warm up with it
"""
import math
import random

AIR_DENSITY = 1.2          # kg/m³ at room temperature
CEILING_HEIGHT = 2.5       # m
DRY_AIR_CP = 1.005         # kJ/(kg·K)
WATER_VAPOUR_CP = 1.82     # kJ/(kg·K)
THERMAL_MASS_FACTOR = 10   # walls and furniture store ~10x the heat of the air
UA_PER_M2 = 2.0            # W/K per m² of floor area (typical insulated apartment)
MEASUREMENT_NOISE = 0.10   # ±10 % spread, like a real thermometer reading


def humidity_ratio(temp_c, relative_humidity):
    """Kilograms of water vapour per kilogram of dry air."""
    saturation_kpa = 0.61094 * math.exp(17.625 * temp_c / (temp_c + 243.04))
    vapour_kpa = relative_humidity / 100 * saturation_kpa
    return 0.622 * vapour_kpa / (101.325 - vapour_kpa)


def heat_capacity(house_size_m2, indoor_temp, indoor_humidity):
    """Effective heat capacity of the home in kJ/K. Humid air needs slightly more energy."""
    air_mass = AIR_DENSITY * house_size_m2 * CEILING_HEIGHT
    moist_air_cp = DRY_AIR_CP + WATER_VAPOUR_CP * humidity_ratio(indoor_temp, indoor_humidity)
    return air_mass * moist_air_cp * THERMAL_MASS_FACTOR


def simulate_heating(heater_kw, house_size_m2, indoor_temp, outdoor_temp, indoor_humidity, steps=60):
    """Temperature change (°C) after running a `heater_kw` heater for one hour.

    The hour is split into `steps` equal parts, so the heat loss can follow the rising indoor
    temperature. steps=1 is the single-step model of v2; steps=60 (one-minute steps) is v3's.
    """
    capacity = heat_capacity(house_size_m2, indoor_temp, indoor_humidity)
    ua_kw = UA_PER_M2 * house_size_m2 / 1000
    seconds = 3600 / steps
    temperature = indoor_temp
    for _ in range(steps):
        net_kw = heater_kw - ua_kw * (temperature - outdoor_temp)  # negative loss = heat flows in
        temperature += net_kw * seconds / capacity
    delta_t = temperature - indoor_temp
    return delta_t * random.uniform(1 - MEASUREMENT_NOISE, 1 + MEASUREMENT_NOISE)
