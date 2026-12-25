import { useEffect, useMemo, useState } from "react";
import type { Api } from "../lib/api";
import { errorText } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import type { FolderCandidate } from "../lib/types";
import { FolderIcon } from "./Icons";
import { compare, HeaderCell, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

type Col = "name" | "path" | "size" | "modified";
/** Sizes and dates start biggest/newest first; text starts 가 → 하. */
const FIRST_DESC: Record<Col, boolean> = { name: false, path: false, size: true, modified: true };

interface Props {
  api: Api;
  path: string;
  initialIsGame?: boolean;
  onDone: (added: number, isGame: boolean) => void;
  onCancel: () => void;
}

const formatDate = (ms: number) => (ms ? new Date(ms).toLocaleDateString("ko-KR") : "—");

function formatSize(bytes: number) {
  if (bytes >= 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + " MB";
  return Math.max(1, Math.round(bytes / 1024)) + " KB";
}

/** Lists .exe files in a folder; the user ticks the real programs to add. */
export function FolderDialog({ api, path, initialIsGame = true, onDone, onCancel }: Props) {
  const [depth, setDepth] = useState(3);
  const [loading, setLoading] = useState(true);
  const [items, setItems] = useState<FolderCandidate[]>([]);
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [names, setNames] = useState<Record<string, string>>({});
  const [isGame, setIsGame] = useState(initialIsGame);
  const [pin, setPin] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sort, setSort] = useState<Sort<Col>>({ key: null, desc: false });
  // 이름 · 위치 · 크기 · 바뀐 날 (the checkbox column is fixed)
  const { widths, startResize } = useColumnWidths([170, 230, 76, 92]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api
      .scanFolder(path, depth)
      .then((list) => {
        if (!alive) return;
        setItems(list);
        setChecked(new Set(list.filter((c) => c.suggested && !c.alreadyAdded).map((c) => c.path)));
        setNames(Object.fromEntries(list.map((c) => [c.path, c.name])));
      })
      .catch((e) => alive && setError(errorText(e)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [api, path, depth]);

  const shown = useMemo(() => (showAll ? items : items.filter((c) => c.suggested || checked.has(c.path))), [items, showAll, checked]);
  const hiddenCount = items.length - shown.length;

  const toggle = (p: string) =>
    setChecked((prev) => {
      const next = new Set(prev);
      if (next.has(p)) next.delete(p);
      else next.add(p);
      return next;
    });

  const pick = useDragPick({ isOn: (k) => checked.has(k), set: (keys, on) => setChecked((s) => setMany(s, keys, on)) });

  const submit = async () => {
    const chosen = items.filter((c) => checked.has(c.path) && !c.alreadyAdded).map((c) => ({ path: c.path, name: names[c.path] ?? c.name }));
    try {
      const n = await api.addFolderEntries(chosen, isGame, pin);
      onDone(n, isGame);
    } catch (e) {
      setError(errorText(e));
    }
  };

  const relative = (p: string) => (p.toLowerCase().startsWith(path.toLowerCase()) ? p.slice(path.length).replace(/^[\\/]/, "") : p);
  const count = items.filter((c) => checked.has(c.path) && !c.alreadyAdded).length;

  // No column picked yet = the scanner's order (likely programs first).
  const visible = useMemo(() => {
    if (!sort.key) return shown;
    const key = sort.key;
    const val = (c: FolderCandidate): string | number =>
      key === "name" ? names[c.path] ?? c.name : key === "path" ? relative(c.path) : key === "size" ? c.size : c.modified;
    const out = [...shown].sort((a, b) => compare(val(a), val(b)) || compare(a.path, b.path));
    return sort.desc ? out.reverse() : out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown, sort, names]);

  const selectable = visible.filter((c) => !c.alreadyAdded);
  const allChecked = selectable.length > 0 && selectable.every((c) => checked.has(c.path));
  const toggleAll = () =>
    setChecked((prev) => {
      const next = new Set(prev);
      for (const c of selectable) {
        if (allChecked) next.delete(c.path);
        else next.add(c.path);
      }
      return next;
    });
  const onSort = (k: Col) => setSort((s) => nextSort(s, k, FIRST_DESC[k]));
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };

  return (
    <div className="modal-backdrop" onMouseDown={onCancel}>
      <div
        className="modal wide"
        onMouseDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            onCancel();
          }
        }}
      >
        <h3>
          <FolderIcon /> 폴더에서 프로그램 고르기
        </h3>
        <p className="muted path-line" title={path}>{path}</p>

        <div className="folder-options">
          <label className="check">
            <input type="checkbox" checked={isGame} onChange={(e) => setIsGame(e.target.checked)} /> 게임 탭에 넣기
          </label>
          <label className="check">
            <input type="checkbox" checked={pin} onChange={(e) => setPin(e.target.checked)} /> 홈에 고정
          </label>
          <label className="check">
            찾을 깊이
            <select value={depth} onChange={(e) => setDepth(Number(e.target.value))}>
              {[1, 2, 3, 4, 5].map((d) => (
                <option key={d} value={d}>{d}단계</option>
              ))}
            </select>
          </label>
        </div>

        <div className="candidate-list" role="table" aria-label="찾은 실행 파일" {...pick}>
          {loading && <div className="empty">실행 파일을 찾는 중…</div>}
          {!loading && items.length === 0 && <div className="empty">이 폴더에서 실행 파일(.exe)을 찾지 못했어요. 찾을 깊이를 늘려 보세요.</div>}
          {!loading && items.length > 0 && (
            <div className="table-inner">
              <div className="candidate head" role="row" style={grid}>
                <input type="checkbox" checked={allChecked} disabled={!selectable.length} onChange={toggleAll} title="모두 선택 / 모두 해제" />
                <HeaderCell label="이름" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
                <HeaderCell label="위치" sortKey="path" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
                <HeaderCell label="크기" sortKey="size" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} align="right" />
                <HeaderCell label="바뀐 날" sortKey="modified" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} align="right" />
              </div>
              {visible.map((c) => (
                <div key={c.path} role="row" data-pick={c.alreadyAdded ? undefined : c.path} tabIndex={0} style={grid} className={"candidate" + (c.alreadyAdded ? " added" : checked.has(c.path) ? " picked" : "")}>
                  <input type="checkbox" disabled={c.alreadyAdded} checked={c.alreadyAdded || checked.has(c.path)} onChange={() => toggle(c.path)} />
                  <input
                    className="text-input compact"
                    value={names[c.path] ?? c.name}
                    disabled={c.alreadyAdded}
                    onChange={(e) => setNames({ ...names, [c.path]: e.target.value })}
                  />
                  <span className="candidate-path">
                    <MiddleEllipsis text={relative(c.path)} />
                  </span>
                  <span className="candidate-num">{c.alreadyAdded ? "이미 있음" : formatSize(c.size)}</span>
                  <span className="candidate-num">{formatDate(c.modified)}</span>
                </div>
              ))}
            </div>
          )}
          {!loading && hiddenCount > 0 && (
            <button className="link-btn" onClick={() => setShowAll(true)}>
              설치·업데이트·오류 보고용으로 보이는 파일 {hiddenCount}개 더 보기
            </button>
          )}
        </div>

        {error && <p className="error-text">{error}</p>}
        <div className="modal-actions">
          <button className="btn ghost" onClick={onCancel}>취소</button>
          <button className="btn primary" disabled={!count} onClick={submit}>
            {count ? `${count}개 추가` : "추가할 항목을 골라 주세요"}
          </button>
        </div>
      </div>
    </div>
  );
}
