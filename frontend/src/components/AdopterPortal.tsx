import React, { useEffect, useState } from "react";
import { Calendar, FileText, MapPin, ShieldCheck, Stethoscope, X } from "lucide-react";
import { api } from "../api";
import type { AdopterApplication, AppointmentRecord, Pet, VisitSlot } from "../types";
import { VoiceWidget } from "./VoiceWidget";

interface AdopterPortalProps {
  refreshSignal: number;
  onDataMutated: () => void;
  onVoiceActivityChange?: (active: boolean) => void;
}

export const AdopterPortal: React.FC<AdopterPortalProps> = ({
  refreshSignal,
  onDataMutated,
  onVoiceActivityChange,
}) => {
  const [pets, setPets] = useState<Pet[]>([]);
  const [species, setSpecies] = useState<string>("");
  const [size, setSize] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [locationFilter, setLocationFilter] = useState<string>("");
  const [breedSearch, setBreedSearch] = useState<string>("");
  const [vaccinatedOnly, setVaccinatedOnly] = useState<boolean>(false);
  const [maxAge, setMaxAge] = useState<string>("");

  const [selectedPet, setSelectedPet] = useState<Pet | null>(null);
  const [petSlots, setPetSlots] = useState<VisitSlot[]>([]);

  // Adopter verification & status tracker
  const [phone, setPhone] = useState("+919820111001");
  const [pin, setPin] = useState("1234");
  const [sessionToken, setSessionToken] = useState<string | null>(null);
  const [adopterName, setAdopterName] = useState<string>("");
  const [authMsg, setAuthMsg] = useState<string>("");
  const [myApps, setMyApps] = useState<AdopterApplication[]>([]);
  const [myAppts, setMyAppts] = useState<AppointmentRecord[]>([]);

  // Modal booking & application states
  const [homeType, setHomeType] = useState("2BHK Apartment with netted balcony");
  const [appNotes, setAppNotes] = useState("");
  const [actionBanner, setActionBanner] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const loadPets = async () => {
    const params: Record<string, string> = { status: statusFilter };
    if (species) params.species = species;
    if (size) params.size = size;
    if (locationFilter) params.location = locationFilter;
    if (breedSearch) params.breed = breedSearch;
    if (vaccinatedOnly) params.vaccinated_only = "true";
    if (maxAge) params.max_age = maxAge;
    const res = await api.getPets(params);
    setPets(res.pets);
  };

  const loadAdopterRecords = async (tok: string) => {
    const res = await api.getAdopterStatus(tok);
    if (res.status === "OK") {
      setMyApps((res.applications as AdopterApplication[]) || []);
      setMyAppts((res.appointments as AppointmentRecord[]) || []);
    }
  };

  useEffect(() => {
    loadPets();
  }, [species, size, statusFilter, locationFilter, breedSearch, vaccinatedOnly, maxAge, refreshSignal]);

  useEffect(() => {
    if (sessionToken) {
      loadAdopterRecords(sessionToken);
    }
  }, [sessionToken, refreshSignal]);

  const openPetDetail = async (pet: Pet) => {
    setSelectedPet(pet);
    setActionBanner(null);
    const res = await api.getSlots(pet.id);
    setPetSlots(res.slots);
  };

  const handleVerify = async () => {
    setAuthMsg("");
    const res = await api.verifyAdopter(phone, pin);
    if (res.verified && res.session_auth_token) {
      setSessionToken(res.session_auth_token);
      setAdopterName(res.adopter?.full_name || "");
      setAuthMsg(`Verified as ${res.adopter?.full_name}`);
    } else {
      setAuthMsg(res.message || "Invalid phone or PIN");
    }
  };

  const handleBookSlot = async (slotId: number) => {
    if (!selectedPet) return;
    if (!sessionToken) {
      setActionBanner({ type: "err", text: "Please verify your phone + 4-digit PIN first to book a visit." });
      return;
    }
    try {
      const res = await api.bookVisit(sessionToken, selectedPet.id, slotId);
      if (res.status === "CONFIRMED") {
        setActionBanner({ type: "ok", text: `Visit confirmed. Booking code: ${res.booking_code}` });
        const updatedSlots = await api.getSlots(selectedPet.id);
        setPetSlots(updatedSlots.slots);
        onDataMutated();
      } else {
        const alts = res.alternatives?.map((a) => `Slot #${a.id} (${a.start_time})`).join(", ");
        setActionBanner({
          type: "err",
          text: `${res.message || res.status}${alts ? ` — Alternatives: ${alts}` : ""}`,
        });
      }
    } catch (e) {
      setActionBanner({ type: "err", text: (e as Error).message });
    }
  };

  const handleApply = async () => {
    if (!selectedPet) return;
    if (!sessionToken) {
      setActionBanner({ type: "err", text: "Please verify your phone + 4-digit PIN first to apply." });
      return;
    }
    const res = await api.submitApplication({
      session_auth_token: sessionToken,
      pet_id: selectedPet.id,
      home_type: homeType,
      notes: appNotes,
    });
    if (res.status === "OK") {
      setActionBanner({ type: "ok", text: `Adoption application submitted for ${selectedPet.name}.` });
      setAppNotes("");
      onDataMutated();
    } else {
      setActionBanner({ type: "err", text: res.message || res.status });
    }
  };

  return (
    <div className="space-y-12">
      {/* Left-Aligned Asymmetric Editorial Hero + Filter Strip */}
      <section className="space-y-8 border-b border-[#E6E0D6] pb-10">
        <div className="max-w-2xl space-y-3">
          <p className="text-[11px] font-semibold uppercase tracking-widest text-[#686158]">
            Mumbai &amp; Thane Adoption Network
          </p>
          <h1 className="font-display text-3xl font-medium text-[#1E1B18] sm:text-5xl leading-[1.12]">
            Find a companion. Talk to our shelter concierge.
          </h1>
          <p className="text-base text-[#686158] leading-relaxed">
            Verified health records, live shelter availability, and instant meet-and-greet scheduling across three partner sanctuaries.
          </p>
        </div>

        {/* Tactile Notion/Airbnb-style Filter Strip */}
        <div className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-4">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
            <select
              value={species}
              onChange={(e) => setSpecies(e.target.value)}
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
            >
              <option value="">All species</option>
              <option value="dog">Dogs</option>
              <option value="cat">Cats</option>
            </select>
            <select
              value={size}
              onChange={(e) => setSize(e.target.value)}
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
            >
              <option value="">Any size</option>
              <option value="small">Small</option>
              <option value="medium">Medium</option>
              <option value="large">Large</option>
            </select>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
            >
              <option value="all">All availability</option>
              <option value="available">Available</option>
              <option value="pending">Pending</option>
              <option value="adopted">Adopted</option>
            </select>
            <select
              value={locationFilter}
              onChange={(e) => setLocationFilter(e.target.value)}
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
            >
              <option value="">All shelters</option>
              <option value="Mumbai">Mumbai</option>
              <option value="Bandra">Bandra West</option>
              <option value="Thane">Thane West</option>
            </select>
            <input
              value={breedSearch}
              onChange={(e) => setBreedSearch(e.target.value)}
              placeholder="Breed…"
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] placeholder-[#686158] focus:border-[#C45732] focus:outline-none"
            />
            <input
              type="number"
              value={maxAge}
              onChange={(e) => setMaxAge(e.target.value)}
              placeholder="Max age (mo)"
              className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] placeholder-[#686158] focus:border-[#C45732] focus:outline-none"
            />
            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18]">
              <input
                type="checkbox"
                checked={vaccinatedOnly}
                onChange={(e) => setVaccinatedOnly(e.target.checked)}
                className="accent-[#3F6A52]"
              />
              Vaccinated
            </label>
            <button
              onClick={() => {
                setSpecies("");
                setSize("");
                setStatusFilter("all");
                setLocationFilter("");
                setBreedSearch("");
                setVaccinatedOnly(false);
                setMaxAge("");
              }}
              className="rounded-lg border border-[#E6E0D6] bg-[#F2EFE9] px-3 py-2 text-xs font-medium text-[#686158] transition-colors duration-150 hover:border-[#CFC6B8] hover:text-[#1E1B18]"
            >
              Clear ({pets.length})
            </button>
          </div>
        </div>
      </section>

      {/* Main Split: Pet Catalog + Concierge & Verification Drawer */}
      <div className="grid grid-cols-1 gap-10 xl:grid-cols-12">
        {/* Left 7 cols: Clean Editorial Pet Cards */}
        <div className="xl:col-span-7">
          <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
            {pets.map((pet) => {
              const statusDot =
                pet.status === "available"
                  ? "bg-[#3F6A52]"
                  : pet.status === "pending"
                  ? "bg-[#B47420]"
                  : "bg-[#686158]";

              return (
                <article
                  key={pet.id}
                  onClick={() => openPetDetail(pet)}
                  className="group cursor-pointer rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-4 transition-colors duration-150 hover:border-[#CFC6B8]"
                >
                  <div className="relative aspect-[4/3] w-full overflow-hidden rounded-lg bg-[#F2EFE9]">
                    <img
                      src={pet.photo_url}
                      alt={pet.name}
                      className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-[1.02]"
                    />
                  </div>

                  {/* Quiet Metadata & Max 2 Tags */}
                  <div className="mt-4 space-y-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 text-[11px] font-medium capitalize text-[#686158]">
                        <span className={`h-2 w-2 rounded-full ${statusDot}`} />
                        {pet.status}
                      </span>
                      {pet.vaccinated && (
                        <span className="rounded-md bg-[#EAF2ED] px-2 py-0.5 text-[11px] font-medium text-[#3F6A52]">
                          Vaccinated
                        </span>
                      )}
                    </div>

                    <div>
                      <h3 className="font-display text-xl font-medium text-[#1E1B18]">{pet.name}</h3>
                      <p className="text-xs text-[#686158]">
                        {pet.breed} · {pet.age_months} months · {pet.size}
                      </p>
                    </div>

                    <div className="flex items-center justify-between border-t border-[#E6E0D6] pt-3">
                      <span className="flex items-center gap-1.5 text-xs text-[#686158]">
                        <MapPin className="h-3.5 w-3.5 text-[#686158]" strokeWidth={1.75} />
                        {pet.location}
                      </span>
                      <span className="text-xs font-semibold text-[#C45732] group-hover:text-[#A84625]">
                        Book Visit →
                      </span>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        </div>

        {/* Right 5 cols: Concierge Studio Card + Adopter Identity & Tracker */}
        <div className="space-y-8 xl:col-span-5">
          <VoiceWidget
            sessionToken={sessionToken}
            onVerifiedToken={(tok, name) => {
              setSessionToken(tok);
              setAdopterName(name);
              setAuthMsg(`Verified via Concierge as ${name}`);
            }}
            onDataMutated={onDataMutated}
            onVoiceActivityChange={onVoiceActivityChange}
          />

          {/* Adopter Identity & Status Tracker */}
          <div className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-6 space-y-5">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-2 font-display text-lg font-medium text-[#1E1B18]">
                <ShieldCheck className="h-4 w-4 text-[#3F6A52]" strokeWidth={1.75} />
                Adopter Verification &amp; Tracker
              </h3>
              <span className="font-mono-tabular text-[11px] text-[#686158]">PIN: 1234</span>
            </div>

            <div className="flex flex-wrap gap-2">
              <input
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+919820111001"
                className="font-mono-tabular flex-1 min-w-[140px] rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
              />
              <input
                value={pin}
                onChange={(e) => setPin(e.target.value)}
                placeholder="PIN"
                className="font-mono-tabular w-20 rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
              />
              <button
                onClick={handleVerify}
                className="rounded-lg bg-[#3F6A52] px-4 py-2 text-xs font-semibold text-white transition-colors duration-150 hover:bg-[#325642]"
              >
                Verify
              </button>
            </div>

            {authMsg && <p className="text-xs font-medium text-[#3F6A52]">{authMsg}</p>}

            {sessionToken && (
              <div className="space-y-3 border-t border-[#E6E0D6] pt-4">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
                  Records for {adopterName}
                </div>
                {myAppts.map((a) => (
                  <div
                    key={a.id}
                    className="flex items-center justify-between rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3.5 py-2.5 text-xs"
                  >
                    <div>
                      <span className="font-mono-tabular font-semibold text-[#C45732]">
                        {a.booking_code}
                      </span>{" "}
                      · <span className="font-medium text-[#1E1B18]">{a.pet_name}</span>
                      <div className="font-mono-tabular text-[11px] text-[#686158]">
                        {a.start_time} · {a.shelter_name}
                      </div>
                    </div>
                    <span
                      className={`rounded-md px-2 py-0.5 text-[10px] font-semibold uppercase ${
                        a.status === "confirmed"
                          ? "bg-[#EAF2ED] text-[#3F6A52]"
                          : "bg-[#F2EFE9] text-[#686158]"
                      }`}
                    >
                      {a.status}
                    </span>
                  </div>
                ))}
                {myApps.map((app) => (
                  <div
                    key={app.id}
                    className="flex items-center justify-between rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3.5 py-2.5 text-xs"
                  >
                    <div>
                      <span className="font-medium text-[#1E1B18]">
                        Application #{app.id}: {app.pet_name}
                      </span>
                      <div className="text-[11px] text-[#686158]">{app.home_type}</div>
                    </div>
                    <span className="rounded-md bg-[#FAF2E6] px-2 py-0.5 text-[10px] font-semibold uppercase text-[#B47420]">
                      {app.status}
                    </span>
                  </div>
                ))}
                {myAppts.length === 0 && myApps.length === 0 && (
                  <p className="text-xs text-[#686158]">No visits or applications on file yet.</p>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Pet Detail & Booking Modal */}
      {selectedPet && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#1E1B18]/45 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-[#E6E0D6] bg-[#FFFFFF]">
            <div className="relative aspect-[16/9] w-full bg-[#F2EFE9]">
              <img src={selectedPet.photo_url} alt={selectedPet.name} className="h-full w-full object-cover" />
              <button
                onClick={() => setSelectedPet(null)}
                className="absolute top-3 right-3 rounded-lg border border-[#E6E0D6] bg-[#FFFFFF] p-2 text-[#1E1B18] hover:border-[#CFC6B8]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="p-6 space-y-6">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h2 className="font-display text-2xl font-medium text-[#1E1B18]">
                    {selectedPet.name}
                  </h2>
                  <p className="text-xs text-[#686158] mt-1">
                    {selectedPet.breed} · {selectedPet.age_months} months · {selectedPet.shelter_name}
                  </p>
                  <p className="text-xs text-[#686158]">{selectedPet.shelter_address}</p>
                </div>
                <span className="rounded-md bg-[#F2EFE9] px-2.5 py-1 text-[11px] font-semibold uppercase text-[#1E1B18]">
                  {selectedPet.status}
                </span>
              </div>

              <p className="text-sm text-[#1E1B18] leading-relaxed">{selectedPet.temperament}</p>

              {actionBanner && (
                <div
                  className={`rounded-lg border px-4 py-3 text-xs font-medium ${
                    actionBanner.type === "ok"
                      ? "border-[#3F6A52]/30 bg-[#EAF2ED] text-[#3F6A52]"
                      : "border-[#B53D3D]/30 bg-[#FBECEC] text-[#B53D3D]"
                  }`}
                >
                  {actionBanner.text}
                </div>
              )}

              <div className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] p-4 space-y-1.5">
                <div className="flex items-center gap-2 text-xs font-semibold text-[#3F6A52]">
                  <Stethoscope className="h-4 w-4" strokeWidth={1.75} /> Medical &amp; Vaccination Record
                </div>
                <p className="text-xs text-[#1E1B18]">{selectedPet.medical_notes}</p>
                <p className="text-xs text-[#686158]">
                  Status:{" "}
                  <strong className={selectedPet.vaccinated ? "text-[#3F6A52]" : "text-[#B47420]"}>
                    {selectedPet.vaccinated ? "Core Vaccines Complete" : "Booster Scheduled (Shelter Covered)"}
                  </strong>
                </p>
              </div>

              {/* Visit Slots */}
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#686158]">
                  <Calendar className="h-4 w-4" strokeWidth={1.75} /> Available Meet-and-Greet Slots
                </div>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  {petSlots.map((slot) => (
                    <div
                      key={slot.id}
                      className="flex items-center justify-between rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3.5 py-2.5 text-xs"
                    >
                      <div>
                        <div className="font-mono-tabular font-semibold text-[#1E1B18]">Slot #{slot.id}</div>
                        <div className="font-mono-tabular text-[11px] text-[#686158]">{slot.start_time}</div>
                      </div>
                      <button
                        onClick={() => handleBookSlot(slot.id)}
                        className="rounded-lg bg-[#C45732] px-3 py-1.5 text-[11px] font-semibold text-white transition-colors duration-150 hover:bg-[#A84625]"
                      >
                        Book Visit
                      </button>
                    </div>
                  ))}
                  {petSlots.length === 0 && (
                    <p className="text-xs text-[#686158]">No open slots currently listed for {selectedPet.name}.</p>
                  )}
                </div>
              </div>

              {/* Adoption Application */}
              <div className="space-y-3 border-t border-[#E6E0D6] pt-5">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#686158]">
                  <FileText className="h-4 w-4" strokeWidth={1.75} /> Submit Adoption Application
                </div>
                <input
                  value={homeType}
                  onChange={(e) => setHomeType(e.target.value)}
                  placeholder="Home type (e.g., 2BHK Apartment with netted balcony)"
                  className="w-full rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3.5 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
                />
                <textarea
                  value={appNotes}
                  onChange={(e) => setAppNotes(e.target.value)}
                  rows={2}
                  placeholder="Tell the shelter about your household and pet experience…"
                  className="w-full rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3.5 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
                />
                <button
                  onClick={handleApply}
                  className="rounded-lg bg-[#C45732] px-4 py-2 text-xs font-semibold text-white transition-colors duration-150 hover:bg-[#A84625]"
                >
                  Apply to Adopt {selectedPet.name}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
