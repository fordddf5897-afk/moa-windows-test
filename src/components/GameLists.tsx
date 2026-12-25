// 0.23.0: 게임 관리의 네 화면 — 게임 목록 · 압축파일 ↔ 풀린 폴더 · 같은 게임 두 벌 · 압축 보관한 게임.
// 무엇을 할지는 GamesView 가 정하고(ask·run), 여기서는 보여 주고 고르기만 한다.

import { useEffect, useMemo, useState, type ReactNode } from "react";
import type { Api } from "../lib/api";
import { gameKind, infoStateText, normPath, stateLabel, workNumber } from "../lib/bangjuGames";
import { setMany, useDragPick } from "../lib/dragPick";
import { useFileIcons } from "../lib/fileIcons";
import { baseName, firstZips, hasWords, newerSide, notesOf, pickableZips, sideKey, sortGames, sortZips, twinPicks, ZIP_TEXT, zipName, type GameSort, type ZipSort } from "../lib/gameManage";
import { useListKeys } from "../lib/listKeys";
import type { AppView, BangjuGame, BangjuGameList, GameCompare, TwinRow, ZipRow } from "../lib/types";
import { RowIcon } from "./AppIcon";
import { fmtSize, fmtWhen } from "./BangjuHistory";
import { ContextMenu, type MenuItem } from "./ContextMenu";
import { DetailBox, Facts, GameTable, type RowClick } from "./GameTable";
import { compare, MiddleEllipsis, nextSort, useColumnWidths, type Sort } from "./Table";

const num = (n: number) => n.toLocaleString();
const numberOf = (g: BangjuGame) => workNumber(g.info) || g.code || "";
type Menu = { x: number; y: number; title: string; items: MenuItem[] };

/** 네 화면이 GamesView 에 부탁하는 것 */
export interface GameActs {
  api: Api;
  busy: boolean;
  finding: boolean;
  infoOn: boolean;
  appOf: (g: BangjuGame) => AppView | undefined;
  open: (path: string) => void;
  copy: (text: string) => void;
  play: (g: BangjuGame) => void;
  info: (g: BangjuGame) => void;
  archive: (g: BangjuGame) => void;
  unpack: (g: BangjuGame) => void;
  backup: (gs: BangjuGame[]) => void;
  findInfo: (gs: BangjuGame[]) => void;
  pickWork: (g: BangjuGame) => void;
  traces: (g: BangjuGame) => void;
  notGame: (gs: BangjuGame[]) => void;
  remove: (gs: BangjuGame[]) => void;
  removeTwins: (items: { path: string; keep: string }[]) => void;
  holdZips: (rows: ZipRow[]) => void;
  dropPacked: (gs: BangjuGame[]) => void;
  /** 다른 화면의 이 줄로 */
  go: (page: "zips" | "twins", key: string) => void;
}

/** 켜 있는 동안 기억하는 것 — 다른 화면에 갔다 와도 그대로. */
const kept = {
  games: { key: "name", desc: false } as Sort<GameSort>,
  zips: { key: "status", desc: false } as Sort<ZipSort>,
  packed: { key: "name", desc: false } as Sort<PackedSort>,
  text: "",
  others: false,
  zipSel: new Set<string>(),
  zipSeen: new Set<string>(),
  zipScan: "",
};

function PickBar({ n, size, hint, onClear, children }: { n: number; size: number; hint: string; onClear: () => void; children: ReactNode }) {
  return (
    <div className="us-pickbar">
      <span role="status">
        {n ? (
          <>
            <b>{num(n)}개</b> 선택 {size > 0 && <span className="muted">· {fmtSize(size)}</span>}
          </>
        ) : (
          <span className="muted">{hint}</span>
        )}
      </span>
      {n > 0 && (
        <button className="btn ghost" onClick={onClear}>
          선택 해제
        </button>
      )}
      {children}
    </div>
  );
}

/** 목록의 Esc·Delete. 위쪽 게임 폴더 줄에 있을 때의 Delete 는 그 폴더 빼기라서 여기서 받지 않는다. */
const useKeys: typeof useListKeys = (layer, clear, onDelete) => useListKeys(layer, clear, (one) => !document.activeElement?.closest(".gm-folders") && !!onDelete?.(one));

