import csv
import os
import random

from matcher import normalize

ITEM_FORMS = {
    1: ["همبرقه", "همبرقر", "همبرغر", "هامبرغر", "هامبرقر", "همبرجر", "برجر", "برقر", "برغر", "همبرقات", "برقرات",
        "burger", "burgers", "hamburger", "berger", "burgr"],
    2: ["شاورما", "شاورمه", "شورما", "شوارما", "شاورمات", "شاورماي", "شورمه",
        "shawarma", "shawerma", "shawarmas", "shwarma", "shawurma"],
    3: ["جبس", "جيبس", "شيبس", "بطاطس", "بطاطا", "فرايز", "فرايس", "جبسات", "بطاطه",
        "chips", "fries", "frys", "chip", "potatoes"],
    4: ["بيبسي", "ببسي", "بيبسيات", "بيبس", "پيبسي", "pepsi", "pepsis", "bebsi", "pebsi"],
    5: ["جبن", "جبنه", "تشيز", "تشيس", "الجبن", "cheese", "chees", "cheez"],
    6: ["كاتشب", "كتشب", "كاتشاب", "كتشاب", "كاتشبات", "ketchup", "catchup", "ketchap", "kechup"],
}

NONE_WORDS = [
    "ابي", "ابغي", "ابغى", "بغيت", "عطني", "عطنا", "ممكن", "لو", "سمحت", "ودي", "يبالي", "جيب", "خذ", "طلب", "طلبي",
    "هلا", "مرحبا", "السلام", "عليكم", "شلونك", "شخبارك", "صباح", "الخير", "مسا", "الله", "يعافيك", "يعطيك", "العافيه",
    "دياي", "زياده", "زيادة", "اضافي", "حار", "بارد", "كبير", "صغير", "وياه", "وياها", "معاه", "بعد", "كمان", "بس", "خلاص",
    "كذا", "يكفي", "لا", "اي", "ايوه", "اوكي", "تمام", "زين", "شكرا", "مشكور", "حبيبي", "الشيخ", "اخوي", "اختي", "يا",
    "من", "فضلك", "على", "مع", "بدون", "شيل", "الغي", "بكم", "كم", "سعر", "المنيو", "شعندكم", "عندكم", "واجد", "حق", "حقي",
    "الحين", "بسرعه", "توصيل", "البيت", "اليوم", "عشا", "غدا", "ريوق", "واحد", "وحده", "ثنين", "ثلاث", "اربع", "خمس",
    "i", "want", "would", "like", "please", "can", "get", "give", "me", "a", "an", "the", "and", "with", "extra", "some",
    "hi", "hello", "hey", "thanks", "thank", "you", "yes", "no", "that", "all", "done", "nothing", "else", "chicken",
    "spicy", "large", "small", "big", "one", "two", "three", "four", "five", "also", "too", "for", "my", "order", "menu",
    "how", "much", "price", "remove", "without", "cancel", "okay", "sure", "yeah", "great", "good", "morning", "evening",
    "طيب", "skip", "pass", "leave", "need", "fine", "really", "not", "it", "this", "time", "don't", "is", "are", "what",
    "show", "see", "options", "available", "food", "sell", "cost", "does", "of", "afternoon", "up", "nice", "meet",
    "يحتاج", "داعي", "عادي", "خله", "ودي", "ماشي", "ثبته", "اكد", "حطه", "زيده", "شحالك", "مرحبتين", "اهلين", "يسلمك",
    "جبت", "جبنا", "جيبس_لا", "شاي", "قهوه", "ماي", "عصير", "سلطه", "رز", "خبز", "سمك", "لحم", "بيتزا", "كيك",
]
NONE_WORDS = [w for w in NONE_WORDS if "_" not in w]

CONFUSIONS = [
    ("ق", "غ"), ("ق", "ك"), ("ق", "ج"), ("غ", "ق"), ("ك", "ق"), ("ج", "ق"), ("ه", "ة"), ("ي", "ى"), ("ا", "ى"),
    ("ب", "پ"), ("ش", "تش"), ("تش", "ش"), ("س", "ص"), ("ص", "س"), ("ت", "ط"), ("ز", "س"), ("ر", "ل"),
    ("و", "ؤ"), ("ا", ""), ("ي", ""), ("و", ""), ("ه", ""),
    ("u", "o"), ("e", "a"), ("a", "e"), ("i", "e"), ("p", "b"), ("b", "p"), ("ch", "sh"), ("s", "z"), ("k", "c"),
]


