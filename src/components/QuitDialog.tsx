// 0.26.0: 하던 일이 있을 때 [완전히 종료]를 누르면 — 무엇을 하고 있고 종료하면 어떻게 되는지.
// 창을 숨기기만 하면 모두 계속되니 그 길도 같이 준다. 처음에는 [취소] (Enter 로 실수로 끝나지 않게).
import { useEffect, useRef } from "react";
import type { Doing } from "../lib/quit";

export function QuitDialog({ list, quitKey, onStay, onHide, onQuit }: { list: Doing[]; quitKey: string; onStay: () => void; onHide: () => void; onQuit: () => void }) {
  const no = useRef<HTMLButtonElement>(null);
  useEffect(() => no.current?.focus(), []);
  return (
    <div className="modal-backdrop top-most" onMouseDown={onStay}>
      <div
        className="modal small quit"
        role="alertdialog"
        aria-label="모아를 완전히 종료할까요?"
        onMouseDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Escape") onStay();
        }}
      >
        <h3>모아를 완전히 종료할까요?</h3>
        <p>지금 하고 있는 일이 있어요.</p>
        <ul className="quit-list">
          {list.map((d, i) => (
            <li key={i}>
              <b>{d.what}</b>
              <span className="muted">{d.note}</span>
            </li>
          ))}
        </ul>
        <p className="muted">숨기면 알림 아이콘에 남아서 모두 계속돼요.</p>
        <div className="modal-actions">
          <button ref={no} className="btn ghost" onClick={onStay}>
            취소
          </button>
          <button className="btn" onClick={onHide}>
            숨기기
          </button>
          <button className="btn danger" onClick={onQuit} title={quitKey ? `${quitKey}를 한 번 더 눌러도 돼요` : undefined}>
            완전히 종료
          </button>
        </div>
      </div>
    </div>
  );
}
