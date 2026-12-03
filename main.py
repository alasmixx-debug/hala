import time
import json
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from database import create_tables, get_connection
from ai import understand_order, make_speech, warm_up
from matcher import match_order

app = FastAPI()
create_tables()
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
    result = match_order(body.text, MENU)          # 1st: fast keywords
    source = "keywords"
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
    return {"heard": body.text, "items": items, "reply": result.get("reply", ""), "source": source}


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