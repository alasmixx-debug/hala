import time
import json
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from database import create_tables, get_connection
from ai import understand_order, make_speech, warm_up
from matcher import match_order, normalize
import brain

app = FastAPI()
create_tables()
brain.load()
app.mount("/static", StaticFiles(directory="static"), name="static")

MENU = [
    {"id": 1, "name_ar": "همبرقه دياي", "name_en": "Chicken Burger", "price": 1.600, "category": "Burgers"},
    {"id": 2, "name_ar": "شاورما دياي", "name_en": "Chicken Shawarma", "price": 0.700, "category": "Sandwiches"},
    {"id": 3, "name_ar": "جبس", "name_en": "French Fries", "price": 0.500, "category": "Sides"},
    {"id": 4, "name_ar": "بيبسي", "name_en": "Pepsi", "price": 0.300, "category": "Drinks"},
    {"id": 5, "name_ar": "جبن إضافي", "name_en": "Extra Cheese", "price": 0.200, "category": "Extras"},
    {"id": 6, "name_ar": "كاتشب إضافي", "name_en": "Extra Ketchup", "price": 0.100, "category": "Extras"},
]

STATUSES = ["received", "preparing", "out_for_delivery", "delivered", "cancelled"]


# ---------- Data shapes ----------
class OrderItem(BaseModel):
    item_id: int
    qty: int = Field(gt=0, le=20)

class NewOrder(BaseModel):
    customer_name: str = Field(min_length=1)
    phone: str = Field(min_length=8)
    address: str = Field(min_length=3)
    items: list[OrderItem] = Field(min_length=1)

class StatusUpdate(BaseModel):
    status: str

class VoiceText(BaseModel):
    text: str = Field(min_length=1, max_length=500)

class WarmUp(BaseModel):
    phrases: list[str] = Field(max_length=200)

class PitchLog(BaseModel):
    hz: float = Field(gt=50, lt=500)            # the customer's median voice pitch
    samples: int = Field(ge=1)                  # how many pitch measurements
    guess: str = Field(pattern="^(m|f)$")       # what Hala guessed
    final: str = Field(pattern="^(m|f)$")       # after the tester corrected the chip (or not)
    lang: str = Field(pattern="^(ar|en)$")

class TeachWord(BaseModel):
    word: str = Field(min_length=2, max_length=40)
    item_id: int

