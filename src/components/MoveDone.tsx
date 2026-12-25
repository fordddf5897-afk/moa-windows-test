// 0.20.0: 방주가 옮긴 뒤에 위에 나오는 알림 (몇 개, 되돌리기, 기록 보기, 그대로 둔 것과 이유) — [중복 찾기]와 [사진 고르기]가 같이 쓴다.
import { nameOf } from "../lib/media";
import type { JunkDone } from "../lib/types";
import { fmtSize } from "./BangjuHistory";
import { CloseIcon } from "./Icons";

const num = (n: number) => n.toLocaleString();

export function MoveDone({ done, unit = "개", where = "보관함으로", busy, onUndo, onHistory, onClose }: { done: JunkDone; unit?: string; where?: string; busy: boolean; onUndo: () => void; onHistory: () => void; onClose: () => void }) {
  return (
    <div className={"rn-done" + (done.failed_count ? " warn" : "")} role="status">
      <span>
        <b>
          {num(done.ok)}
          {unit}
          {done.bytes ? `(${fmtSize(done.bytes)})` : ""}
          {unit === "장" ? "을" : "를"} {where} 옮겼어요.
        </b>
        {done.failed_count > 0 && ` 그대로 둔 것 ${num(done.failed_count)}${unit}`}
      </span>
      {done.batch && (
        <button className="btn small" disabled={busy} onClick={onUndo}>
          되돌리기
        </button>
      )}
      <button className="link-btn inline" onClick={onHistory}>
        기록 보기
      </button>
      <button className="icon-btn small" aria-label="닫기" title="닫기" onClick={onClose}>
        <CloseIcon width={12} height={12} />
      </button>
      {done.failed_count > 0 && (
        <ul>
          {done.failed.slice(0, 6).map((f) => (
            <li key={f.path} title={f.path}>
              {nameOf(f.path)} — {f.why}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
