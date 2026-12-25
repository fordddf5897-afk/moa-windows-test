// 0.21.0: 모아 in 의 방주 [하위 폴더 풀기] (방주 1.21.0 의 unwrap.* 주문, 방주 창 [폴더 다듬기]와 같은 core/folders.py).
// 폴더를 고르면 하위 폴더와 안에 든 것을 먼저 보여 주고(읽기만), 고른 것만 한 칸 위로 꺼낸다. 빈 폴더는 보관함으로. [기록]에서 한 번에 되돌린다.
// 이름을 어떻게 바꿀지, 풀어도 되는 폴더인지는 방주가 정한다. 계산은 lib/unwrap.ts.

import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import { takeDrops } from "../lib/dropTarget";
import { Finder, useFinder } from "../lib/finder";
import { useListKeys } from "../lib/listKeys";
import { Stops, useSideButtons } from "../lib/stops";
import type { UnwrapDone, UnwrapKid, UnwrapList, UnwrapMode, UnwrapOptions, UnwrapPreview, UnwrapRaw } from "../lib/types";
import { aboutText, arrange, doneText, keepPicked, LEVEL, pickable, runLines, toRow, type UnwrapRow, type UnwrapSort } from "../lib/unwrap";
import { isViewable } from "../lib/viewable";
import { fmtSize, fmtWhen } from "./BangjuHistory";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { useBangjuJob } from "./GameTools";
import { HoldDialog } from "./HoldDialog";
import { ChevronIcon, CloseIcon, FolderIcon } from "./Icons";
import { HeaderCell, MiddleEllipsis, nextSort, PlainHead, useColumnWidths, type Sort } from "./Table";

const PAGE = 300; // 처음에 그리는 하위 폴더 수
const MAX_PICK = 5000; // 방주 unwrap.py MAX_PICK
const num = (n: number) => n.toLocaleString();
const nameOf = (p: string) => p.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || p;
const low = (p: string) => p.replace(/[\\/]+$/, "").toLowerCase();
const upOf = (p: string) => {
  const up = p.replace(/[\\/]+$/, "").replace(/[\\/][^\\/]*$/, "");
  return /^[a-z]:$/i.test(up) ? up + "\\" : up;
};

const finder = new Finder<UnwrapRaw, UnwrapList>("unwrap.scan", "읽기");
const mover = new Finder<never, UnwrapDone & { items?: never[] }>("unwrap.run", "풀기");
/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로. */
const kept = {
  folder: "",
  mode: null as UnwrapMode | null,
  sel: new Set<string>(),
  open: new Set<string>(),
  done: null as UnwrapDone | null,
  pending: null as string | null,
  stops: null as Stops<string> | null,
};
/** 다른 화면에서 이 폴더의 하위 폴더를 보게 한다 (그다음 이 화면을 연다). */
export function sendToUnwrap(folder: string) {
  kept.pending = folder;
}
let onScreen = false;
export const unwrapOnScreen = () => onScreen;

interface Props {
  api: Api;
  backTo: string;
  onBack: () => void;
  /** 방주 창에서 열기 (보고 있는 폴더 그대로) */
  onOpenWindow: (folder: string) => void;
  onHistory: () => void;
  onToast: (msg: string) => void;
}

