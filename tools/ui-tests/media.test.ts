// 갤러리·음악 계산 (lib/grid · media · gallery · music · player) — 화면과 소리 없이.
import assert from "node:assert/strict";
import { test } from "node:test";
import type { Api } from "../../src/lib/api";
import { clampPan, dateFromName, dayText, fitScale, groupPhotos, isWebImage, PHOTO_SORTS, photoSort, sortPhotos, whenOf, zoomAt } from "../../src/lib/gallery";
import { cellsIn, layout, rowsBetween, spanOf, step } from "../../src/lib/grid";
import { matcher, shortFolder, Shelf } from "../../src/lib/media";
import { addSongs, canPlay, groupSongs, lengthText, longText, nextAt, prevAt, removeEntries, setShuffle, sortSongs, startQueue } from "../../src/lib/music";
import { Player } from "../../src/lib/player";
import type { MediaList, MediaProgress, Photo, Song } from "../../src/lib/types";

const P = (path: string, o: Partial<Photo> = {}): Photo => ({ path, size: 1, mtime: new Date(2020, 0, 1).getTime(), video: false, cloud: false, ...o });
const S = (path: string, o: Partial<Song> = {}): Song => ({ path, size: 1, mtime: 1, title: "", artist: "", album: "", albumArtist: "", track: 0, disc: 0, secs: 60, cloud: false, ...o });

test("격자: 보이는 줄만, 끌어서 고른 칸, 화살표", () => {
  const n = (k: number) => Array.from({ length: k }, (_, i) => i);
  const l = layout([{ key: "a", title: "가", items: n(7) }, { key: "b", title: "나", items: n(2) }], 320, { min: 100, gap: 10, headH: 30 });
  assert.deepEqual([l.cols, l.cellW, l.cellH, l.flat.length, l.rows.length], [3, 100, 100, 9, 6]);
  assert.equal(l.height, 30 + 110 * 3 + 30 + 100);
  assert.deepEqual(rowsBetween(l, 0, 35).map((r) => r.head), [0, -1]);
  assert.deepEqual(rowsBetween(l, 141, 145).map((r) => [r.from, r.to]), [[3, 6]]);
  assert.deepEqual(rowsBetween(l, 9999, 10999), []);
  assert.deepEqual(cellsIn(l, 105, 40, 215, 200), [1, 4], "빈 틈에서 시작해도 닿은 칸만");
  assert.deepEqual(cellsIn(l, 0, 0, 320, 9999).length, 9);
  assert.deepEqual(cellsIn(l, 0, 0, 320, 20), [], "제목 줄은 고르지 않는다");
  assert.deepEqual([step(l, -1, "down"), step(l, 1, "down"), step(l, 5, "down"), step(l, 6, "down"), step(l, 8, "down")], [0, 4, 6, 7, 8], "짧은 줄이면 끝 칸, 묶음 제목은 건너뛴다");
  assert.deepEqual([step(l, 8, "up"), step(l, 0, "up"), step(l, 0, "left"), step(l, 8, "right"), step(l, 6, "right")], [6, 0, 0, 8, 7]);
  assert.deepEqual(spanOf(l, 7), { y: 30 + 330 + 30, h: 100 });
  const table = layout([{ key: "", title: "", items: n(3) }], 500, { min: 0, gap: 0, cellH: 40, headH: 0 });
  assert.deepEqual([table.cols, table.height, table.rows.length], [1, 120, 3]);
  assert.equal(layout([], 500, { min: 100, gap: 8, headH: 30 }).height, 0);
  assert.equal(layout([{ key: "", title: "", items: n(3) }], 40, { min: 100, gap: 8, headH: 30 }).cols, 1, "아주 좁아도 하나는");
});

test("긴 목록도 빠르다", () => {
  const items = Array.from({ length: 100_000 }, (_, i) => i);
  const t = performance.now();
  const l = layout([{ key: "", title: "", items }], 1000, { min: 150, gap: 6, headH: 30 });
  for (let y = 0; y < l.height; y += 5000) rowsBetween(l, y, y + 800);
  assert.ok(performance.now() - t < 400);
});

