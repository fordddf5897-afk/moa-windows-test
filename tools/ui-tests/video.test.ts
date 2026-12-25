import assert from "node:assert/strict";
import { test } from "node:test";
import { episodeOf, matchSubtitles, neighbour, siblings } from "../../src/lib/episodes";
import { fileKey, firstAudio, going, isDone, pieceType, progressOf, readTime, skipAt, songsFromChapters, startAt, timeText, wayOf } from "../../src/lib/video";
import type { FileNote, Video, VideoInfo, VideoNotes } from "../../src/lib/types";
import { folderKind, kindOf, kindOrder, kindSections } from "../../src/lib/kind";
import { Stops } from "../../src/lib/stops";
import { realMove, sortVideos, videoSort, type Rest } from "../../src/lib/video";
import { cuesAt, parseSmi, parseSrt, readSubtitle, runsOf } from "../../src/lib/subtitles";

test("파일 이름으로 몇 화인지", () => {
  const ep = (n: string) => {
    const e = episodeOf("D:\\영상\\" + n);
    return e ? [e.season, e.ep] : null;
  };
  const cases: [string, [number, number] | null][] = [
    ["지어낸 드라마 E05.mp4", [1, 5]],
    ["지어낸 드라마.S02E11.1080p.WEB-DL.x264.mkv", [2, 11]],
    ["지어낸 드라마 제 3화.mkv", [1, 3]],
    ["지어낸 드라마 12회 (2024).mp4", [1, 12]],
    ["[자막팀] Made Up Show - 07 [1080p][A1B2C3D4].mkv", [1, 7]],
    ["[Team] Made Up Show [03][BDRip 1920x1080 HEVC FLAC].mkv", [1, 3]],
    ["Made_Up_Show_08v2.mkv", [1, 8]],
    ["Made Up Show 2nd Season - 04.mkv", [2, 4]],
    ["지어낸 만화 2기 09화.mkv", [2, 9]],
    ["지어낸 만화 시즌3 - 10.mkv", [3, 10]],
    ["Show 1x05.avi", [1, 5]],
    ["만화03.mp4", [1, 3]],
    ["지어낸 영화 (2023) 1080p.mkv", null],
    ["지어낸 영화 2160p HDR10 5.1ch.mkv", null],
    ["여행 영상.mp4", null],
  ];
  for (const [n, want] of cases) assert.deepEqual(ep(n), want, n);
  assert.equal(episodeOf("[A] Made Up Show - 07 [1080p].mkv")!.show, episodeOf("Made.Up.Show.E08.720p.mkv")!.show);
});

const v = (n: string) => ({ path: "D:\\드라마\\" + n });
test("다음 화와 앞 화", () => {
  const list = ["쇼 E10.mkv", "쇼 E2.mkv", "쇼 E1.mkv", "쇼 E3.mkv", "예고편.mp4", "다른 쇼 E4.mkv"].map(v);
  const next = (n: string, d: 1 | -1 = 1) => {
    const r = neighbour(list, list.find((x) => x.path.endsWith("\\" + n))!, d);
    return r && [r.item.path.slice(7), r.sure];
  };
  assert.deepEqual(next("쇼 E1.mkv"), ["쇼 E2.mkv", true]);
  assert.deepEqual(next("쇼 E3.mkv"), ["쇼 E10.mkv", true], "빠진 화는 건너뛰고");
  assert.deepEqual(next("쇼 E1.mkv", -1), ["다른 쇼 E4.mkv", false], "같은 작품이 아니면 자동으로 이어 보지 않는다");
  assert.deepEqual(next("예고편.mp4"), null);
  assert.deepEqual(siblings(list, list[1]).map((x) => x.path.slice(7)), ["쇼 E3.mkv", "쇼 E1.mkv", "쇼 E10.mkv"]);
  assert.deepEqual(neighbour([v("a.mp4")], v("a.mp4"), 1), null);
});