def noisy(word, rng, edits=1):
    w = word
    for _ in range(edits):
        r = rng.random()
        options = [(a, b) for a, b in CONFUSIONS if a in w]
        if r < 0.55 and options:
            a, b = rng.choice(options)
            spots = [i for i in range(len(w)) if w.startswith(a, i)]
            i = rng.choice(spots)
            w = w[:i] + b + w[i + len(a):]
        elif r < 0.7 and len(w) > 3:
            i = rng.randrange(len(w))
            w = w[:i] + w[i + 1:]
        elif r < 0.85:
            i = rng.randrange(len(w))
            w = w[:i] + w[i] + w[i:]
        elif len(w) > 3:
            i = rng.randrange(len(w) - 1)
            w = w[:i] + w[i + 1] + w[i] + w[i + 2:]
    return w


def prefixed(word, rng):
    if any("؀" <= c <= "ۿ" for c in word):
        r = rng.random()
        if r < 0.15:
            return "و" + word
        if r < 0.25:
            return "ال" + word
        if r < 0.3:
            return "وال" + word
    return word


def item_spellings(seed):
    rng = random.Random(seed)
    out = {}
    for item, forms in ITEM_FORMS.items():
        seen = set()
        for f in forms:
            seen.add(normalize(f).strip())
            for _ in range(14):
                seen.add(normalize(prefixed(noisy(f, rng, rng.choice([1, 1, 2])), rng)).strip())
        out[item] = sorted(s for s in seen if len(s) >= 3)
    return out


def none_spellings(seed):
    rng = random.Random(seed)
    seen = set()
    for w in NONE_WORDS:
        seen.add(normalize(w).strip())
        for _ in range(3):
            if len(w) >= 3:
                seen.add(normalize(noisy(w, rng)).strip())
    return sorted(s for s in seen if s)


def split_words(seed=7):
    rng = random.Random(seed)
    items = item_spellings(seed)
    train, test = {}, {}
    for item, words in items.items():
        canon = {normalize(f).strip() for f in ITEM_FORMS[item]}
        rest = [w for w in words if w not in canon]
        rng.shuffle(rest)
        cut = int(len(rest) * 0.3)
        test[item] = rest[:cut]
        train[item] = sorted(canon | set(rest[cut:]))
    for item in items:
        owned = {w for other in items if other != item for w in train[other]}
        train[item] = [w for w in train[item] if w not in owned]
        test[item] = [w for w in test[item] if w not in owned and w not in set(train[item])]
    nones = none_spellings(seed)
    item_words = {w for ws in list(train.values()) + list(test.values()) for w in ws}
    nones = [w for w in nones if w not in item_words]
    rng.shuffle(nones)
    cut = int(len(nones) * 0.2)
    return train, test, nones[cut:], nones[:cut]


AR_NUM = {1: ["واحد", "وحده", ""], 2: ["ثنين", "اثنين", "2"], 3: ["ثلاث", "ثلاثه", "3"], 4: ["اربع", "4"], 5: ["خمس", "5"]}
EN_NUM = {1: ["one", "a", ""], 2: ["two", "2"], 3: ["three", "3"], 4: ["four", "4"], 5: ["five", "5"]}
AR_OPEN = ["ابي", "ابغى", "بغيت", "عطني", "ممكن", "لو سمحت ابي", "هلا ابي", "مرحبا عطني", "يبالي", "ودي", ""]
AR_END = ["", "", "لو سمحت", "الله يعافيك", "من فضلك", "بس", "يا الشيخ", "حبيبي"]
EN_OPEN = ["i want", "can i get", "give me", "i would like", "hi i want", "please get me", ""]
EN_END = ["", "", "please", "thanks", "thank you"]


