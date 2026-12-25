// 0.24.0 홈 맨 위의 작은 바탕화면 위젯. 누르면 '바탕화면' 탭, 버튼은 모든 모니터에 한꺼번에.
// 끄기: 오른쪽 클릭 → 홈에서 빼기 (다시 켜기는 설정 → 바탕화면). 바탕화면 변경기가 이 PC에 없으면 아예 안 보인다.

import { useState } from "react";
import type { Api } from "../lib/api";
import { useNow, useWallpaper } from "../lib/useWallpaper";
import { holdText, sortedMonitors, widgetText } from "../lib/wallpaper";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { HeartIcon, NextIcon, PauseIcon, PlayIcon, PrevIcon } from "./Icons";
import { WallPic } from "./WallpaperView";

interface Props {
  api: Api;
  shown: boolean;
  onOpen: () => void;
  onToast: (msg: string, ms?: number) => void;
  onRemove: () => void;
}

export function WallpaperWidget({ api, shown, onOpen, onToast, onRemove }: Props) {
  const w = useWallpaper(api, shown, onToast);
  const st = w.st;
  const s = st?.status ?? null;
  const now = useNow(shown && !!s);
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);

  if (!st) return <section className="ww" aria-hidden />; // 첫 답이 올 때까지 자리만 (아래 앱이 밀려 내려가지 않게)
  if (!st.connected && !st.installed) return null;

  const paused = !!s && !!holdText(st, now);
  const items: MenuItem[] = [
    { label: "바탕화면 탭 열기", onClick: onOpen },
    ...(s
      ? [
          { label: "플레이어 열기", onClick: () => void w.open("player") },
          { label: "바탕화면 변경기 설정 창 열기", onClick: () => void w.open("settings") },
        ]
      : []),
    { label: "홈에서 빼기", danger: true, deleteKey: true, separatorBefore: true, onClick: onRemove },
  ];
  const onContextMenu = (e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setMenu({ x: e.clientX, y: e.clientY });
  };
  const more = menu && <ContextMenu x={menu.x} y={menu.y} title="바탕화면" items={items} onClose={() => setMenu(null)} />;

  if (!s)
    return (
      <section className="ww off" onContextMenu={onContextMenu}>
        <span className="muted">{st.error ?? "바탕화면 변경기가 꺼져 있어요."}</span>
        {!st.connected && (
          <button className="btn small" disabled={w.starting} onClick={() => void w.start()}>
            {w.starting ? "켜는 중…" : "켜기"}
          </button>
        )}
        {more}
      </section>
    );

  return (
    <section className="ww" onContextMenu={onContextMenu}>
      <button className="ww-pics" title="바탕화면 탭 열기" onClick={onOpen}>
        {sortedMonitors(s).map((m) => (
          <span key={m.id} className={"ww-mon" + (m.held || paused ? " held" : "")}>
            <WallPic api={api} m={m} maxW={150} maxH={84} />
            <span className="ww-no">
              {m.index}
              {m.favorite && <HeartIcon width={10} height={10} fill="currentColor" />}
            </span>
          </span>
        ))}
      </button>
      <div className="ww-side">
        <div className="ww-text" title={widgetText(st, now)}>
          {w.going !== null ? "바꾸는 중…" : widgetText(st, now)}
        </div>
        <div className="ww-btns">
          <button className="icon-btn" title="모든 모니터 이전 화면" onClick={() => void w.turn("prev", null)}>
            <PrevIcon />
          </button>
          <button className="icon-btn" title="모든 모니터 다음 화면" onClick={() => void w.turn("next", null)}>
            <NextIcon />
          </button>
          {paused ? (
            <button className="icon-btn active" title="다시 시작" onClick={() => void w.resume(null)}>
              <PlayIcon />
            </button>
          ) : (
            <button className="icon-btn" title="모두 멈춤 (방해 금지, 다시 켤 때까지)" onClick={() => void w.hold("dnd", null, 0)}>
              <PauseIcon />
            </button>
          )}
        </div>
      </div>
      {more}
    </section>
  );
}
