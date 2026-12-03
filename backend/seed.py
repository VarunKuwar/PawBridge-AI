"""Deterministic seed script for PawBridge AI database."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from backend.auth import hash_pin
from backend.database import get_db_session, init_db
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


def _day_str(offset_days: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=offset_days)).strftime("%Y-%m-%d")


def seed_database(force_reset: bool = False) -> dict[str, int]:
    """Seed realistic shelters, pets, adopters, visit slots, bookings, and sample call logs."""
    init_db()

    with get_db_session() as db:
        if not force_reset:
            existing_pets = db.scalar(select(func.count(Pet.id))) or 0
            if existing_pets > 0:
                return {"already_seeded": 1, "pets": existing_pets}
        else:
            db.query(Escalation).delete()
            db.query(CallLog).delete()
            db.query(AdoptionApplication).delete()
            db.query(Appointment).delete()
            db.query(VisitSlot).delete()
            db.query(Pet).delete()
            db.query(Adopter).delete()
            db.query(Shelter).delete()
            db.commit()

        # 1. Seed 3 Shelters
        shelters = [
            Shelter(
                name="PawBridge Mumbai Central Shelter",
                city="Mumbai",
                address="14 Dr. Annie Besant Road, Worli, Mumbai 400018",
                phone="+912240011001",
                visiting_hours="10:00 AM - 6:00 PM (Tue-Sun, Closed Mondays)",
            ),
            Shelter(
                name="PawBridge Bandra Paws Sanctuary",
                city="Mumbai",
                address="28 Chapel Road, Bandra West, Mumbai 400050",
                phone="+912240011002",
                visiting_hours="10:30 AM - 6:30 PM (Daily)",
            ),
            Shelter(
                name="PawBridge Thane Rescue Home",
                city="Thane",
                address="9 Ghodbunder Service Road, Thane West 400607",
                phone="+912240011003",
                visiting_hours="9:30 AM - 5:30 PM (Wed-Mon, Closed Tuesdays)",
            ),
        ]
        db.add_all(shelters)
        db.flush()

        # 2. Seed 12 Adoptable Pets (Dogs & Cats)
        pets_data = [
            dict(
                name="Bruno",
                species="dog",
                breed="Indian Pariah (Indie)",
                age_months=8,
                size="small",
                temperament="Playful, gentle with kids, crate-trained",
                vaccinated=True,
                medical_notes="DHPPi + Rabies up to date (2026-10); dewormed; microchipped #IND-401.",
                shelter_id=shelters[0].id,
                status="available",
                photo_url="https://images.unsplash.com/photo-1587300003388-59208cc962cb?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Mochi",
                species="dog",
                breed="Beagle Mix",
                age_months=14,
                size="small",
                temperament="Curious, affectionate, leash-trained, loves treats",
                vaccinated=True,
                medical_notes="Full core vaccines + Kennel Cough; neutered; healthy dental check.",
                shelter_id=shelters[1].id,
                status="available",
                photo_url="https://images.unsplash.com/photo-1505628346881-b72b27e84530?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Simba",
                species="dog",
                breed="Golden Retriever",
                age_months=24,
                size="large",
                temperament="Calm, loyal, friendly with other dogs",
                vaccinated=True,
                medical_notes="Rabies + 9-in-1 booster complete; hip score normal; spayed/neutered.",
                shelter_id=shelters[0].id,
                status="available",
                photo_url="https://images.unsplash.com/photo-1552053831-71594a27632d?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Coco",
                species="dog",
                breed="Cocker Spaniel",
                age_months=10,
                size="small",
                temperament="Cheerful, apartment-friendly, responds to basic commands",
                vaccinated=True,
                medical_notes="Core vaccines complete; ear care routine documented.",
                shelter_id=shelters[2].id,
                status="available",
                photo_url="https://images.unsplash.com/photo-1583511655857-d19b40a7a54e?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Rocky",
                species="dog",
                breed="Labrador Mix",
                age_months=30,
                size="large",
                temperament="Energetic, outdoorsy, great running partner",
                vaccinated=True,
                medical_notes="Vaccinated + tick/flea preventive active; neutered.",
                shelter_id=shelters[1].id,
                status="pending",
                photo_url="https://images.unsplash.com/photo-1543466835-00a7907e9de1?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Kaju",
                species="dog",
                breed="Pomeranian Spitz Mix",
                age_months=18,
                size="small",
                temperament="Alert, cuddly, quiet indoors",
                vaccinated=False,
                medical_notes="First DHPPi given; booster due in 10 days (covered by shelter).",
                shelter_id=shelters[0].id,
                status="available",
                photo_url="https://images.unsplash.com/photo-1517849845537-4d257902454a?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Zorro",
                species="dog",
                breed="German Shepherd Mix",
                age_months=36,
                size="medium",
                temperament="Protective, intelligent, prefers experienced handler",
                vaccinated=True,
                medical_notes="All vaccines complete; obedience assessment passed.",
                shelter_id=shelters[2].id,
                status="adopted",
                photo_url="https://images.unsplash.com/photo-1589941013453-ec89f33b5e95?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Luna",
                species="cat",
                breed="Domestic Shorthair (Calico)",
                age_months=7,
                size="small",
                temperament="Sweet, litter-trained, enjoys window perches",
                vaccinated=True,
                medical_notes="FVRCP + Rabies complete; spayed; FIV/FeLV negative.",
                shelter_id=shelters[1].id,
                status="available",
                photo_url="https://images.unsplash.com/photo-1514888286974-6c03e2ca1dba?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Nori",
                species="cat",
                breed="Bombay Mix",
                age_months=16,
                size="small",
                temperament="Calm, lap cat, great for working professionals",
                vaccinated=True,
                medical_notes="FVRCP + Rabies complete; microchipped; neutered.",
                shelter_id=shelters[0].id,
                status="available",
                photo_url="https://images.unsplash.com/photo-1573865526739-10659fec78a5?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Milo",
                species="cat",
                breed="Orange Tabby",
                age_months=12,
                size="medium",
                temperament="Goofy, social, good with other cats",
                vaccinated=True,
                medical_notes="Vaccinated, dewormed, neutered; healthy weight 4.2 kg.",
                shelter_id=shelters[2].id,
                status="available",
                photo_url="https://images.unsplash.com/photo-1495360010541-f48722b34f7d?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Pebble",
                species="cat",
                breed="Siamese Mix",
                age_months=22,
                size="small",
                temperament="Vocal, smart, bonds closely with adopter",
                vaccinated=False,
                medical_notes="Rabies done; FVRCP annual booster scheduled next week.",
                shelter_id=shelters[1].id,
                status="available",
                photo_url="https://images.unsplash.com/photo-1513245543132-31f507417b26?auto=format&fit=crop&w=600&q=80",
            ),
            dict(
                name="Chai",
                species="cat",
                breed="Indie Ginger Cat",
                age_months=48,
                size="medium",
                temperament="Senior sweetheart, mellow, loves sunny naps",
                vaccinated=True,
                medical_notes="Senior wellness panel normal; vaccinated & spayed.",
                shelter_id=shelters[0].id,
                status="pending",
                photo_url="https://images.unsplash.com/photo-1533738363-b7f5aef12e64?auto=format&fit=crop&w=600&q=80",
            ),
        ]
        pets = [Pet(**pdata) for pdata in pets_data]
        db.add_all(pets)
        db.flush()

        # 3. Seed 5 Registered Adopters (with 4-digit PINs)
        adopters_data = [
            ("Aarav Sharma", "+919820111001", "aarav.sharma@example.com", "1234"),
            ("Priya Nair", "+919820111002", "priya.nair@example.com", "2345"),
            ("Rohan Deshmukh", "+919820111003", "rohan.d@example.com", "3456"),
            ("Meera Kulkarni", "+919820111004", "meera.k@example.com", "4567"),
            ("Kabir Patel", "+919820111005", "kabir.p@example.com", "5678"),
        ]
        adopters = [
            Adopter(
                full_name=name,
                phone=phone,
                email=email,
                verification_pin_hash=hash_pin(pin),
                verified_status=True,
            )
            for name, phone, email, pin in adopters_data
        ]
        db.add_all(adopters)
        db.flush()

        # 4. Seed 18 Visit Slots across tomorrow & next 3 days (including 11:00 AM!)
        d1 = _day_str(1)
        d2 = _day_str(2)
        d3 = _day_str(3)

        slot_specs = [
            # Tomorrow slots (d1)
            (pets[0], f"{d1}T11:00:00", f"{d1}T11:30:00", False),  # Bruno 11:00 AM
            (pets[0], f"{d1}T15:00:00", f"{d1}T15:30:00", False),  # Bruno 3:00 PM
            (pets[1], f"{d1}T11:00:00", f"{d1}T11:30:00", False),  # Mochi 11:00 AM
            (pets[1], f"{d1}T16:00:00", f"{d1}T16:30:00", False),  # Mochi 4:00 PM
            (pets[2], f"{d1}T12:00:00", f"{d1}T12:30:00", True),   # Simba (Booked PAW-1001)
            (pets[2], f"{d1}T14:30:00", f"{d1}T15:00:00", False),  # Simba
            (pets[3], f"{d1}T11:30:00", f"{d1}T12:00:00", False),  # Coco
            (pets[7], f"{d1}T11:00:00", f"{d1}T11:30:00", True),   # Luna (Booked PAW-1002)
            (pets[7], f"{d1}T15:30:00", f"{d1}T16:00:00", False),  # Luna
            (pets[8], f"{d1}T13:00:00", f"{d1}T13:30:00", False),  # Nori
            # Day +2 slots (d2)
            (pets[0], f"{d2}T11:00:00", f"{d2}T11:30:00", False),  # Bruno
            (pets[0], f"{d2}T16:00:00", f"{d2}T16:30:00", False),  # Bruno
            (pets[1], f"{d2}T14:00:00", f"{d2}T14:30:00", False),  # Mochi
            (pets[9], f"{d2}T11:30:00", f"{d2}T12:00:00", True),   # Milo (Booked PAW-1003)
            (pets[9], f"{d2}T16:30:00", f"{d2}T17:00:00", False),  # Milo
            # Day +3 slots (d3)
            (pets[3], f"{d3}T11:00:00", f"{d3}T11:30:00", False),  # Coco
            (pets[5], f"{d3}T12:00:00", f"{d3}T12:30:00", False),  # Kaju
            (pets[10], f"{d3}T15:00:00", f"{d3}T15:30:00", False), # Pebble
        ]
        slots = [
            VisitSlot(
                shelter_id=pet.shelter_id,
                pet_id=pet.id,
                start_time=start_t,
                end_time=end_t,
                is_booked=booked,
                version=1,
            )
            for pet, start_t, end_t, booked in slot_specs
        ]
        db.add_all(slots)
        db.flush()

        # 5. Seed 3 Existing Confirmed Appointments
        appointments = [
            Appointment(
                booking_code="PAW-1001",
                adopter_id=adopters[0].id,  # Aarav
                pet_id=pets[2].id,          # Simba
                slot_id=slots[4].id,
                status="confirmed",
            ),
            Appointment(
                booking_code="PAW-1002",
                adopter_id=adopters[1].id,  # Priya
                pet_id=pets[7].id,          # Luna
                slot_id=slots[7].id,
                status="confirmed",
            ),
            Appointment(
                booking_code="PAW-1003",
                adopter_id=adopters[2].id,  # Rohan
                pet_id=pets[9].id,          # Milo
                slot_id=slots[13].id,
                status="confirmed",
            ),
        ]
        db.add_all(appointments)

        # 6. Seed 4 Adoption Applications
        applications = [
            AdoptionApplication(
                adopter_id=adopters[0].id,
                pet_id=pets[0].id,
                status="under_review",
                home_type="2BHK Apartment with netted balcony",
                notes="First-time dog parent, WFH 4 days a week.",
            ),
            AdoptionApplication(
                adopter_id=adopters[1].id,
                pet_id=pets[4].id,
                status="submitted",
                home_type="Independent House with fenced yard",
                notes="Previously raised two Labradors.",
            ),
            AdoptionApplication(
                adopter_id=adopters[2].id,
                pet_id=pets[6].id,
                status="approved",
                home_type="3BHK Villa",
                notes="Completed home check and adopter orientation.",
            ),
            AdoptionApplication(
                adopter_id=adopters[3].id,
                pet_id=pets[11].id,
                status="submitted",
                home_type="Quiet 1BHK Apartment",
                notes="Looking for a calm senior cat.",
            ),
        ]
        db.add_all(applications)

        # 7. Seed Sample Call Logs (including failed/escalated NO_KB_MATCH calls for Improvement Studio)
        call_logs = [
            CallLog(
                session_id="seed-call-001",
                transcript_json=json.dumps([
                    {"role": "user", "text": "What are your shelter visiting hours and adoption fee for dogs?"},
                    {"role": "assistant", "text": "Mumbai Central is open 10 AM to 6 PM Tuesday to Sunday. The adoption fee for dogs is INR 1,500, covering vaccinations, deworming, and microchipping."},
                ]),
                intent="policy_qa",
                outcome="resolved",
                p95_latency_ms=640.0,
                stt_seconds=4.2,
                llm_tokens_in=410,
                llm_tokens_out=68,
                tts_chars=172,
                total_cost_usd=0.0029,
                model_route_log=json.dumps([
                    {"turn": 1, "complexity": "routine", "model": "gemini-2.5-flash", "latency_ms": 640.0}
                ]),
            ),
            CallLog(
                session_id="seed-call-002",
                transcript_json=json.dumps([
                    {"role": "user", "text": "Can I get an international pet travel health certificate and IATA airline crate clearance from PawBridge?"},
                    {"role": "assistant", "text": "I don't have confirmed shelter policy details on international pet travel health certificates or IATA airline crate clearance. Let me connect you with a human coordinator."},
                ]),
                intent="out_of_kb_travel_certificate",
                outcome="escalated",
                p95_latency_ms=890.0,
                stt_seconds=6.1,
                llm_tokens_in=520,
                llm_tokens_out=82,
                tts_chars=185,
                total_cost_usd=0.0041,
                model_route_log=json.dumps([
                    {
                        "turn": 1,
                        "complexity": "complex",
                        "model": "gemini-2.5-pro",
                        "latency_ms": 890.0,
                        "kb_status": "NO_KB_MATCH",
                        "unanswered_query": "international pet travel health certificate and IATA airline crate clearance",
                    }
                ]),
            ),
            CallLog(
                session_id="seed-call-003",
                transcript_json=json.dumps([
                    {"role": "user", "text": "Do you offer an international pet export NOC or airline fit-to-fly certificate for adopted dogs?"},
                    {"role": "assistant", "text": "I could not find verified policy documentation about international pet export NOC or fit-to-fly certificates in our shelter guide."},
                ]),
                intent="out_of_kb_travel_certificate",
                outcome="failed",
                p95_latency_ms=820.0,
                stt_seconds=5.4,
                llm_tokens_in=480,
                llm_tokens_out=60,
                tts_chars=140,
                total_cost_usd=0.0036,
                model_route_log=json.dumps([
                    {
                        "turn": 1,
                        "complexity": "complex",
                        "model": "gemini-2.5-pro",
                        "latency_ms": 820.0,
                        "kb_status": "NO_KB_MATCH",
                        "unanswered_query": "international pet export NOC or airline fit-to-fly certificate",
                    }
                ]),
            ),
            CallLog(
                session_id="seed-call-004",
                transcript_json=json.dumps([
                    {"role": "user", "text": "Does PawBridge provide a monthly medical stipend if I foster a senior dog?"},
                    {"role": "assistant", "text": "I don't have verified details on senior pet foster monthly stipends in our current policy handbook. I can queue a callback from our foster lead."},
                ]),
                intent="out_of_kb_foster_stipend",
                outcome="escalated",
                p95_latency_ms=780.0,
                stt_seconds=4.9,
                llm_tokens_in=460,
                llm_tokens_out=71,
                tts_chars=158,
                total_cost_usd=0.0033,
                model_route_log=json.dumps([
                    {
                        "turn": 1,
                        "complexity": "routine",
                        "model": "gemini-2.5-flash",
                        "latency_ms": 780.0,
                        "kb_status": "NO_KB_MATCH",
                        "unanswered_query": "monthly medical stipend for fostering a senior dog",
                    }
                ]),
            ),
        ]
        db.add_all(call_logs)
        db.flush()

        escalation = Escalation(
            call_log_id=call_logs[1].id,
            adopter_phone="+919820111004",
            summary="• Adopter inquired about international pet travel health certificate.\n• KB returned NO_KB_MATCH.\n• Needs shelter vet export desk follow-up.",
            transfer_status="callback_queued",
            ticket_id="ESC-9001",
            urgency="normal",
        )
        db.add(escalation)
        db.commit()

        return {
            "shelters": len(shelters),
            "pets": len(pets),
            "adopters": len(adopters),
            "visit_slots": len(slots),
            "appointments": len(appointments),
            "applications": len(applications),
            "call_logs": len(call_logs),
        }


if __name__ == "__main__":
    summary = seed_database(force_reset=True)
    print("Seeded PawBridge AI DB:", summary)
