// 0.20.0 [사진 고르기]의 옆 칸(자세한 정보)과 작은 창들 (폴더 이름 · 사진기 시계 · 작가 태그 · 폴더로 모으기).
// 글은 방주가 준다 (photos.info · photos.group · photos.collect_check). 사진 파일 안의 정보는 고치지 않는다.

import { useEffect, useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import type { PickGroup, PickPhoto } from "../lib/photoPick";
import type { PickCollectCheck, PickInfo } from "../lib/types";
import { fmtSize } from "./BangjuHistory";
import { FilePic } from "./FilePic";
import { CloseIcon, FolderIcon, StarIcon } from "./Icons";
import { Modal } from "./Modal";
import { MiddleEllipsis } from "./Table";

const num = (n: number) => n.toLocaleString();

interface GroupInfo {
  title: string;
  folder: string;
  lines: string[];
  artists: string;
}

/** 옆 칸: 사진 한 장 또는 묶음 하나의 자세한 정보 */
export function PickPanel(p: {
  api: Api;
  scan: string;
  turn: number;
  f: PickPhoto | null;
  /** f 가 없으면 이 묶음의 정보 */
  group: PickGroup | undefined;
  onKeep: (f: PickPhoto) => void;
  onOpen: (f: PickPhoto) => void;
  onCopy: (text: string, what: string) => void;
  onRename: (g: PickGroup) => void;
  onClock: (f: PickPhoto, info: PickInfo) => void;
  onArtists: (f: PickPhoto, info: PickInfo) => void;
  onClose: () => void;
}) {
  const { api, scan, turn, f, group } = p;
  const [got, setGot] = useState<{ key: string; photo?: PickInfo; group?: GroupInfo; error?: string } | null>(null);
  const key = f ? `p|${scan}|${turn}|${f.n}` : group ? `g|${scan}|${turn}|${group.g}|${group.folder}` : "";
  useEffect(() => {
    if (!key) return;
    let on = true;
    const t = window.setTimeout(() => {
      const ask = f ? api.bangjuCall<PickInfo>("photos.info", { scan, item: f.n }).then((photo) => ({ photo })) : api.bangjuCall<GroupInfo>("photos.group", { scan, turn, g: group!.g }).then((g) => ({ group: g }));
      ask.then(
        (r) => on && setGot({ key, ...r }),
        (e) => on && setGot({ key, error: errorText(e) }),
      );
    }, 120); // 화살표로 빨리 지나가는 것은 묻지 않는다
    return () => {
      on = false;
      window.clearTimeout(t);
    };
    // key 에 다 들어 있다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, key]);
  const now = got?.key === key ? got : null;
  const info = now?.photo;
  const other = info && group?.files.find((x) => x.n === info.other);
  const shot = (x: PickPhoto, who: string) => (
    <button className="dp-info-shot" title={`${x.path}\n누르면 크게 봐요`} onClick={() => p.onOpen(x)}>
      <span className="dp-pic">
        <FilePic api={api} f={x} px={256} />
      </span>
      <span>
        {x.keep && <StarIcon width={12} height={12} />} {who}
      </span>
    </button>
  );
  const copyBtn = (text: string | undefined, what: string) =>
    text ? (
      <button className="btn small" onClick={() => p.onCopy(text, what)}>
        {what} 복사
      </button>
    ) : null;
  return (
    <aside className="dp-info pk-info" aria-label="자세한 정보">
      <div className="dp-info-top">
        <b title={f?.path ?? group?.title}>{f ? f.name : (group?.title ?? "자세한 정보")}</b>
        {f?.keep && <em className="dp-level keep">남길 사진</em>}
        <button className="icon-btn small" aria-label="자세한 정보 닫기" title="닫기" onClick={p.onClose}>
          <CloseIcon width={12} height={12} />
        </button>
      </div>
      {!key ? (
        <p className="muted">사진을 하나 고르면 자세한 정보가 나와요. (오른쪽 클릭이나 화살표 키, 또는 카드의 글을 누르기)</p>
      ) : (
        <div className="dp-info-body">
          {now?.error && <p className="error-text">{now.error}</p>}
          {!now && <p className="muted">방주에서 읽는 중…</p>}
          {now?.group && (
            <>
              {now.group.lines.map((l) => (
                <p key={l}>{l}</p>
              ))}
              {now.group.folder && (
                <section>
                  <h5>폴더로 모으면</h5>
                  <p>
                    <b>{now.group.folder}</b> 폴더에 들어가요.
                  </p>
                  <button className="btn small" onClick={() => p.onRename(group!)}>
                    폴더 이름 바꾸기…
                  </button>
                </section>
              )}
              {now.group.artists && (
                <section>
                  <h5>작가 태그</h5>
                  <p>{now.group.artists}</p>
                  {copyBtn(now.group.artists, "작가 태그")}
                </section>
              )}
            </>
          )}
          {f && info && (
            <>
              {other && (
                <section className="cmp">
                  <h5>{f.keep ? "왜 이 사진을 남기나요?" : "남길 사진과 비교"}</h5>
                  <p>{info.why}</p>
                  <div className="dp-info-shots">
                    {shot(f, "이 사진")}
                    {shot(other, f.keep ? "비교한 사진" : "남길 사진")}
                  </div>
                  {!f.keep && (
                    <button className="btn small" onClick={() => p.onKeep(f)}>
                      <StarIcon width={13} height={13} /> 대신 이 사진을 남기기
                    </button>
                  )}
                  <table>
                    <thead>
                      <tr>
                        <th />
                        <th>이 사진</th>
                        <th>{f.keep ? "비교한 사진" : "★ 남길 사진"}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {info.compare.map(([what, a, b, differs]) => (
                        <tr key={what} className={differs ? "differs" : undefined}>
                          <td>{what}</td>
                          <td>{a}</td>
                          <td>{b}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p className="muted">선명함은 숫자가 클수록 또렷해요. 같은 장면끼리만 비교할 수 있어요.</p>
                </section>
              )}
              {!other && f.why && <p>{f.why}</p>}
              {(info.copy.prompt || info.copy.negative || info.copy.artists) && (
                <div className="pk-btns">
                  {copyBtn(info.copy.prompt, "프롬프트")}
                  {copyBtn(info.copy.negative, "네거티브")}
                  {copyBtn(info.copy.artists, "작가 태그")}
                  {info.tags.length > 0 && (
                    <button className="btn small" onClick={() => p.onArtists(f, info)}>
                      작가 태그 고치기…
                    </button>
                  )}
                </div>
              )}
              <section>
                {other && <h5>사진 정보</h5>}
                <dl className="pk-rows">
                  {info.rows.map(([k, v]) => (
                    <div key={k}>
                      <dt>{k}</dt>
                      <dd>{v}</dd>
                    </div>
                  ))}
                </dl>
              </section>
              {info.clock && (
                <button className="btn small" title="해외에서 시계를 안 바꿨거나 사진기 시계가 틀렸을 때" onClick={() => p.onClock(f, info)}>
                  사진기 시계 맞추기…
                </button>
              )}
            </>
          )}
        </div>
      )}
    </aside>
  );
}

/** 묶음을 모을 폴더 이름 */
export function FolderNameDialog({ group, onSave, onClose }: { group: PickGroup; onSave: (name: string) => void; onClose: () => void }) {
  const [name, setName] = useState(group.folder);
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => box.current?.select(), []);
  const ok = !!name.trim();
  return (
    <Modal label="폴더 이름 바꾸기" className="small" onClose={onClose}>
      <h3>폴더 이름 바꾸기</h3>
      <p className="muted">이 묶음의 사진 {num(group.count)}장을 모을 폴더 이름이에요. 폴더는 모을 때 만들어요.</p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (ok) onSave(name);
        }}
      >
        <input ref={box} className="text-input" value={name} maxLength={120} spellCheck={false} aria-label="폴더 이름" onChange={(e) => setName(e.target.value)} />
        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onClose}>
            취소
          </button>
          <button className="btn primary" disabled={!ok}>
            바꾸기
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** 사진기 시계 맞추기: 이 사진을 실제로 찍은 시각 → 같은 기종 사진을 모두 그만큼 */
export function ClockDialog({ f, info, onSave, onClose }: { f: PickPhoto; info: PickInfo; onSave: (time: string) => void; onClose: () => void }) {
  const clock = info.clock!;
  const [time, setTime] = useState(clock.time.slice(0, 19));
  return (
    <Modal label="사진기 시계 맞추기" className="small" onClose={onClose}>
      <h3>사진기 시계 맞추기</h3>
      <p>
        <b>{clock.camera}</b>로 찍은 사진의 시각을 한꺼번에 옮겨요. 이 사진({f.name})을 실제로 찍은 시각을 넣어 주세요.
      </p>
      <p className="muted">해외에서 시계를 안 바꿨거나 사진기 시계가 틀렸을 때 써요. 사진 파일은 고치지 않고, 여행 묶기와 사진 정보 내보내기에만 써요.</p>
      {clock.minutes !== 0 && (
        <p className="muted">
          지금 {clock.minutes > 0 ? "+" : ""}
          {num(clock.minutes)}분 옮겨 둔 상태예요.
        </p>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (time) onSave(time);
        }}
      >
        <input className="text-input pk-time" type="datetime-local" step={1} value={time} aria-label="실제로 찍은 시각" onChange={(e) => setTime(e.target.value)} />
        <div className="modal-actions wrap">
          {clock.minutes !== 0 && (
            <button type="button" className="btn" onClick={() => onSave("")}>
              원래대로
            </button>
          )}
          <button type="button" className="btn ghost" onClick={onClose}>
            취소
          </button>
          <button className="btn primary" disabled={!time}>
            맞추기
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** 작가 태그 고치기: 어느 태그가 작가 이름인지 */
export function ArtistDialog({ f, info, onSave, onClose }: { f: PickPhoto; info: PickInfo; onSave: (marks: Record<string, boolean>) => void; onClose: () => void }) {
  const [on, setOn] = useState(() => new Set(info.tags.filter((t) => t[1]).map((t) => t[0])));
  const fixed = useMemo(() => new Set(info.tags.filter((t) => t[2]).map((t) => t[0])), [info]);
  const set = (keys: string[], v: boolean) => setOn((s) => setMany(s, keys.filter((k) => !fixed.has(k)), v));
  const pick = useDragPick({ isOn: (k) => on.has(k), set });
  const marks = Object.fromEntries(info.tags.filter(([t, was]) => on.has(t) !== was).map(([t]) => [t, on.has(t)]));
  return (
    <Modal label="작가 태그 고치기" className="small pk-artists" onClose={onClose}>
      <h3>작가 태그 고치기</h3>
      <p>
        {f.name}의 태그 가운데 <b>작가 이름</b>을 선택해 주세요. 다른 그림에도 똑같이 써요.
      </p>
      <p className="muted">'artist:'를 붙여 쓴 태그는 언제나 작가로 봐요.</p>
      <div className="candidate-list" role="listbox" aria-multiselectable aria-label="태그" {...pick}>
        {info.tags.map(([t]) => (
          <label key={t} className={"check pk-tag" + (on.has(t) ? " picked" : "")} data-pick={fixed.has(t) ? undefined : t}>
            <input type="checkbox" checked={on.has(t)} disabled={fixed.has(t)} onChange={(e) => set([t], e.target.checked)} />
            <span>{t}</span>
          </label>
        ))}
      </div>
      <div className="modal-actions">
        <button className="btn ghost" onClick={onClose}>
          취소
        </button>
        <button className="btn primary" disabled={!Object.keys(marks).length} onClick={() => onSave(marks)}>
          저장
        </button>
      </div>
    </Modal>
  );
}

/** 고른 사진을 묶음 이름의 폴더로 모으기: 어디에 만들지 → 미리 보기 → 옮기기 */
export function CollectDialog({ api, ask, count, start, onGo, onClose }: { api: Api; ask: { scan: string; turn: number; items: number[] }; count: number; start: string; onGo: (base: string) => void; onClose: () => void }) {
  const [base, setBase] = useState(start);
  const [got, setGot] = useState<{ base: string; check?: PickCollectCheck; error?: string } | null>(null);
  useEffect(() => {
    let on = true;
    api.bangjuCall<PickCollectCheck>("photos.collect_check", { ...ask, base }).then(
      (check) => on && setGot({ base, check }),
      (e) => on && setGot({ base, error: errorText(e) }),
    );
    return () => {
      on = false;
    };
    // 창을 연 동안 고른 것은 그대로
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, base]);
  const now = got?.base === base ? got : null;
  const check = now?.check;
  return (
    <Modal label="폴더로 모으기" className="pk-collect" onClose={onClose}>
      <h3>폴더로 모으기</h3>
      <p>선택한 사진 {num(count)}장을 묶음 이름의 폴더로 옮겨요.</p>
      <div className="pk-base">
        <span className="muted">폴더를 만들 곳</span>
        <b title={base}>
          <MiddleEllipsis text={base} tail={24} />
        </b>
        <button className="btn small" onClick={() => void api.pickFolder().then((p) => p && setBase(p))}>
          다른 곳…
        </button>
      </div>
      {now?.error && <p className="error-text">{now.error}</p>}
      {!now && <p className="muted">확인하는 중…</p>}
      {check && (
        <>
          <ul className="pk-folders">
            {check.folders.map(([name, n, there]) => (
              <li key={name}>
                <FolderIcon width={15} height={15} />
                <span title={name}>{name}</span>
                <span className="muted">
                  {num(n)}장{there && " · 이미 있는 폴더"}
                </span>
              </li>
            ))}
          </ul>
          {check.same > 0 && <p className="muted">이미 그 폴더에 있는 {num(check.same)}장은 그대로 둬요.</p>}
          <p className="muted">
            같은 이름의 파일이 있으면 덮어쓰지 않고 이름 뒤에 번호를 붙여요. [기록]에서 되돌릴 수 있어요.
            {check.other_drive && " 다른 드라이브로 옮기는 사진이 있어서 시간이 걸릴 수 있어요."}
          </p>
        </>
      )}
      <div className="modal-actions">
        <button className="btn ghost" onClick={onClose}>
          취소
        </button>
        <button className="btn primary" disabled={!check?.moves} onClick={() => onGo(base)}>
          {check ? `${num(check.moves)}장(${fmtSize(check.bytes)}) 옮기기` : "옮기기"}
        </button>
      </div>
    </Modal>
  );
}
