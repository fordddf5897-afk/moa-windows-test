// 0.23.0: 모아 in 의 방주 [게임 관리] (방주 1.23.0 의 games.* 주문, 방주 창 [게임 관리]와 같은 core/gamelib.py · gamejob.py · gameremove.py).
// - 게임 폴더를 정하고 [게임 찾기] → 게임 목록 · 압축파일 ↔ 풀린 폴더 · 같은 게임 두 벌 · 압축 보관한 게임 (GameLists.tsx)
// - 게임 목록·정보 찾기·압축 보관·풀기는 App 이 게임 탭과 같이 갖고 있는 것을 쓴다 (GameHub)
// - 지우기는 보관함으로 옮기기다. 옮긴 자리에서 바로 되돌릴 수 있고, [기록]에도 남는다.
// 찾거나 옮기는 동안 다른 화면에 갔다 와도 이어서 보인다 (lib/finder.ts).

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { takeDrops } from "../lib/dropTarget";
import { Finder, useFinder } from "../lib/finder";
import { baseName, packedLines, removedText, splitRemove, zipDoneText, zipLines } from "../lib/gameManage";
import { useSideButtons } from "../lib/stops";
import type { AppView, BangjuGame, BangjuGameList, GameBackups, GameCompare, GameOptions, GameRemoveRow, GameScanDone, GamesRemoved, ZipHoldDone, ZipRow } from "../lib/types";
import { fmtSize, fmtWhen } from "./BangjuHistory";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { GamesPage, PackedPage, TwinsPage, ZipsPage, type GameActs } from "./GameLists";
import { useBangjuJob } from "./GameTools";
import { ChevronIcon, CloseIcon, FolderIcon } from "./Icons";
import { Modal } from "./Modal";
import type { Look } from "./ProgramsView";
import { MiddleEllipsis } from "./Table";

const num = (n: number) => n.toLocaleString();
type Page = "games" | "zips" | "twins" | "packed";
interface Done {
  text: [string, string];
  batches: string[];
  failed: { path: string; why: string }[];
  failed_count: number;
  /** 세이브를 백업해 둔 폴더 */
  folder?: string;
}

const scanner = new Finder<{ name: string }, GameScanDone>("games.scan", "게임 찾기");
const holder = new Finder<never, ZipHoldDone & { items?: never[] }>("games.hold_archives", "옮기기");
const remover = new Finder<never, GamesRemoved & { items?: never[] }>("games.remove_many", "지우기");
/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로. */
const kept = { page: "games" as Page, fold: null as boolean | null, cmp: null as GameCompare | null, done: null as Done | null, cur: {} as Partial<Record<Page, string | null>> };
let onScreen = false;
export const gamesOnScreen = () => onScreen;
/** 이 화면에서 시작한 게임 찾기가 아직 도는지 (게임 탭의 [게임 찾기]는 따로 알린다) */
export const gameScanOn = () => scanner.get().state === "run";

/** App 이 게임 탭과 같이 쓰는 것. */
export interface GameHub {
  list: BangjuGameList | null;
  /** 정보 찾기처럼 App 이 하고 있는 일 ("방주가 …하는 중") */
  busy: string | null;
  finding: boolean;
  /** 모아의 게임 폴더 (게임 찾기에서 같이 본다) */
  extra: string[];
  /** 방주에서 다시 받기. true 면 방주가 꺼져 있을 때 켠다 */
  reload: (start: boolean) => Promise<void>;
  appOf: (g: BangjuGame) => AppView | undefined;
  play: (g: BangjuGame) => void;
  info: (g: BangjuGame) => void;
  archive: (g: BangjuGame) => void;
  unpack: (g: BangjuGame) => void;
  pickWork: (g: BangjuGame) => void;
  findInfo: (paths?: string[]) => void;
  showLog: () => void;
  setupInfo: () => void;
  remove: (g: BangjuGame) => void;
  notGame: (gs: BangjuGame[]) => Promise<void>;
  /** 게임 폴더를 옮겼거나(그 폴더들) 되돌렸을 때([]) 모아의 앱 목록도 맞춘다 */
  moved: (folders: string[]) => void;
  unsure: () => void;
  pack: () => void;
}

