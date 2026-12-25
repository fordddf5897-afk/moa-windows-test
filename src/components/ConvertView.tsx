// 0.13.0: 모아 in 의 방주 [파일 변환] (방주 1.14.0 의 convert.* 주문).
// 왼쪽에서 형식·크기·소리를 고르고 [변환 시작]. 원본은 그대로 두고 새 파일을 만든다 (원본을 보관함으로 옮기는 것은 골랐을 때만).
// 바꾸는 일은 방주가 하고(방주 창과 같은 core/convertjob.py), 하는 동안 다른 화면에 가도 된다 — 돌아오면 convert.status 로 이어서 보여 준다.
// 고르는 칸의 이름(형식·크기 …)은 방주가 준다 (convert.tools). 계산은 lib/convert.ts.

import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { cautions, isEncode, low, merge, moveTrack, newRun, progressOf, rowState, todo, toggleTrack, upscaling, type Outcome, type Run } from "../lib/convert";
import { DELETE_KEY } from "../lib/deleteKey";
import { setMany, useDragPick } from "../lib/dragPick";
import { takeDrops } from "../lib/dropTarget";
import { parentOf } from "../lib/find";
import type { Choice, ConvertDetails, ConvertImage, ConvertInfo, ConvertItem, ConvertMedia, ConvertStatus, ConvertTools } from "../lib/types";
import { isViewable } from "../lib/viewable";
import { fmtSize } from "./BangjuHistory";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { Modal } from "./Modal";
import { MiddleEllipsis, PlainHead, useColumnWidths } from "./Table";

const MAX = 5000; // 방주 convert.py MAX_FILES
const PAGE = 300;
const KIND: Record<string, string> = { image: "사진", video: "영상", audio: "소리" };
const num = (n: number) => n.toLocaleString();
const baseOf = (p: string) => p.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || p;

/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로 (하던 변환도). */
const kept = {
  items: [] as ConvertItem[],
  image: { format: "jpg", quality: 90, size: "keep", exif: true } as ConvertImage,
  media: { preset: "h264", quality: "good", size: "keep", gpu: false, audio: "all", audio_lang: "", denoise: "" } as ConvertMedia,
  ai: "",
  out: { other: false, dir: "" },
  move: false,
  tools: null as ConvertTools | null,
  infos: new Map<string, ConvertInfo>(),
  langs: {} as Record<string, string>,
  tracks: new Map<string, number[]>(), // 이 파일만 따로 고른 소리
  results: new Map<string, Outcome>(),
  gone: new Set<string>(), // 원본을 보관함으로 옮긴 것
  run: null as Run | null,
  pending: [] as string[],
};
/** 다른 화면에서 이 파일들을 파일 변환으로 보낸다 (그다음 이 화면을 연다). */
export function sendToConvert(paths: string[]) {
  kept.pending.push(...paths);
}
let onScreen = false;
/** 이 화면을 보고 있는지 (안 보고 있을 때 끝나면 App 이 알려 준다) */
export const convertOnScreen = () => onScreen;

interface Props {
  api: Api;
  backTo: string;
  onBack: () => void;
  onOpenWindow: () => void;
  onHistory: () => void;
  onToast: (msg: string) => void;
}

