import { Input, Modal, Textarea } from "./ui";
import React, { useState } from "react";
import { Calendar, CheckCircle2 } from "lucide-react";
import { api } from "../api";

interface SessionWrapupModalProps {
  open: boolean;
  dark: boolean;
  sessionId: string | null;
  sessionTitle: string;
  sessionSubject: string;
  onClose: () => void;
  onCompleted: () => void;
}

export const SessionWrapupModal: React.FC<SessionWrapupModalProps> = ({
  open,
  dark,
  sessionId,
  sessionTitle,
  sessionSubject,
  onClose,
  onCompleted,
}) => {
  const [topic, setTopic] = useState(sessionTitle);
  const [mistakeNotes, setMistakeNotes] = useState("");
  const [running, setRunning] = useState(false);
  const [summary, setSummary] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (!open || !sessionId) return null;

  const handleWrapup = async () => {
    setRunning(true);
    setError(null);
    try {
      const res = await api.wrapupSession(sessionId, {
        topic: topic.trim() || sessionTitle,
        subject: sessionSubject,
        mistakeNotes: mistakeNotes.trim(),
      });
      setSummary(res.summary);
      onCompleted();
    } catch (err: any) {
      setError(err.message || "Không thể tổng kết buổi học.");
    } finally {
      setRunning(false);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title="Tổng kết buổi học" maxWidthClass="max-w-lg">
        <div className="space-y-3">
          {!summary ? (
            <>
              <div>
                <label className="block font-medium mb-1">Chủ đề chính của buổi học</label>
                <Input
                  aria-label="Chủ đề chính của buổi học"
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                />
              </div>
              <div>
                <label className="block font-medium mb-1">Lỗi sai hoặc điểm cần ghi nhớ (tùy chọn)</label>
                <Textarea
                  aria-label="Lỗi sai hoặc điểm cần ghi nhớ"
                  rows={3}
                  value={mistakeNotes}
                  onChange={(e) => setMistakeNotes(e.target.value)}
                  placeholder="Ví dụ: Hay quên đổi dấu khi tích phân từng phần..."
                />
              </div>
              {error && <p className="text-rose-500">{error}</p>}
              <div className="flex justify-end gap-2 pt-1">
                <button type="button" onClick={onClose} className="studio-button">
                  Hủy
                </button>
                <button
                  type="button"
                  disabled={running}
                  onClick={() => void handleWrapup()}
                  className="studio-button studio-primary"
                >
                  {running ? "Đang tổng kết..." : "Chốt buổi học"}
                </button>
              </div>
            </>
          ) : (
            <div className="space-y-3">
              <div className="p-3 rounded-lg bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
                <CheckCircle2 size={16} />
                <span>Đã cập nhật tiến độ và đồng bộ sang thư mục memory/.</span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className={`p-2.5 rounded border ${dark ? "border-slate-700" : "border-slate-200"}`}>
                  <div className="opacity-70 text-[11px]">Mức thành thạo mới</div>
                  <div className="text-base font-bold text-blue-600">{summary.mastery.level}/5</div>
                </div>
                <div className={`p-2.5 rounded border ${dark ? "border-slate-700" : "border-slate-200"}`}>
                  <div className="opacity-70 text-[11px]">Bài tập tự làm đúng</div>
                  <div className="text-base font-bold">
                    {summary.exercisesCorrect}/{summary.exercisesTotal}
                  </div>
                </div>
              </div>
              <p className="opacity-80">{summary.mastery.evidence}</p>
              <div className="flex items-center gap-1.5 text-amber-600 dark:text-amber-400">
                <Calendar size={14} />
                <span>Lịch ôn tiếp theo: {summary.nextReview.dueDate}</span>
              </div>
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={() => {
                    setSummary(null);
                    onClose();
                  }}
                  className="studio-button studio-primary"
                >
                  Đóng
                </button>
              </div>
            </div>
          )}
        </div>
    </Modal>
  );
};
