// 0.17.0: 아래쪽 작은 플레이어. 음악을 재생하는 동안 어느 탭에서든 보인다. 소리는 lib/player.ts 가 낸다.

import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import type { Api } from "../lib/api";
import { setMany } from "../lib/dragPick";
import { artistOf, lengthText, titleOf, type Entry } from "../lib/music";
import { player, usePlayer, usePlayerTime } from "../lib/player";
import type { Song } from "../lib/types";
import { CloseIcon, MuteIcon, NextIcon, NoteIcon, PauseIcon, PlayIcon, PrevIcon, QueueIcon, RepeatIcon, ShuffleIcon, VolumeIcon } from "./Icons";
import { VirtualGrid, type GridHandle } from "./VirtualGrid";

/** 앨범 그림. 없으면 음표 */
export function Cover({ api, song, px }: { api: Api; song: Song | undefined; px: number }) {
  const url = song && !song.cloud ? api.mediaUrl(song.path, { cover: px, v: song.mtime }) : "";
  const [bad, setBad] = useState("");
  return <span className="mu-cover">{url && bad !== url ? <img src={url} alt="" draggable={false} loading="lazy" onError={() => setBad(url)} /> : <NoteIcon width="42%" height="42%" strokeWidth={1.6} />}</span>;
}

function Seek() {
  const t = usePlayerTime();
  const [hold, setHold] = useState<number | null>(null); // 끄는 동안은 소리를 옮기지 않는다
  const at = hold ?? t.at;
  const done = () => {
    if (hold !== null) player.seek(hold);
    setHold(null);
  };
  return (
    <div className="pb-seek">
      <span>{lengthText(at)}</span>
      <input
        type="range"
        min={0}
        max={Math.max(1, t.secs)}
        step={0.1}
        value={Math.min(at, Math.max(1, t.secs))}
        aria-label="재생 위치"
        style={{ "--fill": t.secs ? Math.min(1, at / t.secs) : 0 } as CSSProperties}
        onChange={(e) => setHold(Number(e.target.value))}
        onPointerUp={done}
        onKeyUp={done}
        onBlur={done}
      />
      <span>{lengthText(t.secs)}</span>
    </div>
  );
}

const ROW = { min: 0, gap: 0, cellH: 38, headH: 0 };

function QueueList({ onClose }: { onClose: () => void }) {
  const { q, playing } = usePlayer();
  const [sel, setSel] = useState<Set<string>>(new Set());
  const grid = useRef<GridHandle<Entry> | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const sections = useMemo(() => [{ key: "", title: "", items: q.list }], [q.list]);
  const now = q.list[q.at]?.id;
  const live = useRef({ sel, onClose });
  live.current = { sel, onClose };
  useEffect(() => {
    grid.current?.reveal(q.at);
    // 열 때 한 번: 지금 곡이 보이게
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (document.querySelector(".modal-backdrop, .menu-backdrop") || e.isComposing) return;
      const s = live.current.sel;
      if (e.key === "Escape") s.size ? setSel(new Set()) : live.current.onClose();
      else if (e.key === "Delete" && s.size) {
        player.remove([...s].map(Number));
        setSel(new Set());
      } else return;
      e.preventDefault();
      e.stopImmediatePropagation();
    };
    const away = (e: PointerEvent) => {
      const t = e.target as HTMLElement;
      if (!box.current?.contains(t) && !t.closest(".pb")) live.current.onClose();
    };
    window.addEventListener("keydown", onKey, true);
    window.addEventListener("pointerdown", away, true);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener("pointerdown", away, true);
    };
  }, []);
  return (
    <div className="pb-queue" ref={box} role="dialog" aria-label="재생 목록">
      <div className="pb-queue-top">
        <b>재생 목록</b>
        <span className="muted">
          {(q.at + 1).toLocaleString()} / {q.list.length.toLocaleString()}곡
        </span>
        <span className="rn-gap" />
        {sel.size > 0 && (
          <button
            className="btn small"
            title="목록에서만 빼요. 파일은 그대로예요 (Delete)"
            onClick={() => {
              player.remove([...sel].map(Number));
              setSel(new Set());
            }}
          >
            {sel.size}곡 빼기
          </button>
        )}
        <button className="icon-btn" title="닫기 (Esc)" onClick={onClose}>
          <CloseIcon width={15} height={15} />
        </button>
      </div>
      <div className="pb-queue-list" data-scroller>
        <VirtualGrid
          sections={sections}
          keyOf={(e) => String(e.id)}
          size={ROW}
          handle={grid}
          isOn={(k) => sel.has(k)}
          onPick={(keys, on) => setSel((s) => setMany(s, keys, on))}
          label="재생 목록"
          render={(e, _i, style) => (
            <div key={e.id} data-pick={String(e.id)} role="row" style={style} className={"pb-row" + (sel.has(String(e.id)) ? " picked" : "") + (e.id === now ? " now" : "")} title="더블클릭하면 이 곡부터 재생해요" onDoubleClick={() => player.jump(e.id)}>
              <span className="pb-row-mark">{e.id === now ? playing ? <PlayIcon width={12} height={12} /> : <PauseIcon width={12} height={12} /> : null}</span>
              <span className="pb-row-title">
                {titleOf(e.song)} <span className="muted">{artistOf(e.song)}</span>
              </span>
              <span className="muted">{lengthText(e.song.secs)}</span>
              <button className="icon-btn" tabIndex={-1} title="재생 목록에서 빼기" onClick={() => player.remove([e.id])}>
                <CloseIcon width={13} height={13} />
              </button>
            </div>
          )}
        />
      </div>
    </div>
  );
}