test("찍은 날: 사진 속 정보 → 파일 이름 → 고친 날", () => {
  const at = (y: number, m: number, d: number, h = 0, mi = 0, s = 0) => new Date(y, m - 1, d, h, mi, s).getTime();
  assert.equal(whenOf(P("D:\\a\\IMG_20230101_000000.jpg", { taken: "2024-05-03T14:22:10" })), at(2024, 5, 3, 14, 22, 10));
  assert.equal(whenOf(P("D:\\a\\KakaoTalk_20240503_142210123.jpg")), at(2024, 5, 3, 14, 22, 10));
  assert.equal(whenOf(P("D:\\a\\Screenshot 2024-05-03.png")), at(2024, 5, 3));
  assert.equal(whenOf(P("D:\\a\\그림.png")), at(2020, 1, 1));
  for (const no of ["D:\\20240503\\그림.png", "D:\\a\\1720240503999.jpg", "D:\\a\\20241345.jpg", "D:\\a\\20230231.jpg"]) assert.equal(dateFromName(no), 0, no);
  assert.equal(dayText(at(2024, 5, 3, 4, 2)), "2024년 5월 3일 04:02");
});

test("사진 묶기와 정렬", () => {
  const list = [P("D:\\사진\\b10.jpg", { taken: "2024-05-03T10:00:00", size: 5 }), P("D:\\사진\\b9.jpg", { taken: "2024-05-01T10:00:00", size: 9 }), P("D:\\사진\\제주\\a.heic", { taken: "2023-12-31T23:59:59" })];
  const g = groupPhotos(list, "month", "new", ["D:\\사진"]);
  assert.deepEqual(g.map((s) => [s.title, s.items.length, s.hint]), [["2024년 5월", 2, "2개"], ["2023년 12월", 1, "1개"]]);
  assert.equal(g[0].items[0].path, "D:\\사진\\b10.jpg");
  assert.deepEqual(groupPhotos(list, "month", "old", []).map((s) => s.key), ["2023-12", "2024-05"]);
  assert.deepEqual(groupPhotos(list, "folder", "name", ["D:\\사진"]).map((s) => [s.title, s.items.map((p) => p.size)]), [["사진", [9, 5]], ["사진\\제주", [1]]], "b9 다음에 b10");
  assert.equal(groupPhotos(list, "", "size", [])[0].items[0].size, 9);
  assert.equal(sortPhotos(list, "size").length, 3);
  // 0.17.1: 정렬 이름을 한 번 더 누르면 반대로 (같은 것이 하나도 없으면 정확히 뒤집힌다)
  for (const s of PHOTO_SORTS) {
    const [a, b] = s.ways;
    assert.deepEqual(sortPhotos(list, b).map((p) => p.path), sortPhotos(list, a).map((p) => p.path).reverse(), s.label);
    assert.equal(photoSort(a).flipped, b);
    assert.equal(photoSort(b).flipped, a);
    assert.notEqual(photoSort(a).arrow, photoSort(b).arrow);
  }
  assert.deepEqual([photoSort("new"), photoSort("name"), photoSort("size")].map((s) => s.arrow), ["↓", "↑", "↓"], "게임 탭과 같은 화살표");
  assert.equal(photoSort("" as never).label, "찍은 날", "모르는 값이면 찍은 날");
  assert.deepEqual(groupPhotos(list, "folder", "nameDown", ["D:\\사진"]).map((s) => s.title), ["사진\\제주", "사진"]);
  assert.ok(isWebImage("D:\\a.JPG") && !isWebImage("D:\\a.heic") && !isWebImage("D:\\jpg"));
  assert.equal(shortFolder("E:\\x", ["D:\\사진"]), "E:\\x");
  assert.equal(shortFolder("D:\\사진2", ["D:\\사진"]), "D:\\사진2");
  assert.equal(shortFolder("E:\\x\\y", ["E:\\"]), "E:\\x\\y");
});

test("크게 보기: 맞추기·확대·밀기", () => {
  assert.equal(fitScale(4000, 2000, 1000, 800), 0.25);
  assert.equal(fitScale(4000, 2000, 1000, 800, 1), 0.2);
  assert.equal(fitScale(100, 100, 1000, 800), 1, "작은 사진은 키우지 않는다");
  assert.deepEqual(zoomAt({ x: 0, y: 0 }, { x: 100, y: 50 }, 1, 2), { x: -100, y: -50 });
  assert.deepEqual(clampPan({ x: 900, y: 900 }, 2000, 500, 1000, 800), { x: 500, y: 0 });
});