test("한 화를 나눈 영상 (＃12-3)", () => {
  const e = (n: string) => {
    const x = episodeOf("D:\\영상\\" + n);
    return x && [x.show, x.season, x.ep, x.part];
  };
  assert.deepEqual(e("＃12-3　지어낸 이야기 [1999-01-02][ABC123].mp4"), ["", 1, 12, 3], "전각 # 과 전각 빈칸");
  assert.deepEqual(e("#7-1 지어낸 이야기(4)편.mp4"), ["", 1, 7, 1], "제목 안의 숫자에 속지 않는다");
  assert.deepEqual(e("12-2 지어낸 이야기.mp4"), ["", 1, 12, 2]);
  assert.deepEqual(e("지어낸 만화 112-2.mp4"), ["지어낸만화", 1, 112, 2]);
  assert.deepEqual(e("지어낸 만화 - 07 [1080p].mkv"), ["지어낸만화", 1, 7, 0]);
  assert.deepEqual(e("2024-1 지어낸 영상.mp4")?.[3], 0, "연도는 화 번호가 아니다");
  assert.deepEqual(e("2024-12-25 지어낸 영상.mp4")?.[3] ?? 0, 0, "날짜도");
  assert.deepEqual(e("1100 지어낸 이야기.mp4"), ["", 1, 1100, 0]);
  const list = ["＃12-1　가", "＃12-2　나", "＃12-3　다", "＃13-1　라", "＃13-2　마", "＃13-3　바", "＃14-1　사", "＃14-2　아", "＃14-3　자"].map((n) => v(n + " [1999-01-02].mp4"));
  const name = (x?: { path: string }) => x?.path.slice(7, 12);
  const next = neighbour(list, list[2], 1)!;
  assert.deepEqual([name(next.item), next.sure], ["＃13-1", true], "마지막 조각 다음은 다음 화의 첫 조각");
  assert.equal(name(neighbour(list, list[3], -1)!.item), "＃12-3");
  assert.deepEqual(siblings(list, list[3]).map(name), ["＃14-1", "＃12-1", "＃13-3", "＃13-2", "＃14-3"], "오프닝은 같은 번호의 조각과 비교해야 찾는다");
  const only = ["＃811-1　가", "＃815-1　나", "＃820-1　다"].map((n) => v(n + ".mp4"));
  assert.equal(siblings(only, only[0]).length, 2, "첫 조각만 있는 폴더");
});

test("영상에 맞는 자막 찾기", () => {
  const at = (n: string) => "D:\\드라마\\" + n;
  const go = (video: string, files: string[], videos = [video, "x.mkv"]) => matchSubtitles(at(video), files.map(at), videos.map(at)).map((s) => [s.path.slice(7), s.rank, s.lang]);
  assert.deepEqual(go("쇼 E1.mkv", ["쇼 E10.smi", "쇼 E1.en.srt", "쇼 E1.ko.srt", "쇼 E1.smi"]), [["쇼 E1.smi", 0, ""], ["쇼 E1.ko.srt", 1, "한국어"], ["쇼 E1.en.srt", 1, "영어"], ["쇼 E10.smi", 9, ""]]);
  assert.deepEqual(go("[팀] Show - 02 [1080p].mkv", ["쇼 1화.smi", "쇼 2화.smi"])[0], ["쇼 2화.smi", 2, ""], "이름이 달라도 같은 화");
  assert.equal(go("쇼 E2.mkv", ["가 2화.smi", "나 2화.smi"])[0][1], 9, "작품이 여럿이면 함부로 고르지 않는다");
  assert.equal(go("지어낸 쇼 E3.mkv", ["쇼 3화.smi", "지어낸 쇼 E2.ko.srt"])[0][1], 2, "그 번호의 자막이 하나뿐이면");
  assert.equal(go("가 E3.mkv", ["쇼 3화.smi"], ["가 E3.mkv", "나 E3.mkv"])[0][1], 9, "같은 번호의 영상이 또 있으면 고르지 않는다");
  assert.equal(go("영화.mkv", ["movie sub.srt"], ["영화.mkv"])[0][1], 2, "영상 하나에 자막 하나");
  assert.equal(go("영화.mkv", ["movie sub.srt"])[0][1], 9);
});

