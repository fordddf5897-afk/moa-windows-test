// 0.12.0: 압축 보관 추천 — 다 했거나 오래 안 한 게임을 용량 큰 것부터 보여 주고, 고른 것을 차례로 압축 보관한다.
// 권하기만 한다: 처음에는 아무것도 체크하지 않고, 사람이 [압축 보관]을 눌러야 시작한다.
// 압축하는 일은 방주의 games.archive 그대로 (하나씩: 7-Zip 압축 → 시험 → 게임 폴더를 보관함이나 휴지통으로).

import { useMemo, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import { useHold } from "../lib/quitHold";
import { agoText, dayText, MARK_LABEL, packCandidates, type PackCandidate, type PlayIndex } from "../lib/plays";
import type { AppView, BangjuGame, BangjuGameList, PlayLog } from "../lib/types";
import { fmtSize } from "./BangjuHistory";
import { ArchiveOptions, useBangjuJob, type JobProgress } from "./GameTools";
import { Modal } from "./Modal";
import { compare, HeaderCell, nextSort, useColumnWidths, type Sort } from "./Table";

type Key = "name" | "size" | "last" | "why";
const MONTHS: [number, string][] = [
  [3, "3달"],
  [6, "6달"],
  [12, "1년"],
];
const RANK: Record<PackCandidate["why"], number> = { done: 0, dropped: 1, old: 2, unknown: 3 };

type Phase =
  | { kind: "pick" }
  | { kind: "run"; at: number; total: number; name: string; p: JobProgress; job: string | null; last?: boolean }
  | { kind: "done"; ok: { name: string; size: number; packed: number; kept: string }[]; failed: { name: string; why: string }[]; left: number };

interface Props {
  api: Api;
  apps: AppView[];
  gameOf: (a: AppView) => BangjuGame | undefined;
  idx: PlayIndex;
  log: PlayLog | null;
  list: BangjuGameList;
  onClose: (changed: boolean) => void;
  onToast: (m: string) => void;
}

export function PackDialog({ api, apps, gameOf, idx, log, list, onClose, onToast }: Props) {
  const run = useBangjuJob(api);
  const now = useMemo(() => Date.now(), []);
  const [months, setMonths] = useState(6);
  const [unknown, setUnknown] = useState(false);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [sort, setSort] = useState<Sort<Key>>({ key: "size", desc: true });
  const [phase, setPhase] = useState<Phase>({ kind: "pick" });
  const [dir, setDir] = useState(list.archive_dir);
  const [free, setFree] = useState(list.archive_dir ? list.archive_free : -1);
  const [backup, setBackup] = useState(true);
  const [after, setAfter] = useState<"hold" | "bin">(list.archive_after ?? "hold");
  const enough = useRef(false); // 이 게임까지만
  const changed = useRef(false);
  const { widths, startResize } = useColumnWidths([270, 84, 120, 150]);
  const grid = { gridTemplateColumns: `28px ${widths.map((w) => w + "px").join(" ")}` };

  // 창이 떠 있는 동안 목록이 바뀌어도 처음 본 것 그대로 (하나씩 끝날 때마다 줄이 사라지지 않게)
  const [first] = useState({ apps, gameOf, idx, log });
  const all = useMemo(() => packCandidates(first.apps, first.gameOf, first.idx, first.log, months, now), [first, months, now]);
  const rows = useMemo(() => {
    const val = (c: PackCandidate) => (sort.key === "name" ? c.app.name : sort.key === "last" ? c.last : sort.key === "why" ? RANK[c.why] : c.size);
    const out = all.filter((c) => unknown || c.why !== "unknown").sort((a, b) => compare(val(a), val(b)) || compare(b.size, a.size));
    return sort.desc ? out.reverse() : out;
  }, [all, unknown, sort]);
  const unknowns = all.filter((c) => c.why === "unknown").length;
  const picked = rows.filter((c) => sel.has(c.app.id));
  const size = picked.reduce((a, c) => a + c.size, 0);
  const set = (keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on));
  const pick = useDragPick({ isOn: (k) => sel.has(k), set });

  const pickDir = async () => {
    const p = await api.pickFolder();
    if (!p) return;
    try {
      const r = await api.bangjuCall<{ archive_dir: string }>("games.archive_dir", { path: p });
      setDir(r.archive_dir);
      setFree(-1);
    } catch (e) {
      onToast(errorText(e));
    }
  };

  const go = async () => {
    if (!dir || !picked.length) return;
    const todo = picked;
    const ok: { name: string; size: number; packed: number; kept: string }[] = [];
    const failed: { name: string; why: string }[] = [];
    enough.current = false;
    let n = 0;
    for (const c of todo) {
      if (enough.current) break;
      n++;
      setPhase({ kind: "run", at: n, total: todo.length, name: c.app.name, p: { done: 0, total: 0, text: "방주가 준비하는 중…" }, job: null });
      try {
        const ev = await run(
          "games.archive",
          { path: c.game.path, backup_saves: backup, ...(list.archive_after ? { after } : {}), confirmed: true },
          (p) => setPhase((ph) => (ph.kind === "run" ? { ...ph, p } : ph)),
          (job) => setPhase((ph) => (ph.kind === "run" ? { ...ph, job } : ph)),
        );
        if (ev.event === "job.failed") {
          const err = ev.error;
          failed.push({ name: c.app.name, why: err?.code === "cancelled" ? "중지했어요 (게임 폴더는 그대로예요)" : (err?.message ?? "알 수 없는 오류가 났어요.") });
          if (err?.code === "cancelled" || err?.code === "lost" || err?.reason === "no_7zip" || err?.reason === "no_dir") break;
        } else {
          changed.current = true;
          const r = (ev.result ?? {}) as Record<string, unknown>;
          ok.push({
            name: c.app.name,
            size: Number(r.size ?? c.size),
            packed: Number(r.archive_size ?? 0),
            kept: !r.moved ? "게임 폴더를 치우지 못했어요" : r.binned ? "" : r.bin_why ? "휴지통에 안 들어가서 보관함에 뒀어요" : "",
          });
        }
      } catch (e) {
        failed.push({ name: c.app.name, why: errorText(e) });
        break;
      }
    }
    setPhase({ kind: "done", ok, failed, left: todo.length - n });
  };

  const rest = phase.kind === "run" ? phase.total - phase.at : 0;
  useHold(phase.kind === "run" ? { what: `압축 보관 ${phase.total}개 중 ${phase.at}번째`, note: `하던 것은 방주가 끝까지 해요.${rest ? ` 남은 ${rest}개는 시작하지 않아요.` : ""}`, cmd: "games.archive" } : null);

  const stop = () => {
    if (phase.kind !== "run" || !phase.job) return;
    enough.current = true;
    api.bangjuCall("job.cancel", { job: phase.job }).catch((e) => onToast(errorText(e)));
  };
  const close = () => phase.kind !== "run" && onClose(changed.current);
  const why = (c: PackCandidate) => (c.why === "done" || c.why === "dropped" ? MARK_LABEL[c.why] : c.why === "old" ? "오래 안 함" : "언제 했는지 모름");

  return (
    <Modal label="압축 보관 추천" className="wide pack" onClose={close}>
      <h3>압축 보관 추천</h3>
      {phase.kind === "pick" && (
        <>
          <p>다 했거나 오래 안 한 게임이에요. 체크한 것만 압축하고, 다시 하고 싶으면 📦 게임을 눌러 풀고 켜면 돼요.</p>
          <div className="pack-opts">
            <span className="us-seg" role="radiogroup" aria-label="얼마나 안 했는지">
              {MONTHS.map(([m, label]) => (
                <button key={m} role="radio" aria-checked={months === m} className={months === m ? "on" : ""} onClick={() => setMonths(m)}>
                  {label} 넘게
                </button>
              ))}
            </span>
            {unknowns > 0 && (
              <label className="check">
                <input type="checkbox" checked={unknown} onChange={(e) => setUnknown(e.target.checked)} />
                언제 했는지 모르는 게임도 보기 ({unknowns.toLocaleString()}개)
              </label>
            )}
          </div>
          {rows.length ? (
            <div className="candidate-list" role="table" aria-label="압축 보관하면 좋은 게임" {...pick}>
              <div className="table-inner">
                <div className="candidate head" role="row" style={grid}>
                  <input type="checkbox" title="모두 선택 / 모두 해제" checked={rows.every((c) => sel.has(c.app.id))} onChange={(e) => set(rows.map((c) => c.app.id), e.target.checked)} />
                  <HeaderCell label="게임" sortKey="name" sort={sort} onSort={(k) => setSort((s) => nextSort(s, k))} index={0} onResizeStart={startResize} />
                  <HeaderCell label="용량" sortKey="size" sort={sort} onSort={(k) => setSort((s) => nextSort(s, k, true))} index={1} onResizeStart={startResize} align="right" />
                  <HeaderCell label="마지막으로 한 때" sortKey="last" sort={sort} onSort={(k) => setSort((s) => nextSort(s, k))} index={2} onResizeStart={startResize} />
                  <HeaderCell label="추천 이유" sortKey="why" sort={sort} onSort={(k) => setSort((s) => nextSort(s, k))} index={3} onResizeStart={startResize} />
                </div>
                {rows.map((c) => (
                  <div key={c.app.id} role="row" tabIndex={0} data-pick={c.app.id} aria-selected={sel.has(c.app.id)} style={grid} className={"candidate" + (sel.has(c.app.id) ? " picked" : "")} title={c.game.path}>
                    <input type="checkbox" tabIndex={-1} aria-label={c.app.name} checked={sel.has(c.app.id)} onChange={(e) => set([c.app.id], e.target.checked)} />
                    <span className="unsure-name">{c.app.name}</span>
                    <span className="candidate-num">{fmtSize(c.size)}</span>
                    <span className="bj-keep" title={c.last ? dayText(c.last, true) : "플레이 기록도 세이브도 없어요"}>
                      {c.last ? agoText(c.last, now) : "모름"}
                    </span>
                    <span className="muted">{why(c)}</span>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="empty slim">{unknowns ? "이 기간에 맞는 게임이 없어요. 기간을 줄이거나 '언제 했는지 모르는 게임도 보기'를 켜 보세요." : "지금은 추천할 게임이 없어요."}</div>
          )}
          <p className="muted pack-note">마지막으로 한 때는 플레이 기록·마지막 세이브·모아에서 켠 때 가운데 가장 나중 것이에요. '하는 중'과 '하고 싶은 것'으로 분류한 게임은 빠져요.</p>
          {picked.length > 0 && <ArchiveOptions dir={dir} free={free} onPick={() => void pickDir()} backup={backup} onBackup={setBackup} after={list.archive_after ? after : undefined} onAfter={setAfter} />}
          {picked.length > 0 && free >= 0 && free < size && <p className="game-why">압축본 둘 곳의 남은 공간이 고른 게임보다 작아요. 압축하면 줄지만, 모자라면 그 게임은 건너뛰고 알려 줘요.</p>}
          <div className="modal-actions">
            <span className="muted">{picked.length ? `${picked.length.toLocaleString()}개 · ${fmtSize(size)}` : ""}</span>
            <button className="btn ghost" onClick={close}>
              닫기
            </button>
            <button className="btn primary" disabled={!picked.length || !dir} onClick={() => void go()}>
              {picked.length ? `${picked.length.toLocaleString()}개 압축 보관` : "압축 보관"}
            </button>
          </div>
        </>
      )}
      {phase.kind === "run" && (
        <>
          <p>
            <b>
              {phase.at} / {phase.total}
            </b>{" "}
            · {phase.name}
          </p>
          <p className="muted">{phase.p.text}</p>
          <div className="bj-progress">
            <div className={"bj-progress-bar" + (phase.p.total ? "" : " busy")} style={phase.p.total ? { width: `${Math.min(100, (phase.p.done / phase.p.total) * 100)}%` } : undefined} />
          </div>
          <div className="modal-actions">
            {phase.at < phase.total && (
              <button
                className="btn ghost"
                disabled={phase.last}
                onClick={() => {
                  enough.current = true;
                  setPhase({ ...phase, last: true });
                }}
              >
                {phase.last ? "이 게임까지만 하고 멈춰요" : "이 게임까지만 하기"}
              </button>
            )}
            <button className="btn ghost" disabled={!phase.job} onClick={stop} title="지금 하는 게임을 멈추고 만들다 만 압축본만 지워요. 게임 폴더는 그대로예요">
              중지
            </button>
          </div>
        </>
      )}
      {phase.kind === "done" && (
        <>
          <div className={"bj-result" + (phase.failed.length ? " warn" : "")}>
            <p>
              {phase.ok.length ? (
                <>
                  <b>게임 {phase.ok.length.toLocaleString()}개를 압축 보관했어요.</b> {fmtSize(phase.ok.reduce((a, x) => a + x.size, 0))} → {fmtSize(phase.ok.reduce((a, x) => a + x.packed, 0))}
                </>
              ) : (
                "압축 보관한 게임이 없어요."
              )}
            </p>
            {phase.ok.length > 0 && <p className="muted">{after === "bin" && list.archive_after ? "원래 게임 폴더는 윈도우 휴지통에 있어요. 휴지통을 비우면 빈 공간이 늘어요." : "원래 게임 폴더는 보관함에 있어요. [방주] 탭 [기록]에서 되돌리거나 휴지통으로 보낼 수 있어요."}</p>}
            {(phase.failed.length > 0 || phase.ok.some((x) => x.kept)) && (
              <ul>
                {phase.failed.map((x) => (
                  <li key={x.name}>
                    {x.name} — {x.why}
                  </li>
                ))}
                {phase.ok
                  .filter((x) => x.kept)
                  .map((x) => (
                    <li key={x.name}>
                      {x.name} — {x.kept}
                    </li>
                  ))}
              </ul>
            )}
            {phase.left > 0 && <p className="muted">남은 {phase.left.toLocaleString()}개는 하지 않았어요.</p>}
          </div>
          <div className="modal-actions">
            <button className="btn primary" autoFocus onClick={close}>
              확인
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}
