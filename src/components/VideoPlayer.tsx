// 0.18.0 영상 보는 화면. 재생은 lib/videoPlayer.ts 가 하고, 여기서는 보여 주고 누르는 것만 한다.
// 클릭 = 멈춤, 더블클릭 = 전체 화면, 휠 = 소리 크기.
// 0.18.2: 창에서는 위아래 막대가 영상 바깥에 늘 있고, 전체 화면에서만 영상 위에 겹쳐 있다가 가만히 두면 숨는다.

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent, type ReactNode } from "react";
import ASS from "assjs";
import { errorText, type Api } from "../lib/api";
import { dragWindow, justDragged } from "../lib/dragWindow";
import { takeDrops } from "../lib/dropTarget";
import { extOf, nameOf } from "../lib/media";
import { siblings } from "../lib/episodes";
import { cuesAt, type Cue } from "../lib/subtitles";
import type { Settings, Span } from "../lib/types";
import { codecText } from "../lib/kind";
import { useSideButtons } from "../lib/stops";
import { readTime, realMove, skipAt, timeText, trackText, type Rest } from "../lib/video";
import { SONG_LEAST, useVideo, videoPlayer as vp } from "../lib/videoPlayer";
import { ContextMenu } from "./ContextMenu";
import { BarsIcon, CheckIcon, CloseIcon, FullIcon, MaximizeIcon, MuteIcon, NextIcon, PauseIcon, PlayIcon, PrevIcon, SkipIcon, SmallIcon, SubIcon, VolumeIcon } from "./Icons";

const SUBS = ["smi", "srt", "ass", "ssa", "vtt"];
const RATES = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];
type Panel = "sub" | "sound" | "skip" | "rate" | null;

interface Props {
  api: Api;
  settings: Settings;
  savePatch: (p: Partial<Settings>) => void;
  onToast: (msg: string) => void;
  onMaximize: () => void;
}

/** 재생 위치. 1초에 몇 번만 다시 그린다 */
function useAt(on: boolean, ms: number): number {
  const [at, setAt] = useState(vp.at);
  useEffect(() => {
    setAt(vp.at);
    if (!on) return;
    const t = window.setInterval(() => setAt(vp.at), ms);
    return () => window.clearInterval(t);
  }, [on, ms]);
  return at;
}

export function VideoPlayer(props: Props) {
  const s = useVideo();
  return s.item ? <Screen key="vp" {...props} /> : null;
}

