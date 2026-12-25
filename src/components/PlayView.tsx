// 0.12.0: 플레이 기록 — 모아에서 켠 게임을 언제 얼마나 했는지 (주 · 월 · 년 · 전체).
// 위: 기간과 합계, 막대그래프(날마다·달마다). 막대를 누르면 그날만, 해에서 달을 누르면 그 달로.
// 아래: 게임마다(시간·횟수·마지막·분류) 또는 한 번씩. 계산은 모두 lib/plays.ts.
// 끌어서 여러 줄을 고르는 것은 한꺼번에 분류하려고. 여기에는 지울 것이 없어서 Delete 키는 쓰지 않는다.

import { useCallback, useEffect, useMemo, useState } from "react";
import type { Api } from "../lib/api";
import { setMany, useDragPick } from "../lib/dragPick";
import { agoText, barSecs, byGame, dayText, fmtPlay, MARK_LABEL, nameOfPlay, ownersOf, periodOf, slicesIn, ticksFor, type Bar, type GamePlay, type PeriodKind, type PlayIndex, type Slice } from "../lib/plays";
import type { AppView, BangjuGame, GameMark, Play, PlayLog } from "../lib/types";
import { AppIcon } from "./AppIcon";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { markItems, timesText } from "./GameMarks";
import { ChevronIcon } from "./Icons";
import { compare, HeaderCell, nextSort, useColumnWidths, type Sort } from "./Table";

const KINDS: [PeriodKind, string][] = [
  ["week", "주"],
  ["month", "월"],
  ["year", "년"],
  ["all", "전체"],
];
const PREV: Record<PeriodKind, [string, string]> = { week: ["지난주", "그 전 주"], month: ["지난달", "그 전 달"], year: ["작년", "그 전 해"], all: ["", ""] };
const ROWS = 200;

type GameKey = "name" | "secs" | "count" | "last" | "mark";
type OneKey = "when" | "name" | "secs";
/** 켜 있는 동안 기억하는 것 — 다른 탭에 갔다 와도 그대로 */
const kept: { kind: PeriodKind; back: number; by: "game" | "one" } = { kind: "month", back: 0, by: "game" };

interface Props {
  api: Api;
  log: PlayLog | null;
  idx: PlayIndex;
  apps: AppView[];
  gameOf: (a: AppView) => BangjuGame | undefined;
  /** 설정 → 플레이 시간 적기 */
  on: boolean;
  onTurnOn: () => void;
  onBack: () => void;
  onLaunch: (a: AppView) => void;
  onInfo: (a: AppView) => void;
  onMark: (items: { keys: string[]; name: string }[], mark: GameMark | "") => void;
}

