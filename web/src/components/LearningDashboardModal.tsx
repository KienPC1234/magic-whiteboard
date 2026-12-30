import React, { useEffect, useState } from "react";
import { BookOpen, Check, Clock, Compass, GraduationCap, Play, RefreshCw, Sparkles, X } from "lucide-react";
import { api } from "../api";
import type { SessionInfo } from "../types";

interface LearningDashboardModalProps {
  open: boolean;
  dark: boolean;
  onClose: () => void;
  onOpenSession: (sessionId: string) => void;
  onStartReview: (subject: string, topic: string) => void;
  onNewSession: () => void;
}

const ALL_SUBJECTS = [
  "Toán học",
  "Vật lý",
  "Xác suất Thống kê",
  "Thuật toán & CTDL",
  "Lập trình & KHMT",
  "Tiếng Anh & Ngoại ngữ",
  "Hóa học",
  "Sinh học",
];
const STYLE_OPTIONS = [
  "Trực giác trước, công thức sau",
  "Hỏi dẫn dắt (Socratic)",
  "Ngắn gọn, tập trung bài tập & chứng minh",
];

export const LearningDashboardModal: React.FC<LearningDashboardModalProps> = ({
  open,
  dark,
  onClose,
  onOpenSession,
  onStartReview,
  onNewSession,
}) => {
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<Awaited<ReturnType<typeof api.getLearningDashboard>> | null>(null);
  const [editingOnboarding, setEditingOnboarding] = useState(false);
  const [selectedSubjects, setSelectedSubjects] = useState<string[]>(["Toán học", "Vật lý", "Thuật toán & CTDL"]);
  const [preferredStyle, setPreferredStyle] = useState(STYLE_OPTIONS[0]);
  const [goalText, setGoalText] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.getLearningDashboard();
      setData(res);
      setSelectedSubjects(res.profile.subjects.length ? res.profile.subjects : ["Toán học", "Vật lý", "Thuật toán & CTDL"]);
      setPreferredStyle(res.profile.preferredStyle || STYLE_OPTIONS[0]);
      setGoalText((res.profile.goals || []).join("\n"));
      if (!res.profile.onboarded) setEditingOnboarding(true);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (open) void load();
  }, [open]);

  if (!open) return null;

  const saveProfile = async () => {
    setSavingProfile(true);
    try {
      const goals = goalText
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean);
      await api.saveLearningProfile({
        subjects: selectedSubjects.length ? selectedSubjects : ["Toán học", "Vật lý", "Thuật toán & CTDL"],
        preferredStyle,
        goals,
        markOnboarded: true,
      });
      setEditingOnboarding(false);
      await load();
    } finally {
      setSavingProfile(false);
    }
  };

  const handleReviewResult = async (reviewId: string, quality: "again" | "hard" | "good") => {
    await api.completeReview(reviewId, quality);
    await load();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 backdrop-blur-[1px] p-4"
      onClick={onClose}
    >
      <div
        className={`w-full max-w-3xl max-h-[86vh] rounded-xl border shadow-2xl flex flex-col overflow-hidden ${
          dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-white border-slate-200 text-slate-900"
        }`}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className={`px-5 py-3.5 border-b flex items-center justify-between ${
            dark ? "border-slate-700" : "border-slate-200"
          }`}
        >
          <div className="flex items-center gap-2 font-semibold text-sm">
            <GraduationCap size={18} className="text-blue-600" />
            <span>Tổng quan học tập (STEM AI Classroom)</span>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setEditingOnboarding((v) => !v)}
              className="px-2.5 py-1 rounded border text-xs hover:bg-slate-500/10"
            >
              {editingOnboarding ? "Xem tổng quan" : "Hồ sơ & Mục tiêu"}
            </button>
            <button type="button" onClick={() => void load()} className="p-1.5 rounded hover:bg-slate-500/15" title="Làm mới">
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            </button>
            <button type="button" onClick={onClose} className="p-1.5 rounded hover:bg-slate-500/15" title="Đóng">
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
          {loading && !data ? (
            <div className="py-10 text-center opacity-70">Đang tải dữ liệu học tập...</div>
          ) : editingOnboarding ? (
            <div className="space-y-4 max-w-xl mx-auto">
              <div>
                <h3 className="text-sm font-semibold flex items-center gap-1.5">
                  <Compass size={16} className="text-blue-600" /> Thiết lập mục tiêu học tập
                </h3>
                <p className="opacity-70 mt-0.5">
                  Hồ sơ này giúp gia sư AI điều chỉnh phong cách giảng và lộ trình ôn tập cho bạn.
                </p>
              </div>

              <div>
                <label className="block font-medium mb-1.5">Môn học trọng tâm (Đa lĩnh vực)</label>
                <div className="flex flex-wrap gap-2">
                  {ALL_SUBJECTS.map((subj) => {
                    const active = selectedSubjects.includes(subj);
                    return (
                      <button
                        type="button"
                        key={subj}
                        onClick={() =>
                          setSelectedSubjects((prev) =>
                            prev.includes(subj) ? prev.filter((s) => s !== subj) : [...prev, subj]
                          )
                        }
                        className={`px-3 py-1.5 rounded-lg border text-xs font-medium ${
                          active
                            ? "border-blue-600 bg-blue-600/10 text-blue-600 dark:text-blue-400"
                            : dark
                            ? "border-slate-700"
                            : "border-slate-300"
                        }`}
                      >
                        {subj}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <label className="block font-medium mb-1.5">Phong cách giảng dạy ưa thích</label>
                <div className="space-y-1.5">
                  {STYLE_OPTIONS.map((opt) => (
                    <label
                      key={opt}
                      className={`flex items-center gap-2 p-2.5 rounded-lg border cursor-pointer ${
                        preferredStyle === opt
                          ? "border-blue-600 bg-blue-600/10"
                          : dark
                          ? "border-slate-700"
                          : "border-slate-200"
                      }`}
                    >
                      <input
                        type="radio"
                        name="style"
                        checked={preferredStyle === opt}
                        onChange={() => setPreferredStyle(opt)}
                        className="accent-blue-600"
                      />
                      <span>{opt}</span>
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <label className="block font-medium mb-1">Mục tiêu cụ thể (mỗi dòng một mục tiêu)</label>
                <textarea
                  rows={3}
                  value={goalText}
                  onChange={(e) => setGoalText(e.target.value)}
                  placeholder="Ví dụ: Nắm vững Giải tích 1 (đạo hàm, tích phân)&#10;Hiểu sâu Cơ học & Nhiệt động lực học"
                  className={`w-full p-2.5 rounded-lg border text-xs outline-none ${
                    dark ? "bg-slate-950 border-slate-700" : "bg-white border-slate-300"
                  }`}
                />
              </div>

              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  disabled={savingProfile}
                  onClick={() => void saveProfile()}
                  className="px-4 py-2 rounded-lg bg-blue-600 text-white font-medium hover:bg-blue-700 inline-flex items-center gap-1.5"
                >
                  <Check size={14} /> {savingProfile ? "Đang lưu..." : "Lưu & Bắt đầu học"}
                </button>
              </div>
            </div>
          ) : (
            data && (
              <>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                  <div className={`p-3 rounded-lg border ${dark ? "border-slate-700 bg-slate-800/50" : "border-slate-200 bg-slate-50"}`}>
                    <div className="opacity-70 text-[11px]">Cần ôn hôm nay</div>
                    <div className="text-xl font-bold text-amber-600">{data.stats.dueReviewCount}</div>
                  </div>
                  <div className={`p-3 rounded-lg border ${dark ? "border-slate-700 bg-slate-800/50" : "border-slate-200 bg-slate-50"}`}>
                    <div className="opacity-70 text-[11px]">Chủ đề đã học</div>
                    <div className="text-xl font-bold">{data.stats.totalTopics}</div>
                  </div>
                  <div className={`p-3 rounded-lg border ${dark ? "border-slate-700 bg-slate-800/50" : "border-slate-200 bg-slate-50"}`}>
                    <div className="opacity-70 text-[11px]">Thành thạo (4-5/5)</div>
                    <div className="text-xl font-bold text-emerald-600">{data.stats.masteredTopics}</div>
                  </div>
                  <div className={`p-3 rounded-lg border ${dark ? "border-slate-700 bg-slate-800/50" : "border-slate-200 bg-slate-50"}`}>
                    <div className="opacity-70 text-[11px]">Bài tập đã đúng</div>
                    <div className="text-xl font-bold text-blue-600">
                      {data.stats.correctExercises}/{data.stats.totalExercises}
                    </div>
                  </div>
                </div>

                <section className="space-y-2">
                  <h3 className="font-semibold text-sm flex items-center gap-1.5">
                    <Clock size={15} className="text-amber-500" /> Ôn tập ngắt quãng đến hạn
                  </h3>
                  {data.dueReviews.length === 0 ? (
                    <p className="opacity-70 p-3 rounded-lg border border-dashed">
                      Không có chủ đề nào đến hạn ôn hôm nay. Sau mỗi buổi học hãy bấm Tổng kết buổi học để lên lịch ôn tự động.
                    </p>
                  ) : (
                    <div className="space-y-2">
                      {data.dueReviews.map((item) => (
                        <div
                          key={item.id}
                          className={`p-3 rounded-lg border flex flex-wrap items-center justify-between gap-2 ${
                            dark ? "border-slate-700 bg-slate-800/40" : "border-slate-200 bg-amber-50/40"
                          }`}
                        >
                          <div>
                            <div className="font-semibold">
                              [{item.subject}] {item.topic}
                            </div>
                            <div className="opacity-70 text-[11px]">
                              Hạn: {item.dueDate} | Chu kỳ hiện tại: {item.intervalDays} ngày
                              {item.mistakeNotes ? ` | Lưu ý: ${item.mistakeNotes}` : ""}
                            </div>
                          </div>
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                onStartReview(item.subject, item.topic);
                                onClose();
                              }}
                              className="px-2.5 py-1 rounded bg-blue-600 text-white text-[11px] font-medium hover:bg-blue-700 inline-flex items-center gap-1"
                            >
                              <Sparkles size={11} /> Ôn với AI
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleReviewResult(item.id, "again")}
                              className="px-2 py-1 rounded border text-[11px] hover:bg-rose-500/10"
                            >
                              Quên
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleReviewResult(item.id, "good")}
                              className="px-2 py-1 rounded border border-emerald-500/50 text-emerald-600 text-[11px] hover:bg-emerald-500/10"
                            >
                              Đã nhớ
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </section>

                <section className="space-y-2">
                  <h3 className="font-semibold text-sm flex items-center gap-1.5">
                    <BookOpen size={15} className="text-blue-600" /> Bản đồ thành thạo (Thang 0-5)
                  </h3>
                  {data.mastery.length === 0 ? (
                    <p className="opacity-70">Chưa có chủ đề nào được đánh giá.</p>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {data.mastery.map((m) => (
                        <div
                          key={m.id}
                          className={`p-2.5 rounded-lg border space-y-1.5 ${
                            dark ? "border-slate-700 bg-slate-800/40" : "border-slate-200 bg-white"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-medium truncate">
                              [{m.subject}] {m.topic}
                            </span>
                            <span className="font-semibold text-blue-600">{m.level}/5</span>
                          </div>
                          <div className="h-1.5 rounded-full bg-slate-500/20 overflow-hidden">
                            <div
                              className="h-full bg-blue-600 rounded-full"
                              style={{ width: `${(m.level / 5) * 100}%` }}
                            />
                          </div>
                          {m.evidence && <p className="opacity-70 text-[11px] truncate">{m.evidence}</p>}
                        </div>
                      ))}
                    </div>
                  )}
                </section>

                <section className="space-y-2">
                  <div className="flex items-center justify-between">
                    <h3 className="font-semibold text-sm">Buổi học gần đây</h3>
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        onNewSession();
                      }}
                      className="px-2.5 py-1 rounded bg-blue-600 text-white text-[11px] font-medium hover:bg-blue-700"
                    >
                      + Tạo buổi học mới
                    </button>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {data.recentSessions.map((s: SessionInfo) => (
                      <button
                        type="button"
                        key={s.id}
                        onClick={() => {
                          onOpenSession(s.id);
                          onClose();
                        }}
                        className={`p-2.5 rounded-lg border text-left flex items-center justify-between gap-2 hover:border-blue-500 ${
                          dark ? "border-slate-700 bg-slate-800/40" : "border-slate-200 bg-slate-50/70"
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="font-medium truncate">{s.title}</div>
                          <div className="opacity-65 text-[11px]">{s.subject}</div>
                        </div>
                        <Play size={14} className="text-blue-600 shrink-0" />
                      </button>
                    ))}
                  </div>
                </section>
              </>
            )
          )}
        </div>
      </div>
    </div>
  );
};