test("찾기: 여러 단어·초성·영어 자판", () => {
  assert.ok(matcher("밤하늘 가수")("밤하늘 지어낸 가수") && !matcher("밤하늘 없음")("밤하늘 지어낸 가수"));
  assert.ok(matcher("ㅂㅎㄴ")("밤하늘") && matcher("qkagksmf")("밤하늘") && matcher("NIGHT")("Night Sky") && matcher("")("x"));
  assert.ok(!matcher("rk")("가나"), "짧은 영어는 한글로 보지 않는다");
});

test("곡 정렬: 빈 것은 뒤로, 앨범 안은 번호순", () => {
  const list = [S("D:\\m\\3.mp3", { title: "다", album: "B", track: 2 }), S("D:\\m\\2.mp3", { title: "나", album: "B", track: 10 }), S("D:\\m\\1.mp3", { title: "가", artist: "ㅎ" })];
  assert.deepEqual(sortSongs(list, "album", false).map((s) => s.title), ["다", "나", "가"]);
  assert.deepEqual(sortSongs(list, "album", true).map((s) => s.title), ["다", "나", "가"]);
  assert.deepEqual(sortSongs(list, "artist", true).map((s) => s.title)[0], "가");
  assert.deepEqual(sortSongs(list, "title", true).map((s) => s.title), ["다", "나", "가"]);
  assert.deepEqual([lengthText(65), lengthText(3725), lengthText(0), longText(3700), longText(120)], ["1:05", "1:02:05", "0:00", "1시간 2분", "2분"]);
  assert.ok(canPlay(S("D:\\a.FLAC")) && !canPlay(S("D:\\a.wma")) && !canPlay(S("D:\\a.mp3", { cloud: true })));
});

test("앨범·가수·폴더로 묶기", () => {
  const list = [
    S("D:\\m\\A\\1.mp3", { album: "베스트", albumArtist: "가", artist: "가", track: 2 }),
    S("D:\\m\\A\\2.mp3", { album: "베스트", albumArtist: "가", artist: "나", track: 1 }),
    S("D:\\m\\B\\1.mp3", { album: "베스트", artist: "다" }),
    S("D:\\m\\B\\2.mp3", { album: "베스트", artist: "라" }),
    S("D:\\m\\x.mp3"),
  ];
  const al = groupSongs(list, "albums", ["D:\\m"]);
  assert.deepEqual(al.map((g) => [g.name, g.sub]), [["베스트", "가 · 2곡"], ["베스트", "여러 가수 · 2곡"], ["앨범 이름이 없는 곡", "1곡"]]);
  assert.equal(al[0].songs[0].track, 1);
  assert.deepEqual(groupSongs(list, "artists", []).map((g) => g.name), ["가", "나", "다", "라", "가수 이름이 없는 곡"]);
  assert.deepEqual(groupSongs(list, "folders", ["D:\\m"]).map((g) => [g.name, g.sub]), [["m", "1곡 · 1분"], ["m\\A", "2곡 · 2분"], ["m\\B", "2곡 · 2분"]]);
});

