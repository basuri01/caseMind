import { FileText, Image as ImageIcon, Video, Volume2 } from "lucide-react";
import type { EvidenceFileType } from "@/lib/api-types";

interface SourceChipProps {
  filename: string | null | undefined;
  fileType?: EvidenceFileType | null;
  location?: string | null;
  onClick?: () => void;
  className?: string;
}

function FileIcon({ fileType }: { fileType?: EvidenceFileType | null }) {
  switch (fileType) {
    case "image":
      return <ImageIcon className="h-3.5 w-3.5 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    case "audio":
      return <Volume2 className="h-3.5 w-3.5 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    case "video":
      return <Video className="h-3.5 w-3.5 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
    default:
      return <FileText className="h-3.5 w-3.5 shrink-0 text-[#A1A1AA]" aria-hidden="true" />;
  }
}

export function SourceChip({
  filename,
  fileType,
  location,
  onClick,
  className = "",
}: SourceChipProps) {
  const displayName = filename || "Source file";
  const content = (
    <>
      <FileIcon fileType={fileType} />
      <span className="max-w-[180px] truncate font-medium text-[#F4F4F6]">
        {displayName}
      </span>
      {location && (
        <span className="font-mono text-[11px] text-[#A1A1AA] tabular-nums">
          {location}
        </span>
      )}
    </>
  );

  const baseClass =
    "inline-flex items-center gap-1.5 rounded-lg border border-[#2E2E38] bg-[#1C1C23] px-2.5 py-1 text-xs";

  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        className={`${baseClass} cursor-pointer transition-colors hover:border-[#3E3E4C] hover:bg-[#24242D] ${className}`}
      >
        {content}
      </button>
    );
  }

  return <span className={`${baseClass} ${className}`}>{content}</span>;
}
