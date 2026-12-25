// 0.25.0 '바탕화면' 탭 안의 설정 (바탕화면 변경기 6.11.0+). 원래 설정 창의 '화면 설정'·'일반'·'프로필' 탭에 있는 것.
// 전환 효과·꾸미기·영상 구간은 아직 원래 창에서 → 위쪽 [원래 설정 창].
// 고친 것만 모아 두었다가 [저장]에서 보낸다 (lib/wallSettings.ts). 저장은 바탕화면 변경기가 원래 창과 같은 코드로 한다.
// 프로필과 예약은 하나씩 하는 일이라 누르는 대로 바로 저장된다.

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import { takeDrops } from "../lib/dropTarget";
import { useListKeys } from "../lib/listKeys";
import { useSideButtons } from "../lib/stops";
import type { WallProfile, WallRule, WallSetMonitor, WallSetOrder, WallSetState, WallShot } from "../lib/types";
import { clock, fitBox, photoName } from "../lib/wallpaper";
import { badSec, COUNTS, DAYS, daysText, edits, FOCUS, FOCUS_NAMES, focusOf, layouts, merged, minuteOf, minuteText, noDraft, ORDER, ORIENTATION, payload, problem, rebase, ruleText, setApp, setMon, setSame, splitSec, UNITS, type Draft } from "../lib/wallSettings";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { EditIcon, FolderIcon, PlusIcon, RefreshIcon, TrashIcon } from "./Icons";
import { Modal } from "./Modal";
import { PromptDialog } from "./PromptDialog";
import { Toggle } from "./SettingsPanel";

type Page = "screen" | "app" | "profile";
/** 켜 있는 동안 기억하는 것 — 다른 탭에 갔다 와도 고치던 것이 그대로 */
const kept = { page: "screen" as Page, mon: "", draft: noDraft, seed: 1, more: false };
/** 0.26.0: 고치고 저장하지 않은 것의 수 (모아를 종료하기 전에 알려 주려고) */
export const unsavedWall = () => edits(kept.draft);

