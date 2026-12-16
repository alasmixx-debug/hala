import csv
import json
import os
import time

import joblib
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import CountVectorizer, TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import make_pipeline
from sklearn.svm import LinearSVC

from matcher import KEYWORDS, match_order, normalize

DATA = "dataset"
MODELS = "models"
THRESHOLD = 0.55
ITEM_NAMES = {0: "none", 1: "burger", 2: "shawarma", 3: "chips", 4: "pepsi", 5: "cheese", 6: "ketchup"}
INTENT_ORDER = ["order", "finish", "yes", "no", "remove", "price", "menu", "greet"]


def rows(name):
    with open(f"{DATA}/{name}.csv", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def char_pipeline(kind, ngrams=(1, 4)):
    if kind == "Naive Bayes":
        return make_pipeline(CountVectorizer(analyzer="char_wb", ngram_range=ngrams), MultinomialNB(alpha=0.3))
    if kind == "Logistic Regression":
        return make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=ngrams, sublinear_tf=True),
                             LogisticRegression(C=20, max_iter=3000, class_weight="balanced"))
    return make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=ngrams, sublinear_tf=True),
                         CalibratedClassifierCV(LinearSVC(C=1.0, class_weight="balanced"), cv=3))


def keyword_word(word):
    hits = [i for i, keys in KEYWORDS.items() if any(k in word for k in keys)]
    return hits[0] if len(hits) == 1 else 0


def item_training_data(extra=None):
    import random
    from dataset_builder import noisy
    data = [(r["word"], int(r["item_id"])) for r in rows("item_words") if r["split"] == "train"]
    rng = random.Random(3)
    for word, item in (extra or {}).items():
        data += [(word, item)] * 4
        data += [(noisy(word, rng), item) for _ in range(12)]
    return data


def train_item_model(extra=None):
    data = item_training_data(extra)
    model = char_pipeline("Logistic Regression")
    model.fit([w for w, _ in data], [y for _, y in data])
    return model


def train_intent_model(extra_rows=None):
    data = [(r["text"], r["intent"]) for r in rows("intents_train")] + list(extra_rows or [])
    model = char_pipeline("Logistic Regression", (2, 5))
    model.fit([t for t, _ in data], [y for _, y in data])
    return model


def make_tagger(model, threshold=THRESHOLD):
    classes = list(model.classes_)

    def tag(word):
        p = model.predict_proba([word])[0]
        best = int(np.argmax(p))
        return classes[best] if classes[best] != 0 and p[best] >= threshold else None
    return tag


def parse_items(s):
    out = {}
    for part in filter(None, s.split(";")):
        k, v = part.split("x")
        out[int(k)] = int(v)
    return out


def sentence_scores(sentences, tagger, mode):
    exact, tp, fp, fn = 0, 0, 0, 0
    for text, gold in sentences:
        r = match_order(text, [], tagger=tagger if mode != "keywords" else None, use_keywords=mode != "model")
        got = {x["item_id"]: x["qty"] for x in r["items"]}
        exact += got == gold
        for k in set(gold) | set(got):
            if k in gold and k in got:
                tp += 1
            elif k in got:
                fp += 1
            else:
                fn += 1
    p = tp / (tp + fp) if tp + fp else 0
    r = tp / (tp + fn) if tp + fn else 0
    return {"exact_match": exact / len(sentences), "item_precision": p, "item_recall": r,
            "item_f1": 2 * p * r / (p + r) if p + r else 0}


def rule_intent(text):
    words = set(normalize(text).split())
    joined = " " + normalize(text) + " "
    if words & {"شيل", "شيلي", "الغي", "الغ", "بدون", "بلاش", "remove", "cancel", "without"}:
        return "remove"
    if words & {"كم", "بكم", "سعر", "السعر", "price", "much", "cost", "costs"}:
        return "price"
    if words & {"منيو", "المنيو", "menu", "عندكم", "شعندكم"}:
        return "menu"
    if words & {"بس", "خلاص", "كذا", "يكفي", "done", "nothing", "that's"} or " that s " in joined:
        return "finish"
    if words & {"اي", "ايوه", "اكيد", "تمام", "اوكي", "yes", "yeah", "sure", "ok", "okay", "yep"}:
        return "yes"
    if words & {"لا", "no", "nope"}:
        return "no"
    if words & {"هلا", "مرحبا", "السلام", "شلونك", "hi", "hello", "hey", "thanks", "شخبارك"}:
        return "greet"
    return "order"


