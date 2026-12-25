// 0.19.0: 모아 in 의 방주 [중복 찾기] (방주 1.19.0 의 dups.* 주문, 방주 창 [중복 찾기]와 같은 core/dupjob.py).
// 찾기는 읽기만 한다. 묶음마다 ★ 남길 파일은 고를 수 없고, 처음에는 '안전'만 골라 둔다. 지운 것은 보관함으로 — [기록]에서 되돌린다.
// 찾는 동안 다른 화면에 가도 방주가 계속 찾는다 — 돌아오면 dups.options 의 last 로 이어서 보여 준다. 계산은 lib/dups.ts.
// 사진·영상·음악·용량 보기·파일 찾기의 오른쪽 클릭 메뉴에서도 온다 (sendToDup).

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { errorText, type Api } from "../lib/api";
import { deleteRow } from "../lib/deleteKey";
import { setMany } from "../lib/dragPick";
import { takeDrops } from "../lib/dropTarget";
import { arrange, holdLines, keepIn, LEVEL, ONLY, ONLY_HINT, openWith, pickable, pickedOf, safeKeys, SORTS, toGroup, whatText, type DupFile, type DupGroup, type DupOnly, type DupSort } from "../lib/dups";
import { dayText } from "../lib/gallery";
import { step, type Section } from "../lib/grid";
import { nameOf } from "../lib/media";
import { player } from "../lib/player";
import { useSideButtons } from "../lib/stops";
import { useAhead } from "../lib/thumbs";
import type { DupArgs, DupGroupRaw, DupInfo, DupKind, DupOptions, DupResult, JunkDone, Photo, Video } from "../lib/types";
import { useVideoOpen, videoPlayer } from "../lib/videoPlayer";
import { isViewable } from "../lib/viewable";
import { fmtSize } from "./BangjuHistory";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { FilePic } from "./FilePic";
import { useBangjuJob } from "./GameTools";
import { CheckIcon, CloseIcon, PlayIcon, StarIcon } from "./Icons";
import { MoveDone } from "./MoveDone";
import { PhotoViewer } from "./PhotoViewer";
import { MiddleEllipsis } from "./Table";
import { ViewBar } from "./ViewBar";
import { VirtualGrid, type GridHandle } from "./VirtualGrid";

const num = (n: number) => n.toLocaleString();
const low = (p: string) => p.replace(/[\\/]+$/, "").toLowerCase();
const SIZE = { s: { label: "작게", min: 150 }, m: { label: "보통", min: 210 }, l: { label: "크게", min: 320 } };
const THRESHOLDS = [80, 85, 88, 90, 92, 95, 97, 100];
const KIND: Record<string, string> = { video: "영상", image: "이미지", audio: "소리", archive: "압축파일", document: "문서", program: "프로그램", other: "기타" };

interface Look {
  /** 그림으로 볼지 목록으로 볼지 ("" = 찾은 것에 맞게) */
  shape: "" | "grid" | "list";
  size: keyof typeof SIZE;
  sort: DupSort;
  flip: boolean;
  /** 0.19.1: '자세한 이유' 칸을 열어 두었는지 */
  info: boolean;
}
const SAVE = "moa.dups";
function savedLook(): Look {
  const first: Look = { shape: "", size: "m", sort: "free", flip: false, info: false };
  try {
    const v = JSON.parse(localStorage.getItem(SAVE) ?? "{}") as Partial<Look>;
    return { shape: v.shape === "grid" || v.shape === "list" ? v.shape : "", size: v.size && SIZE[v.size] ? v.size : "m", sort: v.sort && SORTS[v.sort] ? v.sort : "free", flip: v.flip === true, info: v.info === true };
  } catch {
    return first;
  }
}

interface Form {
  folders: string[];
  keep: string[];
  kind: DupKind;
  min_mb: number;
  compare: "exact" | "similar";
  threshold: number;
  audio: boolean;
  fine: boolean;
}
interface Found {
  scan: string;
  state: DupResult["state"];
  args: DupResult["args"];
  about: string;
  tip: string[];
  threshold: number;
  groups: DupGroup[];
}
/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로 */
const kept = {
  form: null as Form | null,
  scan: "",
  sel: new Set<string>(),
  hidden: new Set<string>(),
  only: "all" as DupOnly,
  kind: "",
  scroll: { top: 0 },
  done: null as JunkDone | null,
  pending: null as DupArgs | null,
};
/** 다른 화면에서 여기로: 이 폴더에서, 또는 이 파일과 같은 것 찾기 (그다음 이 화면을 연다) */
export function sendToDup(want: DupArgs) {
  kept.pending = want;
}
let onScreen = false;
/** 이 화면을 보고 있는지 (안 보고 있을 때 끝나면 App 이 알려 준다) */
export const dupOnScreen = () => onScreen;

/** 0.19.1 '자세한 이유' 칸 (사용자 요청 12-24): 왜 같은 파일로 봤는지, 왜 안전·주의인지, 왜 저 파일을 남기는지, 남길 파일과 무엇이 다른지.
 *  글은 모두 방주가 준다 (dups.info — 방주 창의 설명 칸·[나란히 비교]와 같은 것). */
