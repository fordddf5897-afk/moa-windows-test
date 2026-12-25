// 0.24.0 바탕화면 변경기와 잇기: 바탕화면 탭과 홈 위젯이 보여 줄 말과 할 일 (화면 없이, `npm test`).
// 상태는 바탕화면 변경기가 답한 그대로이고 (types.ts WallStatus), 여기서는 사람이 읽을 말로만 바꾼다.

import type { WallHold, WallMonitor, WallpaperState, WallStatus } from "./types";

const two = (n: number) => String(n).padStart(2, "0");

/** "2026-12-25T15:30:00" (이 PC의 시각) → "15:30" · "내일 03:00" · "12월 27일 03:00" */
export function clock(iso: string, now: Date): string {
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return "";
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(t) - day(now)) / 86_400_000);
  return `${days === 0 ? "" : days === 1 ? "내일 " : `${t.getMonth() + 1}월 ${t.getDate()}일 `}${two(t.getHours())}:${two(t.getMinutes())}`;
}

/** 다음에 바뀔 때까지: "0:24" · "1:05:00". 이미 지났으면 "곧", 안 바뀌면 "" */
export function leftText(next: string | null | undefined, now: Date): string {
  if (!next) return "";
  const s = Math.ceil((new Date(next).getTime() - now.getTime()) / 1000);
  if (Number.isNaN(s)) return "";
  if (s <= 0) return "곧";
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h ? `${h}:${two(m)}:${two(s % 60)}` : `${m}:${two(s % 60)}`;
}

/** 30 → "30초마다", 5400 → "1시간 30분마다" */
export function everyText(sec: number | null | undefined): string {
  if (!sec || sec <= 0) return "";
  const parts = [
    [Math.floor(sec / 3600), "시간"],
    [Math.floor((sec % 3600) / 60), "분"],
    [Math.floor(sec % 60), "초"],
  ].filter(([n]) => n);
  return parts.map(([n, u]) => `${n}${u}`).join(" ") + "마다";
}

/** 누가 멈췄는지 (이름표 → 이름). 사람이면 "" */
const WHO: Record<string, string> = { user: "", moa: "모아", bangju: "방주", aihub: "AI 올인원" };
const whoOf = (by: string | null | undefined) => (by ? (WHO[by] ?? by) : "");

const untilText = (until: string | null | undefined, now: Date) => (until ? `${clock(until, now)}까지` : "다시 켤 때까지");

/** 여럿이 멈췄을 때 보여 줄 하나: 방해 금지 먼저, 더 오래가는 것, 같으면 사람 것 (바탕화면 변경기 MonitorHold.Stronger 와 같게) */
export function strongest(holds: WallHold[]): WallHold | null {
  let best: WallHold | null = null;
  const end = (h: WallHold) => (h.until ? new Date(h.until).getTime() : Infinity);
  for (const h of holds) {
    if (!best) best = h;
    else if ((h.kind === "dnd") !== (best.kind === "dnd")) best = h.kind === "dnd" ? h : best;
    else if (end(h) !== end(best)) best = end(h) > end(best) ? h : best;
    else if (h.by === "user" && best.by !== "user") best = h;
  }
  return best;
}

/** 모든 모니터가 멈춰 있으면 그 이유. 멈춘 것이 없으면 null */
export function holdText(st: WallpaperState, now: Date): string | null {
  const s = st.status;
  if (!s?.paused) return null;
  const h = strongest(s.holds.filter((x) => x.monitor === null));
  if (h?.by === "moa") return "모아에서 켠 게임을 하는 동안 쉬고 있어요";
  const who = whoOf(h?.by);
  return `${s.dnd ? "방해 금지 중" : "사진 바꾸기 멈춤"} (${who ? `${who} · ` : ""}${untilText(s.pausedUntil, now)})`;
}

/** 이 모니터만 멈춰 있으면 */
export function monitorHoldText(m: WallMonitor, now: Date): string | null {
  if (!m.held) return null;
  const who = whoOf(m.heldBy);
  return `이 모니터만 ${m.held === "dnd" ? "방해 금지" : "멈춤"} (${who ? `${who} · ` : ""}${untilText(m.heldUntil, now)})`;
}

/** 위젯 한 줄: 멈춤이 있으면 그것, 아니면 가장 먼저 바뀔 때까지 */
export function widgetText(st: WallpaperState, now: Date): string {
  const hold = holdText(st, now);
  if (hold) return hold;
  const s = st.status;
  if (!s) return "";
  if (s.busy) return "바꾸는 중…";
  const nexts = s.monitors.filter((m) => !m.held && m.nextChange).map((m) => m.nextChange!);
  const next = nexts.length ? nexts.reduce((a, b) => (a < b ? a : b)) : s.nextChange;
  const left = leftText(next, now);
  const held = s.monitors.filter((m) => m.held).map((m) => `${m.index}번`);
  const tail = held.length ? ` · ${held.join(", ")} 멈춤` : "";
  if (!left) return held.length ? `${held.join(", ")} 모니터 멈춤` : "자동으로 바꾸지 않아요";
  return (left === "곧" ? "곧 바뀌어요" : `다음 화면까지 ${left}`) + tail;
}

/** 사진이 인터넷 주소일 수도 있다 (바탕화면 변경기의 '인터넷 주소' 폴더) */
export const isWeb = (photo: string) => /^https?:/i.test(photo);

export function photoName(photo: string): string {
  const last = (isWeb(photo) ? photo.replace(/[?#].*$/, "") : photo).split(/[\\/]/).filter(Boolean).pop() ?? photo; // 파일 이름의 # 은 이름의 일부
  if (!isWeb(photo)) return last;
  try {
    return decodeURIComponent(last);
  } catch {
    return last;
  }
}

/** 카드의 사진 줄: 한 장이면 이름, 여러 장이면 "이름 외 2장" */
export function photosText(m: WallMonitor): string {
  const p = m.photos ?? [];
  return p.length ? photoName(p[0]) + (p.length > 1 ? ` 외 ${p.length - 1}장` : "") : "아직 바꾼 적이 없어요";
}

/** [다시 안 보기] 확인 창에 적을 말 */
export function hideLines(m: WallMonitor): string[] {
  const n = m.photos?.length ?? 0;
  return [
    n > 1 ? `${m.index}번 모니터에 지금 나오는 사진 ${n}장을 다시 안 보이게 할까요?` : `'${photosText(m)}'을(를) 다시 안 보이게 할까요?`,
    "파일은 지우지 않고, 바로 다음 사진으로 바뀌어요. 바탕화면 변경기 [설정 창] → 일반 → 다시 안 보기 목록에서 되돌릴 수 있어요.",
  ];
}

/** 화면에 그릴 그림의 크기: 정한 상자 안에 꽉 차게, 모니터 비율 그대로 */
export function fitBox(m: Pick<WallMonitor, "width" | "height">, maxW: number, maxH: number): { width: number; height: number } {
  const [w, h] = m.width > 0 && m.height > 0 ? [m.width, m.height] : [16, 9];
  const k = Math.min(maxW / w, maxH / h);
  return { width: Math.round(w * k), height: Math.round(h * k) };
}

export type HoldKind = "pause" | "dnd";
/** 멈출 시간 (바탕화면 변경기 알림 메뉴와 같은 시간들). 0 = 다시 켤 때까지 */
export const HOLD_TIMES: [string, number][] = [
  ["30분", 30],
  ["1시간", 60],
  ["3시간", 180],
  ["다시 켤 때까지", 0],
];

export const sortedMonitors = (s: WallStatus | null | undefined) => [...(s?.monitors ?? [])].sort((a, b) => a.index - b.index);
