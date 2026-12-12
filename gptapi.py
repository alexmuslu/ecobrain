import os
import re

from dotenv import load_dotenv
from openai import BadRequestError, OpenAI

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
MODEL = os.getenv("OPENAI_MODEL", "gpt-6-luna")

# The answer is a single number, so the model does not need to think for long.
# Try the lowest reasoning effort first; models name it differently, and some do not support it at all.
_effort_candidates = [os.getenv("OPENAI_REASONING_EFFORT")] if os.getenv("OPENAI_REASONING_EFFORT") else ["none", "minimal", "low"]
_effort = _effort_candidates[0]


def _create(messages):
    """Call the model with the lowest supported reasoning effort, remembering what works."""
    global _effort
    while _effort is not None:
        try:
            return client.chat.completions.create(model=MODEL, messages=messages, reasoning_effort=_effort)
        except BadRequestError as error:
            if "reasoning" not in str(error).lower():
                raise
            remaining = _effort_candidates[_effort_candidates.index(_effort) + 1:] if _effort in _effort_candidates else []
            print(f"{MODEL} does not accept reasoning_effort={_effort!r}; trying {remaining[0] if remaining else 'the default'}")
            _effort = remaining[0] if remaining else None
    return client.chat.completions.create(model=MODEL, messages=messages)


SYSTEM_PROMPT = (
    "You estimate how much a home's indoor temperature changes when it is heated. "
    "When details are missing, assume a typical insulated apartment. "
    "Reply with one number only: the indoor temperature change in °C after one hour, for example 0.4 or 2. "
    "Use 0 if the energy is too small to change the temperature. Never reply with words."
)


def ask_ai(heater_kw, house_size, out_temperature, out_humidity):
    question = (
        f"Home size: {house_size} m². "
        f"Heater power: {heater_kw} kW, running for one hour. "
        f"Outdoor temperature: {out_temperature} °C. "
        f"Outdoor humidity: {out_humidity} %. "
        "Indoor temperature change after one hour, in °C?"
    )

    conversation_history = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]

    response = _create(conversation_history)
    answer = (response.choices[0].message.content or "").strip()

    # Keep only the number, in case the model adds a unit or a word ("about 0.3 °C")
    match = re.search(r"-?\d+(?:[.,]\d+)?", answer)
    return match.group(0).replace(",", ".") if match else answer
