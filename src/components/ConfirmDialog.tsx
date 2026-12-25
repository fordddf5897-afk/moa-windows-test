// 0.5.0: '정말요?' 창 하나로 (Delete 키 공통 규칙). Enter = 하기, Esc = 취소.
import { useEffect, useRef } from "react";

export interface ConfirmState {
  title: string;
  lines: string[];
  confirmText: string;
  onConfirm: () => void;
  /** 0.15.0: 되돌릴 수 없는 일 — 처음에 [취소] 쪽을 골라 둔다 */
  careful?: boolean;
  cancelText?: string;
}

export function ConfirmDialog({ title, lines, confirmText, onConfirm, careful, cancelText, onClose }: ConfirmState & { onClose: () => void }) {
  const yes = useRef<HTMLButtonElement>(null);
  const no = useRef<HTMLButtonElement>(null);
  // 처음 열릴 때 한 번
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => (careful ? no : yes).current?.focus(), []);
  return (
    <div className="modal-backdrop top-most" onMouseDown={onClose}>
      <div
        className="modal small"
        role="alertdialog"
        aria-label={title}
        onMouseDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Escape") onClose();
        }}
      >
        <h3>{title}</h3>
        {lines.map((l, i) => (
          <p key={i} className={i ? "muted" : undefined}>
            {l}
          </p>
        ))}
        <div className="modal-actions">
          <button ref={no} className="btn ghost" onClick={onClose}>
            {cancelText ?? "취소"}
          </button>
          <button
            ref={yes}
            className={"btn " + (careful ? "danger" : "primary")}
            onClick={() => {
              onClose();
              onConfirm();
            }}
          >
            {confirmText}
          </button>
        </div>
      </div>
    </div>
  );
}
