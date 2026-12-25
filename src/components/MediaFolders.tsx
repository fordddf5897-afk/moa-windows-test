// 0.17.0: 갤러리·음악이 볼 폴더를 고르는 창과, 아직 고르지 않았을 때의 안내. 폴더를 넣고 빼도 파일은 그대로다.

import { useEffect, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { deleteRow } from "../lib/deleteKey";
import { takeDrops } from "../lib/dropTarget";
import type { ShelfState } from "../lib/media";
import type { MediaKind, Settings } from "../lib/types";
import { CloseIcon, FolderIcon } from "./Icons";
import { Modal } from "./Modal";
import { MiddleEllipsis } from "./Table";

const WORD = { photos: { what: "사진", tab: "갤러리" }, music: { what: "음악", tab: "음악" }, videos: { what: "영상", tab: "영상" } } as const;

/** 폴더 넣기·빼기. 끌어다 놓기도 여기서 받는다 (화면이 떠 있는 동안). */
export function useMediaFolders(api: Api, kind: MediaKind, onSettings: (s: Settings) => void, onChanged: () => void, onToast: (m: string) => void) {
  const add = async (paths: string[]) => {
    let done = 0;
    let why = "";
    for (const p of paths) {
      try {
        onSettings(await api.addMediaFolder(kind, p));
        done++;
      } catch (e) {
        why = errorText(e);
      }
    }
    if (done) onChanged();
    if (why) onToast(why);
    else if (done) onToast(paths.some((p) => /^[a-z]:\\?$/i.test(p)) ? "드라이브를 넣었어요. 다 훑는 데 몇 분 걸릴 수 있어요. 찾은 것부터 보여 줄게요." : `폴더 ${done}개를 넣었어요.`);
  };
  const ask = async () => {
    const p = await api.pickFolder(`${WORD[kind].what} 폴더 선택`);
    if (p) await add([p]);
  };
  const remove = async (path: string) => {
    try {
      onSettings(await api.removeMediaFolder(kind, path));
      onChanged();
    } catch (e) {
      onToast(errorText(e));
    }
  };
  useEffect(
    () =>
      takeDrops({
        title: `여기에 놓으면 ${WORD[kind].tab}에서 볼 폴더로 넣어요`,
        hint: "폴더 안의 파일은 그대로예요. 하위 폴더까지 같이 보여 줘요",
        onDrop: (paths) => void add(paths),
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [api, kind],
  );
  return { add, ask, remove };
}

const num = (n: number) => n.toLocaleString();
/** 목록 위 한 줄에 붙는 말: 훑는 중(어디를, 몇 개째) · 읽는 중 · 뺀 폴더 · 빠진 드라이브 */
export function WalkNote({ shelf, what }: { shelf: ShelfState<{ path: string }>; what: string }) {
  return (
    <>
      {shelf.busy === "walk" && (
        <span className="mv-walk">
          {" "}
          · <b>폴더를 훑는 중{shelf.found > 0 && ` (${num(shelf.found)}개 찾음)`}</b>
          {shelf.at && <span title={shelf.at}> {shelf.at}</span>}
        </span>
      )}
      {shelf.busy === "read" && ` · ${what} 읽는 중 ${num(shelf.done)}/${num(shelf.total)}`}
      {shelf.capped && " · 파일이 너무 많아서 앞의 20만 개만 보여 줘요."}
      {shelf.missing.length > 0 && ` · 연결돼 있지 않은 폴더 ${shelf.missing.length}개`}
      {shelf.error && <span className="error-text"> {shelf.error}</span>}
    </>
  );
}

export function MediaFoldersDialog({ kind, folders, missing, leftOut = 0, settings, savePatch, onChanged, onAsk, onRemove, onClose }: { kind: MediaKind; folders: string[]; missing: string[]; leftOut?: number; settings: Settings; savePatch: (p: Partial<Settings>) => void | Promise<void>; onChanged: () => void; onAsk: () => void; onRemove: (path: string) => void; onClose: () => void }) {
  return (
    <Modal label={`${WORD[kind].what} 폴더`} className="media-folders" onClose={onClose}>
      <h3>{WORD[kind].what} 폴더</h3>
      <p className="muted">여기 넣은 폴더와 그 하위 폴더만 보여 줘요. 빼도 파일은 그대로예요.</p>
      <ul className="mf-list">
        {folders.map((f) => (
          <li key={f} {...deleteRow(() => onRemove(f))}>
            <FolderIcon width={16} height={16} />
            <span className="mf-path">
              <MiddleEllipsis text={f} />
              {missing.includes(f) && <small className="error-text">지금 연결돼 있지 않아요. 드라이브를 연결하면 다시 보여요.</small>}
            </span>
            <button className="icon-btn" title="목록에서 빼기 (Delete)" onClick={() => onRemove(f)}>
              <CloseIcon width={14} height={14} />
            </button>
          </li>
        ))}
        {!folders.length && <li className="muted">아직 넣은 폴더가 없어요.</li>}
      </ul>
      <label className="check">
        <input type="checkbox" checked={settings.mediaDeep} onChange={(e) => void Promise.resolve(savePatch({ mediaDeep: e.target.checked })).then(onChanged)} />
        <span>
          숨김 폴더와 프로그램·게임 폴더 안도 보기
          <small className="muted">{leftOut > 0 ? `지금은 폴더 ${num(leftOut)}개를 빼고 보여 주고 있어요. ` : ""}드라이브를 통째로 넣었을 때 게임 그림이나 버튼 그림까지 섞이지 않게 빼 둬요. 갤러리·영상·음악에 모두 적용돼요.</small>
        </span>
      </label>
      <div className="modal-actions">
        <button className="btn ghost" onClick={onClose}>
          닫기
        </button>
        <button className="btn primary" onClick={onAsk}>
          폴더 추가…
        </button>
      </div>
    </Modal>
  );
}

export function MediaStart({ api, kind, onAdd, onAsk }: { api: Api; kind: MediaKind; onAdd: (paths: string[]) => void; onAsk: () => void }) {
  const [place, setPlace] = useState<string | null>(null);
  useEffect(() => {
    api.mediaPlace(kind).then(setPlace).catch(() => {});
  }, [api, kind]);
  const w = WORD[kind];
  return (
    <div className="empty big mf-start">
      <h3>{w.what} 폴더를 골라 주세요</h3>
      <p className="muted">
        고른 폴더와 그 하위 폴더에 있는 {{ photos: "사진과 영상을", music: "노래를", videos: "영상을" }[kind]} 보여 줘요. 드라이브를 통째로 골라도 돼요.
        <br />
        탐색기에서 폴더를 끌어다 놓아도 돼요. 파일은 옮기거나 바꾸지 않아요.
      </p>
      <div className="btn-row">
        <button className="btn primary" onClick={onAsk}>
          폴더 추가…
        </button>
        {place && (
          <button className="btn" onClick={() => onAdd([place])} title={place}>
            윈도우 {kind === "videos" ? "동영상" : w.what} 폴더 넣기
          </button>
        )}
      </div>
    </div>
  );
}
