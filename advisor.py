"""Evidence-based saving scenarios with optional OpenAI-compatible wording."""

import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import pandas as pd

from analytics import category_totals, month_of
from data_utils import inr

ACTIONS = {
    "Food": (
        0.12,
        "Plan two meals at home",
        "Set aside two meals a week for home cooking and put a cap on delivery.",
    ),
    "Travel": (
        0.10,
        "Plan a lower-cost commute",
        "Compare regular ride fares with public transport on one recurring route.",
    ),
    "Shopping": (
        0.15,
        "Pause before checking out",
        "Leave non-essential purchases in the cart for 48 hours and review them together.",
    ),
    "Bills": (
        0.04,
        "Check your recurring plans",
        "Review your mobile and broadband renewals for paid extras you rarely use.",
    ),
    "Entertainment": (
        0.12,
        "Rotate subscriptions",
        "Keep the service you use most this month and pause an occasional subscription.",
    ),
    "Education": (
        0.05,
        "Compare learning costs",
        "Check the college library or a free course preview before buying the next resource.",
    ),
    "Health": (
        0.03,
        "Compare routine purchase prices",
        "Compare prices for the same routine pharmacy items while keeping prescribed care unchanged.",
    ),
    "Other": (
        0.08,
        "Review uncategorised payments",
        "Identify repeat miscellaneous payments and cap one discretionary item.",
    ),
}
EXTRA = [
    (
        0.05,
        "Set a weekly allowance",
        "Split a slightly lower monthly target into four weekly allowances.",
    ),
    (
        0.07,
        "Schedule a mid-month check",
        "Review the running total halfway through the month and adjust the remaining allowance.",
    ),
    (
        0.03,
        "Track one repeat purchase",
        "Review a frequent payment and choose one lower-cost alternative if it fits.",
    ),
    (
        0.04,
        "Turn a saving into a transfer",
        "Move the cost of one optional purchase you skip into savings.",
    ),
]
PROVIDERS = {
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "llama-3.3-70b-versatile"),
    "openai": ("https://api.openai.com/v1/chat/completions", "gpt-4o-mini"),
}


def scenarios(frame, as_of):
    months = pd.period_range(end=as_of, periods=3, freq="M")
    history = {}
    for month in months:
        part = month_of(frame, month)
        if not part.empty:
            history[str(month)] = {key: int(val) for key, val in category_totals(part).items()}
    if not history:
        return [], history
    average = pd.DataFrame(history).mean(axis=1)
    ranked = list(average[average > 0].sort_values(ascending=False).index)
    tips = []

    def append(cat, spec):
        rate, title, action = spec
        baseline = int(round(average[cat]))
        evidence = f"{cat} averaged {inr(baseline)} per recorded month."
        if str(as_of) in history and str(as_of - 1) in history:
            previous, current = history[str(as_of - 1)][cat], history[str(as_of)][cat]
            if previous and current > previous:
                growth = (current - previous) / previous
                evidence += (
                    f" The selected month's recorded total is {growth:.0%} above the previous month."
                )
        tips.append(
            dict(
                id=len(tips) + 1,
                category=cat,
                title=title,
                action=action,
                evidence=evidence,
                estimate=round(baseline * rate),
                rate=rate,
                baseline=baseline,
            )
        )

    for cat in ranked[:6]:
        append(cat, ACTIONS[cat])
    if ranked:
        for alt in EXTRA[: max(0, 5 - len(tips))]:
            append(ranked[0], alt)
    return tips, history


def provider_name():
    return os.getenv("LLM_PROVIDER", "groq").strip().lower()


def get_tips(frame, as_of):
    tips, history = scenarios(frame, as_of)
    if not tips:
        return [], "Add expense transactions in this three-month window to generate tips."
    provider = provider_name()
    if provider not in PROVIDERS:
        return tips, "Local estimates · Set LLM_PROVIDER to groq or openai to enable AI wording."
    key = os.getenv(f"{provider.upper()}_API_KEY", "").strip()
    if not key:
        return tips, "Local estimates · No API key configured."
    endpoint, default_model = PROVIDERS[provider]
    # Send only monthly category aggregates and predefined saving scenarios.
    prompt = {"monthly_category_totals_in_paise": history, "scenarios": tips}
    body = {
        "model": os.getenv(f"{provider.upper()}_MODEL") or default_model,
        "messages": [
            {
                "role": "system",
                "content": "You are a household budgeting coach in India. "
                "Rewrite each supplied scenario into a personalised, practical title and one short action. "
                "Use only the provided facts. Avoid numerical claims, estimates or guarantees in your text. "
                'Return JSON only: {"tips":[{"id":1,"title":"...","action":"..."}]}. Keep every id.',
            },
            {"role": "user", "content": json.dumps(prompt)},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.3,
    }
    request = Request(
        endpoint,
        method="POST",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
    )
    try:
        with urlopen(request, timeout=22) as response:
            reply = json.load(response)["choices"][0]["message"]["content"]
        payload = json.loads(reply)["tips"]
        if not isinstance(payload, list) or not all(isinstance(t, dict) for t in payload):
            raise ValueError("Invalid tips.")
        by_id = {t["id"]: t for t in payload}
        if len(payload) != len(tips) or set(by_id) != {t["id"] for t in tips}:
            raise ValueError("Missing tips.")
        updated = []
        for tip in tips:
            item = by_id[tip["id"]]
            if not all(isinstance(item.get(k), str) and item[k].strip() for k in ("title", "action")):
                raise ValueError("Incomplete tip.")
            updated.append(
                dict(tip, title=item["title"].strip()[:100], action=item["action"].strip()[:440])
            )
        return updated, f"{provider.title()} · Estimates calculated from your ledger."
    except (HTTPError, URLError, OSError, ValueError, TypeError, KeyError, IndexError):
        return (
            tips,
            f"Local estimates · {provider.title()} was unavailable or returned an incomplete response.",
        )
