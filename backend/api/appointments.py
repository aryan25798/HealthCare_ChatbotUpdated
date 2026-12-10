"""Patient Appointment Slots & Transactional Booking API endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, status

from backend.api.schemas import AppointmentOut, BookAppointmentRequest
from backend.database import crud
from backend.mcp_client import MCPServiceError

router = APIRouter(prefix="/api/appointments", tags=["Appointments"])


@router.get("/slots")
async def get_doctor_slots(
    request: Request,
    doctor_name: str = Query(..., min_length=3),
    appointment_date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
) -> dict[str, Any]:
    """Return real hospital time slots and live availability for a doctor on a given date."""
    db_manager = request.app.state.db_manager
    try:
        async with db_manager.session_factory() as db:
            slots = await crud.get_available_slots(db, doctor_name, appointment_date)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return {
        "doctor_name": doctor_name,
        "appointment_date": appointment_date,
        "slots": slots,
    }


@router.post("/book", status_code=status.HTTP_201_CREATED)
async def book_patient_appointment(
    request: Request, payload: BookAppointmentRequest
) -> dict[str, Any]:
    """Verify doctor via MCP servers and book appointment transactionally."""
    mcp_client = request.app.state.mcp_client
    db_manager = request.app.state.db_manager

    # Strictly verify chosen doctor exists via MCP Server 1 or MCP Server 2 (never trust fabricated names)
    try:
        verified = await mcp_client.verify_doctor_exists(
            payload.doctor_name, care_type=payload.care_type
        )
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Physician verification service is temporarily unavailable.",
        ) from exc

    if not verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Physician '{payload.doctor_name}' was not found in the verified hospital roster.",
        )

    try:
        async with db_manager.session_factory() as db:
            patient, appointment = await crud.book_appointment(
                db,
                full_name=payload.full_name,
                age=payload.age,
                gender=payload.gender,
                phone=payload.phone,
                email=str(payload.email),
                doctor_name=verified["doctor_name"],
                speciality_or_issue=payload.speciality_or_issue
                or verified["speciality_or_issue"],
                care_type=verified["care_type"],
                appointment_date=payload.appointment_date,
                appointment_time=payload.appointment_time,
                symptoms_summary=payload.symptoms_summary,
                blood_group=payload.blood_group,
                emergency_contact=payload.emergency_contact,
            )
    except crud.SlotConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return {
        "message": "Appointment officially confirmed.",
        "appointment": AppointmentOut.model_validate(appointment).model_dump(),
        "patient_id": patient.patient_id,
    }
