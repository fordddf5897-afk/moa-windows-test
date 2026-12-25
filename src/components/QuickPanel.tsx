// 빠른 설정: drops down from the top bar like a phone's notification shade.
// Only the look settings people change often; everything else stays in 설정.
import { useEffect, useRef } from "react";
import type { Settings } from "../lib/types";
import { BackdropSeg, ThemeSeg, TransparencySlider } from "./LookControls";

type Props = {
  settings: Settings;
  onPreview: (s: Settings) => void;
  save: (patch: Partial<Settings>) => void;
  onClose: () => void;
};

export function QuickPanel({ settings, onPreview, save, onClose }: Props) {
  const ref = useRef<HTMLDivElement>(null);

  // Click anywhere else closes it (the button that opened it toggles it itself).
  useEffect(() => {
    const down = (e: PointerEvent) => {
      const t = e.target as HTMLElement;
      if (!ref.current?.contains(t) && !t.closest("[data-quick-toggle]")) onClose();
    };
    window.addEventListener("pointerdown", down, true);
    return () => window.removeEventListener("pointerdown", down, true);
  }, [onClose]);

  return (
    <div className="quick" ref={ref} role="dialog" aria-label="빠른 설정">
      <div className="quick-row">
        <span className="quick-label">배경 투명도</span>
        <TransparencySlider settings={settings} onPreview={onPreview} save={save} wide />
        <span className="quick-value">{settings.transparency ? `${settings.transparency}%` : "꺼짐"}</span>
      </div>
      <div className="quick-row">
        <span className="quick-label">흐림 효과</span>
        <BackdropSeg settings={settings} save={save} />
      </div>
      <div className="quick-row">
        <span className="quick-label">테마</span>
        <ThemeSeg settings={settings} save={save} />
      </div>
      <button className="quick-handle" title="접기 (Esc)" aria-label="접기" onClick={onClose}>
        <span />
      </button>
    </div>
  );
}
