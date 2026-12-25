// Look controls shared by the settings panel and the quick panel (빠른 설정),
// so both always behave the same.
import type { Settings } from "../lib/types";

type Save = (patch: Partial<Settings>) => void;

export const transparencyText = (t: number) =>
  t ? `${t}% 비쳐요. 아이콘과 글자는 그대로예요.` : "꺼짐";

/** 0–80%. Shows the change live while dragging, saves when let go. */
export function TransparencySlider({
  settings,
  onPreview,
  save,
  wide,
}: {
  settings: Settings;
  onPreview: (s: Settings) => void;
  save: Save;
  wide?: boolean;
}) {
  const commit = (e: { target: EventTarget }) => save({ transparency: Number((e.target as HTMLInputElement).value) });
  return (
    <input
      type="range"
      className={wide ? "wide" : undefined}
      min={0}
      max={80}
      step={5}
      value={settings.transparency}
      aria-label="배경 투명도"
      onChange={(e) => onPreview({ ...settings, transparency: Number(e.target.value) })}
      onPointerUp={commit}
      onKeyUp={commit}
    />
  );
}

/** 없음 / 아크릴 / 미카. A blur over a solid background shows nothing, so
 *  picking one while transparency is 0 also turns transparency on (30%). */
export function BackdropSeg({ settings, save }: { settings: Settings; save: Save }) {
  return (
    <div className="seg">
      {(["none", "acrylic", "mica"] as const).map((b) => (
        <button
          key={b}
          className={settings.backdrop === b ? "on" : ""}
          onClick={() => save({ backdrop: b, transparency: b !== "none" && !settings.transparency ? 30 : settings.transparency })}
        >
          {b === "none" ? "없음" : b === "acrylic" ? "아크릴" : "미카"}
        </button>
      ))}
    </div>
  );
}

export function ThemeSeg({ settings, save }: { settings: Settings; save: Save }) {
  return (
    <div className="seg">
      {(["dark", "light"] as const).map((t) => (
        <button key={t} className={settings.theme === t ? "on" : ""} onClick={() => save({ theme: t })}>
          {t === "dark" ? "어둡게" : "밝게"}
        </button>
      ))}
    </div>
  );
}