test("재생 순서: 다음·앞·반복·셔플·넣기·빼기", () => {
  const songs = [..."가나다라마"].map((t) => S(`D:\\${t}.mp3`, { title: t }));
  const names = (q: { list: { song: Song }[] }) => q.list.map((e) => e.song.title).join("");
  let q = startQueue(songs, 2, false);
  assert.deepEqual([names(q), q.at, nextAt(q, "off", true), prevAt(q)], ["가나다라마", 2, 3, 1]);
  q = { ...q, at: 4 };
  assert.deepEqual([nextAt(q, "off", true), nextAt(q, "off", false), nextAt(q, "all", true), nextAt(q, "one", true), nextAt(q, "one", false)], [null, 0, 0, 4, 0]);
  let r = 7;
  const rnd = () => (r = (r * 16807) % 2147483647) / 2147483647;
  const s = startQueue(songs, 2, true, rnd);
  assert.deepEqual([s.list[0].song.title, s.at, [...names(s)].sort().join("")], ["다", 0, "가나다라마"]);
  const off = setShuffle({ ...s, at: 3 }, false);
  assert.equal(names(off), "가나다라마");
  assert.equal(off.list[off.at].song.title, s.list[3].song.title, "셔플을 꺼도 듣던 곡 그대로");
  const on = setShuffle({ ...startQueue(songs, 0, false), at: 1 }, true, rnd);
  assert.deepEqual([on.list[0].song.title, on.at], ["나", 0]);
  const more = addSongs(on, [songs[1]], "next");
  assert.deepEqual([more.list[1].song.title, more.list.length], ["나", 6], "같은 곡을 또 넣어도 된다");
  assert.equal(names(setShuffle(more, false)), "가나다라마나");
  const a = startQueue(songs, 2, false);
  assert.deepEqual([names(removeEntries(a, new Set([a.list[0].id, a.list[2].id]))), removeEntries(a, new Set([a.list[0].id, a.list[2].id])).at], ["나라마", 1]);
  assert.equal(removeEntries({ ...a, at: 4 }, new Set([a.list[4].id])).at, 3);
  assert.equal(removeEntries(a, new Set(a.list.map((e) => e.id))).at, -1);
});

test("재생기: 끝나면 다음 곡, 못 읽는 곡은 넘기고, 계속 안 되면 멈춘다", async () => {
  class FakeAudio extends EventTarget {
    src = "";
    currentTime = 0;
    duration = NaN;
    volume = 1;
    muted = false;
    ended = false;
    preload = "";
    getAttribute = () => this.src || null;
    removeAttribute = () => void (this.src = "");
    play = async () => void this.dispatchEvent(new Event(this.src.includes("bad") ? "error" : "playing"));
    pause = () => void this.dispatchEvent(new Event("pause"));
  }
  let audio!: FakeAudio;
  const g = globalThis as Record<string, unknown>;
  g.Audio = class extends FakeAudio {
    constructor() {
      super();
      audio = this;
    }
  };
  const said: string[] = [];
  const p = new Player();
  p.attach({ mediaUrl: (x: string) => x } as unknown as Api, (m) => said.push(m));
  const songs = ["a.mp3", "bad.mp3", "c.wma", "d.mp3"].map((n) => S("D:\\" + n));
  assert.ok(p.play(songs, songs[0]));
  assert.equal(p.get().q.list.length, 3, "재생하지 못하는 형식은 목록에 넣지 않는다");
  await 0;
  assert.equal(p.get().playing, true);
  audio.dispatchEvent(new Event("ended"));
  await 0;
  assert.deepEqual([p.song?.path, said.length], ["D:\\d.mp3", 1]);
  audio.dispatchEvent(new Event("ended"));
  assert.deepEqual([p.get().playing, p.song?.path], [false, "D:\\d.mp3"], "마지막 곡이 끝나면 멈춘다");
  p.setVolume(0.5);
  assert.equal(audio.volume, 0.25);
  audio.currentTime = 10;
  audio.dispatchEvent(new Event("timeupdate"));
  p.prev();
  assert.deepEqual([p.song?.path, audio.currentTime], ["D:\\d.mp3", 0], "듣던 중이면 처음으로");
  p.play(["bad1.mp3", "bad2.mp3", "bad3.mp3"].map((n) => S("D:\\" + n)));
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(p.get().playing, false);
  assert.match(said.at(-1)!, /재생하지 못했어요/);
  assert.equal(p.playText([S("D:\\밤하늘.mp3"), S("D:\\낮.mp3")], "밤"), 1);
  assert.equal(p.add([songs[0]], "end"), 1);
  p.remove(p.get().q.list.map((e) => e.id));
  assert.equal(p.song, null);
  assert.equal(p.play([songs[2]]), false);
  delete g.Audio;
});