class SpeakText(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    voice: str = "Sulafat"


# ---------- Helpers ----------
def find_item(item_id):
    for item in MENU:
        if item["id"] == item_id:
            return item
    return None

def load_order(order_id):
    with get_connection() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            return None
        items = conn.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
    result = dict(order)
    result["items"] = [dict(i) for i in items]
    return result


# ---------- Pages ----------
@app.get("/")
def home():
    return FileResponse("static/index.html")

@app.get("/sw.js")
def service_worker():                            # served from the root so it controls the whole app
    return FileResponse("static/sw.js", media_type="application/javascript")

@app.get("/results")
def results_page():
    return FileResponse("static/results.html")

@app.get("/ai")
def ai_page():
    return FileResponse("static/ai.html")

@app.get("/teach")
def teach_page():
    return FileResponse("static/teach.html")

@app.get("/dashboard")
def dashboard():
    return FileResponse("static/dashboard.html")


# ---------- Menu ----------
@app.get("/menu")
def get_menu():
    return MENU

@app.get("/menu/{item_id}")
def get_menu_item(item_id: int):
    item = find_item(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


# ---------- Orders ----------
@app.post("/orders")
def create_order(order: NewOrder):
    total = 0
    lines = []
    for line in order.items:
        item = find_item(line.item_id)
        if item is None:
            raise HTTPException(status_code=400, detail=f"Item {line.item_id} not on the menu")
        total += item["price"] * line.qty          # price is calculated on the server
        lines.append((item, line.qty))

    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO orders (customer_name, phone, address, total) VALUES (?, ?, ?, ?)",
            (order.customer_name, order.phone, order.address, round(total, 3)),
        )
        order_id = cur.lastrowid
        for item, qty in lines:
            conn.execute(
                "INSERT INTO order_items (order_id, item_id, name_ar, name_en, qty, price) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (order_id, item["id"], item["name_ar"], item["name_en"], qty, item["price"]),
            )
    return load_order(order_id)

@app.get("/orders")
def list_orders():
    with get_connection() as conn:
        rows = conn.execute("SELECT id FROM orders ORDER BY id DESC LIMIT 50").fetchall()
    return [load_order(r["id"]) for r in rows]

@app.get("/orders/{order_id}")
def get_order(order_id: int):
    order = load_order(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@app.patch("/orders/{order_id}/status")
def update_status(order_id: int, body: StatusUpdate):
    if body.status not in STATUSES:
        raise HTTPException(status_code=400, detail="Invalid status")
    with get_connection() as conn:
        cur = conn.execute("UPDATE orders SET status = ? WHERE id = ?", (body.status, order_id))
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Order not found")
    return load_order(order_id)


# ---------- Voice: understanding ----------
@app.post("/voice/understand")
def voice_understand(body: VoiceText):
    start = time.time()
    result = match_order(body.text, MENU, learned_words(), tagger=brain.tagger)   # keywords + taught words + trained model
    source = "model" if result["model_words"] else "keywords"
    intent, intent_conf = brain.intent(normalize(body.text))
    if not result["items"]:
        try:
            result = understand_order(body.text, MENU)   # 2nd: AI fallback
            source = "ai"
        except Exception as e:
            print("AI unavailable:", e)

    items = []
    for line in result.get("items", []):          # AI suggests, system verifies
        item = find_item(int(line.get("item_id", 0)))
        qty = int(line.get("qty", 1))
        if item is not None and 1 <= qty <= 20:
            items.append({"item_id": item["id"], "qty": qty})
    if not items:
        source = "none"                           # nothing understood

    ms = int((time.time() - start) * 1000)        # how long it took
    with get_connection() as conn:                # saved for the report / analysis
        conn.execute(
            "INSERT INTO voice_logs (heard, items, source, ms) VALUES (?, ?, ?, ?)",
            (body.text, json.dumps(items), source, ms),
        )
    return {"heard": body.text, "items": items, "reply": result.get("reply", ""), "source": source,
            "intent": intent, "intent_conf": intent_conf, "model_words": result.get("model_words", [])}


@app.post("/voice/intent")
def voice_intent(body: VoiceText):
    intent, conf = brain.intent(normalize(body.text))
    return {"intent": intent, "confidence": conf}


@app.get("/voice/logs")
def voice_logs():
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM voice_logs ORDER BY id DESC LIMIT 200").fetchall()
    return [dict(r) for r in rows]


# ---------- Voice: speaking (Gemini AI voice) ----------
@app.post("/voice/speak")
def voice_speak(body: SpeakText):
    try:
        audio = make_speech(body.text, body.voice)
    except Exception as e:
        print("TTS unavailable:", e)
        raise HTTPException(status_code=503, detail="AI voice not available")
    return Response(content=audio, media_type="audio/wav")


@app.post("/voice/warmup")
def voice_warmup(body: WarmUp):
    phrases = [p for p in body.phrases if 0 < len(p) <= 300]
    return {"to_prepare": warm_up(phrases)}


# ---------- Testing: man / woman voice detection ----------
@app.post("/voice/pitch")
def save_pitch(body: PitchLog):
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO pitch_logs (hz, samples, guess, final, corrected, lang) VALUES (?, ?, ?, ?, ?, ?)",
            (body.hz, body.samples, body.guess, body.final, int(body.guess != body.final), body.lang),
        )
    return {"saved": True}


@app.get("/voice/stats")
def voice_stats():
    with get_connection() as conn:
        pitch = [dict(r) for r in conn.execute("SELECT * FROM pitch_logs ORDER BY id")]
        voice = [dict(r) for r in conn.execute("SELECT source, ms FROM voice_logs")]

    # gender detection: accuracy now, and the threshold that would have been best
    correct = sum(1 for r in pitch if r["guess"] == r["final"])
    best = {"threshold": 165, "accuracy": None}
    if pitch:
        scores = []
        for th in range(100, 251):
            right = sum(1 for r in pitch if ("f" if r["hz"] > th else "m") == r["final"])
            scores.append((right, -abs(th - 165), th))
        right, _, th = max(scores)
        best = {"threshold": th, "accuracy": round(100 * right / len(pitch), 1)}

    # understanding: keywords vs AI vs not understood, and speed
    sources = {}
    for r in voice:
        s = sources.setdefault(r["source"], {"count": 0, "total_ms": 0})
        s["count"] += 1
        s["total_ms"] += r["ms"]
    for s in sources.values():
        s["avg_ms"] = round(s.pop("total_ms") / s["count"])

    return {
        "pitch": pitch,
        "gender": {
            "tests": len(pitch),
            "correct": correct,
            "accuracy": round(100 * correct / len(pitch), 1) if pitch else None,
            "men": sum(1 for r in pitch if r["final"] == "m"),
            "women": sum(1 for r in pitch if r["final"] == "f"),
            "best": best,
        },
        "understanding": {"sentences": len(voice), "by_source": sources},
    }


# ---------- Teach Hala: link words she missed to menu items ----------
def learned_words():
    """{word: item_id} for every word taught on the Teach Hala page."""
    with get_connection() as conn:
        return {r["word"]: r["item_id"] for r in conn.execute("SELECT word, item_id FROM learned_words")}


@app.get("/teach/data")
def teach_data():
    learned = learned_words()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT heard, MAX(created_at) AS last, COUNT(*) AS times FROM voice_logs "
            "WHERE source = 'none' GROUP BY heard ORDER BY last DESC LIMIT 100"
        ).fetchall()
        taught = [dict(r) for r in conn.execute("SELECT * FROM learned_words ORDER BY id DESC")]
    missed = []
    for r in rows:
        now = match_order(r["heard"], MENU, learned)["items"]   # does Hala understand it now?
        missed.append({"heard": r["heard"], "times": r["times"], "words": normalize(r["heard"]).split(),
                       "now_understood": bool(now)})
    return {"menu": MENU, "missed": missed, "learned": taught,
            "fixed": sum(1 for m in missed if m["now_understood"])}


