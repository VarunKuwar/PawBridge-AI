"""Deterministic transactional workflows for PawBridge AI (shared by REST API and FastMCP)."""

from __future__ import annotations

import secrets
import time
from typing import Any

import jwt
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from backend.auth import create_session_token, decode_session_token, normalize_phone, verify_pin
from backend.config import get_fault_state
from backend.database import get_db_session
from backend.db_models import (
    Adopter,
    AdoptionApplication,
    Appointment,
    CallLog,
    Escalation,
    Pet,
    Shelter,
    VisitSlot,
)


def _maybe_inject_timeout(simulate_timeout: bool | None = None) -> None:
    """Block longer than TOOL_TIMEOUT_SECONDS when timeout fault injection is active."""
    flags = get_fault_state()
    active = flags["simulate_api_timeout"] if simulate_timeout is None else simulate_timeout
    if active:
        time.sleep(float(flags["simulate_timeout_seconds"]))


def _should_conflict(simulate_slot_conflict: bool | None = None) -> bool:
    flags = get_fault_state()
    if simulate_slot_conflict is not None:
        return simulate_slot_conflict
    return bool(flags["simulate_slot_conflict"])


def _should_fail_transfer(simulate_transfer_failure: bool | None = None) -> bool:
    flags = get_fault_state()
    if simulate_transfer_failure is not None:
        return simulate_transfer_failure
    return bool(flags["simulate_transfer_failure"])


def _serialize_pet(pet: Pet, shelter: Shelter | None = None) -> dict[str, Any]:
    sh = shelter or pet.shelter
    return {
        "id": pet.id,
        "name": pet.name,
        "species": pet.species,
        "breed": pet.breed,
        "age_months": pet.age_months,
        "size": pet.size,
        "temperament": pet.temperament,
        "vaccinated": pet.vaccinated,
        "medical_notes": pet.medical_notes,
        "shelter_id": pet.shelter_id,
        "shelter_name": sh.name if sh else "",
        "location": sh.city if sh else "",
        "shelter_address": sh.address if sh else "",
        "status": pet.status,
        "photo_url": pet.photo_url,
    }


def _serialize_slot(slot: VisitSlot, pet: Pet | None = None, shelter: Shelter | None = None) -> dict[str, Any]:
    p = pet or slot.pet
    sh = shelter or slot.shelter
    return {
        "id": slot.id,
        "shelter_id": slot.shelter_id,
        "shelter_name": sh.name if sh else "",
        "location": sh.city if sh else "",
        "pet_id": slot.pet_id,
        "pet_name": p.name if p else "",
        "start_time": slot.start_time,
        "end_time": slot.end_time,
        "is_booked": slot.is_booked,
        "version": slot.version,
    }


def _generate_code(prefix: str) -> str:
    return f"{prefix}-{1000 + secrets.randbelow(9000)}"


