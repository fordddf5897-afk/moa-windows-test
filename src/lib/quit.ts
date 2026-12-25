// 0.26.0 완전히 종료하기 전에 알려 줄 것 (화면 없이, `npm test`). 하던 일이 없으면 묻지 않고 바로 종료한다.
// 방주에 맡긴 긴 일은 모아가 꺼져도 방주가 끝까지 한다 (Bangju engine/counter.py: 일이 있으면 스스로 꺼지지 않는다).
// 다만 찾은 목록은 방주의 메모리에만 있어서, 방주도 따라 꺼지면 다시 찾아야 한다.

export interface Doing {
  what: string;
  /** 종료하면 어떻게 되는지 */
  note: string;
  /** 이 방주 일은 이 줄이 대신 말한다 (여러 개를 차례로 하는 창) */
  cmd?: string;
}

export interface QuitJob {
  cmd: string;
  title?: string;
  done?: number;
  total?: number;
}

/** 찾은 것이 방주의 메모리에만 있는 일 */
const LOST = new Set(["dups.scan", "photos.scan", "junk.scan", "unwrap.scan", "rules.plan", "programs.orphans", "programs.traces", "search.walk", "games.info.search"]);

export function jobLine(j: QuitJob): Doing {
  const pct = j.total ? ` ${Math.min(99, Math.floor((100 * (j.done ?? 0)) / j.total))}%` : "";
  return {
    what: `방주: ${j.title || "하는 일"}${pct}`,
    note: LOST.has(j.cmd) ? "종료하면 찾은 목록이 없어져서 다시 찾아야 해요." : "모아를 종료해도 방주가 끝까지 해요.",
  };
}

export interface QuitState {
  /** 방주가 지금 하는 긴 일. null = 있기는 한데 무엇인지 대답을 못 받았다 */
  jobs: QuitJob[] | null;
  /** 창이 스스로 알려 준 것 (여러 개를 차례로 하는 중) */
  held: Doing[];
  /** 플레이 시간을 적고 있는 게임 */
  playing: string[];
  /** 나오고 있는 노래 */
  song: string;
  /** 저장하지 않은 바탕화면 설정의 수 */
  edits: number;
}

/** 물어볼 줄들. 잃는 것이 있는 것부터 */
export function doings(s: QuitState): Doing[] {
  const out: Doing[] = [];
  if (s.edits) out.push({ what: `저장하지 않은 바탕화면 설정 ${s.edits}개`, note: "종료하면 고친 것이 사라져요." });
  out.push(...s.held);
  const said = new Set(s.held.map((h) => h.cmd));
  if (!s.jobs) out.push(...(s.held.length ? [] : [jobLine({ cmd: "" })]));
  else out.push(...s.jobs.filter((j) => !said.has(j.cmd)).map(jobLine));
  if (s.playing.length) out.push({ what: `게임: ${s.playing.join(", ")}`, note: "종료하면 플레이 시간을 더 적지 않아요. 게임은 그대로예요." });
  if (s.song) out.push({ what: `음악: ${s.song}`, note: "종료하면 멈춰요." });
  return out;
}

/** 완전히 종료하는 단축키 (Ctrl+Q). 한글 상태에서도 되게 자리(code)로 본다 */
export const isQuitKey = (e: Pick<KeyboardEvent, "ctrlKey" | "altKey" | "metaKey" | "shiftKey" | "code" | "key">) =>
  e.ctrlKey && !e.altKey && !e.metaKey && !e.shiftKey && (e.code ? e.code === "KeyQ" : e.key.toLowerCase() === "q");
