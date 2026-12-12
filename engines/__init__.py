"""The three ways Ecobrain can simulate heating and recommend a heater power.

Each engine module has a `run(indoor, outdoor, progress)` function that writes the simulated
heating hours to static/progresses.csv, trains its models and returns the recommendation.
Engines are imported only when used, so v2 and v3 work without an OpenAI key.
"""
import importlib
import os

VERSIONS = {
    'v1': {
        'module': 'engines.gpt_engine',
        'name': 'GPT simulation',
        'description': 'An OpenAI model estimates how much the home warms up',
        'hint': 'Uses your location for the outdoor weather, takes a new indoor reading, asks an OpenAI model about 20 heating runs and finds the most efficient heater power.',
        'needs_openai': True,
    },
    'v2': {
        'module': 'engines.physics_engine',
        'name': 'Physics simulation',
        'description': 'A heat-balance formula; the average of the most efficient hours',
        'hint': 'Uses your location for the outdoor weather, takes a new indoor reading, simulates 20 heating runs and finds the most efficient heater power.',
        'needs_openai': False,
    },
    'v3': {
        'module': 'engines.regression_engine',
        'name': 'Regression',
        'description': 'Regression finds the power that reaches 18 °C in one hour',
        'hint': 'Uses your location for the outdoor weather, takes a new indoor reading, simulates 20 heating runs and works out the heater power that reaches 18 °C in one hour.',
        'needs_openai': False,
    },
}
DEFAULT_VERSION = 'v3'


def available(version):
    """v1 needs an OpenAI key in .env; the others always work."""
    return not VERSIONS[version]['needs_openai'] or bool(os.getenv('OPENAI_API_KEY'))


def run(version, indoor, outdoor, progress):
    return importlib.import_module(VERSIONS[version]['module']).run(indoor, outdoor, progress)
