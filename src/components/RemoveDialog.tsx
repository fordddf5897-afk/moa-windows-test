// 0.8.0 (A단계 4단계): 타일 지우기 — '목록에서만 빼기'와 '컴퓨터에서 지우기'.
// 지우는 길은 무엇이냐에 따라 다르다:
// - 설치한 프로그램: 방주가 설치 목록에서 찾고(programs.find), 방주 확인 창에서 사람이 [제거]를 누르면
//   그 프로그램의 제거 프로그램이 돈다(programs.remove). 끝나면 남은 찌꺼기를 여기서 골라 치운다(programs.clean).
// - 방주가 아는 폴더 게임·📦 게임: 보관함으로 옮긴다(games.remove) — [기록]에서 되돌린다.
// - Steam·Epic·스토어 앱: 그쪽의 지우는 화면을 연다.
// 모아가 직접 파일을 지우는 길은 없다. 못 찾거나 헷갈리면 사람이 고른다.

import { useCallback, useEffect, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import { gameKind } from "../lib/bangjuGames";
import type { AppView, BangjuEvent, BangjuGame, FoundProgram, GameRemoveInfo } from "../lib/types";
import { fmtSize } from "./BangjuHistory";
import { useBangjuJob, type JobProgress } from "./GameTools";
import { Modal } from "./Modal";
import { ProgramRemoveDialog } from "./ProgramRemove";

export type RemoveStart = "choose" | "uninstall";

type Phase =
  | { kind: "choose" }
  | { kind: "look" }
  | { kind: "store"; store: "steam" | "epic" | "store"; appid: string }
  | { kind: "pick"; found: FoundProgram[] }
  | { kind: "none"; windows: boolean }
  | { kind: "game"; info: GameRemoveInfo; game: BangjuGame }
  | { kind: "run"; p: JobProgress }
  | { kind: "program"; key: string }
  | { kind: "done"; lines: string[]; warn?: boolean }
  | { kind: "error"; message: string; program?: string };

const steamId = (a: AppView) => /^steam:\/\/rungameid\/(\d+)/i.exec(a.target)?.[1] ?? "";
const storeOf = (a: AppView): "steam" | "epic" | "store" | "" =>
  steamId(a) ? "steam" : a.source === "epic" || /^com\.epicgames/i.test(a.target) ? "epic" : a.source === "store" || /^shell:/i.test(a.target) ? "store" : "";

const STORE_TEXT = {
  steam: { go: "Steam 제거 창 열기", lines: ["Steam 게임이에요. Steam이 제거 창을 띄워요.", "세이브가 Steam 클라우드에 없을 수도 있으니, 필요하면 [게임 정보…]에서 세이브 위치를 먼저 봐 주세요."] },
  epic: { go: "Epic Games 열기", lines: ["Epic 게임이에요. Epic Games를 열게요.", "왼쪽 [라이브러리]에서 게임 이름 옆의 ⋯ → [제거]를 눌러 주세요."] },
  store: { go: "윈도우 설정 열기", lines: ["윈도우 스토어 앱이에요. 윈도우 설정의 '설치된 앱'을 열게요.", "목록에서 이 앱의 ⋯ → [제거]를 눌러 주세요."] },
} as const;

/** 고르기 전에 '컴퓨터에서 지우기' 밑에 보여 줄 한 줄. */
function uninstallHint(app: AppView, game: BangjuGame | undefined): string {
  const s = storeOf(app);
  if (s === "steam" || game?.steam_managed) return "Steam의 제거 창을 열어요";
  if (s === "epic") return "Epic Games를 열어요";
  if (s === "store") return "윈도우 설정의 '설치된 앱'을 열어요";
  if (game?.state === "archived") return "압축본을 보관함으로 옮겨요. [기록]에서 되돌릴 수 있어요";
  if (game && !game.installer) return "게임 폴더를 보관함으로 옮겨요. [기록]에서 되돌릴 수 있어요";
  return "이 프로그램의 제거 창을 열어요. 끝나면 남은 찌꺼기도 찾아 줘요. 다시 쓰려면 새로 설치해야 해요";
}

export function RemoveDialog({
  api,
  app,
  game,
  start,
  onRemoveFromList,
  onClose,
  onToast,
}: {
  api: Api;
  app: AppView;
  game: BangjuGame | undefined;
  /** uninstall: 오른쪽 클릭 메뉴의 '컴퓨터에서 지우기…' — 고르는 화면을 건너뛴다 */
  start: RemoveStart;
  /** 없으면 모아 목록에 없는 것 (0.23.0: 방주 [게임 관리]에서 고른 게임) */
  onRemoveFromList?: () => void;
  /** gone: 프로그램·게임이 실제로 지워짐 */
  onClose: (gone: boolean) => void;
  onToast: (m: string) => void;
}) {
  const run = useBangjuJob(api);
  const [phase, setPhase] = useState<Phase>({ kind: start === "uninstall" ? "look" : "choose" });
  const gone = useRef(false);
  const first = useRef<HTMLButtonElement>(null);
  const busy = phase.kind === "run" || phase.kind === "look";

  useEffect(() => first.current?.focus(), [phase.kind]);
  const fail = useCallback((ev: BangjuEvent) => setPhase({ kind: "error", message: ev.error?.message ?? "알 수 없는 오류가 났어요." }), []);

  /** 방주에 제거를 맡긴다 (ProgramRemove.tsx — 프로그램 지우기 화면과 같은 창). */
  const removeProgram = useCallback((key: string) => setPhase({ kind: "program", key }), []);

  const findProgram = useCallback(async () => {
    setPhase({ kind: "look" });
    try {
      const paths = [...new Set([app.location, app.target].filter((p): p is string => !!p && !/^(steam|shell|com\.epicgames)/i.test(p)))];
      const names = [...new Set([app.originalName, app.name])];
      const r = await api.bangjuCall<{ found: FoundProgram[]; reason: string }>("programs.find", { paths, names });
      if (r.found.length === 1 && r.found[0].sure && !r.found[0].protect) return void removeProgram(r.found[0].key);
      if (r.found.length) setPhase({ kind: "pick", found: r.found });
      else setPhase({ kind: "none", windows: r.reason === "windows" });
    } catch (e) {
      setPhase({ kind: "error", message: errorText(e) });
    }
  }, [api, app, removeProgram]);

  const uninstall = useCallback(async () => {
    const s = storeOf(app);
    if (s) return setPhase({ kind: "store", store: s, appid: steamId(app) });
    if (!game) return void findProgram();
    setPhase({ kind: "look" });
    try {
      const info = await api.bangjuCall<GameRemoveInfo>("games.remove_info", { path: game.path });
      const why = info.block?.reason;
      if (why === "steam" || why === "epic") setPhase({ kind: "store", store: why, appid: info.block?.appid ?? "" });
      else if (why === "installed") void (info.block?.key ? removeProgram(info.block.key) : findProgram());
      else if (info.block) setPhase({ kind: "error", message: info.block.text });
      else setPhase({ kind: "game", info, game });
    } catch (e) {
      setPhase({ kind: "error", message: errorText(e) });
    }
  }, [api, app, game, findProgram, removeProgram]);

  const started = useRef(false);
  useEffect(() => {
    if (start !== "uninstall" || started.current) return;
    started.current = true;
    void uninstall();
  }, [start, uninstall]);

  const removeGame = async (what: "folder" | "archive" | "both", backup: boolean, shortcuts: boolean) => {
    setPhase({ kind: "run", p: { done: 0, total: 0, text: "보관함으로 옮기는 중…" } });
    try {
      const ev = await run("games.remove", { path: game!.path, what, backup, shortcuts, confirmed: true }, (p) =>
        setPhase((ph) => (ph.kind === "run" ? { ...ph, p } : ph)),
      );
      if (ev.event === "job.failed") return fail(ev);
      const r = ev.result as { name: string; moved: boolean; bytes: number; saves_zip: string; saves: number; failed: { path: string; why: string }[]; failed_count: number };
      if (r.moved) gone.current = true;
      const lines: string[] = [];
      if (r.moved) lines.push(`'${r.name}'을(를) 보관함으로 옮겼어요 (${fmtSize(r.bytes)}). [방주] 탭 [기록]에서 되돌릴 수 있어요.`);
      else lines.push("옮기지 못했어요. 게임은 그대로 있어요.");
      if (r.saves_zip) lines.push(`세이브 ${r.saves.toLocaleString()}개를 먼저 백업했어요: ${r.saves_zip}`);
      for (const f of r.failed.slice(0, 5)) lines.push(`옮기지 못한 것: ${f.path} — ${f.why}`);
      setPhase({ kind: "done", lines, warn: !!r.failed_count });
    } catch (e) {
      setPhase({ kind: "error", message: errorText(e) });
    }
  };

  const openStore = async (store: string, appid: string) => {
    try {
      await api.openUninstallPage(store, appid);
      onClose(false);
    } catch (e) {
      setPhase({ kind: "error", message: errorText(e) });
    }
  };
  const openBangju = async (program?: string) => {
    try {
      await api.bangjuOpen("programs", program);
      onClose(gone.current);
    } catch (e) {
      onToast(errorText(e));
    }
  };
  const close = () => {
    if (!busy) onClose(gone.current);
  };
  const listButton = (cls = "btn ghost") =>
    onRemoveFromList && (
      <button
        className={cls}
        onClick={() => {
          onClose(false);
          onRemoveFromList();
        }}
      >
        {app.removable ? "목록에서만 빼기" : "모아에서 숨기기"}
      </button>
    );

  if (phase.kind === "program") {
    return <ProgramRemoveDialog api={api} keys={[phase.key]} name={app.name} onClose={onClose} onToast={onToast} other={listButton("btn")} />;
  }

  return (
    <Modal label="지우기" className="remove-dialog" onClose={close}>
      <h3>지우기 · {app.name}</h3>

      {phase.kind === "choose" && (
        <>
          <div
            className="remove-choices"
            onKeyDown={(e) => {
              if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
              e.preventDefault();
              const all = [...e.currentTarget.querySelectorAll("button")];
              all[(all.indexOf(document.activeElement as HTMLButtonElement) + (e.key === "ArrowDown" ? 1 : all.length - 1)) % all.length]?.focus();
            }}
          >
            <button
              ref={first}
              className="remove-choice"
              onClick={() => {
                onClose(false);
                onRemoveFromList?.();
              }}
            >
              <b>{app.removable ? "목록에서만 빼기" : "모아에서 숨기기"}</b>
              <span>
                {app.kind === "game" ? "게임 파일은" : "프로그램은"} 그대로 있어요
                {app.removable ? "" : ". 설정 → 숨긴 앱에서 다시 보이게 할 수 있어요"}
              </span>
            </button>
            <button className="remove-choice danger" onClick={() => void uninstall()}>
              <b>컴퓨터에서 지우기…</b>
              <span>{uninstallHint(app, game)}</span>
            </button>
          </div>
          <div className="modal-actions">
            <button className="btn ghost" onClick={close}>
              취소
            </button>
          </div>
        </>
      )}

      {phase.kind === "look" && <p className="muted">방주가 찾아보는 중…</p>}

      {phase.kind === "store" && (
        <>
          {STORE_TEXT[phase.store].lines.map((l, i) => (
            <p key={i} className={i ? "muted" : undefined}>
              {l}
            </p>
          ))}
          <div className="modal-actions">
            <button className="btn ghost" onClick={close}>
              취소
            </button>
            <button ref={first} className="btn primary" onClick={() => void openStore(phase.store, phase.appid)}>
              {STORE_TEXT[phase.store].go}
            </button>
          </div>
        </>
      )}

      {phase.kind === "pick" && <ProgramPick app={app} found={phase.found} onPick={(p) => void removeProgram(p.key)} onWindow={(p) => void openBangju(p.key)} onClose={close} />}

      {phase.kind === "none" && (
        <>
          <p>{phase.windows ? "윈도우에 들어 있는 프로그램이라 지울 수 없어요." : "윈도우 설치 목록에서 이 프로그램을 찾지 못했어요."}</p>
          {!phase.windows && (
            <p className="muted">설치 없이 폴더째 쓰는 프로그램일 수 있어요. 그런 것은 파일 위치를 열어 폴더를 직접 지우거나, 방주 창 [프로그램 지우기]에서 찾아 보세요.</p>
          )}
          <div className="modal-actions wrap">
            {!phase.windows && (
              <>
                {app.location && (
                  <button className="btn" onClick={() => void api.openLocation(app.id).catch((e) => onToast(errorText(e)))}>
                    파일 위치 열기
                  </button>
                )}
                <button className="btn" onClick={() => void openBangju()}>
                  방주 창에서 찾기
                </button>
              </>
            )}
            {listButton("btn")}
            <button ref={first} className="btn primary" onClick={close}>
              닫기
            </button>
          </div>
        </>
      )}

      {phase.kind === "game" && <GameRemove info={phase.info} game={phase.game} onGo={(w, b, s) => void removeGame(w, b, s)} onClose={close} />}

      {phase.kind === "run" && (
        <>
          <p>{phase.p.text || "방주가 하는 중…"}</p>
          <div className="bj-progress">
            <div className="bj-progress-bar busy" />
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
            {phase.kind === "error" && phase.program && (
              <button className="btn" onClick={() => void openBangju(phase.program)}>
                방주 창에서 보기
              </button>
            )}
            {phase.kind === "error" && !gone.current && listButton("btn")}
            <button ref={first} className="btn primary" onClick={close}>
              확인
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}

// ---------------------------------------------------------------- 어느 프로그램인지 고르기
function ProgramPick({ app, found, onPick, onWindow, onClose }: { app: AppView; found: FoundProgram[]; onPick: (p: FoundProgram) => void; onWindow: (p: FoundProgram) => void; onClose: () => void }) {
  const [on, setOn] = useState(found.length === 1 ? 0 : -1);
  const cur = found[on];
  const blocked = !!cur && (!!cur.protect || !cur.can_remove);
  return (
    <>
      <p>
        {found.length === 1 ? (
          <>
            '{app.name}'은(는) 설치 목록의 <b>{found[0].name}</b>에 들어 있는 것 같아요. 지우면 <b>통째로</b> 지워져요. 맞나요?
          </>
        ) : (
          "설치 목록에 비슷한 것이 여러 개예요. 지울 것을 골라 주세요."
        )}
      </p>
      <div className="program-list" role="radiogroup" aria-label="설치한 프로그램">
        {found.map((p, i) => (
          <label key={p.key} className={"program-row" + (i === on ? " on" : "")}>
            <input type="radio" name="program" checked={i === on} onChange={() => setOn(i)} autoFocus={i === 0} />
            <span>
              <b>{p.name}</b>
              <span className="muted">{[p.publisher, p.version, p.size ? fmtSize(p.size) : ""].filter(Boolean).join(" · ")}</span>
              {p.install_dir && <span className="bj-path muted">{p.install_dir}</span>}
              {p.notes.map((n) => (
                <span key={n} className="program-note">
                  ⚠ {n}
                </span>
              ))}
            </span>
          </label>
        ))}
      </div>
      {blocked && <p className="muted">이것은 모아에서 바로 지우지 않아요. 방주 창에서 설명을 보고 정해 주세요.</p>}
      <div className="modal-actions">
        <button className="btn ghost" onClick={onClose}>
          취소
        </button>
        {blocked ? (
          <button className="btn primary" onClick={() => onWindow(cur)}>
            방주 창에서 보기
          </button>
        ) : (
          <button className="btn primary" disabled={!cur} onClick={() => cur && onPick(cur)}>
            이것 제거…
          </button>
        )}
      </div>
    </>
  );
}

// ---------------------------------------------------------------- 게임 지우기 확인
function GameRemove({ info, game, onGo, onClose }: { info: GameRemoveInfo; game: BangjuGame; onGo: (what: "folder" | "archive" | "both", backup: boolean, shortcuts: boolean) => void; onClose: () => void }) {
  const packed = !info.exists;
  const [backup, setBackup] = useState(true);
  const [cuts, setCuts] = useState(true);
  const [arc, setArc] = useState(true);
  const yes = useRef<HTMLButtonElement>(null);
  useEffect(() => yes.current?.focus(), []);
  const files = game.saves.filter((s) => !s.registry);
  const outside = files.filter((s) => !s.path.toLowerCase().startsWith(game.path.toLowerCase()));
  return (
    <>
      <p>
        {gameKind(game) && <span className="muted">{gameKind(game)} · </span>}
        {packed ? `📦 압축본 ${fmtSize(info.archive_size)}` : `${fmtSize(game.size)} · 파일 ${game.files.toLocaleString()}개`}
        <br />
        <span className="bj-path muted">{packed ? info.archive : game.path}</span>
      </p>
      <p>
        {packed ? "압축본을" : "게임 폴더를"} 지우지 않고 그 드라이브의 <b>보관함</b>으로 옮겨요. [방주] 탭 [기록]에서 되돌릴 수 있고, 용량은 보관함을 비울 때 늘어요.
      </p>
      {!packed && files.length > 0 && (
        <label className="check">
          <input type="checkbox" checked={backup} onChange={(e) => setBackup(e.target.checked)} />
          <span>
            세이브를 먼저 백업하기 (추천) <span className="muted bj-path">— {info.backup_dir}</span>
          </span>
        </label>
      )}
      {info.shortcuts.length > 0 && (
        <label className="check" title={info.shortcuts.join("\n")}>
          <input type="checkbox" checked={cuts} onChange={(e) => setCuts(e.target.checked)} />
          바탕화면·시작 메뉴의 바로 가기 {info.shortcuts.length}개도 같이
        </label>
      )}
      {!packed && info.archive && (
        <label className="check" title={info.archive}>
          <input type="checkbox" checked={arc} onChange={(e) => setArc(e.target.checked)} />
          <span>
            압축본({fmtSize(info.archive_size)})도 같이 <span className="muted">— 끄면 📦 게임으로 남아요</span>
          </span>
        </label>
      )}
      {outside.length > 0 && <p className="muted">게임 폴더 밖의 세이브는 그대로 둬요: {outside.map((s) => s.path).slice(0, 2).join(", ")}</p>}
      <div className="modal-actions">
        <button className="btn ghost" onClick={onClose}>
          취소
        </button>
        <button ref={yes} className="btn primary" onClick={() => onGo(packed ? "archive" : info.archive && arc ? "both" : "folder", backup && files.length > 0, cuts)}>
          지우기 (보관함으로)
        </button>
      </div>
    </>
  );
}
