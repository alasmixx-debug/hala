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


def match_order(text, menu, learned=None, tagger=None, use_keywords=True):
    """learned = {word: item_id} taught on the Teach Hala page (whole words only).
    tagger(word) = item_id or None, the trained model, asked only for words the keywords miss."""
    learned = learned or {}
    model_words = []
    found = {}          # item_id → qty
    pending = 1         # the last number heard ("ثنين" → 2)
    last = None         # item named by the previous word ("تشكن برقر" is ONE burger, not two)
    after = None        # "شاورما دياي ثنين": a number said after its item
    for word in normalize(text).split():
        if word.startswith("و") and (word[1:] in NUMBERS or word[1:].isdigit()):   # "وواحد" / "و2"
            word = word[1:]
        if word in NUMBERS or word.isdigit():
            pending = NUMBERS[word] if word in NUMBERS else min(int(word), 20)
            after = (last, pending) if last else None
            last = None
            continue
        taught = learned.get(word) or (word.startswith("و") and learned.get(word[1:]))
        if taught:                                           # a word taught on the Teach page
            hits = {taught}
        elif use_keywords:
            hits = {item_id for item_id, keys in KEYWORDS.items() if any(k in word for k in keys)}
        else:
            hits = set()
        if not hits and tagger and len(word) >= 3 and word not in ("دياي", "chicken"):
            guess = tagger(word)
            if guess:
                hits = {guess}
                model_words.append(word)
        if word.startswith("و") and len(word) > 1:
            last = None                                      # "و..." starts a new item
        hits = {int(h) for h in hits}
        if hits and pending == 1 and len(word) > 5 and word.endswith("ين") and not word.endswith("يين"):
            pending = 2                                      # "همبرقرين" = two burgers
        if hits:
            after = None
        new = hits - {last}
        for item_id in new:                                  # "cheeseburger" → burger + cheese
            found[item_id] = found.get(item_id, 0) + pending
        if hits:
            pending = 1
            last = next(iter(hits)) if len(hits) == 1 else None
        else:
            last = last if word in ("دياي", "chicken") else None

    if after and after[0] in found:                          # nothing came after the number
        found[after[0]] += after[1] - 1
    items = [{"item_id": i, "qty": q} for i, q in found.items()]
    names = [m["name_ar"] for i in found for m in menu if m["id"] == i]
    if items:
        reply = "تم! ضفت لك " + " و ".join(names) + " 👌"
    else:
        reply = "ما فهمت عليك، عيد مرة ثانية؟"
    return {"items": items, "reply": reply, "model_words": model_words}
