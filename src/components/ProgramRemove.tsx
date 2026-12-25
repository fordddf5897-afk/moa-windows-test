// 0.16.0: 설치한 프로그램 제거 창 (0.8.0 RemoveDialog 에서 나눔). 타일의 '컴퓨터에서 지우기'와 [프로그램 지우기] 화면이 같이 쓴다.
// 방주가 자기 확인 창을 띄우고, 거기서 사람이 [제거]를 눌러야 시작한다(programs.remove). 여러 개면 차례로.
// 끝나면 남은 찌꺼기를 여기서 골라 치운다(programs.clean — [기록]에서 되돌린다).

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { useHold } from "../lib/quitHold";
import { DELETE_KEY } from "../lib/deleteKey";
import { setMany, useDragPick } from "../lib/dragPick";
import type { CleanResult, Leftover, ProgramRemoveResult } from "../lib/types";
import { fmtSize } from "./BangjuHistory";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { useBangjuJob, type JobProgress } from "./GameTools";
import { Modal } from "./Modal";
import { compare, HeaderCell, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

type Phase =
  | { kind: "run"; p: JobProgress; job: string | null }
  | { kind: "left"; r: ProgramRemoveResult }
  | { kind: "clean"; r: ProgramRemoveResult; p: JobProgress }
  | { kind: "done"; lines: string[] }
  | { kind: "error"; message: string; window?: boolean };

export function ProgramRemoveDialog({
  api,
  keys,
  name,
  caution = false,
  other,
  onClose,
  onToast,
}: {
  api: Api;
  /** 설치 목록의 자리 (programs.find · programs.list 의 key) */
  keys: string[];
  name: string;
  /** 백신·공용 구성 요소처럼 조심할 것도 (설명은 방주 확인 창에 나온다) */
  caution?: boolean;
  /** 안 됐을 때 같이 보여 줄 버튼 (타일: 목록에서만 빼기) */
  other?: React.ReactNode;
  /** gone: 하나라도 실제로 제거됨 */
  onClose: (gone: boolean) => void;
  onToast: (m: string) => void;
}) {
  const run = useBangjuJob(api);
  const [phase, setPhase] = useState<Phase>({ kind: "run", job: null, p: { done: 0, total: 0, text: "확인하는 중…" } });
  const [last, setLast] = useState(false); // '나머지는 하지 않기'를 눌렀는지
  const gone = useRef(false);
  const first = useRef<HTMLButtonElement>(null);
  const alive = useRef(true);
  const busy = phase.kind === "run" || phase.kind === "clean";
  useHold(
    phase.kind === "run"
      ? { what: keys.length > 1 ? `프로그램 ${keys.length}개 제거` : "프로그램 제거", note: "제거는 그대로 진행돼요. 남은 찌꺼기는 [프로그램 지우기]에서 다시 찾을 수 있어요.", cmd: "programs.remove" }
      : phase.kind === "left"
        ? { what: "남은 찌꺼기 고르기", note: "종료하면 이 목록이 닫혀요. [프로그램 지우기]에서 다시 찾을 수 있어요." }
        : null,
  );

  useEffect(() => first.current?.focus(), [phase.kind]);
  // 방주 확인 창·제거 창이 앞에 뜨는 동안 모아가 (팝업처럼) 숨지 않게 붙잡아 둔다. 닫으면 놓는다.
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      api.holdWindow(false).catch(() => {});
    };
  }, [api]);
  // 찌꺼기를 고르는 동안 방주가 (5분 쉬면) 꺼지지 않게 — 꺼지면 찾아 둔 목록을 잊는다
  useEffect(() => {
    if (phase.kind !== "left") return;
    const keep = async () => {
      if ((await api.bangjuStatus()).connected) await api.bangjuCall("ping"); // 이미 꺼졌으면 다시 켜지 않는다
    };
    const t = window.setInterval(() => void keep().catch(() => {}), 120_000);
    return () => window.clearInterval(t);
  }, [api, phase.kind]);

  const fail = useCallback((e: { message: string; reason?: string } | undefined) => {
    setPhase({ kind: "error", message: e?.message ?? "알 수 없는 오류가 났어요.", window: e?.reason === "protected" || e?.reason === "no_uninstaller" });
  }, []);

  const remove = useCallback(async () => {
    await api.holdWindow(true).catch(() => {});
    try {
      const ev = await run(
        "programs.remove",
        { ...(keys.length > 1 ? { keys } : { key: keys[0] }), ...(caution ? { caution } : {}), confirmed: true },
        (p) => setPhase((ph) => (ph.kind === "run" ? { ...ph, p } : ph)),
        (job) => setPhase((ph) => (ph.kind === "run" ? { ...ph, job } : ph)),
      );
      if (ev.event === "job.failed") return fail(ev.error);
      const r = ev.result as ProgramRemoveResult;
      if (r.declined) {
        onToast(r.message);
        return onClose(false);
      }
      const each = r.programs ?? [r];
      if (each.some((x) => x.status === "removed")) gone.current = true;
      if (r.leftovers.length || each.some((x) => x.status !== "removed")) setPhase({ kind: "left", r });
      else setPhase({ kind: "done", lines: [each.length > 1 ? r.message : `'${r.name}'을(를) 제거했어요.`, "남은 파일·레지스트리는 없어요. 깨끗해요."] });
    } catch (e) {
      fail({ message: errorText(e) });
    } finally {
      if (alive.current) await api.holdWindow(true, true).catch(() => {}); // 제거 창이 끝났으니 앞으로
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, run, fail]);
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void remove();
  }, [remove]);

  const openBangju = async (program?: string) => {
    try {
      await api.bangjuOpen("programs", program);
      onClose(gone.current);
    } catch (e) {
      onToast(errorText(e));
    }
  };
  const skip = async (job: string, all: boolean) => {
    if (all) setLast(true);
    try {
      await api.bangjuCall("programs.skip", { job, ...(all ? { all } : {}) });
    } catch (e) {
      onToast(errorText(e));
    }
  };
  const close = () => {
    if (!busy) onClose(gone.current);
  };
  const clean = async (r: ProgramRemoveResult, ids: number[]) => {
    setPhase({ kind: "clean", r, p: { done: 0, total: ids.length, text: "" } });
    try {
      const ev = await run("programs.clean", { token: r.token, ids, confirmed: true }, (p) => setPhase((ph) => (ph.kind === "clean" ? { ...ph, p } : ph)));
      if (ev.event === "job.failed") return fail(ev.error);
      const c = ev.result as CleanResult;
      const rest = r.leftovers.filter((l) => !c.done?.includes(l.id));
      if (!c.failed_count) onToast(`찌꺼기 ${c.ok.toLocaleString()}개를 치웠어요. [방주] 탭 [기록]에서 되돌릴 수 있어요`);
      if (!rest.length && !c.failed_count) return onClose(gone.current);
      setPhase({ kind: "left", r: { ...r, leftovers: rest, still: null, status: "cleaned", message: "", failed: c.failed } });
    } catch (e) {
      fail({ message: errorText(e) });
    }
  };
  const left = phase.kind === "left" || phase.kind === "clean" ? phase.r : null;

  return (
    <Modal label="프로그램 제거" className={"remove-dialog" + (left?.leftovers.length ? " wide" : "")} onClose={close}>
      <h3>{left?.leftovers.length ? `남은 찌꺼기 · ${left.name}` : `지우기 · ${name}`}</h3>

      {phase.kind === "run" && (
        <>
          <p>{phase.p.phase === "ask" ? "방주 확인 창이 떴어요. 거기서 [제거]나 [취소]를 눌러 주세요." : phase.p.text || "방주가 하는 중…"}</p>
          <div className="bj-progress">
            <div className={"bj-progress-bar" + (phase.p.total ? "" : " busy")} style={phase.p.total ? { width: `${(phase.p.done / phase.p.total) * 100}%` } : undefined} />
          </div>
          {phase.p.phase === "run" && <p className="muted">제거 창이 다 끝났는데도 여기가 안 바뀌면 [그만 기다리기]를 눌러 주세요. 제거 프로그램은 건드리지 않아요.</p>}
          <div className="modal-actions">
            {phase.p.phase === "run" && phase.job && (
              <>
                {keys.length > 1 && (
                  <button className="btn ghost" disabled={last} onClick={() => void skip(phase.job!, true)}>
                    나머지는 하지 않기
                  </button>
                )}
                <button className="btn ghost" onClick={() => void skip(phase.job!, false)}>
                  그만 기다리기
                </button>
              </>
            )}
          </div>
        </>
      )}

      {left && (
        <LeftoverList
          r={left}
          busy={phase.kind === "clean" ? phase.p : null}
          onClean={(ids) => void clean(left, ids)}
          onReveal={(l) => void api.revealPath(l.path).catch((e) => onToast(errorText(e)))}
          onWindow={() => void openBangju(left.still ? left.key : undefined)}
          onClose={close}
        />
      )}

      {(phase.kind === "done" || phase.kind === "error") && (
        <>
          {phase.kind === "error" ? (
            <p className="bj-pre">{phase.message}</p>
          ) : (
            <div className="bj-result">
              {phase.lines.map((l, i) => (
                <p key={i}>{l}</p>
              ))}
            </div>
          )}
          <div className="modal-actions">
            {phase.kind === "error" && phase.window && (
              <button className="btn" onClick={() => void openBangju(keys[0])}>
                방주 창에서 보기
              </button>
            )}
            {phase.kind === "error" && !gone.current && other}
            <button ref={first} className="btn primary" onClick={close}>
              확인
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}

// ---------------------------------------------------------------- 남은 찌꺼기 고르기
type LeftKey = "path" | "confidence" | "size" | "reason";
const KIND: Record<Leftover["kind"], string> = { dir: "폴더", file: "파일", shortcut: "바로 가기", regkey: "레지스트리", regvalue: "시작 프로그램" };
const CONF_ORDER = { high: 0, medium: 1, low: 2 };

function LeftoverList({
  r,
  busy,
  onClean,
  onReveal,
  onWindow,
  onClose,
}: {
  r: ProgramRemoveResult;
  busy: JobProgress | null;
  onClean: (ids: number[]) => void;
  onReveal: (l: Leftover) => void;
  onWindow: () => void;
  onClose: () => void;
}) {
  /** 여러 개를 한꺼번에 제거했을 때: 다 되지 않은 것들 (하나만 했으면 null) */
  const many = r.status !== "cleaned" && (r.programs?.length ?? 0) > 1 ? r.programs!.filter((x) => x.status !== "removed") : null;
  const [sel, setSel] = useState<Set<number>>(() => new Set(r.leftovers.filter((l) => l.checked).map((l) => l.id)));
  const [sort, setSort] = useState<Sort<LeftKey>>({ key: "confidence", desc: false });
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const { widths, startResize } = useColumnWidths([310, 88, 74, 260]);
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const rows = useMemo(() => {
    const val = (l: Leftover): string | number => (sort.key === "confidence" ? CONF_ORDER[l.confidence] : sort.key === "size" ? l.size : sort.key === "reason" ? l.reason : l.path);
    const out = [...r.leftovers].sort((a, b) => compare(val(a), val(b)) || compare(a.path, b.path));
    return sort.desc ? out.reverse() : out;
  }, [r.leftovers, sort]);
  const picked = r.leftovers.filter((l) => sel.has(l.id) && !l.needs_admin);
  const size = picked.reduce((a, l) => a + l.size, 0);
  const admin = r.leftovers.filter((l) => l.needs_admin).length;
  const toggle = (id: number) =>
    setSel((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const go = (always: boolean) => {
    if (!picked.length || busy) return;
    const ids = picked.map((l) => l.id);
    const risky = picked.filter((l) => l.save_hint || l.confidence === "low").length;
    if (!risky && !always) return onClean(ids);
    setAsk({
      title: "남은 찌꺼기 치우기",
      lines: [
        `선택한 ${picked.length.toLocaleString()}개를 치울까요?`,
        (risky ? `그중 ${risky.toLocaleString()}개는 세이브가 있을 수 있거나 확실하지 않은 것이에요. ` : "") + "[방주] 탭 [기록]에서 되돌릴 수 있어요.",
      ],
      confirmText: "치우기",
      onConfirm: () => onClean(ids),
    });
  };
  const onSort = (k: LeftKey) => setSort((s) => nextSort(s, k, k === "size"));
  const pick = useDragPick({ isOn: (k) => sel.has(Number(k)), set: (keys, on) => setSel((s) => setMany(s, keys.map(Number), on)), disabled: !!busy });
  return (
    <div
      className="leftovers"
      onKeyDown={(e) => {
        if (e.key !== DELETE_KEY || e.shiftKey || e.ctrlKey || e.altKey || ask) return;
        e.preventDefault();
        e.stopPropagation();
        go(true);
      }}
    >
      {many ? (
        <>
          <div className={"bj-result" + (many.length ? " warn" : "")}>
            <p>
              <b>{r.message}</b>
            </p>
            {many.length > 0 && (
              <ul>
                {many.map((x) => (
                  <li key={x.key}>
                    <b>{x.name}</b> — {x.message} {x.still?.reasons[0] ?? ""}
                  </li>
                ))}
              </ul>
            )}
          </div>
          {r.leftovers.length > 0 && (
            <p>
              남은 것 {r.leftovers.length.toLocaleString()}개를 찾았어요. <b>선택한 것만</b> 치워요 — 파일은 보관함으로, 레지스트리는 백업한 뒤에요.
            </p>
          )}
        </>
      ) : r.still ? (
        <div className="bj-result warn">
          <p>
            <b>{r.message || "아직 설치 목록에 남아 있어요."}</b>
          </p>
          <p>{r.still.reasons.join(" ")}</p>
        </div>
      ) : r.status === "removed" ? (
        <p>
          제거했어요. 남은 것 {r.leftovers.length.toLocaleString()}개를 찾았어요. <b>선택한 것만</b> 치워요 — 파일은 보관함으로, 레지스트리는 백업한 뒤에요.
        </p>
      ) : (
        <p>남은 것 {r.leftovers.length.toLocaleString()}개가 있어요.</p>
      )}
      {!!r.failed?.length && (
        <div className="bj-result warn">
          <p>치우지 못한 것:</p>
          <ul>
            {r.failed.slice(0, 5).map((f) => (
              <li key={f.path}>
                {f.path} — {f.why}
              </li>
            ))}
          </ul>
        </div>
      )}
      {r.leftovers.length > 0 && (
        <>
          <div className="candidate-list" role="table" aria-label="남은 찌꺼기" {...pick}>
            <div className="table-inner">
              <div className="candidate head" role="row" style={grid}>
                <input
                  type="checkbox"
                  title="모두 선택 / 모두 해제"
                  disabled={!!busy || admin === r.leftovers.length}
                  checked={picked.length > 0 && picked.length === r.leftovers.length - admin}
                  onChange={() => setSel(picked.length === r.leftovers.length - admin ? new Set() : new Set(r.leftovers.filter((l) => !l.needs_admin).map((l) => l.id)))}
                />
                <HeaderCell label="남은 것" sortKey="path" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                <HeaderCell label="확실한 정도" sortKey="confidence" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
                <HeaderCell label="크기" sortKey="size" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} align="right" />
                <HeaderCell label="이유" sortKey="reason" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} />
              </div>
              {rows.map((l) => (
                <div key={l.id} role="row" data-pick={l.needs_admin ? undefined : l.id} tabIndex={0} style={grid} className={"candidate" + (l.needs_admin ? " added" : sel.has(l.id) ? " picked" : "")} onDoubleClick={() => !l.kind.startsWith("reg") && onReveal(l)}>
                  <input type="checkbox" aria-label={l.path} disabled={l.needs_admin || !!busy} checked={sel.has(l.id) && !l.needs_admin} onChange={() => toggle(l.id)} />
                  <span className="candidate-path">
                    <em className="left-kind">{KIND[l.kind]}</em>
                    <MiddleEllipsis text={l.path} />
                  </span>
                  <span className={"conf " + l.confidence}>{l.confidence_label}</span>
                  <span className="candidate-num">{l.kind.startsWith("reg") ? "" : fmtSize(l.size)}</span>
                  <span className="left-why" title={l.reason}>
                    {l.needs_admin && "🛡 관리자 권한 필요 · "}
                    {l.save_hint && "⚠ 세이브 주의 · "}
                    {l.reason}
                  </span>
                </div>
              ))}
            </div>
          </div>
          <p className="muted">
            <b className="conf high">확실</b> 설치 폴더, 없어진 파일을 가리키는 바로 가기 등 (미리 체크) · <b className="conf medium">가능성 높음</b> 이름이 똑같은 폴더·레지스트리 · <b className="conf low">애매</b> 이름 일부만 겹침
            {admin > 0 && (
              <>
                <br />
                🛡 {admin.toLocaleString()}개는 관리자 권한이 있어야 해요. 방주 창 [프로그램 지우기]에서 [관리자 권한으로 다시 열기]를 누른 뒤 [남은 폴더]·[남은 레지스트리]에서 지울 수 있어요.
              </>
            )}
          </p>
        </>
      )}
      {busy && (
        <div className="bj-progress">
          <div className={"bj-progress-bar" + (busy.total ? "" : " busy")} style={busy.total ? { width: `${Math.min(100, (busy.done / busy.total) * 100)}%` } : undefined} />
        </div>
      )}
      <div className="modal-actions wrap">
        {(admin > 0 || r.still || !!many?.length) && (
          <button className="btn" disabled={!!busy} onClick={onWindow}>
            방주 창에서 보기
          </button>
        )}
        <button className="btn ghost" disabled={!!busy} onClick={onClose}>
          {r.leftovers.length ? "그대로 두고 닫기" : "닫기"}
        </button>
        {r.leftovers.length > 0 && (
          <button className="btn primary" disabled={!picked.length || !!busy} onClick={() => go(false)}>
            {busy ? "치우는 중…" : picked.length ? `선택한 ${picked.length.toLocaleString()}개 치우기${size ? ` (${fmtSize(size)})` : ""}` : "치울 것을 선택해 주세요"}
          </button>
        )}
      </div>
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </div>
  );
}