export function PlayerBar({ api, onOpen }: { api: Api; onOpen: () => void }) {
  const s = usePlayer();
  const [list, setList] = useState(false);
  const song = s.q.list[s.q.at]?.song;
  useEffect(() => {
    if (!song) setList(false);
  }, [song]);
  if (!song) return null;
  const quiet = s.muted || s.volume === 0;
  return (
    <div className="pb" role="region" aria-label="음악 플레이어">
      {list && <QueueList onClose={() => setList(false)} />}
      <button className="pb-song" onClick={onOpen} title={`${titleOf(song)}\n${[artistOf(song), song.album].filter(Boolean).join(" · ")}\n누르면 음악 탭으로 가요`}>
        <Cover api={api} song={song} px={128} />
        <span className="pb-text">
          <b>{titleOf(song)}</b>
          <span className="muted">{artistOf(song) || song.album || "가수 이름 없음"}</span>
        </span>
      </button>
      <div className="pb-main">
        <div className="pb-buttons">
          <button className={"icon-btn" + (s.shuffle ? " active" : "")} aria-pressed={s.shuffle} title={s.shuffle ? "셔플 끄기" : "셔플 켜기"} onClick={() => player.toggleShuffle()}>
            <ShuffleIcon width={16} height={16} />
          </button>
          <button className="icon-btn" title="앞 곡 (Ctrl+←)" onClick={() => player.prev()}>
            <PrevIcon width={17} height={17} />
          </button>
          <button className="pb-play" title={s.playing ? "일시정지 (음악 탭에서 Space)" : "재생 (음악 탭에서 Space)"} aria-label={s.playing ? "일시정지" : "재생"} onClick={() => player.toggle()}>
            {s.playing ? <PauseIcon /> : <PlayIcon />}
          </button>
          <button className="icon-btn" title="다음 곡 (Ctrl+→)" onClick={() => player.next()}>
            <NextIcon width={17} height={17} />
          </button>
          <button className={"icon-btn pb-repeat" + (s.repeat !== "off" ? " active" : "")} title={{ off: "반복 안 함 → 누르면 전체 반복", all: "전체 반복 → 누르면 한 곡 반복", one: "한 곡 반복 → 누르면 반복 안 함" }[s.repeat]} onClick={() => player.nextRepeat()}>
            <RepeatIcon width={16} height={16} />
            {s.repeat === "one" && <i>1</i>}
          </button>
        </div>
        <Seek />
      </div>
      <div className="pb-right">
        <button className={"icon-btn" + (list ? " active" : "")} title="재생 목록" onClick={() => setList((v) => !v)}>
          <QueueIcon width={17} height={17} />
        </button>
        <button className="icon-btn" title={quiet ? "소리 켜기" : "음소거"} onClick={() => player.toggleMute()}>
          {quiet ? <MuteIcon width={17} height={17} /> : <VolumeIcon width={17} height={17} />}
        </button>
        <input
          className="pb-volume"
          type="range"
          min={0}
          max={1}
          step={0.02}
          value={s.muted ? 0 : s.volume}
          aria-label="소리 크기"
          title={`소리 크기 ${Math.round((s.muted ? 0 : s.volume) * 100)}%`}
          style={{ "--fill": s.muted ? 0 : s.volume } as CSSProperties}
          onChange={(e) => player.setVolume(Number(e.target.value))}
        />
        <button className="icon-btn" title="음악 끄기" onClick={() => player.close()}>
          <CloseIcon width={15} height={15} />
        </button>
      </div>
    </div>
  );
}
