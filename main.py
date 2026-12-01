from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from database import create_tables, get_connection
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from ai import understand_order
from matcher import match_order
app = FastAPI()
create_tables()

MENU = [
    {"id": 1, "name_ar": "همبرقه دياي", "name_en": "Chicken Burger", "price": 1.600, "category": "Burgers"},
    {"id": 2, "name_ar": "شاورما دياي", "name_en": "Chicken Shawarma", "price": 0.700, "category": "Sandwiches"},
    {"id": 3, "name_ar": "جبس", "name_en": "French Fries", "price": 0.500, "category": "Sides"},
    {"id": 4, "name_ar": "بيبسي", "name_en": "Pepsi", "price": 0.300, "category": "Drinks"},
]

STATUSES = ["received", "preparing", "out_for_delivery", "delivered", "cancelled"]


# ---------- Data shapes (what the API accepts) ----------
class VoiceText(BaseModel):
    text: str = Field(min_length=1, max_length=500)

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


# ---------- Helpers ----------

def find_item(item_id: int):
    """Return the menu item with this id, or None if it doesn't exist."""
    for item in MENU:
        if item["id"] == item_id:
            return item
    return None


def load_order(order_id: int):
    """Read one order + its items from the database. Returns None if not found."""
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            return None
        items = conn.execute(
            "SELECT item_id, name_ar, name_en, qty, price FROM order_items WHERE order_id = ?",
            (order_id,),
        ).fetchall()
    order = dict(row)
    order["items"] = [dict(i) for i in items]
    return order


# ---------- Menu ----------

@app.get("/")
def home():
    return FileResponse("static/index.html")


@app.get("/menu")
def get_menu():
    return MENU


@app.get("/menu/{item_id}")
def get_item(item_id: int):
    item = find_item(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


# ---------- Orders ----------

@app.post("/orders")
def place_order(order: NewOrder):
    total = 0
    lines = []
    for line in order.items:
        menu_item = find_item(line.item_id)
        if menu_item is None:
            raise HTTPException(status_code=400, detail=f"Item {line.item_id} is not on the menu")
        total += menu_item["price"] * line.qty          # price from MENU, never from the customer
        lines.append((menu_item["id"], menu_item["name_ar"], menu_item["name_en"],
                      line.qty, menu_item["price"]))

    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO orders (customer_name, phone, address, total) VALUES (?, ?, ?, ?)",
            (order.customer_name, order.phone, order.address, round(total, 3)),
        )
        order_id = cur.lastrowid                         # id the database just created
        for l in lines:
            conn.execute(
                "INSERT INTO order_items (order_id, item_id, name_ar, name_en, qty, price) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (order_id, *l),
            )
    return load_order(order_id)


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
    if cur.rowcount == 0:                                # nothing changed, so no such order
        raise HTTPException(status_code=404, detail="Order not found")
    return load_order(order_id)
@app.get("/orders")
def list_orders():
    """All orders, newest first. Used by the restaurant dashboard."""
    with get_connection() as conn:
        rows = conn.execute("SELECT id FROM orders ORDER BY id DESC LIMIT 50").fetchall()
    return [load_order(row["id"]) for row in rows]


@app.get("/dashboard")
def dashboard_page():
    return FileResponse("static/dashboard.html")
@app.post("/voice/understand")
def voice_understand(body: VoiceText):
    # 1) Fast path: simple keyword matching (instant, no internet needed)
    result = match_order(body.text, MENU)
    source = "keywords"

    # 2) Only if keywords found nothing, ask the AI (slower, but smarter)
    if not result["items"]:
        try:
            result = understand_order(body.text, MENU)
            source = "ai"
        except Exception as e:
            print("AI unavailable:", e)

    # Never trust the answer blindly: keep only real menu items with sensible quantities
    items = []
    for line in result.get("items", []):
        item = find_item(int(line.get("item_id", 0)))
        qty = int(line.get("qty", 1))
        if item is not None and 1 <= qty <= 20:
            items.append({"item_id": item["id"], "qty": qty})

    return {"heard": body.text, "items": items, "reply": result.get("reply", ""), "source": source}

    # Never trust the AI blindly: keep only real menu items with sensible quantities
    items = []
    for line in result.get("items", []):
        item = find_item(int(line.get("item_id", 0)))
        qty = int(line.get("qty", 1))
        if item is not None and 1 <= qty <= 20:
            items.append({"item_id": item["id"], "qty": qty})

    return {"heard": body.text, "items": items, "reply": result.get("reply", "")}