test("목록 받기: 훑은 것부터 보이고, 새 파일을 읽은 뒤 다시", async () => {
  const calls: boolean[] = [];
  let tell: (p: MediaProgress) => void = () => {};
  const api = {
    onMediaProgress: async (cb: (p: MediaProgress) => void) => ((tell = cb), () => {}),
    onMediaFound: async () => () => {},
    mediaKnown: async () => [],
    mediaList: async (_k: string, read: boolean): Promise<MediaList<Photo>> => {
      calls.push(read);
      await new Promise((r) => setTimeout(r, 5));
      if (read) tell({ kind: "photos", done: 1, total: 2 });
      return { items: [P("D:\\a.jpg", read ? { taken: "2024-01-01T00:00:00" } : {})], todo: read ? 0 : 2, missing: [], capped: false };
    },
  } as unknown as Api;
  const s = new Shelf<Photo>("photos");
  const seen: string[] = [];
  s.subscribe(() => seen.push(`${s.get().busy}${s.get().done}${s.get().items?.[0]?.taken ? "t" : ""}`));
  const first = s.load(api);
  void s.load(api, true); // 훑는 동안 폴더를 더 넣었다 → 끝나고 한 번 더
  await first;
  assert.deepEqual(calls, [false, true, false, true]);
  assert.ok(seen.includes("read1") && s.get().busy === "" && s.get().items!.length === 1);
  await s.load(api);
  assert.equal(calls.length, 4, "방금 훑었으면 다시 하지 않는다");
  s.drop(["D:\\a.jpg"]);
  assert.equal(s.get().items!.length, 0);
});

// 0.18.0: 큰 드라이브를 넣으면 다 훑을 때까지 아무것도 안 보였다 → 찾은 것부터 보인다
test("드라이브처럼 오래 걸리는 폴더: 기억한 것 → 찾은 것부터 → 다 되면 정확히", async () => {
  let found: (f: { kind: string; items: Photo[]; found: number; at: string }) => void = () => {};
  let done: (l: MediaList<Photo>) => void = () => {};
  const api = {
    onMediaProgress: async () => () => {},
    onMediaFound: async (cb: typeof found) => ((found = cb), () => {}),
    mediaKnown: async () => [P("D:\\old.jpg"), P("D:\\gone.jpg")],
    mediaList: () => new Promise<MediaList<Photo>>((r) => (done = r)),
  } as unknown as Api;
  const s = new Shelf<Photo>("photos");
  const load = s.load(api);
  await new Promise((r) => setTimeout(r, 5));
  assert.deepEqual(s.get().items!.map((p) => p.path), ["D:\\old.jpg", "D:\\gone.jpg"]);
  found({ kind: "photos", items: [P("D:\\old.jpg"), P("D:\\new.jpg")], found: 2, at: "D:\\폴더" });
  assert.deepEqual([s.get().busy, s.get().found, s.get().at, s.get().items!.length], ["walk", 2, "D:\\폴더", 3], "같은 것은 두 번 넣지 않는다");
  found({ kind: "music", items: [P("D:\\x.jpg")], found: 9, at: "" });
  assert.equal(s.get().found, 2, "다른 탭의 것은 듣지 않는다");
  done({ items: [P("D:\\old.jpg"), P("D:\\new.jpg")], todo: 0, missing: [], capped: false, leftOut: 3 });
  await load;
  assert.deepEqual([s.get().busy, s.get().items!.length, s.get().leftOut], ["", 2, 3]);
  // 훑는 중에 폴더가 바뀌어 멈춘 것은 목록을 덮어쓰지 않는다
  const again = s.load(api, true);
  await new Promise((r) => setTimeout(r, 5));
  done({ items: [], todo: 0, missing: [], capped: false, stopped: true });
  await again;
  assert.equal(s.get().items!.length, 2);
});

test("갤러리: 종류로 정렬·종류별로 나누기 (0.18.1)", () => {
  const list = [P("D:\\a.png"), P("D:\\b.JPEG"), P("D:\\c.jpg"), P("D:\\d.mp4", { video: true })];
  const say = (g: ReturnType<typeof groupPhotos>) => g.map((s) => `${s.title} ${s.items.length}`);
  assert.deepEqual(say(groupPhotos(list, "kind", "new", [])), ["JPG 2", "MP4 1", "PNG 1"]);
  assert.deepEqual(say(groupPhotos(list, "", "kindDown", [])), ["PNG 1", "MP4 1", "JPG 2"]);
  assert.equal(groupPhotos(list, "", "new", []).length, 1);
  assert.equal(photoSort("kind").arrow, "↑");
});
