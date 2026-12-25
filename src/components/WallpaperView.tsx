// 0.24.0 '바탕화면' 탭: 바탕화면 변경기가 모니터마다 무엇을 보여 주는지, 그리고 넘기기·멈춤·즐겨찾기·다시 안 보기·프로필.
// 사진 폴더·꾸미기·효과 같은 설정은 여기 또 만들지 않는다 → [설정 창 열기] (같은 값을 고치는 곳을 둘로 두지 않는다).
// 말과 계산은 lib/wallpaper.ts, 주고받는 일은 lib/useWallpaper.ts.

import { useState } from "react";
import { errorText, type Api } from "../lib/api";
import { deleteRow } from "../lib/deleteKey";
import type { Settings, WallMonitor } from "../lib/types";
import { useNow, useWallpaper, type Wall } from "../lib/useWallpaper";
import { everyText, fitBox, HOLD_TIMES, hideLines, holdText, isWeb, leftText, monitorHoldText, photoName, photosText, sortedMonitors } from "../lib/wallpaper";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { ChevronIcon, HeartIcon, NextIcon, PauseIcon, PlayIcon, PrevIcon } from "./Icons";

/** 지금 깔린 그림. 바뀌면 새 그림을 다 읽은 뒤에 갈아 끼운다 (깜빡이지 않게) */
export function WallPic({ api, m, maxW, maxH }: { api: Api; m: WallMonitor; maxW: number; maxH: number }) {
  const url = m.image ? api.mediaUrl(m.image, { v: m.imageTime }) : null;
  const [ok, setOk] = useState<string | null>(null);
  return (
    <span className="wl-pic" style={fitBox(m, maxW, maxH)}>
      {[ok, url].map(
        (u, i) => u && (i === 0 || u !== ok) && <img key={u} className={u === ok ? "on" : ""} src={u} alt="" draggable={false} decoding="async" onLoad={() => setOk(u)} />,
      )}
    </span>
  );
}

/** [멈춤 ▾] 에 나오는 것 */
export const holdItems = (w: Wall, monitor: number | null): MenuItem[] =>
  (
    [
      ["사진 바꾸기만 멈춤", "pause"],
      ["방해 금지 (움직이는 화면도 멈춤)", "dnd"],
    ] as const
  ).map(([label, kind]) => ({ label, children: HOLD_TIMES.map(([t, min]) => ({ label: t, onClick: () => void w.hold(kind, monitor, min) })) }));

/** 꺼져 있거나 못 찾았을 때 */
function NotOn({ w, onPick }: { w: Wall; onPick: () => void }) {
  const st = w.st!;
  return (
    <div className="empty wl-off">
      {st.installed || st.connected ? (
        <>
          {st.error ?? "바탕화면 변경기가 꺼져 있어요."}
          <br />
          <span className="muted">{st.connected ? "잠깐 바쁠 수 있어요." : "켜면 여기서 지금 바탕화면을 보고 넘기거나 멈출 수 있어요."}</span>
          <div className="btn-row">
            <button className="btn primary" disabled={w.starting} onClick={() => void w.start()}>
              {w.starting ? "켜는 중…" : st.connected ? "다시 보기" : "바탕화면 변경기 켜기"}
            </button>
          </div>
        </>
      ) : (
        <>
          바탕화면 변경기를 찾지 못했어요.
          <br />
          <span className="muted">
            찾은 곳: <span className="wl-path">{st.dir}</span>
          </span>
          <div className="btn-row">
            <button className="btn" onClick={onPick}>
              폴더 고르기…
            </button>
          </div>
        </>
      )}
    </div>
  );
}

interface Props {
  api: Api;
  settings: Settings;
  savePatch: (patch: Partial<Settings>) => Promise<void>;
  shown: boolean;
  onToast: (msg: string, ms?: number) => void;
  onSettings: () => void;
}

