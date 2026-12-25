// 0.12.0: 모아 in 의 방주 [이름 바꾸기] (방주 1.13.0 의 rename.* 주문).
// 왼쪽에서 방법을 켜면 새 이름이 바로 보이고, [이름 바꾸기]를 눌러야 실제로 바뀐다. 끝나면 그 자리에서 되돌릴 수 있다 ([기록]에서도).
// 목록은 모아가 들고 있고, 물을 때마다 다 보낸다. 새 이름·겹침·바꾸면 안 되는 자리는 모두 방주가 정한다 (방주 창과 같은 core/renamer.py).
// 넣는 길: 끌어다 놓기 · [파일 추가…] · [폴더 추가…] · 파일 찾기의 '이름 바꾸기로 보내기'.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { DELETE_KEY } from "../lib/deleteKey";
import { setMany, useDragPick } from "../lib/dragPick";
import { takeDrops } from "../lib/dropTarget";
import { parentOf } from "../lib/find";
import type { RenameItem, RenameOptions, RenameOrder, RenamePreview, RenameResult, RenameStatus } from "../lib/types";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { useBangjuJob } from "./GameTools";
import { FolderIcon } from "./Icons";
import { Modal } from "./Modal";
import { MiddleEllipsis, PlainHead, useColumnWidths } from "./Table";

const MAX = 10_000; // 방주 rename.py MAX_FILES
const PAGE = 300;
const num = (n: number) => n.toLocaleString();
const low = (p: string) => p.replace(/[\\/]+$/, "").toLowerCase();
const baseOf = (p: string) => p.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || p;
const dirOf = (p: string) => parentOf(p) || p;

const STATUS: Record<RenameStatus, string> = { ok: "바뀜", same: "그대로", conflict: "겹침", bad: "쓸 수 없음" };
const ORDERS: [RenameOrder, string][] = [
  ["added", "넣은 순서"],
  ["name", "이름순"],
  ["mtime", "수정한 날짜순"],
  ["taken", "찍은 날짜순 (사진)"],
  ["size", "크기순"],
];
const DATES: [string, string][] = [
  ["%Y-%m-%d", "2024-05-03"],
  ["%Y%m%d", "20240503"],
  ["%Y-%m-%d_%H%M%S", "2024-05-03_142210"],
  ["%Y%m%d_%H%M%S", "20240503_142210"],
  ["%y%m%d", "240503"],
  ["%Y년 %m월 %d일", "2024년 05월 03일"],
];
const POS: ["front" | "back" | "replace", string][] = [
  ["front", "앞에"],
  ["back", "뒤에"],
  ["replace", "이름 대신"],
];

type Group = "replace" | "cut" | "case" | "date" | "num" | "add" | "ext";
const GROUPS: [Group, string][] = [
  ["replace", "글자 바꾸기"],
  ["cut", "글자 지우기"],
  ["num", "번호 붙이기"],
  ["date", "날짜 붙이기"],
  ["add", "앞·뒤에 넣기"],
  ["case", "대소문자 (영어)"],
  ["ext", "확장자"],
];
const DEFAULTS = {
  find: "",
  replace: "",
  match_case: false,
  regex: false,
  cut_front: 0,
  cut_back: 0,
  strip_brackets: false,
  tidy_spaces: false,
  case: "lower" as NonNullable<RenameOptions["case"]>,
  date_mode: "modified" as NonNullable<RenameOptions["date_mode"]>,
  date_format: DATES[0][0],
  date_pos: "front" as NonNullable<RenameOptions["date_pos"]>,
  date_sep: "_",
  number_pos: "back" as NonNullable<RenameOptions["number_pos"]>,
  number_start: 1,
  number_step: 1,
  number_digits: 3,
  number_sep: "_",
  prefix: "",
  suffix: "",
  ext_mode: "lower" as NonNullable<RenameOptions["ext_mode"]>,
  ext_value: "",
};
type Values = typeof DEFAULTS;

