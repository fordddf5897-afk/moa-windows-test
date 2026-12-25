// 0.11.0: 모아 in 의 방주 [파일 찾기] (방주 1.12.0 의 search.* 주문).
// 이름을 치면 바로 찾는다 (Everything 색인). 폴더를 누르면 그 안을 보고, 거기서 치면 그 안에서만 찾는다.
// 뒤로·앞으로(마우스 옆 버튼 · Alt+←→)는 찾던 말과 보던 폴더 차례대로, 위로는 Backspace.
// 고른 것은 보관함으로(HoldDialog — 방주가 옮겨도 되는지 본다), 이름 바꾸기는 모아 안의 화면(RenameView, 0.12.0)으로, 파일 변환·압축 안 보기는 방주 창으로 넘긴다.
// Everything이 없으면 폴더를 골라 직접 훑는다 (느려서 [직접 검색]을 눌러야 시작한다).

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { DELETE_KEY } from "../lib/deleteKey";
import { setMany, useDragPick } from "../lib/dragPick";
import { crumbsOf, FIND_KINDS, FIND_PAGE, findFiles, isArchive, parentOf, plainRequest, samePath, withoutMoved } from "../lib/find";
import type { FindKind, FindRequest, FindResult, FindRow, FindSort, FindStatus } from "../lib/types";
import { folderOf } from "../lib/media";
import { isViewable } from "../lib/viewable";
import { fmtSize, fmtWhen } from "./BangjuHistory";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { useBangjuJob } from "./GameTools";
import { HoldDialog } from "./HoldDialog";
import { ChevronIcon, CloseIcon, FolderIcon, SearchIcon } from "./Icons";
import { compare, HeaderCell, MiddleEllipsis, nextSort, useColumnWidths } from "./Table";

const num = (n: number) => n.toLocaleString();
const STOPS_MAX = 100;
const WAIT_MS = 250;

/** 보던 자리: 찾던 말 + 종류 + 찾을 곳. 뒤로·앞으로 가기에 쓴다. */
type Stop = Pick<FindRequest, "text" | "kind" | "folder">;
const HOME: Stop = { text: "", kind: "", folder: "" };
/** 켜 있는 동안 기억하는 것 — 방주 탭을 나갔다 와도 그대로. */
const kept: { stops: Stop[]; at: number; how: Pick<FindRequest, "case" | "path" | "regex" | "sort" | "desc">; deep: boolean | null } = {
  stops: [HOME],
  at: 0,
  how: { case: false, path: false, regex: false, sort: "name", desc: false },
  deep: null, // null = 아직 안 정함: 방주 창 [파일 찾기]에서 쓰던 대로
};
/** 검색 칸의 [모두 보기]: 그 말로 찾은 화면부터 연다. */
export function presetFind(text: string) {
  kept.stops = [...kept.stops.slice(0, kept.at + 1), { ...HOME, text }].slice(-STOPS_MAX);
  kept.at = kept.stops.length - 1;
}

const EXAMPLES: { label: string; text: string; kind: FindKind; sort: FindSort; hint: string }[] = [
  { label: "1GB 넘는 파일", text: "size:>1gb", kind: "", sort: "size", hint: "size:>1gb — 크기로 찾기" },
  { label: "오늘 바뀐 파일", text: "dm:today", kind: "file", sort: "mtime", hint: "dm:today — 바뀐 날로 찾기" },
  { label: "이번 주에 생긴 압축파일", text: "dc:thisweek", kind: "zip", sort: "mtime", hint: "dc:thisweek — 생긴 날로 찾기" },
];

interface Props {
  api: Api;
  onBack: () => void;
  onToast: (msg: string) => void;
  /** 0.12.0: 고른 것을 모아 안의 [이름 바꾸기]로 */
  onRename: (paths: string[]) => void;
  /** 0.13.0: 고른 것을 모아 안의 [파일 변환]으로 */
  onConvert: (paths: string[]) => void;
  /** 0.19.0: 이 폴더에서 중복 찾기 */
  onDup: (folder: string) => void;
  /** 0.20.0: 이 폴더의 사진 고르기 */
  onPick: (folder: string) => void;
  /** 0.21.0: 이 폴더의 하위 폴더 풀기 */
  onUnwrap: (folder: string) => void;
}