def sentence(rng, words_for, lang):
    n = rng.choice([1, 1, 1, 2, 2, 3])
    chosen = rng.sample(list(ITEM_FORMS), n)
    parts, label = [], {}
    for k, item in enumerate(chosen):
        qty = rng.choice([1, 1, 1, 2, 2, 3, 4, 5])
        word = rng.choice(words_for[item])
        num = rng.choice((AR_NUM if lang == "ar" else EN_NUM)[qty])
        chunk = " ".join(x for x in [num, word] if x)
        if lang == "ar" and item in (1, 2) and rng.random() < 0.4:
            chunk += " دياي"
        if lang == "en" and item in (1, 2) and rng.random() < 0.3:
            chunk = " ".join(x for x in [num, "chicken", word] if x)
        if k > 0:
            chunk = ("و " if lang == "ar" and rng.random() < 0.5 else "و" if lang == "ar" else "and ") + chunk
        parts.append(chunk)
        label[item] = label.get(item, 0) + qty
    opener = rng.choice(AR_OPEN if lang == "ar" else EN_OPEN)
    end = rng.choice(AR_END if lang == "ar" else EN_END)
    text = " ".join(x for x in [opener, " ".join(parts), end] if x)
    return text, label


INTENTS = {
    "order": None,
    "finish": ["بس", "خلاص", "لا بس", "خلاص كذا", "كذا يكفي", "بس كذا", "لا خلاص", "هذا كله", "ما ابي شي ثاني", "يكفي",
               "خلصت", "تمام كذا", "كذا زين", "بس هذا", "ما في شي ثاني", "لا شي ثاني", "هذا بس", "خلاص يكفي", "كذا تمام",
               "لا بس كذا", "خلاص الطلب", "ما بغيت شي ثاني", "هذا اللي ابيه", "بس خلاص",
               "that's all", "that is all", "nothing else", "no that's it", "i'm done", "done", "that's everything",
               "no more", "that will be all", "nothing more", "that's it", "all good", "just that", "that's enough",
               "finished", "no that's all", "we're done", "that'll do"],
    "yes": ["اي", "ايوه", "اوكي", "تمام", "اكيد", "زين", "صح", "يب", "اي اكد", "اكد الطلب", "اي ثبت", "ايوه زين", "طيب",
            "اي اكيد", "اي ابي", "اي ليش لا", "اكيد اي", "تمام اكد", "ثبته", "اي صح", "اي حطه", "اي زيده", "ماشي", "اوكي ثبت",
            "yes", "yeah", "yes please", "sure", "ok", "okay", "confirm", "correct", "yep", "of course", "sounds good",
            "yes add it", "why not", "go ahead", "absolutely", "confirm it", "yes that's right", "alright", "sure thing",
            "please do"],
    "no": ["لا", "لا شكرا", "لا ما ابي", "ما ابي", "لا مشكور", "مو لازم", "لا الله يعافيك", "ما يحتاج", "لا خله",
           "لا ما يحتاج", "لا ماله داعي", "لا عادي", "لا ما بغيت", "لا تحطه", "لا ما ودي", "ما بغيته", "ماله داعي",
           "لا مشكوره", "no", "no thanks", "no thank you", "nope", "not really", "i don't want it", "no need", "skip it",
           "not this time", "i'll pass", "no it's fine", "don't add it", "nah", "no i'm good", "leave it"],
    "remove": ["شيل X", "الغي X", "بدون X", "بلاش X", "شيله", "شيل واحد X", "الغي الطلب", "نقص X", "احذف X", "شيل لي X",
               "طلع X", "لا تحط X", "ما ابي X شيله", "الغي واحد", "remove the X", "cancel the X", "without X",
               "take off the X", "remove one X", "delete the X", "no X please", "drop the X", "take out the X",
               "cancel my order"],
    "price": ["بكم X", "كم سعر X", "بكم", "كم السعر", "شكثر سعر X", "السعر كم", "كم يكلف X", "X بكم", "شقد سعر X",
              "كم حقه", "بكم الحبه", "سعر X كم", "how much is the X", "what's the price of X", "how much",
              "price of X", "how much does X cost", "what does X cost", "how much for X", "what's the cost",
              "how much are the X"],
    "menu": ["شعندكم", "شنو عندكم", "المنيو", "وريني المنيو", "شنو في", "ايش عندكم اليوم", "شنو تبيعون", "شنو الموجود",
             "شنو الاكل اللي عندكم", "عطني المنيو", "شنو الخيارات", "شتقدمون", "what do you have", "show me the menu",
             "menu please", "what's on the menu", "what can i order", "what do you sell", "what are the options",
             "can i see the menu", "what's available", "what food do you have"],
    "greet": ["هلا", "مرحبا", "السلام عليكم", "شلونك", "هلا والله", "صباح الخير", "مسا الخير", "شخبارك",
              "يعطيك العافيه", "هلا بك", "شحالك", "كيف الحال", "الله يسلمك", "مرحبتين", "اهلين", "hi", "hello",
              "hey there", "good morning", "how are you", "good evening", "hey", "hi there", "how's it going",
              "good afternoon", "what's up", "nice to meet you"],
}
PRE = ["", "", "", "طيب ", "اوكي ", "والله ", "يا الشيخ ", "well ", "um ", "so "]
POST = ["", "", "", " لو سمحت", " الله يعافيك", " حبيبي", " please", " thanks"]


