// Sort buttons above the 전체 / category lists. Pressing the active
// button again flips the order (no separate up/down button).
// 0.15.0: the 게임 tab has more to choose, so there it is one entry of ViewBar (`sortChoice`).
import type { SortKey } from "../lib/types";
import { SORT_DEFAULT_DESC } from "../lib/search";
import type { ViewChoice } from "./ViewBar";

const LABEL: Record<SortKey, string> = {
  name: "이름",
  installed: "설치한 날",
  launches: "많이 쓴 순",
  recent: "최근 실행",
  played: "플레이 시간",
};

/** The current order in words, so the arrow never has to be guessed. */
const ORDER_TEXT: Record<SortKey, [asc: string, desc: string]> = {
  name: ["가 → 하", "하 → 가"],
  installed: ["오래된 것부터", "최근에 설치한 것부터"],
  launches: ["적게 쓴 것부터", "많이 쓴 것부터"],
  recent: ["오래전에 쓴 것부터", "최근에 쓴 것부터"],
  played: ["조금 한 것부터", "오래 한 것부터"],
};

type Props = {
  sortBy: SortKey;
  desc: boolean;
  onChange: (sortBy: SortKey, desc: boolean) => void;
};

/** 게임 탭: 정렬 버튼 하나. 이름을 누르면 반대로, ▾ 로 다른 기준을 고른다. (목록에서 지금 기준을 다시 눌러도 반대로) */
export function sortChoice({ sortBy, desc, onChange }: Props): ViewChoice {
  return {
    label: "정렬",
    value: `${LABEL[sortBy]} ${desc ? "↓" : "↑"}`,
    title: `지금은 ${ORDER_TEXT[sortBy][desc ? 1 : 0]} · 누르면 ${ORDER_TEXT[sortBy][desc ? 0 : 1]}`,
    onFlip: () => onChange(sortBy, !desc),
    items: (Object.keys(LABEL) as SortKey[]).map((k) => {
      const on = k === sortBy;
      return { label: LABEL[k], checked: on, stay: on, hint: on ? `${ORDER_TEXT[k][desc ? 1 : 0]} ${desc ? "↓" : "↑"}` : undefined, onClick: () => onChange(k, on ? !desc : SORT_DEFAULT_DESC[k]) };
    }),
  };
}

export function SortBar({ sortBy, desc, onChange }: Props) {
  return (
    <div className="sort-bar">
      <span className="sort-title">정렬</span>
      {(Object.keys(LABEL) as SortKey[]).filter((k) => k !== "played").map((k) => {
        const on = k === sortBy;
        return (
          <button
            key={k}
            className={"sort-btn" + (on ? " on" : "")}
            title={on ? `${ORDER_TEXT[k][desc ? 1 : 0]} · 한 번 더 누르면 반대로` : `${LABEL[k]}으로 정렬`}
            onClick={() => onChange(k, on ? !desc : SORT_DEFAULT_DESC[k])}
          >
            {LABEL[k]}
            {on && <span className="sort-arrow">{desc ? "↓" : "↑"}</span>}
          </button>
        );
      })}
      <span className="sort-order">{ORDER_TEXT[sortBy][desc ? 1 : 0]}</span>
    </div>
  );
}
