// 0.13.0: 파일 변환 화면의 계산 (화면 부품 없이, tools/ui-tests 에서 시험).
// 바꾸는 일과 결과는 방주(convert.*)에 있고, 여기서는 받은 것을 줄마다 나눠 붙인다.
import type { ConvertDetails, ConvertItem, ConvertMedia, ConvertStatus, ConvertTools } from "./types";

export const low = (p: string) => p.replace(/[\\/]+$/, "").toLowerCase();

/** 방주 core/convert.py STOPPED — 하다가 중지한 파일 */
export const STOPPED = "멈췄어요";

export interface Outcome {
  ok: boolean;
  dst: string;
  size: number | null;
  /** 원본의 몇 % */
  percent: number | null;
  note: string;
}
export interface Run {
  job: string;
  paths: string[];
  /** 받은 결과 줄 수 */
  got: number;
  at: number;
  frac: number;
  text: string;
  state: "run" | "done" | "stopped" | "failed" | "lost";
  stopping: boolean;
  note: string;
  batch: string;
}

export const newRun = (job: string, paths: string[]): Run => ({ job, paths, got: 0, at: 0, frac: 0, text: "준비하는 중…", state: "run", stopping: false, note: "", batch: "" });

/** 진행 알림의 done·total (파일 하나 = 100) */
export function progressOf(done: number, total: number) {
  const at = Math.floor(done / 100);
  return { at, frac: (done % 100) / 100, share: total > 0 ? Math.min(1, done / total) : 0 };
}

/** convert.status 로 받은 것을 붙인다. 다른 변환의 것이면 결과를 알 수 없게 된 것(lost) — 방주가 그 사이 꺼졌다 켜졌다. */
export function merge(run: Run, s: ConvertStatus, results: Map<string, Outcome>, gone: Set<string>): void {
  if (s.job !== run.job) {
    run.state = "lost";
    return;
  }
  for (const [i, ok, dst, size, percent, note] of s.rows) results.set(low(run.paths[i]), { ok, dst, size, percent, note });
  run.got += s.rows.length;
  Object.assign(run, { at: s.at, frac: s.frac, state: s.state, note: s.note, batch: s.batch });
  for (const i of s.moved) gone.add(low(run.paths[i]));
}

export type RowKind = "none" | "wait" | "now" | "ok" | "fail" | "stopped";
/** 목록 한 줄의 '결과' */
export function rowState(path: string, run: Run | null, results: Map<string, Outcome>, index: Map<string, number>): { kind: RowKind; frac: number; out?: Outcome } {
  const k = low(path);
  const out = results.get(k);
  if (out) return { kind: out.ok ? "ok" : out.note === STOPPED ? "stopped" : "fail", frac: 1, out };
  const i = index.get(k);
  if (!run || i === undefined || run.state === "done") return { kind: "none", frac: 0 };
  if (run.state !== "run") return { kind: "stopped", frac: 0 };
  return i === run.at ? { kind: "now", frac: run.frac } : { kind: "wait", frac: 0 };
}

/** [변환 시작]이 할 것: 원본을 보관함으로 옮긴 것은 빼고, 아직 안 된 것과 모두. */
export function todo(items: ConvertItem[], results: Map<string, Outcome>, gone: Set<string>) {
  const all = items.filter((x) => !gone.has(low(x.path)));
  return { all, left: all.filter((x) => !results.get(low(x.path))?.ok) };
}

export const isEncode = (t: ConvertTools, preset: string) => t.choices.encodes.includes(preset);
export const isUp = (size: string) => (size.startsWith("scale:") ? Number(size.slice(6)) > 1 : size.startsWith("up:") || size.startsWith("x"));
/** 무엇을 확대하는지 (방주 convertjob.image_upscaling · media_upscaling 과 같다) */
export function upscaling(t: ConvertTools, imageSize: string, media: ConvertMedia, items: ConvertItem[]) {
  const has = (k: string) => !items.length || items.some((x) => x.kind === k);
  return { image: has("image") && isUp(imageSize), video: has("video") && isEncode(t, media.preset) && isUp(media.size) };
}

/** 시작하기 전에 알려 줄 것. 비어 있으면 바로 시작한다. */
export function cautions(t: ConvertTools, jobs: ConvertItem[], o: { imageSize: string; media: ConvertMedia; ai: string; move: boolean }): string[] {
  const n = (k: string) => jobs.filter((x) => x.kind === k).length;
  const up = upscaling(t, o.imageSize, o.media, jobs);
  const out: string[] = [];
  const media = n("video") + n("audio");
  if (media && !t.ffmpeg) out.push(`영상·소리를 바꾸는 프로그램(ffmpeg)이 없어서 사진 ${n("image").toLocaleString()}개만 바꿔요.`);
  else if (n("video") && t.choices.audio_only.includes(o.media.preset)) out.push(`영상 ${n("video").toLocaleString()}개에서 소리만 뽑아요.`);
  if (o.ai && (up.image || up.video)) {
    if (!t.ai) out.push("AI 확대 프로그램이 아직 없어서 일반 방법으로 확대해요.");
    else if (up.video && n("video")) out.push("영상을 AI로 확대하면 아주 오래 걸리고, 잠깐 쓰는 공간도 많이 필요해요. 짧은 영상으로 먼저 해 보세요.");
  }
  if (o.move) out.push("다 바꾼 뒤 원본은 보관함으로 옮겨요. [기록]에서 되돌릴 수 있고, 게임·프로그램 폴더 안의 원본은 그대로 둬요.");
  return out;
}

// ---------- 오디오 트랙 (이 파일만 따로) ----------
export const keptTracks = (d: ConvertDetails) => d.tracks.slice(0, d.keep).map((t) => t.index);
export function toggleTrack(d: ConvertDetails, index: number): number[] {
  const keep = keptTracks(d);
  return keep.includes(index) ? keep.filter((i) => i !== index) : [...keep, index];
}
export function moveTrack(d: ConvertDetails, index: number, step: -1 | 1): number[] {
  const keep = keptTracks(d);
  const i = keep.indexOf(index);
  const j = i + step;
  if (i < 0 || j < 0 || j >= keep.length) return keep;
  [keep[i], keep[j]] = [keep[j], keep[i]];
  return keep;
}
