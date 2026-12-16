import json
import os
import threading
import time

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score, LeaveOneOut, StratifiedKFold

import train_models as tm

MODELS = "models"
ITEM_FILE = f"{MODELS}/item_model.joblib"
INTENT_FILE = f"{MODELS}/intent_model.joblib"
STATUS_FILE = f"{MODELS}/status.json"
INTENT_MIN = 0.6

_lock = threading.Lock()
_item_model = None
_intent_model = None
_cache = {}
_status = {"retrains": 0, "last_retrain": None, "taught_words_used": 0, "retrain_seconds": None, "busy": False}


def load():
    global _item_model, _intent_model
    if not (os.path.exists(ITEM_FILE) and os.path.exists(INTENT_FILE)):
        tm.evaluate_and_save()
    _item_model = joblib.load(ITEM_FILE)
    _intent_model = joblib.load(INTENT_FILE)
    if os.path.exists(STATUS_FILE):
        _status.update(json.load(open(STATUS_FILE)))
    _status["busy"] = False


def tagger(word):
    if word in _cache:
        return _cache[word]
    model = _item_model
    p = model.predict_proba([word])[0]
    best = int(np.argmax(p))
    item = int(model.classes_[best])
    result = item if item != 0 and p[best] >= tm.THRESHOLD else None
    _cache[word] = result
    return result


def intent(text):
    model = _intent_model
    p = model.predict_proba([text])[0]
    best = int(np.argmax(p))
    return model.classes_[best], round(float(p[best]), 3)


def _retrain(learned):
    global _item_model
    start = time.time()
    model = tm.train_item_model(learned)
    words = [r for r in tm.rows("item_words") if r["split"] == "test"]
    acc = float(np.mean(model.predict([r["word"] for r in words]) == np.array([int(r["item_id"]) for r in words])))
    with _lock:
        _item_model = model
        _cache.clear()
        joblib.dump(model, ITEM_FILE)
        _status.update(retrains=_status["retrains"] + 1, last_retrain=time.strftime("%Y-%m-%d %H:%M:%S"),
                       taught_words_used=len(learned), retrain_seconds=round(time.time() - start, 2),
                       word_accuracy_after=round(acc, 4), busy=False)
        json.dump({k: v for k, v in _status.items() if k != "busy"}, open(STATUS_FILE, "w"))


def retrain_async(learned):
    _status["busy"] = True
    threading.Thread(target=_retrain, args=(dict(learned),), daemon=True).start()


def retrain_now(learned):
    _retrain(dict(learned))
    return status()


def status():
    return dict(_status)


def gender_model(rows):
    """rows: pitch logs with hz and the final (corrected) answer m/f. Logistic regression on the pitch."""
    rows = [r for r in rows if r["final"] in ("m", "f")]
    women = sum(r["final"] == "f" for r in rows)
    men = len(rows) - women
    rule_acc = (sum(("f" if r["hz"] > 165 else "m") == r["final"] for r in rows) / len(rows)) if rows else None
    out = {"samples": len(rows), "men": men, "women": women, "rule_165_accuracy": rule_acc,
           "trained": False, "threshold_hz": 165}
    if men < 2 or women < 2:
        out["note"] = "Needs at least 2 men and 2 women in the test logs before it can learn."
        return out
    X = np.array([[np.log(r["hz"])] for r in rows])
    y = np.array([1 if r["final"] == "f" else 0 for r in rows])
    model = LogisticRegression(C=10)
    folds = min(5, men, women)
    cv = LeaveOneOut() if len(rows) < 10 else StratifiedKFold(n_splits=folds, shuffle=True, random_state=1)
    scores = cross_val_score(LogisticRegression(C=10), X, y, cv=cv)
    model.fit(X, y)
    w, b = float(model.coef_[0][0]), float(model.intercept_[0])
    threshold = float(np.exp(-b / w)) if w else 165.0
    out.update(trained=True, cv_accuracy=float(scores.mean()), threshold_hz=round(min(max(threshold, 100), 250), 1),
               train_accuracy=float(model.score(X, y)))
    return out
