// 0.4.0 (A단계 3단계): 모아 게임 탭 ↔ 방주 [게임 관리] (방주 1.5.0 games.*).
// - GameBar: 게임 탭 위 — 방주가 아는 게임 수·압축 보관 수, [게임 찾기]·[방주에서 받기]
// - GameInfoDialog: 게임 정보 (형식·위치·용량·마지막 세이브·세이브 위치·압축 보관 상태와 안 되는 까닭)
// - GameJobDialog: 압축 보관 / 풀기 / 풀고 켜기 — 확인 → 방주가 하는 동안 진행 막대·[중지] → 결과
// 파일을 바꾸는 주문(games.archive·unpack)은 사람이 이 창에서 누른 뒤에만 confirmed 로 보낸다.

import { useCallback, useEffect, useRef, useState } from "react";
import { Modal } from "./Modal";
import { errorText, type Api } from "../lib/api";
import { useHold } from "../lib/quitHold";
import { gameKind, stateLabel, oftenJapanese } from "../lib/bangjuGames";
import type { AppView, BangjuEvent, BangjuGame, BangjuGameList } from "../lib/types";
import { fmtSize } from "./BangjuHistory";

// ---------------------------------------------------------------- 긴 주문 따라가기
export interface JobProgress {
  done: number;
  total: number;
  text: string;
  /** 0.8.0: 일의 단계 (programs.remove 의 ask·run·left) */
  phase?: string;
}

/** 방주의 긴 주문 하나를 보내고 끝(job.done·job.failed)을 기다린다. 끝 알림이 답보다 먼저 와도 놓치지 않는다. */
export function useBangjuJob(api: Api | null) {
  const ended = useRef(new Map<string, BangjuEvent>());
  const waiting = useRef(new Map<string, (ev: BangjuEvent) => void>());
  const watch = useRef<{ job: string | null; onProgress: ((p: JobProgress) => void) | null }>({ job: null, onProgress: null });

  useEffect(() => {
    if (!api) return;
    let alive = true;
    let unlisten: (() => void) | undefined;
    api
      .onBangjuEvent((ev) => {
        if (!ev.job) return;
        if (ev.event === "job.done" || ev.event === "job.failed") {
          const w = waiting.current.get(ev.job);
          if (w) {
            waiting.current.delete(ev.job);
            w(ev);
          } else ended.current.set(ev.job, ev);
        } else if (ev.event === "job.progress" && watch.current.job === ev.job) {
          watch.current.onProgress?.({ done: ev.done ?? 0, total: ev.total ?? 0, text: ev.text ?? "", phase: ev.phase });
        }
      })
      .then((u) => {
        if (alive) unlisten = u;
        else u();
      });
    // 0.8.0: 방주가 꺼지거나 끊기면 끝 알림이 오지 않는다 → 기다리던 일을 실패로 끝낸다 (창이 '하는 중'에 갇히지 않게)
    let unlisten2: (() => void) | undefined;
    api
      .onBangjuStatus((s) => {
        if (s.connected) return;
        for (const [job, w] of [...waiting.current]) {
          waiting.current.delete(job);
          w({ event: "job.failed", job, error: { code: "lost", message: "방주와 연결이 끊겼어요. 방주가 하던 일은 방주 창 [기록]에서 확인해 주세요." } });
        }
      })
      .then((u) => {
        if (alive) unlisten2 = u;
        else u();
      });
    return () => {
      alive = false;
      unlisten?.();
      unlisten2?.();
    };
  }, [api]);

  const run = useCallback(
    async (cmd: string, args: Record<string, unknown>, onProgress: (p: JobProgress) => void, onJob?: (id: string) => void) => {
      if (!api) throw "방주와 아직 이어지지 않았어요.";
      const r = await api.bangjuCall<{ job: string }>(cmd, args);
      watch.current = { job: r.job, onProgress };
      onJob?.(r.job);
      return await new Promise<BangjuEvent>((resolve) => {
        const early = ended.current.get(r.job);
        if (early) {
          ended.current.delete(r.job);
          resolve(early);
        } else waiting.current.set(r.job, resolve);
      }).finally(() => {
        if (watch.current.job === r.job) watch.current = { job: null, onProgress: null };
      });
    },
    [api],
  );
  return run;
}