interface Props {
  api: Api;
  hub: GameHub;
  /** ← 에 적는 말 (게임 탭에서 왔으면 그 탭) */
  backTo: string;
  onBack: () => void;
  onOpenWindow: () => void;
  onHistory: () => void;
  onTraces: (look: Look) => void;
  onToast: (msg: string) => void;
}

export function GamesView({ api, hub, backTo, onBack, onOpenWindow, onHistory, onTraces, onToast }: Props) {
  const scan = useFinder(scanner);
  const hold = useFinder(holder);
  const gone = useFinder(remover);
  const [page, setPage] = useState(kept.page);
  const [opts, setOpts] = useState<GameOptions | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cmp, setCmp] = useState(kept.cmp);
  const [fold, setFold] = useState(kept.fold ?? true);
  const [done, setDone] = useState(kept.done);
  const [cur, setCur] = useState(kept.cur);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [many, setMany] = useState<{ rows: GameRemoveRow[]; dir: string; keep: Map<string, string> } | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  /** 여기서 바로 하는 짧은 일 (되돌리기 · 세이브 백업 · 압축본 지우기) */
  const [work, setWork] = useState<{ done: number; total: number; text: string } | null>(null);
  const run = useBangjuJob(api);
  const alive = useRef(true);
  useEffect(() => void Object.assign(kept, { page, cmp, done, cur }), [page, cmp, done, cur]);

  const list = hub.list;
  const moving = hold.state === "run" ? hold : gone.state === "run" ? gone : work;
  const scanning = scan.state === "run";
  const busy = !!moving || scanning;
  const doing = (fn: () => Promise<unknown>) => void fn().catch((e) => onToast(errorText(e)));

  // ---------- 읽기 ----------
  const loadCompare = useCallback(async () => {
    const get = (offset: number, id?: string) => api.bangjuCall<GameCompare>("games.compare", id ? { offset, scan: id } : {});
    try {
      let c = await get(0);
      while (c.next) {
        const more = await get(c.next, c.scan);
        c = { ...c, archives: [...c.archives, ...more.archives], next: more.next };
      }
      if (alive.current) setCmp(c.scan ? c : null);
    } catch (e) {
      if (alive.current) onToast(errorText(e));
    }
  }, [api, onToast]);
  const load = useCallback(async () => {
    try {
      const o = await api.bangjuCall<GameOptions>("games.options");
      if (!alive.current) return;
      setOpts(o);
      setError(null);
      if (kept.fold === null) setFold(o.folders.length > 0);
      await loadCompare();
    } catch (e) {
      if (alive.current) setError(errorText(e));
    }
  }, [api, loadCompare]);
  const live = useRef({ hub, load });
  live.current = { hub, load };
  useEffect(() => {
    alive.current = true;
    onScreen = true;
    void live.current.hub.reload(true).then(() => (alive.current ? live.current.load() : undefined));
    let off: (() => void) | undefined;
    let t = 0;
    // 방주 창이나 다른 화면에서 게임이 바뀌거나 [기록]에서 되돌리면 (게임 목록은 App 이 받는다)
    void api
      .onBangjuEvent((ev) => {
        if (ev.event !== "changed" || (ev.what !== "games" && ev.what !== "history")) return;
        clearTimeout(t);
        t = window.setTimeout(() => void live.current.load(), 400);
      })
      .then((u) => (alive.current ? (off = u) : u()));
    // 보는 동안 방주가 (5분 쉬면) 꺼지지 않게 — 꺼지면 비교해 둔 것을 잊는다
    const ping = window.setInterval(() => void api.bangjuStatus().then((s) => s.connected && api.bangjuCall("ping")).catch(() => {}), 120_000);
    return () => {
      alive.current = false;
      onScreen = false;
      clearTimeout(t);
      clearInterval(ping);
      off?.();
    };
  }, [api]);

  // ---------- 게임 폴더 ----------
  const folders = opts?.folders ?? [];
  const saveFolders = async (paths: string[]) => {
    try {
      const o = await api.bangjuCall<GameOptions>("games.folders", { folders: paths });
      if (alive.current) setOpts(o);
    } catch (e) {
      onToast(errorText(e));
    }
  };
  const low = (p: string) => p.replace(/[\\/]+$/, "").toLowerCase();
  const addFolders = (paths: string[]) => {
    if (!opts) return;
    const have = new Set(folders.map((f) => low(f.path)));
    const fresh = paths.filter((p) => !have.has(low(p)));
    if (!fresh.length) return onToast("이미 들어 있는 폴더예요.");
    foldTo(false);
    void saveFolders([...folders.map((f) => f.path), ...fresh]);
  };
  const dropFolder = (path: string) => void saveFolders(folders.filter((f) => f.path !== path).map((f) => f.path));
  const foldTo = (v: boolean) => setFold((kept.fold = v));
  const adder = useRef(addFolders);
  adder.current = addFolders;
  useEffect(
    () =>
      takeDrops({
        title: "여기에 놓으면 게임 폴더에 들어가요",
        hint: "게임을 모아 둔 폴더를 넣어 주세요",
        onDrop: (paths) =>
          void api
            .bangjuCall<{ rows: { path: string; dir: boolean }[] }>("rename.collect", { paths: paths.slice(0, 50) })
            .then((r) => {
              const dirs = r.rows.filter((x) => x.dir).map((x) => x.path);
              if (dirs.length < paths.length) onToast("폴더만 넣을 수 있어요.");
              if (dirs.length) adder.current(dirs);
            })
            .catch((e) => onToast(errorText(e))),
      }),
    [api, onToast],
  );

  // ---------- 게임 찾기 ----------
  const startScan = () => {
    setDone(null);
    void scanner.start(api, { full: true, extra: hub.extra }, "게임 폴더를 살펴보는 중…");
  };
  useEffect(() => {
    if (!scan.result) return;
    const r = scan.result;
    scanner.clear();
    void hub.reload(false);
    void loadCompare();
    const lost = r.missing_roots.length ? ` 찾을 수 없는 폴더 ${num(r.missing_roots.length)}개는 빼고 봤어요.` : "";
    onToast(`게임 ${num(r.total_items ?? r.items?.length ?? 0)}개를 찾았어요.${lost}`);
    // 끝났을 때 한 번
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scan.result]);

  // ---------- 옮기기 · 되돌리기 ----------
  useEffect(() => {
    for (const [f, now] of [[holder, hold], [remover, gone]] as const) {
      if (now.state === "run" || (!now.result && !now.error)) continue;
      if (now.error) onToast(now.code === "cancelled" ? "중지했어요. 그때까지 옮긴 것은 [기록]에서 되돌릴 수 있어요." : now.error);
      else if (f === holder) {
        const r = hold.result!;
        setDone({ text: zipDoneText(r, fmtSize), batches: r.batch ? [r.batch] : [], failed: r.failed, failed_count: r.failed_count });
      } else {
        const r = gone.result!;
        setDone({ text: removedText(r, fmtSize), batches: r.batches, failed: r.failed, failed_count: r.failed_count, folder: r.saves ? r.backup_dir : undefined });
        if (r.moved.length) hub.moved(r.moved);
      }
      f.clear();
      void hub.reload(false);
      void loadCompare();
    }
    // 끝났을 때 한 번
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hold, gone]);
  const undo = async () => {
    if (!done?.batches.length || busy) return;
    setWork({ done: 0, total: 0, text: "되돌리는 중…" });
    try {
      const ev = await run("history.restore", { batches: done.batches, confirmed: true }, (p) => alive.current && setWork({ done: p.done, total: p.total, text: "되돌리는 중…" }));
      if (!alive.current) return;
      if (ev.event === "job.failed") return onToast(ev.error?.message ?? "되돌리지 못했어요.");
      const r = ev.result as { ok: number; failed_count: number };
      setDone(null);
      onToast(r.failed_count ? `${num(r.ok)}개를 되돌렸고, ${num(r.failed_count)}개는 되돌리지 못했어요. [기록]에서 확인해 주세요.` : "지우기 전으로 되돌렸어요.");
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) setWork(null);
      hub.moved([]);
      void hub.reload(false);
      void loadCompare();
    }
  };

  /** 여러 개(또는 두 벌에서 한쪽) 지우기 전에: 지울 수 있는지 방주에 먼저 묻는다 */
  const askMany = async (items: { path: string; keep?: string }[]) => {
    try {
      const r = await api.bangjuCall<{ items: GameRemoveRow[]; backup_dir: string }>("games.remove_info", { paths: items.map((x) => x.path) });
      if (!alive.current) return;
      setMany({ rows: r.items, dir: r.backup_dir, keep: new Map(items.flatMap((x) => (x.keep ? [[low(x.path), x.keep] as const] : []))) });
    } catch (e) {
      onToast(errorText(e));
    }
  };
  const goMany = (rows: GameRemoveRow[], backup: boolean, shortcuts: boolean) => {
    const keep = many?.keep;
    setMany(null);
    setDone(null);
    const items = rows.map((r) => ({ path: r.path, ...(keep?.has(low(r.path)) ? { keep: keep.get(low(r.path)) } : {}) }));
    void remover.start(api, { items, backup, shortcuts, confirmed: true }, "지워도 되는 게임인지 보는 중…");
  };
  const askZips = (rows: ZipRow[]) => {
    if (!cmp || !rows.length) return;
    const danger = rows.some((r) => r.status === "partial" || r.status === "none");
    setAsk({
      title: "압축파일 지우기",
      lines: zipLines(rows, fmtSize),
      confirmText: danger ? "그래도 옮기기" : "보관함으로 옮기기",
      careful: danger,
      onConfirm: () => {
        setDone(null);
        void holder.start(api, { scan: cmp.scan, items: rows.map((r) => r.n), danger, confirmed: true }, "풀린 폴더가 그대로인지 확인하는 중…");
      },
    });
  };
  /** 압축본은 하나씩 부탁한다 (games.remove what: archive) */
  const askPacked = (gs: BangjuGame[]) =>
    setAsk({
      title: "압축본 지우기",
      lines: packedLines(gs, fmtSize),
      confirmText: "보관함으로 옮기기",
      careful: gs.some((g) => g.state === "archived"),
      onConfirm: () =>
        void (async () => {
          const end: Done = { text: ["", ""], batches: [], failed: [], failed_count: 0 };
          let bytes = 0;
          setDone(null);
          for (const [i, g] of gs.entries()) {
            if (!alive.current) return;
            setWork({ done: i, total: gs.length, text: `압축본을 보관함으로 옮기는 중… ${num(i + 1)} / ${num(gs.length)}` });
            try {
              const ev = await run("games.remove", { path: g.path, what: "archive", confirmed: true }, () => {});
              const r = ev.result as { moved: boolean; bytes: number; batch: string; failed: { path: string; why: string }[] } | undefined;
              if (ev.event === "job.done" && r?.moved) {
                end.batches.push(r.batch);
                bytes += r.bytes;
              } else end.failed.push({ path: g.archive!.archive, why: r?.failed[0]?.why ?? ev.error?.message ?? "옮기지 못했어요" });
            } catch (e) {
              end.failed.push({ path: g.archive!.archive, why: errorText(e) });
            }
          }
          if (!alive.current) return;
          end.failed_count = end.failed.length;
          end.text = [end.batches.length ? `압축본 ${num(end.batches.length)}개(${fmtSize(bytes)})를 보관함으로 옮겼어요.` : "아무것도 옮기지 않았어요.", end.failed_count ? `못 옮긴 것 ${num(end.failed_count)}개.` : ""];
          setWork(null);
          setDone(end);
          void hub.reload(false);
        })(),
    });

  const backup = async (gs: BangjuGame[]) => {
    setDone(null);
    setWork({ done: 0, total: gs.length, text: "세이브를 백업하는 중…" });
    try {
      const ev = await run("games.backup", { paths: gs.map((g) => g.path), confirmed: true }, (p) => alive.current && setWork({ done: p.done, total: p.total, text: p.text || "세이브를 백업하는 중…" }));
      if (!alive.current) return;
      if (ev.event === "job.failed") return onToast(ev.error?.message ?? "백업하지 못했어요.");
      const r = ev.result as GameBackups;
      const ok = r.items.filter((x) => x.zip);
      const bad = r.items.filter((x) => !x.zip);
      if (!ok.length && gs.length === 1) return onToast(`백업하지 못했어요. ${bad[0]?.why ?? ""}`);
      setDone({
        text: [ok.length ? `세이브 ${num(ok.reduce((a, x) => a + x.saves, 0))}개를 백업했어요.` : "백업한 세이브가 없어요.", bad.length ? `백업하지 못한 게임 ${num(bad.length)}개.` : ""],
        batches: [],
        failed: bad.map((x) => ({ path: x.path, why: x.why })),
        failed_count: bad.length,
        folder: ok.length ? r.dir : undefined,
      });
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) setWork(null);
    }
  };

  const pickDir = async () => {
    const p = await api.pickFolder("압축본을 둘 폴더 선택");
    if (!p) return;
    await api.bangjuCall("games.archive_dir", { path: p });
    await hub.reload(false);
  };

  const acts: GameActs = {
    api,
    busy: busy || !!(hub.busy && !hub.finding),
    finding: hub.finding,
    infoOn: !!list?.info?.on,
    appOf: hub.appOf,
    open: (p) => doing(() => api.revealPath(p)),
    copy: (text) =>
      void navigator.clipboard
        ?.writeText(text)
        .then(() => onToast("경로를 복사했어요."))
        .catch(() => onToast("경로를 복사하지 못했어요.")),
    play: hub.play,
    info: hub.info,
    archive: hub.archive,
    unpack: hub.unpack,
    pickWork: hub.pickWork,
    findInfo: (gs) => hub.findInfo(gs.map((g) => g.path)),
    backup: (gs) => void backup(gs),
    traces: (g) => doing(async () => onTraces(await api.bangjuCall<Look>("games.trace_names", { path: g.path }))),
    notGame: (gs) =>
      setAsk({
        title: "게임이 아니에요",
        lines: [gs.length > 1 ? `선택한 ${num(gs.length)}개를 게임 목록에서 뺄까요?` : `'${gs[0].name}'을(를) 게임 목록에서 뺄까요?`, "파일은 그대로 있어요. [뺀 폴더 보기]에서 다시 넣을 수 있어요."],
        confirmText: "목록에서 빼기",
        onConfirm: () => void hub.notGame(gs),
      }),
    remove: (gs) => (gs.length === 1 ? hub.remove(gs[0]) : void askMany(gs)),
    removeTwins: (items) => void askMany(items),
    holdZips: askZips,
    dropPacked: askPacked,
    go: (to, key) => {
      setCur((c) => ({ ...c, [to]: key }));
      setPage(to);
    },
  };

  const layer = !!ask || !!many || !!menu;
  useSideButtons((d) => {
    if (layer || d > 0) return false;
    onBack();
  });

  // ---------- 화면 ----------
  const games = list?.games ?? [];
  const left = useMemo(() => done?.failed.map((f) => f.path) ?? [], [done]);
  const pages: { key: Page; label: string; n: number | null }[] = [
    { key: "games", label: "게임 목록", n: list ? games.filter((g) => g.state !== "archived").length : null },
    { key: "zips", label: "압축파일 ↔ 풀린 폴더", n: cmp ? cmp.archives.filter((a) => a.game).length : null },
    { key: "twins", label: "같은 게임 두 벌", n: cmp ? cmp.pairs.length : null },
    { key: "packed", label: "압축 보관", n: list ? games.filter((g) => g.archive).length : null },
  ];
  const out = (list?.not_games?.length ?? 0) + (list?.unsure_count ?? 0);
  const curOf = (p: Page) => ({ cur: cur[p] ?? null, onCur: (k: string | null) => setCur((c) => ({ ...c, [p]: k })) });
  const bar = (p: { done: number; total: number }) => (
    <div className="bj-progress">
      <div className={"bj-progress-bar" + (p.total ? "" : " busy")} style={p.total ? { width: `${Math.min(100, (p.done / p.total) * 100)}%` } : undefined} />
    </div>
  );
  const none = (
    <div className="empty rn-empty jk-start">
      <b>[게임 찾기]를 누르면 비교해서 보여 줘요.</b>
      <span>{page === "zips" ? "게임 폴더 안의 압축파일이 이미 풀려 있는지 하나씩 맞춰 봐요." : "거의 같은 게임 폴더가 두 개 있는지 찾아요."} 읽기만 하고 아무것도 바꾸지 않아요.</span>
    </div>
  );

  return (
    <div className="bangju us tk pg gm">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack}>
          ← {backTo}
        </button>
        <div className="section-title bj-hist-title">게임 관리</div>
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창에서는 AI에게 묻기를 쓸 수 있어요. 게임 폴더와 목록은 함께 써요">
          방주 창에서 열기
        </button>
      </div>

      <section className="gm-top">
        <div className="gm-bar">
          <button className="rl-fold" aria-expanded={!fold} onClick={() => foldTo(!fold)}>
            <ChevronIcon className={"uw-arrow" + (fold ? "" : " on")} width={12} height={12} />
            <b>게임 폴더</b>
            <span className="muted">{opts ? `${num(folders.length)}개` : ""}</span>
          </button>
          <span className="muted gm-when">{list?.scanned ? `마지막으로 찾은 때 ${fmtWhen(list.scanned)}` : ""}</span>
          <button className="btn small" disabled={!opts || busy} onClick={() => doing(async () => {
            const p = await api.pickFolder("게임을 모아 둔 폴더 선택");
            if (p) adder.current([p]);
          })}>
            폴더 추가…
          </button>
          <button className="btn small primary" disabled={!opts || busy || !!hub.busy || (!folders.length && !hub.extra.length)} onClick={startScan} title="게임 폴더에서 게임을 찾고, 압축파일과 두 벌 있는 게임도 비교해요. 읽기만 해요">
            게임 찾기
          </button>
        </div>
        {!fold && opts && (
          <>
            {folders.length > 0 && (
              <ul className="jk-folders rl-folders gm-folders">
                {folders.map((f) => (
                  <li
                    key={f.path}
                    tabIndex={0}
                    title={f.there ? f.path : `${f.path}\n지금은 찾을 수 없는 폴더예요 (연결하지 않은 드라이브일 수 있어요)`}
                    className={f.there ? undefined : "gone"}
                    onKeyDown={(e) => e.key === "Delete" && !busy && (e.preventDefault(), e.stopPropagation(), dropFolder(f.path))}
                    onContextMenu={(e) => {
                      e.preventDefault();
                      setMenu({
                        x: e.clientX,
                        y: e.clientY,
                        title: baseName(f.path),
                        items: [
                          { label: "폴더 열기", onClick: () => acts.open(f.path) },
                          { label: "경로 복사", onClick: () => acts.copy(f.path) },
                          { label: "게임 폴더에서 빼기", separatorBefore: true, deleteKey: true, disabled: busy, onClick: () => dropFolder(f.path) },
                        ],
                      });
                    }}
                  >
                    <FolderIcon width={15} height={15} />
                    <MiddleEllipsis text={f.path} tail={24} />
                    {!f.there && <em>찾을 수 없어요</em>}
                    <button className="icon-btn small" aria-label={`${baseName(f.path)} 빼기`} title="빼기 (Delete)" disabled={busy} onClick={() => dropFolder(f.path)}>
                      <CloseIcon width={11} height={11} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <p className="muted gm-hint">
              {folders.length ? "" : "게임을 모아 둔 폴더를 넣어 주세요. 끌어다 놓아도 돼요. "}
              {hub.extra.length > 0 && `모아 설정에 넣은 게임 폴더 ${num(hub.extra.length)}개도 같이 찾아요. `}
              {folders.length > 0 && "여기서 빼도 폴더와 게임은 그대로예요."}
            </p>
          </>
        )}
      </section>

      {error && (
        <div className="fv-warn">
          {error}
          <button className="btn small" onClick={() => void load()}>
            다시 읽기
          </button>
        </div>
      )}
      {scan.error && !scanning && <div className="fv-warn">{scan.error}</div>}
      {(scanning || moving) && (
        <div className="jk-scan" role="status">
          <span title={(moving ?? scan).text}>{(moving ?? scan).text}</span>
          {scanning && (
            <button className="btn small" disabled={!scan.job || scan.stopping} onClick={() => scanner.stop(api)}>
              중지
            </button>
          )}
          {[holder, remover].map(
            (f) =>
              f.get().state === "run" && (
                <button key={f.cmd} className="btn small" disabled={!f.get().job || f.get().stopping} onClick={() => f.stop(api)}>
                  중지
                </button>
              ),
          )}
          {bar(moving ?? scan)}
        </div>
      )}
      {done && (
        <div className={"rn-done tk-done" + (done.failed_count ? " warn" : "")} role="status">
          <span>
            <b>{done.text[0]}</b> {done.text[1]}
          </span>
          {done.batches.length > 0 && (
            <button className="btn small" disabled={busy} onClick={() => void undo()}>
              되돌리기
            </button>
          )}
          {done.folder && (
            <button className="btn small" onClick={() => acts.open(done.folder!)}>
              백업 폴더 열기
            </button>
          )}
          {done.batches.length > 0 && (
            <button className="link-btn inline" onClick={onHistory}>
              기록 보기
            </button>
          )}
          <button className="icon-btn small" aria-label="닫기" title="닫기" onClick={() => setDone(null)}>
            <CloseIcon width={12} height={12} />
          </button>
          {done.failed.length > 0 && (
            <ul>
              {done.failed.slice(0, 8).map((f) => (
                <li key={f.path} title={f.path}>
                  {baseName(f.path)} — {f.why}
                </li>
              ))}
              {done.failed_count > 8 && <li>… 외 {num(done.failed_count - 8)}개</li>}
            </ul>
          )}
        </div>
      )}

      <div className="us-seg tk-pages" role="tablist">
        {pages.map((p) => (
          <button key={p.key} role="tab" aria-selected={page === p.key} className={page === p.key ? "on" : ""} onClick={() => setPage(p.key)}>
            {p.label}
            {!!p.n && <span className="gm-n">{num(p.n)}</span>}
          </button>
        ))}
      </div>

      {!list && !error && <div className="empty">방주에서 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)</div>}
      {list && page === "games" && (
        <GamesPage
          list={list}
          cmp={cmp}
          acts={acts}
          {...curOf("games")}
          tools={
            <>
              {list.info && (
                <button className="btn small" disabled={(!!hub.busy && !hub.finding) || busy} onClick={() => hub.findInfo()} title="인터넷(DLsite·Steam·VNDB)에서 원래 제목·만든 곳·표지를 찾아요. 켜기 전에는 아무것도 묻지 않아요">
                  {hub.finding ? "그만 찾기" : list.info.on && list.info.todo ? `정보 찾기 (${num(list.info.todo)})` : "정보 찾기"}
                </button>
              )}
              <button className="btn small ghost" onClick={(e) => {
                const q = e.currentTarget.getBoundingClientRect();
                setMenu({
                  x: q.left,
                  y: q.bottom + 4,
                  title: "",
                  items: [
                    { label: "압축 보관 추천…", disabled: busy || !games.length, onClick: hub.pack },
                    { label: `뺀 폴더 보기…${out ? ` (${num(out)})` : ""}`, disabled: !out, onClick: hub.unsure },
                    { label: "정보 찾은 기록…", separatorBefore: true, disabled: !list.info, onClick: hub.showLog },
                    { label: "정보 찾기 설정…", disabled: !list.info || hub.finding, onClick: hub.setupInfo },
                  ],
                });
              }}>
                더 보기 ▾
              </button>
              {hub.busy && <span className="muted gm-busy">{hub.busy}</span>}
            </>
          }
        />
      )}
      {page === "zips" && (cmp ? <ZipsPage cmp={cmp} acts={acts} left={left} {...curOf("zips")} /> : list && !scanning && none)}
      {page === "twins" && (cmp ? <TwinsPage cmp={cmp} acts={acts} {...curOf("twins")} /> : list && !scanning && none)}
      {list && page === "packed" && <PackedPage list={list} acts={acts} {...curOf("packed")} onDir={() => doing(pickDir)} />}
      {cmp && page !== "games" && page !== "packed" && cmp.notes.length > 0 && (
        <ul className="gm-notes muted">
          {cmp.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}

      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
      {many && <RemoveManyDialog {...many} onGo={goMany} onClose={() => setMany(null)} />}
    </div>
  );
}

// ---------------------------------------------------------------- 여러 개 지우기 확인
function RemoveManyDialog({ rows, dir, keep, onGo, onClose }: { rows: GameRemoveRow[]; dir: string; keep: Map<string, string>; onGo: (rows: GameRemoveRow[], backup: boolean, shortcuts: boolean) => void; onClose: () => void }) {
  const { ok, skip } = splitRemove(rows);
  const saves = ok.filter((r) => r.save_files > 0).length;
  const cuts = ok.reduce((a, r) => a + r.shortcuts, 0);
  const [backup, setBackup] = useState(true);
  const [links, setLinks] = useState(true);
  const yes = useRef<HTMLButtonElement>(null);
  useEffect(() => yes.current?.focus(), []);
  const one = rows.length === 1 && keep.size > 0;
  return (
    <Modal label="게임 지우기" className="gm-remove" onClose={onClose}>
      <h3>{one ? "두 벌 중 한쪽 지우기" : `게임 ${num(ok.length)}개 지우기`}</h3>
      {ok.length > 0 && (
        <>
          <ul className="gm-names">
            {ok.slice(0, 12).map((r) => (
              <li key={r.path} title={r.path}>
                <b>{baseName(r.path)}</b> <span className="muted">{fmtSize(r.size)}</span>
                {keep.size > 0 && <span className="muted"> — '{baseName([...keep].find(([k]) => k === r.path.toLowerCase())?.[1] ?? "")}'은(는) 남겨요</span>}
              </li>
            ))}
            {ok.length > 12 && <li className="muted">… 외 {num(ok.length - 12)}개</li>}
          </ul>
          <p>
            {fmtSize(ok.reduce((a, r) => a + r.size, 0))}를 그 드라이브의 <b>보관함</b>으로 옮겨요. 바로 되돌릴 수 있고 [기록]에도 남아요. 용량은 보관함을 비울 때 늘어요.
          </p>
          {saves > 0 && (
            <label className="check" title={dir}>
              <input type="checkbox" checked={backup} onChange={(e) => setBackup(e.target.checked)} />
              <span>
                세이브가 있는 게임 {num(saves)}개는 세이브를 먼저 백업하기 (추천) <span className="muted bj-path">— {dir}</span>
              </span>
            </label>
          )}
          {cuts > 0 && (
            <label className="check">
              <input type="checkbox" checked={links} onChange={(e) => setLinks(e.target.checked)} />
              바탕화면·시작 메뉴의 바로 가기 {num(cuts)}개도 같이
            </label>
          )}
        </>
      )}
      {skip.length > 0 && (
        <div className="fv-warn gm-skip">
          <b>{ok.length ? `${num(skip.length)}개는 빼고 해요` : "지금은 지울 수 없어요"}</b>
          <ul>
            {skip.slice(0, 8).map((r) => (
              <li key={r.path}>
                {baseName(r.path)} — {r.block!.text}
              </li>
            ))}
            {skip.length > 8 && <li>… 외 {num(skip.length - 8)}개</li>}
          </ul>
        </div>
      )}
      <div className="modal-actions">
        <button ref={ok.length ? undefined : yes} className="btn ghost" onClick={onClose}>
          {ok.length ? "취소" : "닫기"}
        </button>
        {ok.length > 0 && (
          <button ref={yes} className="btn primary" onClick={() => onGo(ok, backup && saves > 0, links)}>
            지우기 (보관함으로)
          </button>
        )}
      </div>
    </Modal>
  );
}
