import React from "react";
import {
  Compass,
  MessageCircleQuestion,
  Pause,
  Play,
  SkipBack,
  SkipForward,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import type { TeachingTimeline } from "./types";

interface PresentationControlsProps {
  timeline: TeachingTimeline;
  speechEnabled: boolean;
  followTeacher: boolean;
  onPlay: () => void;
  onPause: () => void;
  onResume: () => void;
  onPrev: () => void;
  onNext: () => void;
  onSetSpeed: (speed: number) => void;
  onToggleSpeech: () => void;
  onAskQuestion: () => void;
  onRestoreFollow: () => void;
  onStop: () => void;
}

const SPEED_OPTIONS = [0.75, 1, 1.25, 1.5];

export const PresentationControls: React.FC<PresentationControlsProps> = ({
  timeline,
  speechEnabled,
  followTeacher,
  onPlay,
  onPause,
  onResume,
  onPrev,
  onNext,
  onSetSpeed,
  onToggleSpeech,
  onAskQuestion,
  onRestoreFollow,
  onStop,
}) => {
  if (timeline.status === "stopped" || timeline.totalSegments === 0) return null;

  const isPlaying = timeline.status === "playing";
  const isPaused = timeline.status === "paused" || timeline.status === "interrupted";
  const stepDisplay = `${Math.min(timeline.currentSegmentIndex + 1, timeline.totalSegments)}/${timeline.totalSegments}`;

  const cycleSpeed = () => {
    const idx = SPEED_OPTIONS.findIndex((s) => Math.abs(s - timeline.playbackSpeed) < 0.05);
    const nextSpeed = SPEED_OPTIONS[(idx + 1) % SPEED_OPTIONS.length];
    onSetSpeed(nextSpeed);
  };

  return (
    <div
      role="region"
      aria-label="Điều khiển bài giảng trực tiếp"
      className="pointer-events-auto flex flex-wrap items-center gap-1.5 rounded-full border border-[var(--studio-line)] bg-[var(--studio-surface)]/95 px-3 py-1.5 text-xs shadow-lg backdrop-blur"
    >
      <button
        type="button"
        className="studio-icon-btn"
        title="Bước trước"
        disabled={timeline.currentSegmentIndex <= 0}
        onClick={onPrev}
      >
        <SkipBack size={14} />
      </button>

      <button
        type="button"
        className="studio-button studio-primary !h-7 !px-2.5 !text-xs"
        title={isPlaying ? "Tạm dừng" : isPaused ? "Tiếp tục" : "Phát bài giảng"}
        onClick={() => {
          if (isPlaying) onPause();
          else if (isPaused) onResume();
          else onPlay();
        }}
      >
        {isPlaying ? <Pause size={13} /> : <Play size={13} />}
        <span>{isPlaying ? "Tạm dừng" : isPaused ? "Tiếp tục" : "Giảng"}</span>
      </button>

      <button
        type="button"
        className="studio-icon-btn"
        title="Bước tiếp theo"
        disabled={timeline.currentSegmentIndex >= timeline.totalSegments - 1}
        onClick={onNext}
      >
        <SkipForward size={14} />
      </button>

      <span className="px-1.5 font-medium tabular-nums text-[var(--studio-muted)]">
        Bước {stepDisplay}
      </span>

      <button
        type="button"
        className="studio-button !h-7 !px-2 !text-xs tabular-nums"
        title="Thay đổi tốc độ trình bày"
        onClick={cycleSpeed}
      >
        {timeline.playbackSpeed}x
      </button>

      <button
        type="button"
        className="studio-icon-btn"
        title={speechEnabled ? "Tắt giọng đọc" : "Bật giọng đọc (nếu trình duyệt hỗ trợ)"}
        aria-pressed={speechEnabled}
        onClick={onToggleSpeech}
      >
        {speechEnabled ? <Volume2 size={14} /> : <VolumeX size={14} />}
      </button>

      <button
        type="button"
        className="studio-button !h-7 !px-2 !text-xs"
        title="Tạm dừng và đặt câu hỏi"
        onClick={onAskQuestion}
      >
        <MessageCircleQuestion size={13} />
        <span>Hỏi</span>
      </button>

      {!followTeacher && (
        <button
          type="button"
          className="studio-button !h-7 !px-2 !text-xs"
          title="Quay lại theo dõi góc nhìn giáo viên"
          onClick={onRestoreFollow}
        >
          <Compass size={13} />
          <span>Theo bảng</span>
        </button>
      )}

      <button
        type="button"
        className="studio-icon-btn"
        title="Thoát chế độ trình chiếu"
        onClick={onStop}
      >
        <X size={14} />
      </button>
    </div>
  );
};