function Details({ api, scan, f, group, onKeep, onOpen, onClose }: { api: Api; scan: string; f: DupFile | null; group: DupGroup | undefined; onKeep: (f: DupFile) => void; onOpen: (f: DupFile) => void; onClose: () => void }) {
  const [got, setGot] = useState<{ key: string; info?: DupInfo; error?: string } | null>(null);
  // 남길 파일을 바꾸면 이유도 달라진다
  const key = f && group ? `${scan}|${f.n}|${group.files.map((x) => x.key + x.level).join()}` : "";
  useEffect(() => {
    if (!f || !key) return;
    let on = true;
    const t = window.setTimeout(() => {
      api.bangjuCall<DupInfo>("dups.info", { scan, item: f.n }).then(
        (info) => on && setGot({ key, info }),
        (e) => on && setGot({ key, error: errorText(e) }),
      );
    }, 120); // 화살표로 빨리 지나가는 것은 묻지 않는다
    return () => {
      on = false;
      window.clearTimeout(t);
    };
    // key 에 다 들어 있다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, key]);
  const now = got?.key === key ? got : null;
  const info = now?.info;
  const other = info && group?.files.find((x) => x.n === info.other);
  const shot = (x: DupFile, who: string) => (
    <button className="dp-info-shot" title={`${x.path}\n누르면 열어 봐요`} onClick={() => onOpen(x)}>
      <span className="dp-pic">
        <FilePic api={api} f={x} px={256} />
      </span>
      <span>
        {x.level === "keep" && <StarIcon width={12} height={12} />} {who}
      </span>
    </button>
  );
  return (
    <aside className="dp-info" aria-label="자세한 이유">
      <div className="dp-info-top">
        <b title={f?.path}>{f ? f.name : "자세한 이유"}</b>
        {f && <em className={"dp-level " + f.level}>{LEVEL[f.level]}</em>}
        <button className="icon-btn small" aria-label="자세한 이유 닫기" title="닫기" onClick={onClose}>
          <CloseIcon width={12} height={12} />
        </button>
      </div>
      {!f ? (
        <p className="muted">목록에서 파일을 하나 고르면 이유가 나와요. (오른쪽 클릭, 화살표 키, 또는 '안전'·'주의' 글자를 누르기)</p>
      ) : (
        <div className="dp-info-body">
          {f.level !== "keep" && (
            <section>
              <h5>{f.level === "safe" ? "왜 안전한가요?" : f.level === "danger" ? "왜 위험한가요?" : "왜 주의해야 하나요?"}</h5>
              <ul>
                {f.why.map((w) => (
                  <li key={w}>{w}</li>
                ))}
              </ul>
            </section>
          )}
          {now?.error && <p className="error-text">{now.error}</p>}
          {!now && <p className="muted">방주가 두 파일을 비교하는 중…</p>}
          {info && (
            <>
              <section>
                <h5>{f.level === "keep" ? "왜 이 파일을 남기나요?" : "왜 같은 파일로 봤나요?"}</h5>
                <p>{info.why}</p>
              </section>
              {f.level !== "keep" && info.keep && (
                <section>
                  <h5>왜 다른 파일을 남기나요?</h5>
                  <p>{info.keep}</p>
                  <button className="btn small" onClick={() => onKeep(f)}>
                    <StarIcon width={13} height={13} /> 대신 이 파일을 남기기
                  </button>
                </section>
              )}
              {other && (
                <section className="cmp">
                  <h5>두 파일 비교</h5>
                  {["photo", "video"].includes(openWith(f.path)) && (
                    <div className="dp-info-shots">
                      {shot(f, "이 파일")}
                      {shot(other, f.level === "keep" ? "비교한 파일" : "남길 파일")}
                    </div>
                  )}
                  <table>
                    <thead>
                      <tr>
                        <th />
                        <th>이 파일</th>
                        <th>{f.level === "keep" ? "비교한 파일" : "★ 남길 파일"}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {info.rows.map(([what, a, b, differs]) => (
                        <tr key={what} className={differs ? "differs" : undefined}>
                          <td>{what}</td>
                          <td>{a}</td>
                          <td>{b}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p className="muted">색이 있는 굵은 글자가 서로 다른 곳이에요.</p>
                </section>
              )}
              {info.places.length > 0 && (
                <section>
                  <h5>이 위치는</h5>
                  {info.places.map((p) => (
                    <p key={p}>{p}</p>
                  ))}
                </section>
              )}
              <section>
                <h5>지우면?</h5>
                <p>{info.impact}</p>
              </section>
            </>
          )}
        </div>
      )}
    </aside>
  );
}

interface Props {
  api: Api;
  backTo: string;
  onBack: () => void;
  onOpenWindow: () => void;
  onHistory: () => void;
  onToast: (msg: string) => void;
  onMaximize: () => void;
}

export function DupView({ api, backTo, onBack, onOpenWindow, onHistory, onToast, onMaximize }: Props) {
  const [opts, setOpts] = useState<DupOptions | null>(null);
  const [form, setForm] = useState<Form | null>(kept.form);
  /** 찾을 곳과 기준을 고르는 화면이 열려 있는지 */
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [scan, setScan] = useState<{ job: string; done: number; total: number; text: string; what: string; stopping?: boolean } | null>(null);
  const [found, setFound] = useState<Found | null>(null);
  const [sel, setSel] = useState<Set<string>>(kept.sel);
  const [hidden, setHidden] = useState<Set<string>>(kept.hidden);
  const [only, setOnly] = useState<DupOnly>(kept.only);
  const [kind, setKind] = useState(kept.kind);
  const [look, setLookState] = useState<Look>(savedLook);
  const [cur, setCur] = useState(-1);
  /** '자세한 이유' 칸에 나오는 파일 */
  const [about, setAbout] = useState<string | null>(null);
  const [view, setView] = useState<DupFile | null>(null);
  const [busy, setBusy] = useState<{ job: string; stop: boolean; done: number; total: number; text: string } | null>(null);
  const [done, setDone] = useState<JunkDone | null>(kept.done);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const run = useBangjuJob(api);
  const grid = useRef<GridHandle<DupFile> | null>(null);
  const alive = useRef(true);
  const scanRef = useRef(scan);
  scanRef.current = scan;
  Object.assign(kept, { sel, hidden, only, kind, done });
  const setLook = (patch: Partial<Look>) => {
    const next = { ...look, ...patch };
    setLookState(next);
    try {
      localStorage.setItem(SAVE, JSON.stringify(next));
    } catch {
      /* 기억하지 못해도 보는 데는 상관없다 */
    }
  };
  const change = (patch: Partial<Form>) => setForm((f) => (f ? (kept.form = { ...f, ...patch }) : f));

  // ---------- 찾은 것 받기 ----------
  /** fresh = 방금 찾은 것 (안전한 것을 골라 둔다). 아니면 고르던 그대로 */
  const load = useCallback(
    async (fresh: boolean): Promise<Found | null> => {
      const raw: DupGroupRaw[] = [];
      let r = await api.bangjuCall<DupResult>("dups.result", { offset: 0 });
      if (!r.scan || !r.groups || (r.state !== "done" && r.state !== "stopped")) return null;
      const first = r;
      for (;;) {
        raw.push(...(r.groups ?? []));
        if (!r.next) break;
        r = await api.bangjuCall<DupResult>("dups.result", { offset: r.next });
        if (r.scan !== first.scan) return null; // 그 사이 다시 찾았다
      }
      if (!alive.current) return null;
      const groups = raw.map(toGroup);
      const got: Found = { scan: first.scan, state: first.state, args: first.args, about: first.about ?? "", tip: first.tip ?? [], threshold: first.threshold ?? first.args.threshold, groups };
      setFound(got);
      setAsking(false);
      if (fresh || kept.scan !== first.scan) {
        kept.scan = first.scan;
        kept.scroll.top = 0;
        setSel(new Set(safeKeys(groups)));
        setHidden(new Set());
        setOnly("all");
        setKind("");
        setCur(-1);
        setAbout(null);
      } else {
        const there = new Set(groups.flatMap((g) => g.files.map((f) => f.key)));
        setSel((s) => new Set([...s].filter((k) => there.has(k))));
      }
      return got;
    },
    [api],
  );

  // ---------- 찾기 ----------
  const early = useRef(new Set<string>()); // 끝 알림이 주문의 답보다 먼저 온 일
  const start = useCallback(
    async (args: DupArgs, what: string) => {
      if (scanRef.current) return;
      setError(null);
      setDone(null);
      setScan({ job: "", done: 0, total: 0, text: "파일 목록을 모으는 중…", what });
      try {
        const { job } = await api.bangjuCall<{ job: string }>("dups.scan", { ...args });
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
    void api
      .onBangjuEvent((ev) => {
        const s = scanRef.current;
        if (ev.cmd !== "dups.scan" || !ev.job || !s || (s.job && s.job !== ev.job)) return;
        if (ev.event === "job.progress") setScan({ ...s, job: ev.job, done: ev.done ?? 0, total: ev.total ?? 0, text: s.stopping ? s.text : ev.text || s.text });
        else if (ev.event === "job.done" || ev.event === "job.failed") {
          if (!s.job) early.current.add(ev.job);
          setScan(null);
          if (ev.event === "job.done") void loadRef.current(true).catch(fail);
          // 중지해도 거기까지 찾은 것이 있으면 보여 준다
          else if (ev.error?.code === "cancelled") void loadRef.current(true).then((r) => !r && alive.current && setError("찾기를 중지했어요. 아직 비교한 파일이 없어요."), fail);
          else setError(ev.error?.message ?? "찾지 못했어요.");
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
        const o = await api.bangjuCall<DupOptions>("dups.options");
        if (!alive.current) return;
        setOpts(o);
        const mine: Form = kept.form ?? { folders: o.folders, keep: o.keep, kind: o.kind, min_mb: o.min_mb, compare: o.compare, threshold: o.threshold, audio: o.audio, fine: o.fine };
        setForm(mine);
        const want = kept.pending;
        kept.pending = null;
        if (o.last?.state === "run") {
          setScan({ job: o.last.scan, done: 0, total: 0, text: "찾는 중…", what: o.last.only ? `'${nameOf(o.last.only)}'와 같은 파일` : "" });
          if (want) onToast("하던 검색이 있어서 이어서 보여 줘요. 끝나거나 중지한 뒤에 다시 해 주세요.");
        } else if (want) {
          const args = { compare: want.only ? ("exact" as const) : mine.compare, threshold: mine.threshold, audio: mine.audio, fine: want.only ? false : mine.fine, min_mb: want.only ? 0 : mine.min_mb, kind: mine.kind, ...want, remember: false };
          void start(args, whatText({ ...args, only: want.only ?? "" }, o.kinds, args.threshold));
        } else if (!((o.last?.state === "done" || o.last?.state === "stopped") && (await loadRef.current(false)))) setAsking(true);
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
    setScan((s) => (s ? { ...s, stopping: true, text: "중지하는 중… 여기까지 찾은 것을 정리해요" } : s));
    void api.bangjuCall("job.cancel", { job }).catch(() => {});
  };
  const find = () => {
    if (!form || !opts) return;
    void start({ ...form, remember: true }, whatText({ ...form, only: "" }, opts.kinds, form.threshold));
  };
  /** 방금 찾은 것과 같은 곳에서 기준만 바꿔 다시 */
  const again = (patch: Partial<DupArgs>) => {
    if (!found || !opts) return;
    const a = { ...found.args, ...patch };
    void start({ ...a, remember: false }, whatText(a, opts.kinds, a.threshold));
  };

  // ---------- 찾을 곳 ----------
  const addFolders = useCallback((paths: string[]) => {
    setForm((f) => {
      if (!f) return f;
      const have = new Set(f.folders.map(low));
      return (kept.form = { ...f, folders: [...f.folders, ...paths.filter((p) => !have.has(low(p)))] });
    });
    setAsking(true);
  }, []);
  useEffect(
    () =>
      takeDrops({
        title: "여기에 놓으면 찾을 폴더에 들어가요",
        hint: "폴더만 들어가요. 안의 하위 폴더까지 찾아요",
        onDrop: (paths) =>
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
  const dropFolder = (p: string) => form && change({ folders: form.folders.filter((x) => x !== p), keep: form.keep.filter((x) => x !== p) });

  // ---------- 목록 ----------
  const groups = useMemo(() => found?.groups ?? [], [found]);
  const kinds = useMemo(() => [...new Set(groups.map((g) => g.kind))], [groups]);
  const shown = useMemo(() => arrange(groups, { only, kind: kinds.includes(kind as never) ? kind : "", sort: look.sort, flip: look.flip, hidden }), [groups, kinds, only, kind, look.sort, look.flip, hidden]);
  const byKey = useMemo(() => new Map(groups.flatMap((g) => g.files.map((f) => [f.key, f] as const))), [groups]);
  const groupOf = useMemo(() => new Map(groups.flatMap((g) => g.files.map((f) => [f.key, g] as const))), [groups]);
  const sections = useMemo<Section<DupFile>[]>(() => shown.map((g) => ({ key: g.key, title: g.what, items: g.files })), [shown]);
  const flat = useMemo(() => shown.flatMap((g) => g.files), [shown]);
  const picked = useMemo(() => pickedOf(shown, sel), [shown, sel]);
  const away = useMemo(() => pickedOf(groups, sel).length - picked.length, [groups, sel, picked]);
  const free = useMemo(() => groups.reduce((a, g) => a + g.free, 0), [groups]);
  const list = (look.shape || (found && (found.args.kind === "audio" || found.args.kind === "all" || kinds.every((k) => k !== "video" && k !== "image")) ? "list" : "grid")) === "list";

  // 고른 칸이 바뀌면 이유도 그 파일로. 정렬·거르기가 바뀌어도 보던 파일은 그대로
  const flatRef = useRef(flat);
  flatRef.current = flat;
  useEffect(() => {
    const f = flatRef.current[cur];
    if (f) setAbout(f.key);
  }, [cur]);
  const showInfo = (f: DupFile) => {
    setAbout(f.key);
    setCur(flat.indexOf(f));
    setLook({ info: true });
  };

  /** 끌기·Ctrl+누르기·전체 선택: 남길 파일은 못 고르고, 위험한 것은 빼고 */
  const told = useRef(0);
  const set = useCallback(
    (keys: string[], on: boolean) => {
      if (!on) return setSel((s) => setMany(s, keys, false));
      const r = pickable(byKey, keys);
      if (r.danger && Date.now() - told.current > 6000) {
        told.current = Date.now();
        onToast("'위험'은 빼고 선택했어요. 체크를 하나씩 누르면 이유를 보고 선택할 수 있어요.");
      }
      if (r.keys.length) setSel((s) => setMany(s, r.keys, true));
    },
    [byKey, onToast],
  );
  /** 체크 하나 */
  const toggle = (f: DupFile) => {
    if (f.level === "keep") return onToast("★ 남길 파일은 지울 수 없어요. 다른 파일의 ★을 누르면 남길 파일을 바꿀 수 있어요.");
    if (sel.has(f.key) || f.level !== "danger") return setSel((s) => setMany(s, [f.key], !s.has(f.key)));
    setAsk({ title: "위험한 파일이에요", lines: [f.name, ...f.why, "그래도 선택할까요?"], confirmText: "선택", careful: true, onConfirm: () => setSel((s) => setMany(s, [f.key], true)) });
  };
  const setGroup = (g: DupGroup, on: boolean) => set(g.files.map((f) => f.key), on);

  // ---------- 남길 파일 · 유사도 ----------
  const keep = async (ids: number[]) => {
    if (!found || busy || !ids.length) return;
    try {
      const r = await api.bangjuCall<{ scan: string; groups: DupGroupRaw[] }>("dups.keep", { scan: found.scan, items: ids });
      const fresh = new Map(r.groups.map((g) => [String(g.g), toGroup(g)]));
      setFound((f) => (f && f.scan === r.scan ? { ...f, groups: f.groups.map((g) => fresh.get(g.key) ?? g) } : f));
      // 바뀐 묶음은 처음처럼 안전한 것만 (방주 창과 같게)
      const all = [...fresh.values()];
      const safe = safeKeys(all);
      setSel((s) => setMany(setMany(s, all.flatMap((g) => g.files.map((f) => f.key)), false), safe, true));
      if (all.length > 1) onToast(`묶음 ${num(all.length)}개의 남길 파일을 바꿨어요.`);
    } catch (e) {
      onToast(errorText(e));
    }
  };
  const regroup = async (threshold: number) => {
    if (!found || busy) return;
    try {
      await api.bangjuCall("dups.regroup", { scan: found.scan, threshold });
      kept.scan = ""; // 묶음이 달라졌으니 처음처럼 다시 골라 둔다
      await load(false);
    } catch (e) {
      onToast(errorText(e));
    }
  };

  // ---------- 옮기기 · 되돌리기 ----------
  const hold = async (files: DupFile[]) => {
    if (!found || busy) return;
    const text = "보관함으로 옮기는 중…";
    setBusy({ job: "", stop: true, done: 0, total: 0, text });
    setDone(null);
    try {
      const ev = await run(
        "dups.hold",
        { scan: found.scan, items: files.map((f) => f.n), danger: files.some((f) => f.level === "danger"), confirmed: true },
        (p) => setBusy((b) => (b ? { ...b, done: p.done, total: p.total, text: p.text || text } : b)),
        (job) => setBusy((b) => (b ? { ...b, job } : b)),
      );
      if (ev.event === "job.failed") onToast(ev.error?.code === "cancelled" ? "중지했어요. 그때까지 옮긴 것은 [기록]에서 되돌릴 수 있어요." : (ev.error?.message ?? "옮기지 못했어요."));
      else setDone(ev.result as JunkDone);
      const now = await load(false);
      setView((v) => {
        if (!v || !now) return v;
        // 크게 보던 사진을 지웠으면 그 묶음에 남은 사진으로
        const same = groupOf.get(v.key)?.key;
        const left = now.groups.find((g) => g.key === same)?.files ?? [];
        return left.find((f) => f.key === v.key) ?? left.find((f) => openWith(f.path) === "photo") ?? null;
      });
    } catch (e) {
      onToast(errorText(e));
    } finally {
      if (alive.current) setBusy(null);
    }
  };
  const askHold = (files: DupFile[]) => {
    const go = files.filter((f) => f.level !== "keep");
    if (busy) return;
    if (!go.length) return onToast("★ 남길 파일은 지울 수 없어요. 다른 파일의 ★을 누르면 남길 파일을 바꿀 수 있어요.");
    setAsk({ title: "중복 파일 지우기", lines: holdLines(go, fmtSize), confirmText: "보관함으로", careful: go.some((f) => f.level === "danger"), onConfirm: () => void hold(go) });
  };
  const undo = async () => {
    if (!done?.batch || busy) return;
    setBusy({ job: "", stop: false, done: 0, total: 0, text: "되돌리는 중…" });
    try {
      const ev = await run("history.restore", { batches: [done.batch], confirmed: true }, (p) => setBusy((b) => (b ? { ...b, done: p.done, total: p.total } : b)));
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

  // ---------- 열어 보기 ----------
  const doing = (fn: () => Promise<unknown>) => void fn().catch((e) => onToast(errorText(e)));
  const photoOf = useCallback((f: DupFile): Photo => ({ path: f.path, size: f.size, mtime: f.mtime, video: false, cloud: false }), []);
  const near = useMemo(() => (view ? (groupOf.get(view.key)?.files ?? [view]).filter((f) => openWith(f.path) === "photo") : []), [view, groupOf]);
  const photos = useMemo(() => near.map(photoOf), [near, photoOf]);
  const lastView = useRef<string | null>(null);
  const open = (f: DupFile) => {
    lastView.current = null;
    const same = groupOf.get(f.key)?.files ?? [f];
    const how = openWith(f.path);
    if (how === "photo") return setView(f);
    if (how === "video") {
      const videos = same.filter((x) => openWith(x.path) === "video").map((x): Video => ({ path: x.path, size: x.size, mtime: x.mtime, secs: 0, codec: "", cloud: false }));
      return void videoPlayer.open(videos.find((v) => v.path === f.path)!, videos, undefined, true);
    }
    if (how === "song") {
      const songs = same.filter((x) => openWith(x.path) === "song").map((x) => ({ path: x.path, size: x.size, mtime: x.mtime, title: x.name, artist: "", album: "", albumArtist: "", track: 0, disc: 0, secs: 0, cloud: false }));
      if (player.play(songs, songs.find((s) => s.path === f.path))) return;
    }
    doing(() => (isViewable(f.name) ? api.openFile(f.path) : api.revealPath(f.path)));
  };
  const closeView = () => {
    lastView.current = view?.key ?? null;
    videoPlayer.forget();
    const i = view ? flat.indexOf(view) : -1;
    setView(null);
    setCur(i);
    grid.current?.reveal(i);
  };
  // 마우스 뒤로 = 크게 보기 닫기 → 조건 고르기 닫기 → 앞 화면으로. 앞으로 = 방금 보던 것
  useSideButtons((d) => {
    if (videoPlayer.get().item || menu || ask) return false;
    if (d < 0) {
      if (view) closeView();
      else if (asking && found) setAsking(false);
      else onBack();
    } else if (view) return false;
    else if (lastView.current && byKey.has(lastView.current)) setView(byKey.get(lastView.current)!);
    else return videoPlayer.again();
  });
  useEffect(() => videoPlayer.forget(), []);

  // ---------- 키: 화살표 = 옮겨 가기, Enter = 열어 보기, Space = 선택, Delete = 지우기, Esc = 선택 해제 ----------
  const live = useRef({ cur, flat, sel, picked, open, toggle, askHold, layer: false });
  live.current = { cur, flat, sel, picked, open, toggle, askHold, layer: !!view || !!menu || !!ask || asking || !!scan || !found };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const v = live.current;
      if (v.layer || videoPlayer.get().item || e.isComposing || e.ctrlKey || e.altKey || e.metaKey || e.shiftKey || document.querySelector(".modal-backdrop, .menu-backdrop") || document.body.classList.contains("picking")) return;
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
  const copy = (paths: string[]) =>
    void navigator.clipboard.writeText(paths.join("\n")).then(
      () => onToast(paths.length > 1 ? `경로 ${num(paths.length)}개를 복사했어요` : "경로를 복사했어요"),
      () => onToast("복사하지 못했어요."),
    );
  const fileMenu = (f: DupFile, inView = false): MenuItem[] => {
    const many = !inView && sel.has(f.key) && picked.length > 1 ? picked : null;
    if (many)
      return [
        { label: `경로 ${num(many.length)}개 복사`, onClick: () => copy(many.map((x) => x.path)) },
        { label: "선택 해제", onClick: () => setSel(new Set()) },
        { label: `${num(many.length)}개 보관함으로 지우기…`, danger: true, deleteKey: true, separatorBefore: true, onClick: () => askHold(many) },
      ];
    const how = openWith(f.path);
    const here = keepIn(shown, f.folder);
    return [
      ...(inView ? [] : [{ label: how === "photo" ? "크게 보기" : how === "video" ? "재생" : how === "song" ? "들어 보기" : isViewable(f.name) ? "열기" : "폴더에서 보기", hint: "Enter", onClick: () => open(f) }]),
      { label: "자세한 이유 보기", onClick: () => (inView && setView(null), showInfo(f)) },
      ...(f.level === "keep" ? [] : [{ label: "이 파일을 남기기 ★", onClick: () => void keep([f.n]) }]),
      ...(here.length > 1 && !inView ? [{ label: `이 폴더의 파일을 모두 남기기 (묶음 ${num(here.length)}개)`, onClick: () => void keep(here) }] : []),
      ...(how && isViewable(f.name) ? [{ label: "다른 프로그램으로 열기", separatorBefore: true, onClick: () => doing(() => api.openFile(f.path)) }] : []),
      ...(how || isViewable(f.name) ? [{ label: "폴더에서 보기", separatorBefore: !how, onClick: () => doing(() => api.revealPath(f.path)) }] : []),
      { label: "경로 복사", onClick: () => copy([f.path]) },
      ...(f.level === "keep" ? [] : [{ label: "보관함으로 지우기…", danger: true, deleteKey: true, separatorBefore: true, onClick: () => askHold([f]) }]),
    ];
  };
  const groupMenu = (g: DupGroup): MenuItem[] => {
    const on = g.files.some((f) => sel.has(f.key));
    return [
      { label: on ? "이 묶음 선택 해제" : "이 묶음 모두 선택", onClick: () => setGroup(g, !on) },
      { label: "경로 모두 복사", onClick: () => copy(g.files.map((f) => f.path)) },
      {
        label: "이 묶음 목록에서 숨기기",
        separatorBefore: true,
        onClick: () => {
          setGroup(g, false);
          setHidden((s) => setMany(s, [g.key], true));
        },
      },
    ];
  };

  // ---------- 그리기 ----------
  const min = SIZE[look.size].min;
  const px = min * 1.2 * (window.devicePixelRatio || 1) > 256 ? 512 : 256;
  const size = useMemo(() => (list ? { min: 0, gap: 0, cellH: 34, headH: 40 } : { min, gap: 8, ratio: 0.68, extra: 96, headH: 44 }), [list, min]);
  const shots = useMemo(() => (list ? [] : flat.filter((f) => ["photo", "video"].includes(openWith(f.path)))), [list, flat]);
  useAhead(api, shots, px, { rest: useVideoOpen() });

  const star = (f: DupFile): ReactNode => (
    <button
      className={"dp-star" + (f.level === "keep" ? " on" : "")}
      tabIndex={-1}
      aria-label={f.level === "keep" ? "남길 파일" : `${f.name}을(를) 남기기`}
      title={f.level === "keep" ? `남길 파일\n${f.why.join("\n")}` : "이 파일을 남기기"}
      onClick={() => f.level !== "keep" && void keep([f.n])}
    >
      <StarIcon width={15} height={15} />
    </button>
  );
  const check = (f: DupFile) => (
    <button className={"dp-check" + (sel.has(f.key) ? " on" : "")} role="checkbox" aria-checked={sel.has(f.key)} tabIndex={-1} aria-label={`${f.name} 선택`} title="지울 파일로 선택 (Space, 끌기, Ctrl+누르기로도 돼요)" onClick={() => toggle(f)}>
      <CheckIcon width={13} height={13} strokeWidth={3} />
    </button>
  );
  const badge = (f: DupFile) => (
    <button className={"dp-level " + f.level} tabIndex={-1} title="누르면 자세한 이유를 보여 줘요" onClick={() => showInfo(f)}>
      {LEVEL[f.level]}
    </button>
  );
  const wrap = (f: DupFile, i: number) => ({
    "data-pick": f.key,
    "aria-selected": sel.has(f.key),
    title: `${f.path}\n${dayText(f.mtime)} · ${f.size.toLocaleString()}바이트\n\n${LEVEL[f.level]}: ${f.why.join("\n")}`,
    onContextMenu: (e: { preventDefault(): void; clientX: number; clientY: number }) => {
      e.preventDefault();
      setCur(i);
      setMenu({ x: e.clientX, y: e.clientY, title: f.name, items: fileMenu(f) });
    },
  });
  const state = (f: DupFile, i: number) => (f.level === "keep" ? " keep" : "") + (sel.has(f.key) ? " picked" : "") + (cur === i ? " cur" : "");
  const card = (f: DupFile, i: number, style: CSSProperties) => (
    <div
      key={f.key}
      role="gridcell"
      className={"dp-card" + state(f, i)}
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
        {openWith(f.path) === "video" && (
          <span className="ph-video">
            <PlayIcon width={16} height={16} />
          </span>
        )}
        {f.level !== "keep" && check(f)}
        {star(f)}
      </div>
      <b>{f.name}</b>
      <span className="dp-line">
        {badge(f)} {f.sim}
      </span>
      <button className={"dp-line dp-why " + f.level} tabIndex={-1} title={f.why.join("\n") + "\n\n누르면 자세한 이유를 보여 줘요"} onClick={() => showInfo(f)}>
        {f.why[0]}
      </button>
      <span className="dp-line muted">{[fmtSize(f.size), f.about].filter(Boolean).join(" · ")}</span>
      <span className="dp-line muted">
        <MiddleEllipsis text={f.folder} />
      </span>
    </div>
  );
  const row = (f: DupFile, i: number, style: CSSProperties) => (
    <div key={f.key} role="row" className={"dp-row" + state(f, i)} style={style} {...wrap(f, i)} onClick={(e) => !(e.target as HTMLElement).closest("button") && setCur(i)} onDoubleClick={(e) => !(e.target as HTMLElement).closest("button") && open(f)}>
      {f.level === "keep" ? <span /> : check(f)}
      {star(f)}
      <span className="dp-name">{f.name}</span>
      <span>{badge(f)}</span>
      <span className="dp-cell">{f.sim}</span>
      <span className="dp-cell right">{fmtSize(f.size)}</span>
      <span className="dp-cell wide">{f.about}</span>
      <span className="dp-cell">
        <MiddleEllipsis text={f.folder} />
      </span>
    </div>
  );
  const head = (s: Section<DupFile>) => {
    const g = groupOf.get(s.items[0].key);
    if (!g) return null;
    const can = g.files.filter((f) => f.level !== "keep" && f.level !== "danger");
    const on = g.files.filter((f) => sel.has(f.key)).length;
    return (
      <div className="dp-head" onContextMenu={(e) => (e.preventDefault(), setMenu({ x: e.clientX, y: e.clientY, title: g.similar ? `${g.what} ${g.g}` : `그룹 ${g.g}`, items: groupMenu(g) }))}>
        <button className={"dp-check" + (on ? (on >= can.length ? " on" : " some") : "")} role="checkbox" aria-checked={on ? (on >= can.length ? true : "mixed") : false} aria-label="이 묶음 선택" title="이 묶음에서 남길 파일만 빼고 모두 선택 / 해제" onClick={() => setGroup(g, !on)}>
          <CheckIcon width={13} height={13} strokeWidth={3} />
        </button>
        <b>
          {g.similar ? g.what : "똑같은 파일"} {num(g.files.length)}개
        </b>
        <span className="muted">지우면 {fmtSize(g.free)} 늘어나요</span>
        <span className="rn-gap" />
        <button className="link-btn inline" title="목록에서만 안 보이게 해요 (파일은 그대로)" onClick={() => (setGroup(g, false), setHidden((h) => setMany(h, [g.key], true)))}>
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
  const sort = SORTS[look.sort];
  const similar = found?.args.compare === "similar";

  const chooser = form && opts && (
    <div className="dp-ask">
      <fieldset className="dp-form" disabled={!!scan || !!busy}>
        <section>
          <h4>
            찾을 폴더 <span className="muted">하위 폴더까지</span>
          </h4>
          {form.folders.length > 0 ? (
            <ul className="jk-folders">
              {form.folders.map((f) => {
                const on = form.keep.some((k) => low(k) === low(f));
                return (
                  <li key={f} title={f} {...deleteRow(() => dropFolder(f))}>
                    <MiddleEllipsis text={f} tail={24} />
                    <button className={"dp-side" + (on ? " on" : "")} aria-pressed={on} title="같은 파일이 여러 폴더에 있으면 이 폴더의 것을 남겨요" onClick={() => change({ keep: on ? form.keep.filter((k) => low(k) !== low(f)) : [...form.keep, f] })}>
                      <StarIcon width={13} height={13} /> 이쪽을 남김
                    </button>
                    <button className="icon-btn small" aria-label={`${f} 빼기`} title="찾을 폴더에서 빼기 (Delete)" onClick={() => dropFolder(f)}>
                      <CloseIcon width={12} height={12} />
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="muted">폴더를 추가하거나 여기로 끌어다 놓아 주세요.</p>
          )}
          <button className="btn small" onClick={() => void api.pickFolder().then((p) => p && addFolders([p]))}>
            폴더 추가…
          </button>
        </section>
        <section>
          <h4>찾을 것</h4>
          <div className="dp-pills" role="radiogroup" aria-label="찾을 것">
            {opts.kinds.map(([k, text]) => (
              <button key={k} role="radio" aria-checked={form.kind === k} className={"dp-pill" + (form.kind === k ? " on" : "")} onClick={() => change({ kind: k })}>
                {text}
              </button>
            ))}
          </div>
          <label className="dp-min">
            <input className="text-input" type="number" min={0} max={1000000} step={1} value={form.min_mb} onChange={(e) => change({ min_mb: Math.max(0, Math.min(1_000_000, Number(e.target.value) || 0)) })} />
            MB보다 작은 파일은 빼고 찾기
          </label>
        </section>
        <section>
          <h4>비교하는 방법</h4>
          <label className="check">
            <input type="radio" name="dp-how" checked={form.compare === "exact"} onChange={() => change({ compare: "exact" })} />
            <span>
              똑같은 파일만 <span className="muted">내용이 완전히 같은 것 · 빨라요</span>
            </span>
          </label>
          <label className="check">
            <input type="radio" name="dp-how" checked={form.compare === "similar"} onChange={() => change({ compare: "similar" })} />
            <span>
              비슷한 것까지 <span className="muted">화질·크기가 다른 같은 영상·사진·소리 · 처음에는 오래 걸려요</span>
            </span>
          </label>
          {form.compare === "similar" && (
            <div className="dp-more">
              <label>
                유사도{" "}
                <select value={form.threshold} onChange={(e) => change({ threshold: Number(e.target.value) })}>
                  {[...new Set([...THRESHOLDS, form.threshold])].sort((a, b) => a - b).map((t) => (
                    <option key={t} value={t}>
                      {t}% 이상
                    </option>
                  ))}
                </select>
              </label>
              <label className="check">
                <input type="checkbox" checked={form.audio} onChange={(e) => change({ audio: e.target.checked })} /> 비슷한 영상은 소리도 비교
              </label>
              <label className="check" title="묶인 영상의 소리를 처음부터 끝까지 맞대 봐요. 효과음이나 더빙이 다른 영상을 가려내요">
                <input type="checkbox" disabled={!form.audio} checked={form.audio && form.fine} onChange={(e) => change({ fine: e.target.checked })} /> 소리 정밀 검사 <span className="muted">느려요</span>
              </label>
              {!opts.ffmpeg && <p className="muted">ffmpeg가 없어서 비슷한 영상·소리는 비교하지 못하고, 비슷한 사진만 찾아요.</p>}
            </div>
          )}
        </section>
        <div className="dp-go">
          <button className="btn primary" disabled={!form.folders.length} onClick={find}>
            찾기
          </button>
          {found && (
            <button className="btn ghost" onClick={() => setAsking(false)}>
              찾은 목록으로 돌아가기
            </button>
          )}
          <span className="muted">찾는 동안에는 아무것도 옮기지 않아요. 지운 것은 보관함으로 가서 언제든 되돌릴 수 있어요.</span>
        </div>
      </fieldset>
    </div>
  );

  return (
    <div className="mv dp">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack} title="마우스 뒤로 버튼으로도 돼요">
          ← {backTo}
        </button>
        <div className="section-title bj-hist-title">중복 찾기</div>
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창의 [중복 찾기]와 같은 기능이에요">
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
      {scan && <p className="muted dp-wait">다른 화면에 가 있어도 계속 찾고, 끝나면 알려 줘요. 중지하면 거기까지 찾은 것을 보여 줘요.</p>}
      {!opts && !error && <div className="empty">방주에서 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)</div>}
      {!scan && (asking || (!found && !!error)) && chooser}

      {found && !scan && !asking && (
        <>
          <div className="dp-top">
            <span className="dp-cond" title={found.args.folders.join("\n")}>
              {whatText(found.args, opts?.kinds ?? [], found.threshold)}
            </span>
            {found.args.only && !similar && ["photo", "video", "song"].includes(openWith(found.args.only)) && (
              <button className="btn small" onClick={() => again({ compare: "similar" })} title="화질이나 크기가 다른 것까지 찾아요. 처음에는 오래 걸려요">
                비슷한 것까지 찾기
              </button>
            )}
            <button className="btn small" onClick={() => again({})} title="같은 조건으로 다시 찾기">
              다시 찾기
            </button>
            <button className="btn small" onClick={() => setAsking(true)}>
              조건 바꾸기…
            </button>
          </div>
          <p className={"jk-about" + (found.state === "stopped" ? " dp-part" : " muted")} title={found.tip.join("\n")}>
            {found.about}
          </p>
          {done && <MoveDone done={done} busy={!!busy} onUndo={() => void undo()} onHistory={onHistory} onClose={() => setDone(null)} />}
          {!groups.length ? (
            <div className="empty">{done ? "남은 중복이 없어요." : found.args.only ? "같은 파일을 찾지 못했어요." : "중복 파일을 찾지 못했어요."}</div>
          ) : (
            <>
              <div className="mv-bar">
                <ViewBar
                  choices={[
                    { label: "보기", value: ONLY[only], items: (Object.keys(ONLY) as DupOnly[]).map((k) => ({ label: ONLY[k], hint: ONLY_HINT[k], checked: k === only, onClick: () => setOnly(k) })) },
                    ...(kinds.length > 1 ? [{ label: "종류", value: KIND[kind] ?? "모두", items: ["", ...kinds].map((k) => ({ label: KIND[k] ?? "모두", checked: k === kind, onClick: () => setKind(k) })) }] : []),
                    {
                      label: "정렬",
                      value: `${sort.label} ${look.flip !== (look.sort === "name") ? "↑" : "↓"}`,
                      title: `지금은 ${sort.text[look.flip ? 1 : 0]} · 누르면 ${sort.text[look.flip ? 0 : 1]}`,
                      onFlip: () => setLook({ flip: !look.flip }),
                      items: (Object.keys(SORTS) as DupSort[]).map((k) => ({ label: SORTS[k].label, checked: k === look.sort, stay: k === look.sort, hint: k === look.sort ? sort.text[look.flip ? 1 : 0] : undefined, onClick: () => setLook(k === look.sort ? { flip: !look.flip } : { sort: k, flip: false }) })),
                    },
                    { label: "모양", value: list ? "목록" : "그림", items: [{ label: "그림", checked: !list, onClick: () => setLook({ shape: "grid" }) }, { label: "목록", checked: list, onClick: () => setLook({ shape: "list" }) }] },
                    ...(list ? [] : [{ label: "크기", value: SIZE[look.size].label, items: (["s", "m", "l"] as const).map((k) => ({ label: SIZE[k].label, checked: k === look.size, onClick: () => setLook({ size: k }) })) }]),
                    ...(similar ? [{ label: "유사도", value: `${found.threshold}% 이상`, title: "기준만 바꿔서 다시 묶어요 (파일을 다시 읽지 않아서 금방 돼요)", items: THRESHOLDS.map((t) => ({ label: `${t}% 이상`, checked: t === found.threshold, onClick: () => void regroup(t) })) }] : []),
                  ]}
                />
                <button className={"btn small dp-info-btn" + (look.info ? " on" : "")} aria-pressed={look.info} title="왜 중복으로 봤는지, 왜 안전·주의인지, 남길 파일과 무엇이 다른지" onClick={() => setLook({ info: !look.info })}>
                  자세한 이유
                </button>
                <span className="rn-gap" />
                <span className="muted dp-sum" role="status">
                  묶음 {num(shown.length)}개{shown.length < groups.length && ` / ${num(groups.length)}개`} · 모두 지우면 {fmtSize(free)} 늘어나요
                </span>
              </div>
              <div className={"dp-main" + (look.info ? " with-info" : "")}>
              <div className={"mv-scroll" + (list ? " dp-list" : "")} data-scroller>
                {!shown.length && (
                  <div className="empty">
                    {hidden.size && groups.every((g) => hidden.has(g.key)) ? "모두 숨겼어요." : "맞는 묶음이 없어요."}{" "}
                    <button className="link-btn inline" onClick={() => (setOnly("all"), setKind(""), setHidden(new Set()))}>
                      모두 보기
                    </button>
                  </div>
                )}
                <VirtualGrid sections={sections} keyOf={(f) => f.key} size={size} render={list ? row : card} head={head} isOn={(k) => sel.has(k)} onPick={set} handle={grid} scroll={kept.scroll} resetKey={[only, kind, look.sort, look.flip, list, look.size, found.threshold].join("|")} label="찾은 중복" />
              </div>
              {look.info && <Details api={api} scan={found.scan} f={(about && byKey.get(about)) || null} group={about ? groupOf.get(about) : undefined} onKeep={(f) => void keep([f.n])} onOpen={open} onClose={() => setLook({ info: false })} />}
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
                          <b>{num(picked.length)}개</b> 선택 · {fmtSize(picked.reduce((a, f) => a + f.size, 0))}
                        </>
                      ) : (
                        <span className="muted">지울 파일을 선택해 주세요</span>
                      )}
                      {away > 0 && <span className="muted"> · 지금 안 보이는 {num(away)}개는 그대로 둬요</span>}
                    </span>
                    {hidden.size > 0 && (
                      <button className="btn small ghost" onClick={() => setHidden(new Set())}>
                        숨긴 묶음 {num(hidden.size)}개 다시 보기
                      </button>
                    )}
                    <button className="btn small ghost" onClick={() => setSel((x) => setMany(setMany(x, flat.map((f) => f.key), false), safeKeys(shown), true))} title="지금 보이는 것 중에서 '안전'만 선택해요">
                      안전한 것만 선택
                    </button>
                    {picked.length > 0 && (
                      <button className="btn small ghost" onClick={() => setSel(new Set())}>
                        선택 해제
                      </button>
                    )}
                    <button className="btn small primary" disabled={!picked.length} onClick={() => askHold(picked)} title="Delete">
                      보관함으로 지우기…
                    </button>
                  </>
                )}
              </div>
            </>
          )}
        </>
      )}

      {menu && <ContextMenu x={menu.x} y={menu.y} title={menu.title} items={menu.items} onClose={() => setMenu(null)} />}
      {view && near.length > 0 && (
        <PhotoViewer
          api={api}
          list={photos}
          at={photos[near.indexOf(view)] ?? photos[0]}
          onMove={(p) => setView(near[photos.indexOf(p)] ?? view)}
          onClose={closeView}
          onDelete={(p) => askHold([near[photos.indexOf(p)] ?? view])}
          menu={(p) => fileMenu(near[photos.indexOf(p)] ?? view, true)}
          onOpen={(p) => doing(() => api.openFile(p.path))}
          onMaximize={onMaximize}
          note={(p) => {
            const f = near[photos.indexOf(p)] ?? view;
            return `${f.level === "keep" ? "★ " : ""}${LEVEL[f.level]} · ${f.sim}`;
          }}
        />
      )}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </div>
  );
}
