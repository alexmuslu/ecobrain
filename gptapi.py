import os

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


def ask_ai(kilojoule, house_size, out_temperature, out_humidity):
    question = "If we want to heat a house with an interior width of " + house_size + " square meters with " + kilojoule + " kilojoules for one hour while outdoor is " + out_temperature + " degree celcius and outdoor humidity is " + out_humidity + " percent, what is the estimated temperature change after one hour? give me only one word answer: the integer of result. You must respond me with an integer, you shouldnt do anything else."

    conversation_history = [
        {"role": "system", "content": "Sen yardımsever bir yapay zeka asistanısın."},
        {"role": "user", "content": question},
    ]

    response = _create(conversation_history)
    return response.choices[0].message.content
