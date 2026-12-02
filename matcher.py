import re

# Words (or the start of words) that point to each menu item.
# Spelling is "normalized" first: أ/إ/آ → ا, ة → ه, ى → ي
KEYWORDS = {
    1: ["همبرق", "همبرغ", "هامبرغ", "هبرق", "برجر", "برقر", "برغر", "burger"],
    2: ["شاورم", "شوارم", "شورم", "shawarm", "shawerm"],
    3: ["جبس", "جييس", "جيبس", "شيبس", "بطاط", "فرايز", "فرايس", "chips", "fries"],
    4: ["بيبس", "ببسي", "pepsi", "bebsi", "beeps", "peps"],
    5: ["جبن", "تشيز", "cheese"],
    6: ["كاتشب", "كتشب", "كاتشاب", "كتشاب", "ketchup", "catchup", "ketchap"],
}

NUMBERS = {
    "واحد": 1, "وحده": 1, "one": 1,
    "ثنين": 2, "اثنين": 2, "two": 2,
    "ثلاث": 3, "ثلاثه": 3, "three": 3,
    "اربع": 4, "اربعه": 4, "four": 4,
    "خمس": 5, "خمسه": 5, "five": 5,
}


def normalize(text):
    text = text.lower()
    text = re.sub("[أإآ]", "ا", text)
    text = text.replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"[^\w\s]", " ", text)      # remove punctuation


def match_order(text, menu):
    found = {}          # item_id → qty
    pending = 1         # the last number heard ("ثنين" → 2)
    for word in normalize(text).split():
        if word.startswith("و") and word[1:] in NUMBERS:    # "وواحد" → "واحد"
            word = word[1:]
        if word in NUMBERS:
            pending = NUMBERS[word]
            continue
        if word.isdigit():                                   # "2" or "٢"
            pending = min(int(word), 20)
            continue
        hit = False
        for item_id, keys in KEYWORDS.items():
            if any(k in word for k in keys):                 # "cheeseburger" → burger + cheese
                found[item_id] = found.get(item_id, 0) + pending
                hit = True
        if hit:
            pending = 1

    items = [{"item_id": i, "qty": q} for i, q in found.items()]
    names = [m["name_ar"] for i in found for m in menu if m["id"] == i]
    if items:
        reply = "تم! ضفت لك " + " و ".join(names) + " 👌"
    else:
        reply = "ما فهمت عليك، عيد مرة ثانية؟"
    return {"items": items, "reply": reply}