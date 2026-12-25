// 바탕화면 설정의 두 화면('화면'·'전환 효과')이 같이 쓰는 조각 (0.27.0에서 WallpaperSettings.tsx 에서 나눔).

import { useEffect, useRef, useState, type ReactNode } from "react";
import { errorText, type Api } from "../lib/api";
import type { WallSetMonitor, WallShot } from "../lib/types";
import { fitBox, photoName } from "../lib/wallpaper";
import { RefreshIcon } from "./Icons";

export function Seg({ value, items, onChange, disabled, label }: { value: string; items: [string, string][]; onChange: (v: string) => void; disabled?: boolean; label: string }) {
  return (
    <div className={"seg" + (disabled ? " off" : "")} role="radiogroup" aria-label={label}>
      {items.map(([v, text]) => (
        <button key={v} role="radio" aria-checked={v === value} className={v === value ? "on" : ""} disabled={disabled} onClick={() => onChange(v)}>
          {text}
        </button>
      ))}
    </div>
  );
}

export const Select = ({ value, items, onChange, disabled, label }: { value: string; items: [string, string][]; onChange: (v: string) => void; disabled?: boolean; label: string }) => (
  <select className="text-input compact ws-select" aria-label={label} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
    {items.map(([v, text]) => (
      <option key={v} value={v}>
        {text}
      </option>
    ))}
  </select>
);

export function Line({ title, desc, off, children }: { title: string; desc?: ReactNode; off?: boolean; children: ReactNode }) {
  return (
    <div className={"ws-line" + (off ? " off" : "")}>
      <div className="ws-name">{title}</div>
      <div className="ws-field">
        <div className="ws-control">{children}</div>
        {desc && <div className="set-desc">{desc}</div>}
      </div>
    </div>
  );
}

/** 이 설정이면 어떻게 보이는지 한 장. 그림은 바탕화면 변경기가 만들어 준다. on=false 면 묻지 않는다 */
export function useShot(api: Api, m: WallSetMonitor, seed: number, on = true) {
  const [shot, setShot] = useState<WallShot | null>(null);
  const [busy, setBusy] = useState(false);
  const asked = useRef(0);
  // 그림과 상관없는 값은 뺀다 (바꿔도 다시 만들지 않게)
  const { index: _i, name: _n, x: _x, y: _y, sound: _s, ownInterval: _o, fx: _f, fxDir: _d, fxMs: _ms, fxList: _l, fxOrder: _or, tileFx: _t, ...look } = m;
  const want = JSON.stringify({ monitor: look, seed, size: 600 });
  useEffect(() => {
    if (!on) return;
    const mine = ++asked.current;
    const t = window.setTimeout(async () => {
      setBusy(true);
      try {
        const s = await api.wallpaperOrder<WallShot>("settings.preview", JSON.parse(want));
        if (mine === asked.current) setShot(s);
      } catch (e) {
        if (mine === asked.current) setShot({ photo: "", tiles: 1, message: errorText(e) });
      }
      if (mine === asked.current) setBusy(false);
    }, 250);
    return () => window.clearTimeout(t);
  }, [api, want, on]);
  return { shot, busy };
}

export function ShotBox({ m, shot, busy, children }: { m: WallSetMonitor; shot: WallShot | null; busy: boolean; children?: ReactNode }) {
  return (
    <div className={"ws-shot" + (busy ? " busy" : "")} style={fitBox(m, 300, 300)}>
      {shot?.image ? <img src={"data:image/jpeg;base64," + shot.image} alt="이 설정으로 보이는 모습" draggable={false} /> : <span className="muted">{shot?.message ?? "미리보기를 만드는 중…"}</span>}
      {children}
    </div>
  );
}

export function Preview({ api, m, seed, onOther }: { api: Api; m: WallSetMonitor; seed: number; onOther: () => void }) {
  const { shot, busy } = useShot(api, m, seed);
  return (
    <div className="ws-preview">
      <ShotBox m={m} shot={shot} busy={busy} />
      <div className="ws-shot-text muted" title={shot?.photo}>
        {shot?.image ? (shot.tiles > 1 ? `사진 ${shot.tiles}장이 이렇게 보여요` : photoName(shot.photo)) : " "}
      </div>
      <button className="btn small" disabled={!shot?.image} onClick={onOther}>
        <RefreshIcon width={14} height={14} /> 다른 사진으로 보기
      </button>
    </div>
  );
}