export function ConvertView({ api, backTo, onBack, onOpenWindow, onHistory, onToast }: Props) {
  const [, draw] = useReducer((x: number) => x + 1, 0); // kept 안의 것(결과·형식)이 바뀌면 다시 그린다
  const [items, setItems] = useState(kept.items);
  const [image, setImage] = useState(kept.image);
  const [media, setMedia] = useState(kept.media);
  const [ai, setAi] = useState(kept.ai);
  const [out, setOut] = useState(kept.out);
  const [move, setMove] = useState(kept.move);
  const [tools, setTools] = useState(kept.tools);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState(""); // 파일을 모으는 중 …
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [cur, setCur] = useState<string | null>(null);
  const [det, setDet] = useState<{ path: string; d: ConvertDetails } | null>(null);
  const [more, setMore] = useState(PAGE);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const [ask, setAsk] = useState<{ jobs: ConvertItem[]; lines: string[] } | null>(null);
  const alive = useRef(true);
  const itemsRef = useRef(items);
  itemsRef.current = items;
  const run = kept.run;
  const running = run?.state === "run";
  const wide = Math.max(0, window.innerWidth - 940);
  const { widths, startResize } = useColumnWidths(window.innerWidth < 760 ? [130, 110, 66, 190, 150] : [150 + wide * 0.25, 138 + wide * 0.3, 70, 214 + wide * 0.35, 150 + wide * 0.1]);

  useEffect(() => {
    Object.assign(kept, { items, image, media, ai, out, move, tools });
  }, [items, image, media, ai, out, move, tools]);

  // ---------- 하는 중인 변환 ----------
  const syncing = useRef(false);
  const again = useRef(false);
  /** 방주에 있는 결과를 이어서 받는다 (한 번에 하나만) */
  const sync = useCallback(async () => {
    again.current = true;
    if (syncing.current) return;
    syncing.current = true;
    try {
      while (again.current && alive.current && kept.run) {
        again.current = false;
        const r = kept.run;
        const s = await api.bangjuCall<ConvertStatus>("convert.status", { after: r.got });
        if (kept.run !== r) break;
        merge(r, s, kept.results, kept.gone);
        draw();
      }
    } catch (e) {
      if (kept.run?.state === "run") kept.run.state = "lost";
      if (alive.current) {
        setError(errorText(e));
        draw();
      }
    } finally {
      syncing.current = false;
    }
  }, [api]);

  useEffect(() => {
    alive.current = true;
    onScreen = true;
    const offs: (() => void)[] = [];
    const keep = (u: () => void) => (alive.current ? offs.push(u) : u());
    void api
      .onBangjuEvent((ev) => {
        const r = kept.run;
        if (!r || r.state !== "run" || ev.job !== r.job) return;
        if (ev.event === "job.progress") {
          const p = progressOf(ev.done ?? 0, ev.total ?? 0);
          Object.assign(r, { at: p.at, frac: p.frac, text: ev.text ?? "" });
          draw();
          if (p.at > r.got) void sync(); // 파일 하나가 끝났다
        } else if (ev.event === "job.done" || ev.event === "job.failed") {
          if (ev.event === "job.failed" && ev.error && ev.error.code !== "cancelled") setError(ev.error.message);
          void sync();
        }
      })
      .then(keep);
    void api
      .onBangjuStatus((s) => {
        if (s.connected || kept.run?.state !== "run") return;
        kept.run.state = "lost";
        draw();
      })
      .then(keep);
    return () => {
      alive.current = false;
      onScreen = false;
      offs.forEach((u) => u());
    };
  }, [api, sync]);

  // ---------- 처음: 고를 수 있는 것 받기, 하던 변환 이어서 보기, 보내온 파일 넣기 ----------
  const loadTools = useCallback(async () => {
    const t = await api.bangjuCall<ConvertTools>("convert.tools");
    if (alive.current) setTools(t);
    else kept.tools = t;
    return t;
  }, [api]);
  const add = useCallback(
    async (paths: string[]) => {
      if (!paths.length) return;
      setNote("파일을 모으는 중…");
      try {
        const r = await api.bangjuCall<{ rows: ConvertItem[]; skipped: number; missing: number; cut: boolean }>("convert.collect", { paths: paths.slice(0, MAX) });
        if (!alive.current) return;
        const have = new Set(itemsRef.current.map((x) => low(x.path)));
        const fresh = r.rows.filter((x) => !have.has(low(x.path)));
        const room = MAX - itemsRef.current.length;
        setItems([...itemsRef.current, ...fresh.slice(0, room)]);
        if (r.cut || fresh.length > room || paths.length > MAX) onToast(`한 번에 ${num(MAX)}개까지 할 수 있어서 앞의 것만 넣었어요.`);
        else if (r.skipped) onToast(`변환할 수 없는 파일 ${num(r.skipped)}개는 뺐어요.`);
        else if (!r.rows.length) onToast(r.missing ? "그 파일을 찾을 수 없어요." : "변환할 수 있는 사진·영상·소리 파일이 없어요.");
        else if (!fresh.length) onToast("이미 목록에 있어요.");
      } catch (e) {
        if (alive.current) setError(errorText(e));
      } finally {
        if (alive.current) setNote("");
      }
    },
    [api, onToast],
  );
  const addRef = useRef(add);
  addRef.current = add;
  useEffect(() => {
    const off = takeDrops({
      title: "여기에 놓으면 파일 변환 목록에 들어가요",
      hint: "사진·영상·소리 파일만 들어가요. 폴더를 놓으면 하위 폴더까지 안의 파일을 넣어요",
      onDrop: (paths) => void addRef.current(paths),
    });
    void (async () => {
      try {
        await loadTools();
        if (kept.run) await sync();
        else {
          // 모아를 껐다 켠 사이에도 방주는 하던 변환을 계속한다
          const s = await api.bangjuCall<ConvertStatus>("convert.status", { paths: true });
          if (alive.current && s.job && s.state === "run" && s.paths) {
            kept.run = newRun(s.job, s.paths);
            merge(kept.run, s, kept.results, kept.gone);
            await addRef.current(s.paths);
          }
        }
      } catch (e) {
        if (alive.current) setError(errorText(e));
      }
      const sent = kept.pending.splice(0);
      if (sent.length && alive.current) await addRef.current(sent);
    })();
    return off;
  }, [api, loadTools, sync]);

  // ---------- '형식' 칸: 뒤에서 이어서 읽는다 ----------
  const reading = useRef(false);
  useEffect(() => {
    if (!tools || reading.current) return;
    reading.current = true;
    void (async () => {
      try {
        while (alive.current) {
          const need = itemsRef.current.filter((x) => !kept.infos.has(low(x.path))).slice(0, 200);
          if (!need.length) break;
          const r = await api.bangjuCall<{ rows: ConvertInfo[]; lang_names: Record<string, string> }>("convert.info", { paths: need.map((x) => x.path) });
          if (!r.rows.length) break;
          r.rows.forEach((x, i) => kept.infos.set(low(need[i].path), x));
          Object.assign(kept.langs, r.lang_names);
          draw();
        }
      } catch {
        /* 형식 칸은 비어 있어도 변환할 수 있다 */
      } finally {
        reading.current = false;
      }
    })();
  }, [api, items, tools]);

  /** 목록의 영상에 든 소리 언어 (많은 것부터) */
  const counts = new Map<string, number>();
  for (const x of items) for (const c of kept.infos.get(low(x.path))?.langs ?? []) counts.set(c, (counts.get(c) ?? 0) + 1);
  const langs: Choice[] = [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([c, n]) => [c, `${kept.langs[c] ?? c} · 파일 ${num(n)}개`]);
  const needLang = media.audio === "lang_first" || media.audio === "lang_only";
  const lang = counts.has(media.audio_lang) ? media.audio_lang : (langs[0]?.[0] ?? "");

  // ---------- 자세히: 원본 ↔ 새 파일, 오디오 트랙 ----------
  const curKey = cur ? low(cur) : "";
  const dst = curKey ? (kept.results.get(curKey)?.dst ?? "") : "";
  const own = curKey ? kept.tracks.get(curKey) : undefined;
  const ownKey = own?.join(",");
  const moved = kept.gone.has(curKey);
  useEffect(() => {
    if (!cur || !tools) return setDet(null);
    let on = true;
    api
      .bangjuCall<ConvertDetails>("convert.details", { path: cur, dst, audio: media.audio, audio_lang: needLang ? lang : "", ...(ownKey === undefined ? {} : { tracks: ownKey ? ownKey.split(",").map(Number) : [] }) })
      .then((d) => on && setDet({ path: cur, d }))
      .catch((e) => {
        if (!on) return;
        setDet(null);
        setCur(null);
        onToast(errorText(e));
      });
    return () => {
      on = false;
    };
  }, [api, tools, cur, dst, moved, media.audio, needLang, lang, ownKey, onToast]);
  const setTracks = (order: number[] | null) => {
    if (!curKey || !det) return;
    const same = order && media.audio === "all" && order.length === det.d.tracks.length && order.every((x, i) => x === i);
    if (!order || same) kept.tracks.delete(curKey);
    else kept.tracks.set(curKey, order);
    draw();
  };

  // ---------- 목록 ----------
  const index = useMemo(() => new Map((run?.paths ?? []).map((p, i) => [low(p), i])), [run]);
  const pick = useDragPick({ isOn: (k) => picked.has(k), set: (keys, yes) => setPicked((s) => setMany(s, keys, yes)) });
  const page = items.slice(0, more);
  const allOn = page.length > 0 && page.every((x) => picked.has(x.path));
  const drop = useCallback(
    (paths: Set<string>) => {
      if (kept.run?.state === "run") return onToast("변환이 끝난 뒤에 목록에서 뺄 수 있어요.");
      for (const p of paths) {
        const k = low(p);
        for (const m of [kept.infos, kept.tracks, kept.results, kept.gone]) m.delete(k);
      }
      setItems(itemsRef.current.filter((x) => !paths.has(x.path)));
      setPicked(new Set());
      setCur((c) => (c && paths.has(c) ? null : c));
    },
    [onToast],
  );
  const { all, left } = todo(items, kept.results, kept.gone);
  const kinds = { image: 0, video: 0, audio: 0 };
  let bytes = 0;
  for (const x of items) {
    kinds[x.kind]++;
    bytes += x.size;
  }
  const none = !items.length;

  // ---------- 키 ----------
  const layer = !!menu || !!ask;
  const pickedRef = useRef(picked);
  pickedRef.current = picked;
  const curRef = useRef(cur);
  curRef.current = cur;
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
      const line = t?.closest<HTMLElement>("[data-pick]");
      if (e.key === "Escape") {
        if (typing && t?.closest(".cv")) {
          eat();
          t.blur();
        } else if (pickedRef.current.size) {
          eat();
          setPicked(new Set());
        } else if (curRef.current) {
          eat();
          setCur(null);
        }
      } else if (e.key === "Enter" && line && t === line) {
        eat();
        setCur(line.dataset.pick!);
      } else if (e.key === DELETE_KEY && !typing) {
        const one = line?.dataset.pick;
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

  // ---------- 시작 · 중지 ----------
  const begin = (jobs: ConvertItem[]) => {
    if (!tools || running || !jobs.length) return;
    if (out.other && !out.dir) return onToast("저장할 폴더를 선택해 주세요.");
    const hasMedia = jobs.some((x) => x.kind !== "image");
    if (hasMedia && !tools.ffmpeg && !jobs.some((x) => x.kind === "image"))
      return onToast("영상·소리를 바꾸는 프로그램(ffmpeg)이 없어요. 방주를 닫고 run.bat을 다시 실행하면 설치해요.");
    if (hasMedia && tools.ffmpeg && needLang && !lang) return onToast("목록의 영상에 언어 표시가 없어요. 파일을 눌러서 아래 '오디오 트랙'에서 직접 골라 주세요.");
    const lines = cautions(tools, jobs, { imageSize: image.size, media, ai, move });
    const go = tools.ffmpeg ? jobs : jobs.filter((x) => x.kind === "image");
    if (lines.length) setAsk({ jobs: go, lines });
    else void start(go);
  };
  const start = async (jobs: ConvertItem[]) => {
    if (!tools) return;
    setAsk(null);
    setError(null);
    const paths = jobs.map((x) => x.path);
    const withAi = tools.ai ? ai : "";
    try {
      const r = await api.bangjuCall<{ job: string }>("convert.run", {
        paths,
        image: { ...image, ai: withAi },
        media: { ...media, audio_lang: needLang ? lang : "", ai: withAi },
        out_dir: out.other ? out.dir : "",
        move_originals: move,
        tracks: Object.fromEntries(jobs.flatMap((x) => (kept.tracks.has(low(x.path)) ? [[x.path, kept.tracks.get(low(x.path))]] : []))),
        confirmed: true,
      });
      for (const p of paths) kept.results.delete(low(p));
      kept.run = newRun(r.job, paths);
      setPicked(new Set());
      draw();
      void sync(); // 금방 끝나서 알림이 먼저 왔을 수도 있다
    } catch (e) {
      setError(errorText(e));
    }
  };
  const stop = async () => {
    if (!run) return;
    run.stopping = true;
    draw();
    try {
      await api.bangjuCall("job.cancel", { job: run.job });
    } catch (e) {
      run.stopping = false;
      draw();
      onToast(errorText(e));
    }
  };

  const doing = (f: () => Promise<unknown>) => void f().catch((e) => onToast(errorText(e)));
  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, x: ConvertItem) => {
    e.preventDefault();
    const many = picked.has(x.path) ? picked : new Set([x.path]);
    const n = many.size > 1 ? `선택한 ${num(many.size)}개 ` : "";
    const made = kept.results.get(low(x.path));
    const list: MenuItem[] = [];
    if (made?.ok) {
      if (isViewable(made.dst)) list.push({ label: "새 파일 열기", onClick: () => doing(() => api.openFile(made.dst)) });
      list.push({ label: "새 파일을 폴더에서 보기", onClick: () => doing(() => api.revealPath(made.dst)) });
    }
    if (!kept.gone.has(low(x.path))) list.push({ label: made?.ok ? "원본을 폴더에서 보기" : "폴더에서 보기", onClick: () => doing(() => api.revealPath(x.path)) });
    const go = items.filter((y) => many.has(y.path) && !kept.gone.has(low(y.path)));
    list.push({ label: `${n || "이 파일만 "}변환`, separatorBefore: true, disabled: running || !go.length, onClick: () => begin(go) });
    list.push({ label: `${n}목록에서 빼기`, deleteKey: true, disabled: running, separatorBefore: true, onClick: () => drop(many) });
    setMenu({ x: e.clientX, y: e.clientY, title: baseOf(x.path), items: list });
  };

  const choose = (value: string, list: Choice[], set: (x: string) => void, label: string, disabled = false) => (
    <select value={value} aria-label={label} disabled={disabled} onChange={(e) => set(e.target.value)}>
      {list.map(([k, name]) => (
        <option key={k} value={k}>
          {name}
        </option>
      ))}
    </select>
  );
  const row = (label: string, el: React.ReactNode, title?: string) => (
    <label className="rn-row" title={title}>
      <span>{label}</span>
      {el}
    </label>
  );
  const c = tools?.choices;
  const enc = !!tools && isEncode(tools, media.preset);
  const up = tools ? upscaling(tools, image.size, media, items) : { image: false, video: false };
  const share = run ? progressOf((run.at + run.frac) * 100, run.paths.length * 100).share : 0;
  const failed = run ? run.paths.filter((p) => rowState(p, run, kept.results, index).kind === "fail").length : 0;
  const okCount = run ? run.paths.filter((p) => kept.results.get(low(p))?.ok).length : 0;
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };

  return (
    <div className="bangju us rn cv">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack}>
          ← {backTo}
        </button>
        <div className="section-title bj-hist-title">파일 변환</div>
        <button className="btn small ghost" onClick={onOpenWindow} title="방주 창의 [파일 변환]을 열어요 (지금 목록은 넘어가지 않아요)">
          방주 창에서 열기
        </button>
      </div>

      <div className="rn-body">
        <fieldset className="rn-opts" disabled={running} aria-label="변환 방법">
          {!tools || !c ? (
            <p className="muted cv-loading">{error ? "방주에서 읽지 못했어요." : "방주에서 읽는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)"}</p>
          ) : (
            <>
              {(none || kinds.image > 0) && (
                <section className="rn-group on">
                  <div className="check rn-head">
                    <b>사진</b>
                  </div>
                  <div className="rn-fields">
                    {row("형식", choose(image.format, c.image_formats, (format) => setImage({ ...image, format }), "사진 형식"))}
                    {(image.format === "jpg" || image.format === "webp") &&
                      row(
                        "화질",
                        <input
                          type="number"
                          className="text-input compact short"
                          min={10}
                          max={100}
                          value={image.quality}
                          onChange={(e) => setImage({ ...image, quality: Math.max(0, Math.min(100, Math.trunc(Number(e.target.value) || 0))) })}
                          onBlur={() => setImage({ ...image, quality: Math.max(10, image.quality) })}
                        />,
                        "높을수록 깨끗하고 용량이 커요. 보통 85~92.",
                      )}
                    {row("크기", choose(image.size, c.image_sizes, (size) => setImage({ ...image, size }), "사진 크기"))}
                    <label className="check">
                      <input type="checkbox" checked={image.exif} onChange={(e) => setImage({ ...image, exif: e.target.checked })} />
                      찍은 날짜·카메라 정보 남기기
                    </label>
                  </div>
                </section>
              )}
              {(none || kinds.video + kinds.audio > 0) && (
                <section className="rn-group on">
                  <div className="check rn-head">
                    <b>영상·소리</b>
                  </div>
                  <div className="rn-fields">
                    {!tools.ffmpeg && <p className="error-text">영상·소리를 바꾸는 프로그램(ffmpeg)이 없어요. 방주를 닫고 run.bat을 다시 실행하면 설치해요.</p>}
                    {row("형식", choose(media.preset, c.media_presets, (preset) => setMedia({ ...media, preset }), "영상·소리 형식"), "H.264: 어디서나 잘 열려요.\nH.265: 같은 화질이면 보통 더 작아요. 이미 잘 압축된 영상은 원본보다 커질 수도 있어요.\n담기만: 다시 압축하지 않고 MP4·MKV로 옮겨 담기만 해요.")}
                    {enc && (
                      <>
                        {row("화질", choose(media.quality, c.qualities, (quality) => setMedia({ ...media, quality }), "압축 화질"), "다시 압축할 때 얼마나 촘촘하게 담을지예요. 해상도는 바뀌지 않아요.")}
                        {row("화면 크기", choose(media.size, c.media_sizes, (size) => setMedia({ ...media, size }), "화면 크기"))}
                        <label className="check" title="안 되면 CPU로 바꿔요">
                          <input type="checkbox" checked={media.gpu} onChange={(e) => setMedia({ ...media, gpu: e.target.checked })} />
                          그래픽카드로 빠르게 (NVIDIA)
                        </label>
                      </>
                    )}
                    {row("오디오 트랙", choose(media.audio, c.audio_rules, (audio) => setMedia({ ...media, audio }), "오디오 트랙"), "더빙처럼 소리가 여러 개 든 영상에서 기본 소리를 바꾸거나 필요 없는 소리를 빼요.\n화질 그대로 빨리 하려면 형식을 'MKV로 형식만 바꾸기'으로 고르세요.")}
                    {needLang && row("언어", choose(lang, langs.length ? langs : [["", "(언어 표시가 없어요)"]], (audio_lang) => setMedia({ ...media, audio_lang }), "언어", !langs.length))}
                    {row("잡음 줄이기", choose(media.denoise, c.denoises, (denoise) => setMedia({ ...media, denoise }), "잡음 줄이기"), "'쉬' 소리, 바람 소리, 컴퓨터 소리처럼 계속 깔리는 잡음을 줄여요. 말소리가 뭉개지면 한 단계 약하게 하세요.")}
                  </div>
                </section>
              )}
              {(up.image || up.video) && (
                <section className="rn-group on">
                  <div className="check rn-head">
                    <b>확대 방법</b>
                  </div>
                  <div className="rn-fields">
                    {choose(ai, c.upscalers, setAi, "확대 방법")}
                    {!ai ? (
                      <p className="muted">픽셀 사이를 부드럽게 채워요. 빠르지만 흐린 곳이 선명해지지는 않아요.</p>
                    ) : tools.ai ? (
                      <p className="muted">AI가 그래픽카드로 세부를 그려 넣어요. 사진은 몇 초, 영상은 아주 오래 걸려요.</p>
                    ) : (
                      <p className="muted">
                        AI 확대 프로그램(Real-ESRGAN, 약 40MB)이 아직 없어요. 받아서 <b>{tools.ai_dir}</b>에 압축을 풀어야 쓸 수 있어요. 없으면 일반 방법으로 확대해요.{" "}
                        <button className="link-btn inline" onClick={() => doing(() => api.openUrl(tools.ai_page))}>
                          받는 곳 열기
                        </button>{" "}
                        <button className="link-btn inline" onClick={() => doing(async () => onToast((await loadTools()).ai ? "AI 확대 프로그램을 찾았어요." : "아직 찾지 못했어요."))}>
                          다시 찾기
                        </button>
                      </p>
                    )}
                  </div>
                </section>
              )}
              <section className="rn-group on">
                <div className="check rn-head">
                  <b>저장</b>
                </div>
                <div className="rn-fields">
                  <label className="check">
                    <input type="radio" name="cv-out" checked={!out.other} onChange={() => setOut({ ...out, other: false })} />
                    원본과 같은 폴더
                  </label>
                  <label className="check">
                    <input type="radio" name="cv-out" checked={out.other} onChange={() => setOut({ ...out, other: true })} />
                    다른 폴더
                  </label>
                  {out.other && (
                    <div className="cv-out">
                      <span className="muted" title={out.dir}>
                        {out.dir ? <MiddleEllipsis text={out.dir} /> : "아직 선택하지 않았어요"}
                      </span>
                      <button className="btn small" onClick={() => void api.pickFolder().then((dir) => dir && setOut({ other: true, dir }))}>
                        폴더 선택…
                      </button>
                    </div>
                  )}
                  <label className="check" title="지우지 않고 보관함으로 옮겨요. [기록]에서 되돌릴 수 있어요.">
                    <input type="checkbox" checked={move} onChange={(e) => setMove(e.target.checked)} />
                    다 바꾼 뒤 원본은 보관함으로
                  </label>
                </div>
              </section>
            </>
          )}
        </fieldset>

        <div className="rn-main">
          <div className="rn-tools">
            <button className="btn small" onClick={() => void api.pickFiles("변환할 파일 선택 (여러 개 가능)").then(add)}>
              파일 추가…
            </button>
            <button className="btn small" onClick={() => void api.pickFolder().then((p) => (p ? add([p]) : undefined))}>
              폴더 추가…
            </button>
            {note && <span className="muted">{note}</span>}
            {!none && (
              <>
                <span className="rn-gap" />
                <button className="btn small ghost" disabled={running} onClick={() => drop(new Set(items.map((x) => x.path)))}>
                  목록 비우기
                </button>
              </>
            )}
          </div>
          {error && <p className="error-text">{error}</p>}
          {run && !running && (
            <div className={"rn-done" + (failed || run.state !== "done" ? " warn" : "")} role="status">
              <span>
                <b>
                  {run.state === "lost" ? "방주와 연결이 끊겨서 결과를 다 받지 못했어요. 새 파일은 폴더에서 확인해 주세요." : `${num(okCount)}개를 변환했어요.`}
                </b>
                {run.state === "stopped" && ` 중지해서 ${num(run.paths.length - okCount - failed)}개는 하지 않았어요.`}
                {failed > 0 && ` 못 바꾼 것 ${num(failed)}개.`}
                {run.note && ` ${run.note}.`}
              </span>
              {run.batch && (
                <button className="link-btn inline" onClick={onHistory}>
                  기록 보기
                </button>
              )}
              <button
                className="btn small ghost"
                onClick={() => {
                  kept.run = null;
                  draw();
                }}
              >
                닫기
              </button>
            </div>
          )}

          {none ? (
            <div className="empty rn-empty">
              변환할 사진·영상·소리 파일을 여기로 끌어다 놓으세요.
              <br />
              <span className="muted">원본은 그대로 두고 새 파일을 만들어요. 파일 찾기에서 골라 보낼 수도 있어요.</span>
            </div>
          ) : (
            <>
              <div className={"candidate-list us-list" + (cur ? " half" : "")} role="table" aria-label="변환할 목록" {...pick}>
                <div className="table-inner">
                  <div className="candidate head" role="row" style={grid}>
                    <input type="checkbox" checked={allOn} title="보이는 줄 모두 선택 / 모두 해제" onChange={() => setPicked(allOn ? new Set() : new Set(page.map((x) => x.path)))} />
                    <PlainHead label="파일" index={0} onResizeStart={startResize} />
                    <PlainHead label="형식" index={1} onResizeStart={startResize} />
                    <PlainHead label="크기" index={2} onResizeStart={startResize} />
                    <PlainHead label="결과" index={3} onResizeStart={startResize} />
                    <PlainHead label="폴더" index={4} onResizeStart={startResize} />
                  </div>
                  {page.map((x) => {
                    const k = low(x.path);
                    const st = rowState(x.path, run, kept.results, index);
                    const info = kept.infos.get(k);
                    const o = st.out;
                    const text =
                      st.kind === "ok" && o
                        ? `→ ${baseOf(o.dst)}${o.size !== null ? ` (${fmtSize(o.size)}${o.percent !== null ? `, 원본의 ${num(o.percent)}%` : ""})` : ""}${o.note ? ` · ${o.note}` : ""}`
                        : st.kind === "fail"
                          ? o!.note || "실패했어요"
                          : st.kind === "stopped"
                            ? "중지함"
                            : st.kind === "now"
                              ? `변환하는 중${st.frac ? ` ${Math.floor(st.frac * 100)}%` : "…"}`
                              : st.kind === "wait"
                                ? "기다리는 중"
                                : "";
                    return (
                      <div
                        key={x.path}
                        role="row"
                        data-pick={x.path}
                        tabIndex={0}
                        aria-selected={picked.has(x.path)}
                        style={grid}
                        className={"candidate rn-line cv-" + st.kind + (picked.has(x.path) ? " picked" : "") + (cur === x.path ? " cur" : "")}
                        title={[x.path, info?.desc, text].filter(Boolean).join("\n")}
                        onClick={(e) => !(e.target as HTMLElement).closest("input") && setCur(cur === x.path ? null : x.path)}
                        onDoubleClick={() => o?.ok && doing(() => api.revealPath(o.dst))}
                        onContextMenu={(e) => rowMenu(e, x)}
                      >
                        <input type="checkbox" tabIndex={-1} aria-label={`${baseOf(x.path)} 선택`} checked={picked.has(x.path)} onChange={(e) => setPicked((s) => setMany(s, [x.path], e.target.checked))} />
                        <span className="us-name">
                          <span>{baseOf(x.path)}</span>
                        </span>
                        <span className="cv-desc">
                          {info?.desc ?? <span className="muted">읽는 중…</span>}
                          {kept.tracks.has(k) && <em> · 소리 따로 고름</em>}
                        </span>
                        <span className="candidate-num">{fmtSize(x.size)}</span>
                        <span className="cv-out-text">{text}</span>
                        <span className="candidate-path">
                          <MiddleEllipsis text={parentOf(x.path) || x.path} />
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
              {items.length > more && (
                <div className="fv-more">
                  <button className="btn small" onClick={() => setMore((n) => n + PAGE)}>
                    {num(Math.min(PAGE, items.length - more))}개 더 보기
                  </button>
                  <span className="muted">
                    {num(items.length)}개 중 {num(more)}개를 보고 있어요
                  </span>
                </div>
              )}
              {picked.size > 0 && (
                <div className="rn-picked muted">
                  <b>{num(picked.size)}개</b> 선택
                  {!running && (
                    <button className="link-btn inline" onClick={() => begin(items.filter((x) => picked.has(x.path) && !kept.gone.has(low(x.path))))}>
                      이것만 변환
                    </button>
                  )}
                  {!running && (
                    <button className="link-btn inline" onClick={() => drop(picked)}>
                      목록에서 빼기
                    </button>
                  )}
                  <button className="link-btn inline" onClick={() => setPicked(new Set())}>
                    선택 해제
                  </button>
                </div>
              )}

              {cur && det && det.path === cur && (
                <div className="cv-detail">
                  <div className="cv-detail-top">
                    <b title={cur}>{baseOf(cur)}</b>
                    {dst && <span title={dst}> → {baseOf(dst)}</span>}
                    <span className="rn-gap" />
                    <button className="btn small ghost" onClick={() => setCur(null)} title="Esc">
                      닫기
                    </button>
                  </div>
                  <div className="cv-detail-body">
                    <table>
                      <thead>
                        <tr>
                          <th>항목</th>
                          <th>원본</th>
                          {dst && <th>새 파일</th>}
                        </tr>
                      </thead>
                      <tbody>
                        {det.d.rows.map(([label, a, b, differs]) => (
                          <tr key={label}>
                            <td className="muted">{label}</td>
                            <td>{a}</td>
                            {dst && <td className={differs ? "differs" : ""}>{b}</td>}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {det.d.tracks.length > 0 && !c?.audio_only.includes(media.preset) && (
                      <fieldset className="cv-tracks" disabled={running}>
                        <b>오디오 트랙 (이 파일만)</b>
                        <ul>
                          {det.d.tracks.map((t, i) => {
                            const on = i < det.d.keep;
                            return (
                              <li key={t.index} className={i === 0 && on ? "first" : ""}>
                                <label className="check">
                                  <input type="checkbox" checked={on} onChange={() => setTracks(toggleTrack(det.d, t.index))} />
                                  {t.label}
                                </label>
                                {on && det.d.keep > 1 && (
                                  <>
                                    <button className="btn small ghost" aria-label={`${t.label} 위로`} disabled={i === 0} onClick={() => setTracks(moveTrack(det.d, t.index, -1))}>
                                      ▲
                                    </button>
                                    <button className="btn small ghost" aria-label={`${t.label} 아래로`} disabled={i === det.d.keep - 1} onClick={() => setTracks(moveTrack(det.d, t.index, 1))}>
                                      ▼
                                    </button>
                                  </>
                                )}
                              </li>
                            );
                          })}
                        </ul>
                        <p className="muted">
                          {own ? "이 파일은 따로 고른 대로 넣어요. " : "지금은 왼쪽 '오디오 트랙'대로 넣어요. "}
                          {det.d.text}
                          {own && (
                            <>
                              {" "}
                              <button className="link-btn inline" onClick={() => setTracks(null)}>
                                왼쪽에서 고른 대로
                              </button>
                            </>
                          )}
                        </p>
                      </fieldset>
                    )}
                  </div>
                </div>
              )}

              <div className={"us-pickbar rn-go" + (running ? " cv-run" : "")}>
                {running && run ? (
                  <>
                    <span role="status">
                      {run.stopping ? "중지하는 중…" : run.text}
                      <div className="bj-progress">
                        <div className="bj-progress-bar" style={{ width: `${share * 100}%` }} />
                      </div>
                    </span>
                    <button className="btn" disabled={run.stopping} onClick={() => void stop()}>
                      중지
                    </button>
                  </>
                ) : (
                  <>
                    <span role="status">
                      {(["image", "video", "audio"] as const)
                        .filter((k) => kinds[k])
                        .map((k) => `${KIND[k]} ${num(kinds[k])}개`)
                        .join(" · ")}
                      <span className="muted"> · {fmtSize(bytes)}</span>
                    </span>
                    {left.length > 0 && left.length < all.length && (
                      <button className="btn ghost" disabled={!tools} onClick={() => begin(all)} title="이미 변환한 것도 새로 만들어요 (이름 뒤에 (1)이 붙어요)">
                        모두 다시 변환
                      </button>
                    )}
                    <button className="btn primary" disabled={!tools || !all.length} onClick={() => begin(left.length ? left : all)}>
                      {!left.length && all.length ? "모두 다시 변환" : left.length < items.length ? `나머지 ${num(left.length)}개 변환` : "변환 시작"}
                    </button>
                  </>
                )}
              </div>
            </>
          )}
        </div>
      </div>

      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && (
        <Modal label="파일 변환" className="small" onClose={() => setAsk(null)}>
          <h3>파일 변환</h3>
          <p>
            <b>{num(ask.jobs.length)}개</b>를 변환할까요?
          </p>
          <ul className="cv-asks">
            {ask.lines.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ul>
          <div className="modal-actions">
            <button className="btn ghost" onClick={() => setAsk(null)}>
              취소
            </button>
            <button className="btn primary" autoFocus onClick={() => void start(ask.jobs)}>
              변환 시작
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
