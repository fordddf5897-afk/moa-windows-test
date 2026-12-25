// 0.12.0: 게임 분류 (하고 싶은 것 · 하는 중 · 다 한 것 · 그만둔 것) 와 플레이 시간 조각들.
// - MarkBar: 게임 탭 위 막대 셋째 줄 — 분류로 골라 보기, [플레이 기록]·[압축 보관 추천…]
// - PlayInfo: 게임 정보 창의 플레이 시간·분류
// - markItems: 오른쪽 클릭 메뉴의 '분류'
// 분류는 모아가 가지고 있다 (marks.json). 방주나 게임 파일은 바뀌지 않는다.

import { agoText, dayText, fmtPlay, lastOf, MARK_ICON, MARK_LABEL, MARKS, secsOf } from "../lib/plays";
import type { GameMark, Play } from "../lib/types";
import type { MenuItem } from "./ContextMenu";

export type MarkFilter = GameMark | "" | "none";

export function markItems(now: GameMark | "", set: (m: GameMark | "") => void): MenuItem[] {
  return [
    ...MARKS.map((m) => ({ label: MARK_LABEL[m], checked: now === m, onClick: () => set(now === m ? "" : m) })),
    { label: "분류 없음", checked: !now, onClick: () => set("") },
  ];
}

export function MarkBar({
  counts,
  filter,
  total,
  onFilter,
  onPlays,
  onPack,
}: {
  counts: Record<GameMark | "none", number>;
  filter: MarkFilter;
  /** 지금까지 한 시간 모두 (초) */
  total: number;
  onFilter: (f: MarkFilter) => void;
  onPlays: () => void;
  /** 방주가 있어야 압축 보관을 할 수 있다 */
  onPack?: () => void;
}) {
  return (
    <div className="info-state">
      <span className="muted">분류</span>
      {([...MARKS, "none"] as (GameMark | "none")[]).map((k) => (
        <button
          key={k}
          className={"sort-btn" + (filter === k ? " on" : "")}
          disabled={!counts[k] && filter !== k}
          title={(k === "none" ? "아직 분류하지 않은 게임" : `게임을 오른쪽 클릭 → 분류 → ${MARK_LABEL[k]}`) + (filter === k ? "\n한 번 더 누르면 모두 보여요" : "\n누르면 이 게임만 보여요")}
          onClick={() => onFilter(filter === k ? "" : k)}
        >
          {k === "none" ? "없음" : MARK_LABEL[k]} <b>{counts[k].toLocaleString()}</b>
        </button>
      ))}
      {filter && (
        <button className="link-btn inline" onClick={() => onFilter("")}>
          모두 보기
        </button>
      )}
      <button className="link-btn inline" onClick={onPlays} title="모아에서 켠 게임을 언제 얼마나 했는지">
        플레이 기록{total >= 60 ? ` (${fmtPlay(total)})` : ""}
      </button>
      {onPack && (
        <button className="link-btn inline" onClick={onPack} title="다 했거나 오래 안 한 게임을 용량이 큰 것부터 보여 줘요. 고른 것만 압축해요">
          압축 보관 추천…
        </button>
      )}
    </div>
  );
}

/** 분류 고르기 (한 번 더 누르면 지운다). */
export function MarkPicker({ mark, onMark }: { mark: GameMark | ""; onMark: (m: GameMark | "") => void }) {
  return (
    <span className="us-seg mark-seg" role="group" aria-label="분류">
      {MARKS.map((m) => (
        <button key={m} className={mark === m ? "on" : ""} aria-pressed={mark === m} title={mark === m ? "한 번 더 누르면 분류를 지워요" : undefined} onClick={() => onMark(mark === m ? "" : m)}>
          {MARK_LABEL[m]}
        </button>
      ))}
    </span>
  );
}

export function PlayInfo({ plays, mark, onMark }: { plays: Play[]; mark: GameMark | ""; onMark: (m: GameMark | "") => void }) {
  const now = Date.now();
  const live = plays.find((p) => p.live);
  const last = lastOf(plays);
  return (
    <div className="play-info">
      <div>
        <span className="muted">플레이 시간</span>
        {plays.length ? (
          <span>
            <b>{fmtPlay(secsOf(plays))}</b> · {plays.length.toLocaleString()}번 · {live ? `지금 실행 중 (${fmtPlay(live.secs)}째)` : `마지막 ${agoText(last, now)}`}
          </span>
        ) : (
          <span className="muted">아직 없어요 — 모아에서 켠 것만 적어요</span>
        )}
      </div>
      <div>
        <span className="muted">분류</span>
        <MarkPicker mark={mark} onMark={onMark} />
      </div>
      {plays.length > 1 && (
        <details>
          <summary className="muted">최근에 한 것</summary>
          <ul>
            {[...plays]
              .reverse()
              .slice(0, 8)
              .map((p) => (
                <li key={p.start}>
                  <span>{dayText(p.start, new Date(p.start).getFullYear() !== new Date(now).getFullYear())}</span>
                  <span className="muted">{timesText(p)}</span>
                  <b>{fmtPlay(p.secs)}</b>
                </li>
              ))}
          </ul>
        </details>
      )}
    </div>
  );
}

const hm = (t: number) => {
  const d = new Date(t);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
};
/** 23:20 ~ 01:05 */
export const timesText = (p: Play) => `${hm(p.start)} ~ ${p.live ? "지금" : hm(p.end)}`;

/** 타일 귀퉁이의 분류 표시 */
export const markBadge = (m: GameMark | "") => (m ? { icon: MARK_ICON[m], text: MARK_LABEL[m], kind: m } : undefined);