def _authenticate_token(session_auth_token: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    try:
        claims = decode_session_token(session_auth_token)
        return claims, None
    except jwt.ExpiredSignatureError:
        return None, {
            "status": "UNAUTHORIZED",
            "code": 401,
            "error": "TOKEN_EXPIRED",
            "message": "Your verification session expired. Please verify your phone and 4-digit PIN again.",
        }
    except jwt.PyJWTError:
        return None, {
            "status": "UNAUTHORIZED",
            "code": 401,
            "error": "INVALID_TOKEN",
            "message": "Caller identity is not verified. Please verify your phone number and 4-digit PIN first.",
        }


def search_adoptable_pets(
    *,
    species: str | None = None,
    breed: str | None = None,
    size: str | None = None,
    max_age: int | None = None,
    vaccinated_only: bool = False,
    status: str | None = "available",
    location: str | None = None,
    simulate_timeout: bool | None = None,
) -> dict[str, Any]:
    """Query live pet catalog with structured filters."""
    _maybe_inject_timeout(simulate_timeout)
    with get_db_session() as db:
        stmt = select(Pet, Shelter).join(Shelter, Pet.shelter_id == Shelter.id)
        if status and status.lower() != "all":
            stmt = stmt.where(Pet.status == status.lower())
        if species:
            stmt = stmt.where(Pet.species == species.strip().lower())
        if size:
            stmt = stmt.where(Pet.size == size.strip().lower())
        if max_age is not None:
            stmt = stmt.where(Pet.age_months <= int(max_age))
        if vaccinated_only:
            stmt = stmt.where(Pet.vaccinated.is_(True))
        if breed:
            stmt = stmt.where(Pet.breed.ilike(f"%{breed.strip()}%"))
        if location:
            stmt = stmt.where(
                (Shelter.city.ilike(f"%{location.strip()}%"))
                | (Shelter.name.ilike(f"%{location.strip()}%"))
            )
        stmt = stmt.order_by(Pet.id.asc())
        rows = db.execute(stmt).all()
        pets = [_serialize_pet(pet, shelter) for pet, shelter in rows]
        return {"status": "OK", "count": len(pets), "pets": pets}


def get_pet_detail(pet_id: int) -> dict[str, Any] | None:
    with get_db_session() as db:
        row = db.execute(
            select(Pet, Shelter).join(Shelter, Pet.shelter_id == Shelter.id).where(Pet.id == pet_id)
        ).first()
        if not row:
            return None
        return _serialize_pet(row[0], row[1])


def verify_adopter_identity(
    phone: str,
    pin: str,
    simulate_timeout: bool | None = None,
) -> dict[str, Any]:
    """Verify caller phone + 4-digit PIN and issue a short-lived signed session_auth_token."""
    _maybe_inject_timeout(simulate_timeout)
    norm = normalize_phone(phone)
    with get_db_session() as db:
        adopter = db.scalar(select(Adopter).where(Adopter.phone == norm))
        if not adopter or not verify_pin(pin.strip(), adopter.verification_pin_hash):
            return {
                "verified": False,
                "status": "VERIFICATION_FAILED",
                "message": "Phone number or 4-digit verification PIN is incorrect.",
            }
        token = create_session_token(adopter.id, adopter.phone, adopter.full_name)
        return {
            "verified": True,
            "status": "VERIFIED",
            "session_auth_token": token,
            "adopter": {
                "id": adopter.id,
                "full_name": adopter.full_name,
                "phone": adopter.phone,
                "email": adopter.email,
                "verified_status": adopter.verified_status,
            },
        }


def check_visit_slots(
    pet_id: int | None = None,
    date: str | None = None,
    include_booked: bool = False,
    simulate_timeout: bool | None = None,
) -> dict[str, Any]:
    """List real-time shelter meet-and-greet visit slots."""
    _maybe_inject_timeout(simulate_timeout)
    with get_db_session() as db:
        stmt = (
            select(VisitSlot, Pet, Shelter)
            .join(Pet, VisitSlot.pet_id == Pet.id)
            .join(Shelter, VisitSlot.shelter_id == Shelter.id)
        )
        if pet_id is not None:
            stmt = stmt.where(VisitSlot.pet_id == int(pet_id))
        if date:
            stmt = stmt.where(VisitSlot.start_time.like(f"{date.strip()}%"))
        if not include_booked:
            stmt = stmt.where(VisitSlot.is_booked.is_(False))
        stmt = stmt.order_by(VisitSlot.start_time.asc())
        rows = db.execute(stmt).all()
        slots = [_serialize_slot(slot, pet, shelter) for slot, pet, shelter in rows]
        return {"status": "OK", "count": len(slots), "slots": slots}


def _find_alternative_slots(db, pet_id: int, exclude_slot_id: int, limit: int = 3) -> list[dict[str, Any]]:
    rows = db.execute(
        select(VisitSlot, Pet, Shelter)
        .join(Pet, VisitSlot.pet_id == Pet.id)
        .join(Shelter, VisitSlot.shelter_id == Shelter.id)
        .where(
            VisitSlot.pet_id == pet_id,
            VisitSlot.id != exclude_slot_id,
            VisitSlot.is_booked.is_(False),
        )
        .order_by(VisitSlot.start_time.asc())
        .limit(limit)
    ).all()
    if not rows:
        rows = db.execute(
            select(VisitSlot, Pet, Shelter)
            .join(Pet, VisitSlot.pet_id == Pet.id)
            .join(Shelter, VisitSlot.shelter_id == Shelter.id)
            .where(VisitSlot.id != exclude_slot_id, VisitSlot.is_booked.is_(False))
            .order_by(VisitSlot.start_time.asc())
            .limit(limit)
        ).all()
    return [_serialize_slot(slot, pet, shelter) for slot, pet, shelter in rows]


def book_shelter_visit(
    session_auth_token: str,
    pet_id: int,
    slot_id: int,
    simulate_timeout: bool | None = None,
    simulate_slot_conflict: bool | None = None,
) -> dict[str, Any]:
    """
    Deterministic visit booking with optimistic version check + partial unique DB index.
    Returns CONFIRMED + booking_code ONLY after DB commit succeeds.
    """
    _maybe_inject_timeout(simulate_timeout)
    claims, auth_err = _authenticate_token(session_auth_token)
    if auth_err:
        return auth_err
    adopter_id = int(claims["adopter_id"])

    with get_db_session() as db:
        pet = db.get(Pet, int(pet_id))
        if not pet:
            return {"status": "PET_NOT_FOUND", "code": 404, "message": f"Pet #{pet_id} not found."}
        if pet.status == "adopted":
            return {
                "status": "PET_ALREADY_ADOPTED",
                "code": 409,
                "message": f"{pet.name} has already been adopted.",
            }

        slot = db.get(VisitSlot, int(slot_id))
        if not slot:
            return {"status": "SLOT_NOT_FOUND", "code": 404, "message": f"Visit slot #{slot_id} not found."}
        if slot.pet_id != pet.id:
            return {
                "status": "SLOT_PET_MISMATCH",
                "code": 400,
                "message": f"Slot #{slot_id} is not assigned to {pet.name}.",
            }

        if slot.is_booked or _should_conflict(simulate_slot_conflict):
            alternatives = _find_alternative_slots(db, pet.id, slot.id)
            return {
                "status": "SLOT_UNAVAILABLE",
                "code": 409,
                "reason": "SLOT_CONFLICT_RACE_CONDITION" if not slot.is_booked else "ALREADY_BOOKED",
                "message": (
                    f"Slot #{slot_id} ({slot.start_time}) is unavailable because it was just claimed by another adopter."
                ),
                "alternatives": alternatives,
            }

        # Atomic conditional update using version guard
        res = db.execute(
            update(VisitSlot)
            .where(
                VisitSlot.id == slot.id,
                VisitSlot.is_booked.is_(False),
                VisitSlot.version == slot.version,
            )
            .values(is_booked=True, version=slot.version + 1)
        )
        if res.rowcount != 1:
            db.rollback()
            alternatives = _find_alternative_slots(db, pet.id, slot.id)
            return {
                "status": "SLOT_UNAVAILABLE",
                "code": 409,
                "reason": "CONCURRENT_LOCK_CONTENTION",
                "message": "Another adopter booked that slot concurrently.",
                "alternatives": alternatives,
            }

        booking_code = _generate_code("PAW")
        while db.scalar(select(Appointment.id).where(Appointment.booking_code == booking_code)):
            booking_code = _generate_code("PAW")

        appt = Appointment(
            booking_code=booking_code,
            adopter_id=adopter_id,
            pet_id=pet.id,
            slot_id=slot.id,
            status="confirmed",
        )
        db.add(appt)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            alternatives = _find_alternative_slots(db, pet.id, slot.id)
            return {
                "status": "SLOT_UNAVAILABLE",
                "code": 409,
                "reason": "DB_UNIQUE_CONSTRAINT",
                "message": "Slot is already booked by an active appointment.",
                "alternatives": alternatives,
            }

        db.refresh(appt)
        shelter = db.get(Shelter, slot.shelter_id)
        return {
            "status": "CONFIRMED",
            "code": 200,
            "booking_code": appt.booking_code,
            "appointment": {
                "id": appt.id,
                "booking_code": appt.booking_code,
                "adopter_id": appt.adopter_id,
                "pet_id": pet.id,
                "pet_name": pet.name,
                "slot_id": slot.id,
                "start_time": slot.start_time,
                "end_time": slot.end_time,
                "shelter_name": shelter.name if shelter else "",
                "status": appt.status,
            },
        }


def reschedule_shelter_visit(
    session_auth_token: str,
    booking_code: str,
    new_slot_id: int,
    simulate_timeout: bool | None = None,
    simulate_slot_conflict: bool | None = None,
) -> dict[str, Any]:
    """Reschedule an existing confirmed visit after verifying record ownership."""
    _maybe_inject_timeout(simulate_timeout)
    claims, auth_err = _authenticate_token(session_auth_token)
    if auth_err:
        return auth_err
    adopter_id = int(claims["adopter_id"])
    code_norm = booking_code.strip().upper()

    with get_db_session() as db:
        appt = db.scalar(select(Appointment).where(Appointment.booking_code == code_norm))
        if not appt:
            return {"status": "BOOKING_NOT_FOUND", "code": 404, "message": f"Booking {code_norm} not found."}

        if appt.adopter_id != adopter_id:
            return {
                "status": "UNAUTHORIZED_RECORD_ACCESS",
                "code": 403,
                "message": f"403 UNAUTHORIZED_RECORD_ACCESS: Booking {code_norm} does not belong to your account.",
            }

        if appt.status == "cancelled":
            return {
                "status": "INVALID_STATE",
                "code": 400,
                "message": f"Booking {code_norm} is already cancelled and cannot be rescheduled.",
            }

        new_slot = db.get(VisitSlot, int(new_slot_id))
        if not new_slot:
            return {"status": "SLOT_NOT_FOUND", "code": 404, "message": f"Visit slot #{new_slot_id} not found."}
        if new_slot.pet_id != appt.pet_id:
            return {
                "status": "SLOT_PET_MISMATCH",
                "code": 400,
                "message": "New visit slot must be for the same pet as the existing booking.",
            }

        if new_slot.is_booked or _should_conflict(simulate_slot_conflict):
            alternatives = _find_alternative_slots(db, appt.pet_id, new_slot.id)
            return {
                "status": "SLOT_UNAVAILABLE",
                "code": 409,
                "message": f"Slot #{new_slot_id} is unavailable.",
                "alternatives": alternatives,
            }

        # Claim new slot atomically
        res = db.execute(
            update(VisitSlot)
            .where(
                VisitSlot.id == new_slot.id,
                VisitSlot.is_booked.is_(False),
                VisitSlot.version == new_slot.version,
            )
            .values(is_booked=True, version=new_slot.version + 1)
        )
        if res.rowcount != 1:
            db.rollback()
            alternatives = _find_alternative_slots(db, appt.pet_id, new_slot.id)
            return {
                "status": "SLOT_UNAVAILABLE",
                "code": 409,
                "message": "New slot was just booked concurrently.",
                "alternatives": alternatives,
            }

        old_slot_id = appt.slot_id
        old_slot = db.get(VisitSlot, old_slot_id)
        if old_slot and old_slot.id != new_slot.id:
            old_slot.is_booked = False
            old_slot.version += 1

        appt.slot_id = new_slot.id
        appt.status = "confirmed"

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            alternatives = _find_alternative_slots(db, appt.pet_id, new_slot.id)
            return {
                "status": "SLOT_UNAVAILABLE",
                "code": 409,
                "message": "Failed to lock new slot due to concurrent booking.",
                "alternatives": alternatives,
            }

        pet = db.get(Pet, appt.pet_id)
        shelter = db.get(Shelter, new_slot.shelter_id)
        return {
            "status": "CONFIRMED",
            "code": 200,
            "rescheduled": True,
            "booking_code": appt.booking_code,
            "old_slot_id": old_slot_id,
            "new_slot_id": new_slot.id,
            "appointment": {
                "id": appt.id,
                "booking_code": appt.booking_code,
                "pet_id": appt.pet_id,
                "pet_name": pet.name if pet else "",
                "slot_id": new_slot.id,
                "start_time": new_slot.start_time,
                "end_time": new_slot.end_time,
                "shelter_name": shelter.name if shelter else "",
                "status": "confirmed",
            },
        }


def cancel_shelter_visit(
    session_auth_token: str,
    booking_code: str,
    user_confirmed: bool = False,
    simulate_timeout: bool | None = None,
) -> dict[str, Any]:
    """Cancel a confirmed visit only after ownership verification AND explicit user_confirmed=True."""
    _maybe_inject_timeout(simulate_timeout)
    claims, auth_err = _authenticate_token(session_auth_token)
    if auth_err:
        return auth_err
    adopter_id = int(claims["adopter_id"])
    code_norm = booking_code.strip().upper()

    with get_db_session() as db:
        appt = db.scalar(select(Appointment).where(Appointment.booking_code == code_norm))
        if not appt:
            return {"status": "BOOKING_NOT_FOUND", "code": 404, "message": f"Booking {code_norm} not found."}

        if appt.adopter_id != adopter_id:
            return {
                "status": "UNAUTHORIZED_RECORD_ACCESS",
                "code": 403,
                "message": f"403 UNAUTHORIZED_RECORD_ACCESS: You cannot cancel another adopter's booking ({code_norm}).",
            }

        if not user_confirmed:
            return {
                "status": "CONFIRMATION_REQUIRED",
                "code": 400,
                "message": "Explicit verbal confirmation (user_confirmed=True) is required before cancelling.",
            }

        if appt.status == "cancelled":
            return {
                "status": "ALREADY_CANCELLED",
                "code": 409,
                "message": f"Booking {code_norm} is already cancelled.",
            }

        appt.status = "cancelled"
        slot = db.get(VisitSlot, appt.slot_id)
        if slot:
            slot.is_booked = False
            slot.version += 1

        db.commit()
        return {
            "status": "CANCELLED",
            "code": 200,
            "booking_code": appt.booking_code,
            "freed_slot_id": appt.slot_id,
            "message": f"Visit booking {appt.booking_code} has been cancelled and the slot is released.",
        }


def get_application_status(
    session_auth_token: str,
    simulate_timeout: bool | None = None,
) -> dict[str, Any]:
    """Return ONLY the verified adopter's own adoption applications and visit appointments."""
    _maybe_inject_timeout(simulate_timeout)
    claims, auth_err = _authenticate_token(session_auth_token)
    if auth_err:
        return auth_err
    adopter_id = int(claims["adopter_id"])

    with get_db_session() as db:
        app_rows = db.execute(
            select(AdoptionApplication, Pet)
            .join(Pet, AdoptionApplication.pet_id == Pet.id)
            .where(AdoptionApplication.adopter_id == adopter_id)
            .order_by(AdoptionApplication.updated_at.desc())
        ).all()

        appt_rows = db.execute(
            select(Appointment, Pet, VisitSlot, Shelter)
            .join(Pet, Appointment.pet_id == Pet.id)
            .join(VisitSlot, Appointment.slot_id == VisitSlot.id)
            .join(Shelter, VisitSlot.shelter_id == Shelter.id)
            .where(Appointment.adopter_id == adopter_id)
            .order_by(Appointment.created_at.desc())
        ).all()

        applications = [
            {
                "id": app_row.id,
                "pet_id": pet.id,
                "pet_name": pet.name,
                "species": pet.species,
                "breed": pet.breed,
                "status": app_row.status,
                "home_type": app_row.home_type,
                "notes": app_row.notes,
                "updated_at": app_row.updated_at.isoformat() if app_row.updated_at else "",
            }
            for app_row, pet in app_rows
        ]
        appointments = [
            {
                "id": appt.id,
                "booking_code": appt.booking_code,
                "pet_id": pet.id,
                "pet_name": pet.name,
                "slot_id": slot.id,
                "start_time": slot.start_time,
                "end_time": slot.end_time,
                "shelter_name": shelter.name,
                "status": appt.status,
            }
            for appt, pet, slot, shelter in appt_rows
        ]
        return {
            "status": "OK",
            "code": 200,
            "adopter_id": adopter_id,
            "adopter_name": claims.get("full_name", ""),
            "applications": applications,
            "appointments": appointments,
        }


def _format_three_bullets(summary: str) -> str:
    lines = [ln.strip("•-* \t") for ln in (summary or "").splitlines() if ln.strip()]
    if len(lines) >= 3:
        bullets = lines[:3]
    else:
        parts = [p.strip() for p in summary.replace(";", ".").split(".") if p.strip()]
        bullets = parts[:3]
        while len(bullets) < 3:
            if len(bullets) == 1:
                bullets.append("Caller requested live coordinator assistance.")
            elif len(bullets) == 2:
                bullets.append("Follow up with adopter using verified contact details.")
            else:
                bullets.append("Adoption inquiry escalated from PawBridge Concierge.")
    return "\n".join(f"• {b}" for b in bullets)


def handoff_to_human_coordinator(
    session_id: str,
    caller_phone: str,
    summary: str,
    urgency: str = "normal",
    simulate_transfer_failure: bool | None = None,
    simulate_timeout: bool | None = None,
) -> dict[str, Any]:
    """Attempt live coordinator transfer; on failure/unavailability log priority callback ticket."""
    _maybe_inject_timeout(simulate_timeout)
    norm_phone = normalize_phone(caller_phone) if caller_phone else "unknown"
    bullet_summary = _format_three_bullets(summary)
    failed = _should_fail_transfer(simulate_transfer_failure)

    with get_db_session() as db:
        call_log = db.scalar(
            select(CallLog).where(CallLog.session_id == session_id).order_by(CallLog.id.desc())
        )
        transfer_status = "callback_queued" if failed else "transferred"
        prefix = "CBK" if failed else "ESC"
        ticket_id = _generate_code(prefix)
        while db.scalar(select(Escalation.id).where(Escalation.ticket_id == ticket_id)):
            ticket_id = _generate_code(prefix)

        esc = Escalation(
            call_log_id=call_log.id if call_log else None,
            adopter_phone=norm_phone,
            summary=bullet_summary,
            transfer_status=transfer_status,
            ticket_id=ticket_id,
            urgency=urgency,
        )
        db.add(esc)
        if call_log and call_log.outcome == "resolved":
            call_log.outcome = "escalated"
        db.commit()
        db.refresh(esc)

        if failed:
            return {
                "status": "CALLBACK_QUEUED",
                "code": 200,
                "transfer_status": "callback_queued",
                "ticket_id": ticket_id,
                "urgency": urgency,
                "summary": bullet_summary,
                "message": (
                    f"Live coordinator transfer is unavailable right now. "
                    f"A priority callback ticket ({ticket_id}) has been logged for {norm_phone}."
                ),
            }
        return {
            "status": "TRANSFERRED",
            "code": 200,
            "transfer_status": "transferred",
            "ticket_id": ticket_id,
            "urgency": urgency,
            "summary": bullet_summary,
            "message": f"Transferred to human adoption coordinator with summary (Ref: {ticket_id}).",
        }


# ==============================================================================
# Admin & Shelter Management Workflows
# ==============================================================================

def list_shelters() -> list[dict[str, Any]]:
    with get_db_session() as db:
        rows = db.scalars(select(Shelter).order_by(Shelter.id.asc())).all()
        return [
            {
                "id": s.id,
                "name": s.name,
                "city": s.city,
                "address": s.address,
                "phone": s.phone,
                "visiting_hours": s.visiting_hours,
            }
            for s in rows
        ]


def create_pet(data: dict[str, Any]) -> dict[str, Any]:
    with get_db_session() as db:
        shelter = db.get(Shelter, data["shelter_id"])
        if not shelter:
            return {"status": "SHELTER_NOT_FOUND", "code": 404}
        pet = Pet(**data)
        db.add(pet)
        db.commit()
        db.refresh(pet)
        return {"status": "OK", "code": 201, "pet": _serialize_pet(pet, shelter)}


def update_pet(pet_id: int, updates: dict[str, Any]) -> dict[str, Any]:
    with get_db_session() as db:
        pet = db.get(Pet, pet_id)
        if not pet:
            return {"status": "PET_NOT_FOUND", "code": 404}
        for key, val in updates.items():
            if val is not None and hasattr(pet, key):
                setattr(pet, key, val)
        db.commit()
        db.refresh(pet)
        shelter = db.get(Shelter, pet.shelter_id)
        return {"status": "OK", "code": 200, "pet": _serialize_pet(pet, shelter)}


def create_adoption_application(
    *,
    pet_id: int,
    home_type: str,
    notes: str,
    adopter_id: int | None = None,
    session_auth_token: str | None = None,
    phone: str | None = None,
) -> dict[str, Any]:
    resolved_adopter_id = adopter_id
    if session_auth_token:
        claims, err = _authenticate_token(session_auth_token)
        if err:
            return err
        resolved_adopter_id = int(claims["adopter_id"])

    with get_db_session() as db:
        if resolved_adopter_id is None and phone:
            adopter = db.scalar(select(Adopter).where(Adopter.phone == normalize_phone(phone)))
            if adopter:
                resolved_adopter_id = adopter.id
        if resolved_adopter_id is None:
            return {
                "status": "ADOPTER_REQUIRED",
                "code": 400,
                "message": "Please select or verify an adopter before submitting an application.",
            }
        pet = db.get(Pet, pet_id)
        if not pet:
            return {"status": "PET_NOT_FOUND", "code": 404, "message": "Pet not found."}
        if pet.status == "adopted":
            return {"status": "PET_ALREADY_ADOPTED", "code": 409, "message": f"{pet.name} is already adopted."}

        existing = db.scalar(
            select(AdoptionApplication).where(
                AdoptionApplication.adopter_id == resolved_adopter_id,
                AdoptionApplication.pet_id == pet_id,
                AdoptionApplication.status.in_(["submitted", "under_review", "approved"]),
            )
        )
        if existing:
            return {
                "status": "DUPLICATE_APPLICATION",
                "code": 409,
                "message": f"An active application (#{existing.id}) already exists for {pet.name}.",
            }

        app_obj = AdoptionApplication(
            adopter_id=resolved_adopter_id,
            pet_id=pet_id,
            status="submitted",
            home_type=home_type,
            notes=notes,
        )
        db.add(app_obj)
        db.commit()
        db.refresh(app_obj)
        return {
            "status": "OK",
            "code": 201,
            "application": {
                "id": app_obj.id,
                "adopter_id": app_obj.adopter_id,
                "pet_id": app_obj.pet_id,
                "pet_name": pet.name,
                "status": app_obj.status,
                "home_type": app_obj.home_type,
                "notes": app_obj.notes,
            },
        }


def update_application_status(
    application_id: int,
    new_status: str,
    notes: str | None = None,
) -> dict[str, Any]:
    """Approve/reject/review an application, blocking conflicting approvals for the same pet."""
    with get_db_session() as db:
        app_obj = db.get(AdoptionApplication, application_id)
        if not app_obj:
            return {"status": "APPLICATION_NOT_FOUND", "code": 404}
        pet = db.get(Pet, app_obj.pet_id)

        if new_status == "approved":
            conflict = db.scalar(
                select(AdoptionApplication).where(
                    AdoptionApplication.pet_id == app_obj.pet_id,
                    AdoptionApplication.status == "approved",
                    AdoptionApplication.id != app_obj.id,
                )
            )
            if conflict:
                return {
                    "status": "CONFLICTING_APPROVAL",
                    "code": 409,
                    "message": (
                        f"Cannot approve application #{app_obj.id}: application #{conflict.id} "
                        f"is already approved for {pet.name if pet else 'this pet'}."
                    ),
                }
            if pet:
                pet.status = "pending"

        elif new_status == "rejected" and app_obj.status == "approved":
            if pet and pet.status == "pending":
                pet.status = "available"

        app_obj.status = new_status
        if notes is not None:
            app_obj.notes = notes

        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return {
                "status": "CONFLICTING_APPROVAL",
                "code": 409,
                "message": "Database constraint prevented conflicting approval for the same pet.",
            }
        db.refresh(app_obj)
        return {
            "status": "OK",
            "code": 200,
            "application": {
                "id": app_obj.id,
                "adopter_id": app_obj.adopter_id,
                "pet_id": app_obj.pet_id,
                "status": app_obj.status,
                "home_type": app_obj.home_type,
                "notes": app_obj.notes,
                "pet_status": pet.status if pet else None,
            },
        }


def list_admin_overview() -> dict[str, Any]:
    with get_db_session() as db:
        appt_rows = db.execute(
            select(Appointment, Adopter, Pet, VisitSlot, Shelter)
            .join(Adopter, Appointment.adopter_id == Adopter.id)
            .join(Pet, Appointment.pet_id == Pet.id)
            .join(VisitSlot, Appointment.slot_id == VisitSlot.id)
            .join(Shelter, VisitSlot.shelter_id == Shelter.id)
            .order_by(Appointment.created_at.desc())
        ).all()

        app_rows = db.execute(
            select(AdoptionApplication, Adopter, Pet)
            .join(Adopter, AdoptionApplication.adopter_id == Adopter.id)
            .join(Pet, AdoptionApplication.pet_id == Pet.id)
            .order_by(AdoptionApplication.updated_at.desc())
        ).all()

        escalations = db.scalars(select(Escalation).order_by(Escalation.created_at.desc())).all()

        return {
            "appointments": [
                {
                    "id": appt.id,
                    "booking_code": appt.booking_code,
                    "adopter_name": adopter.full_name,
                    "adopter_phone": adopter.phone,
                    "pet_id": pet.id,
                    "pet_name": pet.name,
                    "slot_id": slot.id,
                    "start_time": slot.start_time,
                    "end_time": slot.end_time,
                    "shelter_name": shelter.name,
                    "status": appt.status,
                }
                for appt, adopter, pet, slot, shelter in appt_rows
            ],
            "applications": [
                {
                    "id": app_obj.id,
                    "adopter_id": adopter.id,
                    "adopter_name": adopter.full_name,
                    "adopter_phone": adopter.phone,
                    "pet_id": pet.id,
                    "pet_name": pet.name,
                    "pet_status": pet.status,
                    "status": app_obj.status,
                    "home_type": app_obj.home_type,
                    "notes": app_obj.notes,
                    "updated_at": app_obj.updated_at.isoformat() if app_obj.updated_at else "",
                }
                for app_obj, adopter, pet in app_rows
            ],
            "escalations": [
                {
                    "id": e.id,
                    "ticket_id": e.ticket_id,
                    "adopter_phone": e.adopter_phone,
                    "summary": e.summary,
                    "transfer_status": e.transfer_status,
                    "urgency": e.urgency,
                    "created_at": e.created_at.isoformat() if e.created_at else "",
                }
                for e in escalations
            ],
        }