def intent_split(seed=5):
    rng = random.Random(seed)
    train, test = {}, {}
    for intent, examples in INTENTS.items():
        if examples is None:
            train[intent] = test[intent] = None
            continue
        ex = examples[:]
        rng.shuffle(ex)
        cut = max(3, int(len(ex) * 0.3))
        test[intent], train[intent] = ex[:cut], ex[cut:]
    return train, test


def intent_rows(rng, words_for, count, noise, phrases):
    rows = []
    per = count // len(phrases)
    for intent, examples in phrases.items():
        for _ in range(per):
            if intent == "order":
                text, _ = sentence(rng, words_for, rng.choice(["ar", "ar", "en"]))
            else:
                text = rng.choice(examples)
                if "X" in text:
                    text = text.replace("X", rng.choice(words_for[rng.choice(list(ITEM_FORMS))]))
                text = rng.choice(PRE) + text + rng.choice(POST)
            if noise and rng.random() < 0.5:
                ws = text.split()
                i = rng.randrange(len(ws))
                if len(ws[i]) >= 3:
                    ws[i] = noisy(ws[i], rng)
                text = " ".join(ws)
            rows.append((normalize(text).strip(), intent))
    return rows


def build(out_dir="dataset"):
    os.makedirs(out_dir, exist_ok=True)
    train, test, none_train, none_test = split_words()
    with open(f"{out_dir}/item_words.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["word", "item_id", "split"])
        for split, groups, nones in (("train", train, none_train), ("test", test, none_test)):
            for item, words in groups.items():
                for word in words:
                    w.writerow([word, item, split])
            for word in nones:
                w.writerow([word, 0, split])
    canon = {i: [normalize(f).strip() for f in forms] for i, forms in ITEM_FORMS.items()}
    rng = random.Random(13)
    with open(f"{out_dir}/order_sentences_clean_test.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["text", "items", "lang"])
        for i in range(300):
            lang = "en" if i % 3 == 2 else "ar"
            text, label = sentence(rng, canon, lang)
            w.writerow([text, ";".join(f"{k}x{v}" for k, v in sorted(label.items())), lang])
    for name, groups, seed, n in (("train", train, 11, 2400), ("test", test, 12, 600)):
        rng = random.Random(seed)
        with open(f"{out_dir}/order_sentences_{name}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["text", "items", "lang"])
            for i in range(n):
                lang = "en" if i % 3 == 2 else "ar"
                text, label = sentence(rng, groups, lang)
                w.writerow([text, ";".join(f"{k}x{v}" for k, v in sorted(label.items())), lang])
        rng = random.Random(seed + 100)
        phrases = intent_split()[0 if name == "train" else 1]
        with open(f"{out_dir}/intents_{name}.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["text", "intent"])
            for row in intent_rows(rng, groups, 2400 if name == "train" else 800, name == "test", phrases):
                w.writerow(row)


if __name__ == "__main__":
    build()
    print("dataset ready")
