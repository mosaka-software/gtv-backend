"""Sow Fund Radar — runway signal (advisory, never a gate).

A heads-up on how tight an opportunity's timeline is, derived from the
deadline-vs-application-burden relationship. The matcher does NOT filter on this
(a last-minute application can be worth it — that's the filmmaker's call); it's
surfaced as a badge on the opportunity in the newsletter and a chip in the review
dashboard so the person can decide.

Pure + deterministic (takes an explicit `now`), so it renders the same value in
the matcher, the review UI, and the email.
"""

_DAY = 86400

# category -> human label for the email badge / dashboard chip
RUNWAY_LABEL = {
    "tight": "Tight timeline",
    "moderate": "Plan ahead",
    "ample": "Ample runway",
    "rolling": "Rolling deadline",
}


def runway_category(deadline_ts, application_burden, recurring, now):
    """Return one of 'rolling' | 'tight' | 'moderate' | 'ample' | 'expired' | None.

    'wanted' runway = 10 * burden days. tight < wanted <= moderate < 2*wanted <= ample.
    'rolling' when there's no fixed deadline; 'expired' when already closed; None when a
    non-rolling opportunity has no deadline on record (unknown — show no badge)."""
    if recurring == "rolling":
        return "rolling"
    if not deadline_ts:
        return None
    days = (int(deadline_ts) - int(now)) / _DAY
    if days < 0:
        return "expired"
    wanted = 10 * (application_burden or 1)
    if days < wanted:
        return "tight"
    if days < 2 * wanted:
        return "moderate"
    return "ample"
