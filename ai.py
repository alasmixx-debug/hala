import os
import json
import time
import struct
import hashlib
import threading
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()   # reads the settings from .env

API_KEY = os.getenv("GEMINI_API_KEY")   # optional: Hala works without it (keywords + recorded voice)

client = genai.Client(
    api_key=API_KEY,
    http_options=types.HttpOptions(timeout=15000),   # give up after 15 seconds
) if API_KEY else None
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")


# ---------- Understanding the order (used only when keywords fail) ----------
def understand_order(text, menu):
    if client is None:
        raise RuntimeError("No GEMINI_API_KEY: AI fallback is off")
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
    api_key=API_KEY,
    http_options=types.HttpOptions(api_version="v1beta", timeout=15000),
) if API_KEY else None
TTS_MODEL = os.getenv("GEMINI_TTS_MODEL", "gemini-3.8-flash-tts")
HALA_VOICE = os.getenv("HALA_VOICE", "Fola")      # the voice from AI Studio
speech_cache = {}                                 # sentence already said → instant
CACHE_DIR = "tts_cache"                           # sentences saved on disk, kept after restart
os.makedirs(CACHE_DIR, exist_ok=True)


def cache_path(text):
    name = hashlib.sha1(f"{TTS_MODEL}|{HALA_VOICE}|{text}".encode("utf-8")).hexdigest()
    return os.path.join(CACHE_DIR, name + ".wav")


last_live = 0.0                                   # when a customer last needed Hala's voice


def make_speech(text, voice=None, live=True):
    global last_live
    if live:
        last_live = time.time()                   # the warm-up waits while customers talk
    if text in speech_cache:
        return speech_cache[text]
    path = cache_path(text)
    if os.path.exists(path):                      # made before → read it from disk
        with open(path, "rb") as f:
            speech_cache[text] = f.read()
        return speech_cache[text]

    # Gemini can be busy (503) or say "too many requests" (429): wait a bit and try again
    for attempt in range(3):
        try:
            wav = generate_voice(text)
            break
        except Exception as e:
            print(f"Fola attempt {attempt + 1} failed:", e)
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))

    speech_cache[text] = wav
    with open(path, "wb") as f:                   # keep it for next time
        f.write(wav)
    return wav


def generate_voice(text):
    if tts_client is None:
        raise RuntimeError("No GEMINI_API_KEY: live voice is off")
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
    audio = bytearray()                           # collect the audio pieces
    mime_type = "audio/L16;rate=24000"
    for part in response.candidates[0].content.parts:
        if part.inline_data and part.inline_data.data:
            audio.extend(part.inline_data.data)
            mime_type = part.inline_data.mime_type or mime_type
    if not audio:
        raise RuntimeError("No audio returned")
    return bytes(audio) if "wav" in mime_type else to_wav(bytes(audio), mime_type)


# ---------- Warm-up: prepare common sentences in the background ----------
warming = threading.Lock()

def warm_up(phrases):
    """Makes the audio for sentences that are not saved yet, slowly, in the background.
    It never competes with a real customer: it pauses while someone is talking to Hala,
    and goes slowly so the free Gemini limit is left for live replies."""
    if tts_client is None:
        return 0
    todo = [p for p in phrases if p not in speech_cache and not os.path.exists(cache_path(p))]
    if not todo or not warming.acquire(blocking=False):
        return len(todo)

    def run():
        try:
            time.sleep(20)                               # let the page and greeting go first
            for i, phrase in enumerate(todo):
                while time.time() - last_live < 15:      # a customer is talking → wait
                    time.sleep(1)
                try:
                    make_speech(phrase, live=False)
                    print(f"Voice warm-up {i + 1}/{len(todo)}: {phrase}")
                    time.sleep(8)                        # slow: about 7 per minute
                except Exception as e:
                    print("Voice warm-up paused for 1 minute:", e)
                    time.sleep(60)
        finally:
            warming.release()

    threading.Thread(target=run, daemon=True).start()
    return len(todo)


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
