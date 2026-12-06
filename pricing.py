BASE_RATE_PER_1000_SQFT = 6.00
MINIMUM_CHARGE = 35.00
OVERGROWN_MULTIPLIER = 1.25
OVERGROWN_TIME_MULTIPLIER = 1.30
SETUP_MINUTES = 10
MOW_MINUTES_PER_1000_SQFT = 4

SERVICE_TYPES = {
    "One-time mow": 1.00,
    "Biweekly mow": 0.90,
    "Weekly mow": 0.85,
}

ADDONS = {
    "edging": {"label": "Edging", "price": 15.00, "minutes": 10},
    "hedges": {"label": "Hedge trimming", "price": 30.00, "minutes": 20},
    "leaves": {"label": "Leaf cleanup", "price": 40.00, "minutes": 30},
    "fertilizer": {"label": "Fertilizing", "price": 25.00, "minutes": 10},
}


def calculate_quote(service_type, lawn_sqft, addons, overgrown):
    lines = []

    mow_price = lawn_sqft / 1000 * BASE_RATE_PER_1000_SQFT
    mow_minutes = lawn_sqft / 1000 * MOW_MINUTES_PER_1000_SQFT
    lines.append({"label": f"Mowing ({lawn_sqft:,.0f} sq ft)", "amount": mow_price})

    if overgrown:
        surcharge = mow_price * (OVERGROWN_MULTIPLIER - 1)
        mow_price += surcharge
        mow_minutes *= OVERGROWN_TIME_MULTIPLIER
        lines.append({"label": "Overgrown lawn surcharge", "amount": surcharge})

    discount_factor = SERVICE_TYPES[service_type]
    if discount_factor < 1:
        discount = mow_price * (1 - discount_factor)
        mow_price -= discount
        lines.append({"label": f"{service_type} discount", "amount": -discount})

    total = mow_price
    minutes = SETUP_MINUTES + mow_minutes

    for key in addons:
        addon = ADDONS[key]
        total += addon["price"]
        minutes += addon["minutes"]
        lines.append({"label": addon["label"], "amount": addon["price"]})

    if total < MINIMUM_CHARGE:
        lines.append({"label": "Minimum charge adjustment", "amount": MINIMUM_CHARGE - total})
        total = MINIMUM_CHARGE

    for line in lines:
        line["amount"] = round(line["amount"], 2)

    return {"price": round(total, 2), "minutes": round(minutes), "lines": lines}
