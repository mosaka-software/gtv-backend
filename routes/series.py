from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.dependencies import db
from app.schemas import CreateSeriesBody, UpdateSeriesBody, SeriesResponse

router = APIRouter(tags=["series"])


@router.post("/series", response_model=SeriesResponse, status_code=201)
def create_series(body: CreateSeriesBody):
    """Create a new series."""
    series = db.series.create(owner_id=body.owner_id, title=body.title, description=body.description)
    return SeriesResponse(**vars(series))


@router.get("/series", response_model=list[SeriesResponse])
def get_all_series():
    """Get all series."""
    series_list = db.series.list_all()
    return [SeriesResponse(**vars(s)) for s in series_list]


@router.put("/series/{series_id}", response_model=SeriesResponse)
def update_series(series_id: int, body: UpdateSeriesBody):
    """Update a series."""
    try:
        series = db.series.get(series_id)
    except IndexError:
        return JSONResponse({"error": "Series not found"}, status_code=404)

    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return SeriesResponse(**vars(series))

    updated = db.series.update(series_id, **fields)
    return SeriesResponse(**vars(updated))


@router.get("/series/by-id/{series_id}", response_model=SeriesResponse)
def get_series_by_id(series_id: int):
    """Get a single series by its numeric ID."""
    try:
        series = db.series.get(series_id)
        return SeriesResponse(**vars(series))
    except IndexError:
        return JSONResponse({"error": "Series not found"}, status_code=404)


@router.get("/series/{owner_id}", response_model=list[SeriesResponse])
def get_series_by_owner(owner_id: str):
    """Get all series for a specific owner."""
    series_list = db.series.list_by_owner(owner_id)
    return [SeriesResponse(**vars(s)) for s in series_list]
