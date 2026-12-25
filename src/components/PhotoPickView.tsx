// 0.20.0: 모아 in 의 방주 [사진 고르기] (방주 1.20.0 의 photos.* 주문, 방주 창 [사진 고르기]와 같은 core/photojob.py).
// 폴더의 사진을 한 번 읽어 두고, 보기(비슷한 사진 · 실패 사진 · 여행·날짜별 · AI 그림 · 모든 사진)를 바꿔 가며 고른다.
// 읽기와 묶기는 아무것도 옮기지 않는다. 지운 것은 보관함으로, 폴더로 모은 것도 [기록]에서 되돌린다. 계산은 lib/photoPick.ts, 옆 칸과 작은 창은 PhotoPickParts.tsx.
// 갤러리·용량 보기·파일 찾기의 오른쪽 클릭 메뉴에서도 온다 (sendToPick).

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany } from "../lib/dragPick";
import { takeDrops } from "../lib/dropTarget";
import { step, type Section } from "../lib/grid";
import { nameOf } from "../lib/media";
import { arrange, firstKeys, holdLines, joinGroups, MODE_HINT, MODE_ORDER, percents, PICK_SORTS, pickedOf, sharpPart, tripGaps, tripGapText, whereText, withOpts, type PickGroup, type PickPhoto, type PickSort } from "../lib/photoPick";
import { useSideButtons } from "../lib/stops";
import { useAhead } from "../lib/thumbs";
import type { JunkDone, Photo, PickArgs, PickGroupRaw, PickInfo, PickOptions, PickOpts, PickResult } from "../lib/types";
import { useVideoOpen } from "../lib/videoPlayer";
import { fmtSize } from "./BangjuHistory";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { FilePic } from "./FilePic";
import { useBangjuJob } from "./GameTools";
import { CheckIcon, FolderIcon, StarIcon } from "./Icons";
import { MoveDone } from "./MoveDone";
import { ArtistDialog, ClockDialog, CollectDialog, FolderNameDialog, PickPanel } from "./PhotoPickParts";
import { PhotoViewer } from "./PhotoViewer";
import { MiddleEllipsis } from "./Table";
import { ViewBar, type ViewChoice } from "./ViewBar";
import { VirtualGrid, type GridHandle } from "./VirtualGrid";

const num = (n: number) => n.toLocaleString();
const low = (p: string) => p.replace(/[\\/]+$/, "").toLowerCase();
const SIZE = { s: { label: "작게", min: 150 }, m: { label: "보통", min: 210 }, l: { label: "크게", min: 320 } };

interface Look {
  shape: "grid" | "list";
  size: keyof typeof SIZE;
  sort: PickSort;
  flip: boolean;
  /** '자세한 정보' 칸을 열어 두었는지 */
  info: boolean;
}
const SAVE = "moa.photopick";
function savedLook(): Look {
  try {
    const v = JSON.parse(localStorage.getItem(SAVE) ?? "{}") as Partial<Look>;
    return { shape: v.shape === "list" ? "list" : "grid", size: v.size && SIZE[v.size] ? v.size : "m", sort: v.sort && PICK_SORTS[v.sort] ? v.sort : "", flip: v.flip === true, info: v.info === true };
  } catch {
    return { shape: "grid", size: "m", sort: "", flip: false, info: false };
  }
}

interface Form {
  folder: string;
  subfolders: boolean;
}
interface Found {
  scan: string;
  turn: number;
  args: { folder: string; subfolders: boolean };
  opts: PickOpts;
  about: string;
  tip: string[];
  canCollect: boolean;
  ai: number;
  groups: PickGroup[];
}
type Done = JunkDone & { where: string };
/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로 */
const kept = {
  form: null as Form | null,
  scan: "",
  sel: new Set<string>(),
  hidden: new Set<string>(),
  scroll: { top: 0 },
  done: null as Done | null,
  pending: null as PickArgs | null,
};
/** 다른 화면에서 여기로: 이 폴더의 사진 고르기 (그다음 이 화면을 연다) */
export function sendToPick(want: PickArgs) {
  kept.pending = want;
}
let onScreen = false;
/** 이 화면을 보고 있는지 (안 보고 있을 때 끝나면 App 이 알려 준다) */
export const pickOnScreen = () => onScreen;

type Dialog = { kind: "name"; g: PickGroup } | { kind: "clock" | "artists"; f: PickPhoto; info: PickInfo } | { kind: "collect"; files: PickPhoto[] };

interface Props {
  api: Api;
  /** 갤러리에 넣은 폴더들 (바로 고를 수 있게) */
  folders: string[];
  backTo: string;
  onBack: () => void;
  onOpenWindow: () => void;
  onHistory: () => void;
  onToast: (msg: string) => void;
  onMaximize: () => void;
}

