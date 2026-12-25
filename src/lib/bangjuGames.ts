// 0.4.0 (A단계 3단계): 모아 게임 줄 ↔ 방주가 아는 게임 (방주 1.5.0 games.list) 맞추기.
// 순수 함수만 — 화면은 components/GameTools.tsx.

import type { AppView, BangjuGame, GameGroup, GameMark, GameSub, GameWork } from "./types";

/** 윈도우 경로 비교용: 소문자, `\` 구분, 끝 구분자 없음. */
export function normPath(p: string): string {
  return p.trim().replace(/\//g, "\\").replace(/\\+$/, "").toLowerCase();
}

/** path 가 folder 자체이거나 그 안에 있는지. */
export function isUnder(path: string, folder: string): boolean {
  const p = normPath(path);
  const f = normPath(folder);
  return !!f && (p === f || p.startsWith(f + "\\"));
}

/** 게임 폴더 → 게임. 모아 줄마다 찾을 때 쓴다. */
export interface GameIndex {
  byFolder: Map<string, BangjuGame>;
  bySteam: Map<string, BangjuGame>;
}

export function indexGames(games: BangjuGame[]): GameIndex {
  const byFolder = new Map<string, BangjuGame>();
  const bySteam = new Map<string, BangjuGame>();
  for (const g of games) {
    if (g.path) byFolder.set(normPath(g.path), g);
    if (g.steam_appid) bySteam.set(g.steam_appid, g);
  }
  return { byFolder, bySteam };
}

/** 이 모아 줄이 방주가 아는 게임인지: 실행 파일·바로 가기 대상이 게임 폴더 안이거나, 같은 Steam 게임. */
export function matchGame(app: AppView, idx: GameIndex): BangjuGame | undefined {
  for (const p of [app.target, app.location ?? ""]) {
    if (!p) continue;
    // 위로 올라가며 게임 폴더를 찾는다 (D:\Games\A\bin\x64\a.exe → D:\Games\A)
    let cur = normPath(p);
    for (let i = 0; i < 8 && cur; i++) {
      const g = idx.byFolder.get(cur);
      if (g) return g;
      const cut = cur.lastIndexOf("\\");
      if (cut <= 2) break;
      cur = cur.slice(0, cut);
    }
  }
  const m = /^steam:\/\/rungameid\/(\d+)/i.exec(app.target);
  return m ? idx.bySteam.get(m[1]) : undefined;
}

/** 실행 중인지: 모아 줄의 실행 파일이 돌고 있거나, 게임 폴더 안의 무엇이든 돌고 있으면. */
export function isRunning(app: AppView, game: BangjuGame | undefined, running: string[]): boolean {
  if (!running.length) return false;
  const t = normPath(app.target);
  if (t.endsWith(".exe") && running.some((r) => normPath(r) === t)) return true;
  return !!game && running.some((r) => isUnder(r, game.path));
}

/** 형식 글: 엔진 · 받은 곳 (엔진 모름이면 받은 곳만). */
export function gameKind(g: BangjuGame): string {
  const engine = g.engine && g.engine !== "엔진 모름" ? g.engine : "";
  return [engine, g.platform].filter(Boolean).join(" · ") || (g.engine ? "엔진 모름" : "");
}

export function stateLabel(g: BangjuGame): string {
  if (g.state === "archived") return "📦 압축 보관됨";
  if (g.state === "unpacked") return "풀려 있음 (압축본도 있어요)";
  return g.can_archive ? "압축 보관할 수 있어요" : "압축 보관 안 됨";
}

// ---------------------------------------------------------------- 0.5.0 (방주 1.6.0): 인터넷에서 찾은 작품 정보

/** 찾기 칸에서 같이 볼 다른 이름: 원래 제목 · 만든 곳 · 작품 번호. */
export function aliasOf(g: BangjuGame): string {
  const i = g.info;
  return [i?.title, i?.maker, i && i.site !== "own" ? i.id : "", g.code].filter(Boolean).join("\n").toLowerCase();
}

export const GROUP_LABEL: Record<GameGroup, string> = {
  "": "안 나눔",
  maker: "만든 곳",
  genre: "장르",
  year: "나온 해",
  kind: "형식",
  mark: "분류",
};

/** 이 게임이 들어갈 칸 ("" = 모름). 장르는 여러 개라 칸 대신 고르기 버튼으로 쓴다 (genresOf). */
function groupKey(g: BangjuGame | undefined, by: GameGroup): string {
  if (!g) return "";
  if (by === "maker") return g.info?.maker ?? "";
  if (by === "year") return /^\d{4}/.exec(g.info?.date ?? "")?.[0] ?? "";
  if (by === "kind") return g.engine && g.engine !== "엔진 모름" ? g.engine : "";
  return "";
}

// ---------------------------------------------------------------- 0.7.0: 일본어 환경
/** 일본어 환경이 필요한 게임이 많은 형식(옛 엔진). 쯔구르 MV·MZ, Unity, Ren'Py 같은 요즘 것은 보통 필요 없다. */
const JA_ENGINES =
  /키리키리|시글루스|RealLive|NScripter|Artemis|BGI|AdvHD|CatSystem2|YU-RIS|QLIE|Majiro|Softpal|EntisGLS|Musica|AliceSoft|FVP|Nitroplus|Malie|LiveMaker|ExHIBIT|BSXx|CIRCUS|HSP|울프 RPG|쯔구르 2000|쯔구르 XP/;

export function oftenJapanese(g: BangjuGame | undefined): boolean {
  return !!g?.engine && JA_ENGINES.test(g.engine);
}

// ---------------------------------------------------------------- 0.6.0: 정보 상태로 골라 보기 · 이름 밑 글

/** "" 모두 · found 찾음 · maybe 제목으로 찾음(확인) · missing 정보 없음(후보만·못 찾음·안 찾아봄) */
export type InfoFilter = "" | "found" | "maybe" | "missing";

export function infoKind(g: BangjuGame | undefined): InfoFilter {
  if (!g || g.info_state === undefined) return "";
  return g.info_state === "found" || g.info_state === "maybe" ? g.info_state : "missing";
}

/** 정보 상태를 사람 말로. */
export function infoStateText(g: BangjuGame): string {
  switch (g.info_state) {
    case "found":
      return g.info?.sure === "person" ? "직접 고름" : "번호로 찾음";
    case "maybe":
      return "제목으로 찾음 (확인)";
    case "pick":
      return `후보 ${g.candidates?.length ?? 0}개`;
    case "none":
      return "못 찾음";
    default:
      return "아직 안 찾아봄";
  }
}

/** 보여 줄 작품 번호: RJ… / Steam 2399220 / VNDB v17. 내 그림만 있으면 "". */
export function workNumber(w: GameWork | null | undefined): string {
  if (!w || w.site === "own") return "";
  return w.site === "dlsite" ? w.id : `${w.site_name} ${w.id}`;
}

export const SUB_LABEL: Record<GameSub, string> = { maker: "만든 곳", code: "작품 번호", title: "원래 제목", kind: "형식", played: "플레이 시간" };

/** 타일 이름 밑의 작은 글. 고른 것이 없는 게임은 형식을 보여 준다. played = 플레이 시간 글 (0.12.0, 없으면 ""). */
export function subText(g: BangjuGame, by: GameSub, played = ""): string {
  const w = g.info;
  if (by === "played" && played) return played;
  const t = by === "maker" ? w?.maker : by === "code" ? workNumber(w) || g.code : by === "title" ? w?.title : "";
  return t || gameKind(g);
}

export interface GameSection {
  title: string;
  apps: AppView[];
}

/** 분류로 나눌 때의 차례와 칸 이름 (plays.ts MARK_LABEL 과 같은 말). */
const MARK_ORDER: [GameMark, string][] = [
  ["playing", "하는 중"],
  ["want", "하고 싶은 것"],
  ["done", "다 한 것"],
  ["dropped", "그만둔 것"],
];

/** 나눠 보기. 많은 칸부터(해는 최근부터, 분류는 정한 차례), 만든 곳이 하나뿐인 것은 모아서, 모르는 것은 맨 끝에. */
export function groupGames(apps: AppView[], gameOf: (a: AppView) => BangjuGame | undefined, by: GameGroup, markOf?: (a: AppView) => GameMark | ""): GameSection[] {
  if (!by || by === "genre") return [{ title: "", apps }];
  if (by === "mark") {
    const of = (m: string) => apps.filter((a) => (markOf?.(a) ?? "") === m);
    return [...MARK_ORDER.map(([m, title]) => ({ title, apps: of(m) })), { title: "분류 없음", apps: of("") }].filter((x) => x.apps.length);
  }
  const map = new Map<string, AppView[]>();
  for (const a of apps) {
    const k = groupKey(gameOf(a), by);
    const list = map.get(k);
    if (list) list.push(a);
    else map.set(k, [a]);
  }
  const unknown = map.get("") ?? [];
  map.delete("");
  const all = [...map.entries()].map(([title, list]) => ({ title: by === "year" ? `${title}년` : title, apps: list }));
  if (by === "year") all.sort((a, b) => b.title.localeCompare(a.title));
  else all.sort((a, b) => b.apps.length - a.apps.length || a.title.localeCompare(b.title, "ko"));
  let out = all;
  if (by === "maker") {
    out = all.filter((x) => x.apps.length > 1);
    const single = new Set(all.filter((x) => x.apps.length === 1).map((x) => x.apps[0].id));
    if (single.size) out = [...out, { title: "하나뿐인 곳", apps: apps.filter((a) => single.has(a.id)) }];
  }
  if (unknown.length) out = [...out, { title: by === "kind" ? "형식을 모르는 것" : "아직 정보가 없는 것", apps: unknown }];
  return out;
}

/** 장르 고르기 버튼: 많은 것부터. */
export function genresOf(apps: AppView[], gameOf: (a: AppView) => BangjuGame | undefined): [string, number][] {
  const n = new Map<string, number>();
  for (const a of apps) for (const x of new Set(gameOf(a)?.info?.genres ?? [])) n.set(x, (n.get(x) ?? 0) + 1);
  return [...n.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "ko"));
}
