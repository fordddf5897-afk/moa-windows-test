// 0.10.0: [용량 보기]에서 고른 폴더·파일을 보관함으로 (방주 1.11.0 의 usage.hold_check → 확인 → usage.hold).
// 0.11.0: [파일 찾기]에서 고른 것도 같은 창으로 (search.hold_check · search.hold).
// 옮겨도 되는지는 방주가 정한다: 윈도우·프로그램 폴더 등은 못 옮기고(까닭을 보여 줌), 위험한 것은 처음에 체크를 빼 둔다.
// 영구 삭제가 아니다. [기록]에서 되돌린다.

import { useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import type { HoldLevel, UsageHoldCheck, UsageHoldItem, UsageHoldResult } from "../lib/types";
import { fmtSize } from "./BangjuHistory";
import { useBangjuJob } from "./GameTools";
import { Modal } from "./Modal";
import { compare, HeaderCell, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

const LEVEL: Record<HoldLevel, string> = { ok: "괜찮음", caution: "주의", danger: "위험", block: "못 옮김" };
const RANK: Record<HoldLevel, number> = { ok: 0, caution: 1, danger: 2, block: 3 };
type Key = "name" | "level" | "size" | "path";

interface Props {
  api: Api;
  /** 어느 화면에서 고른 것인지 = 방주 주문 이름의 앞부분 */
  from: "usage" | "search";
  /** 주문에 같이 보낼 것 (용량 보기: path·stamp) */
  args?: Record<string, unknown>;
  items: string[];
  /** 옮긴 경로들 (없으면 빈 목록) */
  onClose: (moved: string[]) => void;
  onToast: (msg: string) => void;
}

export function HoldDialog({ api, from, args, items, onClose, onToast }: Props) {
  const run = useBangjuJob(api);
  const [info, setInfo] = useState<UsageHoldCheck | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [sort, setSort] = useState<Sort<Key>>({ key: "size", desc: true });
  const [busy, setBusy] = useState<{ done: number; total: number; text: string } | null>(null);
  const [result, setResult] = useState<UsageHoldResult | null>(null);
  const { widths, startResize } = useColumnWidths([190, 64, 84, 330, 230]);
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const cancel = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let on = true;
    api
      .bangjuCall<UsageHoldCheck>(`${from}.hold_check`, { ...args, items })
      .then((r) => {
        if (!on) return;
        setInfo(r);
        setSel(new Set(r.items.filter((x) => x.level === "ok" || x.level === "caution").map((x) => x.path)));
        setTimeout(() => cancel.current?.focus(), 0);
      })
      .catch((e) => on && setError(errorText(e)));
    return () => {
      on = false;
    };
    // 창을 열 때 한 번
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const rows = useMemo(() => {
    const val = (x: UsageHoldItem) => (sort.key === "size" ? x.size : sort.key === "level" ? RANK[x.level] : sort.key === "path" ? x.path : x.name);
    const out = [...(info?.items ?? [])].sort((a, b) => compare(val(a), val(b)) || compare(a.path, b.path));
    return sort.desc ? out.reverse() : out;
  }, [info, sort]);
  const can = rows.filter((x) => x.level !== "block");
  const picked = can.filter((x) => sel.has(x.path));
  const danger = picked.filter((x) => x.level === "danger").length;
  const blocked = rows.length - can.length;
  const set = (keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on));
  const pick = useDragPick({ isOn: (k) => sel.has(k), set, disabled: !!busy });
  const onSort = (k: Key) => setSort((s) => nextSort(s, k, k === "size" || k === "level"));

  const go = async () => {
    if (busy || !picked.length) return;
    setBusy({ done: 0, total: 0, text: "보관함으로 옮기는 중…" });
    try {
      const ev = await run(`${from}.hold`, { ...args, items: picked.map((x) => x.path), danger: danger > 0, confirmed: true }, (p) =>
        setBusy({ done: p.done ?? 0, total: p.total ?? 0, text: p.text || "보관함으로 옮기는 중…" }),
      );
      setBusy(null);
      if (ev.event === "job.failed") return setError(ev.error?.message ?? "옮기지 못했어요.");
      const r = ev.result as UsageHoldResult;
      if (r.failed.length || r.skipped.length) return setResult(r); // 못 옮긴 것이 있으면 까닭을 보여 준다
      onToast(`${r.ok.toLocaleString()}개(${fmtSize(r.bytes)})를 보관함으로 옮겼어요. [기록]에서 되돌릴 수 있어요.`);
      onClose(r.moved);
    } catch (e) {
      setBusy(null);
      setError(errorText(e));
    }
  };
  const close = () => !busy && onClose(result?.moved ?? []);

  return (
    <Modal label="보관함으로 옮기기" className="wide hold" onClose={close}>
      <h3>보관함으로 옮기기</h3>
      {error && <p className="error-text">{error}</p>}
      {!info && !error && <div className="empty">옮겨도 되는지 확인하는 중…</div>}
      {result && (
        <div className="bj-result warn">
          <p>
            <b>
              {result.ok.toLocaleString()}개({fmtSize(result.bytes)})를 보관함으로 옮겼어요.
            </b>{" "}
            {result.ok > 0 && "[기록]에서 되돌릴 수 있어요."}
          </p>
          <p>옮기지 못한 것 {(result.failed.length + result.skipped.length).toLocaleString()}개:</p>
          <ul>
            {[...result.failed, ...result.skipped].slice(0, 12).map((x) => (
              <li key={x.path}>
                {x.path} — {x.why}
              </li>
            ))}
          </ul>
        </div>
      )}
      {info && !result && (
        <>
          <p>
            <b>
              {picked.length.toLocaleString()}개 ({fmtSize(picked.reduce((a, x) => a + x.size, 0))}
              {picked.some((x) => x.partial) && " 이상"})
            </b>
            를 보관함으로 옮길까요?
            {danger > 0 && <span className="hold-danger"> 위험한 것 {danger.toLocaleString()}개가 들어 있어요. 이유를 꼭 읽어 주세요.</span>}
            {blocked > 0 && <span className="muted"> 옮길 수 없는 {blocked.toLocaleString()}개는 제외돼요.</span>}
          </p>
          <div className="candidate-list" role="table" aria-label="보관함으로 옮길 것" {...pick}>
            <div className="table-inner">
              <div className="candidate head" role="row" style={grid}>
                <input
                  type="checkbox"
                  title="모두 선택 / 모두 해제 (위험한 것은 하나씩)"
                  disabled={!!busy || !can.length}
                  checked={can.length > 0 && can.every((x) => x.level === "danger" || sel.has(x.path)) && picked.length > 0}
                  onChange={(e) => set(can.filter((x) => !e.target.checked || x.level !== "danger").map((x) => x.path), e.target.checked)}
                />
                <HeaderCell label="이름" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                <HeaderCell label="안전도" sortKey="level" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
                <HeaderCell label="용량" sortKey="size" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} align="right" />
                <div className="us-h">참고</div>
                <HeaderCell label="위치" sortKey="path" sort={sort} onSort={onSort} index={4} onResizeStart={startResize} />
              </div>
              {rows.map((x) => (
                <div
                  key={x.path}
                  role="row"
                  tabIndex={0}
                  data-pick={x.level === "block" ? undefined : x.path}
                  aria-selected={sel.has(x.path)}
                  style={grid}
                  className={"candidate" + (x.level === "block" ? " added" : sel.has(x.path) ? " picked" : "")}
                >
                  <input type="checkbox" tabIndex={-1} aria-label={x.name} disabled={x.level === "block" || !!busy} checked={sel.has(x.path)} onChange={(e) => set([x.path], e.target.checked)} />
                  <span className="unsure-name" title={x.path}>
                    {x.name}
                    {x.type === "dir" && <span className="muted"> · 파일 {x.files.toLocaleString()}개</span>}
                  </span>
                  <span className={"hold-level " + x.level}>{LEVEL[x.level]}</span>
                  <span className="candidate-num">
                    {fmtSize(x.size)}
                    {x.partial && " 이상"}
                  </span>
                  <span className="left-why hold-why" title={x.reasons.join("\n")}>
                    {x.reasons.join(" ")}
                  </span>
                  <span className="candidate-path">
                    <MiddleEllipsis text={x.path} />
                  </span>
                </div>
              ))}
              {rows.length === 0 && <div className="empty">계산 결과에 없는 것이에요. [다시 계산]을 눌러 주세요.</div>}
            </div>
          </div>
          <p className="muted">
            {info.quarantine.length > 0 && <>보관함: {info.quarantine.join(", ")} · </>}
            바로 지우지 않아서 [기록]에서 되돌릴 수 있어요. <b>같은 드라이브 안의 보관함으로 옮기는 것이라, 휴지통까지 비워야 빈 공간이 늘어나요.</b>
          </p>
        </>
      )}
      {busy && (
        <>
          <p>{busy.text}</p>
          <div className="bj-progress">
            <div className={"bj-progress-bar" + (busy.total ? "" : " busy")} style={busy.total ? { width: `${(busy.done / busy.total) * 100}%` } : undefined} />
          </div>
        </>
      )}
      <div className="modal-actions wrap">
        <button ref={cancel} className="btn ghost" disabled={!!busy} onClick={close}>
          {result || error ? "닫기" : "취소"}
        </button>
        {info && !result && !error && (
          <button className="btn primary" disabled={!picked.length || !!busy} onClick={() => void go()}>
            {busy ? "옮기는 중…" : `${picked.length.toLocaleString()}개 보관함으로 옮기기`}
          </button>
        )}
      </div>
    </Modal>
  );
}
