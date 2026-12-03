"""SQLAlchemy ORM models matching the PawBridge AI schema."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Shelter(Base):
    __tablename__ = "shelters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    visiting_hours: Mapped[str] = mapped_column(String(120), nullable=False)

    pets: Mapped[list["Pet"]] = relationship("Pet", back_populates="shelter")
    visit_slots: Mapped[list["VisitSlot"]] = relationship("VisitSlot", back_populates="shelter")


class Pet(Base):
    __tablename__ = "pets"
    __table_args__ = (
        CheckConstraint("status IN ('available', 'pending', 'adopted')", name="ck_pet_status"),
        CheckConstraint("size IN ('small', 'medium', 'large')", name="ck_pet_size"),
        CheckConstraint("species IN ('dog', 'cat')", name="ck_pet_species"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    species: Mapped[str] = mapped_column(String(32), nullable=False)
    breed: Mapped[str] = mapped_column(String(100), nullable=False)
    age_months: Mapped[int] = mapped_column(Integer, nullable=False)
    size: Mapped[str] = mapped_column(String(24), nullable=False)
    temperament: Mapped[str] = mapped_column(String(200), nullable=False)
    vaccinated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    medical_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    shelter_id: Mapped[int] = mapped_column(ForeignKey("shelters.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="available")
    photo_url: Mapped[str] = mapped_column(String(500), nullable=False, default="")

    shelter: Mapped["Shelter"] = relationship("Shelter", back_populates="pets")
    visit_slots: Mapped[list["VisitSlot"]] = relationship("VisitSlot", back_populates="pet")
    applications: Mapped[list["AdoptionApplication"]] = relationship(
        "AdoptionApplication", back_populates="pet"
    )


class Adopter(Base):
    __tablename__ = "adopters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    email: Mapped[str] = mapped_column(String(120), nullable=False)
    verification_pin_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    verified_status: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    appointments: Mapped[list["Appointment"]] = relationship("Appointment", back_populates="adopter")
    applications: Mapped[list["AdoptionApplication"]] = relationship(
        "AdoptionApplication", back_populates="adopter"
    )


class VisitSlot(Base):
    __tablename__ = "visit_slots"
    __table_args__ = (
        UniqueConstraint("shelter_id", "pet_id", "start_time", name="uq_slot_shelter_pet_start"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    shelter_id: Mapped[int] = mapped_column(ForeignKey("shelters.id"), nullable=False)
    pet_id: Mapped[int] = mapped_column(ForeignKey("pets.id"), nullable=False)
    start_time: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    end_time: Mapped[str] = mapped_column(String(40), nullable=False)
    is_booked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    shelter: Mapped["Shelter"] = relationship("Shelter", back_populates="visit_slots")
    pet: Mapped["Pet"] = relationship("Pet", back_populates="visit_slots")
    appointments: Mapped[list["Appointment"]] = relationship("Appointment", back_populates="slot")


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint("status IN ('confirmed', 'rescheduled', 'cancelled')", name="ck_appt_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    booking_code: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)
    adopter_id: Mapped[int] = mapped_column(ForeignKey("adopters.id"), nullable=False)
    pet_id: Mapped[int] = mapped_column(ForeignKey("pets.id"), nullable=False)
    slot_id: Mapped[int] = mapped_column(ForeignKey("visit_slots.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="confirmed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    adopter: Mapped["Adopter"] = relationship("Adopter", back_populates="appointments")
    pet: Mapped["Pet"] = relationship("Pet")
    slot: Mapped["VisitSlot"] = relationship("VisitSlot", back_populates="appointments")


class AdoptionApplication(Base):
    __tablename__ = "adoption_applications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('submitted', 'under_review', 'approved', 'rejected')",
            name="ck_app_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    adopter_id: Mapped[int] = mapped_column(ForeignKey("adopters.id"), nullable=False)
    pet_id: Mapped[int] = mapped_column(ForeignKey("pets.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="submitted")
    home_type: Mapped[str] = mapped_column(String(60), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    adopter: Mapped["Adopter"] = relationship("Adopter", back_populates="applications")
    pet: Mapped["Pet"] = relationship("Pet", back_populates="applications")


class CallLog(Base):
    __tablename__ = "call_logs"
    __table_args__ = (
        CheckConstraint("outcome IN ('resolved', 'escalated', 'failed')", name="ck_call_outcome"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    transcript_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    intent: Mapped[str] = mapped_column(String(80), nullable=False, default="general")
    outcome: Mapped[str] = mapped_column(String(24), nullable=False, default="resolved")
    p95_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    stt_seconds: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    llm_tokens_in: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    llm_tokens_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tts_chars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    model_route_log: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    escalations: Mapped[list["Escalation"]] = relationship("Escalation", back_populates="call_log")


class Escalation(Base):
    __tablename__ = "escalations"
    __table_args__ = (
        CheckConstraint("transfer_status IN ('transferred', 'callback_queued')", name="ck_transfer_status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    call_log_id: Mapped[int | None] = mapped_column(ForeignKey("call_logs.id"), nullable=True)
    adopter_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    transfer_status: Mapped[str] = mapped_column(String(24), nullable=False)
    ticket_id: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    urgency: Mapped[str] = mapped_column(String(24), nullable=False, default="normal")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    call_log: Mapped["CallLog | None"] = relationship("CallLog", back_populates="escalations")


class ImprovementProposal(Base):
    __tablename__ = "improvement_proposals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_approval', 'deployed', 'rolled_back')",
            name="ck_improvement_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cluster_theme: Mapped[str] = mapped_column(String(200), nullable=False)
    failed_call_ids: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    proposed_kb_addition: Mapped[str] = mapped_column(Text, nullable=False)
    generated_test_case: Mapped[str] = mapped_column(Text, nullable=False)
    validation_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending_approval")
    previous_kb_snapshot: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