// ---------------------------------------------------------------- 게임 탭 위 막대
export function GameBar({
  list,
  linked,
  busy,
  onReload,
  onScan,
  onUnsure,
  onManage,
  finding,
  onFindInfo,
  onSetupInfo,
  children,
}: {
  list: BangjuGameList | null;
  /** 방주와 이어져 있는지 (아니면 기억해 둔 목록) */
  linked: boolean;
  busy: string | null;
  onReload: () => void;
  onScan: () => void;
  /** 게임인지 모르는 폴더 보기 (0.8.0: 모아 안에서) */
  onUnsure: () => void;
  /** 0.23.0: 방주 [게임 관리] 화면으로 (모아 안) */
  onManage: () => void;
  /** 0.5.0: 인터넷에서 게임 정보를 찾는 중인지 (누르면 그만) */
  finding: boolean;
  onFindInfo: () => void;
  onSetupInfo: () => void;
  /** 0.6.0: 둘째 줄 (작품 정보 상태) */
  children?: React.ReactNode;
}) {
  const games = list?.games ?? [];
  const packed = games.filter((g) => g.state === "archived").length;
  const unsure = list?.unsure_count ?? 0;
  const when = list?.received ? new Date(list.received) : null;
  const ago = when ? agoText(when) : "";
  return (
    <div className="game-bar">
      {list ? (
        <span>
          방주가 아는 게임 <b>{games.length.toLocaleString()}</b>개
          {packed > 0 && <> · 📦 압축 보관 <b>{packed.toLocaleString()}</b>개</>}
          <span className="muted"> · {linked ? `방주에서 받음${ago ? ` (${ago})` : ""}` : `방주가 꺼져 있어서 ${ago ? ago + "에 " : ""}받은 목록이에요`}</span>
          {unsure > 0 && <span className="muted"> · </span>}
          {unsure > 0 && (
            <button
              className="link-btn inline"
              onClick={onUnsure}
              title="실행 파일은 있지만 게임 엔진이나 세이브가 없어서 뺀 폴더예요 (도구·모드 등). 눌러서 게임인지 정해 주세요"
            >
              게임인지 모르는 폴더 {unsure.toLocaleString()}개
            </button>
          )}
        </span>
      ) : (
        <span className="muted">방주와 이으면 게임 형식·세이브 위치·압축 보관을 여기서 볼 수 있어요.</span>
      )}
      <span className="game-bar-btns">
        {busy && <span className="muted">{busy}</span>}
        <button className="btn small ghost" onClick={onReload} disabled={!!busy} title="방주가 기억한 게임 목록을 다시 받아요 (방주가 꺼져 있으면 켜요)">
          방주에서 받기
        </button>
        <button className="btn small" onClick={onScan} disabled={!!busy} title="방주가 게임 폴더([게임 관리]의 폴더 + 모아의 게임 폴더)에서 게임을 찾아요. 파일은 건드리지 않아요">
          게임 찾기
        </button>
        {list?.info && (
          <>
            <button
              className="btn small"
              onClick={onFindInfo}
              disabled={!!busy && !finding}
              title="인터넷(DLsite·Steam·VNDB)에서 원래 제목·만든 곳·장르·표지를 찾아요. 켜기 전에는 아무것도 묻지 않아요. 한 번 찾은 것은 다시 묻지 않아요"
            >
              {finding ? "그만 찾기" : list.info.on && list.info.todo ? `정보 찾기 (${list.info.todo.toLocaleString()})` : "정보 찾기"}
            </button>
            <button className="btn small ghost" onClick={onSetupInfo} disabled={finding} title="정보 찾기 켜고 끄기 · 표지 · 성인 작품 · 탐색기 폴더 그림">
              ⚙
            </button>
          </>
        )}
        <button className="btn small ghost" onClick={onManage} title="게임 폴더 정하기 · 풀고 남은 압축파일 지우기 · 두 벌 있는 게임 · 여러 개 한꺼번에 지우기 · 세이브 백업">
          게임 관리
        </button>
      </span>
      {children}
    </div>
  );
}

function agoText(d: Date): string {
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 90) return "방금";
  if (s < 3600) return `${Math.round(s / 60)}분 전`;
  if (s < 86400) return `${Math.round(s / 3600)}시간 전`;
  return `${Math.round(s / 86400)}일 전`;
}

function when(iso: string | null | undefined): string {
  if (!iso) return "";
  return iso.replace("T", " ").slice(0, 16);
}