def evaluate_and_save():
    os.makedirs(MODELS, exist_ok=True)
    report = {"threshold": THRESHOLD}
    words = rows("item_words")
    train = [(r["word"], int(r["item_id"])) for r in words if r["split"] == "train"]
    test = [(r["word"], int(r["item_id"])) for r in words if r["split"] == "test"]
    Xtr, ytr = [w for w, _ in train], [y for _, y in train]
    Xte, yte = [w for w, _ in test], [y for _, y in test]
    report["item_data"] = {"train_words": len(train), "test_words": len(test)}

    comparison = {}
    kw = [keyword_word(w) for w in Xte]
    comparison["Keywords (rules)"] = {"accuracy": accuracy_score(yte, kw), "macro_f1": f1_score(yte, kw, average="macro")}
    best = None
    for kind in ("Naive Bayes", "Logistic Regression", "Linear SVM"):
        t0 = time.time()
        m = char_pipeline(kind)
        m.fit(Xtr, ytr)
        fit_s = time.time() - t0
        pred = m.predict(Xte)
        comparison[kind] = {"accuracy": accuracy_score(yte, pred), "macro_f1": f1_score(yte, pred, average="macro"),
                            "train_seconds": round(fit_s, 3)}
        if kind == "Logistic Regression":
            best = m
    report["item_word_models"] = comparison

    pred = best.predict(Xte)
    labels = list(range(7))
    report["item_confusion"] = {"labels": [ITEM_NAMES[i] for i in labels],
                                "matrix": confusion_matrix(yte, pred, labels=labels).tolist()}
    p, r, f, s = precision_recall_fscore_support(yte, pred, labels=labels, zero_division=0)
    report["item_per_class"] = {ITEM_NAMES[i]: {"precision": p[k], "recall": r[k], "f1": f[k], "support": int(s[k])}
                                for k, i in enumerate(labels)}

    tagger = make_tagger(best)
    t0 = time.time()
    for w in Xte:
        tagger(w)
    report["model_ms_per_word"] = round((time.time() - t0) * 1000 / len(Xte), 3)

    report["sentence_methods"] = {}
    for key, name in (("unseen_spellings", "order_sentences_test"), ("clean_spellings", "order_sentences_clean_test"),
                      ("realistic", "realistic_test")):
        sents = [(normalize(r["text"]), parse_items(r["items"])) for r in rows(name)]
        report["sentence_methods"][key] = {
            "size": len(sents),
            "Keywords only": sentence_scores(sents, tagger, "keywords"),
            "Model only": sentence_scores(sents, tagger, "model"),
            "Keywords + model (Hala)": sentence_scores(sents, tagger, "hybrid"),
        }
    non_order = [r["text"] for r in rows("intents_test") if r["intent"] in ("finish", "yes", "no", "menu", "greet")]
    report["non_order_test_size"] = len(non_order)
    fp_rate = {}
    for mode, label in (("keywords", "Keywords only"), ("model", "Model only"), ("hybrid", "Keywords + model (Hala)")):
        bad = sum(1 for t in non_order if match_order(t, [], tagger=tagger if mode != "keywords" else None,
                                                     use_keywords=mode != "model")["items"])
        fp_rate[label] = bad / len(non_order)
    report["false_item_rate_on_non_orders"] = fp_rate

    itr = rows("intents_train")
    ite = rows("intents_test")
    Xi, yi = [r["text"] for r in itr], [r["intent"] for r in itr]
    Xt, yt = [r["text"] for r in ite], [r["intent"] for r in ite]
    icomp = {}
    rp = [rule_intent(t) for t in Xt]
    icomp["Rules (word lists)"] = {"accuracy": accuracy_score(yt, rp), "macro_f1": f1_score(yt, rp, average="macro")}
    best_i = None
    for kind in ("Naive Bayes", "Logistic Regression", "Linear SVM"):
        m = char_pipeline(kind, (2, 5))
        m.fit(Xi, yi)
        pr = m.predict(Xt)
        icomp[kind] = {"accuracy": accuracy_score(yt, pr), "macro_f1": f1_score(yt, pr, average="macro")}
        if kind == "Logistic Regression":
            best_i = m
    report["intent_models"] = icomp
    report["intent_data"] = {"train": len(Xi), "test": len(Xt)}
    report["intent_confusion"] = {"labels": INTENT_ORDER,
                                  "matrix": confusion_matrix(yt, best_i.predict(Xt), labels=INTENT_ORDER).tolist()}

    joblib.dump(train_item_model(), f"{MODELS}/item_model.joblib")
    joblib.dump(train_intent_model(), f"{MODELS}/intent_model.joblib")
    report["trained_at"] = time.strftime("%Y-%m-%d %H:%M")
    with open(f"{MODELS}/report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1, default=float)
    return report


if __name__ == "__main__":
    rep = evaluate_and_save()
    print(json.dumps({k: rep[k] for k in ("item_word_models", "sentence_methods", "false_item_rate_on_non_orders",
                                         "intent_models", "model_ms_per_word")}, indent=1, default=float))
