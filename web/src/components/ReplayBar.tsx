import React from "react";
import { Pause, Play, SkipBack, SkipForward, X } from "lucide-react";
import { Button, Select } from "./ui";

interface ReplayBarProps {
  total: number;
  index: number;
  playing: boolean;
  speed: number;
  dark: boolean;
  label: string;
  onTogglePlay: () => void;
  onPrev: () => void;
  onNext: () => void;
  onSeek: (idx: number) => void;
  onSpeed: (s: number) => void;
  onClose: () => void;
}

export const ReplayBar: React.FC<ReplayBarProps> = ({
  total,
  index,
  playing,
  speed,
  label,
  onTogglePlay,
  onPrev,
  onNext,
  onSeek,
  onSpeed,
  onClose,
}) => {
  return (
    <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-40 rounded-xl shadow-xl border border-[var(--studio-line)] bg-[var(--studio-surface)] text-[var(--studio-ink)] px-3 py-2 flex items-center gap-2 max-w-[92vw]">
      <Button variant="ghost" size="icon" className="h-8 w-8" onClick={onPrev} aria-label="Bước trước" title="Bước trước">
        <SkipBack size={15} />
      </Button>
      <Button variant="primary" size="icon" className="h-8 w-8" onClick={onTogglePlay} title={playing ? "Tạm dừng" : "Phát lại"}>
        {playing ? <Pause size={14} /> : <Play size={14} />}
      </Button>
      <Button variant="ghost" size="icon" className="h-8 w-8" onClick={onNext} aria-label="Bước tiếp" title="Bước tiếp">
        <SkipForward size={15} />
      </Button>

      <input
        type="range"
        min={0}
        max={Math.max(total - 1, 0)}
        value={index}
        onChange={(e) => onSeek(parseInt(e.target.value, 10))}
        aria-label="Vị trí phát lại" className="w-40 sm:w-56 min-w-0 studio-range"
      />

      <span className="text-[11px] font-mono opacity-80 whitespace-nowrap">
        {total === 0 ? "0/0" : `${index + 1}/${total}`}
      </span>

      <Select
        label="Tốc độ phát"
        size="sm"
        className="studio-replay-speed"
        value={String(speed)}
        onValueChange={(value) => onSpeed(Number(value))}
        options={[0.5, 1, 2, 4].map((rate) => ({ value: String(rate), label: `${rate}×` }))}
      />

      <span className="hidden md:inline text-[11px] opacity-70 max-w-[160px] truncate">{label}</span>

      <Button variant="ghost" size="icon" className="h-8 w-8" onClick={onClose} title="Thoát chế độ Replay">
        <X size={14} />
      </Button>
    </div>
  );
};
