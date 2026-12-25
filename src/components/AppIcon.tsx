import { useState } from "react";
import type { AppView } from "../lib/types";

// Placeholder colors for apps without an icon, picked by name hash so the
// same app always gets the same color.
const COLORS = [
  ["#7c6cff", "#4c6fff"],
  ["#f97316", "#ef4444"],
  ["#10b981", "#0ea5e9"],
  ["#ec4899", "#8b5cf6"],
  ["#eab308", "#f97316"],
  ["#06b6d4", "#3b82f6"],
  ["#84cc16", "#10b981"],
  ["#f43f5e", "#ec4899"],
];

function hash(s: string) {
  let h = 0;
  for (const c of s) h = (h * 31 + c.charCodeAt(0)) | 0;
  return Math.abs(h);
}

function initials(name: string) {
  const t = name.trim();
  if (!t) return "?";
  if (/^[가-힣]/.test(t)) return t[0];
  const words = t.split(/\s+/).filter((w) => /^[A-Za-z0-9]/.test(w));
  if (words.length >= 2) return (words[0][0] + words[1][0]).toUpperCase();
  return t.slice(0, 2).toUpperCase();
}

/** 아이콘 그림, 없으면 이름 첫 글자 타일. seed = 색을 정하는 이름 (바꾼 이름이 아니라 원래 이름). */
export function NameIcon({ src, name, seed }: { src?: string; name: string; seed?: string }) {
  const [broken, setBroken] = useState<string | null>(null);
  if (src && broken !== src) return <img className="app-icon-img" src={src} alt="" draggable={false} onError={() => setBroken(src)} />;
  const [a, b] = COLORS[hash(seed ?? name) % COLORS.length];
  return (
    <div className="app-icon-fallback" style={{ background: `linear-gradient(135deg, ${a}, ${b})` }}>
      {initials(name)}
    </div>
  );
}

export function AppIcon({ app, iconUrl }: { app: AppView; iconUrl: (p: string) => string }) {
  return <NameIcon src={app.icon ? iconUrl(app.icon) : undefined} name={app.name} seed={app.originalName} />;
}

/** 0.16.0: 목록 줄 앞의 작은 아이콘. */
export function RowIcon({ src, name }: { src?: string; name: string }) {
  return (
    <span className="row-icon" aria-hidden="true">
      <NameIcon src={src} name={name} />
    </span>
  );
}
