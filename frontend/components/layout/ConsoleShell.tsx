"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import {
  AlertTriangle,
  Briefcase,
  Clock,
  FileSearch,
  FileSpreadsheet,
  MessageSquare,
  Network,
  Search,
} from "lucide-react";
import type { Health, PipelineStatusCode } from "@/lib/api-types";
import { getHealth, USE_FIXTURES } from "@/lib/api";
import { shortenId } from "@/lib/format";
import { StatusBadge } from "@/components/ui/StatusBadge";

export type WorkspaceSection =
  | "cases"
  | "evidence"
  | "timeline"
  | "graph"
  | "correlation"
  | "report"
  | "ask";

interface ConsoleShellProps {
  children: ReactNode;
  activeSection?: WorkspaceSection;
  caseId?: string;
  caseTitle?: string;
  caseDate?: string | null;
  pipelineStatus?: PipelineStatusCode;
  enabledTabs?: WorkspaceSection[];
  searchValue?: string;
  onSearchChange?: (value: string) => void;
  searchPlaceholder?: string;
}

interface NavItem {
  id: WorkspaceSection;
  label: string;
  icon: typeof Briefcase;
  href?: string;
  phaseNote: string;
}

export function ConsoleShell({
  children,
  activeSection = "cases",
  caseId,
  caseTitle,
  caseDate,
  pipelineStatus,
  enabledTabs = ["cases"],
  searchValue,
  onSearchChange,
  searchPlaceholder = "Search cases",
}: ConsoleShellProps) {
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState(false);

  useEffect(() => {
    let active = true;
    getHealth()
      .then((res) => {
        if (!active) return;
        setHealth(res);
        setHealthError(false);
      })
      .catch(() => {
        if (!active) return;
        setHealthError(true);
      });
    return () => {
      active = false;
    };
  }, []);

  const navItems: NavItem[] = [
    {
      id: "cases",
      label: "Cases",
      icon: Briefcase,
      href: "/",
      phaseNote: "All cases",
    },
    {
      id: "evidence",
      label: "Evidence",
      icon: FileSearch,
      href: caseId ? `/cases/${caseId}` : undefined,
      phaseNote: caseId ? "Evidence workspace (Phase F2)" : "Select a case first",
    },
    {
      id: "timeline",
      label: "Timeline",
      icon: Clock,
      href: caseId && enabledTabs.includes("timeline") ? `/cases/${caseId}?tab=timeline` : undefined,
      phaseNote: "Timeline (Phase F3)",
    },
    {
      id: "graph",
      label: "Graph",
      icon: Network,
      href: caseId && enabledTabs.includes("graph") ? `/cases/${caseId}?tab=graph` : undefined,
      phaseNote: "Evidence Graph (Phase F4)",
    },
    {
      id: "correlation",
      label: "Contradictions & Gaps",
      icon: AlertTriangle,
      href: caseId && enabledTabs.includes("correlation") ? `/cases/${caseId}?tab=correlation` : undefined,
      phaseNote: "Contradictions & Gaps (Phase F4)",
    },
    {
      id: "report",
      label: "Report",
      icon: FileSpreadsheet,
      href: caseId && enabledTabs.includes("report") ? `/cases/${caseId}?tab=report` : undefined,
      phaseNote: "Report (Phase F5)",
    },
    {
      id: "ask",
      label: "Ask",
      icon: MessageSquare,
      href: caseId && enabledTabs.includes("ask") ? `/cases/${caseId}?tab=ask` : undefined,
      phaseNote: "Ask CaseMind (Phase F5)",
    },
  ];

  return (
    <div className="flex min-h-screen bg-[#0B0B0E] text-[#F4F4F6]">
      {/* Left Icon Rail (~60px fixed) */}
      <aside
        aria-label="Primary workspace navigation"
        className="no-print sticky top-0 flex h-screen w-[60px] shrink-0 flex-col items-center border-r border-[#22222A] bg-[#0D0D10] py-3"
      >
        <Link
          href="/"
          aria-label="CaseMind Console home"
          className="mb-5 flex h-9 w-9 items-center justify-center rounded-xl bg-[#E53946] text-white shadow-sm transition-colors hover:bg-[#D12E3B]"
        >
          <svg
            width="18"
            height="18"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M3 12h4l2.5-6 4 12 2.5-6H21" />
          </svg>
        </Link>

        <nav aria-label="Workspace sections" className="flex flex-1 flex-col items-center gap-1.5">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = activeSection === item.id;
            const isEnabled =
              item.id === "cases" ||
              (Boolean(caseId) && enabledTabs.includes(item.id));

            if (isEnabled && item.href) {
              return (
                <Link
                  key={item.id}
                  href={item.href}
                  title={item.label}
                  aria-label={item.label}
                  aria-current={isActive ? "page" : undefined}
                  className={`relative flex h-10 w-10 items-center justify-center rounded-xl transition-colors ${
                    isActive
                      ? "bg-[#1C1C23] text-[#F4F4F6]"
                      : "text-[#71717A] hover:bg-[#17171D] hover:text-[#F4F4F6]"
                  }`}
                >
                  {isActive && (
                    <span
                      aria-hidden="true"
                      className="absolute left-0 top-2 bottom-2 w-[3px] rounded-r-full bg-[#E53946]"
                    />
                  )}
                  <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
                </Link>
              );
            }

            return (
              <span
                key={item.id}
                title={item.phaseNote}
                aria-label={`${item.label} (${item.phaseNote})`}
                className="flex h-10 w-10 cursor-not-allowed items-center justify-center rounded-xl text-[#3F3F4B]"
              >
                <Icon className="h-[18px] w-[18px]" aria-hidden="true" />
              </span>
            );
          })}
        </nav>
      </aside>

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Command Bar (~56px) */}
        <header className="no-print sticky top-0 z-20 flex min-h-[56px] flex-wrap items-center justify-between gap-3 border-b border-[#22222A] bg-[#0E0E12] px-5 py-2">
          <div className="flex min-w-0 items-center gap-3">
            <Link
              href="/"
              className="text-sm font-semibold tracking-tight text-[#F4F4F6] hover:text-white"
            >
              CaseMind Console
            </Link>
            {caseId && (
              <>
                <span className="text-[#3F3F4B]" aria-hidden="true">
                  /
                </span>
                <div className="flex min-w-0 items-center gap-2 text-xs text-[#A1A1AA]">
                  <span className="font-mono text-[#F4F4F6] tabular-nums">
                    Case {shortenId(caseId)}
                  </span>
                  {caseTitle && (
                    <span className="hidden max-w-[240px] truncate text-[#A1A1AA] lg:inline">
                      · {caseTitle}
                    </span>
                  )}
                  {caseDate && (
                    <span className="hidden font-mono text-[#71717A] tabular-nums md:inline">
                      · {caseDate}
                    </span>
                  )}
                  {pipelineStatus && (
                    <StatusBadge status={pipelineStatus} kind="pipeline" />
                  )}
                </div>
              </>
            )}
          </div>

          <div className="flex items-center gap-2.5">
            {onSearchChange !== undefined && (
              <search className="relative">
                <label htmlFor="console-search" className="visually-hidden">
                  {searchPlaceholder}
                </label>
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#71717A]"
                  aria-hidden="true"
                />
                <input
                  id="console-search"
                  type="search"
                  value={searchValue ?? ""}
                  onChange={(e) => onSearchChange(e.target.value)}
                  placeholder={searchPlaceholder}
                  spellCheck={false}
                  autoCapitalize="none"
                  className="h-9 w-52 rounded-full border border-[#24242C] bg-[#17171D] pl-8 pr-3.5 text-xs text-[#F4F4F6] placeholder-[#71717A] transition-colors focus:border-[#3E3E4C] sm:w-64"
                />
              </search>
            )}

            {USE_FIXTURES && (
              <span
                title="Serving example responses from docs/api/examples/"
                className="inline-flex items-center gap-1.5 rounded-full border border-[rgba(245,185,66,0.35)] bg-[rgba(245,185,66,0.14)] px-2.5 py-1 text-[11px] font-semibold tracking-wide text-[#F5B942]"
              >
                <span className="h-1.5 w-1.5 rounded-full bg-[#F5B942]" aria-hidden="true" />
                FIXTURES MODE
              </span>
            )}

            {!USE_FIXTURES && (
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${
                  healthError
                    ? "border-[rgba(229,57,70,0.35)] bg-[rgba(229,57,70,0.14)] text-[#FF6B76]"
                    : health?.ok
                      ? "border-[rgba(34,197,94,0.30)] bg-[rgba(34,197,94,0.12)] text-[#4ADE80]"
                      : "border-[#2E2E38] bg-[#1F1F27] text-[#A1A1AA]"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    healthError
                      ? "bg-[#E53946]"
                      : health?.ok
                        ? "bg-[#22C55E]"
                        : "bg-[#71717A]"
                  }`}
                  aria-hidden="true"
                />
                {healthError
                  ? "API offline"
                  : health?.ok
                    ? health.mock_gemini
                      ? "Live API (Mock Gemini)"
                      : "Live API"
                    : "Connecting…"}
              </span>
            )}
          </div>
        </header>

        <main id="main-content" className="flex-1 px-5 py-5 md:px-7">
          {children}
        </main>
      </div>
    </div>
  );
}
