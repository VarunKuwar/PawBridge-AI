import React, { useEffect, useState } from "react";
import { Check, Plus, X } from "lucide-react";
import { api } from "../api";
import type {
  AdopterApplication,
  AppointmentRecord,
  EscalationRecord,
  FaultInjectionState,
  Pet,
} from "../types";

interface ShelterAdminDashboardProps {
  refreshSignal: number;
  onDataMutated: () => void;
}

export const ShelterAdminDashboard: React.FC<ShelterAdminDashboardProps> = ({
  refreshSignal,
  onDataMutated,
}) => {
  const [pets, setPets] = useState<Pet[]>([]);
  const [appointments, setAppointments] = useState<AppointmentRecord[]>([]);
  const [applications, setApplications] = useState<AdopterApplication[]>([]);
  const [escalations, setEscalations] = useState<EscalationRecord[]>([]);
  const [faults, setFaults] = useState<FaultInjectionState>({
    simulate_api_timeout: false,
    simulate_timeout_seconds: 5.5,
    simulate_slot_conflict: false,
    simulate_transfer_failure: false,
  });
  const [banner, setBanner] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // Add Pet form
  const [newName, setNewName] = useState("");
  const [newSpecies, setNewSpecies] = useState<"dog" | "cat">("dog");
  const [newBreed, setNewBreed] = useState("");
  const [newAge, setNewAge] = useState(12);
  const [newSize, setNewSize] = useState<"small" | "medium" | "large">("small");
  const [newTemperament, setNewTemperament] = useState("Friendly, social, house-trained");
  const [newMedical, setNewMedical] = useState("Core vaccines up to date; microchipped.");

  const loadAll = async () => {
    const [petsRes, adminRes] = await Promise.all([api.getPets({ status: "all" }), api.getAdminOverview()]);
    setPets(petsRes.pets);
    setAppointments((adminRes.appointments as AppointmentRecord[]) || []);
    setApplications((adminRes.applications as AdopterApplication[]) || []);
    setEscalations((adminRes.escalations as EscalationRecord[]) || []);
    setFaults(adminRes.fault_injection);
  };

  useEffect(() => {
    loadAll();
  }, [refreshSignal]);

  const toggleFault = async (key: keyof FaultInjectionState, value: boolean) => {
    const updated = await api.updateFaultInjection({ [key]: value });
    setFaults(updated);
    setBanner({
      type: "ok",
      text: `Fault injection updated: ${key} = ${String(value)}`,
    });
  };

  const handleApplicationAction = async (appId: number, status: "approved" | "rejected" | "under_review") => {
    setBanner(null);
    const res = await api.updateApplicationStatus(appId, status);
    if (res.status === "OK") {
      setBanner({ type: "ok", text: `Application #${appId} updated to ${status}.` });
      onDataMutated();
      loadAll();
    } else {
      setBanner({ type: "err", text: res.message || res.status });
    }
  };

  const handleToggleVaccinated = async (pet: Pet) => {
    await api.updatePet(pet.id, {
      vaccinated: !pet.vaccinated,
      medical_notes: !pet.vaccinated
        ? `${pet.medical_notes} [Updated: Core vaccination completed]`
        : pet.medical_notes,
    });
    onDataMutated();
    loadAll();
  };

  const handleCreatePet = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || !newBreed.trim()) return;
    const res = await api.createPet({
      name: newName.trim(),
      species: newSpecies,
      breed: newBreed.trim(),
      age_months: Number(newAge),
      size: newSize,
      temperament: newTemperament,
      vaccinated: true,
      medical_notes: newMedical,
      shelter_id: 1,
      status: "available",
      photo_url:
        newSpecies === "dog"
          ? "https://images.unsplash.com/photo-1561037404-61cd46aa615b?auto=format&fit=crop&w=600&q=80"
          : "https://images.unsplash.com/photo-1519052537078-e6302a4968d4?auto=format&fit=crop&w=600&q=80",
    });
    if (res.status === "OK") {
      setNewName("");
      setNewBreed("");
      setBanner({ type: "ok", text: `Added ${res.pet?.name} to the shelter catalog.` });
      onDataMutated();
      loadAll();
    }
  };

  return (
    <div className="space-y-8">
      <div className="border-b border-[#E6E0D6] pb-6">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
          Shelter Operations
        </p>
        <h1 className="mt-1 font-display text-3xl font-medium text-[#1E1B18]">
          Shelter &amp; Admin Workspace
        </h1>
      </div>

      {banner && (
        <div
          className={`rounded-lg border px-4 py-3 text-xs font-medium ${
            banner.type === "ok"
              ? "border-[#3F6A52]/30 bg-[#EAF2ED] text-[#3F6A52]"
              : "border-[#B53D3D]/30 bg-[#FBECEC] text-[#B53D3D]"
          }`}
        >
          {banner.text}
        </div>
      )}

      {/* Clearly Separated Demo Fault Injection Bar */}
      <section className="rounded-xl border border-[#B53D3D]/30 bg-[#FFFFFF] p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[#B53D3D]">
              Demo Fault Injection
            </h2>
            <p className="mt-1 text-xs text-[#686158]">
              Simulate backend timeouts, slot race conditions, or coordinator transfer failures during live judging.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          {[
            {
              key: "simulate_api_timeout" as const,
              label: "simulate_api_timeout",
              desc: "Forces >4s backend delay to test graceful 504 timeout recovery.",
              active: faults.simulate_api_timeout,
            },
            {
              key: "simulate_slot_conflict" as const,
              label: "simulate_slot_conflict",
              desc: "Simulates race-condition booking collision right before commit.",
              active: faults.simulate_slot_conflict,
            },
            {
              key: "simulate_transfer_failure" as const,
              label: "simulate_transfer_failure",
              desc: "Simulates unavailable human coordinator and queues callback ticket.",
              active: faults.simulate_transfer_failure,
            },
          ].map((item) => (
            <button
              key={item.key}
              onClick={() => toggleFault(item.key, !item.active)}
              className={`flex flex-col items-start rounded-lg border p-4 text-left transition-colors duration-150 ${
                item.active
                  ? "border-[#B53D3D] bg-[#FBECEC]"
                  : "border-[#E6E0D6] bg-[#FAF8F5] hover:border-[#CFC6B8]"
              }`}
            >
              <div className="flex w-full items-center justify-between gap-2">
                <code className="font-mono-tabular text-xs font-semibold text-[#1E1B18]">
                  {item.label}
                </code>
                <span
                  className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[10px] font-semibold uppercase ${
                    item.active
                      ? "bg-[#B53D3D] text-white"
                      : "border border-[#E6E0D6] bg-[#FFFFFF] text-[#686158]"
                  }`}
                >
                  {item.active ? "Active" : "Off"}
                </span>
              </div>
              <p className="mt-2 text-xs text-[#686158]">{item.desc}</p>
            </button>
          ))}
        </div>
      </section>

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        {/* Adoption Applications Table */}
        <section className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] lg:col-span-7 overflow-hidden">
          <div className="border-b border-[#E6E0D6] bg-[#F2EFE9] px-6 py-3.5">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
              Adoption Applications ({applications.length}) · Conflict-Protected Approval
            </h3>
          </div>
          <div className="divide-y divide-[#E6E0D6]">
            {applications.map((app) => {
              const dotColor =
                app.status === "approved"
                  ? "bg-[#3F6A52]"
                  : app.status === "rejected"
                  ? "bg-[#B53D3D]"
                  : "bg-[#B47420]";
              return (
                <div
                  key={app.id}
                  className="flex min-h-14 flex-wrap items-center justify-between gap-3 px-6 py-3 text-xs"
                >
                  <div>
                    <div className="font-medium text-[#1E1B18]">
                      <span className="font-mono-tabular text-[#686158]">#{app.id}</span> · {app.adopter_name} →{" "}
                      <span className="font-semibold">{app.pet_name}</span>
                    </div>
                    <div className="mt-0.5 flex items-center gap-2 text-[11px] text-[#686158]">
                      <span>{app.home_type}</span>
                      <span>·</span>
                      <span className="inline-flex items-center gap-1 capitalize">
                        <span className={`h-1.5 w-1.5 rounded-full ${dotColor}`} />
                        {app.status}
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => handleApplicationAction(app.id, "approved")}
                      className="inline-flex items-center gap-1 rounded-lg bg-[#3F6A52] px-3 py-1.5 text-[11px] font-semibold text-white transition-colors duration-150 hover:bg-[#325642]"
                    >
                      <Check className="h-3 w-3" /> Approve
                    </button>
                    <button
                      onClick={() => handleApplicationAction(app.id, "rejected")}
                      className="inline-flex items-center gap-1 rounded-lg border border-[#E6E0D6] bg-[#FFFFFF] px-3 py-1.5 text-[11px] font-semibold text-[#B53D3D] transition-colors duration-150 hover:border-[#B53D3D]/50 hover:bg-[#FBECEC]"
                    >
                      <X className="h-3 w-3" /> Reject
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Add Pet Profile */}
        <form
          onSubmit={handleCreatePet}
          className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-6 lg:col-span-5 space-y-4"
        >
          <h3 className="flex items-center gap-2 font-display text-lg font-medium text-[#1E1B18]">
            <Plus className="h-4 w-4 text-[#C45732]" /> Add Pet Profile
          </h3>
          <div className="grid grid-cols-2 gap-3">
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Pet Name (e.g., Oreo)"
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
              required
            />
            <select
              value={newSpecies}
              onChange={(e) => setNewSpecies(e.target.value as "dog" | "cat")}
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
            >
              <option value="dog">Dog</option>
              <option value="cat">Cat</option>
            </select>
            <input
              value={newBreed}
              onChange={(e) => setNewBreed(e.target.value)}
              placeholder="Breed"
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
              required
            />
            <select
              value={newSize}
              onChange={(e) => setNewSize(e.target.value as "small" | "medium" | "large")}
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
            >
              <option value="small">Small</option>
              <option value="medium">Medium</option>
              <option value="large">Large</option>
            </select>
            <input
              type="number"
              min={1}
              value={newAge}
              onChange={(e) => setNewAge(Number(e.target.value))}
              placeholder="Age (months)"
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
            />
            <input
              value={newTemperament}
              onChange={(e) => setNewTemperament(e.target.value)}
              placeholder="Temperament"
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
            />
          </div>
          <input
            value={newMedical}
            onChange={(e) => setNewMedical(e.target.value)}
            placeholder="Medical & vaccination notes"
            className="w-full rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
          />
          <button
            type="submit"
            className="w-full rounded-lg bg-[#C45732] py-2.5 text-xs font-semibold text-white transition-colors duration-150 hover:bg-[#A84625]"
          >
            Publish to Central Catalog
          </button>
        </form>
      </div>

      {/* Live Visit Bookings & Escalations */}
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-2">
        <section className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] overflow-hidden">
          <div className="border-b border-[#E6E0D6] bg-[#F2EFE9] px-6 py-3.5">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
              Live Visit Bookings ({appointments.length})
            </h3>
          </div>
          <div className="max-h-72 overflow-y-auto divide-y divide-[#E6E0D6]">
            {appointments.map((a) => (
              <div key={a.id} className="flex h-12 items-center justify-between px-6 text-xs">
                <div className="truncate pr-3">
                  <span className="font-mono-tabular font-semibold text-[#C45732]">
                    {a.booking_code}
                  </span>{" "}
                  · {a.adopter_name} → <span className="font-medium text-[#1E1B18]">{a.pet_name}</span>
                  <span className="font-mono-tabular ml-2 text-[11px] text-[#686158]">
                    {a.start_time}
                  </span>
                </div>
                <span className="inline-flex items-center gap-1.5 text-[11px] capitalize text-[#686158]">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      a.status === "confirmed" ? "bg-[#3F6A52]" : "bg-[#686158]"
                    }`}
                  />
                  {a.status}
                </span>
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] overflow-hidden">
          <div className="border-b border-[#E6E0D6] bg-[#F2EFE9] px-6 py-3.5">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
              Human Handoffs &amp; Callback Queue ({escalations.length})
            </h3>
          </div>
          <div className="max-h-72 overflow-y-auto divide-y divide-[#E6E0D6]">
            {escalations.map((e) => (
              <div key={e.id} className="px-6 py-3.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono-tabular font-semibold text-[#1E1B18]">{e.ticket_id}</span>
                  <span
                    className={`rounded-md px-2 py-0.5 text-[10px] font-semibold uppercase ${
                      e.transfer_status === "transferred"
                        ? "bg-[#EAF2ED] text-[#3F6A52]"
                        : "bg-[#FAF2E6] text-[#B47420]"
                    }`}
                  >
                    {e.transfer_status}
                  </span>
                </div>
                <p className="mt-1.5 whitespace-pre-line text-[11px] text-[#686158] leading-relaxed">
                  {e.summary}
                </p>
              </div>
            ))}
          </div>
        </section>
      </div>

      {/* Vaccination Records Quick-Toggle */}
      <section className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-6">
        <h3 className="mb-4 text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
          Vaccination Records Quick-Toggle
        </h3>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
          {pets.map((p) => (
            <div
              key={p.id}
              className="flex items-center justify-between rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3.5 py-2.5 text-xs"
            >
              <div>
                <div className="font-medium text-[#1E1B18]">{p.name}</div>
                <div className="text-[11px] text-[#686158]">{p.breed}</div>
              </div>
              <button
                onClick={() => handleToggleVaccinated(p)}
                className={`rounded-md px-2.5 py-1 text-[10px] font-semibold transition-colors duration-150 ${
                  p.vaccinated
                    ? "bg-[#EAF2ED] text-[#3F6A52]"
                    : "bg-[#FAF2E6] text-[#B47420]"
                }`}
              >
                {p.vaccinated ? "Vaccinated" : "Needs Booster"}
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
};
