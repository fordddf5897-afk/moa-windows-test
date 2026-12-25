// 파일 변환 화면의 계산 (lib/convert.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { cautions, merge, moveTrack, newRun, progressOf, rowState, todo, toggleTrack, upscaling, type Outcome } from "../../src/lib/convert";
import type { ConvertDetails, ConvertItem, ConvertMedia, ConvertStatus, ConvertTools } from "../../src/lib/types";

const item = (path: string, kind: ConvertItem["kind"] = "image"): ConvertItem => ({ path, kind, size: 1 });
const media: ConvertMedia = { preset: "h264", quality: "good", size: "keep", gpu: false, audio: "all", audio_lang: "", denoise: "" };
const tools = (o: Partial<ConvertTools> = {}) => ({ choices: { encodes: ["h264", "h265"], audio_only: ["mp3"] }, ffmpeg: "pc", ai: "", ...o }) as ConvertTools;
const status = (o: Partial<ConvertStatus>): ConvertStatus => ({ job: "j1", state: "run", total: 3, at: 0, frac: 0, rows: [], note: "", batch: "", moved: [], ...o });

test("결과를 이어서 받아 줄마다 붙인다", () => {
  const paths = ["D:\\가.png", "D:\\나.png", "D:\\다.png"];
  const run = newRun("j1", paths);
  const index = new Map(paths.map((p, i) => [p.toLowerCase(), i]));
  const results = new Map<string, Outcome>();
  const gone = new Set<string>();
  const kinds = () => paths.map((p) => rowState(p, run, results, index).kind);
  assert.deepEqual(kinds(), ["now", "wait", "wait"]);
  merge(run, status({ rows: [[0, true, "D:\\가.jpg", 5, 50, ""]], at: 1, frac: 0.4 }), results, gone);
  assert.equal(run.got, 1);
  assert.deepEqual(kinds(), ["ok", "now", "wait"]);
  assert.equal(rowState(paths[1], run, results, index).frac, 0.4);
  // 하다가 중지 → 하던 것과 안 한 것은 '중지함', 다음에는 나머지만
  merge(run, status({ state: "stopped", rows: [[1, false, "", null, null, "멈췄어요"]], moved: [0], batch: "b" }), results, gone);
  assert.deepEqual(kinds(), ["ok", "stopped", "stopped"]);
  const t = todo(paths.map((p) => item(p)), results, gone);
  assert.deepEqual([t.all.length, t.left.length], [2, 2], "원본을 옮긴 것은 다시 하지 않는다");
  assert.equal(rowState("D:\\다른 것.png", run, results, index).kind, "none");
});

test("방주가 그 사이 새로 켜졌으면 결과를 모른다고 한다", () => {
  const run = newRun("j1", ["D:\\가.png"]);
  merge(run, { job: "" } as ConvertStatus, new Map(), new Set());
  assert.equal(run.state, "lost");
  const run2 = newRun("j1", ["D:\\가.png"]);
  merge(run2, status({ job: "j9", rows: [[0, true, "x", 1, 1, ""]] }), new Map(), new Set());
  assert.deepEqual([run2.state, run2.got], ["lost", 0]);
});

test("진행은 파일 하나가 100", () => {
  assert.deepEqual(progressOf(250, 400), { at: 2, frac: 0.5, share: 0.625 });
  assert.equal(progressOf(0, 0).share, 0);
});

test("시작 전에 알려 줄 것", () => {
  const pic = item("a.png");
  const vid = item("b.mkv", "video");
  const o = { imageSize: "keep", media, ai: "", move: false };
  assert.deepEqual(cautions(tools(), [pic, vid], o), [], "보통은 묻지 않고 시작");
  assert.match(cautions(tools({ ffmpeg: "" }), [pic, vid], o)[0], /사진 1개만/);
  assert.match(cautions(tools(), [vid], { ...o, media: { ...media, preset: "mp3" } })[0], /소리만 뽑아요/);
  assert.match(cautions(tools(), [pic], { ...o, move: true })[0], /보관함으로/);
  assert.match(cautions(tools(), [pic], { ...o, imageSize: "scale:2", ai: "photo" })[0], /일반 방법/);
  assert.deepEqual(cautions(tools({ ai: "x" }), [pic], { ...o, imageSize: "scale:2", ai: "photo" }), []);
  assert.match(cautions(tools({ ai: "x" }), [vid], { ...o, media: { ...media, size: "up:2160" }, ai: "photo" })[0], /아주 오래/);
  // 확대가 아니면 AI 를 골라 둔 것은 상관없다
  assert.deepEqual(cautions(tools(), [pic], { ...o, imageSize: "side:800", ai: "photo" }), []);
  assert.deepEqual(upscaling(tools(), "keep", { ...media, preset: "copy_mkv", size: "x2" }, [vid]), { image: false, video: false });
  assert.deepEqual(upscaling(tools(), "scale:0.5", { ...media, size: "x2" }, [pic]), { image: false, video: false }, "목록에 영상이 없다");
});

test("오디오 트랙 고르기: 빼고 넣고 순서 바꾸기", () => {
  const d = { rows: [], tracks: [1, 0, 2].map((index) => ({ index, label: "" })), keep: 2, text: "" } as ConvertDetails;
  assert.deepEqual(toggleTrack(d, 0), [1]);
  assert.deepEqual(toggleTrack(d, 2), [1, 0, 2]);
  assert.deepEqual(moveTrack(d, 0, -1), [0, 1]);
  assert.deepEqual(moveTrack(d, 1, -1), [1, 0]);
  assert.deepEqual(moveTrack(d, 2, -1), [1, 0], "안 담는 것은 못 옮긴다");
});
