// Small inline SVG icons (no icon library needed).
import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement>;
const base = (p: P) => ({
  width: 18,
  height: 18,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  ...p,
});

export const SearchIcon = (p: P) => (
  <svg {...base(p)}><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
);
export const PinIcon = (p: P) => (
  <svg {...base(p)}><path d="M12 17v5" /><path d="M9 10.76V4h6v6.76l2.5 3.74H6.5z" /><path d="M8 4h8" /></svg>
);
export const RefreshIcon = (p: P) => (
  <svg {...base(p)}><path d="M21 12a9 9 0 1 1-2.64-6.36" /><path d="M21 3v6h-6" /></svg>
);
export const GearIcon = (p: P) => (
  <svg {...base(p)}>
    <circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
  </svg>
);
export const CloseIcon = (p: P) => (
  <svg {...base(p)}><path d="M18 6 6 18M6 6l12 12" /></svg>
);
/** 최대화: one big square. */
export const MaximizeIcon = (p: P) => (
  <svg {...base(p)}><rect x="5" y="5" width="14" height="14" rx="1.5" /></svg>
);
/** 원래 크기로: two overlapping squares, like Windows' restore button. */
export const RestoreIcon = (p: P) => (
  <svg {...base(p)}><rect x="4" y="8" width="12" height="12" rx="1.5" /><path d="M8 8V5.5A1.5 1.5 0 0 1 9.5 4h9A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H16" /></svg>
);
/** 세로로 최대화: a tall window with an up-down arrow. Highlighted while tall. */
export const TallIcon = (p: P) => (
  <svg {...base(p)}><rect x="6.5" y="2.5" width="11" height="19" rx="2" /><path d="M12 7.5v9M9.5 10l2.5-2.5 2.5 2.5M9.5 14l2.5 2.5 2.5-2.5" /></svg>
);
/** 빠른 설정: a half-filled circle (light/see-through). */
export const QuickIcon = (p: P) => (
  <svg {...base(p)}><circle cx="12" cy="12" r="8.5" /><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor" stroke="none" /></svg>
);
export const PlusIcon = (p: P) => (
  <svg {...base(p)}><path d="M12 5v14M5 12h14" /></svg>
);
export const FolderIcon = (p: P) => (
  <svg {...base(p)}><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /></svg>
);
export const CheckIcon = (p: P) => (
  <svg {...base(p)}><path d="M20 6 9 17l-5-5" /></svg>
);
export const StarIcon = (p: P) => (
  <svg {...base(p)}><path d="m12 3.5 2.7 5.4 5.9.9-4.3 4.2 1 5.9L12 17.1l-5.3 2.8 1-5.9-4.3-4.2 5.9-.9z" /></svg>
);
/** 0.24.0 바탕화면: 즐겨찾기 */
export const HeartIcon = (p: P) => (
  <svg {...base(p)}><path d="M12 20s-7.5-4.6-9-9.3C2 7.4 4.1 4.8 7 4.8c2 0 3.7 1.1 5 3 1.3-1.9 3-3 5-3 2.9 0 5 2.6 4 5.9-1.5 4.7-9 9.3-9 9.3z" /></svg>
);
export const ChevronIcon = (p: P) => (
  <svg {...base(p)}><path d="m9 6 6 6-6 6" /></svg>
);
export const UpIcon = (p: P) => (
  <svg {...base(p)}><path d="m18 15-6-6-6 6" /></svg>
);
export const DownIcon = (p: P) => (
  <svg {...base(p)}><path d="m6 9 6 6 6-6" /></svg>
);
export const TrashIcon = (p: P) => (
  <svg {...base(p)}><path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14" /></svg>
);
export const EditIcon = (p: P) => (
  <svg {...base(p)}><path d="M12 20h9" /><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" /></svg>
);
export const DropIcon = (p: P) => (
  <svg {...base(p)}><path d="M12 3v12" /><path d="m7 10 5 5 5-5" /><path d="M5 21h14" /></svg>
);

