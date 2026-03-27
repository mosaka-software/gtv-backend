import time
import traceback

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.dependencies import db
from app.schemas import (
    CreateEventBody,
    UpdateEventBody,
    EventResponse,
    EventRegistrationResponse,
    MyTicketResponse,
)
from utils.jwt_auth import get_current_user

router = APIRouter(tags=["events"])


def _get_event_or_404(event_id: int):
    try:
        return db.events.get(event_id)
    except IndexError:
        return None


def _check_event_ownership(event, user_id: str):
    """Verify the user owns the series this event belongs to."""
    series = db.series.get(event.series_id)
    return series.owner_id == user_id


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


@router.post("/events", status_code=201, response_model=EventResponse)
def create_event(body: CreateEventBody, user_id: str = Depends(get_current_user)):
    """Create a new event. Creator must own the series."""
    try:
        series = db.series.get(body.series_id)
    except IndexError:
        return JSONResponse({"error": "Series not found"}, status_code=404)

    if series.owner_id != user_id:
        return JSONResponse({"error": "Forbidden"}, status_code=403)

    event = db.events.create(
        series_id=body.series_id,
        creator_id=user_id,
        title=body.title,
        description=body.description,
        venue_name=body.venue_name,
        venue_address=body.venue_address,
        start_ts=body.start_ts,
        end_ts=body.end_ts,
        capacity=body.capacity,
        price=body.price,
        currency=body.currency,
    )
    return EventResponse(**vars(event), tickets_sold=0)


@router.put("/events/{event_id}", response_model=EventResponse)
def update_event(event_id: int, body: UpdateEventBody, user_id: str = Depends(get_current_user)):
    """Update an event. Only the series owner can update."""
    event = _get_event_or_404(event_id)
    if not event:
        return JSONResponse({"error": "Event not found"}, status_code=404)

    if not _check_event_ownership(event, user_id):
        return JSONResponse({"error": "Forbidden"}, status_code=403)

    fields = body.model_dump(exclude_unset=True)
    if not fields:
        tickets_sold = db.event_registrations.count_by_event(event_id)
        return EventResponse(**vars(event), tickets_sold=tickets_sold)

    updated = db.events.update(event_id, **fields)
    tickets_sold = db.event_registrations.count_by_event(event_id)
    return EventResponse(**vars(updated), tickets_sold=tickets_sold)


@router.delete("/events/{event_id}")
def delete_event(event_id: int, user_id: str = Depends(get_current_user)):
    """Cancel an event by setting status to 'cancelled'."""
    event = _get_event_or_404(event_id)
    if not event:
        return JSONResponse({"error": "Event not found"}, status_code=404)

    if not _check_event_ownership(event, user_id):
        return JSONResponse({"error": "Forbidden"}, status_code=403)

    db.events.update(event_id, status="cancelled")
    return ""


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------


@router.get("/events/series/{series_id}", response_model=list[EventResponse])
def list_events_by_series(
    series_id: int,
    include_cancelled: bool = Query(default=False),
):
    """List all events for a series. Pass include_cancelled=true for creator view."""
    events = db.events.list_by_series(series_id, include_cancelled=include_cancelled)
    items = []
    for ev in events:
        tickets_sold = db.event_registrations.count_by_event(ev.id)
        items.append(EventResponse(**vars(ev), tickets_sold=tickets_sold))
    return items


@router.get("/events/my-tickets", response_model=list[MyTicketResponse])
def get_my_tickets(user_id: str = Depends(get_current_user)):
    """List the authenticated user's tickets with event and series info."""
    registrations = db.event_registrations.list_by_user(user_id)
    tickets = []
    for reg in registrations:
        event = _get_event_or_404(reg.event_id)
        if not event:
            continue
        try:
            series = db.series.get(event.series_id)
        except IndexError:
            continue
        tickets.append(MyTicketResponse(
            id=reg.id,
            event_id=reg.event_id,
            ticket_id=str(reg.ticket_id),
            price_paid=reg.price_paid,
            currency=reg.currency,
            status=reg.status,
            created_ts=reg.created_ts,
            event_title=event.title,
            event_venue_name=event.venue_name,
            event_venue_address=event.venue_address,
            event_start_ts=event.start_ts,
            event_status=getattr(event, "status", "active"),
            series_title=series.title,
            series_slug=getattr(series, "slug", None),
        ))
    return tickets


@router.get("/events/{event_id}", response_model=EventResponse)
def get_event(event_id: int):
    """Get a single event with tickets_sold count."""
    event = _get_event_or_404(event_id)
    if not event:
        return JSONResponse({"error": "Event not found"}, status_code=404)

    tickets_sold = db.event_registrations.count_by_event(event_id)
    return EventResponse(**vars(event), tickets_sold=tickets_sold)


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


@router.post("/events/{event_id}/register", response_model=EventRegistrationResponse)
def register_for_event(event_id: int, user_id: str = Depends(get_current_user)):
    """Free RSVP for a free event. Returns the registration with ticket_id."""
    event = _get_event_or_404(event_id)
    if not event:
        return JSONResponse({"error": "Event not found"}, status_code=404)

    if getattr(event, "status", "active") != "active":
        return JSONResponse({"error": "Event is not active"}, status_code=400)

    now = int(time.time())
    if event.end_ts < now:
        return JSONResponse({"error": "Event has already ended"}, status_code=400)

    if event.price > 0:
        return JSONResponse({"error": "Use checkout for paid events"}, status_code=400)

    existing = db.event_registrations.get_by_event_and_user(event_id, user_id)
    if existing:
        return EventRegistrationResponse(**vars(existing))

    reg = db.event_registrations.create_registration(
        event_id=event_id,
        user_id=user_id,
        price_paid=0,
        currency=event.currency,
    )
    return EventRegistrationResponse(**vars(reg))


@router.get("/events/{event_id}/registrations", response_model=list[EventRegistrationResponse])
def get_event_registrations(event_id: int, user_id: str = Depends(get_current_user)):
    """List ticket holders for an event. Only the series owner can view."""
    event = _get_event_or_404(event_id)
    if not event:
        return JSONResponse({"error": "Event not found"}, status_code=404)

    if not _check_event_ownership(event, user_id):
        return JSONResponse({"error": "Forbidden"}, status_code=403)

    registrations = db.event_registrations.list_by_event(event_id)
    return [EventRegistrationResponse(**vars(r)) for r in registrations]
