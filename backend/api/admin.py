"""Hospital Super-Admin Protected API endpoints (/api/admin/*)."""

from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from backend.agents.permission_gateway import serialize_permission_matrix
from backend.api.schemas import (
    AdminAppointmentCreate,
    AdminAppointmentUpdate,
    AdminAuditOut,
    AdminPatientCreate,
    AdminPatientUpdate,
    AIUsageLogOut,
    AppointmentOut,
    GeneralPhysicianPayload,
    PatientOut,
    SpecialistDoctorPayload,
    SpecialistGuidancePayload,
)
from backend.database import crud
from backend.mcp_client import MCPServiceError
from backend.security import verify_admin_key

router = APIRouter(
    prefix="/api/admin",
    tags=["Super-Admin Portal"],
    dependencies=[Depends(verify_admin_key)],
)


@router.get("/overview")
async def get_admin_overview(request: Request) -> dict[str, Any]:
    """Return live hospital KPIs, AI telemetry, active LLM status, and MCP roster totals."""
    db_manager = request.app.state.db_manager
    mcp_client = request.app.state.mcp_client
    llm_provider = request.app.state.llm_provider

    async with db_manager.session_factory() as db:
        metrics = await crud.get_admin_overview_metrics(db)

    specialist_health: dict[str, Any] = {"status": "unavailable", "total_specialists": 0}
    general_health: dict[str, Any] = {"status": "unavailable", "total_general_physicians": 0}
    try:
        specialist_health = await mcp_client.specialist_health()
    except MCPServiceError:
        pass
    try:
        general_health = await mcp_client.general_health()
    except MCPServiceError:
        pass

    llm_status = (
        llm_provider.get_status()
        if llm_provider
        else {"configured": False, "mode": "unconfigured"}
    )

    return {
        **metrics,
        "llm_status": llm_status,
        "mcp_specialist": specialist_health,
        "mcp_general": general_health,
    }


# --- Appointments Super-User CRUD ---


@router.get("/appointments")
async def admin_list_appointments(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    doctor: str | None = Query(default=None),
    speciality: str | None = Query(default=None),
    date: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    async with db_manager.session_factory() as db:
        res = await crud.list_appointments(
            db,
            status_filter=status_filter,
            doctor=doctor,
            speciality=speciality,
            date=date,
            search=search,
            page=page,
            page_size=page_size,
        )
    return {
        "items": [AppointmentOut.model_validate(a).model_dump() for a in res["items"]],
        "total": res["total"],
        "page": res["page"],
        "page_size": res["page_size"],
    }


@router.post("/appointments", status_code=status.HTTP_201_CREATED)
async def admin_create_appointment(
    request: Request, payload: AdminAppointmentCreate
) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    mcp_client = request.app.state.mcp_client

    try:
        verified = await mcp_client.verify_doctor_exists(
            payload.doctor_name, care_type=payload.care_type
        )
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="MCP physician verification unavailable.",
        ) from exc

    doctor_name = verified["doctor_name"] if verified else payload.doctor_name

    try:
        async with db_manager.session_factory() as db:
            patient, appt = await crud.book_appointment(
                db,
                full_name=payload.full_name,
                age=payload.age,
                gender=payload.gender,
                phone=payload.phone,
                email=str(payload.email),
                doctor_name=doctor_name,
                speciality_or_issue=payload.speciality_or_issue,
                care_type=payload.care_type,
                appointment_date=payload.appointment_date,
                appointment_time=payload.appointment_time,
                symptoms_summary=payload.symptoms_summary,
                blood_group=payload.blood_group,
                emergency_contact=payload.emergency_contact,
                patient_id=payload.patient_id,
                status=payload.status,
                enforce_window=False,
            )
            await crud.record_admin_audit(
                db,
                action="CREATE",
                entity_type="appointment",
                entity_id=appt.appointment_id,
                details={"doctor_name": appt.doctor_name, "date": appt.appointment_date},
            )
            await db.commit()
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except crud.SlotConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return {
        "appointment": AppointmentOut.model_validate(appt).model_dump(),
        "patient_id": patient.patient_id,
    }