// ---- 0.17.0 갤러리 · 음악 ----
export const PlayIcon = (p: P) => (
  <svg {...base(p)}><path d="M7 4.5v15l12-7.5z" fill="currentColor" /></svg>
);
export const PauseIcon = (p: P) => (
  <svg {...base(p)}><path d="M8 5v14M16 5v14" strokeWidth={3.5} /></svg>
);
export const NextIcon = (p: P) => (
  <svg {...base(p)}><path d="M5 5v14l10-7z" fill="currentColor" /><path d="M19 5v14" /></svg>
);
export const PrevIcon = (p: P) => (
  <svg {...base(p)}><path d="M19 5v14L9 12z" fill="currentColor" /><path d="M5 5v14" /></svg>
);
export const ShuffleIcon = (p: P) => (
  <svg {...base(p)}><path d="M3 6h3.5c1.6 0 3 .8 3.9 2.1l3.2 5.8c.9 1.3 2.3 2.1 3.9 2.1H21M3 18h3.5c1.6 0 3-.8 3.9-2.1M13.6 8.1C14.5 6.8 15.9 6 17.5 6H21" /><path d="m18.5 3 3 3-3 3M18.5 13l3 3-3 3" /></svg>
);
export const RepeatIcon = (p: P) => (
  <svg {...base(p)}><path d="m17 2 4 4-4 4" /><path d="M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4" /><path d="M21 13v1a4 4 0 0 1-4 4H3" /></svg>
);
export const VolumeIcon = (p: P) => (
  <svg {...base(p)}><path d="M4 9v6h4l5 4V5L8 9z" /><path d="M16.5 8.5a5 5 0 0 1 0 7" /></svg>
);
export const MuteIcon = (p: P) => (
  <svg {...base(p)}><path d="M4 9v6h4l5 4V5L8 9z" /><path d="m17 9.5 5 5M22 9.5l-5 5" /></svg>
);
export const QueueIcon = (p: P) => (
  <svg {...base(p)}><path d="M4 6h16M4 12h10M4 18h7" /><path d="M17 12.5v7l5-3.5z" fill="currentColor" /></svg>
);
export const NoteIcon = (p: P) => (
  <svg {...base(p)}><path d="M9 18V5l11-2v13" /><circle cx="6.5" cy="18" r="2.5" /><circle cx="17.5" cy="16" r="2.5" /></svg>
);
export const TurnIcon = (p: P) => (
  <svg {...base(p)}><path d="M20 11a8 8 0 1 0-2.3 6" /><path d="M20 4v7h-7" /></svg>
);
/** 0.18.0 영상 */
export const FullIcon = (p: P) => (
  <svg {...base(p)}><path d="M8 3H4a1 1 0 0 0-1 1v4M16 3h4a1 1 0 0 1 1 1v4M8 21H4a1 1 0 0 1-1-1v-4M16 21h4a1 1 0 0 0 1-1v-4" /></svg>
);
export const SmallIcon = (p: P) => (
  <svg {...base(p)}><path d="M8 3v4a1 1 0 0 1-1 1H3M16 3v4a1 1 0 0 0 1 1h4M8 21v-4a1 1 0 0 0-1-1H3M16 21v-4a1 1 0 0 1 1-1h4" /></svg>
);
export const SubIcon = (p: P) => (
  <svg {...base(p)}><rect x="3" y="5" width="18" height="14" rx="2.5" /><path d="M7 14.5h5M15 14.5h2M7 11h2M12 11h5" /></svg>
);
export const SkipIcon = (p: P) => (
  <svg {...base(p)}><path d="M4 6l7 6-7 6zM12 6l7 6-7 6zM21 6v12" /></svg>
);
/** 아래쪽 막대를 숨기고 보이기 */
export const BarsIcon = (p: P) => (
  <svg {...base(p)}><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M3 15h18M9 8l3 3 3-3" /></svg>
);
export const FilmIcon = (p: P) => (
  <svg {...base(p)}><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M8 4v16M16 4v16M3 9h5M3 15h5M16 9h5M16 15h5" /></svg>
);
