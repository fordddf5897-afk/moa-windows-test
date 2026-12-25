// 0.6.0: 바깥을 누르거나 Esc 로 닫히는 창 틀 (게임 정보·작품 고르기·찾은 기록·게임 일).
import { useEffect, useRef } from "react";

export function Modal({ label, className, onClose, children }: { label: string; className: string; onClose: () => void; children: React.ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const inside = () => !!box.current?.contains(document.activeElement);
    if (!inside()) box.current?.focus();
    // 누른 버튼이 사라지면([맞아요] 등) 포커스가 창 밖으로 나가서 Esc 가 듣지 않는다 → 그때는 여기서 받는다
    const lost = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || inside() || document.querySelector(".top-most")) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      close.current();
    };
    window.addEventListener("keydown", lost);
    return () => window.removeEventListener("keydown", lost);
  }, []);
  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <div
        ref={box}
        className={"modal " + className}
        role="dialog"
        aria-label={label}
        tabIndex={-1}
        onMouseDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            onClose();
          }
        }}
      >
        {children}
      </div>
    </div>
  );
}