function whenTs(sec: number): string {
  if (!sec) return "";
  const d = new Date(sec * 1000);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

// ---------------------------------------------------------------- 게임 정보
export function GameInfoDialog({
  api,
  app,
  game,
  running,
  onClose,
  onArchive,
  onUnpack,
  onToast,
  onJapanese,
  work,
  play,
}: {
  api: Api;
  app: AppView;
  game: BangjuGame | undefined;
  running: boolean;
  /** 0.5.0: 인터넷에서 찾은 작품 정보 (GameInfoFind.WorkInfo) */
  work?: React.ReactNode;
  /** 0.12.0: 플레이 시간·분류 (GameMarks.PlayInfo) */
  play?: React.ReactNode;
  onClose: () => void;
  onArchive: () => void;
  onUnpack: (launch: boolean) => void;
  onToast: (m: string) => void;
  /** 0.7.0: 늘 일본어 환경으로 켜기 (없으면 이 줄을 안 보임: 압축 보관됨·바로 켜는 파일이 아님) */
  onJapanese?: (on: boolean) => void;
}) {
  const ok = useRef<HTMLButtonElement>(null);
  useEffect(() => ok.current?.focus(), []);
  const open = (p: string) => api.revealPath(p).catch((e) => onToast(errorText(e)));
  const rows: [string, string][] = game
    ? [
        ["형식", gameKind(game) || "알 수 없음"],
        ["상태", (running ? "▶ 실행 중 · " : "") + stateLabel(game)],
        ["위치", game.path],
        ["용량", game.size ? `${fmtSize(game.size)} · 파일 ${game.files.toLocaleString()}개` : ""],
        ["마지막 세이브", when(game.last_save) || (game.state === "archived" ? "" : "세이브를 찾지 못했어요")],
        ["실행 파일", game.exe],
      ]
    : [
        ["상태", running ? "▶ 실행 중" : ""],
        ["실행 파일", app.target],
      ];
  return (
    <Modal label="게임 정보" className="wide game-info" onClose={onClose}>
      <h3>{app.name}</h3>
      {work}
      {play}
      <table className="kv">
        <tbody>
          {rows
            .filter(([, v]) => v)
            .map(([k, v]) => (
              <tr key={k}>
                <td>{k}</td>
                <td className="bj-path">{v}</td>
              </tr>
            ))}
        </tbody>
      </table>
      {onJapanese && (
        <label className="check ja-check">
          <input type="checkbox" checked={app.japanese} onChange={(e) => onJapanese(e.target.checked)} />
          <span>
            늘 일본어 환경으로 켜기{" "}
            <span className="muted">
              — {oftenJapanese(game) ? "이 형식은 일본어 환경이 필요한 게임이 많아요. " : ""}글자가 깨지거나 안 열릴 때 켜 보세요. 한글 패치를 한 게임은 끄는 게 맞을 수 있어요
            </span>
          </span>
        </label>
      )}
      {!game && (
        <p className="muted">
          방주가 아직 이 게임을 몰라요. 게임 탭 위 [게임 찾기]를 누르면 방주가 게임 폴더를 확인해서 형식·세이브 위치·압축 보관을 알려 줘요.
        </p>
      )}
      {game && game.why && <p className="game-why">압축 보관이 안 돼요: {game.why}</p>}
      {game && game.state === "archived" && (
        <p className="muted">게임 폴더는 압축본으로 묶여 있어요. [풀고 켜기]를 누르면 원래 위치에 풀고 켜요. 압축본은 그대로 남아요.</p>
      )}
      {game && (
        <>
          <h4 className="game-info-h">세이브 위치 {game.saves.length ? `${game.saves.length}곳` : ""}</h4>
          {game.saves.length ? (
            <ul className="save-list">
              {game.saves.map((s, i) => (
                <li key={i}>
                  <div>
                    <b>{s.where}</b> <span className={s.sure === "확실" ? "sure" : "maybe"}>{s.sure}</span>
                    {!s.registry && (
                      <button className="link-btn inline" onClick={() => void open(s.path)}>
                        열기
                      </button>
                    )}
                  </div>
                  <div className="bj-path">{s.path}</div>
                  <div className="muted">
                    {s.registry ? "레지스트리" : [s.size || s.files ? `${fmtSize(s.size)} · 파일 ${s.files.toLocaleString()}개` : "", whenTs(s.mtime)].filter(Boolean).join(" · ")}
                    {" — "}
                    {s.how}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">세이브 위치를 찾지 못했어요.</p>
          )}
          {game.archive && (
            <p className="muted">
              압축본: <span className="bj-path">{game.archive.archive}</span> ({fmtSize(game.archive.archive_size)}){" "}
              <button className="link-btn inline" onClick={() => void open(game.archive!.archive)}>
                위치 열기
              </button>
            </p>
          )}
        </>
      )}
      <div className="modal-actions">
        {game?.state === "archived" && game.can_unpack && (
          <button className="btn" onClick={() => onUnpack(true)}>
            풀고 켜기
          </button>
        )}
        {game && game.state !== "archived" && game.can_archive && (
          <button className="btn" onClick={onArchive}>
            압축 보관…
          </button>
        )}
        <button ref={ok} className="btn primary" onClick={onClose}>
          닫기
        </button>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- 압축 보관·풀기
/** 압축본 둘 곳 · 세이브 백업 · 원래 폴더는 어떻게 (게임 하나씩 할 때와 PackDialog 가 같이 쓴다) */
export function ArchiveOptions({
  dir,
  free,
  onPick,
  backup,
  onBackup,
  after,
  onAfter,
}: {
  dir: string;
  /** 남은 공간 (-1 = 모름) */
  free: number;
  onPick: () => void;
  backup: boolean;
  onBackup: (v: boolean) => void;
  /** undefined = 고를 수 없음 (옛 방주) */
  after: "hold" | "bin" | undefined;
  onAfter: (v: "hold" | "bin") => void;
}) {
  return (
    <>
      <div className="game-dir">
        <span>
          압축본 둘 곳:{" "}
          {dir ? (
            <>
              <span className="bj-path">{dir}</span>
              {free >= 0 && <span className="muted"> (남은 공간 {fmtSize(free)})</span>}
            </>
          ) : (
            <b>아직 안 정했어요</b>
          )}
        </span>
        <button className="btn small" onClick={onPick}>
          {dir ? "바꾸기…" : "선택…"}
        </button>
      </div>
      {!dir && <p className="muted">처음 한 번 정하면 기억해요. 외장 하드처럼 다른 드라이브도 돼요.</p>}
      <label className="check">
        <input type="checkbox" checked={backup} onChange={(e) => onBackup(e.target.checked)} />
        세이브를 따로 백업하기 (추천)
      </label>
      {after && (
        <fieldset className="game-after">
          <legend>압축이 끝나면 원래 게임 폴더는</legend>
          <label className="check">
            <input type="radio" name="game-after" checked={after === "hold"} onChange={() => onAfter("hold")} />
            <span>
              보관함에 두기 <span className="muted">— [기록]에서 되돌릴 수 있어요. 그동안 용량은 그대로예요</span>
            </span>
          </label>
          <label className="check">
            <input type="radio" name="game-after" checked={after === "bin"} onChange={() => onAfter("bin")} />
            <span>
              바로 휴지통으로 <span className="muted">— 휴지통을 비우면 용량이 바로 늘어요. 압축본은 남아요</span>
            </span>
          </label>
        </fieldset>
      )}
    </>
  );
}

export type GameJobMode = "archive" | "unpack" | "unpack_launch";

type Phase =
  | { kind: "ask" }
  | { kind: "run"; p: JobProgress; job: string | null }
  | { kind: "exists"; message: string }
  | { kind: "done"; lines: string[]; warn?: boolean }
  | { kind: "error"; message: string };

const TITLE: Record<GameJobMode, string> = { archive: "압축 보관", unpack: "풀기", unpack_launch: "풀고 켜기" };

export function GameJobDialog({
  api,
  mode,
  app,
  game,
  list,
  onClose,
  onLaunch,
  onToast,
}: {
  api: Api;
  mode: GameJobMode;
  app: AppView | null;
  game: BangjuGame;
  list: BangjuGameList | null;
  /** 다 끝나고 목록을 다시 받을지 */
  onClose: (changed: boolean) => void;
  onLaunch: (app: AppView) => void;
  onToast: (m: string) => void;
}) {
  const run = useBangjuJob(api);
  const [phase, setPhase] = useState<Phase>({ kind: "ask" });
  const [dir, setDir] = useState(list?.archive_dir ?? "");
  const [free, setFree] = useState(list?.archive_dir ? list.archive_free : -1);
  const [backup, setBackup] = useState(true);
  const [after, setAfter] = useState<"hold" | "bin">(list?.archive_after ?? "hold");
  const changed = useRef(false);
  const yes = useRef<HTMLButtonElement>(null);
  useEffect(() => yes.current?.focus(), [phase.kind]);
  const title = TITLE[mode];
  const outside = game.saves.filter((s) => !s.registry && !s.path.toLowerCase().startsWith(game.path.toLowerCase()));

  const pick = async () => {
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

  const go = async (extra: Record<string, unknown> = {}) => {
    const p0 = { done: 0, total: 0, text: mode === "archive" ? "방주가 준비하는 중…" : "방주가 푸는 준비를 하는 중…" };
    setPhase({ kind: "run", p: p0, job: null });
    try {
      const ev =
        mode === "archive"
          ? await run("games.archive", { path: game.path, backup_saves: backup, ...(list?.archive_after ? { after } : {}), confirmed: true }, (p) =>
              setPhase((ph) => (ph.kind === "run" ? { ...ph, p } : ph)),
            (job) => setPhase((ph) => (ph.kind === "run" ? { ...ph, job } : ph)))
          : await run("games.unpack", { archive: game.archive?.archive, confirmed: true, ...extra }, (p) =>
              setPhase((ph) => (ph.kind === "run" ? { ...ph, p } : ph)),
            (job) => setPhase((ph) => (ph.kind === "run" ? { ...ph, job } : ph)));
      changed.current = true;
      if (ev.event === "job.failed") {
        const err = ev.error ?? { code: "failed", message: "알 수 없는 오류가 났어요." };
        if (err.code === "cancelled") {
          setPhase({ kind: "done", lines: [mode === "archive" ? "중지했어요. 게임 폴더는 그대로예요 (만들다 만 압축본만 지웠어요)." : "중지했어요. 풀다 만 임시 폴더는 지웠어요."] });
        } else if (err.reason === "exists") setPhase({ kind: "exists", message: err.message });
        else setPhase({ kind: "error", message: err.message });
        return;
      }
      const r = (ev.result ?? {}) as Record<string, unknown>;
      if (mode === "archive") {
        const lines = [`'${String(r.name ?? game.name)}'을(를) 압축 보관했어요.`];
        if (r.updated) lines.push("이미 있던 압축본에 바뀐 파일(세이브 등)만 넣었어요.");
        lines.push(`원래 ${fmtSize(Number(r.size ?? 0))} → 압축본 ${fmtSize(Number(r.archive_size ?? 0))}`);
        if (r.saves_zip) lines.push(`세이브 ${Number(r.saves ?? 0)}개를 따로 백업했어요: ${String(r.saves_zip)}`);
        if (r.moved && r.binned) lines.push("원래 게임 폴더는 윈도우 휴지통으로 보냈어요. 다시 할 때는 📦 게임을 누르면 풀고 켜요.");
        else if (r.moved && r.bin_why)
          lines.push(`휴지통에 넣지 못해서 게임 폴더는 보관함에 뒀어요: ${String(r.bin_why)}. [방주] 탭 [기록]에서 볼 수 있어요.`);
        else if (r.moved) lines.push("게임 폴더는 보관함으로 옮겼어요. [방주] 탭 [기록]에서 되돌릴 수 있어요. 다시 할 때는 📦 게임을 누르면 풀고 켜요.");
        else lines.push("게임 폴더를 보관함으로 옮기지 못했어요 (압축본은 만들었어요). 방주 창 [기록]을 확인해 주세요.");
        setPhase({ kind: "done", lines, warn: !r.moved });
        return;
      }
      const path = String(r.path ?? game.path);
      const same = path.toLowerCase() === game.path.toLowerCase();
      if (mode === "unpack_launch" && app && same) {
        onLaunch(app);
        onToast(`'${game.name}'을(를) 풀고 켰어요. 압축본은 그대로 있어요.`);
        onClose(true);
        return;
      }
      setPhase({
        kind: "done",
        lines: [
          same ? `'${game.name}'을(를) 원래 위치에 풀었어요.` : `'${game.name}'을(를) 다른 이름으로 풀었어요: ${path}`,
          "압축본은 그대로 두었어요. 다 하고 다시 압축 보관하면 바뀐 파일(세이브 등)만 넣어요.",
        ],
      });
    } catch (e) {
      setPhase({ kind: "error", message: errorText(e) });
    }
  };

  const stop = async () => {
    if (phase.kind !== "run" || !phase.job) return;
    try {
      await api.bangjuCall("job.cancel", { job: phase.job });
    } catch (e) {
      onToast(errorText(e));
    }
  };

  useHold(phase.kind === "run" && mode === "unpack_launch" ? { what: `압축 풀고 켜기: ${game.name}`, note: "방주가 끝까지 풀지만, 다 풀려도 게임이 켜지지는 않아요.", cmd: "games.unpack" } : null);

  const close = () => {
    if (phase.kind === "run") return;
    onClose(changed.current);
  };

  return (
    <Modal label={title} className="game-job" onClose={close}>
      <h3>
        {title} · {game.name}
      </h3>
      {phase.kind === "ask" && mode === "archive" && (
        <>
          <p>
            {gameKind(game) && <span className="muted">{gameKind(game)} · </span>}
            {fmtSize(game.size)} · 파일 {game.files.toLocaleString()}개
            <br />
            <span className="bj-path muted">{game.path}</span>
          </p>
          <p>
            {game.archive
              ? "이미 압축본이 있어요. 바뀐 파일(세이브 등)만 압축본에 넣고, 시험한 뒤 게임 폴더를 치워요."
              : "7-Zip으로 압축본을 만들고, 압축본을 시험해서 파일이 하나도 빠지지 않았을 때만 게임 폴더를 치워요."}
          </p>
          <ArchiveOptions
            dir={dir}
            free={free}
            onPick={() => void pick()}
            backup={backup}
            onBackup={setBackup}
            after={list?.archive_after ? after : undefined}
            onAfter={setAfter}
          />
          {outside.length > 0 && (
            <p className="muted">
              게임 폴더 밖 세이브는 건드리지 않고 그대로 둬요: {outside.map((s) => s.path).slice(0, 3).join(", ")}
            </p>
          )}
          <div className="modal-actions">
            <button className="btn ghost" onClick={close}>
              취소
            </button>
            <button ref={yes} className="btn primary" disabled={!dir} onClick={() => void go()}>
              압축 보관
            </button>
          </div>
        </>
      )}
      {phase.kind === "ask" && mode !== "archive" && (
        <>
          <p>
            {mode === "unpack_launch" ? "압축 보관한 게임이에요. 풀고 켤까요?" : "원래 위치에 풀까요?"}
            <br />
            풀면 {fmtSize(game.size)} · 파일 {game.files.toLocaleString()}개
            <br />
            <span className="bj-path muted">{game.path}</span>
          </p>
          <p className="muted">압축본은 그대로 둬요. 다 하고 다시 압축 보관하면 바뀐 파일(세이브 등)만 넣어서 금방 끝나요.</p>
          <div className="modal-actions">
            <button className="btn ghost" onClick={close}>
              취소
            </button>
            <button ref={yes} className="btn primary" onClick={() => void go()}>
              {mode === "unpack_launch" ? "풀고 켜기" : "풀기"}
            </button>
          </div>
        </>
      )}
      {phase.kind === "run" && (
        <>
          <p>{phase.p.text || "방주가 하는 중…"}</p>
          <div className="bj-progress">
            <div
              className={"bj-progress-bar" + (phase.p.total ? "" : " busy")}
              style={phase.p.total ? { width: `${Math.min(100, (phase.p.done / phase.p.total) * 100)}%` } : undefined}
            />
          </div>
          <div className="modal-actions">
            <span className="muted">{phase.p.total ? `${Math.round((phase.p.done / phase.p.total) * 100)}%` : ""}</span>
            <button className="btn ghost" onClick={() => void stop()} disabled={!phase.job} title="중지하면 방주가 만들다 만 것만 지우고, 게임 폴더는 그대로 둬요">
              중지
            </button>
          </div>
        </>
      )}
      {phase.kind === "exists" && (
        <>
          <p className="bj-pre">{phase.message}</p>
          <div className="modal-actions">
            <button className="btn ghost" onClick={close}>
              그만두기
            </button>
            <button ref={yes} className="btn primary" onClick={() => void go({ other_name: true })}>
              다른 이름으로 풀기
            </button>
          </div>
        </>
      )}
      {(phase.kind === "done" || phase.kind === "error") && (
        <>
          {phase.kind === "error" ? (
            <p className="bj-pre">{phase.message}</p>
          ) : (
            <div className={"bj-result" + (phase.warn ? " warn" : "")}>
              {phase.lines.map((l, i) => (
                <p key={i}>{l}</p>
              ))}
            </div>
          )}
          <div className="modal-actions">
            <button ref={yes} className="btn primary" onClick={close}>
              확인
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}
