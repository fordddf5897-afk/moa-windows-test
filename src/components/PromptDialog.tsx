import { useEffect, useRef, useState } from "react";

interface Props {
  title: string;
  label?: string;
  initial?: string;
  placeholder?: string;
  confirmText?: string;
  /** Shown as a secondary button (e.g. "원래 이름으로"). */
  resetText?: string;
  onReset?: () => void;
  onConfirm: (value: string) => void;
  onCancel: () => void;
}

export function PromptDialog({ title, label, initial = "", placeholder, confirmText = "확인", resetText, onReset, onConfirm, onCancel }: Props) {
  const [value, setValue] = useState(initial);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    input.current?.focus();
    input.current?.select();
  }, []);
  return (
    <div className="modal-backdrop" onMouseDown={onCancel}>
      <form
        className="modal small"
        onMouseDown={(e) => e.stopPropagation()}
        onSubmit={(e) => {
          e.preventDefault();
          onConfirm(value);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            onCancel();
          }
        }}
      >
        <h3>{title}</h3>
        {label && <p className="muted">{label}</p>}
        <input ref={input} className="text-input" value={value} placeholder={placeholder} onChange={(e) => setValue(e.target.value)} />
        <div className="modal-actions">
          {resetText && onReset && (
            <button type="button" className="btn ghost" onClick={onReset} style={{ marginRight: "auto" }}>
              {resetText}
            </button>
          )}
          <button type="button" className="btn ghost" onClick={onCancel}>
            취소
          </button>
          <button type="submit" className="btn primary">
            {confirmText}
          </button>
        </div>
      </form>
    </div>
  );
}
