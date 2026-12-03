import React, { useEffect, useState } from "react";
import { Check, FlaskConical, RotateCcw, Search } from "lucide-react";
import { api } from "../api";
import type { ImprovementProposal } from "../types";

interface SelfImprovingStudioProps {
  refreshSignal: number;
  onDataMutated: () => void;
}

export const SelfImprovingStudio: React.FC<SelfImprovingStudioProps> = ({
  refreshSignal,
  onDataMutated,
}) => {
  const [proposals, setProposals] = useState<ImprovementProposal[]>([]);
  const [analyzing, setAnalyzing] = useState(false);
  const [banner, setBanner] = useState<string>("");
  const [testQuery, setTestQuery] = useState(
    "Can I get an international pet travel health certificate and airline export NOC?"
  );
  const [kbTestResult, setKbTestResult] = useState<{
    status: string;
    confidence: number;
    answer?: string;
    message?: string;
  } | null>(null);

  const loadProposals = async () => {
    const res = await api.getImprovements();
    setProposals(res.proposals);
  };

  useEffect(() => {
    loadProposals();
  }, [refreshSignal]);

  const handleAnalyze = async () => {
    setAnalyzing(true);
    setBanner("");
    try {
      const res = await api.analyzeImprovements();
      setProposals(res.proposals);
      setBanner(
        `Scanned failed and escalated calls. Synthesized ${res.newly_created} new validated KB proposal(s) awaiting review.`
      );
    } finally {
      setAnalyzing(false);
    }
  };

  const handleDeploy = async (id: number) => {
    const res = await api.deployImprovement(id);
    setBanner(`Proposal #${id}: ${res.status}. Live knowledge base updated with rollback snapshot stored.`);
    loadProposals();
    onDataMutated();
  };

  const handleRollback = async (id: number) => {
    const res = await api.rollbackImprovement(id);
    setBanner(`Proposal #${id}: ${res.status}. Previous knowledge base snapshot restored.`);
    loadProposals();
    onDataMutated();
  };

  const handleTestKb = async () => {
    const res = await api.searchKb(testQuery);
    setKbTestResult(res);
  };

  return (
    <div className="space-y-8">
      {/* Header & Analyze Trigger */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#E6E0D6] pb-6">
        <div className="max-w-2xl">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
            Human-in-the-Loop Knowledge Governance
          </p>
          <h1 className="mt-1 font-display text-3xl font-medium text-[#1E1B18]">
            Self-Improvement Studio
          </h1>
          <p className="mt-2 text-sm text-[#686158] leading-relaxed">
            Clusters unanswered caller gaps, drafts conservative policy updates alongside regression tests, and requires explicit approval before publishing to the live knowledge base.
          </p>
        </div>
        <button
          onClick={handleAnalyze}
          disabled={analyzing}
          className="inline-flex items-center gap-2 rounded-lg bg-[#C45732] px-4 py-2.5 text-xs font-semibold text-white transition-colors duration-150 hover:bg-[#A84625] disabled:opacity-60"
        >
          <FlaskConical className="h-4 w-4" />
          {analyzing ? "Analyzing Call Logs…" : "Analyze Failed Calls"}
        </button>
      </div>

      {banner && (
        <div className="rounded-lg border border-[#3F6A52]/30 bg-[#EAF2ED] px-4 py-3 text-xs font-medium text-[#3F6A52]">
          {banner}
        </div>
      )}

      {/* Live Grounded KB Verification */}
      <div className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-6 space-y-3">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
          Live Knowledge Base Check (Before Deploy → After Deploy → After Rollback)
        </div>
        <div className="flex flex-wrap gap-2.5">
          <input
            value={testQuery}
            onChange={(e) => setTestQuery(e.target.value)}
            className="flex-1 min-w-[260px] rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3.5 py-2 text-xs text-[#1E1B18] focus:border-[#C45732] focus:outline-none"
          />
          <button
            onClick={handleTestKb}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E6E0D6] bg-[#F2EFE9] px-4 py-2 text-xs font-semibold text-[#1E1B18] transition-colors duration-150 hover:border-[#CFC6B8]"
          >
            <Search className="h-3.5 w-3.5" /> Query Live KB
          </button>
        </div>
        {kbTestResult && (
          <div className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] p-3.5 text-xs">
            <span
              className={`font-mono-tabular font-semibold ${
                kbTestResult.status === "KB_MATCH" ? "text-[#3F6A52]" : "text-[#B53D3D]"
              }`}
            >
              {kbTestResult.status}
            </span>{" "}
            <span className="font-mono-tabular text-[#686158]">
              (confidence: {kbTestResult.confidence})
            </span>
            <p className="mt-1.5 text-[#1E1B18] leading-relaxed">
              {kbTestResult.answer || kbTestResult.message}
            </p>
          </div>
        )}
      </div>

      {/* Proposal Before / After Diff Cards */}
      <div className="space-y-6">
        {proposals.map((p) => {
          const sandbox = p.generated_test_case.sandbox_validation;
          return (
            <article
              key={p.id}
              className="overflow-hidden rounded-xl border border-[#E6E0D6] bg-[#FFFFFF]"
            >
              {/* Proposal Header */}
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#E6E0D6] bg-[#F2EFE9] px-6 py-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h3 className="font-display text-lg font-medium text-[#1E1B18]">
                      Proposal #{p.id}: {p.cluster_theme}
                    </h3>
                    <span
                      className={`rounded-md px-2 py-0.5 text-[10px] font-semibold uppercase ${
                        p.status === "deployed"
                          ? "bg-[#EAF2ED] text-[#3F6A52]"
                          : p.status === "rolled_back"
                          ? "bg-[#FAF2E6] text-[#B47420]"
                          : "border border-[#E6E0D6] bg-[#FFFFFF] text-[#686158]"
                      }`}
                    >
                      {p.status}
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[10px] font-semibold ${
                        p.validation_passed
                          ? "bg-[#EAF2ED] text-[#3F6A52]"
                          : "bg-[#FBECEC] text-[#B53D3D]"
                      }`}
                    >
                      <Check className="h-3 w-3" />
                      Regression Test {p.validation_passed ? "Pass" : "Fail"}
                    </span>
                  </div>
                  <p className="font-mono-tabular mt-1 text-[11px] text-[#686158]">
                    Clustered Call IDs: {p.failed_call_ids.join(", ")}
                  </p>
                </div>

                <div className="flex items-center gap-2.5">
                  {p.status !== "deployed" && (
                    <button
                      onClick={() => handleDeploy(p.id)}
                      disabled={!p.validation_passed}
                      className="rounded-lg bg-[#3F6A52] px-4 py-2 text-xs font-semibold text-white transition-colors duration-150 hover:bg-[#325642] disabled:opacity-50"
                    >
                      Approve &amp; Deploy
                    </button>
                  )}
                  {p.status === "deployed" && p.has_rollback_snapshot && (
                    <button
                      onClick={() => handleRollback(p.id)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-[#E6E0D6] bg-[#FFFFFF] px-4 py-2 text-xs font-semibold text-[#1E1B18] transition-colors duration-150 hover:border-[#CFC6B8] hover:bg-[#FAF8F5]"
                    >
                      <RotateCcw className="h-3.5 w-3.5" /> Rollback
                    </button>
                  )}
                </div>
              </div>

              {/* Clean Before / After Diff Split */}
              <div className="grid grid-cols-1 divide-y divide-[#E6E0D6] lg:grid-cols-2 lg:divide-x lg:divide-y-0">
                {/* Current KB (Before) + Regression Test */}
                <div className="p-6 space-y-4 bg-[#FAF8F5]/60">
                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-[#B53D3D]">
                      Current KB (Before)
                    </div>
                    <div className="mt-2 rounded-lg border border-[#E6E0D6] bg-[#FFFFFF] p-3.5 text-xs">
                      <div className="font-mono-tabular font-semibold text-[#B53D3D]">
                        {sandbox ? `${sandbox.baseline_status} (${sandbox.baseline_confidence})` : "NO_KB_MATCH"}
                      </div>
                      <p className="mt-1 text-[#686158]">
                        Query: “{p.generated_test_case.query}”
                      </p>
                    </div>
                  </div>

                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
                      Auto-Generated Regression Test ({p.generated_test_case.name})
                    </div>
                    <pre className="font-mono-tabular mt-2 overflow-x-auto rounded-lg border border-[#E6E0D6] bg-[#FFFFFF] p-3.5 text-[11px] text-[#1E1B18]">
                      {p.generated_test_case.pytest_snippet}
                    </pre>
                  </div>
                </div>

                {/* Proposed KB (After) */}
                <div className="p-6 space-y-4">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[#3F6A52]">
                      Proposed KB Entry (After)
                    </span>
                    {sandbox && (
                      <span className="font-mono-tabular text-[11px] font-medium text-[#3F6A52]">
                        Sandbox: {sandbox.sandbox_status} ({sandbox.sandbox_confidence})
                      </span>
                    )}
                  </div>
                  <div className="rounded-lg border border-[#3F6A52]/30 bg-[#EAF2ED]/40 p-4 space-y-2">
                    <div className="font-mono-tabular text-[11px] text-[#686158]">
                      {p.proposed_kb_addition.id}
                    </div>
                    <div className="font-display text-base font-medium text-[#1E1B18]">
                      {p.proposed_kb_addition.title}
                    </div>
                    <p className="text-xs text-[#1E1B18] leading-relaxed">
                      {p.proposed_kb_addition.content}
                    </p>
                    <div className="flex flex-wrap gap-1.5 pt-2">
                      {p.proposed_kb_addition.keywords?.map((kw, i) => (
                        <span
                          key={i}
                          className="font-mono-tabular rounded border border-[#E6E0D6] bg-[#FFFFFF] px-2 py-0.5 text-[10px] text-[#686158]"
                        >
                          {kw}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            </article>
          );
        })}

        {proposals.length === 0 && (
          <div className="rounded-xl border border-dashed border-[#CFC6B8] bg-[#FFFFFF] p-10 text-center text-xs text-[#686158]">
            Click <strong>Analyze Failed Calls</strong> above to cluster unanswered queries and generate validated KB updates.
          </div>
        )}
      </div>
    </div>
  );
};