function Screen({ api, settings, savePatch, onToast, onMaximize }: Props) {
  const s = useVideo();
  const root = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const holder = useRef<HTMLDivElement>(null);
  const [panel, setPanel] = useState<Panel>(null);
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);
  const [idle, setIdle] = useState(false);
  const [box, setBox] = useState({ x: 0, y: 0, w: 0, h: 0, frame: 0, edge: 0 });
  const item = s.item!;
  const still = idle && s.playing && !panel && !menu;
  const quiet = still && s.full;
  /** 창에서 재생바를 꺼 두었다 */
  const bare = !s.full && !s.bars;
  const setBars = (on: boolean) => {
    setPanel(null);
    vp.setBars(on);
  };

  // 영상을 화면 안에 넣는다. 실제로 그림이 있는 네모를 알아야 자막 자리가 맞는다
  useLayoutEffect(() => {
    const v = vp.video;
    const el = holder.current!;
    el.prepend(v);
    const place = () => {
      const [W, H] = [stage.current!.clientWidth, stage.current!.clientHeight];
      const k = v.videoWidth ? Math.min(W / v.videoWidth, H / v.videoHeight) : 0;
      const [w, h] = k ? [v.videoWidth * k, v.videoHeight * k] : [W, H];
      // 자막의 크기와 자리는 창이 아니라 그림에 맞춘다 (세로로 긴 창에서도 그림 가까이). 옆으로 긴 영화는 16:9 로 친다
      const frame = Math.min(H, Math.max(h, (w * 9) / 16));
      setBox({ x: (W - w) / 2, y: (H - h) / 2, w, h, frame, edge: (H - frame) / 2 });
    };
    place();
    const o = new ResizeObserver(place);
    o.observe(stage.current!);
    v.addEventListener("resize", place);
    v.addEventListener("loadedmetadata", place);
    return () => {
      o.disconnect();
      v.removeEventListener("resize", place);
      v.removeEventListener("loadedmetadata", place);
      v.remove();
    };
  }, []);

  // 가만히 두면 숨기기
  const timer = useRef(0);
  const wake = useCallback((ms = 2600) => {
    setIdle(false);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setIdle(true), ms);
  }, []);
  // 진짜로 움직였을 때만 막대를 다시 보여 준다. 숨어 있을 때는 조금 더 확실히 움직여야, 막대 위에서는 조금만 움직여도
  const rest = useRef<Rest | null>(null);
  const onMove = (e: ReactPointerEvent) => {
    const px = still ? 8 : (e.target as HTMLElement).closest(".vp-bottom, .vp-top, .vp-panel") ? 1 : 3;
    const r = realMove(rest.current, { x: e.screenX, y: e.screenY, t: performance.now() }, px);
    rest.current = r.rest;
    if (r.real) wake();
  };
  // 마우스 뒤로 버튼 = 목록으로 (Esc 와 같은 차례). 목록에서 앞으로를 누르면 다시 이 영상
  useSideButtons((d) => {
    if (d > 0) return false;
    if (panel) setPanel(null);
    else if (s.full) void vp.setFull(false);
    else vp.leave();
    return true;
  });
  useEffect(() => {
    wake();
    return () => window.clearTimeout(timer.current);
  }, [wake, item.path, s.playing]);

  useEffect(
    () =>
      takeDrops({
        title: "여기에 놓으면 자막으로 보여 줘요",
        hint: "smi · srt · ass · vtt",
        onDrop: (paths) => {
          const p = paths.find((x) => SUBS.includes(extOf(x)));
          if (p) void vp.addSub(p);
          else onToast("자막 파일(smi · srt · ass · vtt)을 놓아 주세요.");
        },
      }),
    [onToast],
  );

  const pickSub = async () => {
    const [p] = await api.pickFiles("자막 파일 선택 (smi · srt · ass · vtt)").catch(() => []);
    if (!p) return;
    if (SUBS.includes(extOf(p))) void vp.addSub(p);
    else onToast("자막 파일(smi · srt · ass · vtt)을 골라 주세요.");
  };
  const subOn = () => {
    if (s.sub.id !== "off") return void vp.setSub("off");
    const first = s.subs.find((x) => !x.cannot);
    if (first) void vp.setSub(first.id);
    else onToast("이 영상에 맞는 자막을 찾지 못했어요. 자막 파일을 끌어다 놓아도 돼요.");
  };
  const outside = () => void api.openFile(item.path).catch((e) => onToast(errorText(e)));

  // ---------- 키보드
  const live = useRef({ panel, menu, s, subOn, setBars });
  live.current = { panel, menu, s, subOn, setBars };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const { panel, menu, s, subOn, setBars } = live.current;
      if (menu || e.isComposing || document.querySelector(".modal-backdrop")) return;
      const t = e.target as HTMLElement | null;
      const typing = !!t?.closest?.(".vp input:not([type=range]):not([type=checkbox])");
      if (typing && e.key !== "Escape") return void e.stopImmediatePropagation();
      e.stopImmediatePropagation();
      if (e.altKey || e.metaKey || (e.ctrlKey && !e.key.startsWith("Arrow"))) return;
      if (t?.closest?.(".vp button, .vp label") && (e.key === "Enter" || e.key === " ")) return; // 버튼은 버튼대로
      const step = e.ctrlKey ? 60 : e.shiftKey ? 30 : 5;
      const act: Record<string, () => void> = {
        Escape: () => (panel ? setPanel(null) : s.full ? void vp.setFull(false) : vp.leave()),
        " ": () => vp.toggle(),
        k: () => vp.toggle(),
        ArrowRight: () => vp.move(step),
        ArrowLeft: () => vp.move(-step),
        ArrowUp: () => vp.setVolume(s.volume + 0.05),
        ArrowDown: () => vp.setVolume(s.volume - 0.05),
        Home: () => vp.seek(0),
        Enter: () => void vp.setFull(!s.full),
        f: () => void vp.setFull(!s.full),
        m: () => vp.toggleMute(),
        s: () => vp.skip(),
        n: () => vp.next(),
        p: () => vp.prev(),
        PageDown: () => vp.next(),
        PageUp: () => vp.prev(),
        c: subOn,
        b: () => !s.full && setBars(!s.bars),
        ",": () => vp.setDelay(s.delay - 0.5),
        ".": () => vp.setDelay(s.delay + 0.5),
        "[": () => vp.setRate(s.rate - 0.25),
        "]": () => vp.setRate(s.rate + 0.25),
      };
      // 한글 상태에서도 되게 자판 자리로도 본다
      const f = act[e.key] ?? act[e.key.toLowerCase()] ?? (/^Key[A-Z]$/.test(e.code) ? act[e.code.slice(3).toLowerCase()] : undefined);
      if (!f) return;
      e.preventDefault();
      wake();
      f();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [wake]);

  // ---------- 마우스
  const click = useRef(0);
  useEffect(() => {
    const el = stage.current!;
    const wheel = (e: WheelEvent) => {
      if ((e.target as HTMLElement).closest(".vp-panel")) return;
      e.preventDefault();
      wake();
      vp.setVolume(vp.get().volume + (e.deltaY < 0 ? 0.05 : -0.05));
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [wake]);

  const pic = s.info?.picture;
  const about = [pic && `${codecText(pic.codec)} ${pic.w}×${pic.h}${pic.hdr ? " HDR" : ""}`, s.info?.audio[s.audio] && codecText(s.info.audio[s.audio].codec), s.way === "sound" ? "소리만 바꿔서 재생" : s.way === "picture" ? `그림을 바꿔서 재생${s.encoder ? (s.encoder === "libx264" ? " (CPU)" : " (그래픽카드)") : ""}` : ""].filter(Boolean).join(" · ");
  const toggle = (p: Panel) => setPanel((v) => (v === p ? null : p));

  return (
    <div ref={root} className={"vp" + (still ? " still" : "") + (quiet ? " quiet" : "") + (bare ? " bare" : "") + (s.full ? " full" : "")} role="dialog" aria-label={`영상 보기: ${nameOf(item.path)}`} onPointerMove={onMove} onPointerDown={() => wake()} onPointerLeave={() => wake(500)}>
      <div
        ref={stage}
        className="vp-stage"
        style={{ "--frame": `${box.frame}px`, "--edge": `${box.edge}px` } as CSSProperties}
        onPointerDown={(e) => !s.full && !(e.target as HTMLElement).closest("button, .vp-panel, .vp-end, .vp-error") && dragWindow(api, e)}
        onClick={(e) => {
          if (justDragged() || (e.target as HTMLElement).closest("button, .vp-panel, .vp-end, .vp-error")) return;
          if (panel) return setPanel(null);
          window.clearTimeout(click.current);
          if (e.detail === 1) click.current = window.setTimeout(() => vp.toggle(), 210);
          else if (e.detail === 2) void vp.setFull(!s.full);
        }}
        onContextMenu={(e) => {
          e.preventDefault();
          setMenu({ x: e.clientX, y: e.clientY });
        }}
      >
        <div ref={holder} className="vp-box" style={{ left: box.x, top: box.y, width: box.w, height: box.h }}>
          <Styled />
        </div>
        <Lines up={quiet || !s.full} />
        {s.waiting && !s.error && (
          <div className="vp-wait">
            <div className="spinner" />
            {s.way === "picture" && <span>이 영상은 바꿔 가면서 재생해요. 처음에 조금 걸릴 수 있어요.</span>}
          </div>
        )}
        {s.error && (
          <div className="vp-error">
            <p>{s.error}</p>
            <div className="btn-row">
              <button className="btn primary" onClick={outside}>
                다른 프로그램으로 열기
              </button>
              <button className="btn" onClick={() => vp.leave()}>
                닫기
              </button>
            </div>
          </div>
        )}
        {!panel && <SkipButton skip={settings.videoSkip} />}
        {s.ended && <End />}
        {bare && (
          <button className="vp-handle" title="재생바 보이기 (B)" onClick={() => setBars(true)}>
            <BarsIcon width={15} height={15} /> 재생바 보이기 <kbd>B</kbd>
          </button>
        )}
      </div>

      <div className="vp-top" data-tauri-drag-region={s.full ? undefined : "deep"}>
        <div className="vp-name">
          <b title={item.path}>{nameOf(item.path)}</b>
          <span>{about}</span>
        </div>
        {!s.full && (
          <button className="icon-btn" title="창 최대화" onClick={onMaximize}>
            <MaximizeIcon />
          </button>
        )}
        <button className="icon-btn" title="닫기 (Esc)" onClick={() => vp.leave()}>
          <CloseIcon />
        </button>
      </div>

      <div className="vp-bottom">
        <Bar />
        <div className="vp-row">
          <button className="icon-btn" title={s.prev ? `앞 영상 (P)\n${nameOf(s.prev.item.path)}` : "앞 영상이 없어요"} disabled={!s.prev} onClick={() => vp.prev()}>
            <PrevIcon />
          </button>
          <button className="icon-btn vp-play" title={s.playing ? "일시정지 (Space)" : "재생 (Space)"} aria-label={s.playing ? "일시정지" : "재생"} onClick={() => vp.toggle()}>
            {s.playing ? <PauseIcon width={22} height={22} /> : <PlayIcon width={22} height={22} />}
          </button>
          <button className="icon-btn" title={s.next ? `다음 영상 (N)\n${nameOf(s.next.item.path)}` : "다음 영상이 없어요"} disabled={!s.next} onClick={() => vp.next()}>
            <NextIcon />
          </button>
          <Clock />
          <span className="rn-gap" />
          <button className="icon-btn" title="소리 끄기 (M)" onClick={() => vp.toggleMute()}>
            {s.muted || !s.volume ? <MuteIcon /> : <VolumeIcon />}
          </button>
          <input className="vp-volume" type="range" min={0} max={1} step={0.01} value={s.muted ? 0 : s.volume} aria-label="소리 크기" title="소리 크기 (↑ ↓, 휠)" style={{ "--fill": s.muted ? 0 : s.volume } as CSSProperties} onChange={(e) => vp.setVolume(Number(e.target.value))} />
          <PanelButton on={panel === "sub"} lit={s.sub.id !== "off"} title="자막 (C 로 켜고 끄기)" onClick={() => toggle("sub")}>
            <SubIcon />
          </PanelButton>
          {(s.info?.audio.length ?? 0) > 1 && (
            <PanelButton on={panel === "sound"} title="소리 트랙" onClick={() => toggle("sound")} text>
              소리
            </PanelButton>
          )}
          <PanelButton on={panel === "skip"} lit={!!(s.op || s.ed)} title="오프닝·엔딩 건너뛰기: 찾은 곳 보기, 직접 정하기" onClick={() => toggle("skip")} text>
            <SkipIcon width={17} height={17} /> <span className="vp-word">오프닝·엔딩</span>
          </PanelButton>
          <PanelButton on={panel === "rate"} lit={s.rate !== 1} title="재생 속도 ([ ])" onClick={() => toggle("rate")} text>
            {s.rate}×
          </PanelButton>
          {!s.full && (
            <button className="icon-btn" title="재생바 숨기기 (B)&#10;다시 보려면 B를 누르거나 영상을 오른쪽 클릭" aria-label="재생바 숨기기" onClick={() => setBars(false)}>
              <BarsIcon />
            </button>
          )}
          <button className="icon-btn" title={s.full ? "전체 화면 끝내기 (F)" : "전체 화면 (F, 더블클릭)"} onClick={() => void vp.setFull(!s.full)}>
            {s.full ? <SmallIcon /> : <FullIcon />}
          </button>
        </div>
      </div>

      {panel === "sub" && <SubPanel onPick={pickSub} />}
      {panel === "sound" && (
        <div className="vp-panel" role="menu" aria-label="소리 트랙">
          <h4>소리 트랙</h4>
          {s.info?.audio.map((t) => (
            <Choice key={t.index} on={t.index === s.audio} onClick={() => vp.setAudio(t.index)}>
              {trackText(t)}
            </Choice>
          ))}
        </div>
      )}
      {panel === "rate" && (
        <div className="vp-panel narrow" role="menu" aria-label="재생 속도">
          <h4>재생 속도</h4>
          {RATES.map((r) => (
            <Choice key={r} on={r === s.rate} onClick={() => vp.setRate(r)}>
              {r}×{r === 1 && " (보통)"}
            </Choice>
          ))}
        </div>
      )}
      {panel === "skip" && <SkipPanel settings={settings} savePatch={savePatch} />}
      {menu && (
        <ContextMenu
          x={menu.x}
          y={menu.y}
          title={nameOf(item.path)}
          items={[
            // 재생바를 숨겨 두었으면 다시 켜는 것이 맨 위에
            ...(s.full || s.bars ? [] : [{ label: "재생바 보이기", hint: "B", onClick: () => setBars(true) }]),
            { label: s.playing ? "일시정지" : "재생", hint: "Space", separatorBefore: !s.full && !s.bars, onClick: () => vp.toggle() },
            { label: "처음부터", hint: "Home", onClick: () => vp.restart() },
            { label: s.full ? "전체 화면 끝내기" : "전체 화면", hint: "F", onClick: () => void vp.setFull(!s.full) },
            ...(s.full || !s.bars ? [] : [{ label: "재생바 숨기기", hint: "B", onClick: () => setBars(false) }]),
            { label: "자막 파일 고르기…", separatorBefore: true, onClick: () => void pickSub() },
            { label: "다른 프로그램으로 열기", separatorBefore: true, onClick: () => (vp.pause(), outside()) },
            { label: "폴더에서 보기", onClick: () => void api.revealPath(item.path).catch((e) => onToast(errorText(e))) },
            { label: "닫기", hint: "Esc", separatorBefore: true, onClick: () => vp.leave() },
          ]}
          onClose={() => setMenu(null)}
        />
      )}
    </div>
  );
}

function PanelButton({ on, lit, title, onClick, text, children }: { on: boolean; lit?: boolean; title: string; onClick: () => void; text?: boolean; children: ReactNode }) {
  return (
    <button className={"icon-btn vp-more" + (on ? " active" : "") + (lit ? " lit" : "") + (text ? " text" : "")} title={title} aria-label={title} aria-expanded={on} onClick={onClick}>
      {children}
    </button>
  );
}
function Choice({ on, onClick, disabled, title, children }: { on: boolean; onClick: () => void; disabled?: boolean; title?: string; children: ReactNode }) {
  return (
    <button className="vp-choice" role="menuitemradio" aria-checked={on} disabled={disabled} title={title} onClick={onClick}>
      <span>{on && <CheckIcon width={14} height={14} />}</span>
      <span className="vp-ell">{children}</span>
    </button>
  );
}

// ---------------------------------------------------------------- 시간 막대
function Clock() {
  useVideo();
  const at = useAt(true, 250);
  return (
    <span className="vp-clock">
      {timeText(at)} / {timeText(vp.secs)}
    </span>
  );
}
function Bar() {
  const s = useVideo();
  const at = useAt(true, 200);
  const el = useRef<HTMLDivElement>(null);
  const [over, setOver] = useState<number | null>(null);
  const [drag, setDrag] = useState<number | null>(null);
  const secs = vp.secs || 1;
  const part = (t: number) => Math.max(0, Math.min(1, t / secs));
  const read = (e: { clientX: number }) => {
    const r = el.current!.getBoundingClientRect();
    return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * secs;
  };
  const shown = drag ?? at;
  const mark = (span: Span | null, name: string) => span && <span className="vp-mark" title={name} style={{ left: `${part(span[0]) * 100}%`, width: `${(part(span[1]) - part(span[0])) * 100}%` }} />;
  return (
    <div
      ref={el}
      className="vp-bar"
      role="slider"
      aria-label="재생 위치"
      aria-valuemin={0}
      aria-valuemax={Math.round(secs)}
      aria-valuenow={Math.round(shown)}
      aria-valuetext={timeText(shown)}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        setDrag(read(e));
      }}
      onPointerMove={(e) => {
        setOver(read(e));
        if (drag !== null) setDrag(read(e));
      }}
      onPointerUp={(e) => {
        if (drag === null) return;
        vp.seek(read(e));
        setDrag(null);
      }}
      onPointerCancel={() => setDrag(null)}
      onPointerLeave={() => setOver(null)}
    >
      <div className="vp-track">
        {mark(s.op, "오프닝")}
        {mark(s.ed, "엔딩")}
        <span className="vp-fill" style={{ width: `${part(shown) * 100}%` }} />
      </div>
      <span className="vp-knob" style={{ left: `${part(shown) * 100}%` }} />
      {over !== null && (
        <span className="vp-over" style={{ left: `${part(drag ?? over) * 100}%` }}>
          {timeText(drag ?? over)}
        </span>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- 자막
/** ass 를 꾸밈까지 (글꼴·자리·색·움직임) */
function Styled() {
  const s = useVideo();
  const at = useRef<HTMLDivElement>(null);
  const made = useRef<ASS | null>(null);
  const text = !s.look.plain ? s.sub.ass : undefined;
  useEffect(() => {
    if (!text || !at.current) return;
    try {
      const a = new ASS(text, vp.video, { container: at.current });
      a.delay = vp.get().delay;
      made.current = a;
    } catch {
      vp.setLook({ plain: true }); // 이상한 ass → 글만
    }
    return () => {
      made.current?.destroy();
      made.current = null;
      at.current?.replaceChildren();
    };
  }, [text]);
  useEffect(() => {
    if (made.current) made.current.delay = s.delay;
  }, [s.delay]);
  return <div ref={at} className="vp-ass" />;
}
/** 글로 된 자막 */
function Lines({ up }: { up: boolean }) {
  const s = useVideo();
  const cues = s.sub.ass && !s.look.plain ? undefined : s.sub.tracks[s.sub.at]?.cues;
  const [now, setNow] = useState<Cue[]>([]);
  useEffect(() => {
    if (!cues) return setNow([]);
    let frame = 0;
    let last: Cue[] = [];
    const go = () => {
      const c = cuesAt(cues, vp.at - s.delay);
      if (c.length !== last.length || c.some((x, i) => x !== last[i])) setNow((last = c));
      frame = requestAnimationFrame(go);
    };
    go();
    return () => {
      cancelAnimationFrame(frame);
      setNow([]);
    };
  }, [cues, s.delay]);
  const show = (list: Cue[], where: string) =>
    list.length > 0 && (
      <div className={"vp-lines " + where} style={{ "--size": s.look.size, "--up": s.look.up } as CSSProperties}>
        {list.map((c, i) => (
          <div key={c.from + "|" + i}>
            {c.lines.map((l, k) => (
              <p key={k}>
                {l.map((r, n) => (
                  <span key={n} style={{ fontWeight: r.b ? 800 : undefined, fontStyle: r.i ? "italic" : undefined, textDecoration: r.u ? "underline" : undefined, color: r.color }}>
                    {r.ruby ? (
                      <ruby>
                        {r.text}
                        <rt>{r.ruby}</rt>
                      </ruby>
                    ) : (
                      r.text
                    )}
                  </span>
                ))}
              </p>
            ))}
          </div>
        ))}
      </div>
    );
  return (
    <>
      {show(now.filter((c) => c.top), "top")}
      {show(now.filter((c) => !c.top), up ? "low" : "low lift")}
    </>
  );
}
function Stepper({ label, value, onLess, onMore, onReset, less, more }: { label: string; value: string; onLess: () => void; onMore: () => void; onReset: () => void; less: string; more: string }) {
  return (
    <div className="vp-step">
      <span>{label}</span>
      <button className="btn small" title={less} aria-label={less} onClick={onLess}>
        −
      </button>
      <button className="vp-value" title="처음 값으로" onClick={onReset}>
        {value}
      </button>
      <button className="btn small" title={more} aria-label={more} onClick={onMore}>
        +
      </button>
    </div>
  );
}
function SubPanel({ onPick }: { onPick: () => void }) {
  const s = useVideo();
  const near = s.subs.filter((x) => !x.file || x.file.rank <= 2);
  const far = s.subs.filter((x) => x.file && x.file.rank > 2);
  const [more, setMore] = useState(false);
  const row = (c: (typeof s.subs)[number]) => (
    <Choice key={c.id} on={c.id === s.sub.id} disabled={c.cannot} title={c.cannot ? "그림으로 된 자막은 아직 보여 주지 못해요" : c.file?.path} onClick={() => void vp.setSub(c.id)}>
      {c.name}
      {c.cannot && " (그림 자막)"}
      {c.id === s.sub.id && s.sub.busy && (c.file ? " · 읽는 중…" : " · 영상에서 꺼내는 중…")}
      {c.id === s.sub.id && s.sub.error && " · 못 읽음"}
    </Choice>
  );
  return (
    <div className="vp-panel" role="menu" aria-label="자막">
      <h4>자막</h4>
      <div className="vp-list">
        <Choice on={s.sub.id === "off"} onClick={() => void vp.setSub("off")}>
          끄기
        </Choice>
        {near.map(row)}
        {(more || far.some((c) => c.id === s.sub.id)) && far.map(row)}
        {far.length > 0 && !more && (
          <button className="link-btn" onClick={() => setMore(true)}>
            폴더의 다른 자막 {far.length}개
          </button>
        )}
      </div>
      {s.sub.tracks.length > 1 && (
        <div className="vp-langs">
          {s.sub.tracks.map((t, i) => (
            <button key={i} className={"btn small" + (i === s.sub.at ? " primary" : "")} onClick={() => vp.setSubTrack(i)}>
              {t.name || i + 1}
            </button>
          ))}
        </div>
      )}
      <button className="btn small" onClick={onPick} title="끌어다 놓아도 돼요">
        자막 파일 고르기…
      </button>
      <Stepper label="싱크" value={s.delay ? `${s.delay > 0 ? "+" : ""}${s.delay}초` : "0초"} less="자막을 0.5초 빠르게 (,)" more="자막을 0.5초 늦게 (.)" onLess={() => vp.setDelay(s.delay - 0.5)} onMore={() => vp.setDelay(s.delay + 0.5)} onReset={() => vp.setDelay(0)} />
      {s.sub.ass && (
        <label className="check">
          <input type="checkbox" checked={!s.look.plain} onChange={(e) => vp.setLook({ plain: !e.target.checked })} />
          <span>자막 파일의 글꼴·위치·색 그대로</span>
        </label>
      )}
      {!(s.sub.ass && !s.look.plain) && (
        <>
          <Stepper label="크기" value={`${Math.round(s.look.size * 100)}%`} less="작게" more="크게" onLess={() => vp.setLook({ size: Math.max(0.5, Math.round((s.look.size - 0.1) * 10) / 10) })} onMore={() => vp.setLook({ size: Math.min(3, Math.round((s.look.size + 0.1) * 10) / 10) })} onReset={() => vp.setLook({ size: 1 })} />
          <Stepper label="위치" value={`${s.look.up}%`} less="아래로" more="위로" onLess={() => vp.setLook({ up: Math.max(0, s.look.up - 2) })} onMore={() => vp.setLook({ up: Math.min(80, s.look.up + 2) })} onReset={() => vp.setLook({ up: 6 })} />
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- 오프닝 · 엔딩
function SkipButton({ skip }: { skip: Settings["videoSkip"] }) {
  const s = useVideo();
  const at = useAt(true, 300);
  if (skip === "off" || s.ended || s.error) return null;
  const now = skipAt(at, vp.secs, s.op, s.ed);
  if (!now) return null;
  const next = now.kind === "ed" && s.next?.sure ? s.next.item : null;
  // 엔딩 뒤에 더 있으면 거기로 보내고, 다음 화는 따로 고르게 한다
  return (
    <div className="vp-skips">
      {next && !now.last && (
        <button className="vp-skip more" onClick={() => vp.next()} title={nameOf(next.path)}>
          다음 화 <kbd>N</kbd>
        </button>
      )}
      <button className="vp-skip" onClick={() => vp.skip()} title={next && now.last ? nameOf(next.path) : undefined}>
        {next && now.last ? "다음 화" : now.kind === "op" ? "오프닝 건너뛰기" : "엔딩 건너뛰기"} <kbd>S</kbd>
        {now.kind === "ed" && !now.last && now.left > 0 && <small>뒤에 {timeText(now.left)} 더 있어요</small>}
      </button>
    </div>
  );
}
const BY = { sound: "다른 화와 소리를 비교해서 찾았어요", chapter: "영상에 적힌 챕터에서 찾았어요", me: "직접 정했어요" } as const;

function SkipPanel({ settings, savePatch }: { settings: Settings; savePatch: (p: Partial<Settings>) => void }) {
  const s = useVideo();
  const others = useMemo(() => (s.item ? siblings(s.list, s.item).length : 0), [s.list, s.item]);
  const one = !s.op ? "오프닝" : !s.ed ? "엔딩" : "";
  const about = s.finding
    ? "다른 화와 소리를 비교하는 중이에요. 처음 여는 화는 조금 걸려요."
    : s.op || s.ed
      ? `${BY[s.by ?? "sound"]}. ${settings.videoSkip === "button" ? "그 부분이 나오는 동안 영상 오른쪽 아래에 건너뛰기 버튼이 떠요. " : ""}${one && s.by === "sound" ? `${one}은 다른 화 ${others}개와 같은 노래가 없어서 못 찾았어요.` : ""}`
      : !s.info
        ? "ffmpeg를 쓸 수 없어서 찾지 못했어요. 아래에 직접 적을 수 있어요."
        : s.info.secs < SONG_LEAST
          ? "5분보다 짧은 영상에서는 찾지 않아요. 아래에 직접 적을 수 있어요."
          : !others
            ? "같은 폴더에 비교할 다른 화가 없어요. 아래에 직접 적을 수 있어요."
            : s.by
              ? `다른 화 ${others}개와 비교했는데 똑같이 나오는 노래가 없었어요. 오프닝을 잘라 낸 영상일 수 있어요.`
              : "아직 찾지 못했어요. [다시 찾기]를 눌러 보세요.";
  return (
    <div className="vp-panel wide" role="dialog" aria-label="오프닝·엔딩 건너뛰기">
      <h4>오프닝·엔딩 건너뛰기</h4>
      <div className="vp-langs">
        {([["button", "버튼 보이기"], ["auto", "자동으로"], ["off", "안 하기"]] as const).map(([k, t]) => (
          <button key={k} className={"btn small" + (settings.videoSkip === k ? " primary" : "")} onClick={() => savePatch({ videoSkip: k })}>
            {t}
          </button>
        ))}
      </div>
      <p className="muted vp-by">{about}</p>
      <SongRow kind="op" name="오프닝" span={s.op} />
      <SongRow kind="ed" name="엔딩" span={s.ed} />
      {s.ed && vp.secs - s.ed[1] >= 5 && <p className="muted vp-by">엔딩 뒤에 {timeText(vp.secs - s.ed[1])} 더 있어요. 엔딩을 건너뛰면 그 부분부터 이어서 나와요.</p>}
      <div className="btn-row">
        <button className="btn small" disabled={s.finding || !s.info} onClick={() => vp.findAgain()}>
          다시 찾기
        </button>
      </div>
      <label className="check">
        <input type="checkbox" checked={settings.videoNext} onChange={(e) => savePatch({ videoNext: e.target.checked })} />
        <span>끝나면 다음 화를 이어서 재생</span>
      </label>
    </div>
  );
}
function SongRow({ kind, name, span }: { kind: "op" | "ed"; name: string; span: Span | null }) {
  const s = useVideo();
  const [text, setText] = useState<[string, string]>(["", ""]);
  const [all, setAll] = useState(true);
  useEffect(() => setText(span ? [timeText(span[0]), timeText(span[1])] : ["", ""]), [span]);
  const [a, b] = text.map(readTime);
  const good = a !== null && b !== null && b - a >= 3 && b <= vp.secs + 1;
  const changed = good && (!span || Math.floor(span[0]) !== Math.floor(a) || Math.floor(span[1]) !== Math.floor(b));
  const put = (i: 0 | 1, v: string) => setText((t) => (i ? [t[0], v] : [v, t[1]]));
  const field = (i: 0 | 1, what: string) => (
    <span className="vp-field">
      <input className="text-input compact" value={text[i]} placeholder="0:00" aria-label={`${name} ${what}`} onChange={(e) => put(i, e.target.value)} />
      <button className="btn small" title={`지금 보고 있는 곳을 ${name} ${what}으로`} onClick={() => put(i, timeText(vp.at))}>
        지금
      </button>
    </span>
  );
  return (
    <div className="vp-song">
      <b>{name}</b>
      {field(0, "시작")}
      <span>~</span>
      {field(1, "끝")}
      {changed ? (
        <button className="btn small primary" onClick={() => vp.setSong(kind, [a, b], all)}>
          저장
        </button>
      ) : (
        <button className="btn small" disabled={!span} onClick={() => vp.setSong(kind, null, false)}>
          지우기
        </button>
      )}
      {changed && (
        <label className="check">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          <span>다른 화에서도 이 소리를 찾아서 쓰기</span>
        </label>
      )}
      {text[0] && text[1] && !good && <small className="error-text">{s.info ? "시작보다 끝이 3초 넘게 뒤여야 해요. 1:30처럼 적어 주세요." : ""}</small>}
    </div>
  );
}

// ---------------------------------------------------------------- 끝났을 때
function End() {
  const s = useVideo();
  return (
    <div className="vp-end">
      {s.next && (
        <>
          <span className="muted">{s.count !== null ? `${s.count}초 뒤에 다음 화를 재생해요` : s.next.sure ? "다음 화" : "다음 영상"}</span>
          <b>{nameOf(s.next.item.path)}</b>
        </>
      )}
      <div className="btn-row">
        {s.next && (
          <button className="btn primary" autoFocus onClick={() => vp.next()}>
            {s.count !== null ? "지금 재생" : "재생"}
          </button>
        )}
        {s.count !== null && (
          <button className="btn" onClick={() => vp.stay()}>
            취소
          </button>
        )}
        <button className="btn" onClick={() => vp.restart()}>
          처음부터 다시
        </button>
        <button className="btn" onClick={() => vp.leave()}>
          닫기
        </button>
      </div>
    </div>
  );
}
