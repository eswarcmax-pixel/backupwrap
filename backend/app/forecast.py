"""Capacity forecasting from stored observations. No database, so it can be tested directly."""

from statistics import median

MIN_DAYS = 7
METHOD = "Straight line fitted (least squares) to the last used-capacity reading of each day"


def daily(points):
    """[(datetime, used_bytes)] -> the last reading of each day, oldest first."""
    days = {}
    for at, used in sorted(points):
        days[at.date()] = used
    return sorted(days.items())


def forecast(points, total):
    """points: [(datetime, used_bytes)]. Says why when there is no honest answer."""
    series = daily(points)
    base = {"method": METHOD, "observations": len(series),
            "from": series[0][0].isoformat() if series else None,
            "to": series[-1][0].isoformat() if series else None,
            "days_to_full": None, "bytes_per_day": None, "confidence": None}
    span = (series[-1][0] - series[0][0]).days if series else 0
    if len(series) < MIN_DAYS or span < MIN_DAYS - 1:
        return {**base, "status": "insufficient", "reason": f"Needs readings from at least {MIN_DAYS} days; "
                f"there {'is' if len(series) == 1 else 'are'} {len(series)}."}
    xs = [(day - series[0][0]).days for day, _ in series]
    ys = [used for _, used in series]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    total_variance = sum((y - my) ** 2 for y in ys)
    residual = sum((y - (my + slope * (x - mx))) ** 2 for x, y in zip(xs, ys))
    fit = 1.0 if total_variance == 0 else 1 - residual / total_variance
    base["bytes_per_day"] = int(slope)
    if fit < 0.5:
        return {**base, "status": "irregular", "reason": "Usage moves too irregularly for a trend."}
    confidence = "high" if fit >= 0.9 and len(series) >= 30 else "medium" if fit >= 0.75 and len(series) >= 14 else "low"
    base["confidence"] = confidence
    # Growth under 0.01% of capacity a day is noise, not a trend towards full.
    if slope <= total * 0.0001:
        return {**base, "status": "not_growing", "reason": "Used capacity is not growing."}
    return {**base, "status": "ok", "reason": "", "days_to_full": max(int((total - ys[-1]) / slope), 0)}


def anomaly(points, total):
    """The latest day's growth, when it is far beyond what this resource normally does."""
    series = daily(points)
    if len(series) < MIN_DAYS:
        return None
    steps = [(b[1] - a[1]) / max((b[0] - a[0]).days, 1) for a, b in zip(series, series[1:])]
    latest, usual = steps[-1], median(abs(step) for step in steps[:-1])
    if latest > total * 0.02 and latest > 3 * usual:
        return {"bytes": int(latest), "usual_bytes": int(usual)}
    return None
