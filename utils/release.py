import json
from datetime import datetime, timezone


def now():
    """Return current UTC timestamp as integer."""
    return int(datetime.now(timezone.utc).timestamp())


class Release:
    """Base release class."""

    release_type: str = "base"

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def release_condition_met(self, **context) -> bool:
        """Check if the release condition has been met.

        Subclasses may use **context for external state (e.g. series_total).
        """
        raise NotImplementedError

    def to_dict(self) -> dict:
        """Serialize release params to dict for storage."""
        return self.kwargs


class ImmediateRelease(Release):
    """Release immediately upon creation."""

    release_type = "immediate"

    def release_condition_met(self, **context) -> bool:
        return True


class DateRelease(Release):
    """Release at a specific date/time."""

    release_type = "date"

    def __init__(self, scheduled_release_ts: int, **kwargs):
        super().__init__(scheduled_release_ts=scheduled_release_ts, **kwargs)
        self.scheduled_release_ts = scheduled_release_ts

    def release_condition_met(self, **context) -> bool:
        return now() >= self.scheduled_release_ts


class FundraiseRelease(Release):
    """Release when the series reaches a revenue threshold.

    The fundraise_amount is the per-episode goal (in cents).
    The actual threshold is computed by the fundraise chain in
    EpisodeRepository.list_by_series() and passed via context.
    """

    release_type = "fundraise"

    def __init__(self, fundraise_amount: int, **kwargs):
        super().__init__(fundraise_amount=fundraise_amount, **kwargs)
        self.fundraise_amount = fundraise_amount

    def release_condition_met(self, **context) -> bool:
        series_total = context.get("series_total", 0)
        threshold = context.get("threshold", float("inf"))
        return series_total >= threshold


class UnreleasedRelease(Release):
    """Never auto-releases. Creator must change the release type to release."""

    release_type = "unreleased"

    def release_condition_met(self, **context) -> bool:
        return False


# release type to Release class mapping
RELEASE_MAP = {
    "immediate": ImmediateRelease,
    "date": DateRelease,
    "fundraise": FundraiseRelease,
    "unreleased": UnreleasedRelease,
}
