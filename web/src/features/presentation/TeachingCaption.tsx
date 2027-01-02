import React from "react";
import { RichText } from "../../components/RichText";
import type { TeachingSegment, TeachingTimeline } from "./types";

interface TeachingCaptionProps {
  timeline: TeachingTimeline;
  segment: TeachingSegment;
  onRespondReflection?: (question: string) => void;
}

export const TeachingCaption: React.FC<TeachingCaptionProps> = ({
  timeline,
  segment,
  onRespondReflection,
}) => {
  if (timeline.status === "stopped") return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className="pointer-events-auto max-w-xl rounded-xl border border-[var(--studio-line)] bg-[var(--studio-surface)]/92 px-4 py-2.5 text-sm shadow-md backdrop-blur"
    >
      <div className="mb-1 flex items-center justify-between gap-2 text-xs text-[var(--studio-muted)]">
        <span className="truncate font-semibold text-[var(--studio-ink)]">{segment.title}</span>
        <span className="shrink-0">
          {timeline.status === "playing"
            ? "Đang giảng"
            : timeline.status === "interrupted"
              ? "Đang giải đáp"
              : timeline.status === "paused"
                ? "Tạm dừng"
                : timeline.status === "completed"
                  ? "Hoàn tất"
                  : "Sẵn sàng"}
        </span>
      </div>
      {segment.narration && (
        <div className="line-clamp-3 text-[13px] leading-relaxed">
          <RichText text={segment.narration} compact />
        </div>
      )}
      {segment.questionText && segment.questionKind === "optional_reflection" && (
        <div className="mt-2 flex items-center justify-between gap-2 rounded-lg bg-[var(--studio-soft)] px-2.5 py-1.5 text-xs">
          <span className="text-[var(--studio-ink)]">{segment.questionText}</span>
          {onRespondReflection && (
            <button
              type="button"
              className="studio-button !h-6 shrink-0 !px-2 !text-xs"
              onClick={() => onRespondReflection(segment.questionText || "")}
            >
              Thử trả lời
            </button>
          )}
        </div>
      )}
    </div>
  );
};
