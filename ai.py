import os
import json
import time
import struct
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()   # reads the settings from .env

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY"),
    http_options=types.HttpOptions(timeout=15000),   # give up after 15 seconds
)
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")


# ---------- Understanding the order (used only when keywords fail) ----------
def understand_order(text, menu):
    menu_lines = "\n".join(
        f'{m["id"]}: {m["name_ar"]} / {m["name_en"]} ({m["price"]:.3f} BD)' for m in menu
    )
    prompt = f"""You are Hala, a friendly drive-thru order taker in Bahrain.
The customer speaks Bahraini Arabic, English, or a mix.

MENU (id: Arabic / English):
{menu_lines}

The text comes from a speech recognizer, so words may be misheard or misspelled.
Examples: "دي آي" = "دياي", "همبرغر" = "همبرقه", "Abbey chips or beepsie" = "أبي جبس او بيبسي".
Match what the customer most likely meant. Only use item ids from the menu.
If nothing matches, return an empty items list.

Customer said: "{text}"

Reply ONLY with JSON in this exact shape:
{{"items": [{{"item_id": 1, "qty": 1}}], "reply": "short friendly reply in Bahraini Arabic"}}"""

    for attempt in range(2):          # try twice if Gemini is busy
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
            print(f"Gemini attempt {attempt + 1} failed:", e)
            if attempt == 0:
                time.sleep(1)
    raise RuntimeError("Gemini not available")


# ---------- Hala's voice: the same settings as Google AI Studio ----------
tts_client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY"),
    http_options=types.HttpOptions(api_version="v1beta", timeout=15000),
)
TTS_MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
HALA_VOICE = os.getenv("HALA_VOICE", "Fola")      # the voice from AI Studio
speech_cache = {}                                 # sentence already said → instant


def make_speech(text, voice=None):
    if text in speech_cache:
        return speech_cache[text]

    response = tts_client.models.generate_content(
        model=TTS_MODEL,
        contents="## Transcript:\n" + text,       # same format AI Studio sends
        config=types.GenerateContentConfig(
            temperature=1,
            response_modalities=["audio"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=HALA_VOICE)
                )
            ),
        ),
    )

    # collect the audio pieces
    audio = bytearray()
    mime_type = "audio/L16;rate=24000"
    for part in response.candidates[0].content.parts:
        if part.inline_data and part.inline_data.data:
            audio.extend(part.inline_data.data)
            mime_type = part.inline_data.mime_type or mime_type
    if not audio:
        raise RuntimeError("No audio returned")

    wav = bytes(audio) if "wav" in mime_type else to_wav(bytes(audio), mime_type)
    speech_cache[text] = wav
    return wav


def to_wav(pcm, mime_type):
    """Gemini sends raw sound (PCM). Browsers need a WAV header in front of it."""
    rate, bits = 24000, 16
    for param in mime_type.split(";"):
        param = param.strip()
        if param.lower().startswith("rate="):
            rate = int(param.split("=", 1)[1])
        elif param.startswith("audio/L"):
            bits = int(param.split("L", 1)[1])
    block = bits // 8
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF", 36 + len(pcm), b"WAVE", b"fmt ", 16, 1, 1,
        rate, rate * block, block, bits, b"data", len(pcm),
    )
    return header + pcm