/** 없어진 줄은 선택에서도 뺀다. */
function useStay(keys: string[], setSel: (fn: (s: Set<string>) => Set<string>) => void) {
  const all = keys.join("|");
  useEffect(() => {
    const there = new Set(keys);
    setSel((s) => ([...s].every((k) => there.has(k)) ? s : new Set([...s].filter((k) => there.has(k)))));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [all]);
}
const wide = () => Math.max(0, window.innerWidth - 900);

// ---------------------------------------------------------------- 게임 목록
export function GamesPage({ list, cmp, acts, cur, onCur, tools }: { list: BangjuGameList; cmp: GameCompare | null; acts: GameActs; cur: string | null; onCur: (k: string | null) => void; tools: ReactNode }) {
  const { api } = acts;
  const [sort, setSort] = useState(kept.games);
  const [text, setText] = useState(kept.text);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [menu, setMenu] = useState<Menu | null>(null);
  useEffect(() => void Object.assign(kept, { games: sort, text }), [sort, text]);
  const all = useMemo(() => list.games.filter((g) => g.state !== "archived"), [list]);
  const notes = useMemo(() => new Map(all.map((g) => [g.path, notesOf(g, cmp)])), [all, cmp]);
  const note = (g: BangjuGame) => (notes.get(g.path) ?? []).join(" · ");
  const rows = useMemo(
    () => sortGames(all.filter((g) => hasWords(text, g.name, g.folder, gameKind(g), g.info?.title, g.info?.maker, numberOf(g), g.path)), sort.key, sort.desc, note),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [all, notes, text, sort],
  );
  const icon = useFileIcons(api, useMemo(() => all.map((g) => g.exe), [all]));
  const picked = all.filter((g) => sel.has(g.path));
  const row = cur ? all.find((g) => g.path === cur) : undefined;
  useStay(all.map((g) => g.path), setSel);
  const set = (keys: string[], on: boolean) => setSel((s) => setMany(s, keys, on));

  useKeys(
    !!menu,
    () => (sel.size ? (setSel(new Set()), true) : cur ? (onCur(null), true) : false),
    (one) => {
      const gs = picked.length ? picked : all.filter((g) => g.path === one);
      if (!gs.length || acts.busy) return false;
      acts.remove(gs);
      return true;
    },
  );

  const openMenu = (e: RowClick, g: BangjuGame) => {
    e.preventDefault();
    const many = sel.has(g.path) ? picked : [g];
    const items: MenuItem[] = [];
    if (many.length === 1) {
      if (acts.appOf(g)) items.push({ label: "켜기", onClick: () => acts.play(g) });
      items.push(
        { label: "게임 정보…", onClick: () => acts.info(g) },
        { label: "폴더 열기", onClick: () => acts.open(g.path) },
        { label: "경로 복사", onClick: () => acts.copy(g.path) },
        { label: "세이브 백업", separatorBefore: true, disabled: acts.busy, onClick: () => acts.backup([g]) },
        { label: "작품 정보 찾기", disabled: acts.finding, onClick: () => acts.findInfo([g]) },
        { label: "작품 고르기 · 표지 바꾸기…", onClick: () => acts.pickWork(g) },
        { label: "레지스트리 흔적 찾기", onClick: () => acts.traces(g) },
        { label: "압축 보관…", separatorBefore: true, disabled: acts.busy || !g.can_archive, onClick: () => acts.archive(g) },
        { label: "게임이 아니에요", disabled: acts.busy, onClick: () => acts.notGame([g]) },
        { label: "지우기…", deleteKey: true, danger: true, disabled: acts.busy, onClick: () => acts.remove([g]) },
      );
    } else {
      const n = `선택한 ${num(many.length)}개 `;
      items.push(
        { label: n + "세이브 백업", disabled: acts.busy, onClick: () => acts.backup(many) },
        { label: n + "작품 정보 찾기", disabled: acts.finding, onClick: () => acts.findInfo(many) },
        { label: "경로 복사", onClick: () => acts.copy(many.map((x) => x.path).join("\n")) },
        { label: `선택한 ${num(many.length)}개는 게임이 아니에요`, separatorBefore: true, disabled: acts.busy, onClick: () => acts.notGame(many) },
        { label: n + "지우기…", deleteKey: true, danger: true, disabled: acts.busy, onClick: () => acts.remove(many) },
      );
    }
    setMenu({ x: e.clientX, y: e.clientY, title: g.name, items });
  };

  const w = wide();
  return (
    <>
      <div className="tk-tools">
        <input className="text-input gm-find" value={text} placeholder="이름·형식·만든 곳·번호로 찾기" aria-label="게임 찾기" title="띄어 쓴 단어가 모두 든 줄만 보여요. 한글 첫소리(ㅇㅅㅇㅇㄱ)로도 찾아요" spellCheck={false} onChange={(e) => setText(e.target.value)} />
        {tools}
        <span className="muted tk-count">
          게임 {num(rows.length)}개{rows.length < all.length && ` / ${num(all.length)}개`} · {fmtSize(rows.reduce((a, g) => a + g.size, 0))}
        </span>
      </div>
      <div className={"tk-main" + (row ? " with-detail" : "")}>
        <GameTable<BangjuGame, GameSort>
          label="게임"
          rows={rows}
          keyOf={(g) => g.path}
          titleOf={(g) => [g.name, g.info?.title].filter(Boolean).join("\n") + "\n" + g.path}
          sel={sel}
          onSel={set}
          onAll={(on) => setSel(on ? new Set(rows.map((g) => g.path)) : new Set())}
          sort={sort}
          onSort={(k) => setSort((s) => nextSort(s, k, k === "size" || k === "last_save"))}
          cur={cur}
          onCur={onCur}
          onOpen={acts.info}
          onMenu={openMenu}
          disabled={acts.busy}
          empty={text ? "찾는 게임이 없어요." : "게임이 없어요. 위에서 게임 폴더를 넣고 [게임 찾기]를 눌러 주세요."}
          cols={[
            {
              key: "name", label: "이름", w: 208 + w * 0.3,
              cell: (g) => (
                <span className="us-name">
                  <RowIcon src={icon(g.exe)} name={g.name} />
                  <span>{g.name}</span>
                </span>
              ),
            },
            { key: "kind", label: "형식", w: 104, cell: gameKind },
            { key: "size", label: "용량", w: 78, right: true, cell: (g) => fmtSize(g.size) },
            { key: "last_save", label: "마지막 세이브", w: 122, cell: (g) => (g.last_save ? fmtWhen(g.last_save) : <span className="muted">—</span>) },
            { key: "maker", label: "만든 곳", w: 96 + w * 0.15, cell: (g) => g.info?.maker ?? "" },
            { key: "note", label: "참고", w: 120, cell: (g) => <span className="gm-note">{note(g)}</span> },
            { key: "path", label: "위치", w: 170 + w * 0.45, cell: (g) => <MiddleEllipsis text={g.path} /> },
          ]}
        />
        {row && <GameDetail g={row} cmp={cmp} acts={acts} icon={icon(row.exe)} onClose={() => onCur(null)} />}
      </div>
      <PickBar n={picked.length} size={picked.reduce((a, g) => a + g.size, 0)} hint="줄을 누르면 자세히, 더블클릭하면 게임 정보가 나와요" onClear={() => setSel(new Set())}>
        {picked.length > 0 && (
          <button className="btn" disabled={acts.busy} onClick={() => acts.backup(picked)}>
            세이브 백업
          </button>
        )}
        <button className="btn primary" disabled={!picked.length || acts.busy} onClick={() => acts.remove(picked)} title="Delete">
          지우기…{picked.length > 0 && ` (${num(picked.length)})`}
        </button>
      </PickBar>
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    </>
  );
}

function GameDetail({ g, cmp, acts, icon, onClose }: { g: BangjuGame; cmp: GameCompare | null; acts: GameActs; icon?: string; onClose: () => void }) {
  const k = normPath(g.path);
  const zips = cmp?.archives.filter((a) => a.folder && normPath(a.folder) === k) ?? [];
  const twins = cmp?.pairs.filter((p) => p.sides.some((s) => normPath(s.path) === k)) ?? [];
  const files = g.saves.filter((s) => !s.registry);
  return (
    <DetailBox icon={<RowIcon src={icon} name={g.name} />} name={g.name} onClose={onClose}>
      <div className="tk-detail-acts">
        {acts.appOf(g) && (
          <button className="btn small primary" onClick={() => acts.play(g)}>
            켜기
          </button>
        )}
        <button className="btn small" onClick={() => acts.info(g)}>
          게임 정보…
        </button>
        <button className="btn small" onClick={() => acts.open(g.path)}>
          폴더 열기
        </button>
        <button className="btn small" disabled={acts.busy} onClick={() => acts.backup([g])}>
          세이브 백업
        </button>
        <button className="btn small" disabled={acts.busy || !g.can_archive} title={g.can_archive ? undefined : g.why} onClick={() => acts.archive(g)}>
          압축 보관…
        </button>
        <button className="btn small" onClick={() => acts.traces(g)} title="다시 설치해도 이상할 때, 이 게임 이름으로 남은 레지스트리를 찾아요 (찾기만 해요)">
          레지스트리 흔적 찾기
        </button>
        <button className="btn small" disabled={acts.busy} onClick={() => acts.remove([g])}>
          지우기…
        </button>
      </div>
      {g.steam_managed ? <p>Steam이 설치한 게임이에요. 지울 때는 Steam에서 지워요.</p> : g.installer && <p>설치형 게임이에요. 지울 때는 그 게임의 제거 프로그램을 써요.</p>}
      {zips.map((z) => (
        <p key={z.path}>
          압축파일이 있어요 ({ZIP_TEXT[z.status]} · {fmtSize(z.size)}){" "}
          <button className="link-btn inline" onClick={() => acts.go("zips", z.path)}>
            보기
          </button>
        </p>
      ))}
      {twins.map((p) => (
        <p key={p.n}>
          거의 같은 게임 폴더가 하나 더 있어요{" "}
          <button className="link-btn inline" onClick={() => acts.go("twins", String(p.n))}>
            보기
          </button>
        </p>
      ))}
      <Facts
        rows={[
          ["형식", gameKind(g)],
          ["상태", stateLabel(g)],
          ["작품", g.info ? [g.info.title, g.info.maker].filter(Boolean).join(" · ") : acts.infoOn ? infoStateText(g) : ""],
          ["번호", numberOf(g)],
          ["용량", `${fmtSize(g.size)} · 파일 ${num(g.files)}개`],
          ["마지막 세이브", g.last_save ? fmtWhen(g.last_save) : "세이브를 찾지 못했어요"],
          [
            "세이브 위치",
            files.length > 0 &&
              files.slice(0, 4).map((s) => (
                <button key={s.path} className="link-btn inline gm-path" title={s.path} onClick={() => acts.open(s.path)}>
                  {s.path}
                </button>
              )),
          ],
          ["위치", g.path],
        ]}
      />
    </DetailBox>
  );
}

// ---------------------------------------------------------------- 압축파일 ↔ 풀린 폴더
export function ZipsPage({ cmp, acts, left: stay, cur, onCur }: { cmp: GameCompare; acts: GameActs; /** 방금 못 옮긴 것 (선택을 푼다) */ left: string[]; cur: string | null; onCur: (k: string | null) => void }) {
  const [sort, setSort] = useState(kept.zips);
  const [others, setOthers] = useState(kept.others);
  const [text, setText] = useState("");
  const [sel, setSel] = useState(kept.zipSel);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [left, setLeft] = useState(0);
  useEffect(() => void Object.assign(kept, { zips: sort, others, zipSel: sel }), [sort, others, sel]);
  useEffect(() => {
    const before = kept.zipScan === cmp.scan ? kept.zipSeen : new Set<string>();
    const same = kept.zipScan === cmp.scan;
    kept.zipScan = cmp.scan;
    kept.zipSeen = new Set(cmp.archives.map((a) => a.path));
    setSel((s) => firstZips(cmp.archives, before, same ? s : new Set()));
  }, [cmp]);
  useEffect(() => {
    if (stay.length) setSel((s) => setMany(s, stay, false));
  }, [stay]);
  const seen = useMemo(() => cmp.archives.filter((a) => others || a.game), [cmp, others]);
  const rows = useMemo(() => sortZips(seen.filter((a) => hasWords(text, zipName(a), a.folder && baseName(a.folder), a.engine)), sort.key, sort.desc), [seen, text, sort]);
  const byKey = useMemo(() => new Map(seen.map((a) => [a.path, a])), [seen]);
  const picked = seen.filter((a) => sel.has(a.path));
  const row = cur ? cmp.archives.find((a) => a.path === cur) : undefined;
  const hidden = cmp.archives.length - cmp.archives.filter((a) => a.game).length;
  const set = (keys: string[], on: boolean) => {
    const p = on ? pickableZips(byKey, keys) : { keys, left: 0 };
    setLeft(p.left);
    setSel((s) => setMany(s, p.keys, on));
  };
  const full = rows.filter((a) => a.status === "full");

  useKeys(
    !!menu,
    () => (picked.length ? (setSel(new Set()), true) : cur ? (onCur(null), true) : false),
    (one) => {
      const zs = picked.length ? picked : seen.filter((a) => a.path === one);
      if (!zs.length || acts.busy) return false;
      acts.holdZips(zs);
      return true;
    },
  );
  const openMenu = (e: RowClick, a: ZipRow) => {
    e.preventDefault();
    const many = sel.has(a.path) ? picked : [a];
    const items: MenuItem[] = [{ label: "압축파일 위치 열기", onClick: () => acts.open(a.path) }];
    if (a.folder) items.push({ label: "풀린 폴더 열기", onClick: () => acts.open(a.folder) });
    items.push(
      { label: "경로 복사", onClick: () => acts.copy(many.map((x) => x.path).join("\n")) },
      { label: many.length > 1 ? `선택한 압축파일 ${num(many.length)}개 지우기…` : "압축파일 지우기…", separatorBefore: true, deleteKey: true, danger: true, disabled: acts.busy, onClick: () => acts.holdZips(many) },
    );
    setMenu({ x: e.clientX, y: e.clientY, title: zipName(a), items });
  };
  const w = wide();
  return (
    <>
      <div className="tk-tools">
        <input className="text-input gm-find" value={text} placeholder="이름으로 찾기" aria-label="압축파일 이름으로 찾기" spellCheck={false} onChange={(e) => setText(e.target.value)} />
        <button className="btn small" disabled={!full.length || acts.busy} onClick={() => setSel((s) => setMany(s, full.map((a) => a.path), true))}>
          다 풀린 것 모두 선택
        </button>
        {hidden > 0 && (
          <label className="check pg-hidden" title="압축파일 안의 파일 이름을 보고 게임인지 정해요. 게임이 아닌 것은 숨겨 둬요">
            <input type="checkbox" checked={others} onChange={(e) => setOthers(e.target.checked)} />
            게임이 아닌 것도 보기 ({num(hidden)})
          </label>
        )}
        <span className="muted tk-count">
          압축파일 {num(rows.length)}개 · {fmtSize(rows.reduce((a, r) => a + r.size, 0))}
        </span>
      </div>
      <p className="muted tk-note">압축을 풀고 나서 남은 압축파일을 찾아요. '다 풀려 있음'은 안의 파일이 모두 폴더에 그대로 있다는 뜻이라 지워도 게임은 남아요.</p>
      <div className={"tk-main" + (row ? " with-detail" : "")}>
        <GameTable<ZipRow, ZipSort>
          label="압축파일"
          rows={rows}
          keyOf={(a) => a.path}
          titleOf={(a) => a.path}
          sel={sel}
          onSel={set}
          onAll={(on) => (on ? set(rows.map((a) => a.path), true) : setSel(new Set()))}
          sort={sort}
          onSort={(k) => setSort((s) => nextSort(s, k, k === "size" || k === "percent"))}
          cur={cur}
          onCur={onCur}
          onMenu={openMenu}
          disabled={acts.busy}
          empty={text ? "찾는 압축파일이 없어요." : cmp.archives.length ? "게임 압축파일은 없어요." : "게임 폴더 안에 압축파일이 없어요."}
          cols={[
            { key: "name", label: "압축파일", w: 260 + w * 0.35, cell: zipName },
            { key: "size", label: "크기", w: 78, right: true, cell: (a) => fmtSize(a.size) },
            { key: "status", label: "상태", w: 116, cell: (a) => <span className={"gm-zip " + a.status}>{ZIP_TEXT[a.status]}</span> },
            { key: "percent", label: "풀린 정도", w: 84, right: true, cell: (a) => (a.status === "none" ? "" : `${a.percent}%`) },
            { key: "folder", label: "풀린 폴더", w: 260 + w * 0.6, cell: (a) => (a.folder ? <MiddleEllipsis text={a.folder} /> : "") },
          ]}
        />
        {row && (
          <DetailBox name={zipName(row)} onClose={() => onCur(null)}>
            <div className="tk-detail-acts">
              <button className="btn small" onClick={() => acts.open(row.path)}>
                압축파일 위치 열기
              </button>
              {row.folder && (
                <button className="btn small" onClick={() => acts.open(row.folder)}>
                  풀린 폴더 열기
                </button>
              )}
              <button className="btn small" disabled={acts.busy} onClick={() => acts.holdZips([row])}>
                지우기…
              </button>
            </div>
            <p className={"gm-zip " + row.status}>
              <b>{ZIP_TEXT[row.status]}</b>
              {row.total > 0 && row.status !== "none" && ` — 파일 ${num(row.total)}개 중 ${num(row.matched)}개가 그대로 있어요`}
            </p>
            {row.note && <p>{row.note}</p>}
            {row.missing.length > 0 && (
              <>
                <p className="muted">폴더에 없거나 크기가 다른 파일 {row.total - row.matched > row.missing.length ? `(${num(row.total - row.matched)}개 중 앞의 ${num(row.missing.length)}개)` : ""}</p>
                <ul className="gm-files selectable">
                  {row.missing.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              </>
            )}
            <Facts
              rows={[
                ["크기", fmtSize(row.size)],
                ["받은 날", row.mtime ? fmtWhen(row.mtime) : ""],
                ["형식", row.engine],
                ["이름 글자", row.encoding],
                ["풀린 폴더", row.folder],
                ["위치", row.path],
              ]}
            />
          </DetailBox>
        )}
      </div>
      <PickBar
        n={picked.length}
        size={picked.reduce((a, r) => a + r.size, 0)}
        hint={left ? `덜 풀린 것 ${num(left)}개는 뺐어요. 지우려면 하나씩 선택해 주세요` : "줄을 누르면 자세히 볼 수 있어요. 지울 압축파일은 왼쪽 칸에서 선택해 주세요"}
        onClear={() => setSel(new Set())}
      >
        {picked.length > 0 && left > 0 && <span className="muted gm-left">덜 풀린 것 {num(left)}개는 뺐어요</span>}
        <button className="btn primary" disabled={!picked.length || acts.busy} onClick={() => acts.holdZips(picked)} title="Delete">
          압축파일 지우기…{picked.length > 0 && ` (${num(picked.length)})`}
        </button>
      </PickBar>
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    </>
  );
}

// ---------------------------------------------------------------- 같은 게임 두 벌
export function TwinsPage({ cmp, acts, cur, onCur }: { cmp: GameCompare; acts: GameActs; cur: string | null; onCur: (k: string | null) => void }) {
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [menu, setMenu] = useState<Menu | null>(null);
  const w = wide();
  const { widths } = useColumnWidths([260 + w * 0.35, 78, 190, 280 + w * 0.6]);
  const grid = { gridTemplateColumns: `28px ${widths.map((x) => x + "px").join(" ")}` };
  const pairs = cmp.pairs;
  const icon = useFileIcons(acts.api, useMemo(() => pairs.flatMap((p) => p.sides.map((s) => s.exe)), [pairs]));
  useStay(pairs.flatMap((p) => [sideKey(p, 0), sideKey(p, 1)]), setSel);
  const { items, both } = twinPicks(pairs, sel);
  const row = pairs.find((p) => String(p.n) === cur);
  /** 한쪽을 고르면 다른 쪽은 빠진다. 끌어서 둘 다 골랐으면 아래에서 알려 준다. */
  const one = (p: TwinRow, i: number) =>
    setSel((s) => {
      const n = new Set(s);
      n.delete(sideKey(p, 1 - i));
      if (!n.delete(sideKey(p, i))) n.add(sideKey(p, i));
      return n;
    });
  const pick = useDragPick({ isOn: (k) => sel.has(k), set: (keys, on) => setSel((s) => setMany(s, keys, on)), disabled: acts.busy });
  const size = pairs.reduce((a, p) => a + p.sides.reduce((x, s, i) => x + (sel.has(sideKey(p, i)) ? s.size : 0), 0), 0);
  const go = () => items.length && !both && !acts.busy && acts.removeTwins(items);
  useKeys(
    !!menu,
    () => (sel.size ? (setSel(new Set()), true) : cur ? (onCur(null), true) : false),
    (key) => {
      if (acts.busy) return false;
      if (sel.size) return !!go() || true;
      const [n, i] = (key ?? "").split(":").map(Number);
      const p = pairs.find((x) => x.n === n);
      if (!p || !(i in p.sides)) return false;
      acts.removeTwins([{ path: p.sides[i].path, keep: p.sides[1 - i].path }]);
      return true;
    },
  );
  const openMenu = (e: RowClick, p: TwinRow, i: number) => {
    e.preventDefault();
    const s = p.sides[i];
    setMenu({
      x: e.clientX,
      y: e.clientY,
      title: s.folder,
      items: [
        { label: "폴더 열기", onClick: () => acts.open(s.path) },
        { label: "경로 복사", onClick: () => acts.copy(s.path) },
        { label: "이쪽 지우기… (다른 쪽은 남겨요)", separatorBefore: true, deleteKey: true, danger: true, disabled: acts.busy, onClick: () => acts.removeTwins([{ path: s.path, keep: p.sides[1 - i].path }]) },
      ],
    });
  };
  return (
    <>
      <p className="muted tk-note">거의 같은 게임 폴더가 두 개인 것이에요 (원본과 한글 패치한 것, 복사해 둔 것 등). 지울 쪽만 선택하면 다른 쪽은 그대로 남아요. 세이브가 어느 쪽에 있는지 먼저 봐 주세요.</p>
      <div className={"tk-main" + (row ? " with-detail" : "")}>
        <div className="candidate-list us-list tk-list" role="table" aria-label="같은 게임 두 벌" {...pick}>
          <div className="table-inner">
            {pairs.map((p) => {
              const late = newerSide(p);
              return (
                <div key={p.n} role="rowgroup" className="gm-pair">
                  <button className={"tk-group" + (cur === String(p.n) ? " on" : "")} onClick={() => onCur(cur === String(p.n) ? null : String(p.n))} title="누르면 무엇이 다른지 볼 수 있어요">
                    <b>{Math.floor(p.similarity * 100)}% 같아요</b>
                    <span className="muted">
                      같은 파일 {num(p.same)}개{p.changed > 0 && ` · 내용이 다른 파일 ${num(p.changed)}개`}
                    </span>
                    <span className="link-btn inline">차이 보기</span>
                  </button>
                  {p.sides.map((s, i) => {
                    const k = sideKey(p, i);
                    return (
                      <div
                        key={k}
                        role="row"
                        data-pick={k}
                        tabIndex={0}
                        aria-selected={sel.has(k)}
                        style={grid}
                        className={"candidate rn-line tk-line" + (sel.has(k) ? " picked" : "")}
                        title={s.path}
                        onDoubleClick={() => acts.open(s.path)}
                        onContextMenu={(e) => openMenu(e, p, i)}
                      >
                        <input type="checkbox" tabIndex={-1} aria-label={`${s.folder} 선택`} checked={sel.has(k)} disabled={acts.busy} onChange={() => one(p, i)} />
                        <span className="us-name">
                          <RowIcon src={icon(s.exe)} name={s.name} />
                          <span>{s.folder}</span>
                        </span>
                        <span className="candidate-num">{fmtSize(s.size)}</span>
                        <span className="gm-cell">
                          {s.last_save ? `세이브 ${fmtWhen(s.last_save)}` : <span className="muted">세이브 없음</span>}
                          {late === i && <em className="gm-new">더 최근</em>}
                        </span>
                        <span className="gm-cell">
                          <MiddleEllipsis text={s.path} />
                        </span>
                      </div>
                    );
                  })}
                </div>
              );
            })}
            {!pairs.length && <div className="empty">두 벌 있는 게임은 없어요.</div>}
          </div>
        </div>
        {row && (
          <DetailBox name="무엇이 다른가요" onClose={() => onCur(null)}>
            {row.sides.map((s, i) => (
              <div key={s.path} className="gm-side">
                <b>{s.folder}</b>
                <span className="muted">
                  {fmtSize(s.size)} · {s.last_save ? `세이브 ${fmtWhen(s.last_save)}` : "세이브 없음"}
                </span>
                <span className="muted">여기에만 있는 파일 {num(i ? row.only_b : row.only_a)}개</span>
                <span className="tk-detail-acts">
                  <button className="btn small" onClick={() => acts.open(s.path)}>
                    폴더 열기
                  </button>
                  <button className="btn small" disabled={acts.busy} onClick={() => acts.removeTwins([{ path: s.path, keep: row.sides[1 - i].path }])}>
                    이쪽 지우기…
                  </button>
                </span>
              </div>
            ))}
            <p className="muted">
              같은 파일 {num(row.same)}개 · 내용이 다른 파일 {num(row.changed)}개
            </p>
            {row.examples.length > 0 && (
              <ul className="gm-files selectable">
                {row.examples.map((x) => (
                  <li key={x}>{x}</li>
                ))}
              </ul>
            )}
          </DetailBox>
        )}
      </div>
      <PickBar n={sel.size} size={size} hint="지울 쪽만 왼쪽 칸에서 선택해 주세요" onClear={() => setSel(new Set())}>
        {both > 0 && <span className="gm-both">두 쪽을 다 선택한 게임이 {num(both)}개 있어요. 한쪽만 선택해 주세요</span>}
        <button className="btn primary" disabled={!items.length || both > 0 || acts.busy} onClick={go} title="Delete">
          선택한 쪽 지우기…{items.length > 0 && !both && ` (${num(items.length)})`}
        </button>
      </PickBar>
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    </>
  );
}

// ---------------------------------------------------------------- 압축 보관한 게임
type PackedSort = "name" | "state" | "size" | "packed" | "when" | "archive";
export function PackedPage({ list, acts, cur, onCur, onDir }: { list: BangjuGameList; acts: GameActs; cur: string | null; onCur: (k: string | null) => void; onDir: () => void }) {
  const [sort, setSort] = useState(kept.packed);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [menu, setMenu] = useState<Menu | null>(null);
  useEffect(() => void (kept.packed = sort), [sort]);
  const all = useMemo(() => list.games.filter((g) => g.archive), [list]);
  const keyOf = (g: BangjuGame) => g.archive!.archive;
  const rows = useMemo(() => {
    const val = (g: BangjuGame) =>
      ({ name: g.name, state: g.state, size: g.archive!.size, packed: g.archive!.archive_size, when: g.archive!.updated || g.archive!.archived, archive: g.archive!.archive })[sort.key ?? "name"];
    const out = [...all].sort((a, b) => compare(val(a), val(b)) || compare(a.name, b.name));
    return sort.desc ? out.reverse() : out;
  }, [all, sort]);
  useStay(all.map(keyOf), setSel);
  const picked = all.filter((g) => sel.has(keyOf(g)));
  const row = cur ? all.find((g) => keyOf(g) === cur) : undefined;
  useKeys(
    !!menu,
    () => (sel.size ? (setSel(new Set()), true) : cur ? (onCur(null), true) : false),
    (one) => {
      const gs = picked.length ? picked : all.filter((g) => keyOf(g) === one);
      if (!gs.length || acts.busy) return false;
      acts.dropPacked(gs);
      return true;
    },
  );
  const openMenu = (e: RowClick, g: BangjuGame) => {
    e.preventDefault();
    const many = sel.has(keyOf(g)) ? picked : [g];
    const items: MenuItem[] = [];
    if (many.length === 1) {
      if (g.can_unpack) items.push({ label: "풀기…", disabled: acts.busy, onClick: () => acts.unpack(g) });
      if (g.state !== "archived") items.push({ label: "게임 폴더 열기", onClick: () => acts.open(g.path) });
      items.push({ label: "게임 정보…", onClick: () => acts.info(g) }, { label: "압축본 위치 열기", onClick: () => acts.open(keyOf(g)) });
    }
    items.push({ label: many.length > 1 ? `선택한 압축본 ${num(many.length)}개 지우기…` : "압축본 지우기…", separatorBefore: true, deleteKey: true, danger: true, disabled: acts.busy, onClick: () => acts.dropPacked(many) });
    setMenu({ x: e.clientX, y: e.clientY, title: g.name, items });
  };
  const w = wide();
  const size = all.reduce((a, g) => a + g.archive!.size, 0);
  const packed = all.reduce((a, g) => a + g.archive!.archive_size, 0);
  return (
    <>
      <div className="tk-tools gm-dir">
        <span>
          압축본 둘 곳: {list.archive_dir ? <span className="bj-path">{list.archive_dir}</span> : <b>아직 안 정했어요</b>}
          {list.archive_dir && list.archive_free >= 0 && <span className="muted"> (남은 공간 {fmtSize(list.archive_free)})</span>}
        </span>
        <button className="btn small" disabled={acts.busy} onClick={onDir} title="앞으로 만들 압축본을 둘 폴더예요. 이미 만든 압축본은 옮기지 않아요">
          {list.archive_dir ? "바꾸기…" : "선택…"}
        </button>
        {list.archive_dir && (
          <button className="btn small" onClick={() => acts.open(list.archive_dir)}>
            폴더 열기
          </button>
        )}
        {all.length > 0 && (
          <span className="muted tk-count">
            {num(all.length)}개 · 원래 {fmtSize(size)} → 압축본 {fmtSize(packed)}
          </span>
        )}
      </div>
      <div className={"tk-main" + (row ? " with-detail" : "")}>
        <GameTable<BangjuGame, PackedSort>
          label="압축 보관한 게임"
          rows={rows}
          keyOf={keyOf}
          titleOf={keyOf}
          sel={sel}
          onSel={(keys, on) => setSel((s) => setMany(s, keys, on))}
          onAll={(on) => setSel(on ? new Set(rows.map(keyOf)) : new Set())}
          sort={sort}
          onSort={(k) => setSort((s) => nextSort(s, k, k === "size" || k === "packed" || k === "when"))}
          cur={cur}
          onCur={onCur}
          onOpen={(g) => (g.can_unpack ? acts.unpack(g) : acts.info(g))}
          onMenu={openMenu}
          disabled={acts.busy}
          empty="압축 보관한 게임이 없어요. 게임 목록에서 오른쪽 클릭 → [압축 보관…]을 눌러 주세요."
          cols={[
            { key: "name", label: "이름", w: 230 + w * 0.35, cell: (g) => g.name },
            { key: "state", label: "상태", w: 120, cell: (g) => (g.state === "archived" ? "📦 압축본만 있음" : "풀려 있음") },
            { key: "size", label: "원래 크기", w: 84, right: true, cell: (g) => fmtSize(g.archive!.size) },
            { key: "packed", label: "압축본", w: 84, right: true, cell: (g) => fmtSize(g.archive!.archive_size) },
            { key: "when", label: "보관한 날", w: 122, cell: (g) => fmtWhen(g.archive!.updated || g.archive!.archived) },
            { key: "archive", label: "압축본 위치", w: 240 + w * 0.6, cell: (g) => <MiddleEllipsis text={g.archive!.archive} /> },
          ]}
        />
        {row && (
          <DetailBox name={row.name} onClose={() => onCur(null)}>
            <div className="tk-detail-acts">
              {row.can_unpack && (
                <button className="btn small primary" disabled={acts.busy} onClick={() => acts.unpack(row)}>
                  풀기…
                </button>
              )}
              <button className="btn small" onClick={() => acts.info(row)}>
                게임 정보…
              </button>
              <button className="btn small" onClick={() => acts.open(keyOf(row))}>
                압축본 위치 열기
              </button>
              <button className="btn small" disabled={acts.busy} onClick={() => acts.dropPacked([row])}>
                압축본 지우기…
              </button>
            </div>
            <p>{row.state === "archived" ? "게임 폴더는 압축본으로 묶여 있어요. 풀면 원래 위치에 풀려요." : "게임 폴더가 풀려 있어요. 압축본도 그대로 있어요."}</p>
            <Facts
              rows={[
                ["형식", gameKind(row)],
                ["원래 크기", `${fmtSize(row.archive!.size)} · 파일 ${num(row.archive!.files)}개`],
                ["압축본", fmtSize(row.archive!.archive_size)],
                ["보관한 날", fmtWhen(row.archive!.archived)],
                ["마지막으로 바뀐 날", row.archive!.updated !== row.archive!.archived ? fmtWhen(row.archive!.updated) : ""],
                ["원래 위치", row.path],
                ["압축본 위치", keyOf(row)],
                ["게임 폴더 밖의 세이브", row.archive!.saves_outside.join("\n")],
              ]}
            />
          </DetailBox>
        )}
      </div>
      <PickBar n={picked.length} size={picked.reduce((a, g) => a + g.archive!.archive_size, 0)} hint="더블클릭하면 풀 수 있어요" onClear={() => setSel(new Set())}>
        <button className="btn" disabled={picked.length !== 1 || !picked[0].can_unpack || acts.busy} onClick={() => acts.unpack(picked[0])}>
          풀기…
        </button>
        <button className="btn primary" disabled={!picked.length || acts.busy} onClick={() => acts.dropPacked(picked)} title="Delete">
          압축본 지우기…{picked.length > 0 && ` (${num(picked.length)})`}
        </button>
      </PickBar>
      {menu && <ContextMenu {...menu} onClose={() => setMenu(null)} />}
    </>
  );
}