/** 켠 방법만 방주에 보낸다 (방주 창 rename_tab.options() 와 같은 뜻). */
function optionsOf(on: Set<Group>, v: Values): RenameOptions {
  return {
    ...(on.has("replace") ? { find: v.find, replace: v.replace, match_case: v.match_case, regex: v.regex } : {}),
    ...(on.has("cut") ? { cut_front: v.cut_front, cut_back: v.cut_back, strip_brackets: v.strip_brackets, tidy_spaces: v.tidy_spaces } : {}),
    ...(on.has("case") ? { case: v.case } : {}),
    ...(on.has("date") ? { date_mode: v.date_mode, date_format: v.date_format, date_pos: v.date_pos, date_sep: v.date_sep } : {}),
    ...(on.has("num") ? { number: true, number_pos: v.number_pos, number_start: v.number_start, number_step: v.number_step, number_digits: v.number_digits, number_sep: v.number_sep } : {}),
    ...(on.has("add") ? { prefix: v.prefix, suffix: v.suffix } : {}),
    ...(on.has("ext") ? { ext_mode: v.ext_mode, ...(v.ext_mode === "set" ? { ext_value: v.ext_value } : {}) } : {}),
  };
}

/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로. */
const kept: { items: RenameItem[]; on: Set<Group>; v: Values; order: RenameOrder; pending: string[] } = { items: [], on: new Set(), v: DEFAULTS, order: "added", pending: [] };
/** 다른 화면에서 이 파일들을 이름 바꾸기로 보낸다 (그다음 이 화면을 연다). */
export function sendToRename(paths: string[]) {
  kept.pending.push(...paths);
}

type Show = "" | "ok" | "problem";
interface Done {
  batch: string;
  ok: number;
  before: RenameItem[];
  failed: { path: string; why: string }[];
  failedCount: number;
}

interface Props {
  api: Api;
  /** 돌아갈 곳 이름 (방주 · 파일 찾기) */
  backTo: string;
  onBack: () => void;
  onOpenWindow: () => void;
  onHistory: () => void;
  onToast: (msg: string) => void;
}

