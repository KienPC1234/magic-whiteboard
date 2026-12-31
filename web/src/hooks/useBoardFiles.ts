import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { api } from "../api";
import type { BoardStateResponse, SessionInfo, Viewport } from "../types";

interface BoardFileOptions {
  session: SessionInfo | null;
  sessionRef: RefObject<SessionInfo>;
  activePageId: string;
  activePageRef: RefObject<string>;
  canvasRef: RefObject<HTMLDivElement>;
  viewport: Viewport;
  loadState: (sessionId?: string, pageId?: string, rememberPage?: boolean) => Promise<BoardStateResponse | undefined>;
  showToast: (message: string) => void;
}

export function useBoardFiles({
  session, sessionRef, activePageId, activePageRef, canvasRef, viewport, loadState, showToast,
}: BoardFileOptions) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [exportingPdf, setExportingPdf] = useState<string | null>(null);

  const handleImportFiles = useCallback(async (files: FileList | File[] | null, options?: { pageRange?: string }) => {
    const list = files ? Array.from(files) : [];
    if (!list.length || !session) return;
    const pageAtImport = activePageId;
    let importedPage: string | undefined;
    for (const file of list) {
      showToast(`Đang nhập ${file.name}…`);
      try {
        const result = await api.importDocument(session.id, file, options);
        importedPage = result.pages?.[0]?.id ?? importedPage;
        if (result.truncated) {
          showToast(`Đã nhập ${result.importedPages}/${result.pageCount} trang từ ${file.name} (toàn bộ văn bản vẫn tìm được).`);
        } else {
          showToast(`Đã nhập ${file.name}`);
        }
      } catch (err) {
        showToast(`Lỗi nhập file: ${(err as Error).message}`);
      }
    }
    if (sessionRef.current?.id === session.id) {
      const page = activePageRef.current === pageAtImport ? importedPage || pageAtImport : activePageRef.current;
      await loadState(session.id, page ?? undefined, Boolean(importedPage && page === importedPage)).catch((error: Error) => showToast(error.message));
    }
  }, [activePageId, activePageRef, loadState, session, sessionRef, showToast]);

  useEffect(() => {
    const onPaste = (event: ClipboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) {
        return;
      }
      const items = event.clipboardData?.items;
      if (!items?.length) return;
      const imageFiles: File[] = [];
      for (const item of Array.from(items)) {
        if (item.kind === "file" && item.type.startsWith("image/")) {
          const blob = item.getAsFile();
          if (blob) {
            const ext = blob.type.split("/")[1] || "png";
            imageFiles.push(new File([blob], `clipboard_${Date.now()}.${ext}`, { type: blob.type }));
          }
        }
      }
      if (imageFiles.length > 0) {
        event.preventDefault();
        void handleImportFiles(imageFiles);
      }
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [handleImportFiles]);

  const handleExportPng = async () => {
    if (!session || !activePageId || !canvasRef.current) return;
    const { clientWidth: width, clientHeight: height } = canvasRef.current;
    try {
      const result = await api.captureBoardPng(session.id, activePageId, viewport, { width, height });
      downloadFile(result.url, "bang-trang.png");
      showToast("Đã tải ảnh PNG");
    } catch (error) {
      showToast(`Lỗi xuất PNG: ${(error as Error).message}`);
    }
  };

  const handleExportPdf = async (mode: "current" | "all" | "teacher_only") => {
    if (!session || !activePageId || exportingPdf) return;
    setExportingPdf("Đang xuất PDF bảng trắng…");
    try {
      const res = await api.exportPdf(session.id, activePageId, mode);
      downloadFile(res.url, res.filename);
      showToast(`Đã xuất ${res.filename}`);
    } catch (err) {
      showToast(`Lỗi xuất PDF: ${(err as Error).message}`);
    } finally {
      setExportingPdf(null);
    }
  };

  const handleExportJson = async () => {
    if (!session) return;
    try {
      const data = await api.exportJson(session.id);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      downloadFile(url, `${session.id}.json`);
      window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
      showToast("Đã tải file JSON sao lưu");
    } catch (err) {
      showToast(`Lỗi xuất JSON: ${(err as Error).message}`);
    }
  };

  const handleExportLecture = async (lectureId: string, format: "html" | "markdown" | "pdf") => {
    if (format === "pdf" && exportingPdf) return;
    if (format === "pdf") setExportingPdf("Đang xuất PDF bài giảng…");
    try {
      const result = await api.exportLecture(lectureId, format);
      downloadFile(result.url, result.filename);
      showToast(`Đã xuất bài giảng ${format.toUpperCase()}: ${result.filename}`);
    } catch (error) {
      showToast(`Lỗi xuất bài giảng: ${(error as Error).message}`);
    } finally {
      if (format === "pdf") setExportingPdf(null);
    }
  };

  return { fileInputRef, handleImportFiles, handleExportPng, handleExportPdf, handleExportJson, handleExportLecture, exportingPdf };
}

function downloadFile(url: string, filename: string) {
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
}
