// 0.11.0: 검색 칸 아래의 '파일에서도 찾기' 한 줄. 누르면 펼쳐서 PC의 파일도 보여 준다.
// 글자를 칠 때마다 방주·Everything을 켜지 않는다: 이 줄을 누른(또는 Ctrl+F) 뒤에만 묻고, 검색 칸을 비우면 다시 접힌다.

import { useEffect, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { findFiles, plainRequest } from "../lib/find";
import type { FindResult, FindRow } from "../lib/types";
import { isViewable } from "../lib/viewable";
import { fmtSize, fmtWhen } from "./BangjuHistory";
import { FileGlyph } from "./FindView";
import { SearchIcon } from "./Icons";
import { MiddleEllipsis } from "./Table";

const SHOW = 12;
const WAIT_MS = 300;

interface Props {
  api: Api;
  query: string;
  open: boolean;
  onOpen: () => void;
  /** 방주 탭의 [파일 찾기]에서 모두 보기 */
  onAll: () => void;
  onToast: (msg: string) => void;
}

export function FileHits({ api, query, open, onOpen, onAll, onToast }: Props) {
  const [linked, setLinked] = useState<boolean | null>(null);
  const [res, setRes] = useState<FindResult | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const turn = useRef(0);
  const first = useRef(true);
  const text = query.trim();

  // 보기만 한다 (방주를 켜지도, 새로 이어지지도 않는다): 이어져 있지 않으면 켤 수도 있다고 알려 주려고
  useEffect(() => {
    let on = true;
    let off: (() => void) | undefined;
    api.bangjuStatus().then((s) => on && setLinked(s.connected)).catch(() => on && setLinked(false));
    api.onBangjuStatus((s) => on && setLinked(s.connected)).then((u) => (on ? (off = u) : u()));
    return () => {
      on = false;
      off?.();
    };
  }, [api]);

  useEffect(() => {
    if (!open || !text) return;
    const t = ++turn.current;
    const id = window.setTimeout(
      async () => {
        setNote((n) => n ?? (first.current ? (linked ? "찾는 중…" : "찾는 중… (방주가 꺼져 있었으면 켜는 데 몇 초 걸려요)") : null));
        first.current = false;
        try {
          const r = await findFiles(api, plainRequest(text), 0, SHOW, () => t === turn.current && setNote("Everything을 켜는 중이에요. 켜지면 바로 찾아요…"));
          if (t !== turn.current) return;
          setRes(r);
          setError(null);
        } catch (e) {
          if (t !== turn.current) return;
          setRes(null);
          setError(errorText(e));
        }
        setNote(null);
      },
      first.current ? 0 : WAIT_MS,
    );
    return () => window.clearTimeout(id);
    // linked 는 처음 알림 글에만 쓴다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, open, text]);
  useEffect(
    () => () => {
      turn.current++; // 화면이 사라진 뒤에 온 답은 버린다
    },
    [],
  );

  const act = async (r: FindRow, reveal = false) => {
    try {
      if (!reveal && r.type === "file" && isViewable(r.name)) await api.openFile(r.path);
      else await api.revealPath(r.path);
    } catch (e) {
      onToast(errorText(e));
    }
  };
  // Enter·화살표가 앱 타일로 가지 않게 여기서 받는다
  const keys = (e: React.KeyboardEvent<HTMLElement>) => {
    const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (!step && e.key !== "Enter" && e.key !== " ") return;
    e.stopPropagation();
    if (!step) return; // 누르기는 버튼이 스스로
    e.preventDefault();
    const all = [...e.currentTarget.querySelectorAll<HTMLElement>("button")];
    all[all.indexOf(document.activeElement as HTMLElement) + step]?.focus();
  };

  if (!open)
    return (
      <div className="fh" onKeyDown={keys}>
        <button className="fh-line" onClick={onOpen} title="PC 전체의 파일·폴더 이름에서 찾아요 (Ctrl+F)">
          <SearchIcon width={15} height={15} />
          <span>
            <b>'{text}'</b> 파일에서도 찾기{linked === false && " · 방주가 꺼져 있으면 켜서 찾아요"}
          </span>
          <kbd>Ctrl+F</kbd>
        </button>
      </div>
    );

  const off = res?.engine === "off";
  return (
    <div className="fh" onKeyDown={keys}>
      <div className="section-title fh-head">
        파일 {res && !off ? res.total.toLocaleString() : ""}
        {note && <span className="section-hint">{note}</span>}
        {res && !off && res.total > 0 && (
          <button className="link-btn inline" onClick={onAll}>
            {res.total > res.rows.length ? "모두 보기" : "파일 찾기에서 보기"} →
          </button>
        )}
      </div>
      {error && <div className="empty">{error}</div>}
      {off && !note && (
        <div className="empty">
          {res?.installed ? "Everything이 꺼져 있어요." : "PC 전체를 검색하려면 Everything(voidtools.com)이 필요해요."}
          <br />
          <button className="btn small" onClick={onAll}>
            파일 찾기 열기
          </button>
        </div>
      )}
      {res && !off && !res.rows.length && !error && <div className="empty">맞는 파일이 없어요.</div>}
      {!!res?.rows.length && (
        <div className="fh-list">
          {res.rows.map((r) => (
            <button
              key={r.path}
              className="fh-row"
              title={`${r.path}\n${r.type === "dir" ? "누르면 탐색기에서 열려요" : isViewable(r.name) ? "누르면 열려요 · 오른쪽 클릭: 폴더에서 보기" : "누르면 폴더에서 보여 줘요"}`}
              onClick={() => void act(r)}
              onContextMenu={(e) => {
                e.preventDefault();
                void act(r, true);
              }}
            >
              <FileGlyph row={r} />
              <span className="fh-name">{r.name}</span>
              <span className="fh-folder">
                <MiddleEllipsis text={r.folder} />
              </span>
              <span className="fh-num">{r.size === null ? "" : fmtSize(r.size)}</span>
              <span className="fh-num">{r.mtime ? fmtWhen(r.mtime) : ""}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