test("srt · vtt", () => {
  const c = parseSrt("\uFEFF1\r\n00:00:01,000 --> 00:00:02,500\r\n<i>안녕</i> &amp; <font color=\"#FF0000\">빨강</font>\r\n둘째 줄\r\n\r\n2\r\n00:00:03,000 --> 00:00:04,000\r\n{\\an8}위쪽\r\n\r\n3\r\n00:00:05,000 --> 00:00:05,000\r\n없음\r\n");
  assert.equal(c.length, 2);
  assert.deepEqual(c[0].lines, [[{ text: "안녕", i: true }, { text: " & " }, { text: "빨강", color: "#ff0000" }], [{ text: "둘째 줄" }]]);
  assert.equal(c[1].top, true);
  assert.equal(c[1].lines[0][0].text, "위쪽");
  const vtt = parseSrt("WEBVTT\n\n00:01.000 --> 00:02.000 align:start\n<v 사람>말</v> <c.x>색</c>\n\nNOTE x\n\n01:00:00.500 --> 01:00:01.000\n끝");
  assert.deepEqual(vtt.map((x) => [x.from, x.to, x.lines[0].map((r) => r.text).join("")]), [[1, 2, "말 색\n".trim()], [3600.5, 3601, "끝"]]);
  assert.deepEqual(parseSrt("1\n00:00:01,000 --> 00:00:02,000\n2024\n\n2\n00:00:03,000 --> 00:00:04,000\n12").map((x) => x.lines[0][0].text), ["2024", "12"], "숫자만 있는 자막");
});

test("위험한 글은 글자로만", () => {
  assert.deepEqual(runsOf("<script>alert(1)</script><img src=x onerror=1>글"), [[{ text: "alert(1)글" }]]);
  assert.deepEqual(runsOf('<font color="red;background:url(x)">a</font>'), [[{ text: "a" }]]);
  assert.deepEqual(runsOf("1 < 2 그리고 3 > 2"), [[{ text: "1 < 2 그리고 3 > 2" }]]);
});

test("smi: 여러 말, 끝나는 시각, 색", () => {
  const smi = `<SAMI><HEAD><STYLE TYPE="text/css"><!--
P { margin-left:8pt; }
.KRCC { Name:한국어; lang:ko-KR; SAMIType:CC; }
.ENCC { Name:English; lang:en-US; SAMIType:CC; }
--></STYLE></HEAD><BODY>
<SYNC Start=1000><P Class=KRCC>
안녕<br><font color=00FF00>초록</font>
<SYNC Start=1200><P Class=ENCC>Hello
<SYNC Start=3000><P Class=KRCC>&nbsp;
<SYNC Start=4000><P Class=ENCC>&nbsp;
<SYNC Start=5000><P Class=KRCC><b>끝</b>
</BODY></SAMI>`;
  const t = parseSmi(smi);
  assert.deepEqual(t.map((x) => [x.name, x.cues.length]), [["한국어", 2], ["영어", 1]]);
  assert.deepEqual(t[0].cues.map((c) => [c.from, c.to]), [[1, 3], [5, 10]]);
  assert.deepEqual(t[0].cues[0].lines, [[{ text: "안녕" }], [{ text: "초록", color: "#00ff00" }]]);
  assert.deepEqual(t[1].cues.map((c) => [c.from, c.to]), [[1.2, 4]]);
  const one = parseSmi("<SYNC Start=0><P Class=KRCC>가<SYNC Start=2000><P Class=KRCC>나");
  assert.deepEqual([one.length, one[0].name, one[0].cues.length], [1, "", 2]);
});

test("ass: 글만, 그림 줄은 빼고", () => {
  const ass = "[Script Info]\nPlayResX: 1920\n[V4+ Styles]\nFormat: Name\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: 0,0:00:01.50,0:00:03.00,기본,,0,0,0,,{\\an8\\b1}위, 쉼표<\\N아래\nDialogue: 0,0:00:01.00,0:00:02.00,기본,,0,0,0,,{\\p1}m 0 0 l 10 10\nComment: 0,0:00:01.00,0:00:02.00,기본,,0,0,0,,주석";
  const r = readSubtitle("smi", ass); // 확장자가 틀려도 안을 보고
  assert.equal(r.ass, ass);
  assert.deepEqual(r.tracks[0].cues, [{ from: 1.5, to: 3, lines: [[{ text: "위, 쉼표<" }], [{ text: "아래" }]], top: true }]);
});

