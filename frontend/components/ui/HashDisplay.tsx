"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { shortenHash } from "@/lib/format";

interface HashDisplayProps {
  hash: string;
  label?: string;
  className?: string;
}

export function HashDisplay({
  hash,
  label = "SHA-256",
  className = "",
}: HashDisplayProps) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    if (!hash) return;
    try {
      await navigator.clipboard.writeText(hash);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border border-[#24242C] bg-[#17171D] px-2 py-0.5 font-mono text-xs text-[#A1A1AA] tabular-nums ${className}`}
      title={hash}
    >
      <span className="text-[#71717A]">{label}</span>
      <span className="text-[#F4F4F6]">{shortenHash(hash)}</span>
      <button
        type="button"
        onClick={handleCopy}
        aria-label={`Copy full ${label} hash`}
        className="inline-flex h-5 w-5 items-center justify-center rounded text-[#A1A1AA] transition-colors hover:bg-[#24242D] hover:text-[#F4F4F6]"
      >
        {copied ? (
          <Check className="h-3 w-3 text-[#4ADE80]" aria-hidden="true" />
        ) : (
          <Copy className="h-3 w-3" aria-hidden="true" />
        )}
      </button>
      <span className="visually-hidden" role="status">
        {copied ? `${label} hash copied` : ""}
      </span>
    </span>
  );
}
