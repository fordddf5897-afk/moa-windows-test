// 화면 쪽 계산 시험: npm test (esbuild 로 묶어 node 가 돌린다 — 새 부품 없이).
import assert from "node:assert/strict";
import { test } from "node:test";
import type { AppView, BangjuGame, Play, PlayLog } from "../../src/lib/types";
import {
  agoText, allPlays, barSecs, byGame, fmtPlay, indexPlays, keysOf, markOf, ownersOf, packCandidates, periodOf, playsOf, secsOf, slicesIn, splitDays, ticksFor,
} from "../../src/lib/plays";

const T = (y: number, m: number, d: number, h = 0, min = 0) => new Date(y, m - 1, d, h, min).getTime();
const play = (o: Partial<Play>): Play => ({ game: "folder:d:\\a", name: "시험", folder: "D:\\a", app: "1", start: T(2026, 12, 20, 20), end: T(2026, 12, 20, 21), secs: 3600, ...o });
const app = (o: Partial<AppView>) => ({ id: "1", name: "시험 게임", target: "D:\\a\\g.exe", lastLaunched: 0, installed: 0, ...o }) as AppView;
const game = (o: Partial<BangjuGame>) => ({ path: "D:\\a", state: "folder", can_archive: true, running: false, size: 10, last_save: null, code: "", steam_appid: "", ...o }) as BangjuGame;

test("같은 게임은 열쇠가 바뀌어도 한 게임", () => {
  const plays = [
    play({}), // 처음에는 폴더로 적음
    play({ game: "dlsite:RJ001" }), // 같은 폴더인데 작품 번호를 알게 됨
    play({ game: "dlsite:RJ001", folder: "E:\\옮긴 곳", app: "2" }), // 폴더를 옮겨 다시 넣음
    play({ game: "steam:5", folder: "D:\\b", app: "3" }),
    play({ game: "file:c:\\desktop\\x.exe", folder: "C:\\Desktop", app: "4" }),
    play({ game: "file:c:\\desktop\\y.exe", folder: "C:\\Desktop", app: "5" }),
  ];
  const idx = indexPlays(plays);
  assert.equal(idx.groups.length, 4);
  assert.equal(playsOf(idx, ["app:2"]).length, 3);
  assert.equal(playsOf(idx, ["folder:d:\\a"]).length, 3);
  assert.equal(playsOf(idx, ["app:4"]).length, 1, "바탕화면에 같이 있는 것은 다른 게임");
  assert.equal(secsOf(playsOf(idx, ["app:1", "steam:5"])), 4 * 3600, "두 묶음에 걸치면 더한다");
  assert.deepEqual(playsOf(idx, ["없음"]), []);
});

test("열쇠 차례는 본체(playtime.rs)와 같다", () => {
  const g = game({ info: { site: "dlsite", id: "RJ002" } as BangjuGame["info"], code: "RJ001", steam_appid: "7" });
  assert.deepEqual(keysOf(app({}), g), ["dlsite:RJ002", "dlsite:RJ001", "steam:7", "folder:d:\\a", "app:1"]);
  assert.deepEqual(keysOf(app({ target: "steam://rungameid/7" }), undefined), ["steam:7", "app:1"]);
  assert.deepEqual(keysOf(app({}), game({ info: { site: "own", id: "x" } as BangjuGame["info"] })), ["folder:d:\\a", "app:1"]);
  const log: PlayLog = { plays: [], playing: [], marks: { "app:1": { mark: "done", name: "", at: 0 } } };
  assert.equal(markOf(log, keysOf(app({}), g)), "done");
});

test("자정을 넘기면 날마다 나누고 합은 그대로", () => {
  const p = play({ start: T(2026, 12, 23, 23), end: T(2026, 12, 24, 2), secs: 10_000 });
  const s = splitDays(p);
  assert.deepEqual(s.map((x) => x.day), [T(2026, 12, 23), T(2026, 12, 24)]);
  assert.equal(s[0].secs + s[1].secs, 10_000);
  assert.ok(Math.abs(s[0].secs - 3333) <= 1);
  assert.deepEqual(splitDays(play({ start: T(2026, 12, 23, 22), end: T(2026, 12, 24), secs: 7200 })).reduce((a, x) => a + x.secs, 0), 7200, "딱 자정에 끝남");
});

test("주·달·해·전체", () => {
  const now = T(2026, 12, 24, 9); // 목요일
  const w = periodOf("week", 0, now);
  assert.deepEqual([w.from, w.to, w.bars.length, w.bars[0].label], [T(2026, 12, 21), T(2026, 12, 28), 7, "월"]);
  assert.match(w.title, /^이번 주 \(12월 21일 ~ 12월 27일\)$/);
  assert.equal(periodOf("week", 1, now).from, T(2026, 12, 14));
  assert.equal(periodOf("week", 0, T(2026, 12, 27, 23)).from, T(2026, 12, 21), "일요일도 그 주");
  const m = periodOf("month", 10, now);
  assert.deepEqual([m.title, m.bars.length], ["2026년 2월", 28]);
  assert.equal(periodOf("month", 12, now).title, "2025년 12월");
  assert.deepEqual(m.bars.filter((b) => b.label).map((b) => b.label), ["1", "5", "10", "15", "20", "25"]);
  const y = periodOf("year", 0, now);
  assert.deepEqual([y.bars.length, y.bars[11].to], [12, T(2027, 1, 1)]);
  assert.equal(periodOf("all", 0, now, T(2026, 12, 24)).bars.length, 6, "막 시작했어도 여섯 달");
  assert.equal(periodOf("all", 0, now, T(2025, 11, 3)).bars.length, 14);
  assert.deepEqual(periodOf("all", 0, now, T(2020, 5, 3)).bars.map((b) => b.label), ["2020", "2021", "2022", "2023", "2024", "2025", "2026"]);
});

