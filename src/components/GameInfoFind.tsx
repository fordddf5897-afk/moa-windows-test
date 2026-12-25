// 0.5.0 (방주 1.6.0 games.info.*): 인터넷에서 게임 정보 찾기 — 묻고 보여 주기만, 일은 방주가 한다.
// - InfoSetupDialog: 켜기 전에 무엇이 나가는지 보여 주고 고르게 한다 (기본 꺼짐, confirmed 는 여기서 누른 뒤에만)
// - InfoPickDialog: 후보에서 고르기 · 번호나 주소로 · 브라우저로 검색 · 내 그림을 표지로
// - WorkInfo: 게임 정보 창 안의 표지·원래 제목·만든 곳·장르
// - InfoStateBar·InfoLogDialog (0.6.0): 찾음 / 확인해 주세요 / 정보 없음으로 골라 보기, 찾은 기록
// - gameChoices: 나눠 보기 · 표지 · 이름 밑에 (ViewBar 한 줄, 0.15.0) / GenreBar: 장르 고르기
// 모아는 인터넷에 직접 묻지 않는다. 브라우저 검색은 주소만 열고 결과를 읽지 않는다.

import { useEffect, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { GROUP_LABEL, infoKind, infoStateText, SUB_LABEL, workNumber, type InfoFilter } from "../lib/bangjuGames";
import type { AppView, BangjuGame, GameCandidate, GameCover, GameGroup, GameInfoSummary, GameSub } from "../lib/types";
import { compare, HeaderCell, nextSort, useColumnWidths, type Sort } from "./Table";
import { useBangjuJob } from "./GameTools";
import { Modal } from "./Modal";
import type { ViewChoice } from "./ViewBar";

const SITE: Record<string, string> = { dlsite: "DLsite", steam: "Steam", vndb: "VNDB", own: "내 그림" };
const AGE: Record<string, string> = { all: "전체 이용가", "15": "15세", "18": "성인" };
const SURE: Record<string, string> = { number: "번호로 찾음", title: "제목으로 찾음 — 맞는지 봐 주세요", person: "직접 고름" };

// ---------------------------------------------------------------- 켜고 끄기
export function InfoSetupDialog({
  info,
  onSave,
  onClose,
}: {
  info: GameInfoSummary;
  onSave: (v: { on: boolean; adult: boolean; cover: boolean; folder?: boolean }) => void;
  onClose: () => void;
}) {
  const [on, setOn] = useState(true);
  const [cover, setCover] = useState(info.cover);
  const [adult, setAdult] = useState(info.adult);
  const [folder, setFolder] = useState(!!info.folder);
  const yes = useRef<HTMLButtonElement>(null);
  useEffect(() => yes.current?.focus(), []);
  return (
    <Modal label="인터넷에서 게임 정보 찾기" className="game-setup" onClose={onClose}>
      <h3>인터넷에서 게임 정보 찾기</h3>
      <p>게임의 원래 제목·만든 곳·장르·나온 날·표지를 방주가 찾아와요.</p>
      <ul className="plain-list">
        <li>
          <b>묻는 곳</b> DLsite · Steam · VNDB 세 곳뿐이에요
        </li>
        <li>
          <b>나가는 것</b> 작품 번호(RJ…)나 제목뿐이에요. 폴더 경로·파일 목록은 보내지 않아요
        </li>
        <li>
          <b>언제</b> [정보 찾기]를 누를 때만요. 자동으로 묻지 않아요
        </li>
        <li>
          <b>받는 것</b> 글과 표지 그림뿐이에요. 게임 파일은 건드리지 않아요
        </li>
      </ul>
      {info.on && (
        <label className="check">
          <input type="checkbox" checked={on} onChange={(e) => setOn(e.target.checked)} />
          켜기
        </label>
      )}
      <label className="check">
        <input type="checkbox" checked={cover} onChange={(e) => setCover(e.target.checked)} />
        표지 그림도 받기
      </label>
      <label className="check">
        <input type="checkbox" checked={adult} onChange={(e) => setAdult(e.target.checked)} />
        <span>
          성인 작품 정보도 받기 (19세 이상이에요) <span className="muted">— 끄면 성인 작품은 건너뛰어요</span>
        </span>
      </label>
      {info.folder !== undefined && (
        <label className="check">
          <input type="checkbox" checked={folder} onChange={(e) => setFolder(e.target.checked)} />
          <span>
            표지를 윈도우 탐색기의 폴더 그림으로도 쓰기{" "}
            <span className="muted">
              — 게임 폴더마다 숨김 파일(desktop.ini) 하나를 넣어요. 끄고 저장하면 원래대로 돌려놓고, 이미 다른 그림을 정해 둔 폴더는 건드리지 않아요
            </span>
          </span>
        </label>
      )}
      <div className="modal-actions">
        <button className="btn ghost" onClick={onClose}>
          취소
        </button>
        <button ref={yes} className="btn primary" onClick={() => onSave({ on: info.on ? on : true, adult, cover, ...(info.folder !== undefined ? { folder } : {}) })}>
          {info.on ? "저장" : "켜기"}
        </button>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- 작품 고르기
type CandKey = "title" | "maker" | "date" | "site";

export function InfoPickDialog({
  api,
  game,
  onClose,
  onToast,
}: {
  api: Api;
  game: BangjuGame;
  onClose: () => void;
  onToast: (m: string) => void;
}) {
  const run = useBangjuJob(api);
  const [q, setQ] = useState(game.name);
  const [list, setList] = useState<GameCandidate[]>(game.candidates ?? []);
  const [picked, setPicked] = useState<GameCandidate | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [sort, setSort] = useState<Sort<CandKey>>({ key: null, desc: false });
  const { widths, startResize } = useColumnWidths([250, 130, 84, 66]);
  const alive = useRef(true);
  const job = useRef<string | null>(null);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      if (job.current) void api.bangjuCall("job.cancel", { job: job.current }).catch(() => {}); // 닫으면 찾던 것도 그만
    };
  }, [api]);
  const cols = { gridTemplateColumns: widths.map((w) => `${w}px`).join(" ") };
  const value = (c: GameCandidate, k: CandKey) => (k === "site" ? SITE[c.site] ?? c.site : c[k] ?? "");
  const rows = sort.key ? [...list].sort((a, b) => compare(value(a, sort.key!), value(b, sort.key!)) * (sort.desc ? -1 : 1)) : list;
  const text =
    note ||
    (list.length
      ? `후보 ${list.length}개예요. 두 번 눌러도 골라져요.`
      : "후보가 없어요. 제목을 고쳐서 찾거나, 브라우저로 찾은 뒤 그 주소를 위 칸에 붙여 넣어 주세요.");

  const order = async (cmd: string, args: Record<string, unknown>) => {
    setBusy(true);
    setNote(cmd === "games.info.search" ? "찾는 중이에요… (사이트마다 몇 초씩 걸려요)" : "작품 정보를 받는 중이에요…");
    try {
      const ev = await run(cmd, args, () => {}, (id) => (job.current = id));
      if (ev.event === "job.failed") throw ev.error?.message ?? "하지 못했어요.";
      return ev.result as Record<string, unknown>;
    } finally {
      job.current = null;
      if (alive.current) setBusy(false);
    }
  };
  const search = async () => {
    if (busy) return;
    try {
      const r = await order("games.info.search", { path: game.path, q: q.trim() });
      if (!alive.current) return;
      setList((r.candidates as GameCandidate[]) ?? []);
      setPicked(null);
      setNote(((r.blocked as string[]) ?? []).join(" · "));
    } catch (e) {
      if (alive.current) setNote(errorText(e));
    }
  };
  const take = async (c: GameCandidate | null) => {
    if (!c || busy) return;
    try {
      await order("games.info.set", { path: game.path, site: c.site, id: c.id });
      onToast(`'${game.name}'의 작품을 정했어요`);
      onClose();
    } catch (e) {
      if (alive.current) setNote(errorText(e));
    }
  };
  const ownCover = async () => {
    try {
      const image = await api.pickImage();
      if (!image) return;
      await api.bangjuCall("games.info.cover", { path: game.path, image });
      onToast(`'${game.name}'의 표지를 바꿨어요`);
      onClose();
    } catch (e) {
      setNote(errorText(e));
    }
  };
  const open = (url: string) => void api.openUrl(url).catch((e) => onToast(errorText(e)));

  return (
    <Modal label="작품 고르기" className="wide game-pick" onClose={onClose}>
      <h3>작품 고르기 · {game.name}</h3>
      <p className="muted">제목을 고쳐서 다시 찾거나, 작품 번호(RJ…)·DLsite·Steam·VNDB 주소를 붙여 넣어도 돼요.</p>
      <form
        className="pick-find"
        onSubmit={(e) => {
          e.preventDefault();
          void search();
        }}
      >
        <input className="text-input" autoFocus value={q} onChange={(e) => setQ(e.target.value)} spellCheck={false} aria-label="찾을 제목" />
        <button className="btn" type="submit" disabled={busy}>
          찾기
        </button>
      </form>
      <div className="pick-table">
        <div className="tr head" style={cols}>
          {(
            [
              ["title", "제목"],
              ["maker", "만든 곳"],
              ["date", "나온 날"],
              ["site", "사이트"],
            ] as [CandKey, string][]
          ).map(([k, label], i) => (
            <HeaderCell key={k} label={label} sortKey={k} sort={sort} onSort={(key) => setSort((s) => nextSort(s, key))} index={i} onResizeStart={startResize} />
          ))}
        </div>
        <div className="pick-rows">
          {rows.map((c) => (
            <button
              type="button"
              key={c.site + c.id}
              className={"tr pick-row" + (picked === c ? " on" : "")}
              style={cols}
              title={`${c.title}\n${SITE[c.site] ?? c.site} ${c.id}`}
              onClick={() => setPicked(c)}
              onDoubleClick={() => void take(c)}
            >
              <span>{c.title}</span>
              <span>{c.maker}</span>
              <span>{c.date}</span>
              <span>{SITE[c.site] ?? c.site}</span>
            </button>
          ))}
        </div>
      </div>
      <p className="muted pick-note">{text}</p>
      {!!game.web?.length && (
        <div className="pick-web">
          <span className="muted">브라우저로 검색:</span>
          {game.web.map((w) => (
            <button key={w.lang} className="btn small" title="기본 브라우저로 검색 결과만 열어요. 모아와 방주는 그 내용을 읽지 않아요" onClick={() => open(w.url)}>
              {w.label}
            </button>
          ))}
        </div>
      )}
      <div className="modal-actions">
        <button className="btn ghost" style={{ marginRight: "auto" }} onClick={() => void ownCover()} disabled={busy}>
          내 그림을 표지로…
        </button>
        {picked?.url && (
          <button className="btn ghost" onClick={() => open(picked.url!)}>
            작품 페이지 보기
          </button>
        )}
        <button className="btn ghost" onClick={onClose}>
          닫기
        </button>
        <button className="btn primary" disabled={!picked || busy} onClick={() => void take(picked)}>
          이 작품으로
        </button>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- 게임 정보 창 안의 작품 정보
export function WorkInfo({
  api,
  game,
  on,
  coverMode,
  onFind,
  onPick,
  onSetup,
  onToast,
}: {
  api: Api;
  game: BangjuGame;
  /** 방주에서 정보 찾기를 켰는지 */
  on: boolean;
  coverMode: GameCover;
  onFind: () => void;
  onPick: () => void;
  onSetup: () => void;
  onToast: (m: string) => void;
}) {
  const [show, setShow] = useState(false); // 흐리게·끄기일 때 이 창에서만 잠깐 보기
  const run = useBangjuJob(api);
  const open = (url: string) => void api.openUrl(url).catch((e) => onToast(errorText(e)));
  const set = (what: "ok" | "clear") =>
    run("games.info.set", { path: game.path, [what]: true }, () => {})
      .then((ev) => {
        if (ev.event === "job.failed") onToast(ev.error?.message ?? "하지 못했어요.");
      })
      .catch((e) => onToast(errorText(e)));
  const i = game.info;
  if (!i) {
    const n = game.candidates?.length ?? 0;
    return (
      <div className="work-info none">
        {!on ? (
          <span>
            인터넷에서 원래 제목·만든 곳·표지를 찾아올 수 있어요.{" "}
            <button className="link-btn inline" onClick={onSetup}>
              켜기…
            </button>
          </span>
        ) : (
          <span>
            {game.info_state === "pick" ? `비슷한 작품이 ${n}개 있어요.` : game.info_state === "none" ? "작품을 찾지 못했어요." : "작품 정보를 아직 안 찾아봤어요."}{" "}
            <button className="link-btn inline" onClick={onFind}>
              찾기
            </button>
            <button className="link-btn inline" onClick={onPick}>
              직접 고르기…
            </button>
          </span>
        )}
        {!!game.web?.length && (
          <span className="muted">
            브라우저로 검색:{" "}
            {game.web.map((w) => (
              <button key={w.lang} className="link-btn inline" onClick={() => open(w.url)}>
                {w.label}
              </button>
            ))}
          </span>
        )}
        <LogLine game={game} />
      </div>
    );
  }
  const rows: [string, string][] = [
    ["원래 제목", i.title],
    ["만든 곳", i.maker],
    ["장르", i.genres.slice(0, 8).join(" · ")],
    ["나온 날", i.date],
    ["나이", AGE[i.age] ?? ""],
    ["찾은 곳", `${i.site_name} · ${SURE[i.sure] ?? ""}`],
  ];
  const number = workNumber(i);
  const veil = coverMode !== "show" && !show;
  return (
    <div className="work-info">
      {i.cover && (
        <button className={"work-cover" + (veil ? " veil" : "")} onClick={() => setShow((v) => !v)} title={coverMode === "show" ? undefined : show ? "가리기" : "눌러서 보기"}>
          {!(coverMode === "off" && veil) && <img src={api.iconUrl(i.cover)} alt="" draggable={false} />}
          {veil && <span>눌러서 보기</span>}
        </button>
      )}
      <div className="work-text">
        <table className="kv">
          <tbody>
            {rows
              .filter(([, v]) => v)
              .map(([k, v]) => (
                <tr key={k}>
                  <td>{k}</td>
                  <td>{v}</td>
                </tr>
              ))}
            {number && (
              <tr>
                <td>작품 번호</td>
                <td>
                  <span className="selectable">{number}</span> <CopyButton text={i.id} what="번호" onToast={onToast} />
                </td>
              </tr>
            )}
            {i.url && (
              <tr>
                <td>작품 주소</td>
                <td>
                  <button className="link-btn inline url" onClick={() => open(i.url)} title="기본 브라우저로 열기">
                    {i.url}
                  </button>{" "}
                  <CopyButton text={i.url} what="주소" onToast={onToast} />
                </td>
              </tr>
            )}
          </tbody>
        </table>
        <LogLine game={game} />
        <div className="work-links">
          {i.url && (
            <button className="link-btn inline" onClick={() => open(i.url)}>
              작품 페이지
            </button>
          )}
          {i.sure === "title" && (
            <button className="link-btn inline" onClick={() => void set("ok")}>
              맞아요
            </button>
          )}
          <button className="link-btn inline" onClick={() => void set("clear")}>
            아니에요
          </button>
          <button className="link-btn inline" onClick={onPick}>
            다른 작품 고르기…
          </button>
        </div>
      </div>
    </div>
  );
}

/** 언제, 어디에 무엇이라고 물어봤는지 (방주 1.7.0). */
function LogLine({ game }: { game: BangjuGame }) {
  const log = game.info_log;
  if (!log?.when) return null;
  return (
    <p className="muted log-line">
      찾은 기록 {log.when.replace("T", " ").slice(0, 16)} — {log.asked.length ? log.asked.join(" · ") : "물어본 말은 방주 1.7.0부터 적어요"}
    </p>
  );
}

function CopyButton({ text, what, onToast }: { text: string; what: string; onToast: (m: string) => void }) {
  return (
    <button
      className="btn tiny"
      onClick={() =>
        navigator.clipboard
          .writeText(text)
          .then(() => onToast(`${what}를 복사했어요: ${text}`))
          .catch(() => onToast("복사하지 못했어요"))
      }
    >
      복사
    </button>
  );
}

// ---------------------------------------------------------------- 0.6.0: 정보 상태로 골라 보기 · 찾은 기록
export type InfoCounts = Record<Exclude<InfoFilter, "">, number>;

const FILTER_TEXT: Record<Exclude<InfoFilter, "">, [string, string]> = {
  found: ["찾음", "작품 번호로 찾았거나 직접 고른 게임이에요. 그대로 두면 돼요"],
  maybe: ["확인해 주세요", "제목이 비슷해서 찾은 게임이에요. 맞는지 보고 게임 정보 창에서 [맞아요]나 [아니에요]를 눌러 주세요"],
  missing: ["정보 없음", "작품을 못 찾았거나 비슷한 후보만 있는 게임이에요. 오른쪽 클릭 → '작품 고르기 · 표지 바꾸기…'로 정할 수 있어요"],
};

/** 게임 탭 위 막대의 둘째 줄: 몇 개를 찾았는지 — 누르면 그 게임만 보인다. */
export function InfoStateBar({ counts, filter, onFilter, onLog }: { counts: InfoCounts; filter: InfoFilter; onFilter: (f: InfoFilter) => void; onLog: () => void }) {
  return (
    <div className="info-state">
      <span className="muted">작품 정보</span>
      {(Object.keys(FILTER_TEXT) as (keyof InfoCounts)[]).map((k) => (
        <button
          key={k}
          className={"sort-btn state-" + k + (filter === k ? " on" : "")}
          disabled={!counts[k] && filter !== k}
          title={FILTER_TEXT[k][1] + (filter === k ? "\n한 번 더 누르면 모두 보여요" : "\n누르면 이 게임만 보여요")}
          onClick={() => onFilter(filter === k ? "" : k)}
        >
          {FILTER_TEXT[k][0]} <b>{counts[k].toLocaleString()}</b>
        </button>
      ))}
      {filter && (
        <button className="link-btn inline" onClick={() => onFilter("")}>
          모두 보기
        </button>
      )}
      <button className="link-btn inline" onClick={onLog} title="게임마다 무엇을 찾았는지, 어디에 무엇이라고 물어봤는지">
        찾은 기록…
      </button>
    </div>
  );
}

type LogKey = "name" | "state" | "work" | "number" | "when";

/** 찾은 기록: 게임마다 상태·찾은 작품·번호·언제. 줄을 누르면 물어본 말이 아래에 나온다. */
export function InfoLogDialog({
  rows: all,
  filter,
  onPick,
  onInfo,
  onClose,
}: {
  rows: { app: AppView; game: BangjuGame }[];
  filter: InfoFilter;
  onPick: (app: AppView) => void;
  onInfo: (app: AppView) => void;
  onClose: () => void;
}) {
  const [f, setF] = useState<InfoFilter>(filter);
  const [sort, setSort] = useState<Sort<LogKey>>({ key: "state", desc: false });
  const [on, setOn] = useState<string | null>(null);
  const { widths, startResize } = useColumnWidths([168, 130, 166, 106, 104]);
  const cols = { gridTemplateColumns: widths.map((w) => `${w}px`).join(" ") };
  const order: Record<string, number> = { maybe: 0, pick: 1, none: 2, "": 3, found: 4 };
  const value = (r: { app: AppView; game: BangjuGame }, k: LogKey): string | number =>
    k === "name"
      ? r.app.name
      : k === "state"
        ? order[r.game.info_state ?? ""]
        : k === "work"
          ? (r.game.info?.title ?? "")
          : k === "number"
            ? workNumber(r.game.info) || r.game.code || ""
            : (r.game.info_log?.when ?? "");
  const rows = all
    .filter((r) => !f || infoKind(r.game) === f)
    .sort((a, b) => compare(value(a, sort.key!), value(b, sort.key!)) * (sort.desc ? -1 : 1) || a.app.name.localeCompare(b.app.name, "ko"));
  const cur = rows.find((r) => r.app.id === on);
  const count = (k: InfoFilter) => all.filter((r) => !k || infoKind(r.game) === k).length;
  return (
    <Modal label="찾은 기록" className="wide game-pick info-log" onClose={onClose}>
      <h3>찾은 기록</h3>
      <div className="sort-bar">
        {(["", "maybe", "missing", "found"] as InfoFilter[]).map((k) => (
          <button key={k} className={"sort-btn" + (f === k ? " on" : "")} onClick={() => setF(k)}>
            {k ? FILTER_TEXT[k][0] : "모두"} <span className="muted">{count(k)}</span>
          </button>
        ))}
      </div>
      <div className="pick-table">
        <div className="tr head" style={cols}>
          {(
            [
              ["name", "게임"],
              ["state", "상태"],
              ["work", "찾은 작품"],
              ["number", "작품 번호"],
              ["when", "언제"],
            ] as [LogKey, string][]
          ).map(([k, label], i) => (
            <HeaderCell key={k} label={label} sortKey={k} sort={sort} onSort={(key) => setSort((s) => nextSort(s, key, key === "when"))} index={i} onResizeStart={startResize} />
          ))}
        </div>
        <div className="pick-rows tall">
          {rows.map((r) => (
            <button
              type="button"
              key={r.app.id}
              className={"tr pick-row" + (on === r.app.id ? " on" : "")}
              style={cols}
              title={r.game.path}
              onClick={() => setOn(r.app.id)}
              onDoubleClick={() => onInfo(r.app)}
            >
              <span>{r.app.name}</span>
              <span className={"state-text " + infoKind(r.game)}>{infoStateText(r.game)}</span>
              <span>{r.game.info?.title}</span>
              <span>{workNumber(r.game.info) || r.game.code}</span>
              <span>{r.game.info_log?.when.replace("T", " ").slice(5, 16)}</span>
            </button>
          ))}
          {!rows.length && <p className="muted" style={{ padding: 12 }}>해당하는 게임이 없어요.</p>}
        </div>
      </div>
      {cur ? <LogLine game={cur.game} /> : <p className="muted log-line">줄을 누르면 어디에 무엇이라고 물어봤는지 나와요. 두 번 누르면 게임 정보를 열어요.</p>}
      <div className="modal-actions">
        <button className="btn ghost" style={{ marginRight: "auto" }} disabled={!cur} onClick={() => cur && onPick(cur.app)}>
          작품 고르기…
        </button>
        <button className="btn primary" onClick={onClose}>
          닫기
        </button>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- 게임 탭: 표지 보기 · 이름 밑 글 · 나눠 보기
const COVER_LABEL: Record<GameCover, string> = { show: "보기", blur: "흐리게", off: "끄기" };

/** 0.15.0: 한 줄 막대(ViewBar)에 넣을 것 — 나눠 보기 · 표지 · 이름 밑에. */
export function gameChoices({
  cover,
  sub,
  group,
  onCover,
  onSub,
  onGroup,
}: {
  cover: GameCover;
  sub: GameSub;
  group: GameGroup;
  onCover: (v: GameCover) => void;
  onSub: (v: GameSub) => void;
  onGroup: (v: GameGroup) => void;
}): ViewChoice[] {
  const pick = <K extends string>(label: string, title: string, names: Record<K, string>, now: K, set: (k: K) => void): ViewChoice => ({
    label,
    title,
    value: names[now],
    items: (Object.keys(names) as K[]).map((k) => ({ label: names[k], checked: k === now, onClick: () => set(k) })),
  });
  return [
    pick("나눠 보기", "게임을 묶음으로 나눠서 보여 줘요", GROUP_LABEL, group, onGroup),
    pick("표지", "게임 아이콘 대신 작품 표지를 보여 줄지", COVER_LABEL, cover, onCover),
    pick("이름 밑에", "게임 이름 밑에 작게 보여 줄 것", SUB_LABEL, sub, onSub),
  ];
}

/** '장르'로 나눠 볼 때 장르 고르기. */
export function GenreBar({ genres, genre, onGenre }: { genres: [string, number][]; genre: string; onGenre: (v: string) => void }) {
  const [all, setAll] = useState(false);
  const shown = all ? genres : genres.slice(0, 14);
  return (
    <div className="sort-bar genre-bar">
      <button className={"sort-btn" + (genre ? "" : " on")} onClick={() => onGenre("")}>
        모두
      </button>
      {shown.map(([g, n]) => (
        <button key={g} className={"sort-btn" + (g === genre ? " on" : "")} onClick={() => onGenre(g === genre ? "" : g)}>
          {g} <span className="muted">{n}</span>
        </button>
      ))}
      {genres.length > 14 && (
        <button className="link-btn inline" onClick={() => setAll((v) => !v)}>
          {all ? "줄이기" : `더 보기 (${genres.length - 14})`}
        </button>
      )}
      {!genres.length && <span className="muted">아직 장르 정보가 없어요. [정보 찾기]를 먼저 눌러 주세요.</span>}
    </div>
  );
}

/** 정보 찾기 결과 한 줄 (자세한 것은 게임 탭 위 '작품 정보' 줄과 [찾은 기록…]). */
export function findSummary(r: Record<string, unknown>): string {
  const n = (k: string) => Number(r[k] ?? 0);
  const got = n("found") + n("maybe");
  const miss = n("pick") + n("none");
  const blocked = (r.blocked as string[] | undefined) ?? [];
  const parts = [
    got || miss ? `새로 ${got}개를 찾았어요${miss ? ` (못 찾은 것 ${miss}개)` : ""}. 위의 '작품 정보' 줄을 누르면 골라 볼 수 있어요` : "새로 찾을 게임이 없어요",
    n("adult") && `성인 작품이라 건너뛴 것 ${n("adult")}개`,
    n("later") && `답을 못 받아서 다음에 다시 물어볼 것 ${n("later")}개`,
    ...blocked,
  ];
  return parts.filter(Boolean).join(" · ");
}

/** 폴더 그림 바꾸기 결과 한 줄. */
export function iconsSummary(r: Record<string, unknown>): string {
  const own = ((r.own as unknown[]) ?? []).length;
  const bad = (r.failed as { path: string; why: string }[] | undefined) ?? [];
  const first = r.on ? `탐색기 폴더 그림을 ${Number(r.changed ?? 0)}개 바꿨어요` : `폴더 그림 ${Number(r.reverted ?? 0)}개를 원래대로 돌려놨어요`;
  return [first, own ? `이미 다른 그림을 정해 둔 폴더 ${own}개는 그대로 뒀어요` : "", bad.length ? `못 바꾼 폴더 ${bad.length}개 (${bad[0].why})` : ""].filter(Boolean).join(" · ");
}
