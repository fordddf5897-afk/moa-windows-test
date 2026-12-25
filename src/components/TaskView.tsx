// 0.15.0: 모아 in 의 방주 [작업 관리] (방주 1.16.0 의 tasks.* 주문, 방주 창과 같은 core/tasks.py · core/startup.py).
// - 실행 중인 프로그램: 보는 동안만 3초마다 새로 읽는다. 끝내기는 '닫기'를 먼저 보내고, 안 꺼진 것만 강제로 끝낼지 다시 묻는다.
// - 시작할 때 켜지는 프로그램: 등록은 그대로 두고 켜짐·꺼짐 표시만 바꾼다.
// 끝내면 안 되는 것(윈도우 핵심·방주·모아)은 방주가 막는다. 줄마다 온 lock 이 그 이유다. 계산은 lib/tasks.ts.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import { useListKeys } from "../lib/listKeys";
import { endLines, endSummary, failLines, filterRows, groupTasks, keepOrder, LOCK_TEXT, mergeEnd, sortRows, sortStartup, startupLines, stateText, TASK_FILTERS, type StartupSort, type TaskFilter, type TaskKind, type TaskSort } from "../lib/tasks";
import { useFileIcons } from "../lib/fileIcons";
import type { StartupRow, TaskEnd, TaskInfo, TaskList, TaskRow } from "../lib/types";
import { RowIcon } from "./AppIcon";
import { fmtSize } from "./BangjuHistory";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { useBangjuJob } from "./GameTools";
import { HeaderCell, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

const EVERY = 3_000;
const EVERY_AWAY = 12_000; // 모아가 떠 있지만 다른 창을 쓰는 중
const num = (n: number) => n.toLocaleString();
/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로. */
const kept = { page: "run" as "run" | "boot", view: "all" as TaskFilter, shut: new Set<TaskKind>(), sort: { key: "mem", desc: true } as Sort<TaskSort>, boot: { key: "state", desc: false } as Sort<StartupSort> };

interface Props {
  api: Api;
  /** 모아 창이 떠 있는지 (숨어 있으면 읽지 않는다) */
  shown: boolean;
  onBack: () => void;
  onOpenWindow: () => void;
  onToast: (msg: string) => void;
}

export function TaskView({ api, shown, onBack, onOpenWindow, onToast }: Props) {
  const [page, setPage] = useState(kept.page);
  const [head, setHead] = useState<TaskList["memory"] | null>(null);
  useEffect(() => {
    kept.page = page;
  }, [page]);
  return (
    <div className="bangju us tk">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack} title="방주 탭 처음으로">
          ← 방주
        </button>
        <div className="section-title bj-hist-title">작업 관리</div>
        {head && (
          <span className="muted tk-head">
            메모리 {head.used_pct.toFixed(0)}% ({fmtSize(head.used)} / {fmtSize(head.total)}) · CPU {head.cpu_pct.toFixed(0)}%
          </span>
        )}
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창에서는 AI에게 묻기·PC 상태 알림·관리자 권한으로 다시 열기를 쓸 수 있어요">
          방주 창에서 열기
        </button>
      </div>
      <div className="us-seg tk-pages" role="tablist">
        <button role="tab" aria-selected={page === "run"} className={page === "run" ? "on" : ""} onClick={() => setPage("run")}>
          실행 중인 프로그램
        </button>
        <button role="tab" aria-selected={page === "boot"} className={page === "boot" ? "on" : ""} onClick={() => setPage("boot")}>
          시작할 때 켜지는 프로그램
        </button>
      </div>
      {page === "run" ? <Running api={api} shown={shown} onHead={setHead} onToast={onToast} /> : <Startup api={api} onToast={onToast} />}
    </div>
  );
}