function Seg({ value, items, onChange, disabled, label }: { value: string; items: [string, string][]; onChange: (v: string) => void; disabled?: boolean; label: string }) {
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

const Select = ({ value, items, onChange, disabled, label }: { value: string; items: [string, string][]; onChange: (v: string) => void; disabled?: boolean; label: string }) => (
  <select className="text-input compact ws-select" aria-label={label} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
    {items.map(([v, text]) => (
      <option key={v} value={v}>
        {text}
      </option>
    ))}
  </select>
);

/** 숫자 + 초·분·시간. 적는 동안의 글은 그대로 두고, 값은 그때그때 넘긴다 (틀린 값이면 저장을 막는다) */
function Interval({ value, onChange, disabled, label }: { value: number; onChange: (sec: number) => void; disabled?: boolean; label: string }) {
  const [text, setText] = useState(() => String(splitSec(value)[0]));
  const [unit, setUnit] = useState(() => splitSec(value)[1]);
  const mine = useRef(value);
  useEffect(() => {
    if (value === mine.current) return;
    mine.current = value;
    const [n, u] = splitSec(value);
    setText(String(n));
    setUnit(u);
  }, [value]);
  const put = (t: string, u: number) => {
    setText(t);
    setUnit(u);
    const sec = Math.round(Number(t) * u);
    mine.current = sec > 0 ? sec : -1; // 0 은 '따로 정하지 않음'이라서
    onChange(mine.current);
  };
  return (
    <span className={"ws-every" + (!disabled && badSec(value) ? " bad" : "")}>
      <input className="text-input compact" type="number" min={1} aria-label={label} value={text} disabled={disabled} onChange={(e) => put(e.target.value, unit)} />
      <Select label={label + " 단위"} value={String(unit)} items={UNITS.map(([u, t]) => [String(u), t])} disabled={disabled} onChange={(u) => put(text, Number(u))} />
    </span>
  );
}

function Line({ title, desc, off, children }: { title: string; desc?: ReactNode; off?: boolean; children: ReactNode }) {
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

function Check({ title, desc, checked, disabled, onChange, sub }: { title: string; desc?: string; checked: boolean; disabled?: boolean; onChange: (v: boolean) => void; sub?: boolean }) {
  return (
    <div className={"set-row" + (sub ? " ws-sub" : "") + (disabled ? " ws-off" : "")}>
      <div className="set-text">
        <div className="set-title">{title}</div>
        {desc && <div className="set-desc">{desc}</div>}
      </div>
      <div className="set-control">
        <Toggle label={title} checked={checked} disabled={disabled} onChange={onChange} />
      </div>
    </div>
  );
}

/** 이 설정이면 어떻게 보이는지. 그림은 바탕화면 변경기가 만들어 준다 */
function Preview({ api, m, seed, onOther }: { api: Api; m: WallSetMonitor; seed: number; onOther: () => void }) {
  const [shot, setShot] = useState<WallShot | null>(null);
  const [busy, setBusy] = useState(false);
  const asked = useRef(0);
  const { index: _i, name: _n, x: _x, y: _y, sound: _s, ownInterval: _o, ...look } = m;
  const want = JSON.stringify({ monitor: look, seed, size: 600 });
  useEffect(() => {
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
  }, [api, want]);
  const box = fitBox(m, 300, 300);
  return (
    <div className="ws-preview">
      <div className={"ws-shot" + (busy ? " busy" : "")} style={box}>
        {shot?.image ? <img src={"data:image/jpeg;base64," + shot.image} alt="이 설정으로 보이는 모습" draggable={false} /> : <span className="muted">{shot?.message ?? "미리보기를 만드는 중…"}</span>}
      </div>
      <div className="ws-shot-text muted" title={shot?.photo}>
        {shot?.image ? (shot.tiles > 1 ? `사진 ${shot.tiles}장이 이렇게 보여요` : photoName(shot.photo)) : " "}
      </div>
      <button className="btn small" disabled={!shot?.image} onClick={onOther}>
        <RefreshIcon width={14} height={14} /> 다른 사진으로 보기
      </button>
    </div>
  );
}

/** 예약 하나를 만들거나 고치는 창 */
function RuleDialog({ rule, fresh, profiles, onSave, onClose }: { rule: WallRule; fresh: boolean; profiles: string[]; onSave: (r: WallRule) => void; onClose: () => void }) {
  const [r, setR] = useState(rule);
  const [time, setTime] = useState(minuteText(rule.minute));
  const minute = minuteOf(time);
  const names = profiles.includes(r.profile) || !r.profile ? profiles : [r.profile, ...profiles];
  const why = !r.days ? "요일을 하나 이상 선택해 주세요." : minute === null ? "시각을 정해 주세요." : !r.profile ? "프로필을 선택해 주세요." : "";
  return (
    <Modal label={fresh ? "예약 추가" : "예약 고치기"} className="small ws-rule" onClose={onClose}>
      <h3>{fresh ? "예약 추가" : "예약 고치기"}</h3>
      <div className="ws-days" role="group" aria-label="요일">
        {DAYS.map((d) => (
          <button key={d.bit} aria-pressed={!!(r.days & d.bit)} className={r.days & d.bit ? "on" : ""} onClick={() => setR({ ...r, days: r.days ^ d.bit })}>
            {d.name}
          </button>
        ))}
      </div>
      <div className="btn-row">
        {(
          [
            ["매일", 127],
            ["평일", 31],
            ["주말", 96],
          ] as const
        ).map(([t, days]) => (
          <button key={t} className="btn small" onClick={() => setR({ ...r, days })}>
            {t}
          </button>
        ))}
      </div>
      <Line title="시각">
        <input className="text-input compact ws-time" type="time" aria-label="시각" value={time} onChange={(e) => setTime(e.target.value)} />
      </Line>
      <Line title="프로필">
        <Select label="프로필" value={r.profile} items={[...(r.profile ? [] : [["", "선택…"] as [string, string]]), ...names.map((n): [string, string] => [n, profiles.includes(n) ? n : `${n} (지금은 없어요)`])]} onChange={(profile) => setR({ ...r, profile })} />
      </Line>
      <div className="modal-actions">
        {why && <span className="muted ws-why">{why}</span>}
        <button className="btn ghost" onClick={onClose}>
          취소
        </button>
        <button className="btn primary" disabled={!!why} onClick={() => onSave({ ...r, minute: minute! })}>
          저장
        </button>
      </div>
    </Modal>
  );
}

interface Props {
  api: Api;
  onBack: () => void;
  onOpenWindow: () => void;
  onApplyProfile: (name: string) => Promise<void>;
  onToast: (msg: string, ms?: number) => void;
}

export function WallpaperSettings({ api, onBack, onOpenWindow, onApplyProfile, onToast }: Props) {
  const [st, setSt] = useState<WallSetState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft>(kept.draft);
  const [page, setPage] = useState<Page>(kept.page);
  const [mon, setMonitor] = useState(kept.mon);
  const [seed, setSeed] = useState(kept.seed);
  const [more, setMore] = useState(kept.more);
  const [busy, setBusy] = useState(false);
  const [probe, setProbe] = useState<{ ok: boolean; message: string } | "busy" | null>(null);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const [prompt, setPrompt] = useState<{ title: string; label?: string; initial?: string; confirmText?: string; go: (v: string) => void } | null>(null);
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const [edit, setEdit] = useState<{ rule: WallRule; at: number | null } | null>(null);
  const [sel, setSel] = useState<Set<string>>(new Set());
  /** 폴더·주소를 적는 동안에는 미리보기를 기다린다 ("D:\\"까지 적었을 때 드라이브 전체를 훑지 않게) */
  const [typing, setTyping] = useState(false);
  const seen = useRef({ folder: "", url: "" });
  useEffect(() => void Object.assign(kept, { draft, page, mon, seed, more }), [draft, page, mon, seed, more]);

  const asked = useRef(0);
  const take = useCallback((s: WallSetState) => {
    asked.current++; // 먼저 물어 둔 옛 답은 버린다
    setError(null);
    setSt(s);
    setDraft((d) => rebase(s.settings, d));
    setSel((v) => new Set([...v].filter((k) => (k[0] === "p" ? s.profiles.some((p) => "p:" + p.name === k) : Number(k.slice(2)) < s.plan.rules.length))));
  }, []);
  const load = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const s = await api.wallpaperOrder<WallSetState>("settings.get");
      if (mine === asked.current) take(s);
    } catch (e) {
      if (mine === asked.current) setError(errorText(e));
    }
  }, [api, take]);
  useEffect(() => {
    void load();
    let gone = false;
    let off: (() => void) | undefined;
    void api.onWallpaper((what) => what === "settings" && void load()).then((u) => (gone ? u() : (off = u)));
    return () => {
      gone = true;
      off?.();
    };
  }, [api, load]);

  const s = st && merged(st.settings, draft);
  const m = s?.monitors.find((x) => x.id === mon) ?? s?.monitors[0];
  const put = (patch: Partial<WallSetMonitor>) => st && m && setDraft((d) => setMon(st.settings, d, m.id, patch));
  const putApp = (patch: Parameters<typeof setApp>[2]) => st && setDraft((d) => setApp(st.settings, d, patch));

  // 폴더를 끌어다 놓으면 이 모니터의 사진 폴더로
  const drop = useRef<(p: string) => void>(() => {});
  drop.current = (p) => {
    put({ source: "Folder", folder: p });
    setPage("screen");
  };
  useEffect(() => takeDrops({ title: "여기에 놓으면 이 폴더의 사진을 써요", hint: "저장을 눌러야 바뀌어요", onDrop: (paths) => paths[0] && drop.current(paths[0]) }), []);
  useEffect(() => setProbe(null), [m?.id, m?.url, m?.source]);

  const layer = !!(ask || prompt || menu || edit);
  useSideButtons((d) => (d === -1 && !layer ? onBack() : false));

  /** 주문 하나 → 새 상태. 안 되면 이유를 알리고 다시 읽는다 (그사이 바뀌었을 수 있다) */
  const order = async (cmd: WallSetOrder, args: Record<string, unknown>, done?: string) => {
    if (busy) return null;
    setBusy(true);
    try {
      const next = await api.wallpaperOrder<WallSetState>(cmd, { ...args, confirmed: true });
      take(next);
      if (done || next.note) onToast([done, next.note].filter(Boolean).join(" · "), next.note ? 7000 : undefined);
      return next;
    } catch (e) {
      onToast(errorText(e), 6000);
      void load();
      return null;
    } finally {
      setBusy(false);
    }
  };

  const n = edits(draft);
  const why = s ? problem(s) : "";
  const save = async (now = false) => {
    if (!st || why) return null;
    const next = await order("settings.save", { rev: st.rev, ...payload(draft), now }, now ? "저장했어요. 바로 바꿀게요" : "설정을 저장했어요");
    if (next) setDraft(noDraft);
    return next;
  };

  // ---------- 프로필 ----------
  const names = st?.profiles.map((p) => p.name) ?? [];
  const pickedProfiles = names.filter((x) => sel.has("p:" + x));
  const pickedRules = st?.plan.rules.map((_, i) => i).filter((i) => sel.has("r:" + i)) ?? [];
  /** 저장하지 않은 것이 있으면 먼저 저장 (프로필은 저장된 설정을 담는다 — 원래 창과 같다) */
  const saveFirst = async () => n === 0 || !!(await save());
  const keepProfile = (name: string, over: boolean) => void saveFirst().then((ok) => void (ok && order("profile.save", { name, over }, over ? `'${name}' 프로필을 지금 설정으로 덮어썼어요` : `'${name}' 프로필로 저장했어요`)));
  const also = n ? ["저장하지 않은 고친 것도 먼저 저장해요."] : [];
  const askOver = (name: string, there = false) =>
    setAsk({ title: "프로필 덮어쓰기", lines: [there ? `'${name}' 프로필이 이미 있어요. 지금 설정으로 덮어쓸까요?` : `'${name}' 프로필을 지금 설정으로 덮어쓸까요?`, ...also], confirmText: "덮어쓰기", onConfirm: () => keepProfile(name, true) });
  const newProfile = () =>
    setPrompt({
      title: "지금 설정을 새 프로필로",
      label: ["예: 작업용, 게임용, 밤.", ...also].join(" "),
      confirmText: "저장",
      go: (v) => {
        const name = v.trim();
        if (!name) return;
        if (names.some((x) => x.toLowerCase() === name.toLowerCase())) askOver(name, true);
        else keepProfile(name, false);
      },
    });
  const rename = (name: string) =>
    setPrompt({ title: "프로필 이름 바꾸기", initial: name, go: (v) => v.trim() && v.trim() !== name && void order("profile.rename", { name, to: v.trim() }, `'${name}' → '${v.trim()}'`) });
  const applyProfile = (name: string) => {
    const go = () => {
      setDraft(noDraft);
      void onApplyProfile(name).then(load);
    };
    if (!n) return go();
    setAsk({ title: "프로필로 바꾸기", lines: ["저장하지 않은 고친 것이 있어요.", `버리고 '${name}' 프로필로 바꿀까요?`], confirmText: "버리고 바꾸기", onConfirm: go });
  };
  const askDelete = (list: string[]) => {
    if (!list.length || !st) return;
    const used = st.profiles.filter((p) => list.includes(p.name)).reduce((a, p) => a + p.plans, 0);
    setAsk({
      title: "프로필 지우기",
      lines: [
        list.length > 1 ? `프로필 ${list.length}개를 지울까요?` : `'${list[0]}' 프로필을 지울까요?`,
        "바로 없애지 않고 프로필 폴더의 '지운 것' 폴더로 옮겨 둬요. 지금 바탕화면은 그대로예요.",
        ...(used ? [`이 프로필을 쓰는 예약이 ${used}개 있어요. 그 예약은 건너뛰게 돼요.`] : []),
      ],
      confirmText: "지우기",
      onConfirm: async () => {
        for (const name of list) if (!(await api.wallpaperOrder<WallSetState>("profile.delete", { name, confirmed: true }).then(take).then(() => true, (e) => (onToast(errorText(e), 6000), false)))) return void load();
        onToast(list.length > 1 ? `프로필 ${list.length}개를 지웠어요` : `'${list[0]}' 프로필을 지웠어요`);
      },
    });
  };
  const profileMenu = (p: WallProfile): MenuItem[] => {
    const many = pickedProfiles.length > 1 && pickedProfiles.includes(p.name) ? pickedProfiles : null;
    return [
      ...(many
        ? []
        : [
            { label: "이 프로필로 바꾸기", onClick: () => applyProfile(p.name) },
            { label: "지금 설정으로 덮어쓰기…", onClick: () => askOver(p.name) },
            { label: "이름 바꾸기…", onClick: () => rename(p.name) },
          ]),
      { label: many ? `${many.length}개 지우기…` : "지우기…", danger: true, deleteKey: true, separatorBefore: true, onClick: () => askDelete(many ?? [p.name]) },
    ];
  };

  // ---------- 예약 ----------
  const plan = (rules: WallRule[], done?: string, on = st?.plan.on ?? true) => st && void order("plan.save", { rev: st.plan.rev, on, rules }, done);
  const dropRules = (at: number[]) => {
    if (!at.length || !st) return;
    setAsk({
      title: "예약 지우기",
      lines: [at.length > 1 ? `예약 ${at.length}개를 지울까요?` : `'${ruleText(st.plan.rules[at[0]])}' 예약을 지울까요?`],
      confirmText: "지우기",
      onConfirm: () => plan(st.plan.rules.filter((_, i) => !at.includes(i)), "예약을 지웠어요"),
    });
  };
  const ruleMenu = (r: WallRule, i: number): MenuItem[] => {
    const many = pickedRules.length > 1 && pickedRules.includes(i) ? pickedRules : [i];
    const all = st!.plan.rules;
    return [
      ...(many.length > 1 ? [] : [{ label: "고치기…", onClick: () => setEdit({ rule: r, at: i }) }]),
      { label: r.on ? "잠시 끄기" : "켜기", onClick: () => plan(all.map((x, k) => (many.includes(k) ? { ...x, on: !r.on } : x))) },
      { label: many.length > 1 ? `${many.length}개 지우기…` : "지우기…", danger: true, deleteKey: true, separatorBefore: true, onClick: () => dropRules(many) },
    ];
  };

  const picks = useDragPick({ isOn: (k) => sel.has(k), set: (keys, on) => setSel((v) => setMany(v, keys, on)) });
  useListKeys(
    layer || page !== "profile",
    () => (sel.size ? (setSel(new Set()), true) : false),
    (one) => {
      if (pickedProfiles.length) askDelete(pickedProfiles);
      else if (pickedRules.length) dropRules(pickedRules);
      else if (one?.startsWith("p:")) askDelete([one.slice(2)]);
      else if (one?.startsWith("r:")) dropRules([Number(one.slice(2))]);
      else return false;
      return true;
    },
  );

  const head = (
    <div className="ws-head">
      <button className="btn small ghost" onClick={onBack}>
        ← 바탕화면
      </button>
      <b>바탕화면 설정</b>
      <span className="muted ws-head-note">전환 효과·꾸미기·영상 구간은 원래 창에서</span>
      <button className="btn small" onClick={onOpenWindow}>
        원래 설정 창
      </button>
    </div>
  );
  if (!st || !s || !m)
    return (
      <div className="ws">
        {head}
        <div className="empty">
          {error ?? (st ? "연결된 모니터를 찾지 못했어요." : "설정을 읽는 중…")}
          {error && (
            <div className="btn-row wl-off">
              <button className="btn" onClick={() => void load()}>
                다시 읽기
              </button>
            </div>
          )}
        </div>
      </div>
    );

  if (!typing) seen.current = { folder: m.folder, url: m.url };
  const pathBox = {
    spellCheck: false,
    onFocus: () => setTyping(true),
    onBlur: () => setTyping(false),
    onKeyDown: (e: React.KeyboardEvent<HTMLInputElement>) => e.key === "Enter" && e.currentTarget.blur(),
  };
  const url = m.source === "Url";
  const single = m.layout === "Single";
  const focus = focusOf(m.focus);
  const tiles = !single;
  const noCut = m.fit === "Fit" && !tiles; // 잘리는 부분이 없다
  const noGap = m.fit === "Crop" && !tiles; // 남는 자리가 없다
  const shared = s.sameForAll && s.monitors.length > 1;
  const now = new Date();

  const screen = (
    <>
      {s.monitors.length > 1 && (
        <div className="ws-mons">
          <div className="seg" role="radiogroup" aria-label="모니터">
            {s.monitors.map((x) => (
              <button key={x.id} role="radio" aria-checked={x.id === m.id} className={x.id === m.id ? "on" : ""} onClick={() => setMonitor(x.id)}>
                {x.index}번 <span className="ws-px">{x.width}×{x.height}</span>
              </button>
            ))}
          </div>
          <label className="ws-same">
            <Toggle label="모든 모니터에 같은 설정" checked={s.sameForAll} onChange={(on) => setDraft((d) => setSame(st.settings, d, on, m.id))} />
            모든 모니터에 같은 설정
          </label>
        </div>
      )}
      {shared && <p className="muted ws-note">지금은 모든 모니터가 같은 설정을 써요. 저장하면 전환 효과와 꾸미기도 {s.monitors.find((x) => x.id === draft.base)?.index ?? m.index}번 모니터의 것으로 맞춰져요.</p>}

      <div className="ws-cols">
        <Preview api={api} m={{ ...m, ...seen.current }} seed={seed} onOther={() => setSeed((v) => v + 1)} />
        <div className="ws-form">
          <Line title="사진">
            <Seg
              label="사진 출처"
              value={m.source}
              items={[
                ["Folder", "내 폴더"],
                ["Url", "인터넷 주소"],
              ]}
              onChange={(source) => put({ source })}
            />
          </Line>
          {url ? (
            <Line title="주소" desc={probe && probe !== "busy" ? <span className={probe.ok ? "ws-ok" : "ws-bad"}>{probe.message}</span> : "NAS 웹 주소처럼 사진이 있는 주소 (http:// 나 https://)"}>
              <input className="text-input compact ws-path" aria-label="사진 주소" {...pathBox} value={m.url} onChange={(e) => put({ url: e.target.value })} />
              <button
                className="btn small"
                disabled={!m.url.trim() || probe === "busy"}
                onClick={async () => {
                  setProbe("busy");
                  const r = await api.wallpaperOrder<{ ok: boolean; message: string }>("settings.probe", { url: m.url }).catch((e) => ({ ok: false, message: errorText(e) }));
                  setProbe(r);
                  if (r.ok) setSeed((v) => v + 1); // 받아 온 사진으로 미리보기
                }}
              >
                {probe === "busy" ? "확인 중…" : "주소 확인"}
              </button>
            </Line>
          ) : (
            <Line title="폴더">
              <input className="text-input compact ws-path" aria-label="사진 폴더" {...pathBox} value={m.folder} title={m.folder} onChange={(e) => put({ folder: e.target.value })} />
              <button
                className="btn small"
                onClick={async () => {
                  const p = await api.pickFolder("바탕화면으로 쓸 사진 폴더 고르기");
                  if (p) put({ folder: p });
                }}
              >
                고르기…
              </button>
              <button className="icon-btn" title="폴더 열기" disabled={!m.folder.trim()} onClick={() => void api.revealPath(m.folder).catch((e) => onToast(errorText(e)))}>
                <FolderIcon width={16} height={16} />
              </button>
            </Line>
          )}
          <Line title="사진 방향" off={!single} desc={single ? undefined : "여러 장으로 볼 때는 방향을 알아서 골라요."}>
            <Select label="사진 방향" value={m.orientation} items={ORIENTATION} disabled={!single} onChange={(orientation) => put({ orientation })} />
          </Line>
          <Line title="순서">
            <Seg label="순서" value={m.order} items={ORDER} onChange={(order) => put({ order })} />
          </Line>
          <Line title="여러 장">
            <Select label="여러 장" value={m.layout} items={layouts(m)} onChange={(layout) => put({ layout })} />
          </Line>
          <Line title="표시 방식">
            <Seg
              label="표시 방식"
              value={m.fit}
              items={[
                ["Crop", "꽉 채우기"],
                ["Fit", "사진 전체 보이기"],
              ]}
              onChange={(fit) => put({ fit })}
            />
          </Line>
          <Line title="GIF·영상" desc={st.video ? undefined : "이 PC에서는 영상을 쓸 수 없어요. GIF는 움직여요."}>
            <label className="ws-same">
              <Toggle label="움직이는 GIF·영상 재생" checked={m.animate} onChange={(animate) => put({ animate })} /> 움직이게
            </label>
            <label className={"ws-same" + (m.animate && st.video ? "" : " ws-off")}>
              <Toggle label="영상 소리 켜기" checked={m.sound} disabled={!m.animate || !st.video} onChange={(sound) => put({ sound })} /> 영상 소리
            </label>
          </Line>

          <button className="link-btn ws-more" aria-expanded={more} onClick={() => setMore(!more)}>
            {more ? "간단히" : "자세히 (장수·사이 간격·보여줄 부분·여백 배경)"}
          </button>
          {more && (
            <>
              <Line title="장수·간격" off={!tiles} desc={tiles ? undefined : "여러 장으로 볼 때 써요."}>
                <Select label="장수" value={String(m.tileCount)} items={COUNTS} disabled={!tiles} onChange={(v) => put({ tileCount: Number(v) })} />
                <span className="muted">사이</span>
                <input className="text-input compact ws-num" type="number" min={0} max={200} aria-label="사이 간격" disabled={!tiles} value={m.tileGap} onChange={(e) => put({ tileGap: Math.max(0, Math.min(200, Math.round(Number(e.target.value) || 0))) })} />
                <span className="muted">px</span>
              </Line>
              <Line
                title="보여줄 부분"
                off={noCut}
                desc={noCut ? "사진 전체 보이기에서는 잘리는 부분이 없어요." : (typeof focus === "string" ? `직접 정한 위치: ${focus}. 칸을 누르면 그 위치로 바뀌어요. ` : "사진이 화면보다 길쭉해서 잘릴 때 남길 부분이에요. ") + (tiles ? "여러 장이면 사진마다 같은 위치가 적용돼요." : "")}
              >
                <div className="ws-focus" role="radiogroup" aria-label="보여줄 부분">
                  {FOCUS.map((f, i) => (
                    <button key={f} role="radio" aria-checked={focus === i} title={FOCUS_NAMES[i]} aria-label={FOCUS_NAMES[i]} className={focus === i ? "on" : ""} disabled={noCut} onClick={() => put({ focus: f })} />
                  ))}
                </div>
              </Line>
              <Line title="여백 배경" off={noGap} desc={noGap ? "사진 전체 보이기나 여러 장일 때 써요." : tiles ? "여러 장이면 사진 사이의 색이에요 (흐린 사진을 고르면 검정)." : undefined}>
                <Seg
                  label="여백 배경"
                  disabled={noGap}
                  value={m.background === "Blur" ? "Blur" : "color"}
                  items={[
                    ["Blur", "흐린 사진"],
                    ["color", "단색"],
                  ]}
                  onChange={(v) => put({ background: v === "Blur" ? "Blur" : "#000000" })}
                />
                {m.background !== "Blur" && <input type="color" aria-label="여백 색" disabled={noGap} value={m.background.toLowerCase()} onChange={(e) => put({ background: e.target.value.toUpperCase() })} />}
              </Line>
            </>
          )}

          <Line title="바꾸는 간격" desc={shared || s.monitors.length < 2 ? "가장 짧은 간격은 30초예요." : "모든 모니터가 같이 쓰는 간격이에요. 가장 짧은 간격은 30초예요."}>
            <Interval label="바꾸는 간격" value={s.interval} onChange={(interval) => putApp({ interval })} />
            <span className="muted">마다</span>
            <label className="ws-same" title="1분 → 매분 0초, 30분 → 00분·30분에 바뀌어요">
              <Toggle label="정각에 맞추기" checked={s.align} onChange={(align) => putApp({ align })} /> 정각에 맞추기
            </label>
          </Line>
          {!shared && s.monitors.length > 1 && (
            <Line title="">
              <label className="ws-same">
                <Toggle label={`${m.index}번 모니터만 따로`} checked={m.ownInterval !== 0} onChange={(on) => put({ ownInterval: on ? s.interval : 0 })} /> {m.index}번 모니터만 따로
              </label>
              {m.ownInterval !== 0 && (
                <>
                  <Interval key={m.id} label={`${m.index}번 모니터의 간격`} value={m.ownInterval} onChange={(ownInterval) => put({ ownInterval })} />
                  <span className="muted">마다</span>
                </>
              )}
            </Line>
          )}
        </div>
      </div>
    </>
  );

  const open = (what: string) => void api.wallpaperOrder("file.open", { what }).catch((e) => onToast(errorText(e)));
  const app = (
    <div className="ws-app">
      <section>
        <h4>사진</h4>
        <Check title="방주 사진 정보 쓰기" desc="방주에서 고른 사진 정보가 있는 폴더면, 연사는 가장 선명한 것만 나오고 몇 년 전 오늘 찍은 사진은 더 자주 나와요." checked={s.bangju} onChange={(bangju) => putApp({ bangju })} />
        <div className="set-row">
          <div className="set-text">
            <div className="set-title">즐겨찾기 {st.favorites.toLocaleString()}장 · 다시 안 보기 {st.hidden.toLocaleString()}장</div>
            <div className="set-desc">바탕화면 탭에서 ♥나 [다시 안 보기]를 누르면 여기에 쌓여요.</div>
          </div>
          <div className="set-control btn-row">
            <button className="btn small" onClick={() => open("favorites")}>즐겨찾기 목록</button>
            <button className="btn small" onClick={() => open("hidden")}>다시 안 보기 목록</button>
            <button
              className="btn small"
              disabled={!st.hidden || busy}
              onClick={() => setAsk({ title: "다시 안 보기 비우기", lines: [`다시 안 보기로 한 사진 ${st.hidden.toLocaleString()}장을 다시 나오게 할까요?`], confirmText: "비우기", onConfirm: () => void order("hidden.clear", {}, "다시 안 보기 목록을 비웠어요") })}
            >
              비우기…
            </button>
          </div>
        </div>
      </section>
      <section>
        <h4>켤 때</h4>
        <Check title="윈도우에 로그인할 때 자동 실행" checked={s.autoStart} onChange={(autoStart) => putApp({ autoStart })} />
        <Check title="끄기 전 화면 이어서 보기" desc="끄면 켤 때마다 새 사진으로 시작해요." checked={s.resume} onChange={(resume) => putApp({ resume })} />
        <Check sub title="이어서 본 화면은 1분 동안 그대로 두기" desc="켜자마자 바로 바뀌지 않게 해요." checked={s.resumeHold} disabled={!s.resume} onChange={(resumeHold) => putApp({ resumeHold })} />
      </section>
      <section>
        <h4>그래픽카드·게임</h4>
        <Check title="움직이는 바탕화면과 전환 효과를 그래픽카드로 그리기" desc="CPU를 덜 써요. 그래픽카드 메모리가 부족하면 자동으로 CPU를 써요." checked={s.gpu} onChange={(gpu) => putApp({ gpu })} />
        <Check sub title="영상 재생도 그래픽카드로" desc="영상 전용 부품을 써서 AI 작업과 겹치지 않아요." checked={s.gpuVideo} disabled={!s.gpu} onChange={(gpuVideo) => putApp({ gpuVideo })} />
        <Check title="게임 중에는 게임 화면이 있는 모니터만 멈추기" desc="끄면 모든 모니터가 멈춰요. 모아에서 켠 게임은 모아 설정의 '게임하는 동안 바탕화면 쉬기'를 따라요." checked={s.gameOne} onChange={(gameOne) => putApp({ gameOne })} />
      </section>
      <section>
        <h4>파일</h4>
        <div className="btn-row">
          <button className="btn small" onClick={() => open("log")}>기록 열기</button>
          <button className="btn small" onClick={() => open("dir")}>설정 폴더 열기</button>
        </div>
      </section>
    </div>
  );

  const profile = (
    <div className="ws-app" {...picks}>
      <section>
        <div className="ws-title">
          <h4>프로필</h4>
          <button className="btn small" disabled={busy} onClick={newProfile}>
            <PlusIcon width={14} height={14} /> 지금 설정을 새 프로필로
          </button>
          <button className="btn small" onClick={() => open("profiles")}>프로필 폴더</button>
        </div>
        <p className="muted ws-note">지금 설정 전체를 이름 붙여 저장해 두고 한 번에 바꿔요. 즐겨찾기와 예약은 들어가지 않아요. 여기서 하는 일은 바로 저장돼요.</p>
        {st.profiles.length === 0 && <p className="muted">아직 저장한 프로필이 없어요.</p>}
        {st.profiles.map((p) => (
          <div
            key={p.name}
            className={"ws-row" + (sel.has("p:" + p.name) ? " on" : "")}
            data-pick={"p:" + p.name}
            tabIndex={0}
            onContextMenu={(e) => {
              e.preventDefault();
              setMenu({ x: e.clientX, y: e.clientY, title: p.name, items: profileMenu(p) });
            }}
          >
            <span className="ws-row-name">
              {p.name}
              {p.current && <span className="wl-tag">지금</span>}
            </span>
            <span className="muted ws-row-about">
              {p.interval}
              {p.plans > 0 && ` · 예약 ${p.plans}개`}
              {p.saved && ` · ${p.saved} 저장`}
            </span>
            <button className="btn small" disabled={busy} onClick={() => applyProfile(p.name)}>
              이걸로 바꾸기
            </button>
            <button className="btn small" disabled={busy} onClick={() => askOver(p.name)}>
              덮어쓰기
            </button>
            <button className="icon-btn" title="이름 바꾸기" onClick={() => rename(p.name)}>
              <EditIcon width={16} height={16} />
            </button>
            <button className="icon-btn danger" title="지우기 · Delete 키" onClick={() => askDelete([p.name])}>
              <TrashIcon width={16} height={16} />
            </button>
          </div>
        ))}
      </section>
      <section>
        <div className="ws-title">
          <h4>예약</h4>
          <label className="ws-same">
            <Toggle label="예약 쓰기" checked={st.plan.on} disabled={st.plan.failed || !st.plan.rules.length || busy} onChange={(on) => plan(st.plan.rules, on ? "예약을 켰어요" : "예약을 껐어요", on)} />
            {st.plan.on ? "켜져 있어요" : "꺼 두었어요"}
          </label>
          <button className="btn small" disabled={!names.length || st.plan.failed || busy} title={names.length ? undefined : "먼저 프로필을 하나 저장해 주세요"} onClick={() => setEdit({ rule: { days: 127, minute: 22 * 60, profile: "", on: true }, at: null })}>
            <PlusIcon width={14} height={14} /> 예약 추가
          </button>
        </div>
        <p className="muted ws-note">
          {st.plan.failed
            ? "예약 파일을 읽지 못했어요. 지금은 고칠 수 없으니 잠시 뒤에 다시 열어 주세요."
            : st.plan.next
              ? `다음 예약: ${clock(st.plan.next, now)}에 '${st.plan.nextProfile}' 프로필로`
              : "요일과 시각을 정해 두면 그때 프로필이 바뀌어요."}
        </p>
        {st.plan.rules.map((r, i) => (
          <div
            key={i}
            className={"ws-row" + (sel.has("r:" + i) ? " on" : "") + (r.on ? "" : " ws-off")}
            data-pick={"r:" + i}
            tabIndex={0}
            onDoubleClick={(e) => !(e.target as HTMLElement).closest("button") && setEdit({ rule: r, at: i })}
            onContextMenu={(e) => {
              e.preventDefault();
              setMenu({ x: e.clientX, y: e.clientY, title: ruleText(r), items: ruleMenu(r, i) });
            }}
          >
            <span className="ws-row-name">
              {daysText(r.days)} {minuteText(r.minute)}
            </span>
            <span className={"ws-row-about" + (names.includes(r.profile) ? "" : " ws-bad")}>
              {r.profile}
              {!names.includes(r.profile) && " (이 프로필이 없어서 건너뛰어요)"}
            </span>
            <Toggle label="이 예약 쓰기" checked={r.on} disabled={busy} onChange={(on) => plan(st.plan.rules.map((x, k) => (k === i ? { ...x, on } : x)))} />
            <button className="icon-btn" title="고치기" disabled={busy} onClick={() => setEdit({ rule: r, at: i })}>
              <EditIcon width={16} height={16} />
            </button>
            <button className="icon-btn danger" title="지우기 · Delete 키" disabled={busy} onClick={() => dropRules([i])}>
              <TrashIcon width={16} height={16} />
            </button>
          </div>
        ))}
      </section>
    </div>
  );

  return (
    <div className="ws">
      {head}
      {st.open && <div className="wl-hold ws-warn">원래 설정 창이 열려 있어요. 그 창을 닫아야 여기서 저장할 수 있어요.</div>}
      <div className="seg ws-pages" role="tablist">
        {(
          [
            ["screen", "화면"],
            ["app", "일반"],
            ["profile", "프로필과 예약"],
          ] as [Page, string][]
        ).map(([p, text]) => (
          <button key={p} role="tab" aria-selected={p === page} className={p === page ? "on" : ""} onClick={() => setPage(p)}>
            {text}
          </button>
        ))}
      </div>
      {page === "screen" ? screen : page === "app" ? app : profile}

      {n > 0 && (
        <div className="ws-save" role="status">
          <span className={why ? "ws-bad" : ""}>{why || `고친 것 ${n}가지`}</span>
          <button className="btn small ghost" disabled={busy} onClick={() => setDraft(noDraft)}>
            되돌리기
          </button>
          <button className="btn small" disabled={busy || !!why || st.open} onClick={() => void save(true)}>
            저장하고 바로 바꾸기
          </button>
          <button className="btn small primary" disabled={busy || !!why || st.open} onClick={() => void save()}>
            {busy ? "저장하는 중…" : "저장"}
          </button>
        </div>
      )}

      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
      {edit && (
        <RuleDialog
          rule={edit.rule}
          fresh={edit.at === null}
          profiles={names}
          onClose={() => setEdit(null)}
          onSave={(r) => {
            const rules = edit.at === null ? [...st.plan.rules, r] : st.plan.rules.map((x, i) => (i === edit.at ? r : x));
            setEdit(null);
            plan(rules, edit.at === null ? "예약을 추가했어요" : "예약을 고쳤어요");
          }}
        />
      )}
      {prompt && (
        <PromptDialog
          {...prompt}
          onCancel={() => setPrompt(null)}
          onConfirm={(v) => {
            setPrompt(null);
            prompt.go(v);
          }}
        />
      )}
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </div>
  );
}