export function PlayView({ api, log, idx, apps, gameOf, on, onTurnOn, onBack, onLaunch, onInfo, onMark }: Props) {
  const [kind, setKind] = useState(kept.kind);
  const [back, setBack] = useState(kept.back);
  const [by, setBy] = useState(kept.by);
  const [bar, setBar] = useState<number | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [menu, setMenu] = useState<{ x: number; y: number; title: string; items: MenuItem[] } | null>(null);
  const [gSort, setGSort] = useState<Sort<GameKey>>({ key: "secs", desc: true });
  const [oSort, setOSort] = useState<Sort<OneKey>>({ key: "when", desc: true });
  const [more, setMore] = useState(ROWS);
  const wide = Math.max(0, window.innerWidth - 810);
  const games = useColumnWidths([230 + wide * 0.6, 190 + wide * 0.4, 56, 96, 100]);
  const ones = useColumnWidths([250, 280 + wide, 110]);
  useEffect(() => {
    Object.assign(kept, { kind, back, by });
  }, [kind, back, by]);

  const now = useMemo(() => Date.now(), [log]); // 새로 읽을 때마다
  const first = useMemo(() => idx.plays.reduce((a, p) => Math.min(a, p.start), now), [idx, now]);
  const period = useMemo(() => periodOf(kind, back, now, first), [kind, back, now, first]);
  const slices = useMemo(() => slicesIn(idx.plays, period.from, period.to), [idx, period]);
  const bars = useMemo(() => barSecs(slices, period.bars), [slices, period]);
  const total = bars.reduce((a, b) => a + b, 0);
  const at = bar !== null ? period.bars[bar] : undefined;
  const chosen = useMemo(() => (at ? slices.filter((s) => s.day >= at.from && s.day < at.to) : slices), [slices, at]);
  const owner = useMemo(() => ownersOf(idx, apps, gameOf), [idx, apps, gameOf]);
  const rows = useMemo(() => byGame(chosen, idx, owner, gameOf, log), [chosen, idx, owner, gameOf, log]);
  const nameOf = useCallback((p: Play) => nameOfPlay(idx, owner, p), [idx, owner]);
  const before = useMemo(() => {
    if (kind === "all" || period.from <= first) return 0;
    const p = periodOf(kind, back + 1, now, first);
    return slicesIn(idx.plays, p.from, p.to).reduce((a, s) => a + s.secs, 0);
  }, [kind, back, now, first, idx, period.from]);

  // 기간을 바꾸면 고른 날과 고른 줄은 풀린다
  useEffect(() => {
    setBar(null);
    setMore(ROWS);
  }, [kind, back]);
  useEffect(() => {
    setPicked((s) => (s.size ? new Set() : s));
  }, [kind, back, by, bar]);

  const canBack = kind !== "all" && period.from > first;
  const days = Math.max(1, Math.ceil((Math.min(now, period.to) - Math.max(period.from, new Date(first).setHours(0, 0, 0, 0))) / 86_400_000));
  const step = (n: number) => setBack((b) => Math.max(0, b + n));

  useEffect(() => {
    const mouse = (e: MouseEvent) => {
      if (e.button !== 3 || document.querySelector(".modal-backdrop, .menu-backdrop")) return; // 마우스 뒤로 버튼
      e.preventDefault();
      onBack();
    };
    window.addEventListener("mouseup", mouse);
    return () => window.removeEventListener("mouseup", mouse);
  }, [onBack]);

  const sortedRows = useMemo(() => {
    const val = (r: GamePlay) => (gSort.key === "name" ? r.name : gSort.key === "mark" ? (r.mark ? MARK_LABEL[r.mark] : "힣") : gSort.key === "count" ? r.count : gSort.key === "last" ? r.last : r.secs);
    const out = [...rows].sort((a, b) => compare(val(a), val(b)) || compare(b.secs, a.secs));
    return gSort.desc ? out.reverse() : out;
  }, [rows, gSort]);
  const plays = useMemo(() => {
    const list = [...new Set(chosen.map((s) => s.play))];
    const val = (p: Play) => (oSort.key === "name" ? nameOf(p) : oSort.key === "secs" ? p.secs : p.start);
    const out = list.sort((a, b) => compare(val(a), val(b)) || a.start - b.start);
    return oSort.desc ? out.reverse() : out;
  }, [chosen, oSort, nameOf]);

  const pick = useDragPick({ isOn: (k) => picked.has(k), set: (keys, v) => setPicked((s) => setMany(s, keys, v)) });
  const pickedRows = rows.filter((r) => picked.has(r.key));
  const allOn = rows.length > 0 && rows.every((r) => picked.has(r.key));
  const top = Math.max(1, ...rows.map((r) => r.secs));

  const markMenu = (list: GamePlay[]) => {
    const same = list.every((r) => r.mark === list[0].mark) ? list[0].mark : null;
    return markItems(same ?? "", (m) => onMark(list, m)).map((it) => (same === null ? { ...it, checked: false } : it));
  };
  const rowMenu = (e: { preventDefault(): void; clientX: number; clientY: number }, r: GamePlay) => {
    e.preventDefault();
    const list = picked.has(r.key) && pickedRows.length > 1 ? pickedRows : [r];
    const items: MenuItem[] = [];
    if (list.length === 1 && r.app) {
      const a = r.app;
      items.push({ label: r.game?.state === "archived" ? "풀고 켜기" : "실행", onClick: () => onLaunch(a) }, { label: "게임 정보…", onClick: () => onInfo(a) });
    }
    items.push({ label: list.length > 1 ? `선택한 ${list.length}개 분류` : "분류", children: markMenu(list), separatorBefore: items.length > 0 });
    setMenu({ x: e.clientX, y: e.clientY, title: list.length > 1 ? `게임 ${list.length}개` : r.name, items });
  };

  const gGrid = { gridTemplateColumns: `28px ${games.widths.map((w) => w + "px").join(" ")}` };
  const oGrid = { gridTemplateColumns: ones.widths.map((w) => w + "px").join(" ") };
  const onG = (k: GameKey) => setGSort((s) => nextSort(s, k, k !== "name" && k !== "mark"));
  const onO = (k: OneKey) => setOSort((s) => nextSort(s, k, k !== "name"));
  const empty = !idx.plays.length;

  return (
    <div className="bangju us pv">
      <div className="bj-hist-top">
        <button className="btn small ghost" onClick={onBack} title="게임 탭으로">
          ← 게임
        </button>
        <div className="section-title bj-hist-title">플레이 기록</div>
      </div>
      {!on && (
        <div className="fv-warn">
          플레이 시간 적기가 꺼져 있어요. 켜야 앞으로 하는 게임이 여기에 쌓여요.
          <span className="fv-acts">
            <button className="btn small primary" onClick={onTurnOn}>
              켜기
            </button>
          </span>
        </div>
      )}
      {empty ? (
        <div className="empty">
          아직 적힌 플레이 시간이 없어요.
          <br />
          <span className="muted">모아에서 게임을 켜면 켜져 있는 동안 세서 여기에 보여 줘요. 1분이 안 되는 것과 PC가 잠든 시간은 빼요.</span>
        </div>
      ) : (
        <>
          <div className="pv-bar">
            <div className="us-seg" role="radiogroup" aria-label="기간">
              {KINDS.map(([k, label]) => (
                <button
                  key={k}
                  role="radio"
                  aria-checked={kind === k}
                  className={kind === k ? "on" : ""}
                  onClick={() => {
                    setKind(k);
                    setBack(0);
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
            <span className="us-nav">
              <button className="icon-btn small" onClick={() => step(1)} disabled={!canBack} aria-label="앞 기간" title="앞 기간">
                <ChevronIcon width={14} height={14} style={{ transform: "rotate(180deg)" }} />
              </button>
              <b>{period.title}</b>
              <button className="icon-btn small" onClick={() => step(-1)} disabled={!back} aria-label="다음 기간" title="다음 기간">
                <ChevronIcon width={14} height={14} />
              </button>
            </span>
          </div>
          <div className="us-head pv-head">
            <div className="pv-sum">
              <b className="us-total">{fmtPlay(total)}</b>
              <span className="muted">
                {total > 0 && (
                  <>
                    게임 {nameCount(slices, idx)}개 · {new Set(slices.map((s) => s.play)).size.toLocaleString()}번 · 하루 평균 {fmtPlay(total / days)}
                  </>
                )}
                {before > 0 && ` · ${PREV[kind][back ? 1 : 0]} ${fmtPlay(before)}`}
              </span>
            </div>
            <PlayChart
              bars={period.bars}
              secs={bars}
              slices={slices}
              nameOf={(s) => nameOf(s.play)}
              on={bar}
              now={now}
              hint={kind === "year" ? "누르면 그 달을 보여요" : kind === "all" ? "" : "누르면 그날 한 것만 보여요"}
              onBar={(i) => {
                if (kind === "all") return;
                if (kind === "year") {
                  const d = new Date(period.bars[i].from);
                  const n = new Date(now);
                  setKind("month");
                  setBack((n.getFullYear() - d.getFullYear()) * 12 + n.getMonth() - d.getMonth());
                } else setBar((b) => (b === i ? null : i));
              }}
            />
          </div>

          <div className="us-modes">
            <div className="us-seg" role="radiogroup" aria-label="보기">
              <button role="radio" aria-checked={by === "game"} className={by === "game" ? "on" : ""} onClick={() => setBy("game")}>
                게임별
              </button>
              <button role="radio" aria-checked={by === "one"} className={by === "one" ? "on" : ""} onClick={() => setBy("one")}>
                한 번씩
              </button>
            </div>
            {at && (
              <span>
                <b>{at.title}</b>에 한 것만 보고 있어요{" "}
                <button className="link-btn inline" onClick={() => setBar(null)}>
                  모두 보기
                </button>
              </span>
            )}
          </div>

          {!rows.length ? (
            <div className="empty">{at ? "이날은 한 게임이 없어요." : "이 기간에는 한 게임이 없어요."}</div>
          ) : by === "game" ? (
            <div className="candidate-list us-list pv-list" role="table" aria-label="게임별 플레이 시간" {...pick}>
              <div className="table-inner">
                <div className="candidate head" role="row" style={gGrid}>
                  <input type="checkbox" checked={allOn} title="모두 선택 / 모두 해제" onChange={() => setPicked(allOn ? new Set() : new Set(rows.map((r) => r.key)))} />
                  <HeaderCell label="게임" sortKey="name" sort={gSort} onSort={onG} index={0} onResizeStart={games.startResize} />
                  <HeaderCell label="플레이 시간" sortKey="secs" sort={gSort} onSort={onG} index={1} onResizeStart={games.startResize} />
                  <HeaderCell label="횟수" sortKey="count" sort={gSort} onSort={onG} index={2} onResizeStart={games.startResize} align="right" />
                  <HeaderCell label="마지막" sortKey="last" sort={gSort} onSort={onG} index={3} onResizeStart={games.startResize} />
                  <HeaderCell label="분류" sortKey="mark" sort={gSort} onSort={onG} index={4} onResizeStart={games.startResize} />
                </div>
                {sortedRows.map((r) => (
                  <div
                    key={r.key}
                    role="row"
                    data-pick={r.key}
                    tabIndex={0}
                    aria-selected={picked.has(r.key)}
                    style={gGrid}
                    className={"candidate us-row dir" + (picked.has(r.key) ? " picked" : "")}
                    title={r.app ? `${r.name}\n누르면 게임 정보` : `${r.name}\n지금은 모아 목록에 없는 게임이에요`}
                    onClick={() => r.app && onInfo(r.app)}
                    onContextMenu={(e) => rowMenu(e, r)}
                    onKeyDown={(e) => {
                      if (e.key !== "Enter" || e.target !== e.currentTarget || !r.app) return;
                      e.preventDefault();
                      e.stopPropagation();
                      onInfo(r.app);
                    }}
                  >
                    <input type="checkbox" tabIndex={-1} aria-label={`${r.name} 선택`} checked={picked.has(r.key)} onClick={(e) => e.stopPropagation()} onChange={(e) => setPicked((s) => setMany(s, [r.key], e.target.checked))} />
                    <span className="pv-name">
                      <span className="pv-icon">{r.app ? <AppIcon app={r.app} iconUrl={api.iconUrl} /> : null}</span>
                      <span className={r.app ? "" : "muted"}>{r.name}</span>
                      {r.live && <em className="us-badge small pv-live">실행 중</em>}
                    </span>
                    <span className="pv-time">
                      <span className="pc-track">
                        <span className="pc-fill" style={{ width: `${Math.max(2, (r.secs / top) * 100)}%` }} />
                      </span>
                      <span>{fmtPlay(r.secs)}</span>
                    </span>
                    <span className="candidate-num">{r.count.toLocaleString()}번</span>
                    <span className="bj-keep" title={dayText(r.last, true)}>
                      {agoText(r.last, now)}
                    </span>
                    <span className="muted">{r.mark ? MARK_LABEL[r.mark] : ""}</span>
                  </div>
                ))}
              </div>
            </div>
          ) : (
            <div className="candidate-list us-list pv-list" role="table" aria-label="한 번씩 한 것">
              <div className="table-inner">
                <div className="candidate head" role="row" style={oGrid}>
                  <HeaderCell label="언제" sortKey="when" sort={oSort} onSort={onO} index={0} onResizeStart={ones.startResize} />
                  <HeaderCell label="게임" sortKey="name" sort={oSort} onSort={onO} index={1} onResizeStart={ones.startResize} />
                  <HeaderCell label="플레이 시간" sortKey="secs" sort={oSort} onSort={onO} index={2} onResizeStart={ones.startResize} align="right" />
                </div>
                {plays.slice(0, more).map((p) => (
                  <div key={p.start + p.game} role="row" className="candidate" style={oGrid}>
                    <span>
                      {dayText(p.start, kind === "all")} <span className="muted">{timesText(p)}</span>
                    </span>
                    <span className="pv-ell">{nameOf(p)}</span>
                    <span className="candidate-num">{fmtPlay(p.secs)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
          {by === "one" && plays.length > more && (
            <div className="fv-more">
              <button className="btn small" onClick={() => setMore((n) => n + ROWS)}>
                {Math.min(ROWS, plays.length - more).toLocaleString()}개 더 보기
              </button>
            </div>
          )}

          {by === "game" && pickedRows.length > 0 && (
            <div className="us-pickbar" role="status">
              <span>
                <b>{pickedRows.length}개</b> 선택 · <b>{fmtPlay(pickedRows.reduce((a, r) => a + r.secs, 0))}</b>
              </span>
              <button className="btn small ghost" onClick={() => setPicked(new Set())}>
                선택 해제
              </button>
              <button
                className="btn small primary"
                onClick={(e) => {
                  const r = e.currentTarget.getBoundingClientRect();
                  setMenu({ x: r.left, y: r.top - 8, title: `게임 ${pickedRows.length}개`, items: markMenu(pickedRows) });
                }}
              >
                분류하기…
              </button>
            </div>
          )}
          <div className="bj-hist-foot muted">모아에서 켠 게임만 세요. 게임을 누르면 게임 정보가 열리고, 오른쪽 클릭하면 분류할 수 있어요. 처음 적은 날: {dayText(first, true)}</div>
        </>
      )}
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    </div>
  );
}

const nameCount = (slices: Slice[], idx: PlayIndex) => new Set(slices.map((s) => idx.at.get(s.play.game))).size.toLocaleString();

/** 막대그래프 하나 (한 가지 색). 막대 칸 전체가 누르는 자리이고, 올리면 그날 많이 한 게임까지 보인다. */
function PlayChart({ bars, secs, slices, nameOf, on, now, hint, onBar }: { bars: Bar[]; secs: number[]; slices: Slice[]; nameOf: (s: Slice) => string; on: number | null; now: number; hint: string; onBar: (i: number) => void }) {
  const [tip, setTip] = useState<number | null>(null);
  const ticks = ticksFor(Math.max(0, ...secs));
  const max = ticks[ticks.length - 1];
  const most = (i: number) => {
    const m = new Map<string, number>();
    for (const s of slices) if (s.day >= bars[i].from && s.day < bars[i].to) m.set(nameOf(s), (m.get(nameOf(s)) ?? 0) + s.secs);
    return [...m].sort((a, b) => b[1] - a[1]);
  };
  const list = tip === null ? [] : most(tip);
  return (
    <div className="pv-chart" role="group" aria-label="플레이 시간 막대그래프" onMouseLeave={() => setTip(null)}>
      <div className="pv-grid" aria-hidden="true">
        {ticks.map((t) => (
          <span key={t} style={{ bottom: `${(t / max) * 100}%` }}>
            <em>{fmtPlay(t)}</em>
          </span>
        ))}
      </div>
      <div className="pv-bars">
        {bars.map((b, i) => (
          <button
            key={b.from}
            className={"pv-col" + (on === i ? " on" : on !== null ? " dim" : "") + (b.from > now ? " later" : "")}
            aria-label={`${b.title} ${fmtPlay(secs[i])}`}
            aria-pressed={on === i}
            onMouseEnter={() => setTip(i)}
            onFocus={() => setTip(i)}
            onBlur={() => setTip(null)}
            onClick={() => onBar(i)}
          >
            <span className="pv-fill" style={{ height: secs[i] ? `max(2px, ${(secs[i] / max) * 100}%)` : 0 }} />
            <span className="pv-label">{b.label}</span>
          </button>
        ))}
      </div>
      {tip !== null && bars[tip] && (
        <div className="pv-tip" role="status" style={tip < bars.length / 2 ? { left: `calc(54px + (100% - 54px) * ${(tip + 1) / bars.length})` } : { right: `calc((100% - 54px) * ${1 - tip / bars.length})` }}>
          <b>{bars[tip].title}</b>
          <div>{secs[tip] ? fmtPlay(secs[tip]) : "안 함"}</div>
          {list.slice(0, 4).map(([n, s]) => (
            <div key={n} className="pv-tip-row muted">
              <span>{n}</span>
              <span>{fmtPlay(s)}</span>
            </div>
          ))}
          {list.length > 4 && <div className="muted">그 밖 {list.length - 4}개</div>}
          {hint && secs[tip] > 0 && <div className="muted pv-tip-hint">{hint}</div>}
        </div>
      )}
    </div>
  );
}
