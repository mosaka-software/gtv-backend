from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response

from app.dependencies import db
from app.schemas import CreateSeriesBody, UpdateSeriesBody, SeriesResponse
from utils.jwt_auth import get_current_user
from utils.slug import validate_slug

router = APIRouter(tags=["series"])


@router.post("/series", response_model=SeriesResponse, status_code=201)
def create_series(body: CreateSeriesBody, user_id: str = Depends(get_current_user)):
    """Create a new series. Owner is derived from JWT."""
    slug_error = validate_slug(body.slug)
    if slug_error:
        return JSONResponse({"error": slug_error}, status_code=400)

    try:
        db.series.get_by_slug(body.slug)
        return JSONResponse({"error": "This slug is already taken"}, status_code=409)
    except IndexError:
        pass

    series = db.series.create(
        owner_id=user_id,
        title=body.title,
        description=body.description,
        slug=body.slug,
    )

    if body.cover_url:
        db.series_display.create(series_id=series.id, cover_url=body.cover_url)

    return SeriesResponse(**vars(series))


@router.get("/series", response_model=list[SeriesResponse])
def get_all_series():
    """Get all series."""
    series_list = db.series.list_all()
    return [SeriesResponse(**vars(s)) for s in series_list]


@router.put("/series/{series_id}", response_model=SeriesResponse)
def update_series(series_id: int, body: UpdateSeriesBody, user_id: str = Depends(get_current_user)):
    """Update a series. Only the owner can update."""
    try:
        series = db.series.get(series_id)
    except IndexError:
        return JSONResponse({"error": "Series not found"}, status_code=404)

    if series.owner_id != user_id:
        return JSONResponse({"error": "Forbidden"}, status_code=403)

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


@router.delete("/series/{series_id}", status_code=204)
def delete_series(series_id: int, user_id: str = Depends(get_current_user)):
    """Soft-delete a series. Mangles the slug so a new project can reuse that name."""
    try:
        series = db.series.get(series_id)
    except IndexError:
        return JSONResponse({"error": "Series not found"}, status_code=404)

    if series.owner_id != user_id:
        return JSONResponse({"error": "Forbidden"}, status_code=403)

    freed_slug = f"{series.slug}-deleted-{series_id}"
    db.series.update(series_id, status="deleted", slug=freed_slug)
    return Response(status_code=204)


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
        if getattr(series, "status", "active") == "deleted":
            return JSONResponse({"error": "Series not found"}, status_code=404)
        return SeriesResponse(**vars(series))
    except IndexError:
        return JSONResponse({"error": "Series not found"}, status_code=404)


@router.get("/series/{owner_id}", response_model=list[SeriesResponse])
def get_series_by_owner(owner_id: str):
    """Get all series for a specific owner."""
    series_list = db.series.list_by_owner(owner_id)
    return [SeriesResponse(**vars(s)) for s in series_list]
