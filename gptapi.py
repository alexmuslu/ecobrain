import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

api_key = os.getenv("OPENAI_API_KEY")

client = OpenAI(
    api_key=api_key,
)


def ask_ai(kilojoule, house_size, out_temperature, out_humidity):
    question = "If we want to heat a house with an interior width of " + house_size + " square meters with " + kilojoule + " kilojoules for one hour while outdoor is " + out_temperature + " degree celcius and outdoor humidity is " + out_humidity + " percent, what is the estimated temperature change after one hour? give me only one word answer: the integer of result. You must respond me with an integer, you shouldnt do anything else."

    conversation_history = [
        {"role": "system", "content": "Sen yardımsever bir yapay zeka asistanısın."},
        {"role": "user", "content": question},
    ]

    response = client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-6-luna"),
        messages=conversation_history
    )

    return response.choices[0].message.content