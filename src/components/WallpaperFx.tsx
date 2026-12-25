// 0.27.0 바탕화면 설정의 '전환 효과' (원래 설정 창 '꾸미기' 탭의 전환 효과와 같은 것, 바탕화면 변경기 6.12.0+).
// 효과·방향의 이름은 바탕화면 변경기가 준 목록 그대로 (lib/wallFx.ts). 미리보기 장면도 바탕화면과 같은 코드로 그쪽이 만들고,
// 여기서는 순서대로 넘기기만 한다. 효과나 방향을 바꾸면 한 번 움직여 보인다 — 바탕화면은 그대로.

import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import type { WallEffects, WallFrames, WallSetMonitor } from "../lib/types";
import { chosen, dirItems, effectOf, frameAt, grouped, listSummary, listText, LUMA, msOf, NONE, pickEffect, playable, RANDOM, secText } from "../lib/wallFx";
import { photoName } from "../lib/wallpaper";
import { FolderIcon, PlayIcon, PlusIcon } from "./Icons";
import { Modal } from "./Modal";
import { Line, Seg, Select, ShotBox, useShot } from "./WallpaperParts";

/** 미리보기 그림 + [미리보기]: 지금 보이는 사진 → 다음 사진 */
function FxPreview({ api, m, seed, onSeed }: { api: Api; m: WallSetMonitor; seed: number; onSeed: (n: number) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [state, setState] = useState<"" | "make" | "play">("");
  const [name, setName] = useState("");
  const { shot, busy } = useShot(api, m, seed, state === "");
  const run = useRef(0); // 새로 누르면 앞의 것은 버린다
  const at = useRef(-1); // 효과 목록이 '차례대로'일 때 지난번 자리
  const now = useRef({ m, seed, onSeed });
  now.current = { m, seed, onSeed };
  const off = m.fx === NONE;

  const play = useCallback(async () => {
    const mine = ++run.current;
    const { m, seed } = now.current;
    const { index: _i, name: _n, x: _x, y: _y, sound: _s, ownInterval: _o, ...monitor } = m;
    setState("make");
    setName("");
    try {
      const r = await api.wallpaperOrder<WallFrames>("effect.preview", { monitor, seed, size: 400, index: at.current });
      if (mine !== run.current) return;
      if (!r.frames?.length) throw r.message ?? "미리보기를 만들지 못했어요.";
      const pics = await Promise.all(
        r.frames.map(async (f) => {
          const i = new Image();
          i.src = "data:image/jpeg;base64," + f;
          await i.decode();
          return i;
        }),
      );
      const c = canvas.current;
      if (mine !== run.current || !c) return;
      at.current = r.index ?? -1;
      [c.width, c.height] = [pics[0].naturalWidth, pics[0].naturalHeight];
      setName(r.name ?? "");
      setState("play");
      const g = c.getContext("2d")!;
      const ms = r.ms ?? 800;
      const start = performance.now();
      let last = -1;
      const step = () => {
        if (mine !== run.current) return;
        const t = performance.now() - start;
        const k = frameAt(t, ms, pics.length);
        if (k !== last) g.drawImage(pics[(last = k)], 0, 0);
        if (t < ms + 250) return void requestAnimationFrame(step);
        now.current.onSeed(r.seed ?? now.current.seed); // 마지막 장면의 사진이 그대로 남는다
        setState("");
      };
      step();
    } catch (e) {
      if (mine !== run.current) return;
      setName(errorText(e));
      setState("");
    }
  }, [api]);

  // 효과·방향을 바꾸면 한 번 보여 준다 (열자마자는 아님, 모니터를 바꾼 것도 아님)
  const was = useRef({ id: m.id, fx: m.fx, dir: m.fxDir });
  useEffect(() => {
    const w = was.current;
    was.current = { id: m.id, fx: m.fx, dir: m.fxDir };
    if (w.fx !== m.fx) at.current = -1;
    if (w.id === m.id && (w.fx !== m.fx || w.dir !== m.fxDir) && m.fx !== NONE) {
      const t = window.setTimeout(() => void play(), 120);
      return () => window.clearTimeout(t);
    }
    if (w.id === m.id && w.fx === m.fx && w.dir === m.fxDir) return;
    run.current++; // 다른 모니터이거나 '없음'이면 하던 것을 그만둔다
    setState("");
    setName("");
  }, [m.id, m.fx, m.fxDir, play]);
  useEffect(() => () => void run.current++, []);

  return (
    <div className="ws-preview">
      <ShotBox m={m} shot={shot} busy={busy || state === "make"}>
        <canvas ref={canvas} className={"ws-fx" + (state === "play" ? " on" : "")} aria-label="전환 효과 미리보기" />
      </ShotBox>
      <div className="ws-shot-text muted" title={name || shot?.photo}>
        {state === "make" ? "장면을 만드는 중…" : off ? "효과 없이 바로 바뀌어요" : name || (shot?.image ? photoName(shot.photo) : " ")}
      </div>
      <button className="btn small" disabled={off || state === "make" || !shot?.image} onClick={() => void play()}>
        <PlayIcon width={14} height={14} /> 미리보기
      </button>
    </div>
  );
}

/** 0.2~5초. 적는 동안의 글은 그대로 두고, 맞는 값일 때만 넘긴다 */
function Seconds({ value, disabled, onChange }: { value: number; disabled?: boolean; onChange: (ms: number) => void }) {
  const [text, setText] = useState(() => secText(value));
  const mine = useRef(value);
  useEffect(() => {
    if (value === mine.current) return;
    mine.current = value;
    setText(secText(value));
  }, [value]);
  const put = (t: string) => {
    setText(t);
    const ms = msOf(t);
    if (ms === null) return;
    mine.current = ms;
    onChange(ms);
  };
  return (
    <>
      <input type="range" className="ws-range" min={0.2} max={5} step={0.1} aria-label="전환 길이" disabled={disabled} value={value / 1000} onChange={(e) => put(e.target.value)} />
      <span className={"ws-every" + (!disabled && msOf(text) === null ? " bad" : "")}>
        <input className="text-input compact" type="number" min={0.2} max={5} step={0.1} aria-label="전환 길이 (초)" disabled={disabled} value={text} onChange={(e) => put(e.target.value)} onBlur={() => setText(secText(value))} />
      </span>
      <span className="muted">초</span>
    </>
  );
}

/** 무작위에서 나올 효과 고르기 */
function ListDialog({ effects, m, onSave, onClose }: { effects: WallEffects; m: WallSetMonitor; onSave: (p: Partial<WallSetMonitor>) => void; onClose: () => void }) {
  const [on, setOn] = useState(() => chosen(effects, m.fxList));
  const [order, setOrder] = useState(m.fxOrder === "Sequential" ? "Sequential" : "Shuffle");
  const all = playable(effects);
  const picks = useDragPick({ isOn: (k) => on.has(k), set: (keys, v) => setOn((s) => setMany(s, keys, v)) });
  return (
    <Modal label="효과 선택" className="ws-list" onClose={onClose}>
      <h3>
        무작위에서 나올 효과
        <span className="muted">
          {on.size} / {all.length}
        </span>
      </h3>
      <div className="ws-list-box" {...picks}>
        {grouped(effects).map(({ group, items }) => (
          <section key={group.id}>
            <h4 title={group.note}>{group.name}</h4>
            <div className="ws-chips">
              {items.map((e) => (
                <label key={e.id} data-pick={e.id} className={on.has(e.id) ? "on" : ""}>
                  <input type="checkbox" checked={on.has(e.id)} onChange={(x) => setOn((s) => setMany(s, [e.id], x.target.checked))} />
                  {e.name}
                </label>
              ))}
            </div>
          </section>
        ))}
      </div>
      <div className="btn-row">
        <button className="btn small" onClick={() => setOn(new Set(all.map((e) => e.id)))}>
          모두 선택
        </button>
        <button className="btn small" onClick={() => setOn(new Set())}>
          모두 해제
        </button>
      </div>
      <Seg
        label="나오는 순서"
        value={order}
        items={[
          ["Shuffle", "섞어서 (바로 전 효과는 피함)"],
          ["Sequential", "차례대로"],
        ]}
        onChange={setOrder}
      />
      <div className="modal-actions">
        {!on.size && <span className="muted ws-why">효과를 하나 이상 선택해 주세요.</span>}
        <button className="btn ghost" onClick={onClose}>
          취소
        </button>
        <button className="btn primary" disabled={!on.size} onClick={() => onSave({ fxList: listText(effects, on), fxOrder: order })}>
          확인
        </button>
      </div>
    </Modal>
  );
}

interface Props {
  api: Api;
  effects: WallEffects;
  m: WallSetMonitor;
  flow: string;
  /** 모니터가 여럿인지 */
  many: boolean;
  seed: number;
  busy: boolean;
  onSeed: (n: number) => void;
  onPut: (p: Partial<WallSetMonitor>) => void;
  onFlow: (flow: string) => void;
  onAddPictures: (files: string[]) => void;
  onOpenPictures: () => void;
  onLayer: (open: boolean) => void;
}

export function FxPage({ api, effects, m, flow, many, seed, busy, onSeed, onPut, onFlow, onAddPictures, onOpenPictures, onLayer }: Props) {
  const [list, setList] = useState(false);
  useEffect(() => {
    onLayer(list);
    return () => onLayer(false);
  }, [list, onLayer]);
  const none = !m.fx || m.fx === NONE;
  const random = m.fx === RANDOM;
  const one = effectOf(effects, m.fx);
  const group = effects.groups.find((g) => g.id === one?.group);
  const dirs = dirItems(effects, m);
  const luma = m.fx === LUMA || (random && chosen(effects, m.fxList).has(LUMA));
  const single = m.layout === "Single";
  const names = (x: { id: string; name: string }[]) => x.map((v): [string, string] => [v.id, v.name]);

  return (
    <div className="ws-cols">
      <FxPreview api={api} m={m} seed={seed} onSeed={onSeed} />
      <div className="ws-form">
        <Line title="효과" desc={random ? "바뀔 때마다 아래 효과 목록에서 하나가 나와요." : undefined}>
          <select className="text-input compact ws-select" aria-label="전환 효과" value={m.fx} onChange={(e) => onPut(pickEffect(effects, m, e.target.value))}>
            {effects.list
              .filter((e) => e.id === NONE || e.id === RANDOM)
              .map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name}
                </option>
              ))}
            {grouped(effects).map(({ group, items }) => (
              <optgroup key={group.id} label={group.name}>
                {items.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.name}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </Line>
        {random && (
          <Line title="효과 목록">
            <span>{listSummary(effects, m)}</span>
            <button className="btn small" onClick={() => setList(true)}>
              효과 선택…
            </button>
          </Line>
        )}
        <Line title={m.fx === LUMA ? "그림" : "방향"} off={none || !dirs.length} desc={none ? undefined : dirs.length ? (m.fx === LUMA ? "그림의 어두운 곳부터 새 사진으로 바뀌어요." : group?.id !== NONE && group?.note) : "이 효과는 방향이 따로 없어요."}>
          <Select label="방향" value={dirs.length ? (m.fxDir ?? "Auto") : ""} items={dirs.length ? dirs : [["", "없음"]]} disabled={none || !dirs.length} onChange={(fxDir) => onPut({ fxDir })} />
        </Line>
        {luma && (
          <Line title="흑백 그림" desc="넣은 그림은 흑백으로 바꾼 사본을 써요. 원본은 그대로예요.">
            <button
              className="btn small"
              disabled={busy}
              onClick={async () => {
                const files = await api.pickFiles("흑백 그림 전환에 쓸 그림 선택 (png · jpg · bmp)");
                if (files.length) onAddPictures(files);
              }}
            >
              <PlusIcon width={14} height={14} /> 그림 넣기…
            </button>
            <button className="btn small" onClick={onOpenPictures}>
              <FolderIcon width={14} height={14} /> 그림 폴더
            </button>
          </Line>
        )}
        <Line title="길이" off={none}>
          <Seconds value={m.fxMs ?? 800} disabled={none} onChange={(fxMs) => onPut({ fxMs })} />
        </Line>
        <Line title="칸 효과" off={none || single} desc={single ? "'화면'에서 여러 장 나란히를 고르면 쓸 수 있어요." : "여러 장이 나란히 나올 때 칸마다 다른 효과를 줄 수 있어요."}>
          <Select label="칸 효과" value={m.tileFx ?? "Whole"} items={names(effects.tiles)} disabled={none || single} onChange={(tileFx) => onPut({ tileFx })} />
        </Line>
        {many && (
          <Line title="여러 모니터" desc="모든 모니터에 같이 써요. 이어서 흐르기는 같이 바뀌는 모니터끼리만.">
            <Select label="여러 모니터" value={flow} items={names(effects.flows)} onChange={onFlow} />
          </Line>
        )}
      </div>
      {list && (
        <ListDialog
          effects={effects}
          m={m}
          onClose={() => setList(false)}
          onSave={(p) => {
            setList(false);
            onPut(p);
          }}
        />
      )}
    </div>
  );
}
