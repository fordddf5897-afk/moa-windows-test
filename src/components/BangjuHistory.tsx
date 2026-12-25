// 모아 in 의 방주 [기록] (A단계 2단계 — 방주 1.4.0 의 history.* 주문).
// 기록을 보고, 고른 작업·파일을 되돌리거나 휴지통으로 보낸다. 둘 다 사람이 확인한 뒤에만 주문한다(confirmed).
// 0.4.0(방주 1.5.0): Delete = 휴지통으로(모아 확인 창), Shift+Delete·[영구 삭제] = history.purge —
//   영구 삭제는 모아가 묻지 않고 방주가 직접 띄우는 확인 창에서만 고른다(기본 버튼 [취소], 사용자 결정 12-20).
// 0.11.1: 작업·파일 줄 오른쪽 클릭 메뉴 (방주 창 [기록]의 메뉴와 같은 일). 선택하지 않은 줄에서 누르면 그 줄만 선택된다.
// 기록에서 지우기·'찾을 수 없음 → 영구 삭제로 바꾸기'는 방주 창 [기록]에서만 한다.
// 말과 판단(지금 있는 곳·보관 기간 글)은 방주 창 [기록]과 같게 쓴다.

import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type MouseEvent as ReactMouseEvent } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import type {
  BangjuEvent,
  HistoryBatch,
  HistoryItem,
  HistoryItems,
  HistoryList,
  HistoryOpResult,
  HistoryPlace,
} from "../lib/types";
import { isViewable } from "../lib/viewable";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { compare, HeaderCell, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

const PLACE_ORDER: HistoryPlace[] = ["held", "bin", "purged", "renamed", "moved_out", "restored", "missing", "failed"];

export const PLACE_LABEL: Record<HistoryPlace, string> = {
  held: "보관함",
  bin: "휴지통",
  purged: "영구 삭제",
  moved_out: "다른 폴더로 옮김",
  renamed: "이름 바꿈",
  restored: "되돌림",
  missing: "찾을 수 없음",
  failed: "실패",
};

const PLACE_HINT: Record<HistoryPlace, string> = {
  held: "[되돌리기]로 원래 위치에 돌려놓을 수 있어요",
  bin: "윈도우 휴지통에 있어요. 휴지통에서 [복원]하면 보관함으로 돌아와요 (Shift+Delete로 영구 삭제)",
  purged: "영구 삭제해서 되돌릴 수 없어요",
  moved_out: "자동 분류로 다른 폴더에 옮긴 파일이에요 (지운 게 아니에요)",
  renamed: "이름만 바꿨어요. [되돌리기]로 원래 이름으로 돌아가요",
  restored: "원래 위치에 돌려놓았어요",
  missing: "직접 지우거나 옮긴 것 같아요. '영구 삭제'로 바꾸거나 기록에서 지우는 건 방주 창 [기록]에서 해요",
  failed: "처리하지 못했어요",
};

type View = "all" | HistoryPlace;
const VIEWS: [View, string][] = [
  ["all", "전체"],
  ["held", "보관함에 있는 것"],
  ["bin", "휴지통에 있는 것"],
  ["purged", "영구 삭제한 것"],
  ["restored", "되돌린 것"],
  ["moved_out", "다른 폴더로 옮긴 것"],
  ["renamed", "이름 바꾼 것"],
];

/** 되돌릴 수 있는 곳 (방주: state == moved). 휴지통으로는 보관함(held)만. */
const RESTORABLE = new Set<HistoryPlace>(["held", "moved_out", "renamed"]);
const LIST_LIMIT = 300;
const PAGE = 500;

type Op = "restore" | "recycle" | "purge";
const OP: Record<Op, { cmd: string; title: string; doing: string; done: string }> = {
  restore: { cmd: "history.restore", title: "되돌리기", doing: "원래 위치로 되돌리는 중…", done: "되돌리기 끝" },
  recycle: { cmd: "history.recycle", title: "휴지통으로 보내기", doing: "휴지통으로 보내는 중…", done: "휴지통으로 보내기 끝" },
  purge: { cmd: "history.purge", title: "영구 삭제", doing: "방주 확인 창에서 선택해 주세요", done: "영구 삭제 끝" },
};
const PICK: Record<Op, (p: HistoryPlace) => boolean> = {
  restore: (p) => RESTORABLE.has(p),
  recycle: (p) => p === "held",
  purge: (p) => p === "held" || p === "bin",
};

export function fmtSize(n: number): string {
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let v = n / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v >= 100 ? v.toFixed(0) : v.toFixed(1)} ${units[i]}`;
}

export function fmtWhen(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso);
  if (!m) return iso;
  const year = new Date().getFullYear();
  return `${Number(m[1]) === year ? "" : m[1] + "-"}${m[2]}-${m[3]} ${m[4]}:${m[5]}`;
}

/** 방주 창 [기록]의 '보관' 칸과 같은 글. */
function keepText(b: HistoryBatch, days: number, auto: boolean): { text: string; late?: boolean } {
  const held = (b.places.held?.count ?? 0) - b.kept;
  const age = b.age_days;
  if (held > 0) {
    const when = age < 1 ? "오늘" : `${Math.floor(age)}일째`;
    if (age >= days) return { text: `${Math.floor(age)}일째 · ${days}일 지남`, late: true };
    if (auto) return { text: `${when} · ${Math.max(1, Math.ceil(days - age))}일 뒤 휴지통으로` };
    return { text: when };
  }
  if (b.kept > 0) return { text: "휴지통에서 꺼냄 · 자동으로 보내지 않아요" };
  if (b.places.moved_out) return { text: "다른 폴더로 옮김 (보관함 아님)" };
  if (b.places.renamed) return { text: "이름만 바꿈 (보관함 아님)" };
  return { text: "" };
}

function shownPlaces(b: HistoryBatch, view: View) {
  if (view === "all") return b.places;
  const v = b.places[view];
  return v ? { [view]: v } : {};
}

function sumPlaces(places: HistoryBatch["places"], pick: (p: HistoryPlace) => boolean) {
  let count = 0;
  let size = 0;
  for (const [p, v] of Object.entries(places) as [HistoryPlace, { count: number; size: number }][]) {
    if (pick(p)) {
      count += v.count;
      size += v.size;
    }
  }
  return { count, size };
}

type Col = "created" | "title" | "files" | "size" | "place" | "keep";
type Loaded = HistoryItems & { loading?: boolean; error?: string };
type Picked = HistoryItem & { batch: string };
type Run = { op: Op; done: number; total: number; text: string };
type Result = { op: Op; res?: HistoryOpResult; error?: string };

interface Props {
  api: Api;
  onBack: () => void;
  onOpenWindow: () => void;
  onToast: (msg: string) => void;
}

export function BangjuHistory({ api, onBack, onOpenWindow, onToast }: Props) {
  const [list, setList] = useState<HistoryList | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [verified, setVerified] = useState(0);
  const [view, setView] = useState<View>("all");
  const [screen, setScreen] = useState(""); // 방주 1.5.1: 화면별 ("" = 모두)
  const [sort, setSort] = useState<Sort<Col>>({ key: "created", desc: true });
  // 날짜 · 작업 · 파일 수 · 용량 · 지금 있는 곳 · 보관·원래 위치 (고르기 칸은 고정)
  const { widths, startResize } = useColumnWidths([112, 214, 70, 76, 150, 200]);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [files, setFiles] = useState<Record<string, Loaded>>({});
  const [selB, setSelB] = useState<Set<string>>(new Set());
  const [selF, setSelF] = useState<Map<number, Picked>>(new Map());
  const [ask, setAsk] = useState<{ op: Op; count: number; size: number } | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  /** 오른쪽 클릭 메뉴: 어느 줄에서 열었는지 (file 이 없으면 작업 줄) */
  const [menu, setMenu] = useState<{ x: number; y: number; batch: HistoryBatch; file?: HistoryItem } | null>(null);

  // 일이 끝났다는 진동벨이 주문의 답(job id)보다 먼저 올 수 있어서 잠깐 모아 둔다.
  const ended = useRef(new Map<string, BangjuEvent>());
  const job = useRef<string | null>(null);
  const running = useRef(false);
  const reloadTimer = useRef<number | undefined>(undefined);
  const viewRef = useRef(view);
  viewRef.current = view;
  const openRef = useRef(open);
  openRef.current = open;

  const fileKey = (batch: string, v: View) => `${batch}|${v}`;

  const fetchFiles = useCallback(
    async (batch: string, v: View, offset = 0) => {
      const key = fileKey(batch, v);
      setFiles((f) => ({ ...f, [key]: { ...(f[key] ?? { batch, offset: 0, total: 0, items: [] }), loading: true, error: undefined } }));
      try {
        const r = await api.bangjuCall<HistoryItems>("history.items", { batch, place: v === "all" ? "" : v, offset, limit: PAGE });
        setFiles((f) => {
          const before = offset > 0 ? f[key]?.items ?? [] : [];
          return { ...f, [key]: { ...r, items: [...before, ...r.items] } };
        });
      } catch (e) {
        setFiles((f) => ({ ...f, [key]: { batch, offset, total: 0, items: f[key]?.items ?? [], error: errorText(e) } }));
      }
    },
    [api],
  );

  const load = useCallback(
    async (verify: boolean) => {
      setLoading(true);
      setError(null);
      try {
        if (verify) {
          const v = await api.bangjuCall<{ changed: number }>("history.verify");
          setVerified(v.changed);
        }
        const l = await api.bangjuCall<HistoryList>("history.list", { limit: LIST_LIMIT });
        setList(l);
        setFiles({});
        const ids = new Set(l.items.map((b) => b.id));
        setSelB((s) => new Set([...s].filter((id) => ids.has(id))));
        setSelF(new Map());
        for (const b of openRef.current) if (ids.has(b)) void fetchFiles(b, viewRef.current);
      } catch (e) {
        setError(errorText(e));
      } finally {
        setLoading(false);
      }
    },
    [api, fetchFiles],
  );

  // 처음: 실제 파일·휴지통과 맞춘 뒤 읽는다 (방주 창 [기록]을 열 때와 같음)
  useEffect(() => {
    void load(true);
  }, [load]);

  const finish = useCallback(
    (op: Op, ev: BangjuEvent) => {
      job.current = null;
      running.current = false;
      setRun(null);
      const res = ev.result as HistoryOpResult | undefined;
      if (ev.event === "job.done" && op === "purge" && res?.declined) {
        // 방주 확인 창에서 [취소]: 아무것도 안 바뀌었다 — 고른 것은 그대로 둔다
        onToast(res.why ?? "취소해서 아무것도 지우지 않았어요.");
        return;
      }
      if (ev.event === "job.done") setResult({ op, res });
      else setResult({ op, error: ev.error?.message ?? "알 수 없는 오류가 났어요." });
      setSelB(new Set());
      setSelF(new Map());
      void load(false);
    },
    [load, onToast],
  );
  const finishRef = useRef(finish);
  finishRef.current = finish;
  const runOp = useRef<Op>("restore");

  useEffect(() => {
    let alive = true;
    let unlisten: (() => void) | undefined;
    api
      .onBangjuEvent((ev) => {
        if (!alive) return;
        if (ev.event === "changed" && ev.what === "history") {
          // 방주 창·다른 곳에서 기록이 바뀌었다 → 잠깐 모아서 다시 읽기 (우리 일이 도는 동안은 끝날 때 읽는다)
          if (running.current) return;
          window.clearTimeout(reloadTimer.current);
          reloadTimer.current = window.setTimeout(() => void load(false), 400);
          return;
        }
        if (!ev.job) return;
        if (ev.event === "job.done" || ev.event === "job.failed") {
          if (job.current === ev.job) finishRef.current(runOp.current, ev);
          else ended.current.set(ev.job, ev);
        } else if (ev.event === "job.progress" && job.current === ev.job) {
          setRun((r) => (r ? { ...r, done: ev.done ?? 0, total: ev.total ?? 0, text: ev.text ?? r.text } : r));
        }
      })
      .then((u) => {
        if (alive) unlisten = u;
        else u();
      });
    return () => {
      alive = false;
      unlisten?.();
      window.clearTimeout(reloadTimer.current);
    };
  }, [api, load]);

  const days = list?.retention_days ?? 30;
  const auto = list?.auto_recycle ?? true;

  const rows = useMemo(() => {
    const items = (list?.items ?? []).filter((b) => (view === "all" || b.places[view]) && (!screen || b.screen === screen));
    const key = sort.key;
    if (!key) return items;
    const val = (b: HistoryBatch): string | number => {
      const sp = sumPlaces(shownPlaces(b, view), () => true);
      switch (key) {
        case "created":
          return b.created;
        case "title":
          return b.title;
        case "files":
          return sp.count;
        case "size":
          return sp.size;
        case "place":
          return PLACE_ORDER.findIndex((p) => b.places[p]);
        case "keep":
          return b.age_days;
      }
    };
    const out = [...items].sort((a, b) => compare(val(a), val(b)));
    return sort.desc ? out.reverse() : out;
  }, [list, view, screen, sort]);

  // 기록에 있는 화면만 고를 수 있게 (방주 1.5.0 이하는 screen 이 없어서 칸이 안 나온다)
  const screens = useMemo(() => {
    const all = [...new Set((list?.items ?? []).map((b) => b.screen ?? "").filter(Boolean))].sort((a, b) => compare(a, b));
    return screen && !all.includes(screen) ? [...all, screen] : all;
  }, [list, screen]);
  const pickScreen = (v: string) => {
    // 안 보이게 된 작업이 고른 채로 남아 같이 처리되지 않게
    setSelB(new Set());
    setSelF(new Map());
    setScreen(v);
  };

  const onSort = (k: Col) => setSort((s) => nextSort(s, k, k === "created" || k === "files" || k === "size" || k === "keep"));

  const tally = useCallback(
    (pick: (p: HistoryPlace) => boolean) => {
      let count = 0;
      let size = 0;
      const byId = new Map((list?.items ?? []).map((b) => [b.id, b]));
      for (const id of selB) {
        const b = byId.get(id);
        if (!b) continue;
        const t = sumPlaces(shownPlaces(b, view), pick);
        count += t.count;
        size += t.size;
      }
      for (const f of selF.values()) {
        if (!selB.has(f.batch) && pick(f.place)) {
          count += 1;
          size += f.size;
        }
      }
      return { count, size };
    },
    [list, selB, selF, view],
  );

  const picked = tally(() => true);
  const canRestore = tally(PICK.restore);
  const canRecycle = tally(PICK.recycle);
  const canPurge = tally(PICK.purge);
  const pickedFiles = [...selF.values()].filter((f) => !selB.has(f.batch)).length;

  const toggleOpen = (id: string) => {
    const n = new Set(open);
    if (n.has(id)) n.delete(id);
    else {
      n.add(id);
      if (!files[fileKey(id, view)]) void fetchFiles(id, view);
    }
    setOpen(n);
  };

  // 보기를 바꾸면 펼친 작업의 파일을 그 보기로 다시 읽는다
  useEffect(() => {
    for (const b of openRef.current) if (!files[fileKey(b, view)]) void fetchFiles(b, view);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view]);

  const toggleBatch = (id: string) =>
    setSelB((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  const toggleFile = (f: HistoryItem, batch: string) =>
    setSelF((m) => {
      const n = new Map(m);
      if (n.has(f.id)) n.delete(f.id);
      else n.set(f.id, { ...f, batch });
      return n;
    });

  // 0.10.0: 끌어서 여러 줄 고르기 (작업 줄 b:번호, 펼친 파일 줄 f:번호)
  const pick = useDragPick({
    disabled: !!run,
    isOn: (k) => (k[0] === "b" ? selB.has(k.slice(2)) : selF.has(Number(k.slice(2)))),
    set: (keys, on) => {
      const batches = keys.filter((k) => k[0] === "b").map((k) => k.slice(2));
      const ids = new Set(keys.filter((k) => k[0] === "f").map((k) => Number(k.slice(2))));
      if (batches.length) setSelB((s) => setMany(s, batches, on));
      if (ids.size)
        setSelF((m) => {
          const n = new Map(m);
          if (!on) ids.forEach((id) => n.delete(id));
          else for (const l of Object.values(files)) for (const f of l.items) if (ids.has(f.id)) n.set(f.id, { ...f, batch: l.batch });
          return n;
        });
    },
  });

  const allOn = rows.length > 0 && rows.every((b) => selB.has(b.id));
  const toggleAll = () => setSelB(allOn ? new Set() : new Set(rows.map((b) => b.id)));

  const start = async (op: Op) => {
    setAsk(null);
    const pick = PICK[op];
    const moves = [...selF.values()].filter((f) => !selB.has(f.batch) && pick(f.place)).map((f) => f.id);
    const batches = [...selB];
    running.current = true;
    runOp.current = op;
    setRun({ op, done: 0, total: 0, text: OP[op].doing });
    try {
      const r = await api.bangjuCall<{ job: string }>(OP[op].cmd, {
        moves,
        batches,
        places: view === "all" ? [] : [view],
        // 되돌리기·휴지통으로: 위 확인 창에서 사람이 눌렀다. 영구 삭제: 사람이 Shift+Delete·[영구 삭제]를 눌렀고,
        // 방주가 confirmed 와 상관없이 자기 확인 창을 띄운다 (거기서 [영구 삭제]를 눌러야만 지운다).
        confirmed: true,
      });
      job.current = r.job;
      const early = ended.current.get(r.job);
      if (early) {
        ended.current.delete(r.job);
        finish(op, early);
      }
    } catch (e) {
      running.current = false;
      setRun(null);
      setResult({ op, error: errorText(e) });
    }
  };

  // Delete = 휴지통으로 (모아 확인 창) · Shift+Delete = 영구 삭제 (방주 확인 창). 글 쓰는 칸·창이 떠 있을 때는 안 먹는다.
  const keyRef = useRef<(e: KeyboardEvent) => void>(() => {});
  keyRef.current = (e: KeyboardEvent) => {
    if (e.key !== "Delete" || run || ask || result) return;
    const t = e.target as HTMLElement | null;
    if (t && t.closest("input:not([type=checkbox]), textarea, select, [contenteditable=true]")) return;
    e.preventDefault();
    setMenu(null);
    if (e.shiftKey) {
      if (canPurge.count) void start("purge");
      else if (picked.count) onToast("영구 삭제할 수 있는 건 보관함이나 휴지통에 있는 파일이에요.");
      return;
    }
    if (canRecycle.count) setAsk({ op: "recycle", ...canRecycle });
    else if (canPurge.count) onToast("선택한 파일은 이미 휴지통에 있어요. Shift+Delete로 영구 삭제할 수 있어요.");
    else if (picked.count) onToast("보관함에 있는 파일만 휴지통으로 보낼 수 있어요.");
  };
  useEffect(() => {
    const on = (e: KeyboardEvent) => keyRef.current(e);
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);

  const openMenu = (e: ReactMouseEvent, batch: HistoryBatch, file?: HistoryItem) => {
    e.preventDefault();
    if (run) return;
    if (!selB.has(batch.id) && !(file && selF.has(file.id))) {
      setSelB(new Set(file ? [] : [batch.id]));
      setSelF(new Map(file ? [[file.id, { ...file, batch: batch.id }]] : []));
    }
    setMenu({ x: e.clientX, y: e.clientY, batch, file });
  };
  const doing = (p: Promise<unknown>) => void p.catch((e) => onToast(errorText(e)));
  const copy = (text: string) =>
    void navigator.clipboard
      ?.writeText(text)
      .then(() => onToast("경로를 복사했어요."))
      .catch(() => onToast("경로를 복사하지 못했어요."));
  const menuItems = (batch: HistoryBatch, file?: HistoryItem): MenuItem[] => {
    const many = (n: number) => (n > 1 ? ` (${n.toLocaleString()}개)` : "");
    const items: MenuItem[] = [
      { label: "되돌리기" + many(canRestore.count), disabled: !canRestore.count, onClick: () => setAsk({ op: "restore", ...canRestore }) },
      { label: "휴지통으로 보내기" + many(canRecycle.count), disabled: !canRecycle.count, deleteKey: true, onClick: () => setAsk({ op: "recycle", ...canRecycle }) },
      { label: "영구 삭제…" + many(canPurge.count), disabled: !canPurge.count, danger: true, onClick: () => void start("purge") },
    ];
    const more: MenuItem[] = [];
    if (file) {
      const now = nowAt(file);
      if (now && isViewable(file.name)) more.push({ label: "열기", onClick: () => doing(api.openFile(now)) });
      if (now) more.push({ label: "폴더에서 보기", onClick: () => doing(api.revealPath(now)) });
      if (file.place === "bin") more.push({ label: "윈도우 휴지통 열기", onClick: () => doing(api.openRecycleBin()) });
      more.push({ label: file.registry ? "레지스트리 경로 복사" : "원래 위치 복사", onClick: () => copy(file.src) });
    } else {
      more.push({ label: open.has(batch.id) ? "파일 목록 접기" : "파일 목록 펼치기", onClick: () => toggleOpen(batch.id) });
      if (batch.places.bin) more.push({ label: "윈도우 휴지통 열기", onClick: () => doing(api.openRecycleBin()) });
    }
    more.push({ label: "방주 창에서 기록 열기", onClick: onOpenWindow });
    more[0].separatorBefore = true;
    return [...items, ...more];
  };

  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const held = list ? Object.entries(list.held_by_drive).sort(([a], [b]) => compare(a, b)) : [];

  return (
    <div className="bangju bj-history">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack} disabled={!!run} title="방주 탭 처음으로">
          ← 방주
        </button>
        <div className="section-title bj-hist-title">기록</div>
        <button className="btn small" onClick={() => void load(true)} disabled={loading || !!run} title="실제 파일과 휴지통을 다시 확인해요">
          {loading ? "읽는 중…" : "새로 고침"}
        </button>
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창의 [기록] 화면을 열어요 (기록 지우기는 거기서)">
          방주 창에서 열기
        </button>
      </div>

      {list && (
        <div className="bj-hist-info">
          <b>
            {held.length
              ? "보관함에 있는 파일: " + held.map(([root, size]) => `${root} ${fmtSize(size)}`).join(" · ")
              : "보관함이 비어 있어요."}
          </b>
          {verified > 0 && <span className="muted"> (탐색기·휴지통에서 바뀐 {verified.toLocaleString()}개를 반영했어요)</span>}
          <p className="muted">
            {auto
              ? `지운 파일은 바로 없어지지 않고 각 드라이브의 보관함(${list.quarantine_name} 폴더)에 ${days}일 동안 있다가 자동으로 윈도우 휴지통으로 가요. 그동안은 [되돌리기]로 원래 위치에 돌려놓을 수 있어요.`
              : `지운 파일은 바로 없어지지 않고 각 드라이브의 보관함(${list.quarantine_name} 폴더)에 있어요. [되돌리기]로 원래 위치에 돌려놓을 수 있어요. 보관 기간이 지나도 그대로 둬요(방주 설정에서 바꿀 수 있어요).`}
          </p>
        </div>
      )}

      <div className="bj-hist-bar">
        <label className="check">
          보기:
          <select value={view} onChange={(e) => setView(e.target.value as View)} disabled={!!run}>
            {VIEWS.map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {screens.length > 0 && (
          <label className="check" title="방주의 어느 화면에서 한 일인지. 보관함 폴더도 이 이름 → 날짜 순서로 나뉘어 있어요">
            화면:
            <select value={screen} onChange={(e) => pickScreen(e.target.value)} disabled={!!run}>
              <option value="">모든 화면</option>
              {screens.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
        )}
        {list && list.total_batches > LIST_LIMIT && (
          <span className="muted">
            최근 작업 {LIST_LIMIT}개만 보여요 (전체 {list.total_batches.toLocaleString()}개). 더 오래된 것은 방주 창 [기록]에서 봐요.
          </span>
        )}
      </div>

      <div className="candidate-list bj-hist-list" role="table" aria-label="방주 기록" {...pick}>
        {loading && !list && <div className="empty">방주에서 기록을 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)</div>}
        {error && !list && <div className="empty">{error}</div>}
        {list && rows.length === 0 && <div className="empty">{view === "all" ? "아직 기록이 없어요." : "이 보기에 맞는 기록이 없어요."}</div>}
        {list && rows.length > 0 && (
          <div className="table-inner">
            <div className="candidate head" role="row" style={grid}>
              <input type="checkbox" checked={allOn} onChange={toggleAll} disabled={!!run} title="보이는 작업 모두 선택 / 모두 해제" />
              <HeaderCell label="날짜" sortKey="created" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
              <HeaderCell label="작업 / 파일" sortKey="title" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
              <HeaderCell label="파일 수" sortKey="files" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} align="right" />
              <HeaderCell label="용량" sortKey="size" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} align="right" />
              <HeaderCell label="지금 있는 곳" sortKey="place" sort={sort} onSort={onSort} index={4} onResizeStart={startResize} />
              <HeaderCell label="보관 · 원래 위치" sortKey="keep" sort={sort} onSort={onSort} index={5} onResizeStart={startResize} />
            </div>
            {rows.map((b) => {
              const sp = shownPlaces(b, view);
              const order = PLACE_ORDER.filter((p) => sp[p]);
              const tot = sumPlaces(sp, () => true);
              const k = keepText(b, days, auto);
              const isOpen = open.has(b.id);
              const loaded = files[fileKey(b.id, view)];
              return (
                <Fragment key={b.id}>
                  <div role="row" data-pick={"b:" + b.id} tabIndex={0} aria-expanded={isOpen} style={grid} className={"candidate bj-batch" + (selB.has(b.id) ? " picked" : "")} onClick={() => toggleOpen(b.id)} onContextMenu={(e) => openMenu(e, b)} onKeyDown={(e) => {
                    if (e.key !== "Enter" || e.target !== e.currentTarget) return;
                    e.preventDefault();
                    toggleOpen(b.id);
                  }}>
                    <input
                      type="checkbox"
                      checked={selB.has(b.id)}
                      disabled={!!run}
                      onClick={(e) => e.stopPropagation()}
                      onChange={() => toggleBatch(b.id)}
                      title="이 작업의 (보이는) 파일 모두 선택"
                    />
                    <span className="candidate-num left">{fmtWhen(b.created)}</span>
                    <span className="bj-batch-title" title={b.title}>
                      <span className="bj-caret">{isOpen ? "▾" : "▸"}</span>
                      {b.title}
                    </span>
                    <span className="candidate-num">{tot.count.toLocaleString()}개</span>
                    <span className="candidate-num">{fmtSize(tot.size)}</span>
                    <span className={order.length === 1 ? `pl pl-${order[0]}` : "pl"}>
                      {order.length === 1 ? PLACE_LABEL[order[0]] : order.map((p) => `${PLACE_LABEL[p]} ${sp[p]!.count.toLocaleString()}`).join(" · ")}
                    </span>
                    <span className={"bj-keep" + (k.late ? " late" : "")} title={k.late ? "보관 기간이 지났는데 보관함에 남아 있어요. [휴지통으로]로 직접 보낼 수 있어요." : undefined}>
                      {k.text}
                    </span>
                  </div>
                  {isOpen && (
                    <BatchFiles
                      batch={b}
                      order={order}
                      loaded={loaded}
                      grid={grid}
                      selB={selB}
                      selF={selF}
                      disabled={!!run}
                      onToggle={toggleFile}
                      onMenu={(e, f) => openMenu(e, b, f)}
                      onMore={() => void fetchFiles(b.id, view, loaded ? loaded.items.length : 0)}
                    />
                  )}
                </Fragment>
              );
            })}
          </div>
        )}
      </div>

      <div className="bj-hist-actions">
        <button className="btn primary" disabled={!!run || !canRestore.count} onClick={() => setAsk({ op: "restore", ...canRestore })} title="선택한 작업이나 파일을 원래 위치로 돌려놓아요">
          되돌리기{canRestore.count ? ` (${canRestore.count.toLocaleString()})` : ""}
        </button>
        <button className="btn" disabled={!!run || !canRecycle.count} onClick={() => setAsk({ op: "recycle", ...canRecycle })} title="선택한 것 중 보관함에 있는 파일을 바로 윈도우 휴지통으로 보내요 (Delete)">
          휴지통으로{canRecycle.count ? ` (${canRecycle.count.toLocaleString()})` : ""}
        </button>
        <button
          className="btn danger"
          disabled={!!run || !canPurge.count}
          onClick={() => void start("purge")}
          title="선택한 것 중 보관함·휴지통에 있는 파일을 영구 삭제해요 (Shift+Delete). 방주가 확인 창을 띄우고, 거기서 [영구 삭제]를 눌러야만 지워요"
        >
          영구 삭제{canPurge.count ? ` (${canPurge.count.toLocaleString()})` : ""}
        </button>
        <span className="muted bj-picked">
          {selB.size || pickedFiles
            ? `선택: ${[selB.size ? `작업 ${selB.size.toLocaleString()}개` : "", `파일 ${picked.count.toLocaleString()}개`].filter(Boolean).join(" · ")} (${fmtSize(picked.size)})`
            : "작업을 클릭하면 파일이 펼쳐져요. 체크하거나 드래그해서 선택하세요."}
        </span>
      </div>
      <p className="muted bj-hist-foot">
        Delete = 휴지통으로 · Shift+Delete = 영구 삭제(방주 확인 창이 떠요) · 오른쪽 클릭 = 메뉴. 기록에서 지우기는 방주 창 [기록]에서 해요.{" "}
        <button className="link-btn inline" onClick={onOpenWindow}>
          방주 창에서 열기
        </button>
      </p>

      {menu && !run && <ContextMenu x={menu.x} y={menu.y} title={menu.file?.name ?? menu.batch.title} items={menuItems(menu.batch, menu.file)} onClose={() => setMenu(null)} />}

      {run && (
        <div className="modal-backdrop">
          <div className="modal small" role="dialog" aria-label={OP[run.op].title}>
            <h3>{OP[run.op].title}</h3>
            <p>{run.text || OP[run.op].doing}</p>
            <div className="bj-progress">
              <div className={"bj-progress-bar" + (run.total ? "" : " busy")} style={run.total ? { width: `${Math.min(100, (run.done / run.total) * 100)}%` } : undefined} />
            </div>
            <p className="muted">
              {run.op === "purge"
                ? "방주가 띄운 '영구 삭제' 창에서 [영구 삭제]나 [취소]를 눌러 주세요. 창이 안 보이면 작업 표시줄의 방주를 눌러 보세요."
                : run.total
                  ? `${run.done.toLocaleString()} / ${run.total.toLocaleString()}`
                  : "방주가 하는 중이에요. 중간에 멈출 수는 없어요."}
            </p>
          </div>
        </div>
      )}

      {ask && (
        <ConfirmDialog
          op={ask.op}
          count={ask.count}
          size={ask.size}
          onCancel={() => setAsk(null)}
          onConfirm={() => void start(ask.op)}
        />
      )}

      {result && (
        <ResultDialog
          result={result}
          onClose={() => {
            if (result.res && !result.error) onToast(resultLine(result));
            setResult(null);
          }}
        />
      )}
    </div>
  );
}

function BatchFiles({
  batch,
  order,
  loaded,
  grid,
  selB,
  selF,
  disabled,
  onToggle,
  onMenu,
  onMore,
}: {
  batch: HistoryBatch;
  order: HistoryPlace[];
  loaded: Loaded | undefined;
  grid: CSSProperties;
  selB: Set<string>;
  selF: Map<number, Picked>;
  disabled: boolean;
  onToggle: (f: HistoryItem, batch: string) => void;
  onMenu: (e: ReactMouseEvent, f: HistoryItem) => void;
  onMore: () => void;
}) {
  if (!loaded || (loaded.loading && loaded.items.length === 0)) return <div className="bj-files-note">파일을 읽는 중…</div>;
  if (loaded.error && loaded.items.length === 0) return <div className="bj-files-note error-text">{loaded.error}</div>;
  const inBatch = selB.has(batch.id);
  return (
    <>
      {order.map((p) => {
        const fs = loaded.items.filter((f) => f.place === p);
        if (!fs.length) return null;
        return (
          <Fragment key={p}>
            <div className="bj-place-head" style={{ paddingLeft: 36 }}>
              <b className={`pl pl-${p}`}>
                {PLACE_LABEL[p]} ({(batch.places[p]?.count ?? fs.length).toLocaleString()}개)
              </b>
              <span className="muted"> — {PLACE_HINT[p]}</span>
            </div>
            {fs.map((f) => (
              <div key={f.id} role="row" data-pick={"f:" + f.id} tabIndex={0} style={grid} className={"candidate bj-file" + (inBatch || selF.has(f.id) ? " picked" : "")} onContextMenu={(e) => onMenu(e, f)}>
                <input
                  type="checkbox"
                  checked={inBatch || selF.has(f.id)}
                  disabled={disabled || inBatch}
                  onChange={() => onToggle(f, batch.id)}
                  title={inBatch ? "작업 전체를 선택했어요" : "이 파일 선택"}
                />
                <span />
                <span className="bj-file-name" title={`원래 위치: ${f.src}\n${f.place === "moved_out" || f.place === "renamed" ? "옮긴 곳" : "보관함"}: ${f.dst}${f.note ? "\n" + f.note : ""}`}>
                  {f.name}
                  {f.place === "held" && f.keep && <span className="muted"> (휴지통에서 꺼냄)</span>}
                </span>
                <span />
                <span className="candidate-num">{f.registry ? "" : fmtSize(f.size)}</span>
                <span className={`pl pl-${f.place}`}>{PLACE_LABEL[f.place]}</span>
                <span className="candidate-path">
                  <MiddleEllipsis text={fileWhere(f)} />
                </span>
              </div>
            ))}
          </Fragment>
        );
      })}
      {loaded.items.length < loaded.total && (
        <button className="link-btn bj-more" onClick={onMore} disabled={loaded.loading}>
          {loaded.loading ? "읽는 중…" : `파일 ${(loaded.total - loaded.items.length).toLocaleString()}개 더 보기`}
        </button>
      )}
    </>
  );
}

/** 지금 디스크에 있는 자리 (휴지통·영구 삭제·레지스트리는 없음). */
function nowAt(f: HistoryItem): string {
  if (f.registry) return "";
  if (f.place === "held" || f.place === "moved_out" || f.place === "renamed") return f.dst;
  return f.place === "restored" ? f.src : "";
}

function fileWhere(f: HistoryItem): string {
  if (f.registry) return f.src + (f.extra ? ` → ${f.extra}` : "");
  const dir = (p: string) => p.slice(0, Math.max(p.lastIndexOf("\\"), p.lastIndexOf("/")));
  const base = (p: string) => p.slice(Math.max(p.lastIndexOf("\\"), p.lastIndexOf("/")) + 1);
  if (f.place === "moved_out") return `→ ${dir(f.dst)}`;
  if (f.place === "renamed") return `원래 이름: ${base(f.src)}  ·  ${dir(f.src)}`;
  return f.src;
}

function ConfirmDialog({ op, count, size, onCancel, onConfirm }: { op: Op; count: number; size: number; onCancel: () => void; onConfirm: () => void }) {
  const yes = useRef<HTMLButtonElement>(null);
  useEffect(() => yes.current?.focus(), []);
  return (
    <div className="modal-backdrop" onMouseDown={onCancel}>
      <div
        className="modal small"
        role="dialog"
        aria-label={OP[op].title}
        onMouseDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            onCancel();
          }
        }}
      >
        <h3>{OP[op].title}</h3>
        {op === "restore" ? (
          <>
            <p>
              파일 {count.toLocaleString()}개({fmtSize(size)})를 원래 위치로 되돌릴까요?
            </p>
            <p className="muted">원래 위치에 같은 이름의 파일이 생겼으면 이름 뒤에 (1)을 붙여 되돌려요.</p>
          </>
        ) : (
          <>
            <p>
              보관함의 파일 {count.toLocaleString()}개({fmtSize(size)})를 지금 윈도우 휴지통으로 보낼까요?
            </p>
            <p className="muted">휴지통에서는 [복원]으로 꺼낼 수 있어요. 꺼내면 보관함으로 돌아와요.</p>
            <p className="muted">
              휴지통에 들어가지 않는 큰 파일이면 윈도우가 '영구 삭제' 경고를 띄워요. 그때 [아니요]를 누르면 그 파일은 보관함에 그대로 남아요.
            </p>
          </>
        )}
        <div className="modal-actions">
          <button className="btn ghost" onClick={onCancel}>
            취소
          </button>
          <button ref={yes} className="btn primary" onClick={onConfirm}>
            {op === "restore" ? "되돌리기" : "휴지통으로"}
          </button>
        </div>
      </div>
    </div>
  );
}

function resultLine(r: Result): string {
  if (!r.res) return r.error ?? "";
  const { ok, bytes } = r.res;
  if (r.op === "purge" && r.res.declined) return r.res.why ?? "취소해서 아무것도 지우지 않았어요.";
  return r.op === "restore"
    ? `파일 ${ok.toLocaleString()}개(${fmtSize(bytes)})를 원래 위치로 되돌렸어요.`
    : r.op === "purge"
      ? `파일 ${ok.toLocaleString()}개(${fmtSize(bytes)})를 영구 삭제했어요.`
      : `파일 ${ok.toLocaleString()}개(${fmtSize(bytes)})를 휴지통으로 보냈어요.`;
}

function ResultDialog({ result, onClose }: { result: Result; onClose: () => void }) {
  const ok = useRef<HTMLButtonElement>(null);
  useEffect(() => ok.current?.focus(), []);
  const r = result.res;
  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <div
        className="modal"
        role="dialog"
        aria-label={OP[result.op].done}
        onMouseDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape" || e.key === "Enter") {
            e.stopPropagation();
            onClose();
          }
        }}
      >
        <h3>{result.error ? OP[result.op].title : OP[result.op].done}</h3>
        {result.error ? (
          <p className="bj-pre">{result.error}</p>
        ) : (
          r && (
            <div className="bj-result">
              <p>{resultLine(result)}</p>
              {r.notes.length > 0 && (
                <ul>
                  {r.notes.slice(0, 10).map((n, i) => (
                    <li key={i}>{n.why}</li>
                  ))}
                  {r.notes_count > 10 && <li className="muted">… 그 밖에 {(r.notes_count - 10).toLocaleString()}개</li>}
                </ul>
              )}
              {r.failed.length > 0 && (
                <>
                  <p>
                    {result.op === "restore" ? "되돌리지" : result.op === "purge" ? "지우지" : "보내지"} 못한 파일 {r.failed_count.toLocaleString()}개:
                  </p>
                  <ul>
                    {r.failed.slice(0, 15).map((f, i) => (
                      <li key={i}>
                        <span className="bj-path">{f.path}</span>
                        <br />
                        <span className="muted">{f.why}</span>
                      </li>
                    ))}
                    {r.failed_count > 15 && <li className="muted">… 그 밖에 {(r.failed_count - 15).toLocaleString()}개</li>}
                  </ul>
                </>
              )}
            </div>
          )
        )}
        <div className="modal-actions">
          <button ref={ok} className="btn primary" onClick={onClose}>
            확인
          </button>
        </div>
      </div>
    </div>
  );
}
