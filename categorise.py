"""On-device expense categorisation for statement and manual entry."""

import re
from functools import lru_cache

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

CATEGORIES = ("Food", "Travel", "Shopping", "Bills", "Entertainment", "Education", "Health", "Other")
MODES = ("UPI", "Cash", "Card", "Bank transfer", "Other")
EXAMPLES = {
    "Food": [
        "swiggy",
        "zomato",
        "blinkit",
        "bigbasket",
        "restaurant",
        "canteen",
        "groceries",
        "coffee shop",
        "bakery",
        "lunch",
        "dinner",
        "grocery store",
        "supermarket",
        "cafe",
    ],
    "Travel": [
        "uber",
        "ola",
        "irctc",
        "metro",
        "rapido",
        "petrol",
        "fuel",
        "indigo",
        "railway ticket",
        "bus fare",
        "taxi ride",
        "train ticket",
        "flight booking",
    ],
    "Shopping": [
        "amazon",
        "flipkart",
        "myntra",
        "ajio",
        "decathlon",
        "clothing",
        "electronics",
        "department store",
        "fashion",
        "shoes",
        "footwear",
    ],
    "Bills": [
        "electricity",
        "airtel",
        "jio",
        "recharge",
        "broadband",
        "rent",
        "bescom",
        "wbsedcl",
        "water bill",
        "telephone bill",
        "internet bill",
        "maintenance",
    ],
    "Entertainment": [
        "netflix",
        "spotify",
        "pvr",
        "bookmyshow",
        "cinema",
        "hotstar",
        "concert",
        "movie tickets",
        "gaming",
        "youtube premium",
    ],
    "Education": [
        "udemy",
        "coursera",
        "college fees",
        "tuition",
        "bookstore",
        "stationery",
        "exam fee",
        "textbook",
        "online course",
        "school fees",
    ],
    "Health": [
        "pharmacy",
        "apollo",
        "medplus",
        "clinic",
        "hospital",
        "diagnostic",
        "medical",
        "doctor",
        "medicine",
        "health checkup",
        "dental",
    ],
}


@lru_cache(maxsize=1)
def _model():
    phrases = [(phrase, label) for label, group in EXAMPLES.items() for phrase in group]
    vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
    vectors = vectorizer.fit_transform([p for p, _ in phrases])
    return vectorizer, vectors, phrases


@lru_cache(maxsize=4096)
def categorise(description):
    text = " ".join(re.findall(r"[^\W_]+", str(description).casefold()))
    if not text:
        return "Other"
    vectorizer, vectors, phrases = _model()
    # Prefer the longest exact merchant or phrase before fuzzy matching.
    matches = [(len(p), label) for p, label in phrases if f" {p} " in f" {text} "]
    if matches:
        return max(matches)[1]
    scores = cosine_similarity(vectorizer.transform([text]), vectors)[0]
    best = int(scores.argmax())
    return phrases[best][1] if scores[best] >= 0.60 else "Other"


def payment_mode(value, description=""):
    for mode in MODES:
        if str(value).strip().casefold() == mode.casefold():
            return mode
    text = f"{value} {description}".casefold()
    for pattern, mode in [
        (r"\b(upi|gpay|phonepe|paytm)\b", "UPI"),
        (r"\b(card|pos|visa|mastercard)\b", "Card"),
        (r"\b(cash|atm)\b", "Cash"),
        (r"\b(neft|imps|rtgs|transfer|nach|ecs)\b", "Bank transfer"),
    ]:
        if re.search(pattern, text):
            return mode
    return "Other"