export function WallpaperView({ api, savePatch, shown, onToast, onSettings }: Props) {
  const w = useWallpaper(api, shown, onToast);
  const s = w.st?.status ?? null;
  const now = useNow(shown && !!s);
  const [menu, setMenu] = useState<{ x: number; y: number; title?: string; items: MenuItem[] } | null>(null);
  const [ask, setAsk] = useState<ConfirmState | null>(null);

  const pickDir = async () => {
    const dir = await api.pickFolder("바탕화면 변경기 폴더 고르기");
    if (dir) await savePatch({ wallpaperDir: dir });
  };

  if (!w.st) return <div className="empty">불러오는 중…</div>;
  if (!s) return <NotOn w={w} onPick={() => void pickDir()} />;

  const mons = sortedMonitors(s);
  const hold = holdText(w.st, now);
  const askHide = (m: WallMonitor) => m.photos?.length && setAsk({ title: "다시 안 보기", lines: hideLines(m), confirmText: "다시 안 보기", onConfirm: () => void w.hide(m) });
  const below = (el: HTMLElement, title: string, items: MenuItem[]) => {
    const r = el.getBoundingClientRect();
    setMenu({ x: r.left, y: r.bottom + 4, title, items });
  };
  const openAt = (p: string) => void api.revealPath(p).catch((e) => onToast(errorText(e)));
  const copy = (ps: string[]) =>
    void navigator.clipboard.writeText(ps.join("\n")).then(
      () => onToast(ps.length > 1 ? `${ps.length}개를 복사했어요` : "복사했어요"),
      () => onToast("복사하지 못했어요."),
    );

  const cardMenu = (m: WallMonitor): MenuItem[] => {
    const photos = m.photos ?? [];
    const files = photos.filter((p) => !isWeb(p));
    const items: MenuItem[] = [
      { label: "다음 화면", onClick: () => void w.turn("next", m.index) },
      { label: "이전 화면", onClick: () => void w.turn("prev", m.index) },
    ];
    if (m.held) items.push({ label: "이 모니터 다시 시작", onClick: () => void w.resume(m.index) });
    else if (!s.paused) items.push({ label: "이 모니터만 멈춤", children: holdItems(w, m.index).flatMap((k) => k.children!.map((c) => ({ ...c, label: `${k.label.startsWith("방해") ? "방해 금지" : "사진만 멈춤"} · ${c.label}` }))) });
    if (photos.length) items.push({ label: m.favorite ? "즐겨찾기에서 빼기" : "즐겨찾기", separatorBefore: true, onClick: () => void w.favorite(m) });
    if (files.length === 1) items.push({ label: "파일 위치 열기", onClick: () => openAt(files[0]) });
    if (files.length > 1) items.push({ label: "파일 위치 열기", children: files.map((p) => ({ label: photoName(p), onClick: () => openAt(p) })) });
    if (photos.length) {
      items.push({ label: photos.every(isWeb) ? "주소 복사" : "파일 경로 복사", onClick: () => copy(photos) });
      items.push({ label: "다시 안 보기…", danger: true, deleteKey: true, separatorBefore: true, onClick: () => askHide(m) });
    }
    return items;
  };

  return (
    <div className="wl">
      <div className="bj-status on">
        <span className="bj-dot" />
        <div className="bj-status-text">
          <b>바탕화면 변경기 {w.st.version}</b>
          <span className="muted">{s.profile ? `프로필 '${s.profile}'` : "사진 폴더·꾸미기·효과는 설정 창에서 바꿔요"}</span>
        </div>
        <button className="btn small" onClick={() => void w.open("player")}>
          플레이어 열기
        </button>
        <button className="btn small" onClick={() => void w.open("settings")}>
          설정 창 열기
        </button>
      </div>

      <div className="wl-all">
        <span className="muted">모든 모니터</span>
        <button className="btn small" onClick={() => void w.turn("prev", null)}>
          <PrevIcon width={14} height={14} /> 이전 화면
        </button>
        <button className="btn small" onClick={() => void w.turn("next", null)}>
          <NextIcon width={14} height={14} /> 다음 화면
        </button>
        {!hold && (
          <button className="btn small" aria-haspopup="menu" onClick={(e) => below(e.currentTarget, "모든 모니터 멈춤", holdItems(w, null))}>
            <PauseIcon width={14} height={14} /> 멈춤 <ChevronIcon width={12} height={12} className="wl-down" />
          </button>
        )}
        <button
          className="btn small"
          aria-haspopup="menu"
          onClick={async (e) => {
            const el = e.currentTarget;
            const names = await w.profiles();
            below(el, "프로필", names.length ? names.map((n) => ({ label: n, checked: n === s.profile, onClick: () => void w.applyProfile(n) })) : [{ label: "저장한 프로필이 없어요", disabled: true }]);
          }}
        >
          프로필 <ChevronIcon width={12} height={12} className="wl-down" />
        </button>
        {(s.busy || w.going === 0) && <span className="muted">바꾸는 중…</span>}
      </div>

      {hold && (
        <div className="wl-hold">
          <PauseIcon width={15} height={15} />
          <span>{hold}</span>
          <button className="btn small primary" onClick={() => void w.resume(null)}>
            <PlayIcon width={13} height={13} /> 다시 시작
          </button>
        </div>
      )}

      <div className="wl-cards">
        {mons.map((m) => {
          const held = monitorHoldText(m, now);
          const left = leftText(m.nextChange, now);
          const has = !!m.photos?.length;
          return (
            <article
              key={m.id}
              className="wl-card"
              aria-label={`${m.index}번 모니터`}
              {...deleteRow(() => askHide(m))}
              onContextMenu={(e) => {
                e.preventDefault();
                setMenu({ x: e.clientX, y: e.clientY, title: `${m.index}번 모니터`, items: cardMenu(m) });
              }}
            >
              <div className="wl-frame">
                <WallPic api={api} m={m} maxW={230} maxH={180} />
              </div>
              <div className="wl-info">
                <div className="wl-head">
                  <b>{m.index}번 모니터</b>
                  <span className="muted">
                    {m.width}×{m.height}
                  </span>
                  {m.animated && <span className="wl-tag">움직이는 화면</span>}
                </div>
                <div className="wl-photo" title={m.photos?.join("\n")}>
                  {photosText(m)}
                </div>
                <div className={"wl-when" + (held ? " held" : "")}>
                  {held ?? (w.going === m.index ? "바꾸는 중…" : hold ? "멈춰 있어요" : left ? [left === "곧" ? "곧 바뀌어요" : `다음 화면까지 ${left}`, everyText(m.intervalSeconds)].filter(Boolean).join(" · ") : "자동으로 바꾸지 않아요")}
                </div>
                <div className="wl-btns">
                  <button className="icon-btn" title="이 모니터만 이전 화면" onClick={() => void w.turn("prev", m.index)}>
                    <PrevIcon width={16} height={16} />
                  </button>
                  <button className="icon-btn" title="이 모니터만 다음 화면" onClick={() => void w.turn("next", m.index)}>
                    <NextIcon width={16} height={16} />
                  </button>
                  <button className={"icon-btn" + (m.favorite ? " fav" : "")} disabled={!has} aria-pressed={!!m.favorite} title={m.favorite ? "즐겨찾기에서 빼기" : "즐겨찾기 (더 자주 나와요)"} onClick={() => void w.favorite(m)}>
                    <HeartIcon width={16} height={16} fill={m.favorite ? "currentColor" : "none"} />
                  </button>
                  {m.held ? (
                    <button className="btn small" onClick={() => void w.resume(m.index)}>
                      다시 시작
                    </button>
                  ) : (
                    !hold && (
                      <button className="btn small" aria-haspopup="menu" title="이 모니터만 멈춤" onClick={(e) => below(e.currentTarget, `${m.index}번 모니터만 멈춤`, holdItems(w, m.index))}>
                        멈춤 <ChevronIcon width={12} height={12} className="wl-down" />
                      </button>
                    )
                  )}
                  <button className="btn small" disabled={!has} title="이 사진을 다시 안 보이게 · Delete 키" onClick={() => askHide(m)}>
                    다시 안 보기
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </div>

      <p className="muted wl-foot">
        홈 위젯과 게임하는 동안 쉬기는{" "}
        <button className="link-btn inline" onClick={onSettings}>
          모아 설정
        </button>
        에서 켜고 꺼요.
      </p>

      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </div>
  );
}