test("막대 합 = 기간 안의 합, 기간 밖은 뺀다", () => {
  const now = T(2026, 12, 24, 9);
  const w = periodOf("week", 0, now);
  const plays = [
    play({ start: T(2026, 12, 20, 23), end: T(2026, 12, 21, 1), secs: 7200 }), // 지난주에서 넘어옴 → 한 시간만
    play({ start: T(2026, 12, 23, 10), end: T(2026, 12, 23, 11), secs: 3000 }),
    play({ start: T(2026, 11, 1), end: T(2026, 11, 1, 1), secs: 3600 }),
  ];
  const s = slicesIn(plays, w.from, w.to);
  assert.deepEqual(barSecs(s, w.bars), [3600, 0, 3000, 0, 0, 0, 0]);
  const y = periodOf("year", 0, now);
  assert.deepEqual(barSecs(slicesIn(plays, y.from, y.to), y.bars).slice(10), [3600, 10_200]);
});

test("게임마다: 지금 하는 것·목록에 없는 게임·횟수", () => {
  const now = T(2026, 12, 24, 9);
  const log: PlayLog = {
    plays: [play({ start: T(2026, 12, 23, 23), end: T(2026, 12, 24, 1), secs: 7200 }), play({ game: "steam:9", app: "x", folder: "D:\\없어진 것", name: "없어진 게임", start: T(2026, 12, 24, 2), end: T(2026, 12, 24, 3) })],
    playing: [play({ start: T(2026, 12, 24, 8), end: now, secs: 3500 }), play({ start: now, end: now, secs: 10, app: "9", game: "folder:z", folder: "Z" })],
    marks: { "folder:d:\\a": { mark: "playing", name: "", at: 0 } },
  };
  const all = allPlays(log);
  assert.equal(all.length, 3, "1분 안 된 것은 아직 안 센다");
  const idx = indexPlays(all);
  const w = periodOf("week", 0, now);
  const rows = byGame(slicesIn(all, w.from, w.to), idx, ownersOf(idx, [app({})], () => game({})), () => game({}), log);
  assert.deepEqual(rows.map((r) => [r.name, r.secs, r.count, r.live, r.mark, !!r.app]), [["시험 게임", 10_700, 2, true, "playing", true], ["없어진 게임", 3600, 1, false, "", false]]);
});

test("글", () => {
  assert.deepEqual([0, 59, 90, 3600, 5400, 359_999, 360_000, 4_500_000].map(fmtPlay), ["0분", "1분", "2분", "1시간", "1시간 30분", "100시간", "100시간", "1,250시간"]);
  const now = T(2026, 12, 24, 1);
  assert.deepEqual([T(2026, 12, 24), T(2026, 12, 23, 23), T(2026, 12, 14), T(2026, 9, 20), T(2025, 10, 1), T(2024, 12, 20)].map((t) => agoText(t, now)), ["오늘", "어제", "10일 전", "3달 전", "1년 2달 전", "2년 전"]);
  assert.deepEqual(ticksFor(5000), [1800, 3600, 5400]);
  assert.deepEqual(ticksFor(0), [600]);
  for (const m of [1, 700, 9000, 50_000, 400_000, 9e6, 5e7]) {
    const t = ticksFor(m);
    assert.ok(t.length <= 4 && t[t.length - 1] >= m, String(m));
  }
});

test("압축 보관하면 좋은 게임", () => {
  const now = T(2026, 12, 24);
  const games: Record<string, BangjuGame> = {
    old: game({ path: "D:\\old", size: 5, last_save: "2026-01-02T00:00:00" }),
    done: game({ path: "D:\\done", size: 9, last_save: "2026-12-20T00:00:00" }),
    now: game({ path: "D:\\now", last_save: "2025-01-02T00:00:00" }),
    playing: game({ path: "D:\\playing", last_save: "2020-01-02T00:00:00" }),
    unknown: game({ path: "D:\\unknown", size: 7 }),
    fresh: game({ path: "D:\\fresh" }),
    packed: game({ path: "D:\\packed", state: "archived", last_save: "2020-01-02T00:00:00" }),
    steam: game({ path: "D:\\steam", can_archive: false, last_save: "2020-01-02T00:00:00" }),
  };
  const apps = Object.keys(games).map((id) => app({ id, target: games[id].path + "\\g.exe", installed: id === "fresh" ? T(2026, 12, 1) : T(2024, 1, 1) }));
  const log: PlayLog = {
    plays: [play({ game: "folder:d:\\now", folder: "D:\\now", app: "now" })],
    playing: [],
    marks: { "folder:d:\\done": { mark: "done", name: "", at: 0 }, "folder:d:\\playing": { mark: "playing", name: "", at: 0 } },
  };
  const got = (m: number) => packCandidates([...apps, app({ id: "same", target: "D:\\old\\other.exe" })], (a) => games[a.id] ?? games.old, indexPlays(log.plays), log, m, now).map((c) => `${c.app.id}:${c.why}`);
  assert.deepEqual(got(6), ["done:done", "unknown:unknown", "old:old"]);
  assert.deepEqual(got(12), ["done:done", "unknown:unknown"]);
});