@router.put("/appointments/{appointment_id}")
@router.patch("/appointments/{appointment_id}")
async def admin_update_appointment(
    request: Request, appointment_id: str, payload: AdminAppointmentUpdate
) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    updates = payload.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="No fields provided for update."
        )
    try:
        async with db_manager.session_factory() as db:
            appt = await crud.update_appointment(
                db, appointment_id, updates, enforce_window=False
            )
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except crud.SlotConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return {"appointment": AppointmentOut.model_validate(appt).model_dump()}


@router.delete("/appointments/{appointment_id}")
async def admin_delete_appointment(
    request: Request, appointment_id: str
) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    try:
        async with db_manager.session_factory() as db:
            await crud.delete_appointment(db, appointment_id)
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"deleted": True, "appointment_id": appointment_id}


# --- Patients Super-User CRUD ---


@router.get("/patients")
async def admin_list_patients(
    request: Request,
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    async with db_manager.session_factory() as db:
        res = await crud.list_patients(db, search=search, page=page, page_size=page_size)
    return {
        "items": [PatientOut.model_validate(p).model_dump() for p in res["items"]],
        "total": res["total"],
        "page": res["page"],
        "page_size": res["page_size"],
    }


@router.post("/patients", status_code=status.HTTP_201_CREATED)
async def admin_create_patient(
    request: Request, payload: AdminPatientCreate
) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    try:
        async with db_manager.session_factory() as db:
            patient = await crud.create_patient_admin(db, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return {"patient": PatientOut.model_validate(patient).model_dump()}


@router.put("/patients/{patient_id}")
async def admin_update_patient(
    request: Request, patient_id: str, payload: AdminPatientUpdate
) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    updates = payload.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="No fields provided for update."
        )
    try:
        async with db_manager.session_factory() as db:
            patient = await crud.update_patient_admin(db, patient_id, updates)
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return {"patient": PatientOut.model_validate(patient).model_dump()}


@router.delete("/patients/{patient_id}")
async def admin_delete_patient(request: Request, patient_id: str) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    try:
        async with db_manager.session_factory() as db:
            await crud.delete_patient_admin(db, patient_id)
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"deleted": True, "patient_id": patient_id}


@router.get("/patients/{patient_id}/appointments")
async def admin_patient_appointments(
    request: Request, patient_id: str
) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    try:
        async with db_manager.session_factory() as db:
            appts = await crud.get_patient_appointments(db, patient_id)
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {
        "patient_id": patient_id,
        "appointments": [AppointmentOut.model_validate(a).model_dump() for a in appts],
    }


# --- Doctor Roster & Guidance Management (Strictly via MCP Servers) ---


@router.get("/doctors/specialists")
async def admin_list_specialists(
    request: Request,
    speciality_name: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    mcp_client = request.app.state.mcp_client
    try:
        return await mcp_client.list_all_specialists(
            speciality_name=speciality_name,
            search=search,
            page=page,
            page_size=page_size,
        )
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc


@router.post("/doctors/specialists", status_code=status.HTTP_201_CREATED)
async def admin_add_specialist(
    request: Request, payload: SpecialistDoctorPayload
) -> dict[str, Any]:
    mcp_client = request.app.state.mcp_client
    db_manager = request.app.state.db_manager
    try:
        res = await mcp_client.add_specialist_doctor(
            payload.speciality_name, payload.doctor_name
        )
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=res.get("error", "Failed to add specialist doctor."),
        )
    async with db_manager.session_factory() as db:
        await crud.record_admin_audit(
            db,
            action="CREATE",
            entity_type="specialist_doctor",
            entity_id=str(res["doctor"]["id"]),
            details=res["doctor"],
        )
        await db.commit()
    return res


