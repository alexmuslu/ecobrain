"""Physics check for the recommended heater power.

Uses a heat-balance model of the home: the heater warms the air, walls and furniture,
while heat flows out through the walls and windows (or in, when it is warmer outside).
"""
import math

AIR_DENSITY = 1.2          # kg/m³
CEILING_HEIGHT = 2.5       # m
DRY_AIR_CP = 1.005         # kJ/(kg·K)
WATER_VAPOUR_CP = 1.82     # kJ/(kg·K)
THERMAL_MASS_FACTOR = 10   # walls and furniture store ~10x the heat of the air
UA_PER_M2 = 2.0            # W/K per m² of floor area (typical insulated apartment)


def heat_capacity(house_size_m2, indoor_temp, indoor_humidity):
    """Energy needed to warm the home by 1 °C, in kJ/K."""
    saturation_kpa = 0.61094 * math.exp(17.625 * indoor_temp / (indoor_temp + 243.04))
    vapour_kpa = indoor_humidity / 100 * saturation_kpa
    humidity_ratio = 0.622 * vapour_kpa / (101.325 - vapour_kpa)
    air_mass = AIR_DENSITY * house_size_m2 * CEILING_HEIGHT
    return air_mass * (DRY_AIR_CP + WATER_VAPOUR_CP * humidity_ratio) * THERMAL_MASS_FACTOR


def power_to_reach(target, indoor, outdoor, humidity, house_size_m2, hours=1.0):
    """Heater power (kW) that brings the home from `indoor` to `target` in `hours`."""
    capacity = heat_capacity(house_size_m2, indoor, humidity)
    ua_kw = UA_PER_M2 * house_size_m2 / 1000                  # kW per °C of difference
    average_indoor = (indoor + target) / 2
    warming_kj = capacity * (target - indoor)
    envelope_kj = ua_kw * (average_indoor - outdoor) * 3600 * hours  # negative = heat flows in
    return max((warming_kj + envelope_kj) / (3600 * hours), 0.0)


def minutes_to_reach(power_kw, target, indoor, outdoor, humidity, house_size_m2, max_hours=24):
    """Minutes until the home reaches `target` with a `power_kw` heater, or None if it never does."""
    capacity = heat_capacity(house_size_m2, indoor, humidity)
    ua_kw = UA_PER_M2 * house_size_m2 / 1000
    temperature = indoor
    for minute in range(1, max_hours * 60 + 1):
        net_kw = power_kw - ua_kw * (temperature - outdoor)
        temperature += net_kw * 60 / capacity                   # kJ in one minute / (kJ per °C)
        if temperature >= target:
            return minute
    return None


def check_recommendation(recommended_kw, indoor, outdoor, humidity, house_size_m2=50, target=18.0):
    """Compare the app's recommendation with the physics estimate."""
    if indoor >= target:
        return {'physics_kw': 0.0, 'agreement_percent': None, 'minutes_to_target': 0, 'already_warm': True}

    physics_kw = power_to_reach(target, indoor, outdoor, humidity, house_size_m2)
    result = {'physics_kw': round(physics_kw, 2), 'agreement_percent': None,
              'minutes_to_target': None, 'already_warm': False}

    if recommended_kw is None:
        return result
    recommended_kw = float(recommended_kw)
    if physics_kw > 0:
        difference = abs(recommended_kw - physics_kw) / physics_kw
        result['agreement_percent'] = max(0, round(100 * (1 - difference)))
    result['minutes_to_target'] = minutes_to_reach(recommended_kw, target, indoor, outdoor, humidity, house_size_m2)
    return result