@app.post("/teach")
def teach(body: TeachWord):
    if find_item(body.item_id) is None:
        raise HTTPException(status_code=400, detail="Item not on the menu")
    word = normalize(body.word).strip()
    if " " in word or len(word) < 2:
        raise HTTPException(status_code=400, detail="Teach one word at a time")
    with get_connection() as conn:
        conn.execute("INSERT INTO learned_words (word, item_id) VALUES (?, ?) "
                     "ON CONFLICT(word) DO UPDATE SET item_id = excluded.item_id", (word, body.item_id))
    brain.retrain_async(learned_words())          # the model learns the new word too
    return {"word": word, "item_id": body.item_id, "retraining": True}


@app.get("/ai/status")
def ai_status():
    report = json.load(open("models/report.json", encoding="utf-8"))
    with get_connection() as conn:
        pitch = [dict(r) for r in conn.execute("SELECT hz, final FROM pitch_logs")]
        sources = {r["source"]: r["n"] for r in conn.execute("SELECT source, COUNT(*) AS n FROM voice_logs GROUP BY source")}
    return {"report": report, "live": brain.status(), "gender": brain.gender_model(pitch),
            "understood_by": sources, "taught_words": len(learned_words())}


@app.post("/ai/try")
def ai_try(body: VoiceText):
    start = time.perf_counter()
    result = match_order(body.text, MENU, learned_words(), tagger=brain.tagger)
    intent, conf = brain.intent(normalize(body.text))
    names = {m["id"]: m["name_en"] for m in MENU}
    return {"items": [{"name": names[i["item_id"]], "qty": i["qty"]} for i in result["items"]],
            "model_words": result["model_words"], "intent": intent, "confidence": conf,
            "ms": round((time.perf_counter() - start) * 1000, 2)}


@app.post("/ai/retrain")
def ai_retrain():
    return brain.retrain_now(learned_words())


@app.get("/ai/threshold")
def ai_threshold():
    with get_connection() as conn:
        pitch = [dict(r) for r in conn.execute("SELECT hz, final FROM pitch_logs")]
    g = brain.gender_model(pitch)
    return {"threshold_hz": g["threshold_hz"], "learned": g["trained"]}


@app.delete("/teach/{word_id}")
def forget(word_id: int):
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM learned_words WHERE id = ?", (word_id,))
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Word not found")
    brain.retrain_async(learned_words())
    return {"deleted": word_id}