@router.put("/doctors/specialists/{doctor_id}")
async def admin_update_specialist(
    request: Request, doctor_id: int, payload: SpecialistDoctorPayload
) -> dict[str, Any]:
    mcp_client = request.app.state.mcp_client
    db_manager = request.app.state.db_manager
    try:
        res = await mcp_client.update_specialist_doctor(
            doctor_id, payload.speciality_name, payload.doctor_name
        )
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    if not res.get("success"):
        code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in res.get("error", "").lower()
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code, detail=res.get("error", "Update failed."))
    async with db_manager.session_factory() as db:
        await crud.record_admin_audit(
            db,
            action="UPDATE",
            entity_type="specialist_doctor",
            entity_id=str(doctor_id),
            details=res["doctor"],
        )
        await db.commit()
    return res


@router.delete("/doctors/specialists/{doctor_id}")
async def admin_delete_specialist(request: Request, doctor_id: int) -> dict[str, Any]:
    mcp_client = request.app.state.mcp_client
    db_manager = request.app.state.db_manager
    try:
        res = await mcp_client.delete_specialist_doctor(doctor_id)
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=res.get("error", "Specialist not found."),
        )
    async with db_manager.session_factory() as db:
        await crud.record_admin_audit(
            db,
            action="DELETE",
            entity_type="specialist_doctor",
            entity_id=str(doctor_id),
            details=res.get("deleted") or {},
        )
        await db.commit()
    return res


@router.get("/doctors/guidance")
async def admin_list_guidance(request: Request) -> dict[str, Any]:
    mcp_client = request.app.state.mcp_client
    try:
        return await mcp_client.list_all_guidance()
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc


@router.put("/doctors/guidance/{speciality_name}")
async def admin_update_guidance(
    request: Request, speciality_name: str, payload: SpecialistGuidancePayload
) -> dict[str, Any]:
    mcp_client = request.app.state.mcp_client
    db_manager = request.app.state.db_manager
    try:
        res = await mcp_client.update_specialist_guidance(
            speciality_name, payload.description
        )
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=res.get("error", "Invalid guidance update."),
        )
    async with db_manager.session_factory() as db:
        await crud.record_admin_audit(
            db,
            action="UPDATE",
            entity_type="specialist_guidance",
            entity_id=speciality_name,
            details={"steps_count": len(res["guidance"]["steps"])},
        )
        await db.commit()
    return res


@router.get("/doctors/general")
async def admin_list_general(
    request: Request,
    issue_name: str | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    mcp_client = request.app.state.mcp_client
    try:
        return await mcp_client.list_all_general_physicians(
            issue_name=issue_name, search=search, page=page, page_size=page_size
        )
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc


@router.post("/doctors/general", status_code=status.HTTP_201_CREATED)
async def admin_add_general(
    request: Request, payload: GeneralPhysicianPayload
) -> dict[str, Any]:
    mcp_client = request.app.state.mcp_client
    db_manager = request.app.state.db_manager
    try:
        res = await mcp_client.add_general_physician(
            payload.issue_name, payload.doctor_name
        )
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=res.get("error", "Failed to add general physician."),
        )
    async with db_manager.session_factory() as db:
        await crud.record_admin_audit(
            db,
            action="CREATE",
            entity_type="general_physician",
            entity_id=str(res["doctor"]["id"]),
            details=res["doctor"],
        )
        await db.commit()
    return res


@router.put("/doctors/general/{row_id}")
async def admin_update_general(
    request: Request, row_id: int, payload: GeneralPhysicianPayload
) -> dict[str, Any]:
    mcp_client = request.app.state.mcp_client
    db_manager = request.app.state.db_manager
    try:
        res = await mcp_client.update_general_physician(
            row_id, payload.issue_name, payload.doctor_name
        )
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    if not res.get("success"):
        code = (
            status.HTTP_404_NOT_FOUND
            if "not found" in res.get("error", "").lower()
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code, detail=res.get("error", "Update failed."))
    async with db_manager.session_factory() as db:
        await crud.record_admin_audit(
            db,
            action="UPDATE",
            entity_type="general_physician",
            entity_id=str(row_id),
            details=res["doctor"],
        )
        await db.commit()
    return res