test("이 시각에 보일 자막", () => {
  const c = [[0, 10], [1, 2], [3, 4], [20, 21]].map(([from, to]) => ({ from, to, lines: [] }));
  assert.deepEqual(cuesAt(c, 1.5).map((x) => x.from), [0, 1]);
  assert.deepEqual(cuesAt(c, 3).map((x) => x.from), [0, 3]);
  assert.deepEqual(cuesAt(c, 10), []);
  assert.deepEqual(cuesAt([], 1), []);
});

const track = (codec: string, lang = "", more = {}) => ({ index: 0, codec, lang, title: "", default: false, forced: false, about: "", ...more });
const info = (codec: string, sound: string[], container = "matroska,webm", pix = "yuv420p"): VideoInfo => ({ secs: 1400, container, picture: { codec, pix, w: 1920, h: 1080, hdr: false }, audio: sound.map((c, index) => track(c, "", { index })), subs: [], chapters: [] });
test("재생하는 방법 (진짜 윈도우에서 재 본 표)", () => {
  const no = { hevc: false, av1: true };
  const way = (i: VideoInfo | null, audio = 0, can = no, path = "a.mkv") => wayOf(path, i, audio, can);
  assert.equal(way(info("h264", ["aac"])), "direct");
  assert.equal(way(info("h264", ["flac"], "matroska,webm", "yuv420p10le")), "direct");
  assert.equal(way(info("h264", ["aac"], "mov,mp4,m4a,3gp,3g2,mj2")), "direct");
  assert.equal(way(info("h264", ["ac3"])), "sound");
  assert.equal(way(info("h264", ["aac", "aac"]), 1), "sound", "둘째 소리 트랙은 화면이 고를 수 없다");
  assert.equal(way(info("hevc", ["aac"])), "picture");
  assert.equal(way(info("hevc", ["aac"]), 0, { hevc: true, av1: true }), "direct");
  assert.equal(way(info("hevc", ["dts"]), 0, { hevc: true, av1: true }), "sound");
  assert.equal(way(info("av1", ["opus"]), 0, { hevc: true, av1: false }), "picture");
  assert.equal(way(info("mpeg4", ["mp3"], "avi")), "picture");
  assert.equal(way(info("h264", ["mp3"], "avi")), "picture");
  assert.equal(way(info("h264", ["aac"], "mpegts")), "sound");
  assert.equal(way(info("h264", [])), "direct", "소리가 없는 영상");
  assert.equal(way(null), "direct", "ffmpeg 가 없으면 되는 데까지");
  assert.match(pieceType(info("h264", ["ac3"]), "sound", true), /avc1.*mp4a/);
  assert.match(pieceType(info("hevc", ["ac3"], "", "yuv420p10le"), "sound", true), /hvc1\.2/);
  assert.equal(pieceType(info("hevc", []), "picture", false), 'video/mp4; codecs="avc1.640033"');
});
test("처음에 고를 소리", () => {
  const i = info("h264", ["aac", "aac", "aac"]);
  i.audio = [track("aac", "eng", { index: 0 }), track("aac", "jpn", { index: 1, default: true }), track("aac", "kor", { index: 2 })];
  assert.deepEqual([firstAudio(i, undefined), firstAudio(i, { audio: { lang: "kor", index: 0 } }), firstAudio(null, undefined), firstAudio(info("h264", []), undefined)], [1, 2, 0, 0]);
});