export function RenameView({ api, backTo, onBack, onOpenWindow, onHistory, onToast }: Props) {
  const [items, setItems] = useState(kept.items);
  const [on, setOn] = useState(kept.on);
  const [v, setV] = useState(kept.v);
  const [order, setOrder] = useState(kept.order);
  const [view, setView] = useState<{ paths: string[]; r: RenamePreview; args: Record<string, unknown> } | null>(null);
  const [stale, setStale] = useState(false); // 고친 뒤 새 이름을 아직 못 받았다 (그동안은 [이름 바꾸기]를 못 누르게)
  const [wait, setWait] = useState(""); // 오래 걸릴 때 보여 줄 글
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [show, setShow] = useState<Show>("");
  const [more, setMore] = useState(PAGE);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const [ask, setAsk] = useState(false);
  const [busy, setBusy] = useState<{ done: number; total: number; text: string } | null>(null);
  const [done, setDone] = useState<Done | null>(null);
  const run = useBangjuJob(api);
  const alive = useRef(true);
  const itemsRef = useRef(items);
  itemsRef.current = items;
  const wide = Math.max(0, window.innerWidth - 940);
  const { widths, startResize } = useColumnWidths(window.innerWidth < 760 ? [170, 170, 84, 160] : [190 + wide * 0.35, 190 + wide * 0.35, 86, 170 + wide * 0.3]);
  const options = useMemo(() => optionsOf(on, v), [on, v]);

  useEffect(() => {
    Object.assign(kept, { items, on, v, order });
  }, [items, on, v, order]);
  const patch = (p: Partial<Values>) => setV((s) => ({ ...s, ...p }));
  const flip = (g: Group, yes: boolean) =>
    setOn((s) => {
      const n = new Set(s);
      if (yes) n.add(g);
      else n.delete(g);
      return n;
    });

  // ---------- 목록에 넣기 ----------
  const add = useCallback(
    async (paths: string[]) => {
      if (!paths.length) return;
      try {
        if (paths.length > MAX) onToast(`한 번에 ${num(MAX)}개까지 할 수 있어요. 앞의 것만 넣을게요.`);
        const r = await api.bangjuCall<{ rows: RenameItem[]; missing: number }>("rename.collect", { paths: paths.slice(0, MAX) });
        if (!alive.current) return;
        const have = new Set(itemsRef.current.map((x) => low(x.path)));
        const fresh = r.rows.filter((x) => !have.has(low(x.path)));
        const room = MAX - itemsRef.current.length;
        setItems([...itemsRef.current, ...fresh.slice(0, room)]);
        setDone(null);
        if (fresh.length > room) onToast(`한 번에 ${num(MAX)}개까지 할 수 있어서 ${num(fresh.length - room)}개는 넣지 못했어요.`);
        else if (!fresh.length && r.rows.length) onToast("이미 목록에 있어요.");
        else if (r.missing) onToast(`${num(r.missing)}개는 찾을 수 없어서 뺐어요.`);
      } catch (e) {
        if (alive.current) setError(errorText(e));
      }
    },
    [api, onToast],
  );
  const addRef = useRef(add);
  addRef.current = add;
  useEffect(() => {
    alive.current = true;
    const sent = kept.pending.splice(0);
    if (sent.length) void addRef.current(sent);
    const off = takeDrops({
      title: "여기에 놓으면 이름 바꾸기 목록에 들어가요",
      hint: "폴더를 놓으면 폴더 이름을 바꿀지, 안의 파일 이름을 바꿀지 고를 수 있어요",
      onDrop: (paths) => void addRef.current(paths),
    });
    return () => {
      alive.current = false;
      off();
    };
  }, []);
  const pickFolder = async () => {
    const p = await api.pickFolder();
    if (p) void add([p]);
  };

  /** 목록의 폴더 줄을 그 안의 파일로 바꾼다 (같은 자리에). */
  const openFolders = async (inside: "files" | "deep", only?: Set<string>) => {
    const folders = items.filter((x) => x.dir && (!only || only.has(x.path)));
    if (!folders.length) return;
    setWait("폴더 안의 파일을 모으는 중…");
    try {
      const r = await api.bangjuCall<{ rows: RenameItem[]; cut: boolean }>("rename.collect", { paths: folders.map((x) => x.path), inside });
      if (!alive.current) return;
      const gone = new Set(folders.map((x) => x.path));
      const now = itemsRef.current;
      const at = now.findIndex((x) => gone.has(x.path));
      const rest = now.filter((x) => !gone.has(x.path));
      const have = new Set(rest.map((x) => low(x.path)));
      const fresh = r.rows.filter((x) => !have.has(low(x.path)));
      const room = MAX - rest.length;
      setItems([...rest.slice(0, at), ...fresh.slice(0, room), ...rest.slice(at)]);
      if (r.cut || fresh.length > room) onToast(`파일이 많아서 앞의 ${num(MAX)}개까지만 넣었어요.`);
      else if (!r.rows.length) onToast("그 폴더 안에는 파일이 없어요.");
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) setWait("");
    }
  };

  // ---------- 새 이름 미리 보기 ----------
  const turn = useRef(0);
  const going = useRef(false);
  const want = useRef<Record<string, unknown> | null>(null);
  /** 한 번에 하나만 묻는다. 묻는 사이에 또 고치면 끝난 뒤 마지막 것만 다시 묻는다. */
  const preview = useCallback(async () => {
    if (going.current) return;
    going.current = true;
    try {
      while (want.current && alive.current) {
        const args = want.current;
        const t = turn.current;
        try {
          const r = await api.bangjuCall<RenamePreview | { reading: [number, number] }>("rename.preview", args);
          if (!alive.current) return;
          if (t !== turn.current) continue; // 그 사이 고쳤다
          if ("reading" in r) {
            setWait(`사진 날짜를 읽는 중… ${num(r.reading[0])} / ${num(r.reading[1])}`);
            continue;
          }
          want.current = null;
          setView({ paths: args.paths as string[], r, args });
          setError(null);
          setWait("");
          setStale(false);
        } catch (e) {
          if (t !== turn.current) continue;
          want.current = null;
          if (alive.current) {
            setError(errorText(e));
            setWait("");
            setView(null); // 옛 새 이름을 보고 누르지 않게
            setStale(false);
          }
        }
      }
    } finally {
      going.current = false;
    }
  }, [api]);
  const refresh = useCallback(() => {
    turn.current++;
    const paths = itemsRef.current.map((x) => x.path);
    if (!paths.length) {
      setView(null);
      setWait("");
      setStale(false);
      return;
    }
    want.current = { paths, order, options };
    void preview();
  }, [options, order, preview]);
  useEffect(() => {
    turn.current++; // 앞에 물은 것은 이제 옛것
    want.current = null;
    setStale(true);
    const id = window.setTimeout(refresh, view ? 180 : 0);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [items, refresh]);
  // 금방 끝나는 것은 알리지 않는다 (글자를 칠 때마다 깜박이지 않게)
  useEffect(() => {
    if (!stale) return;
    const id = window.setTimeout(() => setWait((w) => w || "새 이름을 만드는 중…"), 400);
    return () => window.clearTimeout(id);
  }, [stale]);

  // ---------- 줄 ----------
  const rows = useMemo(() => {
    if (!view) return [];
    return view.r.rows.map(([i, name, status, note, dir, warn]) => ({ path: view.paths[i], name, status, note, dir, warn }));
  }, [view]);
  const shown = useMemo(() => (show ? rows.filter((r) => (show === "ok" ? r.status === "ok" : r.status === "conflict" || r.status === "bad")) : rows), [rows, show]);
  const counts = view?.r.counts ?? { ok: 0, same: 0, conflict: 0, bad: 0 };
  const problems = counts.conflict + counts.bad;
  const folders = items.filter((x) => x.dir).length;
  const badRegex = on.has("replace") && v.regex ? rows.find((r) => r.status === "bad" && r.note.startsWith("정규식"))?.note : undefined;
  useEffect(() => {
    if (show === "problem" && !problems) setShow("");
  }, [show, problems]);
  useEffect(() => {
    if (!picked.size) return;
    const there = new Set(items.map((x) => x.path));
    if ([...picked].some((p) => !there.has(p))) setPicked(new Set([...picked].filter((p) => there.has(p))));
  }, [items, picked]);

  const pick = useDragPick({ isOn: (k) => picked.has(k), set: (keys, yes) => setPicked((s) => setMany(s, keys, yes)), disabled: !!busy });
  const page = shown.slice(0, more);
  const allOn = page.length > 0 && page.every((r) => picked.has(r.path));
  const drop = useCallback((paths: Set<string>) => {
    setItems(itemsRef.current.filter((x) => !paths.has(x.path)));
    setPicked(new Set());
  }, []);

  // ---------- 키 ----------
  const layer = !!menu || ask || !!busy;
  const pickedRef = useRef(picked);
  pickedRef.current = picked;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (layer || e.isComposing || document.querySelector(".modal-backdrop") || document.body.classList.contains("picking")) return;
      const t = e.target as HTMLElement | null;
      const typing = !!t?.closest?.("select, textarea, input:not([type=checkbox])");
      if (e.ctrlKey || e.altKey || e.shiftKey || e.metaKey) return;
      const eat = () => {
        e.preventDefault();
        e.stopImmediatePropagation();
      };
      if (e.key === "Escape") {
        if (typing && t !== document.body && t?.closest(".rn")) {
          eat();
          t.blur();
        } else if (pickedRef.current.size) {
          eat();
          setPicked(new Set());
        }
      } else if (e.key === DELETE_KEY && !typing) {
        const one = t?.closest<HTMLElement>("[data-pick]")?.dataset.pick;
        const paths = pickedRef.current.size ? pickedRef.current : one ? new Set([one]) : null;
        if (!paths) return;
        eat();
        drop(paths); // 목록에서만 뺀다 (파일은 그대로) — 방주 창과 같이 묻지 않는다
      }
    };
    const mouse = (e: MouseEvent) => {
      if (e.button !== 3 || layer) return;
      e.preventDefault();
      onBack();
    };
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("mouseup", mouse);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("mouseup", mouse);
    };
  }, [layer, drop, onBack]);

  // ---------- 바꾸기 · 되돌리기 ----------
  const apply = async () => {
    if (!view) return;
    setAsk(false);
    const before = items;
    setBusy({ done: 0, total: 0, text: "이름을 바꾸는 중…" });
    try {
      const ev = await run("rename.apply", { ...view.args, digest: view.r.digest, confirmed: true }, (p) => setBusy({ done: p.done, total: p.total, text: p.text || "이름을 바꾸는 중…" }));
      if (ev.event === "job.failed") {
        onToast(ev.error?.message ?? "이름을 바꾸지 못했어요.");
        if (ev.error?.reason === "stale") refresh();
        return;
      }
      const r = ev.result as RenameResult;
      // 목록을 새 이름으로 바꿔 두고(이어서 다른 방법을 써 볼 수 있게) 방법은 끈다 — 켜 두면 바뀐 이름에 한 번 더 걸린다
      const now = new Map(view.paths.map((p, i) => [p, r.paths[i]]));
      setItems(before.map((x) => ({ ...x, path: now.get(x.path) ?? x.path })));
      setOn(new Set());
      setPicked(new Set());
      setShow("");
      setDone({ batch: r.batch, ok: r.ok, before, failed: r.failed, failedCount: r.failed_count });
    } catch (e) {
      onToast(errorText(e));
    } finally {
      setBusy(null);
    }
  };
  const undo = async () => {
    if (!done?.batch) return;
    setBusy({ done: 0, total: 0, text: "원래 이름으로 되돌리는 중…" });
    try {
      const ev = await run("history.restore", { batches: [done.batch], confirmed: true }, (p) => setBusy({ done: p.done, total: p.total, text: "원래 이름으로 되돌리는 중…" }));
      if (ev.event === "job.failed") return onToast(ev.error?.message ?? "되돌리지 못했어요.");
      const r = ev.result as { ok: number; failed_count: number };
      setItems(done.before);
      setDone(null);
      onToast(r.failed_count ? `${num(r.ok)}개를 되돌렸고, ${num(r.failed_count)}개는 못 되돌렸어요. [기록]에서 확인해 주세요.` : `${num(r.ok)}개를 원래 이름으로 되돌렸어요.`);
    } catch (e) {
      onToast(errorText(e));
    } finally {
      setBusy(null);
    }
  };

  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, r: (typeof rows)[number]) => {
    e.preventDefault();
    const many = picked.has(r.path) ? picked : new Set([r.path]);
    const n = many.size > 1 ? `선택한 ${num(many.size)}개 ` : "";
    const dirs = new Set([...many].filter((p) => items.some((x) => x.path === p && x.dir)));
    const list: MenuItem[] = [{ label: "폴더에서 보기", onClick: () => void api.revealPath(r.path).catch((x) => onToast(errorText(x))) }];
    if (dirs.size) list.push({ label: "폴더 대신 안의 파일 넣기", onClick: () => void openFolders("files", dirs) }, { label: "하위 폴더까지 안의 파일 넣기", onClick: () => void openFolders("deep", dirs) });
    list.push({ label: `${n}목록에서 빼기`, deleteKey: true, separatorBefore: true, onClick: () => drop(many) });
    setMenu({ x: e.clientX, y: e.clientY, title: baseOf(r.path), items: list });
  };

  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const text = (k: "find" | "replace" | "prefix" | "suffix" | "ext_value" | "date_sep" | "number_sep", placeholder = "", short = false) => (
    <input className={"text-input compact" + (short ? " short" : "")} value={v[k]} placeholder={placeholder} spellCheck={false} onChange={(e) => patch({ [k]: e.target.value })} />
  );
  const count = (k: "cut_front" | "cut_back" | "number_start" | "number_step" | "number_digits", lo: number, hi: number) => (
    <input
      type="number"
      className="text-input compact short"
      min={lo}
      max={hi}
      value={v[k]}
      onChange={(e) => patch({ [k]: Math.max(lo, Math.min(hi, Math.trunc(Number(e.target.value) || 0))) })}
    />
  );
  const box = (k: "match_case" | "regex" | "strip_brackets" | "tidy_spaces", label: string, title?: string) => (
    <label className="check" title={title}>
      <input type="checkbox" checked={v[k]} onChange={(e) => patch({ [k]: e.target.checked })} />
      {label}
    </label>
  );
  const choose = <T extends string>(value: T, list: [T, string][], set: (x: T) => void, label: string) => (
    <select value={value} aria-label={label} onChange={(e) => set(e.target.value as T)}>
      {list.map(([k, name]) => (
        <option key={k} value={k}>
          {name}
        </option>
      ))}
    </select>
  );
  const row = (label: string, el: React.ReactNode, unit = "") => (
    <label className="rn-row">
      <span>{label}</span>
      {el}
      {unit && <em>{unit}</em>}
    </label>
  );

  const body: Record<Group, React.ReactNode> = {
    replace: (
      <>
        {row("찾기", text("find", "찾을 글자"))}
        {row("바꾸기", text("replace", "바꿀 글자 (비우면 지워요)"))}
        <div className="rn-checks">
          {box("match_case", "대소문자 구별")}
          {box("regex", "정규식", "예: 찾기 (\\d+)화 → 바꾸기 EP\\1")}
        </div>
        {badRegex && <p className="error-text">{badRegex}</p>}
      </>
    ),
    cut: (
      <>
        {row("앞에서", count("cut_front", 0, 200), "글자")}
        {row("뒤에서", count("cut_back", 0, 200), "글자")}
        {box("strip_brackets", "괄호 안 글자 지우기 ( ) [ ] { } 【 】")}
        {box("tidy_spaces", "공백 정리 (겹친 공백, 앞뒤 공백·밑줄)")}
      </>
    ),
    num: (
      <>
        {row("위치", choose(v.number_pos, POS, (x) => patch({ number_pos: x }), "번호 위치"))}
        {row("시작", count("number_start", 0, 999_999))}
        {row("간격", count("number_step", 1, 1000))}
        {row("자릿수", count("number_digits", 1, 8), "자리")}
        {row("사이 글자", text("number_sep", "", true))}
        {row("번호 순서", choose(order, ORDERS, setOrder, "번호 순서"))}
      </>
    ),
    date: (
      <>
        {row(
          "날짜",
          choose(
            v.date_mode,
            [
              ["modified", "수정한 날짜"],
              ["taken", "찍은 날짜 (사진)"],
            ],
            (x) => patch({ date_mode: x }),
            "어떤 날짜",
          ),
        )}
        {row("모양", choose(v.date_format, DATES, (x) => patch({ date_format: x }), "날짜 모양"))}
        {row("위치", choose(v.date_pos, POS, (x) => patch({ date_pos: x }), "날짜 위치"))}
        {row("사이 글자", text("date_sep", "", true))}
        {v.date_mode === "taken" && <p className="muted">찍은 날짜가 없는 파일은 수정한 날짜를 써요.</p>}
      </>
    ),
    add: (
      <>
        {row("앞에", text("prefix"))}
        {row("뒤에", text("suffix"))}
        <p className="muted">{"{폴더}"}라고 쓰면 들어 있는 폴더 이름이 들어가요.</p>
      </>
    ),
    case: row(
      "바꾸기",
      choose(
        v.case,
        [
          ["lower", "모두 소문자"],
          ["upper", "모두 대문자"],
          ["title", "단어 첫 글자만 대문자"],
        ],
        (x) => patch({ case: x }),
        "대소문자",
      ),
    ),
    ext: (
      <>
        {row(
          "어떻게",
          choose(
            v.ext_mode,
            [
              ["lower", "소문자로 (.JPG → .jpg)"],
              ["upper", "대문자로"],
              ["set", "다른 확장자로"],
              ["remove", "없애기"],
            ],
            (x) => patch({ ext_mode: x }),
            "확장자",
          ),
        )}
        {v.ext_mode === "set" && row("새 확장자", text("ext_value", "예: jpg", true))}
        <p className="muted">확장자만 바뀌고 파일 내용은 그대로예요. 형식을 바꾸려면 [파일 변환]을 쓰세요.</p>
      </>
    ),
  };

  return (
    <div className="bangju us rn">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack}>
          ← {backTo}
        </button>
        <div className="section-title bj-hist-title">이름 바꾸기</div>
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창의 [이름 바꾸기]를 열어요 (지금 목록은 넘어가지 않아요)">
          방주 창에서 열기
        </button>
      </div>

      <div className="rn-body">
        <div className="rn-opts" aria-label="바꾸는 방법">
          {GROUPS.map(([g, title]) => (
            <section key={g} className={"rn-group" + (on.has(g) ? " on" : "")}>
              <label className="check rn-head">
                <input type="checkbox" checked={on.has(g)} onChange={(e) => flip(g, e.target.checked)} />
                <b>{title}</b>
              </label>
              {on.has(g) && <div className="rn-fields">{body[g]}</div>}
            </section>
          ))}
          {on.size > 0 && (
            <button className="btn small ghost" onClick={() => setOn(new Set())}>
              모두 끄기
            </button>
          )}
        </div>

        <div className="rn-main">
          <div className="rn-tools">
            <button className="btn small" onClick={() => void api.pickFiles("이름을 바꿀 파일 선택 (여러 개 가능)").then(add)}>
              파일 추가…
            </button>
            <button className="btn small" onClick={() => void pickFolder()}>
              폴더 추가…
            </button>
            {items.length > 0 && (
              <>
                <span className="rn-gap" />
                {problems > 0 && (
                  <span className="us-seg" role="radiogroup" aria-label="보기">
                    {(
                      [
                        ["", "모두"],
                        ["ok", "바뀔 것"],
                        ["problem", `문제 ${num(problems)}`],
                      ] as [Show, string][]
                    ).map(([k, label]) => (
                      <button key={k} role="radio" aria-checked={show === k} className={show === k ? "on" : ""} onClick={() => setShow(k)}>
                        {label}
                      </button>
                    ))}
                  </span>
                )}
                <button
                  className="btn small ghost"
                  onClick={() => {
                    setItems([]);
                    setPicked(new Set());
                    setDone(null);
                  }}
                >
                  목록 비우기
                </button>
              </>
            )}
          </div>

          {done && (
            <div className={"rn-done" + (done.failedCount ? " warn" : "")} role="status">
              <span>
                <b>{num(done.ok)}개 이름을 바꿨어요.</b>
                {done.failedCount > 0 && ` 못 바꾼 것 ${num(done.failedCount)}개`}
              </span>
              {done.batch && (
                <button className="btn small" disabled={!!busy} onClick={() => void undo()}>
                  되돌리기
                </button>
              )}
              <button className="link-btn inline" onClick={onHistory}>
                기록 보기
              </button>
              {done.failedCount > 0 && (
                <ul>
                  {done.failed.slice(0, 8).map((f) => (
                    <li key={f.path} title={f.path}>
                      {baseOf(f.path)} — {f.why}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {folders > 0 && (
            <div className="rn-folders">
              <span>
                폴더 {num(folders)}개는 <b>폴더 이름</b>이 바뀌어요.
              </span>
              <button className="btn small" onClick={() => void openFolders("files")}>
                안의 파일 이름을 바꾸기
              </button>
              <button className="btn small ghost" onClick={() => void openFolders("deep")}>
                하위 폴더까지
              </button>
            </div>
          )}
          {error && <p className="error-text">{error}</p>}

          {!items.length ? (
            <div className="empty rn-empty">
              이름을 바꿀 파일을 여기로 끌어다 놓으세요.
              <br />
              <span className="muted">[파일 추가…]나 [폴더 추가…]로 넣어도 되고, 파일 찾기에서 골라 보낼 수도 있어요.</span>
            </div>
          ) : (
            <>
              <div className={"candidate-list us-list" + (wait && view ? " wait" : "")} role="table" aria-label="이름을 바꿀 목록" {...pick}>
                <div className="table-inner">
                  <div className="candidate head" role="row" style={grid}>
                    <input type="checkbox" checked={allOn} title="보이는 줄 모두 선택 / 모두 해제" onChange={() => setPicked(allOn ? new Set() : new Set(page.map((r) => r.path)))} />
                    <PlainHead label="지금 이름" index={0} onResizeStart={startResize} />
                    <PlainHead label="새 이름" index={1} onResizeStart={startResize} />
                    <PlainHead label="상태" index={2} onResizeStart={startResize} />
                    <PlainHead label="폴더" index={3} onResizeStart={startResize} />
                  </div>
                  {page.map((r) => (
                    <div
                      key={r.path}
                      role="row"
                      data-pick={r.path}
                      tabIndex={0}
                      aria-selected={picked.has(r.path)}
                      style={grid}
                      className={"candidate rn-line st-" + r.status + (picked.has(r.path) ? " picked" : "")}
                      title={[r.path, r.status === "same" ? "" : `→ ${r.name}`, r.note, r.warn && `⚠ ${r.warn} — 이름을 바꾸면 안 켜질 수 있어요`].filter(Boolean).join("\n")}
                      onContextMenu={(e) => rowMenu(e, r)}
                    >
                      <input type="checkbox" tabIndex={-1} aria-label={`${baseOf(r.path)} 선택`} checked={picked.has(r.path)} onChange={(e) => setPicked((s) => setMany(s, [r.path], e.target.checked))} />
                      <span className="us-name">
                        {r.dir && <FolderIcon className="us-folder" width={15} height={15} />}
                        <span>{baseOf(r.path)}</span>
                      </span>
                      <span className="rn-new">{r.status === "same" ? <span className="muted">—</span> : (r.status === "bad" && r.note) || r.name}</span>
                      <span className="rn-st">
                        {STATUS[r.status]}
                        {r.warn && " ⚠"}
                      </span>
                      <span className="candidate-path">
                        <MiddleEllipsis text={dirOf(r.path)} />
                      </span>
                    </div>
                  ))}
                </div>
                {!view && <div className="empty slim">{wait || (error ? "새 이름을 만들지 못했어요." : "")}</div>}
              </div>
              {shown.length > more && (
                <div className="fv-more">
                  <button className="btn small" onClick={() => setMore((n) => n + PAGE)}>
                    {num(Math.min(PAGE, shown.length - more))}개 더 보기
                  </button>
                  <span className="muted">
                    {num(shown.length)}개 중 {num(more)}개를 보고 있어요
                  </span>
                </div>
              )}
              {picked.size > 0 && (
                <div className="rn-picked muted">
                  <b>{num(picked.size)}개</b> 선택
                  <button className="link-btn inline" onClick={() => drop(picked)}>
                    목록에서 빼기
                  </button>
                  <button className="link-btn inline" onClick={() => setPicked(new Set())}>
                    선택 해제
                  </button>
                </div>
              )}
              <div className="us-pickbar rn-go">
                <span role="status">
                  {wait && view ? (
                    <span className="muted">{wait}</span>
                  ) : (
                    <>
                      {num(items.length)}개 중 <b>{num(counts.ok)}개</b>가 바뀌어요
                      {counts.conflict > 0 && <span className="muted"> · 이름이 겹치는 {num(counts.conflict)}개는 그대로 둬요</span>}
                      {counts.bad > 0 && <span className="muted"> · 바꿀 수 없는 것 {num(counts.bad)}개</span>}
                      {!on.size && <span className="muted"> · 왼쪽에서 방법을 켜세요</span>}
                    </>
                  )}
                </span>
                <button className="btn primary" disabled={!counts.ok || stale || !!busy} onClick={() => setAsk(true)}>
                  이름 바꾸기
                </button>
              </div>
            </>
          )}
        </div>
      </div>

      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && view && (
        <Modal label="이름 바꾸기" className="small" onClose={() => setAsk(false)}>
          <h3>이름 바꾸기</h3>
          <p>
            <b>{num(counts.ok)}개</b>의 이름을 바꿀까요?
          </p>
          {view.r.warned > 0 && <p className="game-why">⚠ 프로그램이나 게임의 것 {num(view.r.warned)}개가 들어 있어요. 이름을 바꾸면 안 켜질 수 있어요.</p>}
          {problems > 0 && <p className="muted">겹치거나 바꿀 수 없는 {num(problems)}개는 그대로 둬요.</p>}
          <p className="muted">끝난 뒤 [되돌리기]나 [기록]에서 원래 이름으로 돌릴 수 있어요.</p>
          <div className="modal-actions">
            <button className="btn ghost" onClick={() => setAsk(false)}>
              취소
            </button>
            <button className="btn primary" autoFocus onClick={() => void apply()}>
              이름 바꾸기
            </button>
          </div>
        </Modal>
      )}
      {busy && (
        <div className="modal-backdrop">
          <div className="modal small" role="alertdialog" aria-label="하는 중">
            <p>{busy.text}</p>
            <div className="bj-progress">
              <div className={"bj-progress-bar" + (busy.total ? "" : " busy")} style={busy.total ? { width: `${Math.min(100, (busy.done / busy.total) * 100)}%` } : undefined} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