@router.delete("/doctors/general/{row_id}")
async def admin_delete_general(request: Request, row_id: int) -> dict[str, Any]:
    mcp_client = request.app.state.mcp_client
    db_manager = request.app.state.db_manager
    try:
        res = await mcp_client.delete_general_physician(row_id)
    except MCPServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    if not res.get("success"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=res.get("error", "General physician not found."),
        )
    async with db_manager.session_factory() as db:
        await crud.record_admin_audit(
            db,
            action="DELETE",
            entity_type="general_physician",
            entity_id=str(row_id),
            details=res.get("deleted") or {},
        )
        await db.commit()
    return res


# --- AI Usage Telemetry & Audit Logs ---


@router.get("/logs")
async def admin_list_ai_logs(
    request: Request,
    intent: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    emergency_only: bool = Query(default=False),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    async with db_manager.session_factory() as db:
        res = await crud.list_ai_usage_logs(
            db,
            intent=intent,
            provider=provider,
            emergency_only=emergency_only,
            search=search,
            page=page,
            page_size=page_size,
        )
    return {
        "items": [AIUsageLogOut.model_validate(item).model_dump() for item in res["items"]],
        "total": res["total"],
        "page": res["page"],
        "page_size": res["page_size"],
    }


@router.get("/logs/export.csv")
async def admin_export_ai_logs_csv(
    request: Request,
    intent: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    emergency_only: bool = Query(default=False),
    search: str | None = Query(default=None),
) -> StreamingResponse:
    db_manager = request.app.state.db_manager
    async with db_manager.session_factory() as db:
        res = await crud.list_ai_usage_logs(
            db,
            intent=intent,
            provider=provider,
            emergency_only=emergency_only,
            search=search,
            page=1,
            page_size=500,
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "log_id",
            "session_id",
            "patient_name",
            "llm_provider",
            "llm_model",
            "agent_route",
            "intent_classified",
            "speciality_or_issue",
            "mcp_server_used",
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "estimated_cost_usd",
            "latency_ms",
            "emergency_flag",
            "created_at",
        ]
    )
    for item in res["items"]:
        writer.writerow(
            [
                item.log_id,
                item.session_id,
                item.patient_name or "",
                item.llm_provider,
                item.llm_model,
                item.agent_route,
                item.intent_classified,
                item.speciality_or_issue or "",
                item.mcp_server_used or "",
                item.prompt_tokens,
                item.completion_tokens,
                item.total_tokens,
                item.estimated_cost_usd,
                item.latency_ms,
                item.emergency_flag,
                item.created_at.isoformat(),
            ]
        )

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="hospital_ai_usage_logs.csv"'
        },
    )


@router.get("/audit-trail")
async def admin_audit_trail(
    request: Request,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    db_manager = request.app.state.db_manager
    async with db_manager.session_factory() as db:
        res = await crud.list_admin_audit_logs(db, page=page, page_size=page_size)
    return {
        "items": [AdminAuditOut.model_validate(item).model_dump() for item in res["items"]],
        "total": res["total"],
        "page": res["page"],
        "page_size": res["page_size"],
    }


@router.get("/diagnostics/permissions")
async def admin_permission_diagnostics(
    request: Request,
    limit: int = Query(default=25, ge=1, le=200),
) -> dict[str, Any]:
    """Staff-only view of the AI Permission Matrix and recent denied/restricted permission events."""
    db_manager = request.app.state.db_manager
    async with db_manager.session_factory() as db:
        res = await crud.list_admin_audit_logs(db, page=1, page_size=200)
    permission_events = [
        AdminAuditOut.model_validate(item).model_dump()
        for item in res["items"]
        if item.entity_type == "tool_permission"
    ][:limit]
    return {
        "permission_matrix": serialize_permission_matrix(),
        "recent_permission_events": permission_events,
    }
