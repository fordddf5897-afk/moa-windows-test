// 0.16.0: 모아 in 의 방주 [프로그램 지우기] (방주 1.17.0 의 programs.* 주문, 방주 창과 같은 core/programs.py · regclean · regsweep).
// - 설치된 프로그램: 제거는 방주가 띄우는 확인 창에서 사람이 눌러야만 시작한다 (ProgramRemove.tsx).
// - 남은 폴더 · 남은 레지스트리: 찾기는 읽기만. 고른 것을 번호로만 부탁하고(programs.clean), [기록]에서 되돌린다.
// 찾는 동안 다른 화면에 가도 계속 찾는다 (lib/finder.ts). 계산은 lib/programs.ts.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import { Finder, useFinder, type Finding } from "../lib/finder";
import { useFileIcons } from "../lib/fileIcons";
import { useListKeys } from "../lib/listKeys";
import {
  filterPrograms, orphanLines, orphanLock, PROGRAM_FILTERS, programLock, sortOrphans, sortPrograms, sortTraces, traceKeys, traceLines, traceSummary,
  type OrphanSort, type ProgramFilter, type ProgramSort, type TraceSort,
} from "../lib/programs";
import type { CleanResult, OrphanList, OrphanRow, ProgramInfo, ProgramList, ProgramRow, TraceList, TraceRow } from "../lib/types";
import { RowIcon } from "./AppIcon";
import { fmtSize, fmtWhen } from "./BangjuHistory";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { useBangjuJob, type JobProgress } from "./GameTools";
import { ProgramRemoveDialog } from "./ProgramRemove";
import { HeaderCell, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

const num = (n: number) => n.toLocaleString();
type Page = "list" | "orphans" | "traces";
const PAGES: { key: Page; label: string }[] = [
  { key: "list", label: "설치된 프로그램" },
  { key: "orphans", label: "남은 폴더" },
  { key: "traces", label: "남은 레지스트리" },
];

const orphanFinder = new Finder<OrphanRow, OrphanList>("programs.orphans");
const traceFinder = new Finder<TraceRow, TraceList>("programs.traces");
/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로. */
const kept = {
  page: "list" as Page,
  view: "all" as ProgramFilter,
  hidden: null as boolean | null,
  sort: { key: "name", desc: false } as Sort<ProgramSort>,
  orphans: { key: "size", desc: true } as Sort<OrphanSort>,
  traces: { key: "confidence", desc: false } as Sort<TraceSort>,
  /** 찾기(주문 이름)마다 지금 목록의 표와 고른 번호 */
  picked: new Map<string, { token: string; keys: Set<string> }>(),
  name: "",
};
/** 이름으로 레지스트리 흔적 찾기를 시킬 때 같이 보내는 것 */
export interface Look {
  names: string[];
  publishers?: string[];
  folders?: string[];
}
const lookFor = (api: Api, look: Look | null) => void traceFinder.start(api, look ? { ...look } : {}, "레지스트리를 보는 중…");

/** 0.23.0: [게임 관리]에서 이 이름으로 '남은 레지스트리'를 열게 (읽기만 한다). */
export function sendToTraces(api: Api, look: Look) {
  kept.name = look.names[0] ?? "";
  kept.page = "traces";
  if (traceFinder.get().state !== "run") return lookFor(api, look);
  traceFinder.stop(api); // 앞의 찾기를 그만두고 이것부터
  const off = traceFinder.subscribe(() => {
    if (traceFinder.get().state === "run") return;
    off();
    lookFor(api, look);
  });
}

interface Props {
  api: Api;
  /** 0.23.0: ← 에 적는 말 (게임 관리에서 왔으면 그리로 돌아간다) */
  backTo?: string;
  onBack: () => void;
  onOpenWindow: () => void;
  onHistory: () => void;
  onToast: (msg: string) => void;
}

export function ProgramsView({ api, backTo = "방주", onBack, onOpenWindow, onHistory, onToast }: Props) {
  const [page, setPage] = useState(kept.page);
  useEffect(() => {
    kept.page = page;
  }, [page]);
  // 찾은 것을 보는 동안 방주가 (5분 쉬면) 꺼지지 않게 — 꺼지면 찾아 둔 목록을 잊는다
  useEffect(() => {
    if (page === "list") return;
    const keep = async () => {
      if ((await api.bangjuStatus()).connected) await api.bangjuCall("ping"); // 이미 꺼졌으면 다시 켜지 않는다
    };
    const t = window.setInterval(() => void keep().catch(() => {}), 120_000);
    return () => window.clearInterval(t);
  }, [api, page]);
  const traces = (look: Look) => {
    kept.name = look.names[0] ?? "";
    lookFor(api, look);
    setPage("traces");
  };
  return (
    <div className="bangju us tk pg">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack}>
          ← {backTo}
        </button>
        <div className="section-title bj-hist-title">프로그램 지우기</div>
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창에서는 AI에게 묻기와 관리자 권한으로 다시 열기를 쓸 수 있어요">
          방주 창에서 열기
        </button>
      </div>
      <div className="us-seg tk-pages" role="tablist">
        {PAGES.map((p) => (
          <button key={p.key} role="tab" aria-selected={page === p.key} className={page === p.key ? "on" : ""} onClick={() => setPage(p.key)}>
            {p.label}
          </button>
        ))}
      </div>
      {page === "list" && <Installed api={api} onToast={onToast} onTraces={traces} onHistory={onHistory} />}
      {page === "orphans" && <Orphans api={api} onToast={onToast} onHistory={onHistory} />}
      {page === "traces" && <Traces api={api} onToast={onToast} onHistory={onHistory} />}
    </div>
  );
}

type MenuState = { x: number; y: number; title: string; items: MenuItem[] };
const copy = (text: string, onToast: (m: string) => void) =>
  void navigator.clipboard
    ?.writeText(text)
    .then(() => onToast("복사했어요."))
    .catch(() => onToast("복사하지 못했어요."));
