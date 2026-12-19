"use client";

import { Suspense } from "react";
import { useParams } from "next/navigation";
import { Spinner } from "@/components/ui/Spinner";
import { CaseWorkspace } from "@/components/workspace/CaseWorkspace";

export default function CaseWorkspacePage() {
  const params = useParams<{ id: string }>();
  const caseId = params?.id ?? "";

  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[#0B0B0E]">
          <Spinner size="md" label="Loading case workspace…" />
        </div>
      }
    >
      <CaseWorkspace caseId={caseId} />
    </Suspense>
  );
}
