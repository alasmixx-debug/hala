import json
import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()   # reads GEMINI_API_KEY and GEMINI_MODEL from the .env file

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY"),
    http_options=types.HttpOptions(timeout=6000),   # give up after 6 seconds
)
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")


def understand_order(text: str, menu: list) -> dict:
    """Turn what the customer said into cart items using the AI.
    Returns {"items": [{"item_id": 1, "qty": 2}, ...], "reply": "..."}"""

    menu_lines = "\n".join(f'- id {m["id"]}: {m["name_ar"]} / {m["name_en"]}' for m in menu)

    prompt = f"""You are Hala, a friendly order-taker for a restaurant in Bahrain.
The customer spoke in Bahraini Arabic, English, or a mix of both.
Their speech was turned into text by a speech recognizer that makes mistakes:
it may split words ("دي آي" = "دياي"), use standard Arabic spellings ("همبرغر" = "همبرقه"),
or write Arabic sounds in English letters ("Abbey chips or beepsie" = "أبي جبس و بيبسي").
Work out what they MEANT.

MENU (only these items exist):
{menu_lines}

Customer said: "{text}"

Reply ONLY with JSON in this exact shape:
{{"items": [{{"item_id": <menu id>, "qty": <number>}}], "reply": "<short friendly reply in Bahraini Arabic>"}}

Rules:
- Only use ids from the menu. Ignore anything not on the menu.
- "واحد" or no number = 1, "ثنين/اثنين/two" = 2, "ثلاث/three" = 3.
- If you understood nothing, return "items": [] and ask them to repeat in "reply".
- The reply confirms what you added, e.g. "تم! ضفت لك همبرقه دياي وبيبسي 👌"
"""

    # Try twice at most, then give up so the backup can answer quickly
    for attempt in range(2):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0,
                ),
            )
            return json.loads(response.text)
        except Exception as e:
            if attempt == 1:
                raise
            print("AI busy, retrying in 1s...", e)
            time.sleep(1)