/** 1970년부터 센 초 → 이 PC 시간으로 '12-24 13:16' */
const whenOf = (sec: number) => fmtWhen(new Date(sec * 1000 - new Date(sec * 1000).getTimezoneOffset() * 60_000).toISOString());
const search = (q: string) => "https://www.google.com/search?q=" + encodeURIComponent(q);

// ---------------------------------------------------------------- 설치된 프로그램
function Installed({ api, onToast, onTraces, onHistory }: { api: Api; onToast: (m: string) => void; onTraces: (l: Look) => void; onHistory: () => void }) {
  const [list, setList] = useState<ProgramList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState(kept.view);
  const [hidden, setHidden] = useState(kept.hidden ?? false);
  const [text, setText] = useState("");
  const [sort, setSort] = useState(kept.sort);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [cur, setCur] = useState<string | null>(null);
  const [info, setInfo] = useState<ProgramInfo | null>(null);
  const [remove, setRemove] = useState<ProgramRow[] | null>(null);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [menu, setMenu] = useState<MenuState | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<CleanDone | null>(null);
  const run = useBangjuJob(api);
  const alive = useRef(true);
  // 이름 · 분류 · 게시자 · 크기 · 설치한 날 · 버전 · 위치
  const wide = Math.max(0, window.innerWidth - 900);
  const { widths, startResize } = useColumnWidths([250 + wide * 0.3, 110, 130 + wide * 0.15, 76, 92, 96, 220 + wide * 0.4]);

  useEffect(() => {
    kept.view = view;
    kept.sort = sort;
    kept.hidden = hidden;
  }, [view, sort, hidden]);

  const asked = useRef(false); // 설치 폴더 더 알아보기는 화면을 열 때 한 번만
  const load = useCallback(async () => {
    try {
      const l = await api.bangjuCall<ProgramList>("programs.list");
      if (!alive.current) return;
      if (kept.hidden === null) setHidden((kept.hidden = l.show_hidden));
      setList(l);
      setError(null);
      if (l.more && !asked.current) {
        asked.current = true;
        // MSI 프로그램의 설치 폴더는 윈도우에 하나씩 물어야 해서 몇 초 걸린다 → 목록을 먼저 보여 주고 뒤에서
        void run("programs.dirs", {}, () => {})
          .then((ev) => ev.event === "job.done" && (ev.result as { filled: number }).filled > 0 && alive.current && void load())
          .catch(() => {});
      }
    } catch (e) {
      if (alive.current) setError(errorText(e));
    }
  }, [api, run]);
  useEffect(() => {
    alive.current = true;
    void load();
    return () => {
      alive.current = false;
    };
  }, [load]);

  const all = list?.rows ?? [];
  const icon = useFileIcons(api, useMemo(() => all.map((p) => p.icon), [all]));
  const rows = useMemo(() => sortPrograms(filterPrograms(all, view, hidden, text), sort.key ?? "name", sort.desc), [all, view, hidden, text, sort]);
  const can = rows.filter((p) => !programLock(p));
  const picked = all.filter((p) => sel.has(p.key) && !programLock(p));
  const set = (keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on));
  const pick = useDragPick({ isOn: (k) => sel.has(k), set });
  const allOn = can.length > 0 && can.every((p) => sel.has(p.key));
  const row = cur ? all.find((p) => p.key === cur) : undefined;
  const onSort = (k: ProgramSort) => setSort((s) => nextSort(s, k, k === "size" || k === "install_date"));
  const stale = all.filter((p) => p.stale && !programLock(p));

  useEffect(() => {
    if (!list) return;
    const there = new Set(list.rows.map((p) => p.key));
    setSel((s) => new Set([...s].filter((k) => there.has(k))));
    setCur((c) => (c && !there.has(c) ? null : c));
  }, [list]);
  useEffect(() => {
    setInfo(null);
    if (!cur) return;
    let on = true;
    api
      .bangjuCall<ProgramInfo>("programs.info", { key: cur })
      .then((i) => on && setInfo(i))
      .catch(() => on && setInfo(null));
    return () => {
      on = false;
    };
  }, [api, cur, list]);

  // ---------- 제거 · 이름만 지우기 ----------
  const askForget = (ps: ProgramRow[]) => {
    const go = ps.filter((p) => p.stale);
    if (!go.length || busy) return;
    setAsk({
      title: "설치 목록에서 이름만 지우기",
      lines: [
        `${go.length > 1 ? `${num(go.length)}개의 이름을` : `'${go[0].name}'의 이름을`} 설치 목록에서 지울까요?`,
        ...(go.length > 1 ? [go.slice(0, 8).map((p) => p.name).join(", ") + (go.length > 8 ? ` 외 ${num(go.length - 8)}개` : "")] : []),
        "프로그램은 이미 없어 보이고 목록에 이름만 남아 있어요. 프로그램 파일은 건드리지 않아요.",
        "백업한 뒤에 지워서 [기록]에서 되돌릴 수 있어요.",
      ],
      confirmText: "이름만 지우기",
      onConfirm: () =>
        void (async () => {
          setBusy(true);
          setDone(null);
          try {
            const ev = await run("programs.forget", { keys: go.map((p) => p.key), confirmed: true }, () => {});
            if (ev.event === "job.failed") onToast(ev.error?.message ?? "지우지 못했어요.");
            else if (alive.current) setDone({ text: "설치 목록에서 이름을 지웠어요", r: ev.result as CleanResult });
            await load();
          } catch (e) {
            onToast(errorText(e));
          } finally {
            if (alive.current) setBusy(false);
          }
        })(),
    });
  };
  /** 이름만 남은 것은 제거할 것이 없으니 이름만 지우고, 나머지는 방주 확인 창으로 */
  const askRemove = (ps: ProgramRow[]) => {
    const go = ps.filter((p) => !programLock(p));
    if (!go.length) {
      if (ps.length) onToast(programLock(ps[0]));
      return;
    }
    if (go.every((p) => !p.can_remove)) return askForget(go);
    setRemove(go.filter((p) => p.can_remove).slice(0, MAX_AT_ONCE));
  };
  useListKeys(
    !!ask || !!menu || !!remove,
    () => {
      if (sel.size) setSel(new Set());
      else if (cur) setCur(null);
      else return false;
      return true;
    },
    (one) => {
      const ps = picked.length ? picked : all.filter((p) => p.key === one);
      if (!ps.length) return false;
      askRemove(ps);
      return true;
    },
  );

  const doing = (fn: () => Promise<unknown>) => void fn().catch((e) => onToast(errorText(e)));
  const traceOf = (p: ProgramRow) => onTraces({ names: [p.name], publishers: [p.publisher].filter(Boolean), folders: [p.install_dir].filter(Boolean) });
  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, p: ProgramRow) => {
    e.preventDefault();
    const many = sel.has(p.key) && picked.length ? picked : [p];
    const n = many.length > 1 ? `선택한 ${num(many.length)}개 ` : "";
    const items: MenuItem[] = [];
    if (p.install_dir) items.push({ label: "설치 폴더 열기", onClick: () => doing(() => api.revealPath(p.install_dir)) });
    items.push(
      { label: "웹에서 찾기", onClick: () => doing(() => api.openUrl(search(`${p.name} ${p.publisher}`.trim()))) },
      { label: "이름 복사", onClick: () => copy(many.map((x) => x.name).join("\n"), onToast) },
      { label: "레지스트리 흔적 찾기", onClick: () => traceOf(p) },
    );
    if (many.some((x) => x.stale)) items.push({ label: `${n}설치 목록에서 이름만 지우기…`, separatorBefore: true, disabled: busy, onClick: () => askForget(many) });
    items.push({ label: `${n}제거…`, separatorBefore: !many.some((x) => x.stale), deleteKey: true, danger: true, disabled: busy || many.every((x) => programLock(x) || !x.can_remove), onClick: () => askRemove(many) });
    setMenu({ x: e.clientX, y: e.clientY, title: p.name, items });
  };

  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const size = picked.reduce((a, p) => a + p.size, 0);
  const count = filterPrograms(all, "all", hidden, "").length;

  return (
    <>
      <div className="tk-tools">
        <select value={view} aria-label="보기" onChange={(e) => setView(e.target.value as ProgramFilter)}>
          {PROGRAM_FILTERS.map((f) => (
            <option key={f.key} value={f.key}>
              {f.label}
            </option>
          ))}
        </select>
        <input className="text-input" value={text} placeholder="이름·게시자로 찾기" aria-label="이름·게시자로 찾기" spellCheck={false} onChange={(e) => setText(e.target.value)} />
        <label className="check pg-hidden">
          <input type="checkbox" checked={hidden} onChange={(e) => setHidden(e.target.checked)} />
          업데이트·윈도우 구성요소도
        </label>
        <button className="btn small ghost" onClick={() => void load()}>
          새로 고침
        </button>
        {list && (
          <span className="muted tk-count">
            프로그램 {num(count)}개{stale.length > 0 && ` · 이름만 남은 것 ${num(stale.length)}개`}
          </span>
        )}
      </div>

      {error && (
        <div className="fv-warn">
          {error}
          <button className="btn small" onClick={() => void load()}>
            다시 읽기
          </button>
        </div>
      )}
      {!list && !error && <div className="empty">설치된 프로그램을 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)</div>}
      {done && <DoneBox done={done} onClose={() => setDone(null)} onHistory={onHistory} />}

      {list && (
        <div className={"tk-main" + (row ? " with-detail" : "")}>
          <div className="candidate-list us-list tk-list" role="table" aria-label="설치된 프로그램" {...pick}>
            <div className="table-inner">
              <div className="candidate head" role="row" style={grid}>
                <input type="checkbox" checked={allOn} disabled={!can.length} title="보이는 것 모두 선택 / 모두 해제" onChange={() => setSel(allOn ? new Set() : new Set(can.map((p) => p.key)))} />
                <HeaderCell label="이름" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                <HeaderCell label="분류" sortKey="tags" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
                <HeaderCell label="게시자" sortKey="publisher" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} />
                <HeaderCell label="크기" sortKey="size" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} align="right" />
                <HeaderCell label="설치한 날" sortKey="install_date" sort={sort} onSort={onSort} index={4} onResizeStart={startResize} />
                <HeaderCell label="버전" sortKey="version" sort={sort} onSort={onSort} index={5} onResizeStart={startResize} />
                <HeaderCell label="위치" sortKey="install_dir" sort={sort} onSort={onSort} index={6} onResizeStart={startResize} />
              </div>
              {rows.map((p) => {
                const lock = programLock(p);
                return (
                  <div
                    key={p.key}
                    role="row"
                    data-pick={lock ? undefined : p.key}
                    tabIndex={0}
                    aria-selected={sel.has(p.key)}
                    style={grid}
                    className={"candidate rn-line tk-line" + (sel.has(p.key) ? " picked" : "") + (cur === p.key ? " cur" : "") + (lock ? " locked" : "")}
                    title={[p.name, ...(lock ? [lock] : p.notes)].join("\n\n")}
                    onClick={(e) => !(e.target as HTMLElement).closest("input") && setCur(cur === p.key ? null : p.key)}
                    onContextMenu={(e) => rowMenu(e, p)}
                    onKeyDown={(e) => {
                      if (e.key !== "Enter" || e.target !== e.currentTarget) return;
                      e.preventDefault();
                      e.stopPropagation();
                      setCur(cur === p.key ? null : p.key);
                    }}
                  >
                    <input type="checkbox" tabIndex={-1} aria-label={`${p.name} 선택`} checked={sel.has(p.key)} disabled={!!lock} onChange={(e) => set([p.key], e.target.checked)} />
                    <span className="us-name">
                      <RowIcon src={icon(p.icon)} name={p.name} />
                      <span>{p.name}</span>
                      {p.stale && <em className="tk-un">이름만 남음</em>}
                    </span>
                    <span className={"tk-desc pg-tag " + p.protect}>{p.tags.join(" · ")}</span>
                    <span className="muted tk-desc">{p.publisher}</span>
                    <span className="candidate-num">{p.size ? fmtSize(p.size) : ""}</span>
                    <span className="bj-keep">{p.install_date}</span>
                    <span className="muted tk-desc">{p.version}</span>
                    <span className="candidate-path">{p.install_dir && <MiddleEllipsis text={p.install_dir} />}</span>
                  </div>
                );
              })}
              {!rows.length && <div className="empty">{text ? "찾는 이름이 없어요." : view === "stale" ? "이름만 남은 것은 없어요." : "여기에 보일 것이 없어요."}</div>}
            </div>
          </div>
          {row && (
            <div className="cv-detail tk-detail">
              <div className="cv-detail-top">
                <RowIcon src={icon(row.icon)} name={row.name} />
                <b title={row.name}>{row.name}</b>
                <span className="rn-gap" />
                <button className="btn small ghost" onClick={() => setCur(null)} title="Esc">
                  닫기
                </button>
              </div>
              <div className="cv-detail-body tk-info">
                {programLock(row) && <p>{programLock(row)}</p>}
                <div className="tk-detail-acts">
                  {row.install_dir && info?.dir_exists !== false && (
                    <button className="btn small" onClick={() => doing(() => api.revealPath(row.install_dir))}>
                      설치 폴더 열기
                    </button>
                  )}
                  <button className="btn small" onClick={() => doing(() => api.openUrl(search(`${row.name} ${row.publisher}`.trim())))}>
                    웹에서 찾기
                  </button>
                  <button className="btn small" onClick={() => traceOf(row)} title="이 이름으로 남은 레지스트리를 찾아요 (찾기만 해요)">
                    레지스트리 흔적 찾기
                  </button>
                  {row.stale && (
                    <button className="btn small" disabled={busy} onClick={() => askForget([row])}>
                      이름만 지우기…
                    </button>
                  )}
                  {!programLock(row) && row.can_remove && (
                    <button className="btn small" disabled={busy} onClick={() => askRemove([row])}>
                      제거…
                    </button>
                  )}
                </div>
                {row.protect !== "block" && row.notes.map((n) => <p key={n}>⚠ {n}</p>)}
                {info?.stale && info.stale_why.map((n) => <p key={n}>{n}</p>)}
                {(info?.games.length ?? 0) > 0 && <p>방주가 찾은 게임이 이 폴더에 있어요. 지우기 전에 게임 탭에서 세이브를 확인해 주세요.</p>}
                <dl>
                  {(
                    [
                      ["분류", row.tags.join(" · ")],
                      ["게시자", row.publisher],
                      ["버전", row.version],
                      ["크기", row.size ? fmtSize(row.size) : ""],
                      ["설치한 날", row.install_date],
                      ["설치 위치", row.install_dir || "알 수 없음"],
                      ["누가 쓰나", info?.scope_label],
                      ["설치 방식", info?.msi ? "Windows Installer (MSI)" : ""],
                      ["제거 명령", info?.command],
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
              </div>
            </div>
          )}
        </div>
      )}

      {list && (
        <div className="us-pickbar">
          <span role="status">
            {picked.length ? (
              <>
                <b>{num(picked.length)}개</b> 선택 {size > 0 && <span className="muted">· 약 {fmtSize(size)}</span>}
                {picked.length > MAX_AT_ONCE && <span className="muted"> · 한 번에 {MAX_AT_ONCE}개까지 제거해요</span>}
              </>
            ) : (
              <span className="muted">줄을 누르면 자세히 볼 수 있어요. 지울 것은 왼쪽 칸에서 선택해 주세요</span>
            )}
          </span>
          {picked.length > 0 && (
            <button className="btn ghost" onClick={() => setSel(new Set())}>
              선택 해제
            </button>
          )}
          <button className="btn primary" disabled={!picked.length || busy} onClick={() => askRemove(picked)} title="방주 확인 창이 먼저 떠요">
            제거…{picked.length > 0 && ` (${num(Math.min(picked.length, MAX_AT_ONCE))})`}
          </button>
        </div>
      )}
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
      {remove && (
        <ProgramRemoveDialog
          api={api}
          keys={remove.map((p) => p.key)}
          name={remove.length > 1 ? `${remove[0].name} 외 ${num(remove.length - 1)}개` : remove[0].name}
          caution={remove.some((p) => p.protect === "caution")}
          onToast={onToast}
          onClose={() => {
            setRemove(null);
            setSel(new Set());
            void load();
          }}
        />
      )}
    </>
  );
}
const MAX_AT_ONCE = 50; // 방주 programs.py MAX_KEYS

