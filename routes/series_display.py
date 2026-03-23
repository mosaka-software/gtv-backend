from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.dependencies import db
from app.schemas import SeriesDisplayResponse, UpdateSeriesDisplayBody
from utils.jwt_auth import get_current_user

router = APIRouter(tags=["series_display"])


def _get_or_create_display(series_id: int):
    """Return existing display record, or create one if the series exists."""
    display = db.series_display.get_by_series(series_id)
    if display:
        return display, None

    try:
        db.series.get(series_id)
    except IndexError:
        return None, JSONResponse({"error": "Series not found"}, status_code=404)

    display = db.series_display.create(series_id=series_id)
    return display, None


@router.get("/series/{series_id}/display", response_model=SeriesDisplayResponse)
def get_series_display(series_id: int):
    """Get display settings for a series (auto-creates if missing)."""
    display, error = _get_or_create_display(series_id)
    if error:
        return error
    return SeriesDisplayResponse(**vars(display))


@router.put("/series/{series_id}/display", response_model=SeriesDisplayResponse)
def update_series_display(series_id: int, body: UpdateSeriesDisplayBody, user_id: str = Depends(get_current_user)):
    """Update display settings for a series. Only the series owner can update."""
    try:
        series = db.series.get(series_id)
    except IndexError:
        return JSONResponse({"error": "Series not found"}, status_code=404)

    if series.owner_id != user_id:
        return JSONResponse({"error": "Forbidden"}, status_code=403)

    display, error = _get_or_create_display(series_id)
    if error:
        return error

    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return SeriesDisplayResponse(**vars(display))

    updated = db.series_display.update(display.series_id, **fields)
    return SeriesDisplayResponse(**vars(updated))