export function PhotoPickView({ api, folders, backTo, onBack, onOpenWindow, onHistory, onToast, onMaximize }: Props) {
  const [base, setBase] = useState<PickOptions | null>(null);
  const [form, setForm] = useState<Form | null>(kept.form);
  /** 폴더를 고르는 화면이 열려 있는지 */
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [scan, setScan] = useState<{ job: string; done: number; total: number; text: string; what: string; stopping?: boolean } | null>(null);
  const [found, setFound] = useState<Found | null>(null);
  /** 고른 보기와 기준. 방주가 다시 묶는 동안에는 found.opts 보다 앞서 있다 */
  const [opts, setOpts] = useState<PickOpts | null>(null);
  const [remaking, setRemaking] = useState(false);
  const [sel, setSel] = useState<Set<string>>(kept.sel);
  const [hidden, setHidden] = useState<Set<string>>(kept.hidden);
  const [look, setLookState] = useState<Look>(savedLook);
  const [cur, setCur] = useState(-1);
  /** 옆 칸에 나오는 것: "p" + 사진 또는 "g" + 묶음 */
  const [about, setAbout] = useState<string | null>(null);
  const [view, setView] = useState<PickPhoto | null>(null);
  const [busy, setBusy] = useState<{ job: string; stop: boolean; done: number; total: number; text: string } | null>(null);
  const [done, setDone] = useState<Done | null>(kept.done);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const run = useBangjuJob(api);
  const grid = useRef<GridHandle<PickPhoto> | null>(null);
  const alive = useRef(true);
  const seq = useRef(0); // 보기를 빨리 바꾸면 마지막에 고른 것만
  const scanRef = useRef(scan);
  scanRef.current = scan;
  Object.assign(kept, { sel, hidden, done });
  const setLook = (patch: Partial<Look>) => {
    const next = { ...look, ...patch };
    setLookState(next);
    try {
      localStorage.setItem(SAVE, JSON.stringify(next));
    } catch {
      /* 기억하지 못해도 보는 데는 상관없다 */
    }
  };
  const change = useCallback((patch: Partial<Form>) => setForm((f) => (f ? (kept.form = { ...f, ...patch }) : f)), []);

  // ---------- 묶은 것 받기 ----------
  /** 첫 쪽에 이어 나머지를 받아 보여 준다. fresh = 방금 묶은 것 (방주가 고른 것을 골라 둔다), 아니면 고르던 그대로 */
  const show = useCallback(
    async (first: PickResult, fresh: boolean): Promise<Found | null> => {
      if (!first.scan || !first.groups || !first.args || first.state !== "done") return null;
      const my = ++seq.current;
      const pages: PickGroupRaw[][] = [first.groups];
      for (let r = first; r.next; ) {
        r = await api.bangjuCall<PickResult>("photos.result", { at: r.next, turn: first.turn });
        if (my !== seq.current || !alive.current) return null;
        pages.push(r.groups ?? []);
      }
      if (my !== seq.current || !alive.current) return null;
      const groups = joinGroups(pages);
      const got: Found = { scan: first.scan, turn: first.turn, args: first.args, opts: first.opts, about: first.about, tip: first.tip, canCollect: first.can_collect, ai: first.ai, groups };
      setFound(got);
      setOpts(first.opts);
      setAsking(false);
      if (fresh || kept.scan !== first.scan) {
        kept.scan = first.scan;
        kept.scroll.top = 0;
        setSel(new Set(firstKeys(groups)));
        setHidden(new Set());
        setCur(-1);
        setAbout(null);
      } else {
        const there = new Set(groups.flatMap((g) => g.files.filter((f) => !f.keep).map((f) => f.key)));
        setSel((s) => new Set([...s].filter((k) => there.has(k))));
      }
      return got;
    },
    [api],
  );
  const load = useCallback(async (fresh: boolean) => show(await api.bangjuCall<PickResult>("photos.result", {}), fresh), [api, show]);

  // ---------- 사진 읽기 ----------
  const early = useRef(new Set<string>()); // 끝 알림이 주문의 답보다 먼저 온 일
  const start = useCallback(
    async (args: PickArgs) => {
      if (scanRef.current) return;
      setError(null);
      setDone(null);
      setScan({ job: "", done: 0, total: 0, text: "사진을 찾는 중…", what: args.folder });
      try {
        const { job } = await api.bangjuCall<{ job: string }>("photos.scan", { ...args });
        if (!alive.current) return;
        setFound(null);
        if (!early.current.delete(job)) setScan((s) => (s ? { ...s, job } : s));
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
    const fail = (e: unknown) => alive.current && setError(errorText(e));
    /** 보던 목록이 있으면 그것을, 없으면 폴더 고르기를 */
    const back = () => loadRef.current(false).then((r) => !r && alive.current && setAsking(true), fail);
    void api
      .onBangjuEvent((ev) => {
        const s = scanRef.current;
        if (ev.cmd !== "photos.scan" || !ev.job || !s || (s.job && s.job !== ev.job)) return;
        if (ev.event === "job.progress") setScan({ ...s, job: ev.job, done: ev.done ?? 0, total: ev.total ?? 0, text: s.stopping ? s.text : ev.text || s.text });
        else if (ev.event === "job.done" || ev.event === "job.failed") {
          if (!s.job) early.current.add(ev.job);
          setScan(null);
          if (ev.event === "job.done") return void loadRef.current(true).catch(fail);
          if (ev.error?.code === "cancelled") onToast("중지했어요. 읽은 사진은 기억해 둬서, 다시 찾으면 이어서 읽어요.");
          else setError(ev.error?.message ?? "사진을 읽지 못했어요.");
          void back();
        }
      })
      .then(keep);
    void api
      .onBangjuStatus((s) => {
        if (s.connected || !scanRef.current) return;
        setScan(null);
        setError("방주와 연결이 끊겨서 사진을 다 읽지 못했어요. 다시 찾아 주세요.");
      })
      .then(keep);
    void (async () => {
      try {
        const o = await api.bangjuCall<PickOptions>("photos.options");
        if (!alive.current) return;
        setBase(o);
        setForm(kept.form ?? { folder: o.folder, subfolders: o.subfolders });
        const want = kept.pending;
        kept.pending = null;
        if (o.last?.state === "run") {
          setScan({ job: o.last.scan, done: 0, total: 0, text: "사진을 읽는 중…", what: o.last.folder });
          if (want) onToast("하던 일이 있어서 이어서 보여 줘요. 끝나거나 중지한 뒤에 다시 해 주세요.");
        } else if (want) void start({ subfolders: true, ...want, remember: false });
        else if (!(await loadRef.current(false))) setAsking(true);
      } catch (e) {
        fail(e);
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
  useEffect(
    () =>
      takeDrops({
        title: "여기에 놓으면 이 폴더의 사진을 봐요",
        hint: "폴더 하나만 놓아 주세요",
        onDrop: (paths) =>
          void api
            .bangjuCall<{ rows: { path: string; dir: boolean }[] }>("rename.collect", { paths: paths.slice(0, 50) })
            .then((r) => {
              const dir = r.rows.find((x) => x.dir);
              if (!dir) return onToast("폴더를 놓아 주세요.");
              change({ folder: dir.path });
              setAsking(true);
            })
            .catch((e) => onToast(errorText(e))),
      }),
    [api, change, onToast],
  );

  // ---------- 보기 바꾸기 (파일은 다시 읽지 않는다) ----------
  /** 그 사이 목록이 바뀌었으면 새로 받는다 */
  const oops = (e: unknown) => {
    onToast(errorText(e));
    void load(false).catch(() => {});
  };
  const remake = async (patch: Partial<PickOpts>) => {
    if (!found || !opts || busy) return;
    const next = withOpts(opts, patch);
    const my = ++seq.current;
    setOpts(next);
    setRemaking(true);
    try {
      const first = await api.bangjuCall<PickResult>("photos.view", { scan: found.scan, opts: next });
      if (my === seq.current && alive.current) await show(first, true);
    } catch (e) {
      if (alive.current && my === seq.current) oops(e);
    } finally {
      if (alive.current) setRemaking(false);
    }
  };

  // ---------- 목록 ----------
  const mode = found?.opts.mode ?? "similar";
  const groups = useMemo(() => found?.groups ?? [], [found]);
  const shown = useMemo(() => arrange(groups, look.sort, look.flip, hidden), [groups, look.sort, look.flip, hidden]);
  const byKey = useMemo(() => new Map(groups.flatMap((g) => g.files.map((f) => [f.key, f] as const))), [groups]);
  const groupOf = useMemo(() => new Map(groups.flatMap((g) => g.files.map((f) => [f.key, g] as const))), [groups]);
  const sections = useMemo<Section<PickPhoto>[]>(() => shown.map((g) => ({ key: g.key, title: g.title, items: g.files })), [shown]);
  const flat = useMemo(() => shown.flatMap((g) => g.files), [shown]);
  const picked = useMemo(() => pickedOf(shown, sel), [shown, sel]);
  const away = useMemo(() => pickedOf(groups, sel).length - picked.length, [groups, sel, picked]);
  const list = look.shape === "list";

  // 고른 칸이 바뀌면 옆 칸도 그 사진으로
  const flatRef = useRef(flat);
  flatRef.current = flat;
  useEffect(() => {
    const f = flatRef.current[cur];
    if (f) setAbout("p" + f.key);
  }, [cur]);
  const showInfo = (f: PickPhoto) => {
    setAbout("p" + f.key);
    setCur(flat.indexOf(f));
    setLook({ info: true });
  };
  const showGroup = (g: PickGroup) => {
    setAbout("g" + g.key);
    setLook({ info: true });
  };
  const aboutPhoto = about?.[0] === "p" ? (byKey.get(about.slice(1)) ?? null) : null;
  const aboutGroup = aboutPhoto ? groupOf.get(aboutPhoto.key) : about?.[0] === "g" ? groups.find((g) => g.key === about.slice(1)) : undefined;

  const STAR = "★ 남길 사진은 지울 수 없어요. 다른 사진의 ★을 누르면 남길 사진을 바꿀 수 있어요.";
  /** ★ 남길 사진은 못 고른다 */
  const set = useCallback((keys: string[], on: boolean) => setSel((s) => setMany(s, on ? keys.filter((k) => !byKey.get(k)?.keep) : keys, on)), [byKey]);
  const toggle = (f: PickPhoto) => (f.keep ? onToast(STAR) : set([f.key], !sel.has(f.key)));
  const setGroup = (g: PickGroup, on: boolean) => set(g.files.map((f) => f.key), on);

  // ---------- 남길 사진 · 폴더 이름 · 시계 · 작가 ----------
  const keep = async (f: PickPhoto) => {
    if (!found || busy || f.keep) return;
    try {
      const r = await api.bangjuCall<PickResult>("photos.keep", { scan: found.scan, items: [f.n] });
      const fresh = new Map(joinGroups([r.groups ?? []]).map((g) => [g.g, g]));
      setFound((v) => (v && v.scan === r.scan ? { ...v, turn: r.turn, about: r.about, groups: v.groups.map((g) => fresh.get(g.g) ?? g) } : v));
      // 바뀐 묶음은 처음처럼 ★ 말고 모두 (방주 창과 같게)
      const all = [...fresh.values()];
      setSel((s) => setMany(setMany(s, all.flatMap((g) => g.files.map((x) => x.key)), false), firstKeys(all), true));
      setView((v) => (v && all.flatMap((g) => g.files).find((x) => x.key === v.key)) || v);
    } catch (e) {
      oops(e);
    }
  };
  const rename = async (g: PickGroup, name: string) => {
    if (!found) return;
    setDialog(null);
    try {
      const r = await api.bangjuCall<{ g: number; folder: string }>("photos.name", { scan: found.scan, turn: found.turn, g: g.g, name });
      setFound((v) => (v ? { ...v, groups: v.groups.map((x) => (x.g === r.g ? { ...x, folder: r.folder } : x)) } : v));
      if (r.folder !== name.trim()) onToast(`윈도우에서 쓸 수 없는 글자를 바꿨어요: ${r.folder}`);
    } catch (e) {
      oops(e);
    }
  };
  /** 방주 설정을 고치고 다시 묶은 것을 받는다 */
  const fix = async (cmd: string, args: Record<string, unknown>, said: string) => {
    if (!found) return;
    setDialog(null);
    try {
      await api.bangjuCall(cmd, { scan: found.scan, ...args });
      await load(true);
      onToast(said);
    } catch (e) {
      oops(e);
    }
  };

  // ---------- 옮기기 · 되돌리기 · 내보내기 ----------
  const move = async (cmd: string, args: Record<string, unknown>, text: string, where: string) => {
    if (!found || busy) return;
    setBusy({ job: "", stop: true, done: 0, total: 0, text });
    setDone(null);
    try {
      const ev = await run(
        cmd,
        { scan: found.scan, turn: found.turn, confirmed: true, ...args },
        (p) => setBusy((b) => (b ? { ...b, done: p.done, total: p.total, text: p.text || text } : b)),
        (job) => setBusy((b) => (b ? { ...b, job } : b)),
      );
      if (ev.event === "job.failed") onToast(ev.error?.code === "cancelled" ? "중지했어요. 그때까지 옮긴 것은 [기록]에서 되돌릴 수 있어요." : (ev.error?.message ?? "옮기지 못했어요."));
      else setDone({ ...(ev.result as JunkDone), where });
      const was = view && groupOf.get(view.key);
      const now = await load(false);
      setView((v) => {
        if (!v || !now) return v;
        // 크게 보던 사진을 옮겼으면 그 묶음에 남은 다음 사진으로
        const all = new Map(now.groups.flatMap((g) => g.files.map((f) => [f.key, f] as const)));
        if (all.has(v.key)) return all.get(v.key)!;
        const i = was?.files.findIndex((f) => f.key === v.key) ?? -1;
        const near = was ? [...was.files.slice(i + 1), ...was.files.slice(0, Math.max(0, i)).reverse()] : [];
        return near.map((f) => all.get(f.key)).find((f) => !!f) ?? null;
      });
    } catch (e) {
      oops(e);
    } finally {
      if (alive.current) setBusy(null);
    }
  };
  const askHold = (files: PickPhoto[]) => {
    const go = files.filter((f) => !f.keep);
    if (busy || remaking) return;
    if (!go.length) return onToast(STAR);
    setAsk({ title: "사진 지우기", lines: holdLines(mode, go, groups, fmtSize), confirmText: "보관함으로", onConfirm: () => void move("photos.hold", { items: go.map((f) => f.n) }, "보관함으로 옮기는 중…", "보관함으로") });
  };
  const undo = async () => {
    if (!done?.batch || busy) return;
    setBusy({ job: "", stop: false, done: 0, total: 0, text: "되돌리는 중…" });
    try {
      const ev = await run("history.restore", { batches: [done.batch], confirmed: true }, (p) => setBusy((b) => (b ? { ...b, done: p.done, total: p.total } : b)));
      if (ev.event === "job.failed") return onToast(ev.error?.message ?? "되돌리지 못했어요.");
      const r = ev.result as { ok: number; failed_count: number };
      setDone(null);
      onToast(r.failed_count ? `${num(r.ok)}장을 되돌렸고, ${num(r.failed_count)}장은 되돌리지 못했어요. [기록]에서 확인해 주세요.` : `${num(r.ok)}장을 되돌렸어요.`);
      await load(false);
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) setBusy(null);
    }
  };
  const doExport = async () => {
    if (!found || busy) return;
    setBusy({ job: "", stop: false, done: 0, total: 0, text: "사진 정보를 저장하는 중…" });
    try {
      const ev = await run("photos.export", { scan: found.scan, confirmed: true }, () => {});
      if (ev.event === "job.failed") return onToast(ev.error?.message ?? "저장하지 못했어요.");
      const r = ev.result as { path: string; count: number };
      onToast(`사진 ${num(r.count)}장의 정보를 저장했어요: ${r.path}`);
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) setBusy(null);
    }
  };
  const askExport = () =>
    found &&
    setAsk({
      title: "사진 정보 내보내기",
      lines: [`${found.args.folder} 폴더에 bangju-photos.json 파일을 저장할까요?`, "찍은 날짜·찍은 곳·비슷한 사진 묶음·가장 선명한 사진·여행 묶음이 들어가요. 바탕화면 변경기와 나중에 만들 여행 플래너가 읽어요.", "사진은 그대로예요. 이미 저장해 둔 파일이 있으면 새로 써요."],
      confirmText: "저장",
      onConfirm: () => void doExport(),
    });

  // ---------- 열어 보기 ----------
  const doing = (fn: () => Promise<unknown>) => void fn().catch((e) => onToast(errorText(e)));
  const near = useMemo(() => (view ? (groupOf.get(view.key)?.files ?? [view]) : []), [view, groupOf]);
  const photos = useMemo(() => near.map((f): Photo => ({ path: f.path, size: f.size, mtime: f.mtime, video: false, cloud: false, taken: new Date(f.time).toISOString() })), [near]);
  const lastView = useRef<string | null>(null);
  const open = (f: PickPhoto) => {
    lastView.current = null;
    setView(f);
  };
  const closeView = () => {
    lastView.current = view?.key ?? null;
    const i = view ? flat.findIndex((f) => f.key === view.key) : -1;
    setView(null);
    setCur(i);
    grid.current?.reveal(i);
  };
  // 마우스 뒤로 = 크게 보기 닫기 → 폴더 고르기 닫기 → 앞 화면으로. 앞으로 = 방금 보던 사진
  useSideButtons((d) => {
    if (menu || ask || dialog) return false;
    if (d < 0) {
      if (view) closeView();
      else if (asking && found) setAsking(false);
      else onBack();
    } else if (view || !lastView.current || !byKey.has(lastView.current)) return false;
    else setView(byKey.get(lastView.current)!);
  });

  // ---------- 키: 화살표 = 옮겨 가기, Enter = 크게 보기, Space = 선택, Delete = 지우기, Esc = 선택 해제 ----------
  const live = useRef({ cur, flat, sel, picked, open, toggle, askHold, layer: false });
  live.current = { cur, flat, sel, picked, open, toggle, askHold, layer: !!view || !!menu || !!ask || !!dialog || asking || !!scan || !found };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const v = live.current;
      if (v.layer || e.isComposing || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || document.querySelector(".modal-backdrop, .menu-backdrop, .vp") || document.body.classList.contains("picking")) return;
      const t = e.target as HTMLElement | null;
      const box = t?.closest?.<HTMLInputElement>("textarea, select, input:not([type=checkbox])");
      if (box && !(box.closest(".top") && !box.value)) return;
      if (t?.closest?.("button") && (e.key === "Enter" || e.key === " ")) return;
      const dir = ({ ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down" } as const)[e.key as "ArrowLeft"];
      const at = v.flat[v.cur];
      if (dir && grid.current) {
        const i = step(grid.current.layout, v.cur, dir);
        setCur(i);
        grid.current.reveal(i);
      } else if (e.key === "Enter" && at) v.open(at);
      else if (e.key === " " && at) v.toggle(at);
      else if (e.key === "Delete" && (v.picked.length || at)) v.askHold(v.picked.length ? v.picked : [at]);
      else if (e.key === "Escape" && v.sel.size) setSel(new Set());
      else return;
      e.preventDefault();
      e.stopImmediatePropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  // ---------- 오른쪽 클릭 ----------
  const copy = (text: string, what: string) =>
    void navigator.clipboard.writeText(text).then(
      () => onToast(`${what} 복사했어요`),
      () => onToast("복사하지 못했어요."),
    );
  const copyPaths = (files: PickPhoto[]) => copy(files.map((f) => f.path).join("\n"), files.length > 1 ? `경로 ${num(files.length)}개를` : "경로를");
  const copyOf = (f: PickPhoto, what: "prompt" | "artists", name: string) =>
    doing(async () => {
      const text = found && (await api.bangjuCall<PickInfo>("photos.info", { scan: found.scan, item: f.n })).copy[what];
      if (text) copy(text, name + "를");
      else onToast(`이 그림에는 ${name}가 없어요.`);
    });
  const fileMenu = (f: PickPhoto, inView = false): MenuItem[] => {
    const many = !inView && sel.has(f.key) && picked.length > 1 ? picked : null;
    if (many)
      return [
        { label: `경로 ${num(many.length)}개 복사`, onClick: () => copyPaths(many) },
        { label: "선택 해제", onClick: () => setSel(new Set()) },
        ...(found?.canCollect ? [{ label: `${num(many.length)}장 폴더로 모으기…`, separatorBefore: true, onClick: () => setDialog({ kind: "collect", files: many }) }] : []),
        { label: `${num(many.length)}장 보관함으로 지우기…`, danger: true, deleteKey: true, separatorBefore: true, onClick: () => askHold(many) },
      ];
    return [
      ...(inView ? [] : [{ label: "크게 보기", hint: "Enter", onClick: () => open(f) }]),
      { label: "자세한 정보 보기", onClick: () => (inView && setView(null), showInfo(f)) },
      ...(mode === "similar" && !f.keep ? [{ label: "이 사진을 남기기 ★", onClick: () => void keep(f) }] : []),
      ...(mode === "ai"
        ? [
            { label: "프롬프트 복사", separatorBefore: true, onClick: () => copyOf(f, "prompt", "프롬프트") },
            { label: "작가 태그 복사", onClick: () => copyOf(f, "artists", "작가 태그") },
          ]
        : []),
      { label: "다른 프로그램으로 열기", separatorBefore: true, onClick: () => doing(() => api.openFile(f.path)) },
      { label: "폴더에서 보기", onClick: () => doing(() => api.revealPath(f.path)) },
      { label: "경로 복사", onClick: () => copyPaths([f]) },
      ...(f.keep ? [] : [{ label: "보관함으로 지우기…", danger: true, deleteKey: true, separatorBefore: true, onClick: () => askHold([f]) }]),
    ];
  };
  const hide = (g: PickGroup) => {
    setGroup(g, false);
    setHidden((s) => setMany(s, [g.key], true));
  };
  const groupMenu = (g: PickGroup): MenuItem[] => {
    const on = g.files.some((f) => sel.has(f.key));
    return [
      { label: on ? "이 묶음 선택 해제" : "이 묶음 모두 선택", onClick: () => setGroup(g, !on) },
      { label: "묶음 정보 보기", onClick: () => showGroup(g) },
      ...(found?.canCollect
        ? [
            { label: "폴더 이름 바꾸기…", separatorBefore: true, onClick: () => setDialog({ kind: "name", g }) },
            { label: `이 묶음 폴더로 모으기… (${num(g.files.length)}장)`, onClick: () => setDialog({ kind: "collect", files: g.files }) },
          ]
        : []),
      { label: "경로 모두 복사", separatorBefore: true, onClick: () => copyPaths(g.files) },
      { label: "이 묶음 목록에서 숨기기", onClick: () => hide(g) },
    ];
  };

  // ---------- 그리기 ----------
  const min = SIZE[look.size].min;
  const px = min * 1.2 * (window.devicePixelRatio || 1) > 256 ? 512 : 256;
  const size = useMemo(() => (list ? { min: 0, gap: 0, cellH: 34, headH: 40 } : { min, gap: 8, ratio: mode === "ai" ? 1 : 0.68, extra: 80, headH: 44 }), [list, min, mode]); // AI 그림은 세로로 긴 것이 많다
  useAhead(
    api,
    useMemo(() => (list ? [] : flat), [list, flat]),
    px,
    { rest: useVideoOpen() },
  );

  const star = (f: PickPhoto): ReactNode =>
    mode === "similar" && (
      <button className={"dp-star" + (f.keep ? " on" : "")} tabIndex={-1} aria-label={f.keep ? "남길 사진" : `${f.name}을(를) 남기기`} title={f.keep ? `남길 사진\n${f.why}` : "이 사진을 남기기"} onClick={() => void keep(f)}>
        <StarIcon width={15} height={15} />
      </button>
    );
  const check = (f: PickPhoto) => (
    <button className={"dp-check" + (sel.has(f.key) ? " on" : "")} role="checkbox" aria-checked={sel.has(f.key)} tabIndex={-1} aria-label={`${f.name} 선택`} title="선택 (Space, 끌기, Ctrl+누르기로도 돼요)" onClick={() => toggle(f)}>
      <CheckIcon width={13} height={13} strokeWidth={3} />
    </button>
  );
  /** 카드의 둘째 줄: 보기마다 알려 줄 것 */
  const line = (f: PickPhoto) => (mode === "similar" ? f.why : f.info) || (f.when ? "" : "날짜 모름");
  const wrap = (f: PickPhoto, i: number) => ({
    "data-pick": f.key,
    "aria-selected": sel.has(f.key),
    title: [f.path, [f.when, `${f.size.toLocaleString()}바이트`].filter(Boolean).join(" · "), f.why && "\n" + f.why].filter(Boolean).join("\n"),
    onContextMenu: (e: { preventDefault(): void; clientX: number; clientY: number }) => {
      e.preventDefault();
      setCur(i);
      setMenu({ x: e.clientX, y: e.clientY, title: f.name, items: fileMenu(f) });
    },
  });
  const state = (f: PickPhoto, i: number) => (f.keep ? " keep" : "") + (sel.has(f.key) ? " picked" : "") + (cur === i ? " cur" : "");
  const shape = (f: PickPhoto) => (f.w ? `${f.w}×${f.h}` : "");
  const card = (f: PickPhoto, i: number, style: CSSProperties) => {
    const g = mode === "similar" && groupOf.get(f.key);
    return (
      <div
        key={f.key}
        role="gridcell"
        className={"dp-card pk-card" + state(f, i)}
        style={style}
        {...wrap(f, i)}
        onClick={(e) => {
          if ((e.target as HTMLElement).closest("button")) return;
          setCur(i);
          open(f);
        }}
      >
        <div className="dp-pic">
          <FilePic api={api} f={f} px={px} />
          {!f.keep && check(f)}
          {star(f)}
          {g && (
            <span className="pk-sharp" title={`선명함 ${f.info} (이 묶음에서 가장 선명한 사진의 ${sharpPart(f, g)}%)`}>
              <i style={{ width: `${sharpPart(f, g)}%` }} />
            </span>
          )}
        </div>
        <b>{f.name}</b>
        <button className={"dp-line dp-why" + (f.keep ? " pk-keep" : "")} tabIndex={-1} title={[f.why || f.info, "누르면 자세한 정보를 보여 줘요"].filter(Boolean).join("\n\n")} onClick={() => showInfo(f)}>
          {f.keep && "★ "}
          {line(f) || " "}
        </button>
        <span className="dp-line muted">{f.when || " "}</span>
        <span className="dp-line muted">{[fmtSize(f.size), shape(f)].filter(Boolean).join(" · ")}</span>
      </div>
    );
  };
  const row = (f: PickPhoto, i: number, style: CSSProperties) => (
    <div key={f.key} role="row" className={"dp-row pk-row" + state(f, i)} style={style} {...wrap(f, i)} onClick={(e) => !(e.target as HTMLElement).closest("button") && setCur(i)} onDoubleClick={(e) => !(e.target as HTMLElement).closest("button") && open(f)}>
      {f.keep ? <span /> : check(f)}
      {star(f) || <span />}
      <span className="dp-name">{f.name}</span>
      <span className="dp-cell">{mode === "similar" ? `선명함 ${f.info}` : f.info}</span>
      <span className="dp-cell">{f.when}</span>
      <span className="dp-cell right">{fmtSize(f.size)}</span>
      <span className="dp-cell wide">{shape(f)}</span>
      <span className="dp-cell">
        <MiddleEllipsis text={f.folder} />
      </span>
    </div>
  );
  const head = (s: Section<PickPhoto>) => {
    const g = groupOf.get(s.items[0].key);
    if (!g) return null;
    const can = g.files.filter((f) => !f.keep).length;
    const on = g.files.filter((f) => sel.has(f.key)).length;
    return (
      <div className="dp-head pk-head" title={g.tip} onContextMenu={(e) => (e.preventDefault(), setMenu({ x: e.clientX, y: e.clientY, title: g.title, items: groupMenu(g) }))}>
        <button className={"dp-check" + (on ? (on >= can ? " on" : " some") : "")} role="checkbox" aria-checked={on ? (on >= can ? true : "mixed") : false} aria-label="이 묶음 선택" title={mode === "similar" ? "이 묶음에서 남길 사진만 빼고 모두 선택 / 해제" : "이 묶음 모두 선택 / 해제"} onClick={() => setGroup(g, !on)}>
          <CheckIcon width={13} height={13} strokeWidth={3} />
        </button>
        <button className="pk-title" title={[g.tip, "누르면 묶음 정보를 보여 줘요"].filter(Boolean).join("\n\n")} onClick={() => showGroup(g)}>
          {g.title}
        </button>
        {found?.canCollect && (
          <button className="pk-folder" title={`폴더로 모으면 '${g.folder}' 폴더에 들어가요. 누르면 이름을 바꿔요`} onClick={() => setDialog({ kind: "name", g })}>
            <FolderIcon width={13} height={13} /> <span>{g.folder}</span>
          </button>
        )}
        <span className="rn-gap" />
        <button className="link-btn inline" title="목록에서만 안 보이게 해요 (사진은 그대로)" onClick={() => hide(g)}>
          숨기기
        </button>
      </div>
    );
  };
  const bar = (p: { done: number; total: number }) => (
    <div className="bj-progress">
      <div className={"bj-progress-bar" + (p.total ? "" : " busy")} style={p.total ? { width: `${Math.min(100, (p.done / p.total) * 100)}%` } : undefined} />
    </div>
  );

  /** 보기마다의 기준 */
  const ways = (o: PickOpts): ViewChoice[] => {
    if (!base) return [];
    const of = <T extends string | number>(all: [T, string][], now: T, pick: (v: T) => void): MenuItem[] => all.map(([v, text]) => ({ label: text, checked: v === now, onClick: () => pick(v) }));
    const text = <T extends string | number>(all: [T, string][], now: T) => all.find(([v]) => v === now)?.[1] ?? String(now);
    const yes = (label: string, now: boolean, words: [string, string], pick: (v: boolean) => void, title?: string): ViewChoice => ({ label, value: words[now ? 1 : 0], title, items: [false, true].map((v) => ({ label: words[v ? 1 : 0], checked: v === now, onClick: () => pick(v) })) });
    const alike = (now: number, all: number[], pick: (v: number) => void, title: string): ViewChoice => ({ label: "유사도", value: `${now}% 이상`, title, items: percents(all, now).map((v) => ({ label: `${v}% 이상`, checked: v === now, onClick: () => pick(v) })) });
    switch (o.mode) {
      case "similar":
        return [
          { label: "같은 장면", value: text(base.choices.gap, o.gap), title: "이 시간 안에 같은 기기로 찍은 비슷한 사진을 한 묶음으로 봐요. 사이에 다른 사진이 끼어 있어도 묶어요", items: of(base.choices.gap, o.gap, (gap) => void remake({ gap })) },
          alike(o.similarity, [60, 70, 75, 80, 85, 90, 95], (similarity) => void remake({ similarity }), "이만큼 닮아야 같은 장면으로 봐요"),
        ];
      case "fail":
        return [yes("조금 흐린 사진", o.soft, ["숨기기", "같이 보기"], (soft) => void remake({ soft }), "하늘·안개처럼 원래 부드러운 사진이 섞일 수 있어서 선택은 해 두지 않아요")];
      case "trips":
        return [
          { label: "나누기", value: tripGapText(o.trip_gap), title: "사진이 이만큼 없으면 다른 묶음으로 나눠요", items: tripGaps(o.trip_gap).map((h) => ({ label: tripGapText(h), checked: h === o.trip_gap, onClick: () => void remake({ trip_gap: h }) })) },
          yes("보여 줄 묶음", o.trips_only, ["모두", "여행만"], (trips_only) => void remake({ trips_only }), "여행만: 집(가장 많이 찍은 곳)에서 50km 넘게 떨어진 곳"),
        ];
      case "ai":
        return [
          { label: "묶는 기준", value: text(base.choices.ai_by, o.ai_by), items: of(base.choices.ai_by, o.ai_by, (ai_by) => void remake({ ai_by })) },
          ...(o.ai_by === "tool" ? [] : [alike(o.ai_similarity, [30, 40, 50, 60, 70, 80, 100], (ai_similarity) => void remake({ ai_similarity }), "태그가 이만큼 겹치면 같은 묶음이에요. 100%는 똑같은 조합만")]),
          yes("한 장뿐인 묶음", o.ai_singles, ["숨기기", "같이 보기"], (ai_singles) => void remake({ ai_singles })),
        ];
      default:
        return [{ label: "묶기", value: text(base.choices.all_by, o.all_by), items: of(base.choices.all_by, o.all_by, (all_by) => void remake({ all_by })) }];
    }
  };
  const sort = PICK_SORTS[look.sort];
  const modes = base ? MODE_ORDER.map((m) => ({ m, text: base.choices.mode.find(([k]) => k === m)?.[1] ?? m })) : [];
  const near2 = view ? (near.find((f) => f.key === view.key) ?? near[0]) : null;
  const photoOf = (p: Photo) => near[photos.indexOf(p)] ?? view!;

  const places = [...new Map([form?.folder, base?.folder, ...folders, base?.pictures].filter((p): p is string => !!p).map((p) => [low(p), p])).values()];
  const chooser = form && base && (
    <div className="dp-ask">
      <fieldset className="dp-form" disabled={!!busy}>
        <section>
          <h4>사진 폴더</h4>
          {places.length > 0 ? (
            <div className="pk-places" role="radiogroup" aria-label="사진 폴더">
              {places.map((p) => (
                <button key={p} role="radio" aria-checked={low(form.folder) === low(p)} className={"dp-pill" + (low(form.folder) === low(p) ? " on" : "")} title={p} onClick={() => change({ folder: p })}>
                  <MiddleEllipsis text={p} tail={24} />
                </button>
              ))}
            </div>
          ) : (
            <p className="muted">폴더를 고르거나 여기로 끌어다 놓아 주세요.</p>
          )}
          <button className="btn small" onClick={() => void api.pickFolder().then((p) => p && change({ folder: p }))}>
            다른 폴더…
          </button>
          <label className="check">
            <input type="checkbox" checked={form.subfolders} onChange={(e) => change({ subfolders: e.target.checked })} /> 하위 폴더까지
          </label>
        </section>
        <section>
          <h4>이런 것을 할 수 있어요</h4>
          <ul className="pk-what">
            {modes.map(({ m, text }) => (
              <li key={m}>
                <b>{text}</b> <span className="muted">{MODE_HINT[m]}</span>
              </li>
            ))}
          </ul>
        </section>
        <div className="dp-go">
          <button className="btn primary" disabled={!form.folder} onClick={() => void start({ ...form, remember: true })}>
            찾기
          </button>
          {found && (
            <button className="btn ghost" onClick={() => setAsking(false)}>
              보던 목록으로 돌아가기
            </button>
          )}
          <span className="muted">읽기만 하고 아무것도 옮기지 않아요. 한 번 읽은 사진은 기억해 둬서 다음에는 빨라요.</span>
        </div>
      </fieldset>
    </div>
  );

  return (
    <div className="mv dp pk">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack} title="마우스 뒤로 버튼으로도 돼요">
          ← {backTo}
        </button>
        <div className="section-title bj-hist-title">사진 고르기</div>
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창의 [사진 고르기]와 같은 기능이에요">
          방주 창에서 열기
        </button>
      </div>

      {error && <div className="fv-warn jk-error">{error}</div>}
      {scan && (
        <div className="jk-scan" role="status">
          <span title={scan.text}>
            {scan.what && <b className="dp-what">{scan.what}</b>}
            {scan.text}
          </span>
          <button className="btn small" disabled={!scan.job || scan.stopping} onClick={() => stop(scan.job)}>
            중지
          </button>
          {bar(scan)}
        </div>
      )}
      {scan && <p className="muted dp-wait">다른 화면에 가 있어도 계속 읽고, 끝나면 알려 줘요. 중지해도 읽은 사진은 기억해 둬요.</p>}
      {!base && !error && <div className="empty">방주에서 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)</div>}
      {!scan && (asking || (!found && !!error)) && chooser}

      {found && opts && !scan && !asking && (
        <>
          <div className="dp-top">
            <span className="dp-cond" title={found.args.folder}>
              {whereText(found.args)}
            </span>
            <button className="btn small" disabled={!!busy} onClick={() => void start({ ...found.args, remember: false })} title="같은 폴더를 다시 읽기 (바뀐 사진만 새로 읽어요)">
              다시 찾기
            </button>
            <button className="btn small" disabled={!!busy} onClick={askExport} title="찍은 날짜·찍은 곳·여행 묶음 등을 파일 하나로 저장해요 (바탕화면 변경기·여행 플래너용)">
              정보 내보내기…
            </button>
            <button className="btn small" onClick={() => setAsking(true)}>
              폴더 바꾸기…
            </button>
          </div>
          <p className="jk-about muted" title={[found.about, ...found.tip].join("\n")}>
            {remaking ? "묶는 중…" : found.about}
          </p>
          {done && <MoveDone done={done} unit="장" where={done.where} busy={!!busy} onUndo={() => void undo()} onHistory={onHistory} onClose={() => setDone(null)} />}
          <div className="mv-bar">
            <ViewBar
              choices={[
                { label: "보기", value: modes.find((x) => x.m === opts.mode)?.text ?? "", items: modes.map(({ m, text }) => ({ label: text, hint: MODE_HINT[m], checked: m === opts.mode, onClick: () => void remake({ mode: m }) })) },
                ...ways(opts),
                {
                  label: "정렬",
                  value: `${sort.label}${look.sort ? (look.flip !== (look.sort === "name") ? " ↑" : " ↓") : look.flip ? " (거꾸로)" : ""}`,
                  title: `지금은 ${sort.text[look.flip ? 1 : 0]} · 누르면 ${sort.text[look.flip ? 0 : 1]}`,
                  onFlip: () => setLook({ flip: !look.flip }),
                  items: (Object.keys(PICK_SORTS) as PickSort[]).map((k) => ({ label: PICK_SORTS[k].label, checked: k === look.sort, hint: PICK_SORTS[k].text[k === look.sort && look.flip ? 1 : 0], onClick: () => setLook(k === look.sort ? { flip: !look.flip } : { sort: k, flip: false }) })),
                },
                { label: "모양", value: list ? "목록" : "그림", items: (["grid", "list"] as const).map((k) => ({ label: k === "grid" ? "그림" : "목록", checked: k === look.shape, onClick: () => setLook({ shape: k }) })) },
                ...(list ? [] : [{ label: "크기", value: SIZE[look.size].label, items: (["s", "m", "l"] as const).map((k) => ({ label: SIZE[k].label, checked: k === look.size, onClick: () => setLook({ size: k }) })) }]),
              ]}
            />
            <button className={"btn small dp-info-btn" + (look.info ? " on" : "")} aria-pressed={look.info} onClick={() => setLook({ info: !look.info })} title="고른 사진이나 묶음의 자세한 정보">
              자세한 정보
            </button>
          </div>
          <div className={"dp-main" + (look.info ? " with-info" : "")}>
            <div className={"mv-scroll" + (list ? " dp-list" : "") + (remaking ? " pk-wait" : "")} data-scroller>
              {!shown.length && (
                <div className="empty">
                  {hidden.size && groups.length ? (
                    <>
                      모두 숨겼어요.{" "}
                      <button className="link-btn inline" onClick={() => setHidden(new Set())}>
                        모두 보기
                      </button>
                    </>
                  ) : done?.ok ? (
                    "남은 묶음이 없어요."
                  ) : (
                    { similar: "비슷한 사진이 없어요. '같은 장면' 시간을 늘리거나 유사도를 낮춰 보세요.", fail: "실패로 보이는 사진이 없어요.", trips: "찍은 날짜가 있는 사진이 없어요.", ai: opts.ai_singles ? "AI 정보가 든 그림이 없어요. 캡처하거나 SNS로 받은 그림은 정보가 지워져서 알 수 없어요." : "묶이는 AI 그림이 없어요. '한 장뿐인 묶음'을 같이 보기로 바꿔 보세요.", all: "이 폴더에 사진이 없어요." }[mode]
                  )}
                  {!groups.length && found.ai > 0 && mode !== "ai" && mode !== "all" && (
                    <p>
                      <button className="btn small" onClick={() => void remake({ mode: "ai" })}>
                        이 폴더의 AI 그림 {num(found.ai)}장 보기
                      </button>
                    </p>
                  )}
                </div>
              )}
              <VirtualGrid sections={sections} keyOf={(f) => f.key} size={size} render={list ? row : card} head={head} isOn={(k) => sel.has(k)} onPick={set} handle={grid} scroll={kept.scroll} resetKey={[JSON.stringify(found.opts), look.sort, look.flip, list, look.size].join("|")} label="사진 묶음" />
            </div>
            {look.info && (
              <PickPanel
                api={api}
                scan={found.scan}
                turn={found.turn}
                f={aboutPhoto}
                group={aboutGroup}
                onKeep={(f) => void keep(f)}
                onOpen={open}
                onCopy={(text, what) => copy(text, what + (what.endsWith("브") || what.endsWith("트") || what.endsWith("그") ? "를" : "을"))}
                onRename={(g) => setDialog({ kind: "name", g })}
                onClock={(f, info) => setDialog({ kind: "clock", f, info })}
                onArtists={(f, info) => setDialog({ kind: "artists", f, info })}
                onClose={() => setLook({ info: false })}
              />
            )}
          </div>
          <div className="us-pickbar">
            {busy ? (
              <>
                <span role="status">
                  {busy.text}
                  {bar(busy)}
                </span>
                {busy.stop && (
                  <button className="btn small" disabled={!busy.job} onClick={() => void api.bangjuCall("job.cancel", { job: busy.job }).catch(() => {})}>
                    중지
                  </button>
                )}
              </>
            ) : (
              <>
                <span role="status">
                  {picked.length ? (
                    <>
                      <b>{num(picked.length)}장</b> 선택 · {fmtSize(picked.reduce((a, f) => a + f.size, 0))}
                    </>
                  ) : (
                    <span className="muted">{found.canCollect ? "지우거나 폴더로 모을 사진을 선택해 주세요" : "지울 사진을 선택해 주세요"}</span>
                  )}
                  {away > 0 && <span className="muted"> · 지금 안 보이는 {num(away)}장은 그대로 둬요</span>}
                </span>
                {hidden.size > 0 && (
                  <button className="btn small ghost" onClick={() => setHidden(new Set())}>
                    숨긴 묶음 {num(hidden.size)}개 다시 보기
                  </button>
                )}
                {mode === "similar" || mode === "fail" ? (
                  <button className="btn small ghost" title={mode === "similar" ? "묶음마다 ★ 남길 사진만 빼고 선택해요" : "거의 확실한 것만 선택해요"} onClick={() => setSel((s) => setMany(setMany(s, flat.map((f) => f.key), false), firstKeys(shown), true))}>
                    {mode === "similar" ? "★만 빼고 선택" : "확실한 것만 선택"}
                  </button>
                ) : (
                  <button className="btn small ghost" onClick={() => set(flat.map((f) => f.key), true)}>
                    모두 선택
                  </button>
                )}
                {picked.length > 0 && (
                  <button className="btn small ghost" onClick={() => setSel(new Set())}>
                    선택 해제
                  </button>
                )}
                {found.canCollect && (
                  <button className="btn small" disabled={!picked.length || remaking} onClick={() => setDialog({ kind: "collect", files: picked })} title="묶음 이름의 폴더로 옮겨요">
                    폴더로 모으기…
                  </button>
                )}
                <button className="btn small primary" disabled={!picked.length || remaking} onClick={() => askHold(picked)} title="Delete">
                  보관함으로 지우기…
                </button>
              </>
            )}
          </div>
        </>
      )}

      {menu && <ContextMenu x={menu.x} y={menu.y} title={menu.title} items={menu.items} onClose={() => setMenu(null)} />}
      {view && near2 && (
        <PhotoViewer
          api={api}
          list={photos}
          at={photos[near.indexOf(near2)]}
          onMove={(p) => setView(photoOf(p))}
          onClose={closeView}
          onDelete={(p) => askHold([photoOf(p)])}
          menu={(p) => fileMenu(photoOf(p), true)}
          onOpen={(p) => doing(() => api.openFile(p.path))}
          onMaximize={onMaximize}
          note={(p) => {
            const f = photoOf(p);
            return mode === "similar" ? `${f.keep ? "★ 남길 사진" : f.why} · 선명함 ${f.info}` : f.info;
          }}
          tools={(p) => {
            const f = photoOf(p);
            const on = sel.has(f.key);
            return [
              { key: "s", label: on ? "✓ 선택함" : "선택", title: found?.canCollect ? "지우거나 모을 사진으로 선택" : "지울 사진으로 선택", on, disabled: f.keep, onClick: () => toggle(f) },
              ...(mode === "similar" ? [{ key: "k", label: f.keep ? "★ 남길 사진" : "☆ 남기기", title: "이 사진을 남기기", on: f.keep, disabled: f.keep, onClick: () => void keep(f) }] : []),
            ];
          }}
        />
      )}
      {dialog?.kind === "name" && <FolderNameDialog group={dialog.g} onSave={(name) => void rename(dialog.g, name)} onClose={() => setDialog(null)} />}
      {dialog?.kind === "clock" && <ClockDialog f={dialog.f} info={dialog.info} onSave={(time) => void fix("photos.clock", { item: dialog.f.n, time }, time ? "사진기 시계를 맞췄어요. 같은 기종의 사진에 모두 써요." : "사진기 시계를 원래대로 돌렸어요.")} onClose={() => setDialog(null)} />}
      {dialog?.kind === "artists" && <ArtistDialog f={dialog.f} info={dialog.info} onSave={(marks) => void fix("photos.artists", { item: dialog.f.n, marks }, "작가 태그를 고쳤어요. 다른 그림에도 똑같이 써요.")} onClose={() => setDialog(null)} />}
      {dialog?.kind === "collect" && found && (
        <CollectDialog
          api={api}
          ask={{ scan: found.scan, turn: found.turn, items: dialog.files.map((f) => f.n) }}
          count={dialog.files.length}
          start={found.args.folder}
          onClose={() => setDialog(null)}
          onGo={(to) => {
            const items = dialog.files.map((f) => f.n);
            setDialog(null);
            void move("photos.collect", { items, base: to }, "폴더로 옮기는 중…", `'${nameOf(to) || to}' 안의 폴더로`);
          }}
        />
      )}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </div>
  );
}