// ---------------------------------------------------------------- 실행 중인 프로그램
function Running({ api, shown, onHead, onToast }: { api: Api; shown: boolean; onHead: (m: TaskList["memory"] | null) => void; onToast: (msg: string) => void }) {
  const [list, setList] = useState<TaskList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState(kept.view);
  const [text, setText] = useState("");
  const [sort, setSort] = useState(kept.sort);
  /** 접어 둔 묶음 */
  const [shut, setShut] = useState(kept.shut);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [cur, setCur] = useState<string | null>(null);
  const [info, setInfo] = useState<TaskInfo | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [done, setDone] = useState<TaskEnd | null>(null);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const run = useBangjuJob(api);
  // 이름 · 안전도 · 메모리 · CPU · 개수 · 시작할 때 · 하는 일
  const wide = Math.max(0, window.innerWidth - 900);
  const { widths, startResize } = useColumnWidths([224 + wide * 0.3, 112, 82, 62, 58, 84, 250 + wide * 0.7]);

  useEffect(() => {
    kept.view = view;
    kept.sort = sort;
    kept.shut = shut;
  }, [view, sort, shut]);

  // ---------- 보는 동안 새로 읽기 ----------
  const alive = useRef(true);
  const timer = useRef(0);
  const load = useCallback(
    async (first: boolean) => {
      window.clearTimeout(timer.current);
      try {
        // 주문은 꺼진 방주를 켠다 → 화면을 열 때(첫 번)만 켜고, 보는 도중에 꺼졌으면 다시 켜지 않는다
        if (!first && !(await api.bangjuStatus()).connected) {
          if (alive.current) setError("방주가 꺼졌어요. [다시 읽기]를 누르면 방주를 켜고 이어서 보여 줘요.");
          return;
        }
        const l = await api.bangjuCall<TaskList>("tasks.list");
        if (!alive.current) return;
        setList(l);
        onHead(l.memory);
        setError(null);
      } catch (e) {
        if (alive.current) setError(errorText(e));
        return;
      }
      if (alive.current) timer.current = window.setTimeout(() => void load(false), document.hasFocus() ? EVERY : EVERY_AWAY);
    },
    [api, onHead],
  );
  useEffect(() => {
    if (!shown) return;
    alive.current = true;
    void load(true);
    return () => {
      alive.current = false;
      window.clearTimeout(timer.current);
      onHead(null);
    };
  }, [load, shown, onHead]);

  // ---------- 목록 ----------
  const all = list?.rows ?? [];
  const over = useRef(false); // 마우스가 목록 위에 있으면 순서를 바꾸지 않는다
  const order = useRef<{ how: string; keys: string[] }>({ how: "", keys: [] });
  const rows = useMemo(() => {
    const how = `${view}|${text}|${sort.key}|${sort.desc}`;
    const sorted = sortRows(filterRows(all, view, text), sort.key ?? "mem", sort.desc);
    const out = order.current.how === how && over.current ? keepOrder(sorted, order.current.keys) : sorted;
    order.current = { how, keys: out.map((r) => r.key) };
    return out;
  }, [all, view, text, sort]);
  const groups = useMemo(() => groupTasks(rows), [rows]);
  const icon = useFileIcons(api, useMemo(() => all.map((r) => r.path), [all]));
  const can = groups.flatMap((g) => (shut.has(g.kind) ? [] : g.rows)).filter((r) => !r.lock); // 펼쳐 놓은 것 중에서
  const picked = all.filter((r) => sel.has(r.key) && !r.lock);
  const unneeded = all.filter((r) => r.unneeded && !r.lock);
  const set = (keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on));
  const pick = useDragPick({ isOn: (k) => sel.has(k), set, disabled: !!busy });
  const allOn = can.length > 0 && can.every((r) => sel.has(r.key));
  const row = cur ? all.find((r) => r.key === cur) : undefined;
  const onSort = (k: TaskSort) => setSort((s) => nextSort(s, k, k === "mem" || k === "cpu" || k === "count"));

  // 꺼진 것은 선택에서 뺀다
  useEffect(() => {
    if (!list) return;
    const there = new Set(list.rows.map((r) => r.key));
    setSel((s) => ([...s].every((k) => there.has(k)) ? s : new Set([...s].filter((k) => there.has(k)))));
    setCur((c) => (c && !there.has(c) ? null : c));
  }, [list]);

  // ---------- 자세히 ----------
  useEffect(() => {
    setInfo(null);
    if (!cur) return;
    let on = true;
    api
      .bangjuCall<TaskInfo>("tasks.info", { key: cur })
      .then((i) => on && setInfo(i))
      .catch(() => on && setInfo(null));
    return () => {
      on = false;
    };
  }, [api, cur]);

  // ---------- 끝내기 ----------
  const act = async (cmd: "tasks.end" | "tasks.kill", keys: string[], before?: TaskEnd) => {
    setBusy(cmd === "tasks.kill" ? "강제로 끝내는 중…" : "끝내는 중…");
    setDone(null);
    try {
      const ev = await run(cmd, { items: keys, confirmed: true }, (p) => p.text && setBusy(p.text));
      if (ev.event === "job.failed") {
        if (before) setDone(before);
        return onToast(ev.error?.message ?? "끝내지 못했어요.");
      }
      const r = before ? mergeEnd(before, ev.result as TaskEnd) : (ev.result as TaskEnd);
      if (!alive.current) return;
      setDone(r);
      setSel(new Set());
      if (r.left.length)
        setAsk({
          title: "아직 안 꺼진 것이 있어요",
          lines: [r.left.map((x) => x.name).join(", "), "저장할지 묻는 창이 떠 있을 수 있어요. 그래도 강제로 끝낼까요?", "강제로 끝내면 저장하지 않은 작업은 사라져요."],
          confirmText: "강제로 끝내기",
          cancelText: "그대로 두기",
          careful: true,
          onConfirm: () => void act("tasks.kill", r.left.map((x) => x.key), r),
        });
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) {
        setBusy(null);
        void load(false);
      }
    }
  };
  const askEnd = (list: TaskRow[], title = "끝내기") => {
    const go = list.filter((r) => !r.lock);
    if (busy) return;
    if (!go.length) {
      if (list.length) onToast(list[0].lock);
      return;
    }
    setAsk({ title, lines: endLines(go, fmtSize), confirmText: "끝내기", onConfirm: () => void act("tasks.end", go.map((r) => r.key)) });
  };
  const mark = async (list: TaskRow[], on: boolean) => {
    try {
      await api.bangjuCall("tasks.mark", { exes: list.map((r) => r.exe), on });
      void load(false);
    } catch (e) {
      onToast(errorText(e));
    }
  };
  useListKeys(
    !!ask || !!menu,
    () => {
      if (sel.size) setSel(new Set());
      else if (cur) setCur(null);
      else return false;
      return true;
    },
    (one) => {
      const list = picked.length ? picked : all.filter((r) => r.key === one);
      if (!list.length) return false;
      askEnd(list);
      return true;
    },
  );

  const doing = (fn: () => Promise<unknown>) => void fn().catch((e) => onToast(errorText(e)));
  const web = (r: TaskRow) => doing(() => api.openUrl("https://www.google.com/search?q=" + encodeURIComponent(`${r.exe} 프로세스`)));
  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, r: TaskRow) => {
    e.preventDefault();
    const many = sel.has(r.key) && picked.length ? picked : [r];
    const n = many.length > 1 ? `선택한 ${num(many.length)}개 ` : "";
    const items: MenuItem[] = [];
    if (r.path) items.push({ label: "파일 위치 열기", onClick: () => doing(() => api.revealPath(r.path)) });
    items.push({ label: "웹에서 찾기", onClick: () => web(r) });
    if (many.some((x) => !x.lock)) {
      const on = many.every((x) => x.unneeded);
      items.push(
        { label: on ? `${n}'필요 없음' 표시 지우기` : `${n}'필요 없음'으로 표시`, separatorBefore: true, onClick: () => void mark(many.filter((x) => !x.lock), !on) },
        { label: `${n}끝내기…`, separatorBefore: true, deleteKey: true, danger: true, disabled: !!busy, onClick: () => askEnd(many) },
      );
    }
    setMenu({ x: e.clientX, y: e.clientY, title: r.name, items });
  };

  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const procs = all.reduce((a, r) => a + r.count, 0);
  const fails = done ? failLines(done) : [];

  return (
    <>
      <div className="tk-tools">
        <select value={view} aria-label="보기" onChange={(e) => setView(e.target.value as TaskFilter)}>
          {TASK_FILTERS.map((f) => (
            <option key={f.key} value={f.key}>
              {f.label}
            </option>
          ))}
        </select>
        <input className="text-input" value={text} placeholder="이름으로 찾기" aria-label="이름으로 찾기" spellCheck={false} onChange={(e) => setText(e.target.value)} />
        {unneeded.length > 0 && (
          <button className="btn small" disabled={!!busy} onClick={() => askEnd(unneeded, "필요 없음 표시한 것 끝내기")} title="'필요 없음'으로 표시해 둔 프로그램 중 지금 켜져 있는 것을 한꺼번에 끝내요">
            필요 없음 표시한 것 끝내기 ({num(unneeded.length)})
          </button>
        )}
        {list && (
          <span className="muted tk-count">
            프로그램 {num(all.length)}개 · 프로세스 {num(procs)}개
          </span>
        )}
      </div>

      {error && (
        <div className="fv-warn">
          {error}
          <button className="btn small" onClick={() => void load(true)}>
            다시 읽기
          </button>
        </div>
      )}
      {!list && !error && <div className="empty">실행 중인 프로그램을 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)</div>}
      {done && (
        <div className={"rn-done tk-done" + (fails.length ? " warn" : "")} role="status">
          <span>
            <b>{endSummary(done)}</b>
          </span>
          <button className="btn small ghost" onClick={() => setDone(null)}>
            닫기
          </button>
          {fails.length > 0 && (
            <ul>
              {fails.map((f) => (
                <li key={f}>{f}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {list && (
        <div className={"tk-main" + (row ? " with-detail" : "")}>
          <div
            className="candidate-list us-list tk-list"
            role="table"
            aria-label="실행 중인 프로그램"
            onPointerEnter={() => (over.current = true)}
            onPointerLeave={() => (over.current = false)}
            {...pick}
          >
            <div className="table-inner">
              <div className="candidate head" role="row" style={grid}>
                <input type="checkbox" checked={allOn} disabled={!can.length} title="보이는 것 모두 선택 / 모두 해제" onChange={() => setSel(allOn ? new Set() : new Set(can.map((r) => r.key)))} />
                <HeaderCell label="이름" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                <HeaderCell label="안전도" sortKey="safety" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
                <HeaderCell label="메모리" sortKey="mem" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} align="right" />
                <HeaderCell label="CPU" sortKey="cpu" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} align="right" />
                <HeaderCell label="개수" sortKey="count" sort={sort} onSort={onSort} index={4} onResizeStart={startResize} align="right" />
                <HeaderCell label="시작할 때" sortKey="startup" sort={sort} onSort={onSort} index={5} onResizeStart={startResize} />
                <HeaderCell label="하는 일" sortKey="desc" sort={sort} onSort={onSort} index={6} onResizeStart={startResize} />
              </div>
              {groups.map((g) => {
                const open = !shut.has(g.kind);
                return (
                  <div key={g.kind} role="rowgroup">
                    <button
                      type="button"
                      className="tk-group"
                      aria-expanded={open}
                      title={g.about}
                      onClick={() =>
                        setShut((x) => {
                          const n = new Set(x);
                          if (open) n.add(g.kind);
                          else n.delete(g.kind);
                          return n;
                        })
                      }
                    >
                      <i>{open ? "▾" : "▸"}</i>
                      <b>{g.label}</b>
                      <span className="muted">
                        {num(g.rows.length)}개 · {fmtSize(g.mem)}
                      </span>
                    </button>
                    {open &&
                      g.rows.map((r) => (
                      <div
                        key={r.key}
                        role="row"
                        data-pick={r.lock ? undefined : r.key}
                        tabIndex={0}
                        aria-selected={sel.has(r.key)}
                        style={grid}
                        className={"candidate rn-line tk-line" + (sel.has(r.key) ? " picked" : "") + (cur === r.key ? " cur" : "") + (r.lock ? " locked" : "")}
                        title={`${r.exe}\n${r.desc}${r.lock ? `\n\n${r.lock}` : ""}`}
                        onClick={(e) => !(e.target as HTMLElement).closest("input") && setCur(cur === r.key ? null : r.key)}
                        onContextMenu={(e) => rowMenu(e, r)}
                        onKeyDown={(e) => {
                          if (e.key !== "Enter" || e.target !== e.currentTarget) return;
                          e.preventDefault();
                          e.stopPropagation();
                          setCur(cur === r.key ? null : r.key);
                        }}
                      >
                        <input type="checkbox" tabIndex={-1} aria-label={`${r.name} 선택`} checked={sel.has(r.key)} disabled={!!r.lock} onChange={(e) => set([r.key], e.target.checked)} />
                        <span className="us-name">
                            <RowIcon src={icon(r.path)} name={r.name} />
                          <span>{r.name}</span>
                          {r.hung && <em className="tk-hung">응답 없음</em>}
                          {r.unneeded && <em className="tk-un">필요 없음</em>}
                        </span>
                        <span className={"tk-safe " + r.safety}>{list.safety[r.safety]?.[0]}</span>
                        <span className="candidate-num">{fmtSize(r.mem)}</span>
                        <span className="candidate-num">{r.cpu >= 0.1 ? `${r.cpu.toFixed(1)}%` : ""}</span>
                        <span className="candidate-num">{num(r.count)}</span>
                        <span className="muted">{r.startup === "on" ? "켜짐" : r.startup === "off" ? "꺼 둠" : ""}</span>
                        <span className="candidate-path tk-desc">{r.desc}</span>
                      </div>
                      ))}
                  </div>
                );
              })}
              {!rows.length && <div className="empty">{text ? "찾는 이름이 없어요." : "여기에 보일 것이 없어요."}</div>}
            </div>
          </div>

          {row && (
            <div className="cv-detail tk-detail">
              <div className="cv-detail-top">
                <RowIcon src={icon(row.path)} name={row.name} />
                <b title={row.name}>{row.name}</b>
                <span className={"tk-safe " + row.safety}>{list.safety[row.safety]?.[0]}</span>
                <span className="rn-gap" />
                <button className="btn small ghost" onClick={() => setCur(null)} title="Esc">
                  닫기
                </button>
              </div>
              <div className="cv-detail-body tk-info">
                <p>{row.lock || list.safety[row.safety]?.[1]}</p>
                <div className="tk-detail-acts">
                  {row.path && (
                    <button className="btn small" onClick={() => doing(() => api.revealPath(row.path))}>
                      파일 위치 열기
                    </button>
                  )}
                  <button className="btn small" onClick={() => web(row)} title="브라우저에서 이 실행 파일 이름을 검색해요">
                    웹에서 찾기
                  </button>
                  {!row.lock && (
                    <button className="btn small" disabled={!!busy} onClick={() => askEnd([row])}>
                      끝내기…
                    </button>
                  )}
                </div>
                <dl>
                  {(
                    [
                      ["하는 일", row.desc],
                      ["파일 설명", info?.file_desc],
                      ["만든 회사", info?.company],
                      ["실행 파일", row.path || row.exe],
                      ["시작할 때", row.startup === "on" ? "켜짐" : row.startup === "off" ? "꺼 둠" : ""],
                    ] as [string, string | undefined][]
                  )
                    .filter((x) => x[1])
                    .map(([k, v]) => (
                      <div key={k}>
                        <dt className="muted">{k}</dt>
                        <dd className="selectable">{v}</dd>
                      </div>
                    ))}
                </dl>
                {info && info.procs.length > 0 && (
                  <ul className="tk-procs">
                    {info.procs.map((p) => (
                      <li key={p.pid} title={p.cmd}>
                        <span>{p.title || p.name}</span>
                        <span className="muted">번호 {p.pid}</span>
                        <span>{fmtSize(p.mem)}</span>
                        {p.cmd && <code>{p.cmd}</code>}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {list && (
        <div className={"us-pickbar" + (busy ? " cv-run" : "")}>
          {busy ? (
            <span role="status">
              {busy}
              <div className="bj-progress">
                <div className="bj-progress-bar busy" />
              </div>
            </span>
          ) : (
            <>
              <span role="status">
                {picked.length ? (
                  <>
                    <b>{num(picked.length)}개</b> 선택 <span className="muted">· {fmtSize(picked.reduce((a, r) => a + r.mem, 0))}</span>
                  </>
                ) : (
                  <span className="muted">줄을 누르면 무엇인지 볼 수 있어요. 끝낼 것은 왼쪽 칸에서 선택해 주세요</span>
                )}
              </span>
              {picked.length > 0 && (
                <button className="btn ghost" onClick={() => setSel(new Set())}>
                  선택 해제
                </button>
              )}
              <button className="btn primary" disabled={!picked.length} onClick={() => askEnd(picked)}>
                끝내기…{picked.length > 0 && ` (${num(picked.length)})`}
              </button>
            </>
          )}
        </div>
      )}
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </>
  );
}

// ---------------------------------------------------------------- 시작할 때 켜지는 프로그램
function Startup({ api, onToast }: { api: Api; onToast: (msg: string) => void }) {
  const [rows, setRows] = useState<StartupRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [sort, setSort] = useState(kept.boot);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<{ id: string; name: string; why: string }[]>([]);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const alive = useRef(true);
  // 이름 · 상태 · 하는 일 · 실행 파일 · 등록된 곳
  const wide = Math.max(0, window.innerWidth - 900);
  const { widths, startResize } = useColumnWidths([204 + wide * 0.2, 84, 230 + wide * 0.4, 210 + wide * 0.4, 170]);

  useEffect(() => {
    kept.boot = sort;
  }, [sort]);
  const load = useCallback(async () => {
    try {
      const r = await api.bangjuCall<{ rows: StartupRow[] }>("tasks.startup");
      if (!alive.current) return;
      setRows(r.rows);
      setError(null);
    } catch (e) {
      if (alive.current) setError(errorText(e));
    }
  }, [api]);
  useEffect(() => {
    alive.current = true;
    void load();
    return () => {
      alive.current = false;
    };
  }, [load]);

  const shown = useMemo(() => sortStartup(rows ?? [], sort.key ?? "state", sort.desc), [rows, sort]);
  const icon = useFileIcons(api, useMemo(() => (rows ?? []).map((r) => r.path), [rows]));
  const can = shown.filter((r) => !r.lock);
  const picked = shown.filter((r) => sel.has(r.id) && !r.lock);
  const set = (keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on));
  const pick = useDragPick({ isOn: (k) => sel.has(k), set, disabled: busy });
  const allOn = can.length > 0 && can.every((r) => sel.has(r.id));
  const onSort = (k: StartupSort) => setSort((s) => nextSort(s, k));
  // 시작 프로그램은 지우지 않고 켜고 끄기만 한다 → Delete 키는 쓰지 않는다
  useListKeys(!!ask || !!menu, () => {
    if (!sel.size) return false;
    setSel(new Set());
    return true;
  });

  const change = (list: StartupRow[], on: boolean) => {
    const go = list.filter((r) => !r.lock && r.on !== on);
    if (!go.length || busy) return;
    setAsk({
      title: "시작할 때 켜지는 프로그램",
      lines: startupLines(go, on),
      confirmText: on ? "켜지게" : "안 켜지게",
      onConfirm: () =>
        void (async () => {
          setBusy(true);
          try {
            const r = await api.bangjuCall<{ changed: number; failed: { id: string; name: string; why: string }[] }>("tasks.startup_set", { items: go.map((x) => x.id), on, confirmed: true });
            if (!alive.current) return;
            setFailed(r.failed);
            setSel(new Set());
            if (r.changed) onToast(`${num(r.changed)}개를 바꿨어요. 다음에 로그인할 때부터 적용돼요.`);
            await load();
          } catch (e) {
            onToast(errorText(e));
          } finally {
            if (alive.current) setBusy(false);
          }
        })(),
    });
  };
  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, r: StartupRow) => {
    e.preventDefault();
    const many = sel.has(r.id) && picked.length ? picked : [r];
    const n = many.length > 1 ? `선택한 ${num(many.length)}개 ` : "";
    const items: MenuItem[] = [];
    if (r.path) items.push({ label: "파일 위치 열기", onClick: () => void api.revealPath(r.path).catch((x) => onToast(errorText(x))) });
    items.push(
      { label: `${n}안 켜지게…`, separatorBefore: items.length > 0, disabled: busy || !many.some((x) => x.on && !x.lock), onClick: () => change(many, false) },
      { label: `${n}켜지게…`, disabled: busy || !many.some((x) => !x.on && !x.lock), onClick: () => change(many, true) },
    );
    setMenu({ x: e.clientX, y: e.clientY, title: r.name, items });
  };

  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const on = shown.filter((r) => r.on).length;
  const locked = shown.filter((r) => r.lock === "admin").length;
  const again = shown.filter((r) => r.again);
  const turnOff = picked.filter((r) => r.on).length;
  const turnOn = picked.length - turnOff;

  return (
    <>
      <p className="muted tk-note">
        윈도우에 로그인할 때 자동으로 켜지는 프로그램이에요. 지우지 않고 켜짐·꺼짐만 바꿔서, 언제든 다시 켤 수 있어요. 작업 스케줄러로 켜지는 것(예: 바탕화면 변경기)은 여기 나오지 않아요.
        {rows && ` ${num(shown.length)}개 중 ${num(on)}개 켜짐.`}
      </p>
      {error && (
        <div className="fv-warn">
          {error}
          <button className="btn small" onClick={() => void load()}>
            다시 읽기
          </button>
        </div>
      )}
      {again.length > 0 && (
        <div className="fv-warn">
          <span>
            <b>{again.map((r) => r.name).join(", ")}</b>: 껐는데 그 프로그램이 스스로 다시 켰어요. 그 프로그램 설정에서 '윈도우 시작 때 실행'을 꺼야 해요.
          </span>
        </div>
      )}
      {failed.length > 0 && (
        <div className="rn-done warn tk-done" role="status">
          <span>
            <b>바꾸지 못한 것 {num(failed.length)}개</b>
          </span>
          <button className="btn small ghost" onClick={() => setFailed([])}>
            닫기
          </button>
          <ul>
            {failed.map((f) => (
              <li key={f.id}>
                {f.name} — {f.why}
              </li>
            ))}
          </ul>
        </div>
      )}
      {!rows && !error && <div className="empty">읽는 중…</div>}
      {rows && (
        <>
          <div className="candidate-list us-list tk-list" role="table" aria-label="시작할 때 켜지는 프로그램" {...pick}>
            <div className="table-inner">
              <div className="candidate head" role="row" style={grid}>
                <input type="checkbox" checked={allOn} disabled={!can.length} title="바꿀 수 있는 것 모두 선택 / 모두 해제" onChange={() => setSel(allOn ? new Set() : new Set(can.map((r) => r.id)))} />
                <HeaderCell label="이름" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                <HeaderCell label="상태" sortKey="state" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
                <HeaderCell label="하는 일" sortKey="desc" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} />
                <HeaderCell label="실행 파일" sortKey="path" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} />
                <HeaderCell label="등록된 곳" sortKey="where" sort={sort} onSort={onSort} index={4} onResizeStart={startResize} />
              </div>
              {shown.map((r) => (
                <div
                  key={r.id}
                  role="row"
                  data-pick={r.lock ? undefined : r.id}
                  tabIndex={0}
                  aria-selected={sel.has(r.id)}
                  style={grid}
                  className={"candidate rn-line tk-line" + (sel.has(r.id) ? " picked" : "") + (r.lock ? " locked" : "")}
                  title={`${r.name}\n${r.command}${r.lock ? `\n\n${LOCK_TEXT[r.lock]}` : ""}`}
                  onContextMenu={(e) => rowMenu(e, r)}
                >
                  <input type="checkbox" tabIndex={-1} aria-label={`${r.name} 선택`} checked={sel.has(r.id)} disabled={!!r.lock} onChange={(e) => set([r.id], e.target.checked)} />
                  <span className="us-name">
                    <RowIcon src={icon(r.path)} name={r.name} />
                    <span>{r.name}</span>
                    {r.running && <em className="tk-un">실행 중</em>}
                  </span>
                  <span className={"tk-state " + (r.again ? "again" : r.on ? "on" : "off")}>{stateText(r)}</span>
                  <span className="candidate-path tk-desc">{r.desc}</span>
                  <span className="candidate-path">{r.path && <MiddleEllipsis text={r.path} />}</span>
                  <span className="muted tk-desc">
                    {r.where}
                    {r.lock && ` · ${r.lock === "admin" ? "관리자 권한 필요" : "정책으로 정해짐"}`}
                  </span>
                </div>
              ))}
              {!shown.length && <div className="empty">등록된 프로그램이 없어요.</div>}
            </div>
          </div>
          <div className="us-pickbar">
            <span role="status">
              {picked.length ? (
                <>
                  <b>{num(picked.length)}개</b> 선택
                </>
              ) : (
                <span className="muted">{locked ? `흐린 ${num(locked)}개는 모든 사용자용이라 방주 창에서 관리자 권한으로 바꿀 수 있어요` : "바꿀 것을 선택해 주세요"}</span>
              )}
            </span>
            <button className="btn" disabled={!turnOn || busy} onClick={() => change(picked, true)}>
              켜지게{turnOn > 0 && ` (${num(turnOn)})`}
            </button>
            <button className="btn primary" disabled={!turnOff || busy} onClick={() => change(picked, false)}>
              안 켜지게{turnOff > 0 && ` (${num(turnOff)})`}
            </button>
          </div>
        </>
      )}
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </>
  );
}