const vid = (n: string, secs = 1400, size = 5): Video => ({ path: "D:\\드라마\\" + n, size, mtime: 0, secs, codec: "", cloud: false });
const note = (v: Video, n: Partial<FileNote>): [string, FileNote] => [fileKey(v), { path: v.path, pos: 0, secs: v.secs, at: 1, ...n }];
test("이어 보기", () => {
  const n = (pos: number, more = {}): FileNote => ({ path: "", pos, secs: 1400, at: 1, ...more });
  assert.deepEqual([startAt(undefined, 1400), startAt(n(5), 1400), startAt(n(600), 1400), startAt(n(1395), 1400), startAt(n(600, { done: true }), 1400)], [0, 0, 597, 0, 0]);
  assert.deepEqual([isDone(1000, 1400), isDone(1380, 1400), isDone(1305, 1400, [1300, 1390]), isDone(80, 1400, [60, 150]), isDone(5, 0)], [false, true, true, false, false]);
  assert.equal(isDone(1210, 1400, [1200, 1290]), false, "엔딩 뒤에 이야기가 더 있으면 엔딩에서 멈춘 것은 다 본 것이 아니다");
  assert.equal(isDone(1280, 1400, [1270, 1370]), true, "예고편뿐이면 다 본 것");
  assert.deepEqual([progressOf(undefined), progressOf(n(700)), progressOf(n(5, { done: true }))], [0, 0.5, 1]);
  const [e1, e2, e3, film] = [vid("쇼 E1.mkv"), vid("쇼 E2.mkv"), vid("쇼 E3.mkv"), vid("영화.mkv")];
  const all = [e1, e2, e3, film];
  const go = (...l: [string, FileNote][]) => going(all, { files: Object.fromEntries(l), folders: {} } as VideoNotes).map((g) => [g.video.path.slice(7), g.next]);
  assert.deepEqual(go(note(e1, { done: true, at: 5 }), note(film, { pos: 300, at: 9 })), [["영화.mkv", false], ["쇼 E2.mkv", true]]);
  assert.deepEqual(go(note(e1, { done: true, at: 5 }), note(e2, { pos: 700, at: 8 })), [["쇼 E2.mkv", false]], "작품마다 하나");
  assert.deepEqual(go(note(e3, { done: true, at: 5 })), [], "마지막 화까지 봤으면 없다");
  assert.deepEqual(go(note(film, { pos: 4 })), [], "잠깐 열어 본 것은 빼고");
  assert.deepEqual(go(note(e3, { done: true, at: 9 }), note(e2, { pos: 700, at: 8 })), [["쇼 E2.mkv", false]], "마지막 화를 먼저 봤어도 보다 만 화는 남는다");
  assert.deepEqual(go(note(e2, { pos: 4, at: 9 }), note(e1, { done: true, at: 8 })), [["쇼 E2.mkv", true]]);
  assert.deepEqual(go(note(e1, { op: [1, 2], at: 0 })), [], "소리만 비교한 화는 본 것이 아니다");
});
test("건너뛰기: 언제 무엇을", () => {
  assert.equal(skipAt(50, 1400, [60, 150], null), null);
  assert.deepEqual(skipAt(60, 1400, [60, 150], null), { kind: "op", to: 150, last: false, left: 0 });
  assert.equal(skipAt(148, 1400, [60, 150], null), null, "거의 끝났으면 버튼을 안 보인다");
  assert.deepEqual(skipAt(1310, 1400, null, [1300, 1397]), { kind: "ed", to: 1397, last: true, left: 3 }, "엔딩이 영상의 끝");
  assert.deepEqual(skipAt(1310, 1400, null, [1300, 1370]), { kind: "ed", to: 1370, last: false, left: 30 }, "예고편이 있으면 다음 화로 넘기지 않는다");
  assert.equal(skipAt(1210, 1400, null, [1200, 1290])!.left, 110, "엔딩 뒤에 이야기가 더 있다");
  const c = (from: number, to: number, title: string) => ({ from, to, title });
  const i = info("h264", ["aac"]);
  i.chapters = [c(0, 30, "Prologue"), c(30, 120, "Opening"), c(120, 1250, "Part A"), c(1250, 1340, "ED"), c(1340, 1400, "Preview")];
  assert.deepEqual(songsFromChapters(i), { op: [30, 120], ed: [1250, 1340] });
  i.chapters = [c(0, 700, "Chapter 1"), c(700, 1400, "Openings of doors")];
  assert.deepEqual(songsFromChapters(i), { op: undefined, ed: undefined });
});
test("시간 읽고 쓰기", () => {
  assert.deepEqual([timeText(5), timeText(65.9), timeText(3661)], ["0:05", "1:05", "1:01:01"]);
  assert.deepEqual([readTime("1:30"), readTime("1:01:01"), readTime("95"), readTime(""), readTime("a:3"), readTime("1:2:3:4")], [90, 3661, 95, null, null, null]);
});