// ---------------------------------------------------------------- 남은 폴더 · 남은 레지스트리가 같이 쓰는 것
interface CleanDone {
  text: string;
  r: CleanResult;
}
function DoneBox({ done, onClose, onHistory }: { done: CleanDone; onClose: () => void; onHistory: () => void }) {
  const { r } = done;
  return (
    <div className={"rn-done tk-done" + (r.failed_count ? " warn" : "")} role="status">
      <span>
        <b>{r.ok ? `${done.text} (${num(r.ok)}개).` : "아무것도 바꾸지 못했어요."}</b>
        {r.failed_count > 0 && ` 하지 못한 것 ${num(r.failed_count)}개`}
      </span>
      {r.ok > 0 && (
        <button className="link-btn inline" onClick={onHistory} title="되돌리기는 [기록]에서 해요">
          기록 보기
        </button>
      )}
      <button className="btn small ghost" onClick={onClose}>
        닫기
      </button>
      {r.failed.length > 0 && (
        <ul>
          {r.failed.slice(0, 8).map((f) => (
            <li key={f.path}>
              {f.path} — {f.why}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
function FindBar({ f, onStop }: { f: Finding<unknown>; onStop: () => void }) {
  return (
    <div className="jk-scan" role="status">
      <span title={f.text}>{f.total ? `${num(f.done)}/${num(f.total)} · ${f.text}` : f.text}</span>
      <button className="btn small" disabled={!f.job || f.stopping} onClick={onStop}>
        중지
      </button>
      <div className="bj-progress">
        <div className={"bj-progress-bar" + (f.total ? "" : " busy")} style={f.total ? { width: `${Math.min(100, (f.done / f.total) * 100)}%` } : undefined} />
      </div>
    </div>
  );
}
function RunBar({ p }: { p: JobProgress }) {
  return (
    <span role="status">
      {p.text}
      <div className="bj-progress">
        <div className={"bj-progress-bar" + (p.total ? "" : " busy")} style={p.total ? { width: `${Math.min(100, (p.done / p.total) * 100)}%` } : undefined} />
      </div>
    </span>
  );
}

/** 찾아 둔 목록에서 고른 것을 방주에 번호로 맡긴다. 치운 줄은 목록에서 뺀다. first = 새로 찾았을 때 처음 골라 둘 것. */
function useClean<R extends { id: number }, T extends { token: string; items: R[] }>(api: Api, f: Finder<R, T>, first: (items: R[]) => Set<string>, onToast: (m: string) => void) {
  const now = useFinder(f);
  const token = now.result?.token ?? "";
  const mine = kept.picked.get(f.cmd);
  const [sel, setSelState] = useState<Set<string>>(() => (mine && mine.token === token ? mine.keys : new Set()));
  const [busy, setBusy] = useState<JobProgress | null>(null);
  const [done, setDone] = useState<CleanDone | null>(null);
  const run = useBangjuJob(api);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const setSel = useCallback(
    (next: Set<string> | ((s: Set<string>) => Set<string>)) => {
      const old = kept.picked.get(f.cmd);
      const keys = typeof next === "function" ? next(old?.keys ?? new Set()) : next;
      kept.picked.set(f.cmd, { token: f.get().result?.token ?? "", keys });
      setSelState(keys);
    },
    [f],
  );
  // 새로 찾은 목록이면 처음 고를 것부터 (보던 목록이면 고른 그대로)
  useEffect(() => {
    if (!token || kept.picked.get(f.cmd)?.token === token) return;
    setSel(first(f.get().result?.items ?? []));
    setDone(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, f, setSel]);
  const clean = async (ids: number[], text: string) => {
    const r = f.get().result;
    if (!r || busy) return;
    setBusy({ done: 0, total: 0, text: "치우는 중…" });
    setDone(null);
    try {
      const ev = await run("programs.clean", { token: r.token, ids, confirmed: true }, (p) => setBusy((b) => (b ? { ...b, ...p, text: p.text || b.text } : b)));
      if (ev.event === "job.failed") return onToast(ev.error?.message ?? "치우지 못했어요.");
      const c = ev.result as CleanResult;
      const gone = new Set(c.done);
      f.replace({ ...r, items: r.items.filter((x) => !gone.has(x.id)) });
      if (!alive.current) return;
      setSel((s) => new Set([...s].filter((k) => !gone.has(Number(k)))));
      setDone({ text, r: c });
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) setBusy(null);
    }
  };
  return { now, sel, setSel, busy, done, setDone, clean };
}

// ---------------------------------------------------------------- 남은 폴더
function Orphans({ api, onToast, onHistory }: { api: Api; onToast: (m: string) => void; onHistory: () => void }) {
  const c = useClean<OrphanRow, OrphanList>(api, orphanFinder, () => new Set(), onToast); // 세이브가 많은 곳이라 하나도 미리 고르지 않는다
  const { now, sel, setSel, busy, done } = c;
  const [sort, setSort] = useState(kept.orphans);
  const [cur, setCur] = useState<string | null>(null);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [menu, setMenu] = useState<MenuState | null>(null);
  const wide = Math.max(0, window.innerWidth - 900);
  // 폴더 · 크기 · 마지막 수정 · 세이브 · 참고 · 위치
  const { widths, startResize } = useColumnWidths([200 + wide * 0.25, 76, 126, 92, 250 + wide * 0.4, 170 + wide * 0.2]);
  useEffect(() => {
    kept.orphans = sort;
  }, [sort]);

  const all = now.result?.items ?? [];
  const rows = useMemo(() => sortOrphans(all, sort.key ?? "size", sort.desc), [all, sort]);
  const can = rows.filter((o) => !orphanLock(o));
  const picked = can.filter((o) => sel.has(String(o.id)));
  const set = (keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on));
  const pick = useDragPick({ isOn: (k) => sel.has(k), set, disabled: !!busy });
  const allOn = can.length > 0 && picked.length === can.length;
  const row = cur ? all.find((o) => String(o.id) === cur) : undefined;
  const find = () => {
    setCur(null);
    void orphanFinder.start(api, {}, "설치 목록·바로 가기·서비스를 모으는 중…");
  };
  const askClean = (list: OrphanRow[]) => {
    const go = list.filter((o) => !orphanLock(o));
    if (busy) return;
    if (!go.length) {
      if (list.length) onToast(orphanLock(list[0]));
      return;
    }
    setAsk({ title: "남은 폴더 지우기", lines: orphanLines(go, fmtSize), confirmText: "보관함으로", careful: go.some((o) => o.save_hint || o.level === "danger"), onConfirm: () => void c.clean(go.map((o) => o.id), "보관함으로 옮겼어요") });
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
      const list = picked.length ? picked : all.filter((o) => String(o.id) === one);
      if (!list.length) return false;
      askClean(list);
      return true;
    },
  );
  const doing = (fn: () => Promise<unknown>) => void fn().catch((e) => onToast(errorText(e)));
  const web = (o: OrphanRow) => doing(() => api.openUrl(search(`${o.name} ${o.area.split("\\")[0]} 폴더`)));
  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, o: OrphanRow) => {
    e.preventDefault();
    const many = sel.has(String(o.id)) && picked.length ? picked : [o];
    setMenu({
      x: e.clientX,
      y: e.clientY,
      title: o.name,
      items: [
        { label: "폴더 열기", onClick: () => doing(() => api.revealPath(o.path)) },
        { label: "웹에서 찾기", onClick: () => web(o) },
        { label: "경로 복사", onClick: () => copy(many.map((x) => x.path).join("\n"), onToast) },
        { label: `${many.length > 1 ? `선택한 ${num(many.length)}개 ` : ""}보관함으로…`, separatorBefore: true, deleteKey: true, disabled: !!busy || many.every((x) => !!orphanLock(x)), onClick: () => askClean(many) },
      ],
    });
  };
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const onSort = (k: OrphanSort) => setSort((s) => nextSort(s, k, k === "size" || k === "mtime"));

  return (
    <>
      <p className="muted tk-note">
        이미 지운 프로그램이 남긴 폴더를 찾아요(Program Files·ProgramData·AppData). <b>게임 세이브가 이런 곳에 많아서 하나도 미리 선택하지 않아요.</b> 줄을 눌러 무엇인지 확인한 뒤 골라 주세요.
      </p>
      <div className="tk-tools">
        <button className="btn small primary" disabled={now.state === "run" || !!busy} onClick={find}>
          {now.result ? "다시 찾기" : "남은 폴더 찾기"}
        </button>
        {now.result && (
          <span className="muted tk-count">
            {all.length ? `${num(all.length)}개 · 합계 ${fmtSize(all.reduce((a, o) => a + o.size, 0))}` : "남은 폴더를 찾지 못했어요."}
          </span>
        )}
      </div>
      {now.state === "run" && <FindBar f={now} onStop={() => orphanFinder.stop(api)} />}
      {now.error && <div className="fv-warn">{now.error}</div>}
      {done && <DoneBox done={done} onClose={() => c.setDone(null)} onHistory={onHistory} />}
      {now.result && all.length > 0 && (
        <>
          <div className={"tk-main" + (row ? " with-detail" : "")}>
            <div className="candidate-list us-list tk-list pg-mid" role="table" aria-label="남은 폴더" {...pick}>
              <div className="table-inner">
                <div className="candidate head" role="row" style={grid}>
                  <input type="checkbox" checked={allOn} disabled={!can.length || !!busy} title="모두 선택 / 모두 해제" onChange={() => setSel(allOn ? new Set() : new Set(can.map((o) => String(o.id))))} />
                  <HeaderCell label="폴더" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                  <HeaderCell label="크기" sortKey="size" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} align="right" />
                  <HeaderCell label="마지막 수정" sortKey="mtime" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} />
                  <HeaderCell label="세이브" sortKey="save" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} />
                  <HeaderCell label="참고" sortKey="notes" sort={sort} onSort={onSort} index={4} onResizeStart={startResize} />
                  <HeaderCell label="위치" sortKey="area" sort={sort} onSort={onSort} index={5} onResizeStart={startResize} />
                </div>
                {rows.map((o) => {
                  const lock = orphanLock(o);
                  const k = String(o.id);
                  return (
                    <div
                      key={k}
                      role="row"
                      data-pick={lock ? undefined : k}
                      tabIndex={0}
                      aria-selected={sel.has(k)}
                      style={grid}
                      className={"candidate rn-line tk-line" + (sel.has(k) && !lock ? " picked" : "") + (cur === k ? " cur" : "") + (lock ? " locked" : "")}
                      title={[o.path, lock, o.save_hint, ...o.notes].filter(Boolean).join("\n")}
                      onClick={(e) => !(e.target as HTMLElement).closest("input") && setCur(cur === k ? null : k)}
                      onDoubleClick={() => doing(() => api.revealPath(o.path))}
                      onContextMenu={(e) => rowMenu(e, o)}
                    >
                      <input type="checkbox" tabIndex={-1} aria-label={`${o.name} 선택`} checked={sel.has(k) && !lock} disabled={!!lock || !!busy} onChange={(e) => set([k], e.target.checked)} />
                      <span className="us-name">
                        <span>{o.name}</span>
                      </span>
                      <span className="candidate-num">{fmtSize(o.size)}</span>
                      <span className="bj-keep">{o.mtime ? whenOf(o.mtime) : ""}</span>
                      <span className={o.save_hint ? "pg-save" : ""}>{o.save_hint ? "있을 수 있음" : ""}</span>
                      <span className="candidate-path tk-desc">
                        {o.needs_admin && "🛡 관리자 권한 필요 · "}
                        {[...(o.level === "danger" || o.level === "block" ? o.reasons : []), ...o.notes].join(" · ")}
                      </span>
                      <span className="muted tk-desc">{o.area}</span>
                    </div>
                  );
                })}
              </div>
            </div>
            {row && (
              <div className="cv-detail tk-detail">
                <div className="cv-detail-top">
                  <b title={row.name}>{row.name}</b>
                  <span className="rn-gap" />
                  <button className="btn small ghost" onClick={() => setCur(null)} title="Esc">
                    닫기
                  </button>
                </div>
                <div className="cv-detail-body tk-info">
                  <p>
                    {orphanLock(row) ||
                      "지금 설치된 프로그램·게임·바로 가기·서비스 어디에도 이어지지 않는 폴더예요. 이미 지운 프로그램이 남긴 것일 수 있지만, 설치 없이 쓰는 프로그램이나 게임 세이브일 수도 있어요."}
                  </p>
                  <div className="tk-detail-acts">
                    <button className="btn small" onClick={() => doing(() => api.revealPath(row.path))}>
                      폴더 열기
                    </button>
                    <button className="btn small" onClick={() => web(row)}>
                      웹에서 찾기
                    </button>
                    {!orphanLock(row) && (
                      <button className="btn small" disabled={!!busy} onClick={() => askClean([row])}>
                        보관함으로…
                      </button>
                    )}
                  </div>
                  {row.save_hint && <p>⚠ 세이브 주의: {row.save_hint}</p>}
                  {row.level === "danger" && row.reasons.map((n) => <p key={n}>⚠ {n}</p>)}
                  {row.notes.map((n) => (
                    <p key={n}>{n}</p>
                  ))}
                  <dl>
                    {(
                      [
                        ["위치", row.path],
                        ["크기", `${fmtSize(row.size)} · 파일 ${num(row.files)}개`],
                        ["마지막 수정", row.mtime ? whenOf(row.mtime) : ""],
                      ] as [string, string][]
                    )
                      .filter((x) => x[1])
                      .map(([k, v]) => (
                        <div key={k}>
                          <dt className="muted">{k}</dt>
                          <dd className="selectable">{v}</dd>
                        </div>
                      ))}
                  </dl>
                </div>
              </div>
            )}
          </div>
          <div className={"us-pickbar" + (busy ? " cv-run" : "")}>
            {busy ? (
              <RunBar p={busy} />
            ) : (
              <>
                <span role="status">
                  {picked.length ? (
                    <>
                      <b>{num(picked.length)}개</b> 선택 <span className="muted">· {fmtSize(picked.reduce((a, o) => a + o.size, 0))}</span>
                    </>
                  ) : (
                    <span className="muted">{all.some((o) => o.needs_admin) ? "🛡 흐린 것은 방주 창에서 관리자 권한으로 옮길 수 있어요" : "지울 폴더를 선택해 주세요"}</span>
                  )}
                </span>
                {picked.length > 0 && (
                  <button className="btn ghost" onClick={() => setSel(new Set())}>
                    선택 해제
                  </button>
                )}
                <button className="btn primary" disabled={!picked.length} onClick={() => askClean(picked)}>
                  보관함으로…{picked.length > 0 && ` (${num(picked.length)})`}
                </button>
              </>
            )}
          </div>
        </>
      )}
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </>
  );
}

// ---------------------------------------------------------------- 남은 레지스트리
function Traces({ api, onToast, onHistory }: { api: Api; onToast: (m: string) => void; onHistory: () => void }) {
  const c = useClean<TraceRow, TraceList>(api, traceFinder, (items) => new Set(items.filter((t) => t.checked).map((t) => String(t.id))), onToast);
  const { now, sel, setSel, busy, done } = c;
  const [name, setName] = useState(kept.name);
  const [sort, setSort] = useState(kept.traces);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [menu, setMenu] = useState<MenuState | null>(null);
  const wide = Math.max(0, window.innerWidth - 900);
  // 레지스트리 · 확실한 정도 · 무엇 · 이름 · 이유
  const { widths, startResize } = useColumnWidths([280 + wide * 0.4, 92, 170, 140 + wide * 0.2, 280 + wide * 0.4]);
  useEffect(() => {
    kept.traces = sort;
    kept.name = name;
  }, [sort, name]);

  const r = now.result;
  const all = r?.items ?? [];
  const rows = useMemo(() => sortTraces(all, sort.key ?? "confidence", sort.desc), [all, sort]);
  const can = rows.filter((t) => !t.needs_admin);
  const picked = can.filter((t) => sel.has(String(t.id)));
  const set = (keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on));
  const pick = useDragPick({ isOn: (k) => sel.has(k), set, disabled: !!busy });
  const allOn = can.length > 0 && picked.length === can.length;
  const running = now.state === "run";
  const start = (look: Look | null) => !running && !busy && lookFor(api, look);
  const askClean = (list: TraceRow[]) => {
    const go = list.filter((t) => !t.needs_admin);
    if (!go.length || busy || !r) return;
    setAsk({
      title: "레지스트리 지우기",
      lines: traceLines(go, r.alive),
      confirmText: "백업하고 지우기",
      careful: true, // 방주 창과 같이 처음에는 [취소] 쪽
      onConfirm: () => void c.clean(go.map((t) => t.id), "레지스트리를 지웠어요"),
    });
  };
  useListKeys(
    !!ask || !!menu,
    () => {
      if (!sel.size) return false;
      setSel(new Set());
      return true;
    },
    (one) => {
      const list = picked.length ? picked : all.filter((t) => String(t.id) === one);
      if (!list.length) return false;
      askClean(list);
      return true;
    },
  );
  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, t: TraceRow) => {
    e.preventDefault();
    const many = sel.has(String(t.id)) && picked.length ? picked : [t];
    const short = t.name.split("\\").pop() ?? t.name;
    const items: MenuItem[] = [];
    if (r?.whole && ["uninstall", "msi", "software", "vstore"].includes(t.what))
      items.push({
        label: `'${short}' 이름으로 더 찾기`,
        disabled: running || !!busy,
        onClick: () => {
          setName(short);
          start({ names: [short] });
        },
      });
    items.push(
      { label: "경로 복사", onClick: () => copy(many.flatMap((x) => x.keys).join("\n"), onToast) },
      { label: `${many.length > 1 ? `선택한 ${num(many.length)}개 ` : ""}지우기…`, separatorBefore: true, deleteKey: true, disabled: !!busy || many.every((x) => x.needs_admin), onClick: () => askClean(many) },
    );
    setMenu({ x: e.clientX, y: e.clientY, title: short, items });
  };
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const onSort = (k: TraceSort) => setSort((s) => nextSort(s, k));
  const admin = all.filter((t) => t.needs_admin).length;

  return (
    <>
      <p className="muted tk-note">
        프로그램이나 게임을 <b>다시 깔아도 잘못된 상태가 되풀이될 때</b> 써요. 찾기만 해서는 아무것도 바뀌지 않고, 지울 때는 하나씩 백업해서 [기록]에서 되돌릴 수 있어요.
      </p>
      <form
        className="tk-tools"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) start({ names: [name.trim()] });
        }}
      >
        <input className="text-input pg-name" value={name} placeholder="프로그램 이름 (영어·일본어 원래 이름도 돼요)" aria-label="프로그램 이름" spellCheck={false} onChange={(e) => setName(e.target.value)} />
        <button type="submit" className="btn small" disabled={!name.trim() || running || !!busy}>
          이름으로 찾기
        </button>
        <button type="button" className="btn small primary" disabled={running || !!busy} title="이름을 넣지 않아도 돼요. 가리키는 폴더나 파일이 이미 없는 것만 모아요" onClick={() => start(null)}>
          전체에서 찾기
        </button>
      </form>
      {running && <FindBar f={now} onStop={() => traceFinder.stop(api)} />}
      {now.error && <div className="fv-warn">{now.error}</div>}
      {done && <DoneBox done={done} onClose={() => c.setDone(null)} onHistory={onHistory} />}
      {r && (
        <p className={"tk-note" + (r.alive.length ? " pg-save" : " muted")} title={r.skipped.join("\n")}>
          {traceSummary(all.length, all.filter((t) => t.checked).length, r.whole, r.alive)}
          {r.skipped.length > 0 && (r.whole ? ` ${r.skipped.join(" · ")}.` : ` 다른 프로그램도 쓰는 곳 ${num(r.skipped.length)}개는 뺐어요.`)}
        </p>
      )}
      {r && all.length > 0 && (
        <>
          <div className="rn-picked muted">
            <button className="link-btn inline" disabled={!!busy} onClick={() => setSel(traceKeys(all, "high"))}>
              확실한 것만 선택
            </button>
            <button className="link-btn inline" disabled={!!busy} onClick={() => setSel(traceKeys(all, "medium"))}>
              가능성 높은 것까지
            </button>
            {picked.length > 0 && (
              <button className="link-btn inline" disabled={!!busy} onClick={() => setSel(new Set())}>
                선택 해제
              </button>
            )}
          </div>
          <div className="candidate-list us-list tk-list pg-low" role="table" aria-label="남은 레지스트리" {...pick}>
            <div className="table-inner">
              <div className="candidate head" role="row" style={grid}>
                <input type="checkbox" checked={allOn} disabled={!can.length || !!busy} title="모두 선택 / 모두 해제" onChange={() => setSel(allOn ? new Set() : new Set(can.map((t) => String(t.id))))} />
                <HeaderCell label="레지스트리" sortKey="path" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                <HeaderCell label="확실한 정도" sortKey="confidence" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
                <HeaderCell label="무엇" sortKey="what" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} />
                <HeaderCell label="이름" sortKey="name" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} />
                <HeaderCell label="이유" sortKey="reason" sort={sort} onSort={onSort} index={4} onResizeStart={startResize} />
              </div>
              {rows.map((t) => {
                const k = String(t.id);
                const lock = t.needs_admin;
                return (
                  <div
                    key={k}
                    role="row"
                    data-pick={lock ? undefined : k}
                    tabIndex={0}
                    aria-selected={sel.has(k)}
                    style={grid}
                    className={"candidate rn-line tk-line" + (sel.has(k) && !lock ? " picked" : "") + (lock ? " locked" : "")}
                    title={[...t.keys, t.reason, lock ? "모든 사용자용이라 방주 창에서 관리자 권한으로 지울 수 있어요." : ""].filter(Boolean).join("\n")}
                    onContextMenu={(e) => rowMenu(e, t)}
                  >
                    <input type="checkbox" tabIndex={-1} aria-label={`${t.name} 선택`} checked={sel.has(k) && !lock} disabled={lock || !!busy} onChange={(e) => set([k], e.target.checked)} />
                    <span className="candidate-path">
                      <MiddleEllipsis text={t.path} tail={28} />
                    </span>
                    <span className={"conf " + t.confidence}>{t.confidence_label}</span>
                    <span className="muted tk-desc">{t.what_label}</span>
                    <span className="tk-desc">{t.name}</span>
                    <span className="candidate-path tk-desc">
                      {lock && "🛡 관리자 권한 필요 · "}
                      {t.save && "⚠ 게임 설정 · "}
                      {t.reason}
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
          <div className={"us-pickbar" + (busy ? " cv-run" : "")}>
            {busy ? (
              <RunBar p={busy} />
            ) : (
              <>
                <span role="status">
                  {picked.length ? (
                    <>
                      <b>{num(picked.length)}개</b> 선택
                    </>
                  ) : (
                    <span className="muted">{admin ? `🛡 ${num(admin)}개는 방주 창에서 관리자 권한으로 지울 수 있어요` : "지울 것을 선택해 주세요"}</span>
                  )}
                </span>
                <button className="btn primary" disabled={!picked.length} onClick={() => askClean(picked)}>
                  지우기…{picked.length > 0 && ` (${num(picked.length)})`}
                </button>
              </>
            )}
          </div>
        </>
      )}
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </>
  );
}
