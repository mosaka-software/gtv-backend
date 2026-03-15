from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.dependencies import db

router = APIRouter(tags=["series"])


def _to_dict(obj):
    if isinstance(obj, list):
        return [vars(o) for o in obj]
    return vars(obj)


@router.post("/series")
def create_series(owner_id: str, title: str, description: str = ""):
    """Create a new series."""
    series = db.series.create(owner_id=owner_id, title=title, description=description)
    return _to_dict(series)


@router.get("/series")
def get_all_series():
    """Get all series."""
    series_list = db.series.list_all()
    return JSONResponse(_to_dict(series_list))


@router.put("/series/{series_id}")
async def update_series(request: Request, series_id: int):
    """Update a series. Accepts JSON body with fields to update."""
    try:
        series = db.series.get(series_id)
    except IndexError:
        return JSONResponse({"error": "Series not found"}, status_code=404)

    fields = await request.json()
    if not fields:
        return _to_dict(series)

    updated = db.series.update(series_id, **fields)
    return _to_dict(updated)


@router.get("/series/{owner_id}")
def get_series_by_owner(owner_id: str):
    """Get all series for a specific owner."""
    series_list = db.series.list_by_owner(owner_id)
    return JSONResponse(_to_dict(series_list))