test("종류로 정렬 (0.18.1)", () => {
  const f = (name: string, codec: string): Video => ({ ...vid(name), codec });
  const list = [f("나.mp4", "h264"), f("다.mkv", "hevc"), f("가.mkv", "hevc"), f("라.mkv", "h264"), f("마.m2ts", ""), f("바.avi", "mpeg4")];
  assert.deepEqual(list.map(kindOf), ["MP4 · H.264", "MKV · H.265", "MKV · H.265", "MKV · H.264", "TS", "AVI · MPEG-4"]);
  const sorted = sortVideos(list, "kind");
  assert.deepEqual(kindSections(sorted).map((s) => [s.title, s.hint, s.items.map((v) => v.path.slice(7, 8)).join("")]), [["AVI · MPEG-4", "1개", "바"], ["MKV · H.264", "1개", "라"], ["MKV · H.265", "2개", "가다"], ["MP4 · H.264", "1개", "나"], ["TS", "1개", "마"]]);
  assert.deepEqual(kindSections(sortVideos(list, "kindDown")).map((s) => s.title), ["TS", "MP4 · H.264", "MKV · H.265", "MKV · H.264", "AVI · MPEG-4"]);
  assert.deepEqual([videoSort("kind").arrow, videoSort("kind").flipped, videoSort("kindDown").arrow, videoSort("long").arrow], ["↑", "kindDown", "↓", "↓"]);
});
test("막대는 마우스를 정말 움직였을 때만 (0.18.1)", () => {
  const go = (moves: [number, number, number][], px: number) => {
    let rest: Rest | null = null;
    return moves.filter(([x, y, t]) => {
      const r = realMove(rest, { x, y, t }, px);
      rest = r.rest;
      return r.real;
    }).length;
  };
  assert.equal(go(Array.from({ length: 200 }, (_, i) => [500, 300, i * 50]), 1), 0, "제자리 알림");
  assert.equal(go(Array.from({ length: 200 }, (_, i) => [500 + (i % 2), 300 + ((i >> 1) % 2), i * 50]), 3), 0, "1픽셀 떨림");
  assert.equal(go(Array.from({ length: 100 }, (_, i) => [500 + i * 0.4, 300, i * 100]), 8), 0, "아주 천천히 밀림");
  assert.ok(go([[500, 300, 0], [504, 300, 16], [509, 301, 32], [520, 303, 48]], 8) >= 1, "살짝만 밀어도 나온다");
});
test("뒤로·앞으로 (0.18.1)", () => {
  const s = new Stops<string | null>(null);
  assert.equal(s.move(-1), null);
  s.go("가");
  s.go("가");
  assert.deepEqual([s.move(1), s.move(-1), s.move(-1), s.move(1)], [null, { to: null }, null, { to: "가" }]);
  s.go(null); // 화면의 ← 버튼으로 나왔다 → 뒤로와 같다
  assert.deepEqual([s.move(-1), s.move(1)], [null, { to: "가" }]);
  s.go(null);
  s.go("나"); // 다른 곳으로 가면 앞으로 갈 곳은 없어진다
  assert.deepEqual([s.move(1), s.move(-1), s.move(1)], [null, { to: null }, { to: "나" }]);
});

test("폴더의 종류", () => {
  const f = (path: string, codec = "") => ({ path, codec });
  assert.equal(folderKind([f("a.mkv", "hevc"), f("b.mkv", "hevc")]), "MKV · H.265");
  assert.equal(folderKind([f("a.mkv", "hevc"), f("b.mp4", "hevc")]), "H.265", "담는 그릇만 다르면 코덱으로");
  assert.equal(folderKind([f("a.mkv", "hevc"), f("b.mkv", "h264")]), "여러 종류");
  assert.equal(folderKind([f("a.mp4", "h264"), f("b.mp4")]), "MP4 · H.264", "아직 다 읽지 못한 폴더");
  assert.equal(folderKind([f("a.mp4"), f("b.mp4")]), "MP4");
  assert.equal(folderKind([f("a.mp4"), f("b.avi")]), "여러 종류");
  const all = ["여러 종류", "MP4 · H.264", "AVI · DivX 3"].sort(kindOrder);
  assert.deepEqual(all, ["AVI · DivX 3", "MP4 · H.264", "여러 종류"]);
  assert.deepEqual(kindSections(all, (x) => x).map((x) => [x.title, x.hint]), all.map((x) => [x, "1개"]));
});
