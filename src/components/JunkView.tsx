// 0.14.0: 모아 in 의 방주 [찌꺼기·깨진 파일] (방주 1.15.0 의 junk.* 주문, 방주 창 [폴더 다듬기]와 같은 core/junk.py).
// 찾기는 읽기만 한다. 고른 것은 보관함으로 옮기고, 확장자만 안 맞는 멀쩡한 파일은 지우지 않고 이름을 고친다. 둘 다 [기록]에서 되돌린다.
// 찾는 동안 다른 화면에 가도 방주가 계속 찾는다 — 돌아오면 junk.options 의 last 로 이어서 보여 준다. 계산은 lib/junk.ts.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { DELETE_KEY, deleteRow } from "../lib/deleteKey";
import { setMany, useDragPick } from "../lib/dragPick";
import { takeDrops } from "../lib/dropTarget";
import { aboutText, fixLines, groupRows, holdLines, missingTools, split, sureKeys, toRow, type JunkRow, type JunkSort } from "../lib/junk";
import type { JunkAbout, JunkDone, JunkKind, JunkOptions, JunkResult } from "../lib/types";
import { isViewable } from "../lib/viewable";
import { fmtSize, fmtWhen } from "./BangjuHistory";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { useBangjuJob } from "./GameTools";
import { CloseIcon } from "./Icons";
import { HeaderCell, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

const MAX_ROWS = 20_000; // 방주 junk.py MAX_PICK
const PAGE = 200;
const num = (n: number) => n.toLocaleString();
const baseOf = (p: string) => p.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || p;
const low = (p: string) => p.replace(/[\\/]+$/, "").toLowerCase();

interface Found {
  scan: string;
  rows: JunkRow[];
  about: JunkAbout;
  /** 목록이 너무 길어서 앞의 것만 받았다 */
  cut: boolean;
}
interface Done {
  what: "hold" | "fix";
  r: JunkDone;
}
/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로. */
const kept = { form: null as { folders: string[]; kinds: Set<JunkKind>; days: number } | null, sel: null as { scan: string; keys: Set<string> } | null, done: null as Done | null, pending: null as string | null };
/** 다른 화면에서 이 폴더에서 찾기를 시킨다 (그다음 이 화면을 연다). */
export function sendToJunk(folder: string) {
  kept.pending = folder;
}
let onScreen = false;
/** 이 화면을 보고 있는지 (안 보고 있을 때 끝나면 App 이 알려 준다) */
export const junkOnScreen = () => onScreen;

interface Props {
  api: Api;
  backTo: string;
  onBack: () => void;
  onOpenWindow: () => void;
  onHistory: () => void;
  onToast: (msg: string) => void;
}

export function JunkView({ api, backTo, onBack, onOpenWindow, onHistory, onToast }: Props) {
  const [opts, setOpts] = useState<JunkOptions | null>(null);
  const [folders, setFolders] = useState<string[]>([]);
  const [kinds, setKinds] = useState<Set<JunkKind>>(new Set());
  const [days, setDays] = useState(3);
  const [error, setError] = useState<string | null>(null);
  const [scan, setScan] = useState<{ job: string; done: number; total: number; text: string; stopping?: boolean } | null>(null);
  const [found, setFound] = useState<Found | null>(null);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [sort, setSort] = useState<Sort<JunkSort>>({ key: null, desc: false });
  const [more, setMore] = useState<Partial<Record<JunkKind, number>>>({});
  const [busy, setBusy] = useState<{ job: string; stop: boolean; done: number; total: number; text: string } | null>(null);
  const [done, setDone] = useState<Done | null>(kept.done);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const run = useBangjuJob(api);
  const alive = useRef(true);
  const scanRef = useRef(scan);
  scanRef.current = scan;
  // 이름 · 참고 · 크기 · 위치 · 수정한 날짜
  const wide = Math.max(0, window.innerWidth - 940);
  const { widths, startResize } = useColumnWidths(window.innerWidth < 760 ? [160, 210, 70, 160, 96] : [170 + wide * 0.3, 236 + wide * 0.4, 72, 130 + wide * 0.3, 100]);

  useEffect(() => {
    if (found) kept.sel = { scan: found.scan, keys: sel };
  }, [found, sel]);
  useEffect(() => {
    kept.done = done;
  }, [done]);
  useEffect(() => {
    if (opts) kept.form = { folders, kinds, days };
  }, [opts, folders, kinds, days]);

  // ---------- 찾은 것 받기 ----------
  const load = useCallback(
    async (fresh: boolean) => {
      const rows: JunkRow[] = [];
      let r = await api.bangjuCall<JunkResult>("junk.result", { offset: 0 });
      if (!r.scan || r.state !== "done") return null;
      const { scan, about, total } = r;
      for (let at = 0; ; ) {
        rows.push(...r.rows.map(toRow));
        at += 1000;
        if (at >= Math.min(total, MAX_ROWS)) break;
        r = await api.bangjuCall<JunkResult>("junk.result", { offset: at });
        if (r.scan !== scan) return null; // 그 사이 다시 찾았다
      }
      if (!alive.current) return null;
      const there = new Set(rows.map((x) => x.key));
      setFound({ scan, rows, about, cut: total > MAX_ROWS });
      const old = !fresh && kept.sel?.scan === scan ? kept.sel.keys : null;
      setSel(old ? new Set([...old].filter((k) => there.has(k))) : sureKeys(rows));
      return rows;
    },
    [api],
  );

  // ---------- 찾기 ----------
  const early = useRef(new Set<string>()); // 끝 알림이 주문의 답보다 먼저 온 일
  const start = useCallback(
    async (where: string[], what: Set<JunkKind>, partial: number) => {
      if (scanRef.current) return;
      setError(null);
      setDone(null);
      setFound(null);
      setMore({});
      setScan({ job: "", done: 0, total: 0, text: "찾는 중…" });
      try {
        const { job } = await api.bangjuCall<{ job: string }>("junk.scan", { folders: where, kinds: [...what], partial_days: partial });
        if (alive.current && !early.current.delete(job)) setScan((s) => (s ? { ...s, job } : s));
      } catch (e) {
        if (!alive.current) return;
        setScan(null);
        setError(errorText(e));
      }
    },
    [api],
  );
  const loadRef = useRef(load);
  loadRef.current = load;
  useEffect(() => {
    alive.current = true;
    onScreen = true;
    const offs: (() => void)[] = [];
    const keep = (u: () => void) => (alive.current ? offs.push(u) : u());
    void api
      .onBangjuEvent((ev) => {
        const s = scanRef.current;
        if (ev.cmd !== "junk.scan" || !ev.job || !s || (s.job && s.job !== ev.job)) return;
        if (ev.event === "job.progress") setScan({ ...s, job: ev.job, done: ev.done ?? 0, total: ev.total ?? 0, text: ev.text || s.text });
        else if (ev.event === "job.done" || ev.event === "job.failed") {
          if (!s.job) early.current.add(ev.job);
          setScan(null);
          if (ev.event === "job.failed") setError(ev.error?.code === "cancelled" ? "찾기를 중지했어요." : (ev.error?.message ?? "찾지 못했어요."));
          else void loadRef.current(true).catch((e) => alive.current && setError(errorText(e)));
        }
      })
      .then(keep);
    void api
      .onBangjuStatus((s) => {
        if (s.connected || !scanRef.current) return;
        setScan(null);
        setError("방주와 연결이 끊겨서 찾기를 마치지 못했어요. 다시 찾아 주세요.");
      })
      .then(keep);
    void (async () => {
      try {
        const o = await api.bangjuCall<JunkOptions>("junk.options");
        if (!alive.current) return;
        setOpts(o);
        const want = kept.pending;
        kept.pending = null;
        const form = kept.form; // 고르다가 다른 화면에 갔다 온 것
        const where = want ? [want] : (form?.folders ?? o.folders);
        const what = form?.kinds ?? new Set(o.kinds.length ? o.kinds : o.choices.filter((c) => !c[2]).map((c) => c[0]));
        const partial = form?.days ?? o.partial_days;
        setFolders(where);
        setKinds(what);
        setDays(partial);
        if (o.last?.state === "run") {
          setScan({ job: o.last.scan, done: 0, total: 0, text: "찾는 중…" });
          if (want) onToast("하던 검색이 있어서 이어서 보여 줘요. 끝나거나 중지한 뒤에 다시 해 주세요.");
        } else if (want && what.size) void start(where, what, partial);
        else if (o.last?.state === "done") await loadRef.current(false);
      } catch (e) {
        if (alive.current) setError(errorText(e));
      }
    })();
    return () => {
      alive.current = false;
      onScreen = false;
      offs.forEach((u) => u());
    };
  }, [api, onToast, start]);
  const stop = (job: string) => {
    setScan((s) => (s ? { ...s, stopping: true, text: "중지하는 중…" } : s));
    void api.bangjuCall("job.cancel", { job }).catch(() => {});
  };

  // ---------- 찾을 곳 ----------
  const addFolders = useCallback((paths: string[]) => {
    setFolders((s) => {
      const have = new Set(s.map(low));
      return [...s, ...paths.filter((p) => !have.has(low(p)))];
    });
  }, []);
  useEffect(
    () =>
      takeDrops({
        title: "여기에 놓으면 찾을 폴더에 들어가요",
        hint: "폴더만 들어가요. 안의 하위 폴더까지 찾아요",
        onDrop: (paths) =>
          // 폴더인지는 방주가 본다 (이름만으로는 알 수 없다)
          void api
            .bangjuCall<{ rows: { path: string; dir: boolean }[] }>("rename.collect", { paths: paths.slice(0, 200) })
            .then((r) => {
              const dirs = r.rows.filter((x) => x.dir).map((x) => x.path);
              if (dirs.length) addFolders(dirs);
              if (dirs.length < paths.length) onToast("폴더만 넣을 수 있어요.");
            })
            .catch((e) => onToast(errorText(e))),
      }),
    [api, addFolders, onToast],
  );
  const pickFolder = async () => {
    const p = await api.pickFolder();
    if (p) addFolders([p]);
  };

  // ---------- 목록 ----------
  const rows = found?.rows ?? [];
  const order = useMemo(() => opts?.choices.map((c) => c[0]) ?? [], [opts]);
  const label = useMemo(() => new Map(opts?.choices.map((c) => [c[0], c[1]]) ?? []), [opts]);
  const groups = useMemo(() => groupRows(rows, order, sort), [rows, order, sort]);
  const set = (keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on));
  const pick = useDragPick({ isOn: (k) => sel.has(k), set, disabled: !!busy });
  const { fix, hold } = useMemo(() => split(rows, sel), [rows, sel]);
  const onSort = (k: JunkSort) => setSort((s) => nextSort(s, k, k === "size" || k === "mtime"));

  // ---------- 옮기기 · 고치기 · 되돌리기 ----------
  const act = async (what: "hold" | "fix", list: JunkRow[]) => {
    if (!found || busy) return;
    const text = what === "fix" ? "확장자를 고치는 중…" : "보관함으로 옮기는 중…";
    setBusy({ job: "", stop: what === "hold", done: 0, total: 0, text });
    setDone(null);
    try {
      const ev = await run(
        `junk.${what}`,
        { scan: found.scan, items: list.map((r) => r.n), confirmed: true },
        (p) => setBusy((b) => (b ? { ...b, done: p.done, total: p.total, text: p.text || text } : b)),
        (job) => setBusy((b) => (b ? { ...b, job } : b)),
      );
      if (ev.event === "job.failed") onToast(ev.error?.message ?? "하지 못했어요.");
      else setDone({ what, r: ev.result as JunkDone });
      await load(false);
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) setBusy(null);
    }
  };
  const askHold = (list: JunkRow[]) =>
    list.length && setAsk({ title: "찌꺼기·깨진 파일 지우기", lines: holdLines(list, fmtSize), confirmText: "보관함으로", onConfirm: () => void act("hold", list) });
  const askFix = (list: JunkRow[]) => list.length && setAsk({ title: "확장자 고치기", lines: fixLines(list), confirmText: "고치기", onConfirm: () => void act("fix", list) });
  const undo = async () => {
    if (!done?.r.batch || busy) return;
    setBusy({ job: "", stop: false, done: 0, total: 0, text: "되돌리는 중…" });
    try {
      const ev = await run("history.restore", { batches: [done.r.batch], confirmed: true }, (p) => setBusy((b) => (b ? { ...b, done: p.done, total: p.total } : b)));
      if (ev.event === "job.failed") return onToast(ev.error?.message ?? "되돌리지 못했어요.");
      const r = ev.result as { ok: number; failed_count: number };
      setDone(null);
      onToast(r.failed_count ? `${num(r.ok)}개를 되돌렸고, ${num(r.failed_count)}개는 되돌리지 못했어요. [기록]에서 확인해 주세요.` : `${num(r.ok)}개를 되돌렸어요.`);
      await load(false);
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) setBusy(null);
    }
  };

  // ---------- 키 ----------
  const live = useRef({ sel, rows, busy, layer: false, askHold });
  live.current = { sel, rows, busy, layer: !!ask || !!menu, askHold };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const v = live.current;
      if (v.layer || e.isComposing || e.ctrlKey || e.altKey || e.shiftKey || e.metaKey || document.querySelector(".modal-backdrop") || document.body.classList.contains("picking")) return;
      const t = e.target as HTMLElement | null;
      if (t?.closest?.("textarea, input:not([type=checkbox]), [data-delete]")) return;
      if (e.key === "Escape" && v.sel.size) setSel(new Set());
      else if (e.key === DELETE_KEY && !v.busy) {
        const one = t?.closest<HTMLElement>("[data-pick]")?.dataset.pick;
        const { hold, fix } = split(v.rows, v.sel.size ? v.sel : new Set(one ? [one] : []));
        if (!hold.length && !fix.length) return;
        if (hold.length) v.askHold(hold);
        else onToast("확장자가 안 맞는 파일은 [확장자 고치기]로 고쳐 주세요.");
      } else return;
      e.preventDefault();
      e.stopImmediatePropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onToast]);

  // ---------- 줄에서 할 일 ----------
  const doing = (fn: () => Promise<unknown>) => void fn().catch((e) => onToast(errorText(e)));
  /** 웹페이지·프로그램이 사진·영상 이름을 하고 있는 것은 열지 않고 폴더에서만 보여 준다 */
  const canOpen = (r: JunkRow) => !r.dir && isViewable(r.name) && !(r.kind === "wrong_ext" && !r.fix);
  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, r: JunkRow) => {
    e.preventDefault();
    const many = sel.has(r.key) ? rows.filter((x) => sel.has(x.key)) : [r];
    const two = split(many, new Set(many.map((x) => x.key)));
    const n = (k: number) => (many.length > 1 ? `선택한 ${num(k)}개 ` : "");
    const items: MenuItem[] = [];
    if (canOpen(r)) items.push({ label: "열어 보기", onClick: () => doing(() => api.openFile(r.path)) });
    items.push(
      { label: r.dir ? "탐색기에서 열기" : "폴더에서 보기", onClick: () => doing(() => api.revealPath(r.path)) },
      {
        label: "경로 복사",
        onClick: () =>
          void navigator.clipboard
            ?.writeText(many.map((x) => x.path).join("\n"))
            .then(() => onToast("경로를 복사했어요."))
            .catch(() => onToast("경로를 복사하지 못했어요.")),
      },
    );
    if (!busy && two.fix.length) items.push({ label: `${n(two.fix.length)}확장자 고치기…`, separatorBefore: true, onClick: () => askFix(two.fix) });
    if (!busy && two.hold.length) items.push({ label: `${n(two.hold.length)}보관함으로…`, separatorBefore: !two.fix.length, deleteKey: true, onClick: () => askHold(two.hold) });
    setMenu({ x: e.clientX, y: e.clientY, title: r.name, items });
  };

  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const bar = (p: { done: number; total: number }) => (
    <div className="bj-progress">
      <div className={"bj-progress-bar" + (p.total ? "" : " busy")} style={p.total ? { width: `${Math.min(100, (p.done / p.total) * 100)}%` } : undefined} />
    </div>
  );
  const allOn = rows.length > 0 && rows.every((r) => sel.has(r.key));
  const missing = opts ? missingTools(kinds, opts) : [];

  return (
    <div className="bangju us jk">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack}>
          ← {backTo}
        </button>
        <div className="section-title bj-hist-title">찌꺼기·깨진 파일</div>
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창의 [폴더 다듬기] → [찌꺼기·깨진 파일 찾기]와 같은 기능이에요">
          방주 창에서 열기
        </button>
      </div>

      <div className="rn-body">
        <fieldset className="rn-opts" disabled={!opts || !!scan || !!busy}>
          <div className="rn-group">
            <div className="check rn-head">
              <b>찾을 폴더</b>
              <span className="muted">하위 폴더까지</span>
            </div>
            <div className="rn-fields">
              {folders.length > 0 && (
                <ul className="jk-folders">
                  {folders.map((f) => (
                    <li key={f} title={f} {...deleteRow(() => setFolders((s) => s.filter((x) => x !== f)))}>
                      <MiddleEllipsis text={f} tail={24} />
                      <button className="icon-btn small" aria-label={`${f} 빼기`} title="찾을 폴더에서 빼기 (Delete)" onClick={() => setFolders((s) => s.filter((x) => x !== f))}>
                        <CloseIcon width={12} height={12} />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <button className="btn small" onClick={() => void pickFolder()}>
                폴더 추가…
              </button>
            </div>
          </div>
          <div className="rn-group">
            <div className="check rn-head">
              <b>찾을 것</b>
            </div>
            <div className="rn-fields jk-kinds">
              {opts?.choices.map(([k, text, slow]) => (
                <div key={k}>
                  <label className="check">
                    <input type="checkbox" checked={kinds.has(k)} onChange={(e) => setKinds((s) => setMany(s, [k], e.target.checked) as Set<JunkKind>)} />
                    {text}
                    {slow && <em className="muted">오래 걸림</em>}
                  </label>
                  {k === "partial" && kinds.has(k) && (
                    <label className="jk-days muted">
                      <input
                        className="text-input"
                        type="number"
                        min={0}
                        max={365}
                        value={days}
                        onChange={(e) => setDays(Math.max(0, Math.min(365, Math.round(Number(e.target.value)) || 0)))}
                      />
                      일 넘게 그대로인 것
                    </label>
                  )}
                </div>
              ))}
              {missing.map((x) => (
                <p key={x} className="muted">
                  {x}
                </p>
              ))}
            </div>
          </div>
          <button className="btn primary jk-find" disabled={!folders.length || !kinds.size} onClick={() => void start(folders, kinds, days)}>
            {found ? "다시 찾기" : "찾기"}
          </button>
        </fieldset>

        <div className="rn-main">
          {error && <div className="fv-warn jk-error">{error}</div>}
          {scan && (
            <div className="jk-scan" role="status">
              <span title={scan.text}>{scan.text}</span>
              <button className="btn small" disabled={!scan.job || scan.stopping} onClick={() => stop(scan.job)}>
                중지
              </button>
              {bar(scan)}
            </div>
          )}
          {done && (
            <div className={"rn-done" + (done.r.failed_count ? " warn" : "")} role="status">
              <span>
                <b>{done.what === "fix" ? `${num(done.r.ok)}개의 확장자를 고쳤어요.` : `${num(done.r.ok)}개${done.r.bytes ? `(${fmtSize(done.r.bytes)})` : ""}를 보관함으로 옮겼어요.`}</b>
                {done.r.failed_count > 0 && ` ${done.what === "fix" ? "고치지" : "옮기지"} 못한 것 ${num(done.r.failed_count)}개`}
              </span>
              {done.r.batch && (
                <button className="btn small" disabled={!!busy || !!scan} onClick={() => void undo()}>
                  되돌리기
                </button>
              )}
              <button className="link-btn inline" onClick={onHistory}>
                기록 보기
              </button>
              {done.r.failed_count > 0 && (
                <ul>
                  {done.r.failed.slice(0, 8).map((f) => (
                    <li key={f.path} title={f.path}>
                      {baseOf(f.path)} — {f.why}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {!found && !scan && !error && (
            <div className="empty rn-empty jk-start">
              {opts ? (
                <>
                  <b>[찾기]를 누르면 찾은 것을 먼저 보여 줘요.</b>
                  <span>이때는 아무것도 옮기지 않아요. 지운 것은 보관함으로 옮겨서 언제든 되돌릴 수 있어요.</span>
                  <span>게임·프로그램 폴더와 설정에서 뺀 폴더는 건드리지 않아요.</span>
                </>
              ) : (
                "방주에서 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)"
              )}
            </div>
          )}

          {found && (
            <>
              <p className="muted jk-about" title={found.about.skipped_dirs.map((x) => `${x.path} (${x.why})`).join("\n")}>
                {aboutText(found.about, rows.length)}
                {found.cut && ` · 너무 많아서 앞의 ${num(MAX_ROWS)}개만 보여 줘요`}
              </p>
              {!rows.length ? (
                <div className="empty rn-empty">{done ? "남은 것이 없어요." : "정리할 것을 찾지 못했어요."}</div>
              ) : (
                <>
                  <div className="candidate-list us-list" role="table" aria-label="찾은 것" {...pick}>
                    <div className="table-inner">
                      <div className="candidate head" role="row" style={grid}>
                        <input type="checkbox" checked={allOn} title="모두 선택 / 모두 해제" onChange={() => setSel(allOn ? new Set() : new Set(rows.map((r) => r.key)))} />
                        <HeaderCell label="이름" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                        <HeaderCell label="참고" sortKey="note" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
                        <HeaderCell label="크기" sortKey="size" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} align="right" />
                        <HeaderCell label="위치" sortKey="folder" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} />
                        <HeaderCell label="수정한 날짜" sortKey="mtime" sort={sort} onSort={onSort} index={4} onResizeStart={startResize} />
                      </div>
                      {groups.map((g) => {
                        const keys = g.rows.map((r) => r.key);
                        const on = keys.filter((k) => sel.has(k)).length;
                        const max = more[g.kind] ?? PAGE;
                        return (
                          <div key={g.kind} role="rowgroup">
                            <label className="jk-group">
                              <input
                                type="checkbox"
                                checked={on === keys.length}
                                ref={(el) => {
                                  if (el) el.indeterminate = on > 0 && on < keys.length;
                                }}
                                onChange={() => set(keys, on < keys.length)}
                              />
                              <b>{label.get(g.kind)}</b>
                              <span className="muted">
                                {num(g.rows.length)}개{g.size > 0 && ` · ${fmtSize(g.size)}`}
                              </span>
                            </label>
                            {g.rows.slice(0, max).map((r) => (
                              <div
                                key={r.key}
                                role="row"
                                data-pick={r.key}
                                tabIndex={0}
                                aria-selected={sel.has(r.key)}
                                style={grid}
                                className={"candidate rn-line jk-line" + (sel.has(r.key) ? " picked" : "")}
                                title={`${r.path}\n${r.note}${r.fix ? `\n→ ${r.fix}` : ""}`}
                                onDoubleClick={() => doing(() => (canOpen(r) ? api.openFile(r.path) : api.revealPath(r.path)))}
                                onContextMenu={(e) => rowMenu(e, r)}
                              >
                                <input type="checkbox" tabIndex={-1} aria-label={`${r.name} 선택`} checked={sel.has(r.key)} onChange={(e) => set([r.key], e.target.checked)} />
                                <span className="us-name">
                                  <span>{r.name}</span>
                                </span>
                                <span className="jk-note">
                                  {!r.sure && <i>주의</i>}
                                  {r.fix ? (
                                    <>
                                      <b>→ {r.fix}</b> <span className="muted">{r.note}</span>
                                    </>
                                  ) : (
                                    r.note
                                  )}
                                </span>
                                <span className="candidate-num">{r.dir ? "" : fmtSize(r.size)}</span>
                                <span className="candidate-path">
                                  <MiddleEllipsis text={r.folder} />
                                </span>
                                <span className="bj-keep">{r.mtime ? fmtWhen(r.mtime) : ""}</span>
                              </div>
                            ))}
                            {g.rows.length > max && (
                              <div className="fv-more">
                                <button className="btn small" onClick={() => setMore((m) => ({ ...m, [g.kind]: max + PAGE * 5 }))}>
                                  {num(Math.min(PAGE * 5, g.rows.length - max))}개 더 보기
                                </button>
                                <span className="muted">
                                  {num(g.rows.length)}개 중 {num(max)}개를 보고 있어요
                                </span>
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                  <div className="rn-picked muted">
                    <button className="link-btn inline" onClick={() => setSel(sureKeys(rows))} title="방주가 확실하다고 본 것만 골라요">
                      확실한 것만 선택
                    </button>
                    {sel.size > 0 && (
                      <button className="link-btn inline" onClick={() => setSel(new Set())}>
                        선택 해제
                      </button>
                    )}
                  </div>
                </>
              )}
            </>
          )}
          {(rows.length > 0 || busy) && (
            <div className={"us-pickbar rn-go" + (busy ? " cv-run" : "")}>
              {busy ? (
                <>
                  <span role="status">
                    {busy.text}
                    {bar(busy)}
                  </span>
                  {busy.stop && (
                    <button className="btn" disabled={!busy.job} onClick={() => void api.bangjuCall("job.cancel", { job: busy.job }).catch(() => {})}>
                      중지
                    </button>
                  )}
                </>
              ) : (
                <>
                  <span role="status">
                    {sel.size ? (
                      <>
                        <b>{num(fix.length + hold.length)}개</b> 선택
                        {hold.length > 0 && <span className="muted"> · 지울 것 {fmtSize(hold.reduce((a, r) => a + r.size, 0))}</span>}
                      </>
                    ) : (
                      <span className="muted">정리할 것을 선택해 주세요</span>
                    )}
                  </span>
                  <button className="btn" disabled={!fix.length} onClick={() => askFix(fix)} title="이름만 실제 형식에 맞게 바꿔요 (예: 사진.png → 사진.jpg)">
                    확장자 고치기{fix.length > 0 && ` (${num(fix.length)})`}
                  </button>
                  <button className="btn primary" disabled={!hold.length} onClick={() => askHold(hold)}>
                    보관함으로{hold.length > 0 && ` (${num(hold.length)})`}
                  </button>
                </>
              )}
            </div>
          )}
        </div>
      </div>

      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </div>
  );
}
