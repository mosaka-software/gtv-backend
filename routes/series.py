from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.dependencies import db
from app.schemas import CreateSeriesBody, UpdateSeriesBody, SeriesResponse
from utils.slug import validate_slug

router = APIRouter(tags=["series"])


@router.post("/series", response_model=SeriesResponse, status_code=201)
def create_series(body: CreateSeriesBody):
    """Create a new series."""
    slug_error = validate_slug(body.slug)
    if slug_error:
        return JSONResponse({"error": slug_error}, status_code=400)

    try:
        db.series.get_by_slug(body.slug)
        return JSONResponse({"error": "This slug is already taken"}, status_code=409)
    except IndexError:
        pass

    series = db.series.create(
        owner_id=body.owner_id,
        title=body.title,
        description=body.description,
        slug=body.slug,
    )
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

    if "slug" in fields:
        slug_error = validate_slug(fields["slug"])
        if slug_error:
            return JSONResponse({"error": slug_error}, status_code=400)
        try:
            existing = db.series.get_by_slug(fields["slug"])
            if existing.id != series_id:
                return JSONResponse({"error": "This slug is already taken"}, status_code=409)
        except IndexError:
            pass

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


@router.get("/series/by-slug/{slug}", response_model=SeriesResponse)
def get_series_by_slug(slug: str):
    """Get a single series by its URL slug."""
    try:
        series = db.series.get_by_slug(slug)
        return SeriesResponse(**vars(series))
    except IndexError:
        return JSONResponse({"error": "Series not found"}, status_code=404)


@router.get("/series/{owner_id}", response_model=list[SeriesResponse])
def get_series_by_owner(owner_id: str):
    """Get all series for a specific owner."""
    series_list = db.series.list_by_owner(owner_id)
    return [SeriesResponse(**vars(s)) for s in series_list]
