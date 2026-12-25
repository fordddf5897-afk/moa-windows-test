// 0.9.0: 모아 in 의 방주 [용량 보기] (방주 1.10.0 의 usage.* 주문).
// 볼 곳(드라이브·전에 본 폴더) → [용량 계산] → 폴더를 눌러 안으로 들어가며 무엇이 큰지 본다.
// 0.10.0: 고른 폴더·파일을 보관함으로 옮길 수 있다 (HoldDialog — 방주가 옮겨도 되는지 보고, 사람이 확인한 뒤에). 영구 삭제는 없다.
//         뒤로·앞으로 가기(마우스 옆 버튼 · Alt+←→)는 보던 차례대로, 위로는 Backspace.
// 폴더로 할 일(중복 찾기 등)은 방주 창으로 넘긴다.
// 계산은 방주에 하나뿐이라(방주 창에서 시킨 것도) 진행이 여기에도 보이고, 화면을 나갔다 와도 이어서 보인다.

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { errorText, type Api } from "../lib/api";
import { DELETE_KEY, deleteRow } from "../lib/deleteKey";
import { setMany, useDragPick } from "../lib/dragPick";
import type { BangjuEvent, UsageDir, UsageDirRow, UsageFileRow, UsageKind, UsagePlaces, UsageSaved } from "../lib/types";
import { isViewable } from "../lib/viewable";
import { fmtSize, fmtWhen } from "./BangjuHistory";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { HoldDialog } from "./HoldDialog";
import { ChevronIcon, FolderIcon } from "./Icons";
import { compare, HeaderCell, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

const KIND_LABEL: Record<UsageKind, string> = {
  video: "동영상",
  image: "이미지",
  audio: "음악",
  archive: "압축파일",
  document: "문서",
  program: "프로그램",
  game: "게임",
  other: "기타",
};
const BIG_COUNT = 50;

const same = (a: string, b: string) => a.replace(/[\\/]+$/, "").toLowerCase() === b.replace(/[\\/]+$/, "").toLowerCase();
const num = (n: number) => n.toLocaleString();
const pctText = (part: number, all: number) => (all > 0 ? `${((part / all) * 100).toFixed(1)}%` : "");

/** 켜 있는 동안 마지막으로 보던 곳 — 방주 탭을 나갔다 와도 그 폴더부터. */
let remembered: Stop = null;
/** 보던 차례 (null = '볼 곳'). 뒤로·앞으로 가기에 쓴다. */
type Stop = { root: string; at: string } | null;
const STOPS_MAX = 100;
const sameStop = (a: Stop, b: Stop) => (a && b ? same(a.root, b.root) && same(a.at, b.at) : a === b);

type Row = UsageDirRow | UsageFileRow;
type Col = "name" | "size" | "files" | "mtime";
interface Scan {
  job: string;
  root: string;
  done: number;
  total: number;
  text: string;
  stopping?: boolean;
}

/** 종류별 구성 막대. 이름과 숫자는 아래 표시줄에 늘 같이 있다 (색만으로 알리지 않게). */
function KindBar({ kinds, size }: { kinds: UsageDirRow["kinds"]; size: number }) {
  const parts = kinds.filter((k) => k[1] > 0);
  if (!parts.length || size <= 0) return null;
  return (
    <>
      <div className="us-kindbar" aria-hidden="true">
        {parts.map(([k, b]) => (
          <span key={k} className={"us-k-" + k} style={{ flexGrow: b }} title={`${KIND_LABEL[k]} ${fmtSize(b)} · ${pctText(b, size)}`} />
        ))}
      </div>
      <ul className="us-legend" aria-label="종류별 용량">
        {parts.map(([k, b, c]) => (
          <li key={k} title={`파일 ${num(c)}개`}>
            <i className={"us-k-" + k} />
            {KIND_LABEL[k] ?? "기타"} <b>{fmtSize(b)}</b> <span className="muted">{pctText(b, size)}</span>
          </li>
        ))}
      </ul>
    </>
  );
}

function savedText(s: UsageSaved | null): string {
  if (!s) return "아직 계산하지 않았어요";
  return `${s.scanned_at ? fmtWhen(s.scanned_at) + "에 계산" : "계산해 둠"} · ${fmtSize(s.size)} · 파일 ${num(s.files)}개`;
}

interface Props {
  api: Api;
  onBack: () => void;
  onOpenWindow: () => void;
  onToast: (msg: string) => void;
  /** 0.14.0: 이 폴더에서 찌꺼기·깨진 파일 찾기 (모아 안의 화면으로) */
  onJunk: (folder: string) => void;
  /** 0.19.0: 이 폴더에서 중복 찾기 */
  onDup: (folder: string) => void;
  /** 0.20.0: 이 폴더의 사진 고르기 */
  onPick: (folder: string) => void;
  /** 0.21.0: 이 폴더의 하위 폴더 풀기 */
  onUnwrap: (folder: string) => void;
}

export function UsageView({ api, onBack, onOpenWindow, onToast, onJunk, onDup, onPick, onUnwrap }: Props) {
  const [places, setPlaces] = useState<UsagePlaces | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dir, setDir] = useState<UsageDir | null>(null);
  const [loading, setLoading] = useState(false);
  const [scan, setScan] = useState<Scan | null>(null);
  const [mode, setMode] = useState<"in" | "big">("in");
  const [big, setBig] = useState<{ key: string; files: UsageFileRow[] | null; error?: string } | null>(null);
  const [sort, setSort] = useState<Sort<Col>>({ key: "size", desc: true });
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  // 이름 · 비율 · 용량 · 파일 수 · 마지막 수정
  const { widths, startResize } = useColumnWidths(
    window.innerWidth < 700 ? [170, 104, 78, 68, 96] : [Math.min(540, window.innerWidth - 550), 150, 84, 84, 112],
  );
  const [picked, setPicked] = useState<Set<string>>(new Set()); // 고른 줄 (경로)
  const [hold, setHold] = useState<{ root: string; stamp: string; items: string[] } | null>(null);
  const stops = useRef<{ list: Stop[]; at: number }>({ list: [null], at: 0 });
  const [can, setCan] = useState({ back: false, fwd: false });

  const alive = useRef(true);
  const turn = useRef(0); // 늦게 온 답은 버린다
  const dirRef = useRef(dir);
  dirRef.current = dir;
  const scanRef = useRef(scan);
  scanRef.current = scan;
  const ended = useRef(new Set<string>()); // 끝 알림이 주문의 답보다 먼저 온 일
  const mine = useRef(new Set<string>()); // 이 화면에서 시킨 계산
  const top = useRef<HTMLDivElement>(null);
  const entered = useRef(0); // 폴더에 들어간 때 — 두 번 눌러도 한 번만 들어가게

  const loadPlaces = useCallback(async () => {
    try {
      const p = await api.bangjuCall<UsagePlaces>("usage.places");
      if (!alive.current) return;
      setPlaces(p);
      setError(null);
    } catch (e) {
      if (alive.current) setError(errorText(e));
    }
  }, [api]);

  /** 지금 보는 곳을 차례에 적는다. at 을 주면(뒤로·앞으로) 그 자리로 옮긴 것. */
  const mark = useCallback((stop: Stop, at?: number) => {
    const s = stops.current;
    if (at !== undefined) {
      s.at = at;
      s.list[at] = stop;
    } else if (!sameStop(s.list[s.at], stop)) {
      s.list = [...s.list.slice(0, s.at + 1), stop].slice(-STOPS_MAX);
      s.at = s.list.length - 1;
    }
    remembered = stop;
    setCan({ back: s.at > 0, fwd: s.at < s.list.length - 1 });
  }, []);

  const show = useCallback(
    (d: UsageDir, at?: number) => {
      setDir(d);
      setError(null);
      mark({ root: d.root, at: d.dir.path }, at);
    },
    [mark],
  );

  /** 폴더 하나를 연다. 번호로 물었는데 그 사이 다시 계산했으면 경로로 다시 묻는다. */
  const open = useCallback(
    async (root: string, at: { id?: number; stamp?: string; path?: string } = {}, quiet = false, stop?: number): Promise<boolean> => {
      const t = ++turn.current;
      setLoading(true);
      try {
        let d: UsageDir;
        try {
          d = await api.bangjuCall<UsageDir>("usage.dir", at.id ? { path: root, dir: at.id, stamp: at.stamp } : { path: root, at: at.path ?? "" });
        } catch (e) {
          if (!at.id) throw e;
          d = await api.bangjuCall<UsageDir>("usage.dir", { path: root, at: at.path ?? "" });
        }
        if (!alive.current || t !== turn.current) return false;
        show(d, stop);
        return true;
      } catch (e) {
        if (!alive.current || t !== turn.current) return false;
        setDir(null);
        mark(null, stop);
        if (!quiet) onToast(errorText(e));
        void loadPlaces();
        return false;
      } finally {
        if (alive.current && t === turn.current) setLoading(false);
      }
    },
    [api, loadPlaces, mark, onToast, show],
  );

  const toPlaces = useCallback(
    (stop?: number) => {
      turn.current++;
      setLoading(false);
      setDir(null);
      mark(null, stop);
      void loadPlaces();
    },
    [loadPlaces, mark],
  );

  /** 뒤로(-1)·앞으로(+1): 보던 차례대로. */
  const move = useCallback(
    (d: 1 | -1) => {
      const s = stops.current;
      const at = s.at + d;
      if (at < 0 || at >= s.list.length) return;
      const to = s.list[at];
      if (to) void open(to.root, { path: to.at }, false, at);
      else toPlaces(at);
    },
    [open, toPlaces],
  );

  // ---------- 계산 ----------
  const finish = useCallback(
    (ev: BangjuEvent) => {
      const was = scanRef.current;
      const job = ev.job ?? "";
      const own = mine.current.delete(job);
      const root = (ev.result as { path?: string } | undefined)?.path ?? (was?.job === job ? was.root : "");
      setScan(null);
      void loadPlaces();
      if (ev.event === "job.failed") {
        if (own) onToast(ev.error?.code === "cancelled" ? "계산을 중지했어요." + (dirRef.current && same(dirRef.current.root, root) ? " 앞에 계산해 둔 결과는 그대로예요." : "") : (ev.error?.message ?? "용량을 계산하지 못했어요."));
        return;
      }
      if (!root) return;
      const now = dirRef.current;
      if (now && same(now.root, root)) void open(root, { path: now.dir.path }, true); // 보던 폴더 그대로 새 결과로
      else if (own && !now) void open(root);
      else if (own) onToast(`'${root}' 용량 계산이 끝났어요.`);
    },
    [loadPlaces, onToast, open],
  );
  const finishRef = useRef(finish);
  finishRef.current = finish;

  const startScan = useCallback(
    async (root: string) => {
      if (scanRef.current) {
        onToast("지금 용량을 계산하고 있어요. 끝나거나 중지한 뒤에 다시 눌러 주세요.");
        return;
      }
      setScan({ job: "", root, done: 0, total: 0, text: "용량 계산을 시작해요…" });
      try {
        const r = await api.bangjuCall<{ job: string }>("usage.scan", { path: root });
        if (ended.current.has(r.job)) return;
        mine.current.add(r.job);
        setScan((s) => (s ? { ...s, job: r.job } : { job: r.job, root, done: 0, total: 0, text: "" }));
      } catch (e) {
        setScan(null);
        onToast(errorText(e));
      }
    },
    [api, onToast],
  );

  const stopScan = useCallback(async () => {
    const s = scanRef.current;
    if (!s?.job) return;
    setScan({ ...s, stopping: true });
    try {
      await api.bangjuCall("job.cancel", { job: s.job });
    } catch (e) {
      onToast(errorText(e));
    }
  }, [api, onToast]);

  const openRef = useRef(open);
  openRef.current = open;
  useEffect(() => {
    alive.current = true;
    const offs: (() => void)[] = [];
    const keep = (u: () => void) => (alive.current ? offs.push(u) : u());
    api
      .onBangjuEvent((ev) => {
        if (!alive.current) return;
        if (ev.event === "changed" && ev.what === "usage") {
          void loadPlaces();
          // 0.10.0: 방주 창에서 보관함으로 옮겨서 보던 결과가 줄었을 수 있다
          const d = dirRef.current;
          if (d && !scanRef.current) void openRef.current(d.root, { path: d.dir.path }, true);
          return;
        }
        if (ev.cmd !== "usage.scan" || !ev.job) return;
        if (ev.event === "job.progress") {
          setScan((s) => ({
            job: ev.job!,
            root: ev.about ?? s?.root ?? "",
            done: ev.done ?? 0,
            total: ev.total ?? 0,
            text: ev.text ?? "",
            stopping: s?.job === ev.job && s?.stopping,
          }));
        } else if (ev.event === "job.done" || ev.event === "job.failed") {
          // 이 화면에서 막 시킨 계산이 답보다 먼저 끝났다 → 시킨 것으로 친다
          if (scanRef.current && !scanRef.current.job) mine.current.add(ev.job);
          ended.current.add(ev.job);
          finishRef.current(ev);
        }
      })
      .then(keep);
    api
      .onBangjuStatus((s) => {
        if (!alive.current || s.connected || !scanRef.current) return;
        setScan(null);
        onToast("방주와 연결이 끊겨서 계산을 더 볼 수 없어요. 다시 계산해 주세요.");
      })
      .then(keep);
    void (async () => {
      // 처음: 보던 곳이 있으면 거기부터, 그리고 이미 도는 계산이 있으면 이어서 보인다
      const r = remembered;
      if (r) await open(r.root, { path: r.at }, true);
      await loadPlaces();
      try {
        const { jobs } = await api.bangjuCall<{ jobs: BangjuEvent[] }>("job.list");
        const j = jobs.find((x) => x.cmd === "usage.scan");
        if (j?.job && alive.current && !scanRef.current && !ended.current.has(j.job))
          setScan({ job: j.job, root: j.about ?? "", done: j.done ?? 0, total: j.total ?? 0, text: j.text ?? "" });
      } catch {
        /* 볼 곳을 읽을 때 이미 알렸다 */
      }
    })();
    return () => {
      alive.current = false;
      offs.forEach((u) => u());
    };
    // 화면을 열 때 한 번
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api]);

  // ---------- 위로 ----------
  const up = useCallback(() => {
    const d = dirRef.current;
    if (!d) return onBack();
    const parent = d.trail[d.trail.length - 2];
    if (parent) void open(d.root, { id: parent.id, stamp: d.stamp, path: parent.path });
    else toPlaces();
  }, [onBack, open, toPlaces]);
  const busyLayer = !!menu || !!ask || !!hold;
  const askHold = useCallback((items: string[]) => {
    const d = dirRef.current;
    if (!d || !items.length) return;
    if (scanRef.current) return onToast("용량 계산이 끝난 뒤에 해 주세요.");
    setHold({ root: d.root, stamp: d.stamp, items });
  }, [onToast]);
  const pickedRef = useRef(picked);
  pickedRef.current = picked;
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (busyLayer || document.querySelector(".modal-backdrop") || document.body.classList.contains("picking")) return;
      const t = e.target as HTMLElement | null;
      const plain = !e.ctrlKey && !e.altKey && !e.shiftKey;
      const eat = () => {
        e.preventDefault();
        e.stopImmediatePropagation();
      };
      if (e.altKey && !e.ctrlKey && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
        eat();
        move(e.key === "ArrowLeft" ? -1 : 1);
        return;
      }
      if (!dirRef.current) return;
      if (e.key === "Backspace" && plain) {
        if (t instanceof HTMLInputElement && t.type !== "checkbox" && t.value) return; // 글자 지우기가 먼저
        eat();
        up();
      } else if (e.key === DELETE_KEY && plain) {
        if (t instanceof HTMLInputElement && t.type !== "checkbox") return;
        const one = t?.closest<HTMLElement>("[data-pick]")?.dataset.pick;
        const items = pickedRef.current.size ? [...pickedRef.current] : one ? [one] : [];
        if (!items.length) return;
        eat();
        askHold(items);
      } else if (e.key === "Escape" && plain && pickedRef.current.size) {
        eat();
        setPicked(new Set());
      }
    };
    const mouse = (e: MouseEvent) => {
      if ((e.button !== 3 && e.button !== 4) || busyLayer) return; // 마우스 옆 버튼 '뒤로'·'앞으로'
      e.preventDefault();
      move(e.button === 3 ? -1 : 1);
    };
    window.addEventListener("keydown", key, true);
    window.addEventListener("mouseup", mouse);
    return () => {
      window.removeEventListener("keydown", key, true);
      window.removeEventListener("mouseup", mouse);
    };
  }, [up, move, askHold, busyLayer]);

  // 폴더를 옮기면 목록 처음부터
  const here = dir ? `${dir.stamp}|${dir.dir.id}` : "";
  useEffect(() => {
    top.current?.scrollIntoView({ block: "start" });
  }, [here]);
  // 다른 폴더나 다른 보기로 가면 고른 것은 풀린다 (안 보이는 것을 모르고 옮기지 않게)
  useEffect(() => setPicked((s) => (s.size ? new Set() : s)), [here, mode]);

  // ---------- 큰 파일 ----------
  useEffect(() => {
    if (mode !== "big" || !dir) return;
    let on = true;
    setBig((b) => (b?.key === here ? b : { key: here, files: null }));
    api
      .bangjuCall<{ files: UsageFileRow[] }>("usage.big", { path: dir.root, dir: dir.dir.id, stamp: dir.stamp, limit: BIG_COUNT })
      .then((r) => on && setBig({ key: here, files: r.files }))
      .catch((e) => on && setBig({ key: here, files: [], error: errorText(e) }));
    return () => {
      on = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, mode, here, dir?.dir.size]);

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
  const copy = (path: string) =>
    void navigator.clipboard
      ?.writeText(path)
      .then(() => onToast("경로를 복사했어요."))
      .catch(() => onToast("경로를 복사하지 못했어요."));

  const folderItems = (path: string): MenuItem[] => {
    return [
      { label: "탐색기에서 열기", onClick: () => void doing(() => api.revealPath(path)) },
      { label: "경로 복사", onClick: () => copy(path) },
      { label: "이 폴더에서 중복 찾기", separatorBefore: true, onClick: () => onDup(path) },
      { label: "이 폴더에서 사진 고르기", onClick: () => onPick(path) },
      { label: "이 폴더에서 찌꺼기·깨진 파일 찾기", onClick: () => onJunk(path) },
      { label: "이 폴더의 하위 폴더 풀기", onClick: () => onUnwrap(path) },
    ];
  };
  const fileItems = (f: UsageFileRow): MenuItem[] => [
    ...(isViewable(f.name) ? [{ label: "열기", onClick: () => void doing(() => api.openFile(f.path)) }] : []),
    { label: "폴더에서 보기", onClick: () => void doing(() => api.revealPath(f.path)) },
    { label: "경로 복사", onClick: () => copy(f.path) },
  ];
  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, r: Row) => {
    e.preventDefault();
    const d = dirRef.current;
    const items =
      r.type === "file"
        ? fileItems(r)
        : [{ label: "폴더 열기", onClick: () => d && void open(d.root, { id: r.id, stamp: d.stamp, path: r.path }) }, ...folderItems(r.path)];
    const many = picked.has(r.path) ? [...picked] : [r.path];
    items.push({
      label: many.length > 1 ? `선택한 ${num(many.length)}개 보관함으로…` : "보관함으로…",
      separatorBefore: true,
      deleteKey: true,
      onClick: () => askHold(many),
    });
    setMenu({ x: e.clientX, y: e.clientY, title: r.name, items });
  };
  /** 탐색기처럼 두 번 누르는 사람도 있다: 둘째 누름이 새로 나온 줄을 또 누르지 않게 잠깐 쉰다. */
  const byMouse = (r: Row) => {
    if (performance.now() - entered.current < 450) return;
    if (r.type === "dir") entered.current = performance.now();
    enter(r);
  };
  const enter = (r: Row) => {
    if (r.type === "dir") {
      if (dir) void open(dir.root, { id: r.id, stamp: dir.stamp, path: r.path });
    } else if (isViewable(r.name)) void doing(() => api.openFile(r.path));
    else void doing(() => api.revealPath(r.path));
  };

  const pickFolder = async () => {
    const p = await api.pickFolder();
    if (!p) return;
    const known = places?.folders.find((f) => same(f.path, p)) ?? places?.drives.find((d) => same(d.path, p));
    if (known?.saved) void open(known.path);
    else void startScan(p);
  };
  const forget = (path: string) =>
    setAsk({
      title: "목록에서 뺄까요?",
      lines: [`'${path}'`, "방주가 저장해 둔 계산 결과도 지워요. 폴더와 파일은 그대로예요."],
      confirmText: "목록에서 빼기",
      onConfirm: () => void doing(async () => {
        await api.bangjuCall("usage.forget", { path });
        await loadPlaces();
      }),
    });

  // ---------- 줄 ----------
  const rows = useMemo(() => {
    const items = [...(dir?.rows ?? [])];
    const val = (r: Row): string | number => {
      switch (sort.key) {
        case "name":
          return r.name;
        case "files":
          return r.type === "dir" ? r.files : 0;
        case "mtime":
          return r.mtime ?? "";
        default:
          return r.size;
      }
    };
    items.sort((a, b) => compare(val(a), val(b)));
    return sort.desc ? items.reverse() : items;
  }, [dir, sort]);

  /** 위아래 화살표로 줄 옮기기, Enter = 들어가기·열기. */
  const rowKeys = (e: React.KeyboardEvent<HTMLElement>, act: () => void) => {
    if (e.target !== e.currentTarget) return;
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (step) {
      const all = [...(e.currentTarget.parentElement?.querySelectorAll<HTMLElement>("[data-row]") ?? [])];
      all[all.indexOf(e.currentTarget) + step]?.focus();
    } else if (e.key === "Enter") act();
    else return;
    e.preventDefault();
    e.stopPropagation();
  };

  // 고르기: 줄을 끌거나 왼쪽 칸, Ctrl·Shift+누르기 (lib/dragPick.ts)
  const pick = useDragPick({ isOn: (k) => picked.has(k), set: (keys, on) => setPicked((s) => setMany(s, keys, on)) });
  const listed: Row[] = mode === "big" ? (big?.files ?? []) : rows;
  const pickedRows = listed.filter((r) => picked.has(r.path));
  const pickedSize = pickedRows.reduce((a, r) => a + r.size, 0);
  // 옮겨져서 목록에서 사라진 것은 고른 것에서도 뺀다
  useEffect(() => {
    if (picked.size && listed.length && pickedRows.length < picked.size) setPicked(new Set(pickedRows.map((r) => r.path)));
  });
  const allOn = rows.length > 0 && rows.every((r) => picked.has(r.path));
  const checkbox = (r: Row) => (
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
  );

  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const whole = dir?.dir.size ?? 0;
  const glyph = (r: Row): ReactNode => (r.type === "dir" ? <FolderIcon className="us-folder" width={16} height={16} /> : <i className={"us-dot us-k-" + r.kind} title={KIND_LABEL[r.kind]} />);

  const navButtons = (
    <span className="us-nav">
      <button className="icon-btn small" onClick={() => move(-1)} disabled={!can.back} aria-label="뒤로" title="뒤로 (마우스 뒤로 버튼 · Alt+←)">
        <ChevronIcon width={14} height={14} style={{ transform: "rotate(180deg)" }} />
      </button>
      <button className="icon-btn small" onClick={() => move(1)} disabled={!can.fwd} aria-label="앞으로" title="앞으로 (마우스 앞으로 버튼 · Alt+→)">
        <ChevronIcon width={14} height={14} />
      </button>
    </span>
  );

  const scanBox = scan && (
    <div className="us-scan" role="status">
      <div className="us-scan-text">
        <b>{scan.root} 용량을 계산하는 중</b>
        <span className="muted">{scan.stopping ? "중지하는 중…" : scan.text}</span>
      </div>
      <button className="btn small" onClick={stopScan} disabled={!scan.job || scan.stopping}>
        중지
      </button>
      <div className="bj-progress">
        <div className={"bj-progress-bar" + (scan.total ? "" : " busy")} style={scan.total ? { width: `${(scan.done / scan.total) * 100}%` } : undefined} />
      </div>
    </div>
  );

  const card = (path: string, title: ReactNode, saved: UsageSaved | null, extra: ReactNode, removable: boolean) => {
    const counting = !!scan && same(scan.root, path);
    const go = () => (saved ? void open(path) : void startScan(path));
    const del = removable ? deleteRow(() => forget(path)) : { tabIndex: 0 };
    return (
      <div
        key={path}
        className="us-place"
        role="button"
        aria-label={`${path} ${saved ? "용량 보기" : "용량 계산"}`}
        {...del}
        onClick={go}
        onKeyDown={(e) => {
          if (e.key === "Enter" && e.target === e.currentTarget) {
            e.preventDefault();
            e.stopPropagation();
            go();
          } else if ("onKeyDown" in del) del.onKeyDown(e);
        }}
      >
        <div className="us-place-main">
          {title}
          {extra}
          <span className="muted us-place-note">{savedText(saved)}</span>
        </div>
        <div className="us-place-acts" onClick={(e) => e.stopPropagation()}>
          {saved && (
            <button className="btn small primary" onClick={() => void open(path)}>
              보기
            </button>
          )}
          <button className={"btn small" + (saved ? "" : " primary")} onClick={() => void startScan(path)} disabled={!!scan}>
            {counting ? "계산하는 중…" : saved ? "다시 계산" : "용량 계산"}
          </button>
          {removable && (
            <button className="btn small ghost" onClick={() => forget(path)} disabled={counting} title="목록에서 빼기 (Delete) — 폴더와 파일은 그대로">
              빼기
            </button>
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="bangju us" ref={top}>
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack} title="방주 탭 처음으로">
          ← 방주
        </button>
        <div className="section-title bj-hist-title">용량 보기</div>
        {dir && (
          <button className="btn small" onClick={() => void startScan(dir.root)} disabled={!!scan} title={`${dir.root} 를 처음부터 다시 세요. 파일은 건드리지 않아요`}>
            다시 계산
          </button>
        )}
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창의 [용량 보기] 화면을 열어요">
          방주 창에서 열기
        </button>
      </div>

      {scanBox}

      {!dir && (
        <>
          {!places && !error && <div className="empty">방주에서 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)</div>}
          {error && (
            <div className="empty">
              {error}
              <br />
              <button className="btn small" onClick={() => void loadPlaces()}>
                다시 읽기
              </button>
            </div>
          )}
          {places && (
            <>
              <p className="muted us-intro">
                {(can.back || can.fwd) && navButtons}
                드라이브나 폴더에서 무엇이 용량을 차지하는지 봐요. 세기만 하고 파일은 건드리지 않아요.
              </p>
              <div className="us-places">
                {places.drives.map((d) =>
                  card(
                    d.path,
                    <b>
                      {d.path.replace(/[\\/]+$/, "") || d.path} {d.label && <span className="muted us-thin">{d.label}</span>}
                    </b>,
                    d.saved,
                    <>
                      <span className="us-used">
                        <span className="pc-track" role="meter" aria-label={`${d.path} 사용량`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((d.used / d.total) * 100)}>
                          <span className="pc-fill" style={{ width: `${(d.used / d.total) * 100}%` }} />
                        </span>
                      </span>
                      <span>
                        {fmtSize(d.free)} 남음 <span className="muted">· {fmtSize(d.total)} 중 {fmtSize(d.used)} 사용</span>
                      </span>
                    </>,
                    false,
                  ),
                )}
              </div>
              <div className="us-folders-head">
                <span className="bj-group-title">폴더</span>
                <button className="btn small" onClick={() => void pickFolder()} disabled={!!scan}>
                  다른 폴더 선택…
                </button>
              </div>
              {places.folders.length ? (
                <div className="us-places list">
                  {places.folders.map((f) => card(f.path, <b className="us-path"><MiddleEllipsis text={f.path} /></b>, f.saved, null, true))}
                </div>
              ) : (
                <p className="muted us-intro">폴더 하나만 보고 싶으면 [다른 폴더 선택…]을 누르세요. 본 폴더는 여기에 남아요.</p>
              )}
            </>
          )}
        </>
      )}

      {dir && (
        <>
          <nav className="us-crumbs" aria-label="지금 보는 곳">
            {navButtons}
            <button className="link-btn inline" onClick={() => toPlaces()}>
              볼 곳
            </button>
            {dir.trail.map((t, i) => (
              <span key={t.id}>
                <em>›</em>
                {i === dir.trail.length - 1 ? (
                  <b title={t.path}>{t.name}</b>
                ) : (
                  <button className="link-btn inline" onClick={() => void open(dir.root, { id: t.id, stamp: dir.stamp, path: t.path })} title={t.path}>
                    {t.name}
                  </button>
                )}
              </span>
            ))}
          </nav>

          <div className="us-head">
            <div className="us-head-top">
              <div>
                <b className="us-total">{fmtSize(dir.dir.size)}</b>
                <span className="muted">
                  파일 {num(dir.dir.files)}개 · 폴더 {num(dir.dir.dirs)}개
                  {dir.dir.mtime && ` · 마지막 수정 ${fmtWhen(dir.dir.mtime)}`}
                </span>
              </div>
              <button
                className="btn small"
                onClick={(e) => {
                  const r = e.currentTarget.getBoundingClientRect();
                  setMenu({ x: r.left, y: r.bottom + 4, title: dir.dir.name, items: folderItems(dir.dir.path) });
                }}
              >
                이 폴더로…
              </button>
            </div>
            {(dir.dir.engine || dir.dir.place) && (
              <p className="us-place-desc">
                {dir.dir.engine && <span className="us-badge">{dir.dir.engine} 게임</span>}
                {dir.dir.place && (
                  <>
                    <span className="us-badge">{dir.dir.place.title}</span> <span className="muted">{dir.dir.place.desc}</span>
                  </>
                )}
              </p>
            )}
            <KindBar kinds={dir.dir.kinds} size={dir.dir.size} />
          </div>

          <div className="us-modes">
            <div className="us-seg" role="tablist" aria-label="보기">
              <button role="tab" aria-selected={mode === "in"} className={mode === "in" ? "on" : ""} onClick={() => setMode("in")}>
                이 폴더 안
              </button>
              <button role="tab" aria-selected={mode === "big"} className={mode === "big" ? "on" : ""} onClick={() => setMode("big")}>
                가장 큰 파일
              </button>
            </div>
            <span className="muted">
              {mode === "big"
                ? `하위 폴더까지 통틀어 큰 순서로 ${BIG_COUNT}개`
                : `${dir.scanned_at ? fmtWhen(dir.scanned_at) : ""}에 센 결과예요${dir.engine === "everything" ? " (Everything 목록으로)" : ""}`}
              {!!dir.held?.count && ` · 보관함으로 옮긴 ${num(dir.held.count)}개(${fmtSize(dir.held.size)})는 뺐어요`}
            </span>
          </div>

          {mode === "in" ? (
            <div className={"candidate-list us-list" + (loading ? " wait" : "")} role="table" aria-label={`${dir.dir.name} 안의 용량`} {...pick}>
              <div className="table-inner">
                <div className="candidate head" role="row" style={grid}>
                  <input type="checkbox" checked={allOn} disabled={!rows.length} title="보이는 줄 모두 선택 / 모두 해제" onChange={() => setPicked(allOn ? new Set() : new Set(rows.map((r) => r.path)))} />
                  <HeaderCell label="이름" sortKey="name" sort={sort} onSort={(k) => setSort((s) => nextSort(s, k))} index={0} onResizeStart={startResize} />
                  <div className="us-h">비율</div>
                  <HeaderCell label="용량" sortKey="size" sort={sort} onSort={(k) => setSort((s) => nextSort(s, k, true))} index={2} onResizeStart={startResize} align="right" />
                  <HeaderCell label="파일 수" sortKey="files" sort={sort} onSort={(k) => setSort((s) => nextSort(s, k, true))} index={3} onResizeStart={startResize} align="right" />
                  <HeaderCell label="마지막 수정" sortKey="mtime" sort={sort} onSort={(k) => setSort((s) => nextSort(s, k, true))} index={4} onResizeStart={startResize} />
                </div>
                {rows.length === 0 && <div className="empty">비어 있는 폴더예요.</div>}
                {rows.map((r) => (
                  <div
                    key={(r.type === "dir" ? "d" : "f") + r.name}
                    role="row"
                    data-row=""
                    data-pick={r.path}
                    aria-selected={picked.has(r.path)}
                    tabIndex={0}
                    style={grid}
                    className={"candidate us-row " + r.type + (picked.has(r.path) ? " picked" : "")}
                    title={r.path + (r.type === "dir" && r.error ? `\n${r.error}` : "")}
                    onClick={() => r.type === "dir" && byMouse(r)}
                    onDoubleClick={() => r.type === "file" && byMouse(r)}
                    onContextMenu={(e) => rowMenu(e, r)}
                    onKeyDown={(e) => rowKeys(e, () => enter(r))}
                  >
                    {checkbox(r)}
                    <span className="us-name">
                      {glyph(r)}
                      <span>{r.name}</span>
                      {r.type === "dir" && r.engine && <em className="us-badge small">{r.engine}</em>}
                      {r.type === "dir" && r.error && <em className="us-badge small warn">못 읽음</em>}
                    </span>
                    <span className="us-share">
                      <span className="pc-track">
                        <span className="pc-fill" style={{ width: `${whole ? (r.size / whole) * 100 : 0}%` }} />
                      </span>
                      <span>{pctText(r.size, whole)}</span>
                    </span>
                    <span className="candidate-num">{fmtSize(r.size)}</span>
                    <span className="candidate-num muted">{r.type === "dir" ? num(r.files) : ""}</span>
                    <span className="bj-keep">{r.mtime ? fmtWhen(r.mtime) : ""}</span>
                  </div>
                ))}
                {dir.hidden.count > 0 && (
                  <div className="candidate us-row more" role="row" style={grid}>
                    <span />
                    <span className="us-name muted">… 작은 것 {num(dir.hidden.count)}개</span>
                    <span className="us-share">
                      <span />
                      <span>{pctText(dir.hidden.size, whole)}</span>
                    </span>
                    <span className="candidate-num">{fmtSize(dir.hidden.size)}</span>
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="candidate-list us-list" role="table" aria-label="가장 큰 파일" {...pick}>
              {!big?.files && <div className="empty">찾는 중…</div>}
              {big?.error && <div className="empty">{big.error}</div>}
              {big?.files && !big.error && big.files.length === 0 && <div className="empty">파일이 없어요.</div>}
              {big?.files?.map((f) => (
                <div
                  key={f.path}
                  role="row"
                  data-row=""
                  data-pick={f.path}
                  aria-selected={picked.has(f.path)}
                  tabIndex={0}
                  className={"us-big" + (picked.has(f.path) ? " picked" : "")}
                  title={f.path}
                  onDoubleClick={() => enter(f)}
                  onContextMenu={(e) => rowMenu(e, f)}
                  onKeyDown={(e) => rowKeys(e, () => enter(f))}
                >
                  {checkbox(f)}
                  {glyph(f)}
                  <span className="us-big-name">
                    <b>{f.name}</b>
                    {f.folder ? (
                      <button className="link-btn inline" onClick={() => {
                        setMode("in");
                        void open(dir.root, { id: f.dir, stamp: dir.stamp, path: f.path.slice(0, f.path.length - f.name.length - 1) });
                      }} title="이 파일이 있는 폴더 보기">
                        <MiddleEllipsis text={f.folder} />
                      </button>
                    ) : (
                      <span className="muted">바로 이 폴더에 있어요</span>
                    )}
                  </span>
                  <span className="bj-keep">{f.mtime ? fmtWhen(f.mtime) : ""}</span>
                  <span className="candidate-num">{fmtSize(f.size)}</span>
                </div>
              ))}
            </div>
          )}

          {pickedRows.length > 0 && (
            <div className="us-pickbar" role="status">
              <span>
                <b>{num(pickedRows.length)}개</b> 선택 · <b>{fmtSize(pickedSize)}</b>
              </span>
              <button className="btn small ghost" onClick={() => setPicked(new Set())} title="Esc">
                선택 해제
              </button>
              <button className="btn small primary" onClick={() => askHold([...picked])} title="먼저 확인 창이 떠요 (Delete). [기록]에서 되돌릴 수 있어요">
                보관함으로…
              </button>
            </div>
          )}

          <div className="bj-hist-foot muted">
            폴더는 클릭하면 열리고, Backspace를 누르면 위 폴더로 가요. 드래그하거나 체크해서 선택한 뒤 Delete를 누르면 보관함으로 옮겨요. 파일은 더블클릭하면 열려요(프로그램 파일은 있는 폴더를 열어 줘요). 오른쪽 클릭으로 더 할 수 있어요.
            {dir.trail.length === 1 && dir.drive && (
              <>
                <br />
                드라이브 {fmtSize(dir.drive.total)} 중 {fmtSize(dir.drive.used)} 사용 중이고, 이 중 {fmtSize(dir.dir.size)}를 파일로 셌어요
                {dir.drive.used > dir.dir.size && " (나머지는 권한이 없어 못 읽은 폴더나 윈도우가 쓰는 공간이에요)"}.
              </>
            )}
            {dir.trail.length === 1 && dir.errors > 0 && <><br />권한이 없어 읽지 못한 폴더·파일이 {num(dir.errors)}개 있어요.</>}
            {dir.trail.length === 1 && dir.cloud_files > 0 && (
              <><br />OneDrive 온라인 전용 파일 {num(dir.cloud_files)}개({fmtSize(dir.cloud_bytes)})는 디스크를 쓰지 않아서 뺐어요.</>
            )}
          </div>
        </>
      )}

      {menu && <ContextMenu x={menu.x} y={menu.y} title={menu.title} items={menu.items} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
      {hold && (
        <HoldDialog
          api={api}
          from="usage"
          args={{ path: hold.root, stamp: hold.stamp }}
          items={hold.items}
          onToast={onToast}
          onClose={(moved) => {
            setHold(null);
            if (!moved.length) return;
            setPicked(new Set());
            const d = dirRef.current;
            if (d) void open(d.root, { path: d.dir.path }, true);
          }}
        />
      )}
    </div>
  );
}
