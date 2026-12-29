import React from "react";
import { Pause, Play, SkipBack, SkipForward, X } from "lucide-react";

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
  dark,
  label,
  onTogglePlay,
  onPrev,
  onNext,
  onSeek,
  onSpeed,
  onClose,
}) => {
  return (
    <div
      className={`fixed bottom-4 left-1/2 -translate-x-1/2 z-40 rounded-xl shadow-xl border px-3 py-2 flex items-center gap-2.5 max-w-[92vw] ${
        dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
      }`}
    >
      <button onClick={onPrev} className="p-1 rounded hover:bg-slate-500/15" title="Bước trước">
        <SkipBack size={15} />
      </button>
      <button
        onClick={onTogglePlay}
        className="p-1.5 rounded-lg bg-blue-600 text-white hover:bg-blue-700"
        title={playing ? "Tạm dừng" : "Phát lại"}
      >
        {playing ? <Pause size={14} /> : <Play size={14} />}
      </button>
      <button onClick={onNext} className="p-1 rounded hover:bg-slate-500/15" title="Bước tiếp">
        <SkipForward size={15} />
      </button>

      <input
        type="range"
        min={0}
        max={Math.max(total - 1, 0)}
        value={index}
        onChange={(e) => onSeek(parseInt(e.target.value, 10))}
        className="w-40 sm:w-56 accent-blue-600"
      />

      <span className="text-[11px] font-mono opacity-80 whitespace-nowrap">
        {total === 0 ? "0/0" : `${index + 1}/${total}`}
      </span>

      <select
        value={speed}
        onChange={(e) => onSpeed(parseFloat(e.target.value))}
        className={`text-[11px] rounded border px-1 py-0.5 ${
          dark ? "bg-slate-800 border-slate-700" : "bg-slate-50 border-slate-200"
        }`}
      >
        <option value={0.5}>0.5x</option>
        <option value={1}>1x</option>
        <option value={2}>2x</option>
        <option value={4}>4x</option>
      </select>

      <span className="hidden md:inline text-[11px] opacity-70 max-w-[160px] truncate">{label}</span>

      <button onClick={onClose} className="p-1 rounded hover:bg-slate-500/15" title="Thoát chế độ Replay">
        <X size={14} />
      </button>
    </div>
  );
};
