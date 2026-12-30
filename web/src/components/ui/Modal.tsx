import React, { useId, useLayoutEffect, useRef } from "react";
import { X } from "lucide-react";
import { cn } from "../../utils/cn";
import { Button } from "./Button";

export interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  footer?: React.ReactNode;
  maxWidthClass?: string;
  className?: string;
  children: React.ReactNode;
}

export function Modal({
  open, onClose, title, subtitle, footer, maxWidthClass = "max-w-md", className, children,
}: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const subtitleId = useId();

  useLayoutEffect(() => {
    if (!open) return;
    const dialog = ref.current;
    if (!dialog) return;
    dialog.showModal();
    dialog.querySelector<HTMLElement>("[data-autofocus]")?.focus();
    return () => dialog.close();
  }, [open]);

  if (!open) return null;
  return (
    <dialog
      ref={ref}
      className={cn("studio-modal", maxWidthClass, className)}
      aria-labelledby={titleId}
      aria-describedby={subtitle ? subtitleId : undefined}
      onCancel={(event) => { event.preventDefault(); onClose(); }}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
    >
      <div className="studio-modal-frame">
        <header className="studio-modal-header">
          <div className="min-w-0">
            <h2 id={titleId}>{title}</h2>
            {subtitle && <p id={subtitleId}>{subtitle}</p>}
          </div>
          <Button variant="ghost" size="icon" aria-label="Đóng" onClick={onClose}><X size={18} /></Button>
        </header>
        <div className="studio-modal-body">{children}</div>
        {footer && <footer className="studio-modal-footer">{footer}</footer>}
      </div>
    </dialog>
  );
}
