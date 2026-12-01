"""Simple word matching: understands orders WITHOUT AI.
Used as a backup when the AI is slow or unavailable."""
import re

# Words people (or the speech recognizer) use for each menu item
# Word STEMS for each item: a stem matches any ending (ه / ا / ات) and "ال" in front
KEYWORDS = {
    1: ["همبرق", "همبرغ", "هامبرغ", "برجر", "برقر", "برغر", "burger", "همبرقه", "همبركاء", "همبر"],               # Chicken Burger
    2: ["شاورم", "شوارم", "شورم", "شاورمه", "shawarm", "shawerm"],                   # Chicken Shawarma
    3: ["جبس", "جييس", "جيبس", "شيبس", "بطاط", "فرايز", "فرايس", "chips", "fries"],    # French Fries
    4: ["بيبس", "ببسي", "بيبسي", "pepsi", "bebsi", "beeps", "peps"],                 # Pepsi
}

NUMBERS = {"واحد": 1, "one": 1, "ثنين": 2, "اثنين": 2, "two": 2,
           "ثلاث": 3, "ثلاثه": 3, "three": 3}


def normalize(text: str) -> str:
    text = text.lower()
    text = re.sub("[أإآ]", "ا", text)        # all alef forms → ا
    text = text.replace("ة", "ه")
    text = re.sub(r"[^\w\s]", " ", text)     # remove punctuation
    return text


def match_order(text: str, menu: list) -> dict:
    words = normalize(text).split()
    qty = {}            # item_id → quantity
    pending = 1         # a number said before an item, e.g. "ثنين شاورما"

    for word in words:
        if word.startswith("و") and word[1:] in NUMBERS:   # "وواحد" → "واحد"
            word = word[1:]
        if word in NUMBERS:
            pending = NUMBERS[word]
            continue
        for item_id, keys in KEYWORDS.items():
            if any(k in word for k in keys):
                qty[item_id] = qty.get(item_id, 0) + pending
                pending = 1
                break

    items = [{"item_id": i, "qty": q} for i, q in qty.items()]
    names = [m["name_ar"] for m in menu if m["id"] in qty]
    reply = ("تم! ضفت لك " + " و ".join(names) + " 👌") if names else "ما فهمت عليك، عيد مرة ثانية؟"
    return {"items": items, "reply": reply}