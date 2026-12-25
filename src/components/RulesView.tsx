// 0.22.0: 모아 in 의 방주 [자동 분류] (방주 1.22.0 의 rules.* 주문, 방주 창 [자동 분류]·매일 자동 분류와 같은 core/rulejob.py).
// 다운로드처럼 파일이 쌓이는 폴더를 기준대로 나눈다: 기준 고치기 → 미리 보기(읽기만) → 고른 것만 옮기기 → [기록]에서 되돌리기.
// 기준은 방주의 파일 하나(rules.yaml)에 있다. 방주 창이나 메모장에서도 고칠 수 있어서, 저장할 때 어느 때의 것인지(rev)를 같이 보낸다.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import { takeDrops } from "../lib/dropTarget";
import { Finder, useFinder } from "../lib/finder";
import { useListKeys } from "../lib/listKeys";
import { autoLines, autoText, doneText, groupRows, moveRules, nameOf, newRule, nextPicked, runLines, toRow, type SortKey, type SortRow } from "../lib/rules";
import { useSideButtons } from "../lib/stops";
import type { SortAuto, SortDone, SortPlan, SortRaw, SortRule, SortSetup, SortState } from "../lib/types";
import { isViewable } from "../lib/viewable";
import { fmtSize, fmtWhen } from "./BangjuHistory";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { useBangjuJob } from "./GameTools";
import { HoldDialog } from "./HoldDialog";
import { ChevronIcon, CloseIcon, DownIcon, FolderIcon, UpIcon } from "./Icons";
import { RuleEditor } from "./RuleEditor";
import { HeaderCell, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

const PAGE = 200; // 기준마다 처음에 그리는 줄 수
const num = (n: number) => n.toLocaleString();
const low = (p: string) => p.replace(/[\\/]+$/, "").toLowerCase();

const finder = new Finder<SortRaw, SortPlan>("rules.plan", "미리 보기");
const mover = new Finder<never, SortDone & { items?: never[] }>("rules.run", "옮기기");
/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로. */
const kept = { sel: new Set<string>(), rows: [] as SortRow[], list: null as SortPlan | null, done: null as SortDone | null, fold: false };
let onScreen = false;
export const rulesOnScreen = () => onScreen;

interface Props {
  api: Api;
  onBack: () => void;
  onOpenWindow: () => void;
  onHistory: () => void;
  onToast: (msg: string) => void;
}

export function RulesView({ api, onBack, onOpenWindow, onHistory, onToast }: Props) {
  const now = useFinder(finder);
  const move = useFinder(mover);
  const [setup, setSetup] = useState<SortSetup | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sel, setSel] = useState(kept.sel);
  const [done, setDone] = useState(kept.done);
  const [fold, setFold] = useState(kept.fold);
  /** 고른 기준 (목록에서의 자리) */
  const [on, setOn] = useState<Set<number>>(new Set());
  const [edit, setEdit] = useState<{ rule: SortRule; at: number | null } | null>(null);
  const [sort, setSort] = useState<Sort<SortKey>>({ key: null, desc: false });
  const [more, setMore] = useState<Record<number, number>>({});
  const [back, setBack] = useState<{ done: number; total: number } | null>(null); // 되돌리는 중
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [hold, setHold] = useState<string[] | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const [time, setTime] = useState("12:00");
  const [max, setMax] = useState("");
  const [autoBusy, setAutoBusy] = useState(false);
  const [skips, setSkips] = useState(false);
  const run = useBangjuJob(api);
  const alive = useRef(true);
  const wide = Math.max(0, window.innerWidth - 940);
  const { widths, startResize } = useColumnWidths(window.innerWidth < 760 ? [190, 66, 170, 96, 120] : [206 + wide * 0.38, 70, 196 + wide * 0.42, 98, 120 + wide * 0.2]);
  useEffect(() => void Object.assign(kept, { sel, done, fold }), [sel, done, fold]);

  const busy = back ? { ...back, text: "되돌리는 중…" } : move.state === "run" ? move : null;
  const running = now.state === "run";
  const list = now.result;
  const rows = useMemo(() => (list?.items ?? []).map(toRow), [list]);
  const byKey = useMemo(() => new Map(rows.map((r) => [r.key, r])), [rows]);
  const groups = useMemo(() => (list ? groupRows(list, rows, sort) : []), [list, rows, sort]);
  const picked = useMemo(() => rows.filter((r) => sel.has(r.key)), [rows, sel]);
  const old = !!list && !!setup && list.rev !== setup.rev; // 미리 본 뒤에 기준이 바뀌었다

  // ---------- 기준 읽기 · 저장 ----------
  const saving = useRef(0);
  const load = useCallback(async () => {
    try {
      const s = await api.bangjuCall<SortSetup>("rules.get");
      if (!alive.current || saving.current) return;
      setError(null);
      setSetup((was) => {
        if (was && was.rules.length !== s.rules.length) setOn(new Set());
        return s;
      });
      setTime(s.auto.time);
      setMax(s.auto.max ? String(s.auto.max) : "");
    } catch (e) {
      if (alive.current) setError(errorText(e));
    }
  }, [api]);
  useEffect(() => {
    alive.current = true;
    onScreen = true;
    void load();
    let off: (() => void) | undefined;
    let t = 0;
    const soon = () => {
      clearTimeout(t);
      t = window.setTimeout(() => void load(), 200);
    };
    void api.onBangjuEvent((ev) => ev.event === "changed" && ev.what === "rules" && soon()).then((u) => (alive.current ? (off = u) : u()));
    // 메모장으로 고치고 돌아왔을 때 (방주가 꺼져 있으면 일부러 켜지는 않는다)
    const focus = () => void api.bangjuStatus().then((s) => s.connected && soon());
    window.addEventListener("focus", focus);
    return () => {
      alive.current = false;
      onScreen = false;
      clearTimeout(t);
      off?.();
      window.removeEventListener("focus", focus);
    };
  }, [api, load]);

  /** 폴더와 기준을 저장한다. 화면은 먼저 바꾸고, 안 되면 다시 읽는다. */
  const save = useCallback(
    async (patch: Partial<Pick<SortState, "sources" | "rules">>) => {
      if (!setup || setup.error || saving.current) return false;
      const next = { ...setup, ...patch };
      setSetup(next);
      saving.current++;
      try {
        const s = await api.bangjuCall<SortState>("rules.save", { rev: setup.rev, sources: next.sources.map(({ path, subfolders }) => ({ path, subfolders })), rules: next.rules, confirmed: true });
        if (alive.current) setSetup({ ...next, ...s });
        return true;
      } catch (e) {
        onToast(errorText(e));
        saving.current--;
        await load();
        saving.current++;
        return false;
      } finally {
        saving.current--;
      }
    },
    [api, load, onToast, setup],
  );

  // ---------- 분류할 폴더 ----------
  const addFolders = (paths: string[]) => {
    if (!setup || setup.error) return;
    const have = new Set(setup.sources.map((s) => low(s.path)));
    const fresh = paths.filter((p) => !have.has(low(p)));
    if (!fresh.length) return onToast("이미 들어 있는 폴더예요.");
    void save({ sources: [...setup.sources, ...fresh.map((path) => ({ path, subfolders: false, there: true }))] });
  };
  const live = useRef({ addFolders });
  live.current = { addFolders };
  const pickFolder = async () => {
    const p = await api.pickFolder("분류할 폴더 선택");
    if (p) live.current.addFolders([p]);
  };
  const dropSource = (path: string) => setup && void save({ sources: setup.sources.filter((s) => s.path !== path) });
  useEffect(
    () =>
      edit
        ? undefined
        : takeDrops({
            title: "여기에 놓으면 분류할 폴더에 들어가요",
            hint: "폴더만 들어가요. 옮기는 건 미리 보고 나서예요",
            onDrop: (paths) =>
              // 폴더인지는 방주가 본다 (이름만으로는 알 수 없다)
              void api
                .bangjuCall<{ rows: { path: string; dir: boolean }[] }>("rename.collect", { paths: paths.slice(0, 50) })
                .then((r) => {
                  const dirs = r.rows.filter((x) => x.dir).map((x) => x.path);
                  if (dirs.length < paths.length) onToast("폴더만 넣을 수 있어요.");
                  if (dirs.length) live.current.addFolders(dirs);
                })
                .catch((e) => onToast(errorText(e))),
          }),
    [api, edit, onToast],
  );

  // ---------- 기준 ----------
  const rules = setup?.rules ?? [];
  const at = [...on].filter((i) => i < rules.length).sort((a, b) => a - b);
  const shift = (which: number[], d: -1 | 1) => {
    const r = moveRules(rules, which, d);
    if (!r) return;
    setOn(new Set(r.picked));
    void save({ rules: r.rules });
  };
  const enable = (which: number[], enabled: boolean) => void save({ rules: rules.map((r, i) => (which.includes(i) ? { ...r, enabled } : r)) });
  const askDrop = (which: number[]) =>
    which.length &&
    setAsk({
      title: "기준 지우기",
      lines: [which.length === 1 ? `'${rules[which[0]].name}' 기준을 지울까요?` : `기준 ${num(which.length)}개를 지울까요?`, "기준만 지워요. 이미 옮긴 파일은 그대로 있어요."],
      confirmText: "지우기",
      onConfirm: () => {
        setOn(new Set());
        void save({ rules: rules.filter((_r, i) => !which.includes(i)) });
      },
    });
  const copyRule = (i: number) => {
    void save({ rules: [...rules.slice(0, i + 1), { ...rules[i], name: `${rules[i].name} (복사)` }, ...rules.slice(i + 1)] });
    setOn(new Set([i + 1]));
  };
  const saveRule = (r: SortRule) => {
    const i = edit?.at ?? null;
    setEdit(null);
    setOn(new Set([i ?? rules.length]));
    void save({ rules: i === null ? [...rules, r] : rules.map((x, k) => (k === i ? r : x)) });
  };
  const askReset = () =>
    setAsk({
      title: "기본 기준으로 되돌리기",
      lines: ["분류할 폴더와 기준을 처음 모습(다운로드 폴더 나누기)으로 되돌릴까요?", "지금 기준은 같은 폴더에 rules.yaml.bak 이라는 이름으로 남겨 둬요."],
      confirmText: "되돌리기",
      careful: true,
      onConfirm: () =>
        void api
          .bangjuCall("rules.reset", { confirmed: true })
          .then(() => (setOn(new Set()), load()))
          .catch((e) => onToast(errorText(e))),
    });
  const rulePick = useDragPick({ isOn: (k) => on.has(Number(k)), set: (ks, v) => setOn((s) => setMany(s, ks.map(Number), v)), disabled: !!busy });

  // ---------- 미리 보기 ----------
  const list1 = useRef<HTMLDivElement>(null);
  const look = useCallback(async () => {
    if (finder.get().state === "run" || mover.get().state === "run") return null;
    setMore({});
    await finder.start(api, {}, "분류할 폴더를 살펴보는 중…");
    return finder.get().result;
  }, [api]);
  useEffect(() => {
    if (!list || kept.list === list) return; // 다른 화면에 갔다 왔을 뿐이면 고른 것 그대로
    kept.list = list;
    const before = kept.rows;
    kept.rows = rows;
    setSel((s) => nextPicked(rows, before, s));
    setSkips(false);
    list1.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    // 새로 미리 봤을 때만
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list]);
  const set = (keys: string[], v: boolean) => setSel((s) => setMany(s, keys, v));
  const pick = useDragPick({ isOn: (k) => sel.has(k), set, disabled: !!busy || running });
  const onSort = (k: SortKey) => setSort((s) => nextSort(s, k, k === "size" || k === "mtime"));

  // ---------- 옮기기 · 되돌리기 ----------
  const askRun = (what: SortRow[]) =>
    list &&
    what.length &&
    setAsk({
      title: "자동 분류",
      lines: runLines(what, fmtSize(what.reduce((a, r) => a + r.size, 0))),
      confirmText: "옮기기",
      onConfirm: () => {
        setDone(null);
        void mover.start(api, { plan: list.plan, items: what.map((r) => r.n), confirmed: true }, "기준대로 옮기는 중…");
      },
    });
  useEffect(() => {
    if (move.state === "run" || (!move.result && !move.error)) return;
    if (move.result) setDone(move.result);
    else onToast(move.code === "cancelled" ? "중지했어요. 그때까지 옮긴 것은 [기록]에서 되돌릴 수 있어요." : move.error!);
    mover.clear();
    void look(); // 남은 것을 다시 보여 준다
    // 끝났을 때 한 번
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [move]);
  const undo = async () => {
    if (!done?.batch || busy || running) return;
    setBack({ done: 0, total: 0 });
    try {
      const ev = await run("history.restore", { batches: [done.batch], confirmed: true }, (p) => alive.current && setBack({ done: p.done, total: p.total }));
      if (!alive.current) return;
      if (ev.event === "job.failed") return onToast(ev.error?.message ?? "되돌리지 못했어요.");
      const r = ev.result as { ok: number; failed_count: number };
      setDone(null);
      onToast(r.failed_count ? `${num(r.ok)}개를 되돌렸고, ${num(r.failed_count)}개는 되돌리지 못했어요. [기록]에서 확인해 주세요.` : "옮기기 전으로 되돌렸어요.");
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) {
        setBack(null);
        void look();
      }
    }
  };

  // ---------- 하루 한 번 ----------
  const auto = setup?.auto;
  const setAuto = async (args: { on?: boolean; time?: string; max?: number }, said?: string) => {
    setAutoBusy(true);
    try {
      const a = await api.bangjuCall<SortAuto>("rules.auto", { ...args, confirmed: true });
      if (!alive.current) return;
      setSetup((s) => s && { ...s, auto: a });
      setTime(a.time);
      setMax(a.max ? String(a.max) : "");
      if (said) onToast(said);
    } catch (e) {
      onToast(errorText(e));
      if (alive.current) await load();
    } finally {
      if (alive.current) setAutoBusy(false);
    }
  };
  /** 켜기 전에 지금 기준으로 몇 개나 옮겨질지 세어서 보여 준다 */
  const askAuto = async () => {
    if (!auto || !setup) return;
    const p = list && !old && !running ? list : await look();
    if (!alive.current || !p) return;
    const n = p.total_items ?? p.items.length;
    setAsk({ title: "하루 한 번 자동 분류", lines: autoLines(time, n, auto.max), confirmText: "켜기", careful: !!auto.max && n > auto.max, onConfirm: () => void setAuto({ on: true, time }, `켰어요. 매일 ${time}에 분류해요.`) });
  };
  const saveMax = () => {
    const n = Math.max(0, Math.min(100_000, Math.floor(Number(max) || 0)));
    if (auto && n !== auto.max) void setAuto({ max: n });
    else setMax(n ? String(n) : "");
  };

  // ---------- 키 · 마우스 옆 버튼 ----------
  const layer = !!ask || !!menu || !!hold || !!edit;
  useListKeys(
    layer,
    () => (on.size ? (setOn(new Set()), true) : sel.size ? (setSel(new Set()), true) : false),
    (one) => {
      // 기준 목록에서만 (미리 보기는 지우는 목록이 아니라 옮길 파일을 고르는 목록)
      if (busy || !setup || document.activeElement?.closest(".rl-folders") || (one !== undefined && !/^\d+$/.test(one))) return false;
      const what = at.length ? at : one !== undefined ? [Number(one)] : [];
      if (!what.length) return false;
      askDrop(what);
      return true;
    },
  );
  useSideButtons((d) => {
    if (layer || d > 0) return false;
    onBack();
  });

  // ---------- 오른쪽 클릭 ----------
  const doing = (fn: () => Promise<unknown>) => void fn().catch((e) => onToast(errorText(e)));
  const copy = (text: string) =>
    void navigator.clipboard
      ?.writeText(text)
      .then(() => onToast("경로를 복사했어요."))
      .catch(() => onToast("경로를 복사하지 못했어요."));
  type Click = { preventDefault(): void; clientX: number; clientY: number };
  const sourceMenu = (e: Click, path: string) => {
    e.preventDefault();
    setMenu({
      x: e.clientX,
      y: e.clientY,
      title: nameOf(path),
      items: [
        { label: "탐색기에서 열기", onClick: () => doing(() => api.revealPath(path)) },
        { label: "경로 복사", onClick: () => copy(path) },
        { label: "분류할 폴더에서 빼기", separatorBefore: true, deleteKey: true, onClick: () => dropSource(path) },
      ],
    });
  };
  const ruleMenu = (e: Click, i: number) => {
    e.preventDefault();
    const many = on.has(i) ? at : [i];
    if (!on.has(i)) setOn(new Set([i]));
    const n = many.length > 1 ? `선택한 ${num(many.length)}개 ` : "";
    const some = many.some((k) => !rules[k].enabled);
    const items: MenuItem[] = [];
    if (many.length === 1) items.push({ label: "고치기…", onClick: () => setEdit({ rule: rules[i], at: i }) }, { label: "복사해서 하나 더", onClick: () => copyRule(i) });
    items.push(
      { label: n + (some ? "켜기" : "끄기"), onClick: () => enable(many, some) },
      { label: "위로", separatorBefore: true, disabled: many[0] === 0, onClick: () => shift(many, -1) },
      { label: "아래로", disabled: many[many.length - 1] === rules.length - 1, onClick: () => shift(many, 1) },
    );
    if (many.length === 1 && rules[i].action === "move") {
      const base = rules[i].move_to.replace(/[\\/]+[^\\/]*\{.*$/, "");
      items.push({ label: "옮길 폴더를 탐색기에서 열기", separatorBefore: true, onClick: () => doing(() => api.revealPath(base)) });
    }
    items.push({ label: `${n}지우기…`, separatorBefore: true, deleteKey: true, onClick: () => askDrop(many) });
    setMenu({ x: e.clientX, y: e.clientY, title: rules[i].name, items });
  };
  const rowMenu = (e: Click, r: SortRow) => {
    e.preventDefault();
    const many = sel.has(r.key) ? picked : [r];
    const items: MenuItem[] = [];
    if (isViewable(r.name)) items.push({ label: "열어 보기", onClick: () => doing(() => api.openFile(r.path)) });
    items.push({ label: "폴더에서 보기", onClick: () => doing(() => api.revealPath(r.path)) }, { label: "경로 복사", onClick: () => copy(r.path) });
    if (!busy && !running) {
      const same = rows.filter((x) => x.rule === r.rule).map((x) => x.key);
      items.push(
        { label: "이 기준의 파일 모두 선택", separatorBefore: true, onClick: () => set(same, true) },
        { label: "이 기준의 파일 모두 선택 해제", onClick: () => set(same, false) },
        { label: "이 기준의 파일만 선택", onClick: () => setSel(new Set(same)) },
      );
      if (!old) items.push({ label: many.length > 1 ? `선택한 ${num(many.length)}개 옮기기…` : "이 파일만 옮기기…", separatorBefore: true, onClick: () => askRun(many) });
      items.push({ label: "이 파일만 보관함으로…", separatorBefore: old, onClick: () => setHold([r.path]) });
    }
    setMenu({ x: e.clientX, y: e.clientY, title: r.name, items });
  };

  // ---------- 화면 ----------
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const bar = (p: { done: number; total: number }) => (
    <div className="bj-progress">
      <div className={"bj-progress-bar" + (p.total ? "" : " busy")} style={p.total ? { width: `${Math.min(100, (p.done / p.total) * 100)}%` } : undefined} />
    </div>
  );
  const says = done && doneText(done, fmtSize);
  const lit = rules.filter((r) => r.enabled).length;
  const can = !!setup && !setup.error && !busy && !running;

  return (
    <div className="bangju us jk rl">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack}>
          ← 방주
        </button>
        <div className="section-title bj-hist-title">자동 분류</div>
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창의 [자동 분류]와 같은 기능이에요. 기준도 함께 써요">
          방주 창에서 열기
        </button>
      </div>

      <div className="rn-body">
        <fieldset className="rn-opts" disabled={!setup || !!setup.error || !!busy}>
          <div className="rn-group">
            <div className="check rn-head">
              <b>분류할 폴더</b>
            </div>
            <div className="rn-fields">
              {setup && !setup.sources.length && <p className="muted">폴더를 하나 이상 넣어 주세요. 끌어다 놓아도 돼요.</p>}
              {!!setup?.sources.length && (
                <ul className="jk-folders rl-folders">
                  {setup.sources.map((s) => (
                    <li
                      key={s.path}
                      tabIndex={0}
                      title={s.there ? s.path : `${s.path}\n지금은 찾을 수 없는 폴더예요 (연결하지 않은 드라이브일 수 있어요)`}
                      className={s.there ? undefined : "gone"}
                      onContextMenu={(e) => sourceMenu(e, s.path)}
                      onKeyDown={(e) => e.key === "Delete" && (e.preventDefault(), dropSource(s.path))}
                    >
                      <FolderIcon width={15} height={15} />
                      <MiddleEllipsis text={s.path} tail={20} />
                      <button className="icon-btn small" aria-label={`${nameOf(s.path)} 빼기`} title="빼기 (Delete)" onClick={() => dropSource(s.path)}>
                        <CloseIcon width={11} height={11} />
                      </button>
                      <label className="check" title="하위 폴더 안의 파일도 분류해요. 프로그램·게임·개발 폴더는 통째로 건너뛰어요">
                        <input type="checkbox" checked={s.subfolders} onChange={(e) => void save({ sources: setup.sources.map((x) => (x.path === s.path ? { ...x, subfolders: e.target.checked } : x)) })} />
                        하위 폴더도{!s.there && <em>찾을 수 없어요</em>}
                      </label>
                    </li>
                  ))}
                </ul>
              )}
              <div className="uw-buttons">
                <button className="btn small" onClick={() => void pickFolder()}>
                  폴더 추가…
                </button>
              </div>
            </div>
          </div>

          <button className="btn primary jk-find" disabled={running || !setup?.sources.length || !lit} onClick={() => (setDone(null), void look())}>
            {list && !old ? "다시 미리 보기" : "미리 보기"}
          </button>

          <div className={"rn-group" + (auto?.registered ? " on" : "")}>
            <div className="check rn-head rl-auto">
              <b>하루 한 번 자동으로</b>
              <button
                type="button"
                role="switch"
                aria-checked={!!auto?.registered}
                aria-label="하루 한 번 자동으로 분류"
                className={"toggle" + (auto?.registered ? " on" : "")}
                disabled={!auto?.available || autoBusy || running || (!auto.registered && (!setup?.sources.length || !lit))}
                onClick={() => (auto?.registered ? void setAuto({ on: false }, "껐어요. 이제 자동으로 분류하지 않아요.") : void askAuto())}
              >
                <span />
              </button>
            </div>
            <div className="rn-fields">
              <p className="muted">{auto ? autoText(auto) : ""}</p>
              <label className="rn-row">
                <span>시간</span>
                <input type="time" className="text-input compact rl-time" value={time} disabled={!auto?.available || autoBusy} onChange={(e) => e.target.value && setTime(e.target.value)} />
                {auto?.registered && time !== auto.time && (
                  <button type="button" className="btn small" disabled={autoBusy} onClick={() => void setAuto({ on: true, time }, `이제 매일 ${time}에 분류해요.`)}>
                    바꾸기
                  </button>
                )}
              </label>
              <label className="rn-row" title="기준이 엉뚱한 곳에 걸렸을 때를 막아요. 옮길 파일이 이보다 많으면 하나도 옮기지 않고 멈춰요. 비우면 제한이 없어요">
                <span>한 번에 최대</span>
                <input
                  type="number"
                  min={0}
                  max={100000}
                  className="text-input compact short"
                  value={max}
                  placeholder="제한 없음"
                  disabled={!auto || autoBusy}
                  onChange={(e) => setMax(e.target.value)}
                  onBlur={saveMax}
                  onKeyDown={(e) => e.key === "Enter" && saveMax()}
                />
                <em>개</em>
              </label>
              {auto?.last && (
                <p className={auto.last.warn ? "rl-last warn" : "rl-last muted"}>
                  마지막 {fmtWhen(auto.last.time)} · {auto.last.text}
                </p>
              )}
            </div>
          </div>
        </fieldset>

        <div className="rn-main rl-main">
          {error && <div className="fv-warn jk-error">{error}</div>}
          {!setup && !error && <div className="empty rn-empty">방주에서 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)</div>}
          {setup?.error && (
            <div className="fv-warn jk-error rl-broken" role="alert">
              <span>
                <b>기준 파일을 읽지 못했어요.</b> {setup.error}
              </span>
              <span>
                <button className="btn small" onClick={() => doing(() => api.openFile(setup.file).catch(() => api.revealPath(setup.file)))}>
                  기준 파일 열기
                </button>
                <button className="btn small" onClick={() => void load()}>
                  다시 읽기
                </button>
                <button className="btn small" onClick={askReset}>
                  기본 기준으로…
                </button>
              </span>
            </div>
          )}

          {setup && !setup.error && (
            <section className="rl-rules">
              <div className="rl-bar">
                <button className="rl-fold" aria-expanded={!fold} onClick={() => setFold(!fold)}>
                  <ChevronIcon className={"uw-arrow" + (fold ? "" : " on")} width={12} height={12} />
                  <b>분류 기준</b>
                  <span className="muted">{rules.length ? (lit === rules.length ? `${num(lit)}개` : `${num(rules.length)}개 중 ${num(lit)}개 켜짐`) : ""}</span>
                </button>
                {!fold && (
                  <>
                    <button className="btn small" disabled={!can} onClick={() => setEdit({ rule: newRule(), at: null })}>
                      추가…
                    </button>
                    <button className="btn small" disabled={!can || at.length !== 1} onClick={() => setEdit({ rule: rules[at[0]], at: at[0] })}>
                      고치기…
                    </button>
                    <button className="btn small" disabled={!can || !at.length} onClick={() => askDrop(at)} title="Delete">
                      지우기…
                    </button>
                    <button className="icon-btn small" disabled={!can || !moveRules(rules, at, -1)} aria-label="위로" title="위로 (먼저 보게)" onClick={() => shift(at, -1)}>
                      <UpIcon width={14} height={14} />
                    </button>
                    <button className="icon-btn small" disabled={!can || !moveRules(rules, at, 1)} aria-label="아래로" title="아래로 (나중에 보게)" onClick={() => shift(at, 1)}>
                      <DownIcon width={14} height={14} />
                    </button>
                  </>
                )}
              </div>
              {!fold && (
                <>
                  <div className="muted rl-hint">
                    <span>위에서부터 차례로 보고, 처음 맞는 기준 하나만 써요.</span>
                    <button className="link-btn inline" onClick={() => doing(() => api.revealPath(setup.file))} title={`${setup.file}\n메모장으로 직접 고쳐도 돼요`}>
                      기준 파일 보기
                    </button>
                    <button className="link-btn inline" disabled={!can} onClick={askReset}>
                      기본 기준으로 되돌리기
                    </button>
                  </div>
                  {!rules.length ? (
                    <div className="empty rn-empty">기준이 없어요. [추가…]를 눌러 만들어 주세요.</div>
                  ) : (
                    <div className="rl-list candidate-list" role="listbox" aria-label="분류 기준" aria-multiselectable {...rulePick}>
                      {rules.map((r, i) => (
                        <div
                          key={i}
                          role="option"
                          tabIndex={0}
                          data-pick={i}
                          aria-selected={on.has(i)}
                          className={"rl-rule" + (on.has(i) ? " picked" : "") + (r.enabled ? "" : " off")}
                          onClick={(e) => !(e.target as HTMLElement).closest("button") && !e.ctrlKey && !e.shiftKey && setOn(new Set([i]))}
                          onDoubleClick={(e) => can && !(e.target as HTMLElement).closest("button") && setEdit({ rule: r, at: i })}
                          onKeyDown={(e) => {
                            if (!can || (e.target as HTMLElement).tagName === "BUTTON") return;
                            const d = e.key === "ArrowUp" ? -1 : e.key === "ArrowDown" ? 1 : 0;
                            if (e.key === "Enter") setEdit({ rule: r, at: i });
                            else if (d && e.altKey) shift(at.length ? at : [i], d as -1 | 1);
                            else if (d) {
                              const to = (e.currentTarget.parentElement?.children[i + d] as HTMLElement | undefined) ?? null;
                              to?.focus();
                              if (to) setOn(new Set([i + d]));
                            } else return;
                            e.preventDefault();
                          }}
                          onContextMenu={(e) => can && ruleMenu(e, i)}
                        >
                          <button type="button" role="switch" aria-checked={r.enabled} aria-label={`${r.name} 켜기`} className={"toggle small" + (r.enabled ? " on" : "")} disabled={!can} onClick={() => enable([i], !r.enabled)}>
                            <span />
                          </button>
                          <span className="rl-no">{i + 1}</span>
                          <b title={r.name}>{r.name}</b>
                          <span className="rl-when" title={r.when}>
                            {r.when}
                          </span>
                          <span className={"rl-does" + (r.action === "quarantine" ? " hold" : "")} title={r.does}>
                            {r.does}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              )}
            </section>
          )}

          <div ref={list1} className="rl-result">
            {now.error && !running && <div className="fv-warn jk-error">{now.error}</div>}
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
              <div className={"rn-done" + (done.failed_count ? " warn" : "")} role="status">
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
                {done.failed.length > 0 && (
                  <ul>
                    {done.failed.slice(0, 8).map((f) => (
                      <li key={f.path} title={f.path}>
                        {nameOf(f.path)} — {f.why}
                      </li>
                    ))}
                    {done.failed_count > 8 && <li>… 외 {num(done.failed_count - 8)}개</li>}
                  </ul>
                )}
              </div>
            )}

            {setup && !setup.error && !list && !running && !now.error && (
              <div className="empty rn-empty jk-start">
                <b>[미리 보기]를 누르면 기준대로 옮길 파일을 먼저 보여 줘요.</b>
                <span>이때는 아무것도 옮기지 않아요. 목록에서 고른 것만 옮기고, 옮긴 것은 [기록]에서 되돌릴 수 있어요.</span>
                <span>받는 중인 파일과 방금 바뀐 파일은 건너뛰어요.</span>
              </div>
            )}

            {list && (
              <>
                {old && (
                  <div className="fv-warn jk-error rl-old" role="status">
                    <span>미리 본 뒤에 기준이 바뀌었어요. 다시 미리 본 다음에 옮길 수 있어요.</span>
                    <button className="btn small" disabled={!can} onClick={() => void look()}>
                      다시 미리 보기
                    </button>
                  </div>
                )}
                <p className="muted jk-about">
                  {list.about}
                  {list.skipped_count > 0 && (
                    <button className="link-btn inline" aria-expanded={skips} onClick={() => setSkips(!skips)}>
                      {skips ? "접기" : "건너뛴 폴더 보기"}
                    </button>
                  )}
                </p>
                {skips && (
                  <ul className="rl-skips">
                    {list.skipped.map((x) => (
                      <li key={x.path} title={x.path}>
                        <MiddleEllipsis text={x.path} tail={30} />
                        <span className="muted">{x.why}</span>
                      </li>
                    ))}
                    {list.skipped_count > list.skipped.length && <li className="muted">… 외 {num(list.skipped_count - list.skipped.length)}개</li>}
                  </ul>
                )}
                {!rows.length ? (
                  <div className="empty rn-empty">{done?.ok ? "남은 것이 없어요. 모두 제자리로 갔어요." : "지금은 옮길 파일이 없어요."}</div>
                ) : (
                  <div className={"candidate-list us-list" + (running || old ? " wait" : "")} role="table" aria-label="옮길 파일" {...pick}>
                    <div className="table-inner">
                      <div className="candidate head" role="row" style={grid}>
                        <input
                          type="checkbox"
                          disabled={!!busy}
                          checked={picked.length === rows.length}
                          ref={(el) => {
                            if (el) el.indeterminate = picked.length > 0 && picked.length < rows.length;
                          }}
                          title="모두 선택 / 모두 해제"
                          onChange={() => setSel(picked.length === rows.length ? new Set() : new Set(byKey.keys()))}
                        />
                        <HeaderCell label="파일" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                        <HeaderCell label="크기" sortKey="size" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} align="right" />
                        <HeaderCell label="옮길 곳" sortKey="to" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} />
                        <HeaderCell label="수정한 날짜" sortKey="mtime" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} />
                        <HeaderCell label="지금 위치" sortKey="folder" sort={sort} onSort={onSort} index={4} onResizeStart={startResize} />
                      </div>
                      {groups.map((g) => {
                        const keys = g.rows.map((r) => r.key);
                        const n = keys.filter((k) => sel.has(k)).length;
                        const upTo = more[g.rule] ?? PAGE;
                        return (
                          <div key={g.rule} role="rowgroup">
                            <label className="jk-group">
                              <input
                                type="checkbox"
                                disabled={!!busy}
                                checked={n === keys.length}
                                ref={(el) => {
                                  if (el) el.indeterminate = n > 0 && n < keys.length;
                                }}
                                onChange={() => set(keys, n < keys.length)}
                              />
                              <b>{g.name}</b>
                              <span className="muted">
                                {num(g.count)}개 · {fmtSize(g.bytes)}
                                {g.hold && " · 보관함으로"}
                              </span>
                            </label>
                            {g.rows.slice(0, upTo).map((r) => (
                              <div
                                key={r.key}
                                role="row"
                                data-pick={r.key}
                                tabIndex={0}
                                aria-selected={sel.has(r.key)}
                                style={grid}
                                className={"candidate rn-line jk-line rl-row" + (sel.has(r.key) ? " picked" : "")}
                                title={`${r.path}\n→ ${r.to || "보관함"}`}
                                onDoubleClick={() => doing(() => (isViewable(r.name) ? api.openFile(r.path) : api.revealPath(r.path)))}
                                onContextMenu={(e) => rowMenu(e, r)}
                              >
                                <input type="checkbox" tabIndex={-1} aria-label={`${r.name} 선택`} disabled={!!busy} checked={sel.has(r.key)} onChange={(e) => set([r.key], e.target.checked)} />
                                <span className="us-name">
                                  <span>{r.name}</span>
                                </span>
                                <span className="candidate-num">{fmtSize(r.size)}</span>
                                <span className={"rl-dest" + (r.to ? "" : " hold")}>
                                  {r.clash && <i title="옮길 곳에 같은 이름이 있어서 '이름 (1)'처럼 바꿔요">이름 겹침</i>}
                                  {r.to ? <MiddleEllipsis text={r.to} tail={22} /> : "보관함"}
                                </span>
                                <span className="bj-keep">{r.mtime ? fmtWhen(r.mtime) : ""}</span>
                                <span className="candidate-path">
                                  <MiddleEllipsis text={r.folder} tail={18} />
                                </span>
                              </div>
                            ))}
                            {g.rows.length > upTo && (
                              <div className="fv-more">
                                <button className="btn small" onClick={() => setMore((m) => ({ ...m, [g.rule]: upTo + PAGE * 5 }))}>
                                  {num(Math.min(PAGE * 5, g.rows.length - upTo))}개 더 보기
                                </button>
                                <span className="muted">
                                  {num(g.rows.length)}개 중 {num(upTo)}개를 보고 있어요
                                </span>
                              </div>
                            )}
                          </div>
                        );
                      })}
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
                          <b>파일 {num(picked.length)}개</b> 선택
                          <span className="muted"> · {fmtSize(picked.reduce((a, r) => a + r.size, 0))}</span>
                        </>
                      ) : (
                        <span className="muted">옮길 파일을 선택해 주세요</span>
                      )}
                    </span>
                    <button className="btn primary" disabled={!picked.length || running || old} onClick={() => askRun(picked)}>
                      옮기기…
                    </button>
                  </>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
      {edit && setup && <RuleEditor api={api} rule={edit.rule} fresh={edit.at === null} kinds={setup.kinds} onSave={saveRule} onClose={() => setEdit(null)} />}
      {hold && (
        <HoldDialog
          api={api}
          from="search"
          items={hold}
          onToast={onToast}
          onClose={(moved) => {
            setHold(null);
            if (moved.length) void look();
          }}
        />
      )}
    </div>
  );
}
