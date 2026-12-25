// 0.22.0: 자동 분류의 기준 하나를 추가하거나 고치는 창 (방주 창의 '기준 고치기'와 같은 칸).
// 쓸 수 있는 기준인지는 방주가 본다 (rules.check). 저장은 부른 화면이 한다.
import { useEffect, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { takeDrops } from "../lib/dropTarget";
import { example, splitExt, splitWords, withDate } from "../lib/rules";
import type { SortCheck, SortRule } from "../lib/types";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { Modal } from "./Modal";

const DATES = [
  ["", "나누지 않음"],
  ["{year}", "연도별"],
  ["{year}-{month}", "달마다"],
  ["{year}-{month}-{day}", "날마다"],
] as const;
const whole = (text: string) => Math.max(0, Math.min(3650, Math.floor(Number(text) || 0)));
const size = (text: string) => Math.max(0, Math.min(1_000_000, Number(text) || 0));

interface Props {
  api: Api;
  rule: SortRule;
  /** 새로 만드는 것인지 */
  fresh: boolean;
  kinds: [string, string][];
  onSave: (r: SortRule) => void;
  onClose: () => void;
}

export function RuleEditor({ api, rule, fresh, kinds, onSave, onClose }: Props) {
  const [r, setR] = useState(rule);
  // 글로 적는 칸은 적은 그대로 두고, 저장할 때 나눈다
  const [ext, setExt] = useState(rule.ext.join(", "));
  const [words, setWords] = useState(rule.name_contains.join(", "));
  const [days, setDays] = useState(rule.older_than_days ? String(rule.older_than_days) : "");
  const [mb, setMb] = useState(rule.min_size_mb ? String(rule.min_size_mb) : "");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const first = useRef<HTMLInputElement>(null);
  const alive = useRef(true);
  const put = (patch: Partial<SortRule>) => {
    setProblem("");
    setR((x) => ({ ...x, ...patch }));
  };
  useEffect(() => {
    alive.current = true;
    first.current?.focus();
    first.current?.select();
    return () => void (alive.current = false);
  }, []);
  useEffect(() => takeDrops({ title: "여기에 놓으면 그 폴더로 옮기게 해요", hint: "저장을 눌러야 바뀌어요", onDrop: (paths) => paths[0] && put({ action: "move", move_to: paths[0] }) }), []);
  const browse = async () => {
    const p = await api.pickFolder("옮길 폴더 선택");
    if (p) put({ move_to: p });
  };
  const move = r.action === "move";
  const date = DATES.find(([d]) => d && r.move_to.endsWith(d) && withDate(r.move_to, d) === r.move_to)?.[0] ?? (r.move_to.includes("{") ? null : "");

  const save = async () => {
    if (busy) return;
    const out: SortRule = {
      ...r,
      name: r.name.trim() || "이름 없는 기준",
      ext: splitExt(ext),
      name_contains: splitWords(words),
      older_than_days: whole(days),
      min_size_mb: size(mb),
      move_to: move ? r.move_to.trim() : "",
      by_taken: move && r.by_taken,
    };
    setBusy(true);
    try {
      const c = await api.bangjuCall<SortCheck>("rules.check", { rule: out });
      if (!alive.current) return;
      if (c.problem) return setProblem(c.problem);
      if (!c.all) return onSave(out);
      setAsk({
        title: "조건이 없어요",
        lines: ["조건이 하나도 없어서, 위의 기준에 걸리지 않은 파일이 모두 이 기준으로 옮겨져요. 이 아래의 기준은 쓰이지 않아요.", "그대로 저장할까요?"],
        confirmText: "저장",
        careful: true,
        onConfirm: () => onSave(out),
      });
    } catch (e) {
      if (alive.current) setProblem(errorText(e));
    } finally {
      if (alive.current) setBusy(false);
    }
  };

  return (
    <Modal label={fresh ? "기준 추가" : "기준 고치기"} className="wide rl-edit" onClose={onClose}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <h3>{fresh ? "기준 추가" : "기준 고치기"}</h3>
        <label className="rl-field">
          <span>이름</span>
          <input ref={first} className="text-input compact" value={r.name} maxLength={80} onChange={(e) => put({ name: e.target.value })} />
        </label>

        <fieldset>
          <legend>
            이런 파일이면 <span className="muted">비워 두면 상관없어요</span>
          </legend>
          <label className="rl-field">
            <span>종류</span>
            <select value={r.kind} onChange={(e) => put({ kind: e.target.value })}>
              <option value="">상관없음</option>
              {kinds.map(([k, text]) => (
                <option key={k} value={k}>
                  {text}
                </option>
              ))}
            </select>
          </label>
          <label className="rl-field">
            <span>확장자</span>
            <input className="text-input compact" value={ext} placeholder="예: jpg, png" onChange={(e) => (setProblem(""), setExt(e.target.value))} />
          </label>
          <label className="rl-field">
            <span>이름에 들어간 글자</span>
            <input className="text-input compact" value={words} placeholder="예: 스크린샷, Screenshot (하나라도 들어 있으면)" onChange={(e) => (setProblem(""), setWords(e.target.value))} />
          </label>
          <div className="rl-pair">
            <label className="rl-field">
              <span>오래된 것만</span>
              <input type="number" min={0} max={3650} className="text-input compact" value={days} placeholder="상관없음" onChange={(e) => setDays(e.target.value)} />
              <em>일 넘게 안 고친 것</em>
            </label>
            <label className="rl-field">
              <span>큰 것만</span>
              <input type="number" min={0} step="any" className="text-input compact" value={mb} placeholder="상관없음" onChange={(e) => setMb(e.target.value)} />
              <em>MB 이상</em>
            </label>
          </div>
        </fieldset>

        <fieldset>
          <legend>이렇게 해요</legend>
          <label className="check">
            <input type="radio" name="rl-do" checked={move} onChange={() => put({ action: "move" })} />
            <span>이 폴더로 옮기기</span>
          </label>
          <div className={"rl-to" + (move ? "" : " off")}>
            <div className="rl-path">
              <input className="text-input compact" aria-label="옮길 폴더" disabled={!move} value={r.move_to} placeholder="예: D:\받은 사진" onChange={(e) => put({ move_to: e.target.value })} />
              <button type="button" className="btn small" disabled={!move} onClick={() => void browse()}>
                폴더 선택…
              </button>
            </div>
            <label className="rl-field">
              <span>날짜 폴더로 나누기</span>
              <select disabled={!move || !r.move_to.trim()} value={date ?? "own"} onChange={(e) => e.target.value !== "own" && put({ move_to: withDate(r.move_to, e.target.value as (typeof DATES)[number][0]) })}>
                {DATES.map(([d, text]) => (
                  <option key={d} value={d}>
                    {text}
                  </option>
                ))}
                {date === null && <option value="own">직접 적은 대로</option>}
              </select>
            </label>
            {move && r.move_to.includes("{") && (
              <>
                <p className="muted rl-example" title={example(r.move_to)}>
                  예: {example(r.move_to)}
                </p>
                <label className="check" title="휴대폰·카메라 사진에 저장된 촬영 날짜로 폴더를 나눠요. 아이폰 HEIC도 돼요.">
                  <input type="checkbox" checked={r.by_taken} onChange={(e) => put({ by_taken: e.target.checked })} />
                  <span>
                    사진은 찍은 날짜로 <span className="muted">(날짜 정보가 없으면 수정한 날짜)</span>
                  </span>
                </label>
              </>
            )}
          </div>
          <label className="check">
            <input type="radio" name="rl-do" checked={!move} onChange={() => put({ action: "quarantine" })} />
            <span>
              보관함으로 옮기기 <span className="muted">(지우기 — [기록]에서 되돌릴 수 있어요)</span>
            </span>
          </label>
        </fieldset>

        {problem && (
          <div className="fv-warn" role="alert">
            {problem}
          </div>
        )}
        <div className="modal-actions">
          <label className="check rl-on">
            <input type="checkbox" checked={r.enabled} onChange={(e) => put({ enabled: e.target.checked })} />
            <span>이 기준 켜기</span>
          </label>
          <button type="button" className="btn ghost" onClick={onClose}>
            취소
          </button>
          <button type="submit" className="btn primary" disabled={busy}>
            저장
          </button>
        </div>
      </form>
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </Modal>
  );
}
