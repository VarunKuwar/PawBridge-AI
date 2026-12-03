import React, { useState } from "react";
import { PawPrint } from "lucide-react";
import { AdopterPortal } from "./components/AdopterPortal";
import { ObservabilityDashboard } from "./components/ObservabilityDashboard";
import { SelfImprovingStudio } from "./components/SelfImprovingStudio";
import { ShelterAdminDashboard } from "./components/ShelterAdminDashboard";

type TabKey = "adopter" | "admin" | "observability" | "studio";

export function App() {
  const [activeTab, setActiveTab] = useState<TabKey>("adopter");
  const [refreshSignal, setRefreshSignal] = useState(0);
  const [voiceActive, setVoiceActive] = useState(false);

  const triggerRefresh = () => setRefreshSignal((n) => n + 1);

  const tabs: { key: TabKey; label: string }[] = [
    { key: "adopter", label: "Adopt" },
    { key: "admin", label: "Shelter & Admin" },
    { key: "observability", label: "Observability" },
    { key: "studio", label: "Self-Improvement" },
  ];

  const handleConciergeClick = () => {
    setActiveTab("adopter");
    setTimeout(() => {
      document.getElementById("concierge-panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
      document.getElementById("concierge-input")?.focus();
    }, 60);
  };

  return (
    <div className="min-h-screen bg-[#FAF8F5] text-[#1E1B18]">
      {/* Clean Single-Row Sticky Navigation */}
      <header className="sticky top-0 z-40 border-b border-[#E6E0D6] bg-[#FAF8F5]/95">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-5 py-4 sm:px-8">
          {/* Left: Minimal Wordmark */}
          <button
            onClick={() => setActiveTab("adopter")}
            className="flex items-center gap-2 text-left transition-opacity duration-150 hover:opacity-80"
          >
            <PawPrint className="h-5 w-5 text-[#C45732]" strokeWidth={1.8} />
            <span className="font-display text-xl font-semibold text-[#1E1B18]">PawBridge</span>
          </button>

          {/* Center: Quiet Text Links */}
          <nav className="hidden md:flex items-center gap-7">
            {tabs.map((t) => {
              const isActive = activeTab === t.key;
              return (
                <button
                  key={t.key}
                  onClick={() => setActiveTab(t.key)}
                  className={`relative py-1 text-sm font-medium transition-colors duration-150 ${
                    isActive ? "text-[#1E1B18]" : "text-[#686158] hover:text-[#1E1B18]"
                  }`}
                >
                  {t.label}
                  {isActive && (
                    <span className="absolute right-0 -bottom-[17px] left-0 h-[2px] bg-[#C45732]" />
                  )}
                </button>
              );
            })}
          </nav>

          {/* Right: Solid Terracotta CTA */}
          <button
            onClick={handleConciergeClick}
            className="inline-flex items-center gap-2 rounded-lg bg-[#C45732] px-4 py-2 text-xs font-semibold text-white transition-colors duration-150 hover:bg-[#A84625]"
          >
            <span
              className={`h-2 w-2 rounded-full ${
                voiceActive ? "bg-[#EAF2ED] ring-2 ring-[#3F6A52]" : "bg-white/75"
              }`}
            />
            Talk to Concierge
          </button>
        </div>

        {/* Mobile Nav Row */}
        <div className="flex md:hidden items-center gap-4 overflow-x-auto border-t border-[#E6E0D6] px-5 py-2.5">
          {tabs.map((t) => (
            <button
              key={t.key}
              onClick={() => setActiveTab(t.key)}
              className={`shrink-0 text-xs font-medium transition-colors duration-150 ${
                activeTab === t.key
                  ? "text-[#C45732] font-semibold"
                  : "text-[#686158] hover:text-[#1E1B18]"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-7xl px-5 py-10 sm:px-8 sm:py-12">
        {activeTab === "adopter" && (
          <AdopterPortal
            refreshSignal={refreshSignal}
            onDataMutated={triggerRefresh}
            onVoiceActivityChange={setVoiceActive}
          />
        )}
        {activeTab === "admin" && (
          <ShelterAdminDashboard refreshSignal={refreshSignal} onDataMutated={triggerRefresh} />
        )}
        {activeTab === "observability" && (
          <ObservabilityDashboard refreshSignal={refreshSignal} />
        )}
        {activeTab === "studio" && (
          <SelfImprovingStudio refreshSignal={refreshSignal} onDataMutated={triggerRefresh} />
        )}
      </main>
    </div>
  );
}

export default App;