export function UnwrapView({ api, backTo, onBack, onOpenWindow, onHistory, onToast }: Props) {
  const now = useFinder(finder);
  const move = useFinder(mover); // 푸는 일 — 다른 화면에 갔다 와도 이어서 보인다
  const [opts, setOpts] = useState<UnwrapOptions | null>(null);
  const [folder, setFolder] = useState(kept.folder);
  const [mode, setMode] = useState<UnwrapMode>(kept.mode ?? "one");
  const [error, setError] = useState<string | null>(null);
  const [sel, setSel] = useState<Set<string>>(kept.sel);
  const [open, setOpen] = useState<Set<string>>(kept.open);
  const [sort, setSort] = useState<Sort<UnwrapSort>>({ key: null, desc: false });
  const [more, setMore] = useState(PAGE);
  const [look, setLook] = useState<UnwrapPreview | null>(null);
  const [back, setBack] = useState<{ done: number; total: number } | null>(null); // 되돌리는 중
  const [done, setDone] = useState<UnwrapDone | null>(kept.done);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [hold, setHold] = useState<string[] | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const run = useBangjuJob(api);
  const alive = useRef(true);
  // 이름 · 참고와 꺼낸 뒤 이름 · 파일 · 크기 · 수정한 날짜
  const wide = Math.max(0, window.innerWidth - 940);
  const { widths, startResize } = useColumnWidths(window.innerWidth < 760 ? [180, 220, 56, 70, 96] : [180 + wide * 0.25, 214 + wide * 0.7, 56, 74, 98]);
  useEffect(() => void Object.assign(kept, { folder, mode, sel, open, done }), [folder, mode, sel, open, done]);

  const busy = back ? { ...back, text: "되돌리는 중…", job: "" } : move.state === "run" ? move : null;
  const list = now.result;
  const running = now.state === "run";
  const rows = useMemo(() => (list?.items ?? []).map(toRow), [list]);
  const byKey = useMemo(() => new Map(rows.map((r) => [r.key, r])), [rows]);
  const shown = useMemo(() => arrange(rows, sort, mode), [rows, sort, mode]);
  const picked = useMemo(() => shown.filter((r) => sel.has(r.key)), [shown, sel]);

  // ---------- 읽기 ----------
  /** keep: 고른 것과 펼친 것을 그대로 (방식을 바꿨을 때처럼) */
  const read = useCallback(
    (where: string, how: UnwrapMode, keep = false) => {
      if (!where || finder.get().state === "run") return;
      setError(null);
      setLook(null);
      if (!keep) {
        setSel(new Set());
        setOpen(new Set());
        setMore(PAGE);
      }
      setFolder(where);
      if (kept.stops) kept.stops.go(where);
      else kept.stops = new Stops(where, (a, b) => low(a) === low(b));
      void finder.start(api, { folder: where, mode: how }, "하위 폴더를 살펴보는 중…");
    },
    [api],
  );
  useEffect(() => {
    if (list) setSel((s) => keepPicked(rows, s, mode));
    // 새로 읽었을 때만
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list]);
  const go = (where: string) => {
    setDone(null);
    read(where, mode);
  };
  useEffect(() => {
    alive.current = true;
    onScreen = true;
    void api
      .bangjuCall<UnwrapOptions>("unwrap.options")
      .then((o) => {
        if (!alive.current) return;
        setOpts(o);
        const how = kept.mode && finder.get().state !== "idle" ? kept.mode : o.mode;
        setMode(how);
        const want = kept.pending;
        kept.pending = null;
        if (!want) return setFolder((f) => f || o.folder);
        if (mover.get().state === "run") return onToast("하던 풀기가 있어서 이어서 보여 줘요. 끝난 뒤에 다시 해 주세요.");
        if (finder.get().state === "run") return onToast("다른 폴더를 읽는 중이에요. 끝나거나 중지한 뒤에 다시 해 주세요.");
        setDone(null);
        read(want, how);
      })
      .catch((e) => alive.current && setError(errorText(e)));
    return () => {
      alive.current = false;
      onScreen = false;
    };
  }, [api, onToast, read]);
  const pickFolder = async () => {
    const p = await api.pickFolder();
    if (p) go(p);
  };
  useEffect(
    () =>
      takeDrops({
        title: "여기에 놓으면 그 폴더의 하위 폴더를 보여 줘요",
        hint: "보기만 해요. 고르고 [풀기]를 눌러야 옮겨요",
        onDrop: (paths) =>
          // 폴더인지는 방주가 본다 (이름만으로는 알 수 없다)
          void api
            .bangjuCall<{ rows: { path: string; dir: boolean }[] }>("rename.collect", { paths: paths.slice(0, 50) })
            .then((r) => {
              const dir = r.rows.find((x) => x.dir)?.path;
              if (!dir) return onToast("폴더를 놓아 주세요.");
              if (paths.length > 1) onToast(`'${nameOf(dir)}' 폴더를 보여 드려요. 한 번에 하나씩 볼 수 있어요.`);
              live.current.go(dir);
            })
            .catch((e) => onToast(errorText(e))),
      }),
    [api, onToast],
  );
  const live = useRef({ go });
  live.current = { go };

  // ---------- 방식 ----------
  const changeMode = (to: UnwrapMode) => {
    if (to === mode) return;
    const next = keepPicked(rows, sel, to, mode);
    if (next.size < sel.size) onToast(`이 방식으로는 위험한 폴더 ${num(sel.size - next.size)}개를 선택에서 뺐어요.`);
    setSel(next);
    setMode(to);
    setLook(null);
    if (list && to === "flat" && list.mode !== "flat") read(list.folder, to, true); // 깊은 곳의 파일은 새로 읽는다
  };

  // ---------- 새 이름 미리 보기 ----------
  const ask1 = useRef(0);
  const pickedIds = useMemo(() => picked.map((r) => r.n), [picked]);
  const openIds = useMemo(() => shown.filter((r) => open.has(r.key)).slice(0, 200).map((r) => r.n), [shown, open]);
  const preview = useCallback(
    async (items: number[], opened: number[]) => {
      if (!list) return null;
      const p = await api.bangjuCall<UnwrapPreview>("unwrap.preview", { scan: list.scan, mode, items, open: opened });
      if (!p.again) return p;
      if (alive.current) read(list.folder, mode, true); // 방주가 꺼졌다 켜졌거나 그 사이 다시 읽었다
      return null;
    },
    [api, list, mode, read],
  );
  const ready = !!list && !running && (mode === "one" || list.mode === "flat");
  useEffect(() => {
    if (!ready || busy || (!pickedIds.length && !openIds.length)) return setLook(null);
    const turn = ++ask1.current;
    const t = setTimeout(() => {
      preview(pickedIds, openIds)
        .then((p) => p && alive.current && turn === ask1.current && setLook(p))
        .catch((e) => alive.current && turn === ask1.current && onToast(errorText(e)));
    }, 120);
    return () => clearTimeout(t);
  }, [ready, busy, pickedIds, openIds, preview, onToast]);

  // ---------- 고르기 ----------
  const told = useRef(0);
  const set = (keys: string[], on: boolean) => {
    if (!on) return setSel((s) => setMany(s, keys, false));
    const r = pickable(byKey, keys, mode);
    if (r.danger && Date.now() - told.current > 6000) {
      told.current = Date.now();
      onToast("'위험' 폴더는 이유를 읽고 하나씩 선택해 주세요.");
    }
    setSel((s) => setMany(s, r.keys, true));
  };
  const pick = useDragPick({ isOn: (k) => sel.has(k), set, disabled: !!busy || running });
  const toggle = (r: UnwrapRow) => setOpen((s) => setMany(s, [r.key], !s.has(r.key)));
  const easy = rows.filter((r) => r.look[mode][0] === "ok" || r.look[mode][0] === "caution");
  const allOn = easy.length > 0 && easy.every((r) => sel.has(r.key));

  // ---------- 풀기 · 되돌리기 · 폴더째 지우기 ----------
  const unwrap = (what: UnwrapRow[]) => {
    if (!list || busy) return;
    setDone(null);
    void mover.start(api, { scan: list.scan, mode, items: what.map((r) => r.n), danger: what.some((r) => r.look[mode][0] === "danger"), confirmed: true }, "꺼내는 중…");
  };
  useEffect(() => {
    if (move.state === "run" || (!move.result && !move.error)) return;
    if (move.result) setDone(move.result);
    else onToast(move.code === "cancelled" ? "중지했어요. 그때까지 꺼낸 것은 [기록]에서 되돌릴 수 있어요." : move.error!);
    mover.clear();
    read(folder, mode); // 남은 하위 폴더를 고르지 않은 채로 다시 보여 준다
    // 끝났을 때 한 번 (그때의 폴더와 방식으로)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [move]);
  const askRun = async (what: UnwrapRow[]) => {
    if (!list || !what.length || busy) return;
    if (what.length > MAX_PICK) return onToast(`한 번에 ${num(MAX_PICK)}개까지 풀 수 있어요.`);
    try {
      const p = await preview(what.map((r) => r.n), []);
      if (!p) return onToast("그 사이 바뀐 것이 있어서 다시 읽었어요. 확인하고 다시 눌러 주세요.");
      setAsk({ title: "하위 폴더 풀기", lines: runLines(what, mode, p, list.folder), confirmText: "풀기", careful: what.some((r) => r.look[mode][0] === "danger"), onConfirm: () => unwrap(what) });
    } catch (e) {
      onToast(errorText(e));
    }
  };
  const undo = async () => {
    if (!done?.batch || busy || running) return;
    setBack({ done: 0, total: 0 });
    try {
      const ev = await run("history.restore", { batches: [done.batch], confirmed: true }, (p) => alive.current && setBack({ done: p.done, total: p.total }));
      if (!alive.current) return;
      if (ev.event === "job.failed") return onToast(ev.error?.message ?? "되돌리지 못했어요.");
      const r = ev.result as { ok: number; failed_count: number };
      setDone(null);
      onToast(r.failed_count ? `${num(r.ok)}개를 되돌렸고, ${num(r.failed_count)}개는 되돌리지 못했어요. [기록]에서 확인해 주세요.` : "풀기 전으로 되돌렸어요.");
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) {
        setBack(null);
        read(folder, mode);
      }
    }
  };
  const askHold = (what: UnwrapRow[]) => what.length && !busy && setHold(what.map((r) => r.path));

  // ---------- 키 · 마우스 옆 버튼 ----------
  const layer = !!ask || !!menu || !!hold;
  useListKeys(
    layer,
    () => (sel.size ? (setSel(new Set()), true) : false),
    (one) => {
      const what = picked.length ? picked : one && byKey.get(one)?.look[mode][0] !== "block" ? [byKey.get(one)!] : [];
      if (!what.length || busy || running) return false;
      askHold(what.filter(Boolean));
      return true;
    },
  );
  /** 들렀던 폴더로 */
  const step = (d: -1 | 1) => {
    if (busy || running) return true;
    const to = kept.stops?.move(d);
    if (to) go(to.to);
    return !!to;
  };
  useSideButtons((d) => {
    if (layer) return false;
    if (!step(d)) {
      if (d < 0) onBack();
      else return false;
    }
  });

  // ---------- 오른쪽 클릭 ----------
  const doing = (fn: () => Promise<unknown>) => void fn().catch((e) => onToast(errorText(e)));
  const copy = (text: string) =>
    void navigator.clipboard
      ?.writeText(text)
      .then(() => onToast("경로를 복사했어요."))
      .catch(() => onToast("경로를 복사하지 못했어요."));
  type Click = { preventDefault(): void; clientX: number; clientY: number };
  const rowMenu = (e: Click, r: UnwrapRow) => {
    e.preventDefault();
    const many = sel.has(r.key) ? picked : [r];
    const n = many.length > 1 ? `선택한 ${num(many.length)}개 ` : "";
    const items: MenuItem[] = [
      { label: "탐색기에서 열기", onClick: () => doing(() => api.revealPath(r.path)) },
      { label: "경로 복사", onClick: () => copy(many.map((x) => x.path).join("\n")) },
    ];
    if (!busy && !running) {
      if (r.dirs) items.push({ label: "이 폴더의 하위 폴더 보기", separatorBefore: true, onClick: () => go(r.path) });
      if (r.look[mode][0] !== "block")
        items.push(
          { label: `${n}풀기…`, separatorBefore: !r.dirs, onClick: () => void askRun(many) },
          { label: `${n}폴더째 보관함으로…`, separatorBefore: true, deleteKey: true, onClick: () => askHold(many) },
        );
    }
    setMenu({ x: e.clientX, y: e.clientY, title: r.name, items });
  };
  const kidMenu = (e: Click, r: UnwrapRow, k: UnwrapKid) => {
    e.preventDefault();
    const path = `${r.path}${r.path.includes("\\") ? "\\" : "/"}${k[0]}`;
    const items: MenuItem[] = [];
    if (!k[1] && isViewable(k[0])) items.push({ label: "열어 보기", onClick: () => doing(() => api.openFile(path)) });
    items.push({ label: k[1] ? "탐색기에서 열기" : "폴더에서 보기", onClick: () => doing(() => api.revealPath(path)) }, { label: "경로 복사", onClick: () => copy(path) });
    setMenu({ x: e.clientX, y: e.clientY, title: nameOf(k[0]), items });
  };

  // ---------- 화면 ----------
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const onSort = (k: UnwrapSort) => setSort((s) => nextSort(s, k, k !== "name"));
  const bar = (p: { done: number; total: number }) => (
    <div className="bj-progress">
      <div className={"bj-progress-bar" + (p.total ? "" : " busy")} style={p.total ? { width: `${Math.min(100, (p.done / p.total) * 100)}%` } : undefined} />
    </div>
  );
  const kids = (r: UnwrapRow) => {
    const o = look?.open[String(r.n)];
    if (!o) return r.count[mode] === 0 ? null : <div className="candidate uw-kid muted" style={grid}><i /><span>읽는 중…</span></div>;
    return (
      <>
        {o.rows.map((k) => (
          <div key={k[0]} className={"candidate uw-kid" + (k[4] === "new" ? " new" : "")} style={grid} title={`${r.path}\\${k[0]}`} onContextMenu={(e) => kidMenu(e, r, k)}>
            <i />
            <span className="uw-rel">
              {k[0]}
              {k[1] && "\\"}
            </span>
            <span className="uw-to">
              {k[3] && <>→ {k[3]}</>}
              {k[4] === "new" && <em>이름이 겹쳐서 바꿔요</em>}
              {k[4] === "same" && <em className="muted">폴더와 이름이 같아서 폴더를 치운 뒤 이 이름을 써요</em>}
            </span>
            <i />
            <span className="candidate-num">{k[2] || !k[1] ? fmtSize(k[2]) : ""}</span>
          </div>
        ))}
        {o.total > o.rows.length && (
          <div className="candidate uw-kid muted" style={grid}>
            <i />
            <span>… 외 {num(o.total - o.rows.length)}개</span>
          </div>
        )}
      </>
    );
  };
  const says = done && doneText(done, fmtSize);
  const trouble = done ? [...done.failed, ...done.left] : [];
  const moves = picked.reduce((a, r) => a + Math.max(0, r.count[mode]), 0);

  return (
    <div className="bangju us jk uw">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack}>
          ← {backTo}
        </button>
        <div className="section-title bj-hist-title">하위 폴더 풀기</div>
        <button className="btn small ghost" onClick={() => onOpenWindow(folder)} title="방주 창의 [폴더 다듬기] → [하위 폴더 풀기·지우기]와 같은 기능이에요">
          방주 창에서 열기
        </button>
      </div>

      <div className="rn-body">
        <fieldset className="rn-opts" disabled={!opts || running || !!busy}>
          <div className="rn-group">
            <div className="check rn-head">
              <b>폴더</b>
              <span className="muted">풀 하위 폴더가 들어 있는 곳</span>
            </div>
            <div className="rn-fields">
              {folder && (
                <div className="uw-folder" title={folder}>
                  <FolderIcon width={15} height={15} />
                  <MiddleEllipsis text={folder} tail={24} />
                </div>
              )}
              <div className="uw-buttons">
                <button className="btn small" onClick={() => void pickFolder()}>
                  폴더 선택…
                </button>
                {folder && upOf(folder) && low(upOf(folder)) !== low(folder) && (
                  <button className="btn small ghost" onClick={() => go(upOf(folder))} title={upOf(folder)}>
                    위 폴더
                  </button>
                )}
                {opts?.suggest && low(opts.suggest) !== low(folder) && (
                  <button className="btn small ghost" onClick={() => go(opts.suggest)} title={opts.suggest}>
                    다운로드 폴더
                  </button>
                )}
              </div>
            </div>
          </div>
          <div className="rn-group">
            <div className="check rn-head">
              <b>푸는 방식</b>
            </div>
            <div className="rn-fields uw-modes" role="radiogroup" aria-label="푸는 방식">
              {(opts?.modes ?? []).map(([m, text, tip]) => (
                <label key={m} className="check">
                  <input type="radio" name="uw-mode" checked={mode === m} onChange={() => changeMode(m)} />
                  <span>
                    <b>{text}</b>
                    <span className="muted">{tip}</span>
                    <code>여행\사진\a.jpg → {m === "one" ? "사진\\a.jpg" : "a.jpg"}</code>
                  </span>
                </label>
              ))}
            </div>
          </div>
          <button className="btn primary jk-find" disabled={!folder} onClick={() => go(folder)}>
            {list && low(list.folder) === low(folder) ? "다시 읽기" : "하위 폴더 보기"}
          </button>
        </fieldset>

        <div className="rn-main">
          {(error || now.error) && !running && <div className="fv-warn jk-error">{error ?? now.error}</div>}
          {running && (
            <div className="jk-scan" role="status">
              <span title={now.text}>{now.text}</span>
              <button className="btn small" disabled={!now.job || now.stopping} onClick={() => finder.stop(api)}>
                중지
              </button>
              {bar(now)}
            </div>
          )}
          {done && says && (
            <div className={"rn-done" + (trouble.length ? " warn" : "")} role="status">
              <span>
                <b>{says[0]}</b> {says[1]}
              </span>
              {done.batch && (
                <button className="btn small" disabled={!!busy || running} onClick={() => void undo()}>
                  되돌리기
                </button>
              )}
              <button className="link-btn inline" onClick={onHistory}>
                기록 보기
              </button>
              <button className="icon-btn small" aria-label="닫기" title="닫기" onClick={() => setDone(null)}>
                <CloseIcon width={12} height={12} />
              </button>
              {trouble.length > 0 && (
                <ul>
                  {trouble.slice(0, 8).map((f) => (
                    <li key={f.path} title={f.path}>
                      {nameOf(f.path)} — {f.why}
                    </li>
                  ))}
                  {done.failed_count + done.left_count > 8 && <li>… 외 {num(done.failed_count + done.left_count - 8)}개</li>}
                </ul>
              )}
            </div>
          )}

          {!list && !running && !error && !now.error && (
            <div className="empty rn-empty jk-start">
              {opts ? (
                <>
                  <b>폴더마다 하나씩 들어 있는 파일을 한꺼번에 바깥으로 꺼내요.</b>
                  <span>폴더를 고르면 하위 폴더와 안에 든 것을 먼저 보여 줘요. 이때는 아무것도 옮기지 않아요.</span>
                  <span>이름이 겹쳐도 덮어쓰지 않고, 푼 것은 [기록]에서 한 번에 되돌릴 수 있어요.</span>
                </>
              ) : (
                "방주에서 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)"
              )}
            </div>
          )}

          {list && (
            <>
              <p className="muted jk-about" title={list.skipped.map((x) => `${x.path} (${x.why})`).join("\n")}>
                <b>{nameOf(list.folder)}</b> · {aboutText(list, rows.length)}
              </p>
              {!rows.length ? (
                <div className="empty rn-empty">{done?.ok ? "남은 하위 폴더가 없어요." : "이 폴더에는 풀 하위 폴더가 없어요."}</div>
              ) : (
                <div className={"candidate-list us-list" + (running ? " wait" : "")} role="table" aria-label="하위 폴더" {...pick}>
                  <div className="table-inner">
                    <div className="candidate head" role="row" style={grid}>
                      <input type="checkbox" checked={allOn} disabled={!easy.length || !!busy} title="모두 선택 / 모두 해제 (위험한 것은 하나씩)" onChange={() => (allOn ? setSel(new Set()) : set(easy.map((r) => r.key), true))} />
                      <HeaderCell label="하위 폴더" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                      {rows.some((r) => r.look[mode][0] !== "ok") ? (
                        <HeaderCell label="참고 · 꺼낸 뒤 이름" sortKey="level" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
                      ) : (
                        <PlainHead label="참고 · 꺼낸 뒤 이름" index={1} onResizeStart={startResize} />
                      )}
                      <HeaderCell label="파일" sortKey="files" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} align="right" />
                      <HeaderCell label="크기" sortKey="size" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} align="right" />
                      <HeaderCell label="수정한 날짜" sortKey="mtime" sort={sort} onSort={onSort} index={4} onResizeStart={startResize} />
                    </div>
                    {shown.slice(0, more).map((r) => {
                      const [level, why] = r.look[mode];
                      const on = sel.has(r.key);
                      const opened = open.has(r.key);
                      const empty = r.count[mode] === 0;
                      return (
                        <Fragment key={r.key}>
                          <div
                            role="row"
                            tabIndex={0}
                            data-pick={level === "block" ? undefined : r.key}
                            aria-selected={on}
                            aria-expanded={empty ? undefined : opened}
                            style={grid}
                            className={"candidate rn-line jk-line uw-row" + (level === "block" ? " added" : on ? " picked" : "")}
                            onDoubleClick={(e) => !(e.target as HTMLElement).closest("input, .uw-name") && toggle(r)}
                            onKeyDown={(e) => {
                              if ((e.key === "ArrowRight" && !opened) || (e.key === "ArrowLeft" && opened) || e.key === "Enter") {
                                if (e.altKey || e.ctrlKey || (e.target as HTMLElement).tagName === "INPUT") return;
                                e.preventDefault();
                                toggle(r);
                              }
                            }}
                            onContextMenu={(e) => rowMenu(e, r)}
                          >
                            <input type="checkbox" tabIndex={-1} aria-label={`${r.name} 선택`} disabled={level === "block" || !!busy} checked={on} onChange={(e) => set([r.key], e.target.checked)} />
                            <span className={"us-name uw-name" + (empty ? " none" : "")} title={`${r.path}\n누르면 안에 든 것을 보여 줘요`} onClick={() => !empty && toggle(r)}>
                              <ChevronIcon className={"uw-arrow" + (opened ? " on" : "")} width={12} height={12} />
                              <FolderIcon className="us-folder" width={16} height={16} />
                              <span>{r.name}</span>
                            </span>
                            <span className="uw-why" title={why.join("\n")}>
                              {level !== "ok" && <i className={"hold-level " + level}>{LEVEL[level]}</i>}
                              {why[0] ?? (empty ? "비어 있어요 → 폴더만 보관함으로 옮겨요" : "")}
                            </span>
                            <span className="candidate-num">{num(r.files)}</span>
                            <span className="candidate-num">{fmtSize(r.size)}</span>
                            <span className="bj-keep">{r.mtime ? fmtWhen(r.mtime) : ""}</span>
                          </div>
                          {opened && kids(r)}
                        </Fragment>
                      );
                    })}
                    {shown.length > more && (
                      <div className="fv-more">
                        <button className="btn small" onClick={() => setMore((m) => m + PAGE * 5)}>
                          {num(Math.min(PAGE * 5, shown.length - more))}개 더 보기
                        </button>
                        <span className="muted">
                          {num(shown.length)}개 중 {num(more)}개를 보고 있어요
                        </span>
                      </div>
                    )}
                  </div>
                </div>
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
                  {!back && (
                    <button className="btn" disabled={!move.job || move.stopping} onClick={() => mover.stop(api)}>
                      중지
                    </button>
                  )}
                </>
              ) : (
                <>
                  <span role="status">
                    {picked.length ? (
                      <>
                        <b>폴더 {num(picked.length)}개</b> 선택
                        <span className="muted">
                          {" "}
                          · 꺼낼 것 {num(moves)}개 · {fmtSize(picked.reduce((a, r) => a + r.size, 0))}
                          {!!look?.renamed && look.folders === picked.length && ` · 이름이 겹쳐서 바뀌는 것 ${num(look.renamed)}개`}
                        </span>
                      </>
                    ) : (
                      <span className="muted">풀 하위 폴더를 선택해 주세요</span>
                    )}
                  </span>
                  <button className="btn" disabled={!picked.length || running} onClick={() => askHold(picked)} title="안에 든 것까지 폴더째 보관함으로 옮겨요 (Delete)">
                    폴더째 지우기…
                  </button>
                  <button className="btn primary" disabled={!picked.length || !ready} onClick={() => void askRun(picked)}>
                    풀기…
                  </button>
                </>
              )}
            </div>
          )}
        </div>
      </div>

      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
      {hold && (
        <HoldDialog
          api={api}
          from="search"
          args={{ place: "folders" }}
          items={hold}
          onToast={onToast}
          onClose={(moved) => {
            setHold(null);
            if (moved.length && list) read(list.folder, mode);
          }}
        />
      )}
    </div>
  );
}