export function FindView({ api, onBack, onToast, onRename, onConvert, onDup, onPick, onUnwrap }: Props) {
  const [stop, setStop] = useState<Stop>(kept.stops[kept.at]);
  const [can, setCan] = useState({ back: kept.at > 0, fwd: kept.at < kept.stops.length - 1 });
  const [how, setHow] = useState(kept.how);
  const [deep, setDeep] = useState(kept.deep ?? true);
  const [status, setStatus] = useState<FindStatus | null>(null);
  const [res, setRes] = useState<FindResult | null>(null);
  const [rows, setRows] = useState<FindRow[]>([]);
  const [note, setNote] = useState<string | null>("방주에서 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [walk, setWalk] = useState<{ job: string; text: string; stopping?: boolean } | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const [hold, setHold] = useState<string[] | null>(null);
  // 이름 · 폴더 · 크기 · 수정한 날짜
  const { widths, startResize } = useColumnWidths(
    window.innerWidth < 700 ? [190, 180, 76, 96] : [Math.max(240, (window.innerWidth - 330) * 0.45), Math.max(220, (window.innerWidth - 330) * 0.55), 84, 116],
  );
  const run = useBangjuJob(api);
  const box = useRef<HTMLInputElement>(null);
  const top = useRef<HTMLDivElement>(null);
  const alive = useRef(true);
  const turn = useRef(0); // 늦게 온 답은 버린다
  const stopRef = useRef(stop);
  stopRef.current = stop;
  const walkRef = useRef(walk);
  walkRef.current = walk;
  const entered = useRef(0); // 폴더에 들어간 때 — 두 번 눌러도 한 번만 들어가게

  const req = useMemo<FindRequest>(() => ({ ...plainRequest(stop.text.trim()), kind: stop.kind, folder: stop.folder, deep, ...how }), [stop, deep, how]);
  const listing = !!req.folder && !req.text; // 폴더 안 보기
  const nothing = !req.folder && !req.text;

  // ---------- 보던 차례 ----------
  /** 찾는 말·종류를 고친 것은 지금 자리를 고쳐 적고, 폴더를 옮기면 새 자리로 적는다. */
  const edit = useCallback((p: Partial<Stop>) => {
    setStop((s) => {
      const n = { ...s, ...p };
      kept.stops[kept.at] = n;
      return n;
    });
  }, []);
  const go = useCallback((n: Stop) => {
    const now = kept.stops[kept.at];
    if (now.folder === n.folder && now.text === n.text && now.kind === n.kind) return;
    kept.stops = [...kept.stops.slice(0, kept.at + 1), n].slice(-STOPS_MAX);
    kept.at = kept.stops.length - 1;
    setCan({ back: kept.at > 0, fwd: false });
    setStop(n);
  }, []);
  const move = useCallback((d: 1 | -1) => {
    const at = kept.at + d;
    if (at < 0 || at >= kept.stops.length) return;
    kept.at = at;
    setCan({ back: at > 0, fwd: at < kept.stops.length - 1 });
    setStop(kept.stops[at]);
  }, []);
  /** 폴더 안으로. 치던 말은 비운다 (그 폴더에 든 것부터 보이게) — 뒤로 가면 찾던 그대로 돌아온다. */
  const enter = useCallback((folder: string) => go({ ...HOME, folder }), [go]);
  const up = useCallback(() => {
    const f = stopRef.current.folder;
    if (!f) return false;
    enter(parentOf(f));
    return true;
  }, [enter]);

  // ---------- 찾기 ----------
  const cancelWalk = useCallback(() => {
    const w = walkRef.current;
    if (!w) return;
    setWalk({ ...w, stopping: true });
    if (w.job) void api.bangjuCall("job.cancel", { job: w.job }).catch(() => {});
  }, [api]);

  const search = useCallback(
    async (r: FindRequest, more = false, have = 0) => {
      const t = ++turn.current;
      if (walkRef.current) cancelWalk();
      if (!r.text && !r.folder) {
        setRes(null);
        setRows([]);
        setError(null);
        setNote(null);
        setLoading(false);
        return;
      }
      setLoading(true);
      try {
        const a = await findFiles(api, r, more ? have : 0, FIND_PAGE, () => t === turn.current && setNote("Everything을 켜는 중이에요. 켜지면 바로 찾아요… (방주가 켠 것은 방주가 꺼질 때 같이 꺼져요)"));
        if (!alive.current || t !== turn.current) return;
        setRes(a);
        setRows((s) => (more ? [...s, ...a.rows.filter((x) => !s.some((y) => y.path === x.path))] : a.rows));
        setError(null);
      } catch (e) {
        if (!alive.current || t !== turn.current) return;
        setError(errorText(e));
        if (!more) {
          setRes(null);
          setRows([]);
        }
      } finally {
        if (alive.current && t === turn.current) {
          setLoading(false);
          setNote(null);
        }
      }
    },
    [api, cancelWalk],
  );

  // 치는 동안은 잠깐 모았다가, 폴더를 옮기거나 버튼을 누른 것은 바로
  const last = useRef({ text: "", first: true });
  useEffect(() => {
    const typed = last.current.text !== req.text && !last.current.first;
    last.current = { text: req.text, first: false };
    turn.current++; // 앞에 물은 것의 답은 이제 필요 없다
    const id = window.setTimeout(() => void search(req), typed ? WAIT_MS : 0);
    return () => window.clearTimeout(id);
  }, [req, search]);

  useEffect(() => {
    kept.how = how;
  }, [how]);

  // 화면을 열 때: 방주 창에서 쓰던 '하위 폴더까지'와 Everything 상태
  useEffect(() => {
    alive.current = true;
    box.current?.focus();
    api
      .bangjuCall<FindStatus>("search.status")
      .then((s) => {
        if (!alive.current) return;
        setStatus(s);
        if (kept.deep === null) {
          kept.deep = s.deep;
          setDeep(s.deep);
        }
        setNote((n) => (stopRef.current.text || stopRef.current.folder ? n : null));
      })
      .catch((e) => {
        if (!alive.current) return;
        setNote(null);
        setError(errorText(e));
      });
    return () => {
      alive.current = false;
      const w = walkRef.current;
      if (w?.job) void api.bangjuCall("job.cancel", { job: w.job }).catch(() => {});
    };
  }, [api]);

  const startEverything = async () => {
    setNote("Everything을 켜는 중이에요…");
    try {
      setStatus(await api.bangjuCall<FindStatus>("search.start"));
      void search(req);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setNote(null);
    }
  };

  /** Everything 없이: 이 폴더를 직접 훑는다. */
  const walkHere = async () => {
    const t = ++turn.current;
    const before = res; // 멈추거나 실패하면 다시 [직접 검색]을 누를 수 있게
    setError(null);
    setRows([]);
    setRes(null);
    setWalk({ job: "", text: "검색하는 중…" });
    try {
      const ev = await run(
        "search.walk",
        { folder: req.folder, text: req.text, kind: req.kind, deep: req.deep },
        (p) => t === turn.current && setWalk((w) => (w ? { ...w, text: p.text || w.text } : w)),
        (job) => setWalk((w) => (w ? { ...w, job } : w)),
      );
      if (!alive.current || t !== turn.current) return;
      if (ev.event === "job.failed") {
        setRes(before);
        return setError(ev.error?.code === "cancelled" ? "검색을 중지했어요." : (ev.error?.message ?? "찾지 못했어요."));
      }
      const r = ev.result as FindResult;
      setRes(r);
      setRows(r.rows);
    } catch (e) {
      if (alive.current && t === turn.current) {
        setRes(before);
        setError(errorText(e));
      }
    } finally {
      if (alive.current) setWalk(null);
    }
  };

  const pickFolder = async () => {
    const p = await api.pickFolder();
    if (p) go({ ...stopRef.current, folder: p });
  };

  // 훑은 결과는 1,000개까지 다 와 있다 → 정렬은 여기서. 나머지는 방주가 정렬해서 준다 (앞의 것만 받으니까).
  const shown = useMemo(() => {
    if (res?.engine !== "walk") return rows;
    const val = (r: FindRow) => (how.sort === "size" ? (r.size ?? -1) : how.sort === "mtime" ? (r.mtime ?? "") : how.sort === "path" ? r.path : r.name);
    const out = [...rows].sort((a, b) => compare(val(a), val(b)));
    return how.desc ? out.reverse() : out;
  }, [rows, res?.engine, how.sort, how.desc]);

  // 다른 것을 찾거나 다른 폴더로 가면 고른 것은 풀린다 (안 보이는 것을 모르고 옮기지 않게)
  const key = `${req.folder}|${req.text}|${req.kind}`;
  useEffect(() => {
    setPicked((s) => (s.size ? new Set() : s));
    top.current?.scrollIntoView({ block: "start" });
  }, [key]);
  useEffect(() => {
    if (!picked.size) return;
    const there = new Set(shown.map((r) => r.path));
    if ([...picked].some((p) => !there.has(p))) setPicked(new Set([...picked].filter((p) => there.has(p))));
  }, [shown, picked]);

  // ---------- 키 ----------
  const busyLayer = !!menu || !!hold;
  const askHold = useCallback((items: string[]) => items.length && setHold(items), []);
  const pickedRef = useRef(picked);
  pickedRef.current = picked;
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (busyLayer || e.isComposing || document.querySelector(".modal-backdrop") || document.body.classList.contains("picking")) return;
      const t = e.target as HTMLElement | null;
      const typing = t instanceof HTMLInputElement && t.type !== "checkbox";
      if (typing && t !== box.current) return; // 맨 위 검색 칸
      const plain = !e.ctrlKey && !e.altKey && !e.shiftKey && !e.metaKey;
      const eat = () => {
        e.preventDefault();
        e.stopImmediatePropagation();
      };
      if (e.altKey && !e.ctrlKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
        eat();
        move(e.key === "ArrowLeft" ? -1 : 1);
      } else if (e.ctrlKey && !e.altKey && !e.shiftKey && (e.key.toLowerCase() === "f" || e.key.toLowerCase() === "l")) {
        eat();
        box.current?.focus();
        box.current?.select();
      } else if (e.key === "Backspace" && plain && !(typing && (t as HTMLInputElement).value)) {
        if (up()) eat();
      } else if (e.key === "Escape" && plain) {
        if (pickedRef.current.size) {
          eat();
          setPicked(new Set());
        } else if (typing && (t as HTMLInputElement).value) {
          eat();
          edit({ text: "" });
        }
      } else if (e.key === "ArrowDown" && plain && typing) {
        eat();
        top.current?.querySelector<HTMLElement>("[data-row]")?.focus();
      } else if (e.key === DELETE_KEY && plain && !typing) {
        const one = t?.closest<HTMLElement>("[data-pick]")?.dataset.pick;
        const items = pickedRef.current.size ? [...pickedRef.current] : one ? [one] : [];
        if (!items.length) return;
        eat();
        askHold(items);
      } else if (e.key.length === 1 && e.key !== " " && !e.ctrlKey && !e.altKey && !e.metaKey && !typing) {
        e.stopImmediatePropagation(); // 글자를 치면 맨 위 검색 칸이 아니라 여기 찾기 칸으로
        box.current?.focus();
      }
    };
    const mouse = (e: MouseEvent) => {
      if ((e.button !== 3 && e.button !== 4) || busyLayer) return; // 마우스 옆 버튼 '뒤로'·'앞으로'
      e.preventDefault();
      move(e.button === 3 ? -1 : 1);
    };
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("mouseup", mouse);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("mouseup", mouse);
    };
  }, [askHold, busyLayer, edit, move, up]);

  // ---------- 할 일 ----------
  const doing = useCallback(
    async (fn: () => Promise<unknown>) => {
      try {
        await fn();
      } catch (e) {
        onToast(errorText(e));
      }
    },
    [onToast],
  );
  const copy = (paths: string[]) =>
    void navigator.clipboard
      ?.writeText(paths.join("\n"))
      .then(() => onToast(paths.length > 1 ? `경로 ${num(paths.length)}개를 복사했어요.` : "경로를 복사했어요."))
      .catch(() => onToast("경로를 복사하지 못했어요."));

  const openRow = (r: FindRow) => {
    if (r.type === "dir") enter(r.path);
    else if (isViewable(r.name)) void doing(() => api.openFile(r.path));
    else void doing(() => api.revealPath(r.path));
  };
  /** 두 번 누르는 사람도 있다: 둘째 누름이 새로 나온 줄을 또 누르지 않게 잠깐 쉰다. */
  const byMouse = (r: FindRow) => {
    if (performance.now() - entered.current < 450) return;
    if (r.type === "dir") entered.current = performance.now();
    openRow(r);
  };
  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, r: FindRow) => {
    e.preventDefault();
    const many = picked.has(r.path) ? [...picked] : [r.path];
    const n = many.length > 1 ? `선택한 ${num(many.length)}개 ` : "";
    const items: MenuItem[] = [];
    if (r.type === "dir") items.push({ label: "폴더 열기", onClick: () => enter(r.path) }, { label: "탐색기에서 열기", onClick: () => void doing(() => api.revealPath(r.path)) });
    else {
      if (isViewable(r.name)) items.push({ label: "열기", onClick: () => void doing(() => api.openFile(r.path)) });
      items.push({ label: "폴더에서 보기", onClick: () => void doing(() => api.revealPath(r.path)) });
      if (isArchive(r.name)) items.push({ label: "방주 창에서 압축파일 내용 보기", onClick: () => void doing(() => api.bangjuShow("archive", { path: r.path })) });
    }
    if (r.folder && !samePath(r.folder, req.folder)) items.push({ label: "이 파일이 있는 폴더 열기", onClick: () => enter(r.folder) });
    items.push(
      { label: `${n}경로 복사`, onClick: () => copy(many) },
      { label: `${n}이름 바꾸기로 보내기`, separatorBefore: true, onClick: () => onRename(many) },
      { label: `${n}파일 변환으로 보내기`, onClick: () => onConvert(many) },
      ...(many.length > 1 ? [] : [{ label: r.type === "dir" ? "이 폴더에서 중복 찾기" : "이 파일이 있는 폴더에서 중복 찾기", onClick: () => onDup(r.type === "dir" ? r.path : folderOf(r.path)) }]),
      ...(many.length > 1 || r.type !== "dir" ? [] : [{ label: "이 폴더에서 사진 고르기", onClick: () => onPick(r.path) }, { label: "이 폴더의 하위 폴더 풀기", onClick: () => onUnwrap(r.path) }]),
      { label: `${n}보관함으로…`, separatorBefore: true, deleteKey: true, onClick: () => askHold(many) },
    );
    setMenu({ x: e.clientX, y: e.clientY, title: r.name, items });
  };
  const howMenu = (e: React.MouseEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const flip = (k: "case" | "path" | "regex") => () => setHow((h) => ({ ...h, [k]: !h[k] }));
    setMenu({
      x: r.left,
      y: r.bottom + 4,
      title: "검색 옵션",
      items: [
        { label: "경로까지 검색 (폴더 이름도 포함)", checked: how.path, onClick: flip("path") },
        { label: "대소문자 구별", checked: how.case, onClick: flip("case") },
        { label: "정규식", checked: how.regex, onClick: flip("regex") },
      ],
    });
  };

  /** 위아래 화살표로 줄 옮기기, Enter = 들어가기·열기. 맨 위에서 위로 = 찾기 칸. */
  const rowKeys = (e: React.KeyboardEvent<HTMLElement>, r: FindRow) => {
    if (e.target !== e.currentTarget) return;
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (step) {
      const all = [...(e.currentTarget.parentElement?.querySelectorAll<HTMLElement>("[data-row]") ?? [])];
      const to = all.indexOf(e.currentTarget) + step;
      if (to < 0) box.current?.focus();
      else all[to]?.focus();
    } else if (e.key === "Enter") openRow(r);
    else return;
    e.preventDefault();
    e.stopPropagation();
  };

  // ---------- 고르기 ----------
  const pick = useDragPick({ isOn: (k) => picked.has(k), set: (keys, on) => setPicked((s) => setMany(s, keys, on)) });
  const pickedRows = shown.filter((r) => picked.has(r.path));
  const pickedSize = pickedRows.reduce((a, r) => a + (r.size ?? 0), 0);
  const pickedDirs = pickedRows.filter((r) => r.type === "dir").length;
  const allOn = shown.length > 0 && shown.every((r) => picked.has(r.path));

  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const sort = { key: how.sort, desc: how.desc };
  const onSort = (k: FindSort) =>
    setHow((h) => {
      const n = nextSort({ key: h.sort, desc: h.desc }, k, k === "size" || k === "mtime");
      return { ...h, sort: n.key ?? "name", desc: n.desc };
    });
  const howOn = [how.path && "경로까지", how.case && "대소문자", how.regex && "정규식"].filter(Boolean).join(" · ");
  const off = res?.engine === "off";
  const canWalk = !!req.folder && !!req.text && (off || res?.indexed === false);
  const crumbs = req.folder ? crumbsOf(req.folder) : [];

  const summary = () => {
    if (walk) return walk.stopping ? "중지하는 중…" : walk.text;
    if (note) return note;
    if (!res || off) return "";
    if (listing) return `${num(res.total)}개가 들어 있어요`;
    const where = req.folder ? (req.deep ? "이 폴더 아래에서 " : "이 폴더 바로 안에서 ") : "";
    return `${where}${num(res.total)}개 찾음 · ${res.seconds.toFixed(2)}초`;
  };

  return (
    <div className="bangju us fv" ref={top}>
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack} title="방주 탭 처음으로">
          ← 방주
        </button>
        <div className="section-title bj-hist-title">파일 찾기</div>
        <button className="btn small ghost" onClick={() => void doing(() => api.bangjuShow("search", { text: req.text, path: req.folder }))} title="방주 창의 [파일 찾기]에서 이어서 볼 수 있어요 (압축파일 내용 보기·큰 아이콘)">
          방주 창에서 열기
        </button>
      </div>

      <div className="fv-bar">
        <span className="us-nav">
          <button className="icon-btn small" onClick={() => move(-1)} disabled={!can.back} aria-label="뒤로" title="뒤로 (마우스 뒤로 버튼 · Alt+←)">
            <ChevronIcon width={14} height={14} style={{ transform: "rotate(180deg)" }} />
          </button>
          <button className="icon-btn small" onClick={() => move(1)} disabled={!can.fwd} aria-label="앞으로" title="앞으로 (마우스 앞으로 버튼 · Alt+→)">
            <ChevronIcon width={14} height={14} />
          </button>
        </span>
        <div className="fv-box">
          <SearchIcon width={15} height={15} />
          <input
            ref={box}
            value={stop.text}
            spellCheck={false}
            aria-label="찾을 이름"
            placeholder={req.folder ? "이 폴더에서 찾을 이름" : "찾을 이름 (예: 제주 *.mp4)"}
            onChange={(e) => edit({ text: e.target.value })}
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
              e.preventDefault();
              e.stopPropagation();
              if (canWalk && !walk) void walkHere();
              else void search(req);
            }}
          />
          {stop.text && (
            <button className="icon-btn small" onClick={() => (edit({ text: "" }), box.current?.focus())} title="지우기 (Esc)" aria-label="찾을 이름 지우기">
              <CloseIcon width={13} height={13} />
            </button>
          )}
        </div>
        <button className={"btn small" + (howOn ? "" : " ghost")} onClick={howMenu} title="경로까지 검색 · 대소문자 구별 · 정규식">
          {howOn || "검색 옵션"} ▾
        </button>
      </div>

      <div className="fv-kinds us-seg" role="radiogroup" aria-label="종류">
        {FIND_KINDS.map((k) => (
          <button key={k.key} role="radio" aria-checked={stop.kind === k.key} className={stop.kind === k.key ? "on" : ""} onClick={() => edit({ kind: k.key })}>
            {k.label}
          </button>
        ))}
      </div>

      <nav className="us-crumbs fv-where" aria-label="검색 위치">
        <span className="muted">검색 위치</span>
        {req.folder ? (
          <>
            <button className="link-btn inline" onClick={() => go({ ...stop, folder: "" })} title="드라이브 전체에서 찾아요">
              드라이브 전체
            </button>
            {crumbs.map((c, i) => (
              <span key={c.path}>
                <em>›</em>
                {i === crumbs.length - 1 ? (
                  <b title={c.path}>{c.name}</b>
                ) : (
                  <button className="link-btn inline" onClick={() => enter(c.path)} title={c.path}>
                    {c.name}
                  </button>
                )}
              </span>
            ))}
            {req.text && (
              <label className="fv-deep" title="끄면 이 폴더 바로 안에 있는 것만 찾아요">
                <input
                  type="checkbox"
                  checked={deep}
                  onChange={(e) => {
                    kept.deep = e.target.checked;
                    setDeep(e.target.checked);
                  }}
                />
                하위 폴더까지
              </label>
            )}
          </>
        ) : (
          <>
            <b>드라이브 전체</b>
            <button className="link-btn inline" onClick={() => void pickFolder()}>
              폴더 선택…
            </button>
          </>
        )}
      </nav>

      {status?.warn_text && <p className="fv-warn">{status.warn_text}</p>}
      {off && !note && (
        <div className="fv-warn">
          {res?.installed ? "Everything이 꺼져 있어요. 켜면 드라이브 전체에서 바로 찾을 수 있어요." : "드라이브 전체를 검색하려면 Everything(voidtools.com)이 필요해요. 없어도 폴더를 선택하면 그 안은 검색할 수 있어요(조금 느려요)."}
          <span className="fv-acts">
            {res?.installed && (
              <button className="btn small primary" onClick={() => void startEverything()}>
                Everything 켜기
              </button>
            )}
            <button className="btn small" onClick={() => void pickFolder()}>
              검색할 폴더 선택…
            </button>
          </span>
        </div>
      )}
      {res?.indexed === false && !walk && <div className="fv-warn">Everything이 이 드라이브는 보고 있지 않아요 (USB·네트워크 드라이브 등).</div>}
      {canWalk && !walk && (
        <div className="fv-walk">
          <button className="btn small primary" onClick={() => void walkHere()}>
            이 폴더 직접 검색
          </button>
          <span className="muted">폴더가 크면 오래 걸려요. 중간에 멈출 수 있어요. (Enter)</span>
        </div>
      )}
      {error && <div className="empty">{error}</div>}

      {(summary() || walk) && (
        <div className="fv-status" role="status">
          <span className="muted">{summary()}</span>
          {walk && (
            <button className="btn small" onClick={cancelWalk} disabled={!walk.job || walk.stopping}>
              중지
            </button>
          )}
        </div>
      )}

      {nothing && !note && !error && (
        <div className="fv-start">
          <p>이름 일부만 쳐도 PC 전체에서 바로 찾아요{status?.total ? ` (파일·폴더 ${num(status.total)}개)` : ""}. 여러 단어로 찾을 때는 띄어 쓰세요.</p>
          <div className="fv-examples">
            {EXAMPLES.map((x) => (
              <button
                key={x.text}
                className="btn small"
                title={x.hint}
                onClick={() => {
                  setHow((h) => ({ ...h, regex: false, sort: x.sort, desc: true }));
                  edit({ text: x.text, kind: x.kind });
                  box.current?.focus();
                }}
              >
                {x.label}
              </button>
            ))}
          </div>
        </div>
      )}

      {shown.length > 0 && (
        <div className={"candidate-list us-list" + (loading ? " wait" : "")} role="table" aria-label="찾은 것" {...pick}>
          <div className="table-inner">
            <div className="candidate head" role="row" style={grid}>
              <input type="checkbox" checked={allOn} title="보이는 파일 모두 선택 / 모두 해제" onChange={() => setPicked(allOn ? new Set() : new Set(shown.map((r) => r.path)))} />
              <HeaderCell label="이름" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
              {listing ? <div className="us-h">종류</div> : <HeaderCell label="폴더" sortKey="path" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />}
              <HeaderCell label="크기" sortKey="size" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} align="right" />
              <HeaderCell label="수정한 날짜" sortKey="mtime" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} />
            </div>
            {shown.map((r) => (
              <div
                key={r.path}
                role="row"
                data-row=""
                data-pick={r.path}
                aria-selected={picked.has(r.path)}
                tabIndex={0}
                style={grid}
                className={"candidate us-row " + r.type + (picked.has(r.path) ? " picked" : "")}
                title={r.path}
                onClick={() => r.type === "dir" && byMouse(r)}
                onDoubleClick={() => r.type === "file" && byMouse(r)}
                onContextMenu={(e) => rowMenu(e, r)}
                onKeyDown={(e) => rowKeys(e, r)}
              >
                <input
                  type="checkbox"
                  tabIndex={-1}
                  className="us-check"
                  aria-label={`${r.name} 선택`}
                  checked={picked.has(r.path)}
                  onClick={(e) => e.stopPropagation()}
                  onDoubleClick={(e) => e.stopPropagation()}
                  onChange={(e) => setPicked((s) => setMany(s, [r.path], e.target.checked))}
                />
                <span className="us-name">
                  <FileGlyph row={r} />
                  <span>{r.name}</span>
                </span>
                <span className="candidate-path">{listing ? KIND_NAME[r.type === "dir" ? "dir" : r.kind || "other"] : <MiddleEllipsis text={r.folder} />}</span>
                <span className="candidate-num">{r.size === null ? "" : fmtSize(r.size)}</span>
                <span className="bj-keep">{r.mtime ? fmtWhen(r.mtime) : ""}</span>
              </div>
            ))}
          </div>
        </div>
      )}
      {res && !off && !loading && !error && shown.length === 0 && !walk && (
        <div className="empty">
          {listing ? (req.kind ? "이 종류는 이 폴더에 없어요." : "비어 있는 폴더예요.") : `'${req.text}'에 맞는 것을 찾지 못했어요.`}
          {!listing && !how.path && !how.regex && <span className="muted"><br />[검색 옵션]에서 '경로까지 검색'을 켜면 폴더 이름으로도 찾을 수 있어요.</span>}
        </div>
      )}
      {res && res.engine !== "walk" && shown.length > 0 && shown.length < res.total && (
        <div className="fv-more">
          <button className="btn small" disabled={loading} onClick={() => void search(req, true, rows.length)}>
            {loading ? "읽는 중…" : `${num(Math.min(FIND_PAGE, res.total - rows.length))}개 더 보기`}
          </button>
          <span className="muted">
            {num(res.total)}개 중 {num(shown.length)}개를 보고 있어요
          </span>
        </div>
      )}
      {res?.engine === "walk" && res.total > rows.length && <p className="muted us-intro">{num(res.total)}개 가운데 앞의 {num(rows.length)}개만 보여요. 단어를 더 치면 좁혀져요.</p>}

      {pickedRows.length > 0 && (
        <div className="us-pickbar" role="status">
          <span>
            <b>{num(pickedRows.length)}개</b> 선택
            {pickedSize > 0 && (
              <>
                {" "}
                · <b>{fmtSize(pickedSize)}</b>
              </>
            )}
            {pickedDirs > 0 && <span className="muted"> · 폴더 {num(pickedDirs)}개 크기는 제외</span>}
          </span>
          <button className="btn small ghost" onClick={() => setPicked(new Set())} title="Esc">
            선택 해제
          </button>
          <button
            className="btn small"
            onClick={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              const all = [...picked];
              setMenu({
                x: r.left,
                y: r.top - 8,
                title: `선택한 ${num(all.length)}개`,
                items: [
                  { label: "이름 바꾸기", onClick: () => onRename(all) },
                  { label: "파일 변환", onClick: () => onConvert(all) },
                  { label: "경로 복사", onClick: () => copy(all) },
                ],
              });
            }}
          >
            보내기…
          </button>
          <button className="btn small primary" onClick={() => askHold([...picked])} title="먼저 확인 창이 떠요 (Delete). [기록]에서 되돌릴 수 있어요">
            보관함으로…
          </button>
        </div>
      )}

      {shown.length > 0 && (
        <div className="bj-hist-foot muted">
          폴더는 클릭하면 열리고, Backspace를 누르면 위 폴더로 가요. 파일은 더블클릭하면 열려요(프로그램 파일은 있는 폴더를 열어 줘요). 드래그하거나 체크해서 선택한 뒤 Delete를 누르면 보관함으로 옮겨요.
        </div>
      )}

      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {hold && (
        <HoldDialog
          api={api}
          from="search"
          items={hold}
          onToast={onToast}
          onClose={(moved) => {
            setHold(null);
            if (!moved.length) return;
            const left = withoutMoved(rows, moved);
            setRows(left);
            setRes((r) => r && { ...r, total: Math.max(left.length, r.total - (rows.length - left.length)) });
            setPicked(new Set());
          }}
        />
      )}
    </div>
  );
}

const KIND_NAME: Record<string, string> = {
  dir: "폴더",
  video: "동영상",
  image: "이미지",
  audio: "음악",
  archive: "압축파일",
  document: "문서",
  program: "프로그램",
  game: "게임",
  other: "파일",
};

/** 폴더 그림 또는 종류 색 점 (이름은 마우스를 올리면). */
export function FileGlyph({ row }: { row: FindRow }) {
  if (row.type === "dir") return <FolderIcon className="us-folder" width={16} height={16} />;
  const kind = row.kind || "other";
  return <i className={"us-dot us-k-" + kind} title={KIND_NAME[kind]} />;
}
