// 0.8.0: '게임인지 모르는 폴더'를 모아 안에서 본다 (전에는 방주 창이 열렸다).
// 방주가 실행 파일은 있지만 게임 엔진이나 세이브가 없어서 뺀 폴더. 정하는 것은 방주 games.mark — 파일은 건드리지 않는다.

import { useMemo, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { DELETE_KEY } from "../lib/deleteKey";
import { setMany, useDragPick } from "../lib/dragPick";
import type { UnsureFolder } from "../lib/types";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { useBangjuJob } from "./GameTools";
import { Modal } from "./Modal";
import { compare, HeaderCell, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

type Key = "name" | "exe" | "why" | "path";
const tail = (p: string) => p.replace(/[\\/]+$/, "").split(/[\\/]/).pop() ?? p;

/** out = 사람이 '게임이 아니에요'로 뺀 폴더 (0.23.0: 여기서 다시 넣는다) */
export function UnsureDialog({ api, list: unsure, out = [], onClose, onToast }: { api: Api; list: UnsureFolder[]; out?: string[]; onClose: (changed: boolean) => void; onToast: (m: string) => void }) {
  const [side, setSide] = useState<"unsure" | "out">(unsure.length || !out.length ? "unsure" : "out");
  const list = useMemo(() => (side === "unsure" ? unsure : out.map((path) => ({ path, exe: "", why: "직접 뺐어요" }))), [side, unsure, out]);
  const run = useBangjuJob(api);
  const [done, setDone] = useState<Set<string>>(new Set());
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [sort, setSort] = useState<Sort<Key>>({ key: "name", desc: false });
  const [busy, setBusy] = useState<string | null>(null);
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const { widths, startResize } = useColumnWidths([170, 140, 190, 230]);
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };
  const rows = useMemo(() => {
    const val = (u: UnsureFolder) => (sort.key === "exe" ? tail(u.exe) : sort.key === "why" ? u.why : sort.key === "path" ? u.path : tail(u.path));
    const out = list.filter((u) => !done.has(u.path)).sort((a, b) => compare(val(a), val(b)) || compare(a.path, b.path));
    return sort.desc ? out.reverse() : out;
  }, [list, done, sort]);
  const picked = rows.filter((u) => sel.has(u.path));
  const onSort = (k: Key) => setSort((s) => nextSort(s, k));
  const toggle = (p: string) =>
    setSel((s) => {
      const n = new Set(s);
      if (n.has(p)) n.delete(p);
      else n.add(p);
      return n;
    });
  const pick = useDragPick({ isOn: (k) => sel.has(k), set: (keys, on) => setSel((s) => setMany(s, keys, on)), disabled: !!busy });

  const mark = async (game: boolean) => {
    if (busy || !picked.length) return;
    const bad: string[] = [];
    const ok: string[] = [];
    for (const [i, u] of picked.entries()) {
      setBusy(`${i + 1}/${picked.length} · ${tail(u.path)}`);
      try {
        const ev = await run("games.mark", { path: u.path, game }, () => {});
        if (ev.event === "job.failed") bad.push(`${tail(u.path)}: ${ev.error?.message ?? "못 했어요"}`);
        else ok.push(u.path);
      } catch (e) {
        bad.push(errorText(e));
        break;
      }
    }
    setBusy(null);
    setDone((d) => new Set([...d, ...ok]));
    setSel(new Set());
    if (bad.length) onToast(bad.slice(0, 2).join(" / "));
    else onToast(game ? `${ok.length}개를 게임으로 넣었어요` : `${ok.length}개를 '게임이 아니에요'로 정했어요. [뺀 폴더]에서 다시 넣을 수 있어요`);
  };

  return (
    <Modal label="게임인지 모르는 폴더" className="wide unsure" onClose={() => !busy && onClose(done.size > 0)}>
      <h3>{out.length ? "게임 목록에 없는 폴더" : `게임인지 모르는 폴더 ${rows.length.toLocaleString()}개`}</h3>
      {out.length > 0 && (
        <div className="us-seg unsure-side" role="tablist">
          {(
            [
              ["unsure", "게임인지 모르는 폴더", unsure],
              ["out", "직접 뺀 폴더", out.map((path) => ({ path }))],
            ] as const
          ).map(([k, label, l]) => (
            <button key={k} role="tab" aria-selected={side === k} className={side === k ? "on" : ""} disabled={!!busy} onClick={() => (setSide(k), setSel(new Set()))}>
              {label} {l.filter((u) => !done.has(u.path)).length.toLocaleString()}
            </button>
          ))}
        </div>
      )}
      <p className="muted">
        {side === "unsure"
          ? "실행 파일은 있지만 게임 엔진이나 세이브가 없어서 목록에서 뺀 폴더예요. 게임이면 선택해서 [게임으로 넣기], 도구나 모드면 [게임이 아니에요]를 눌러 주세요."
          : "'게임이 아니에요'로 뺀 폴더예요. 선택하고 [게임으로 넣기]를 누르면 게임 목록에 다시 나와요."}{" "}
        파일은 건드리지 않고, 다음 [게임 찾기]에서도 기억해요. 더블클릭하면 폴더를 열어요.
      </p>
      <div
        className="candidate-list"
        role="table"
        aria-label="게임인지 모르는 폴더"
        {...pick}
        onKeyDown={(e) => {
          pick.onKeyDown(e);
          if (e.key !== DELETE_KEY || e.shiftKey || e.ctrlKey || e.altKey) return;
          e.preventDefault();
          e.stopPropagation();
          if (busy || !picked.length || side === "out") return;
          setAsk({
            title: "게임이 아니에요",
            lines: [`선택한 폴더 ${picked.length.toLocaleString()}개를 게임이 아닌 것으로 정할까요?`, "파일은 그대로예요. 이 목록과 게임 찾기에서만 빠져요."],
            confirmText: "정하기",
            onConfirm: () => void mark(false),
          });
        }}
      >
        {rows.length ? (
          <div className="table-inner">
            <div className="candidate head" role="row" style={grid}>
              <input type="checkbox" title="모두 선택 / 모두 해제" disabled={!!busy} checked={picked.length === rows.length} onChange={() => setSel(picked.length === rows.length ? new Set() : new Set(rows.map((u) => u.path)))} />
              <HeaderCell label="폴더" sortKey="name" sort={sort} onSort={onSort} index={0} onResizeStart={startResize} />
              <HeaderCell label="실행 파일" sortKey="exe" sort={sort} onSort={onSort} index={1} onResizeStart={startResize} />
              <HeaderCell label="제외한 이유" sortKey="why" sort={sort} onSort={onSort} index={2} onResizeStart={startResize} />
              <HeaderCell label="위치" sortKey="path" sort={sort} onSort={onSort} index={3} onResizeStart={startResize} />
            </div>
            {rows.map((u) => (
              <div key={u.path} role="row" data-pick={u.path} tabIndex={0} style={grid} className={"candidate" + (sel.has(u.path) ? " picked" : "")} onClick={() => !busy && toggle(u.path)} onDoubleClick={() => void api.revealPath(u.path).catch((e) => onToast(errorText(e)))}>
                <input type="checkbox" aria-label={tail(u.path)} disabled={!!busy} checked={sel.has(u.path)} onChange={() => toggle(u.path)} onClick={(e) => e.stopPropagation()} />
                <span className="unsure-name" title={tail(u.path)}>
                  {tail(u.path)}
                </span>
                <span className="left-why" title={u.exe}>
                  {tail(u.exe)}
                </span>
                <span className="left-why" title={u.why}>
                  {u.why}
                </span>
                <span className="candidate-path">
                  <MiddleEllipsis text={u.path} />
                </span>
              </div>
            ))}
          </div>
        ) : (
          <div className="empty">{side === "out" ? "직접 뺀 폴더가 없어요." : "다 정했어요."}</div>
        )}
      </div>
      <div className="modal-actions wrap">
        {busy && <span className="muted">{busy}</span>}
        <button className="btn ghost" disabled={!!busy} onClick={() => onClose(done.size > 0)}>
          닫기
        </button>
        {side === "unsure" && (
          <button className="btn" disabled={!picked.length || !!busy} onClick={() => void mark(false)} title="Delete 키로도 돼요">
            게임이 아니에요{picked.length ? ` (${picked.length})` : ""}
          </button>
        )}
        <button className="btn primary" disabled={!picked.length || !!busy} onClick={() => void mark(true)}>
          게임으로 넣기{picked.length ? ` (${picked.length})` : ""}
        </button>
      </div>
      {ask && <ConfirmDialog {...ask} onClose={() => setAsk(null)} />}
    </Modal>
  );
}
