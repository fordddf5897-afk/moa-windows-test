// 게임 관리 화면의 계산 (lib/gameManage.ts)
import assert from "node:assert/strict";
import { test } from "node:test";
import { firstZips, hasWords, newerSide, notesOf, packedLines, pickableZips, removedText, sideKey, sortGames, sortZips, splitRemove, twinPicks, zipLines } from "../../src/lib/gameManage";
import type { BangjuGame, GameCompare, GameRemoveRow, GamesRemoved, TwinRow, ZipRow, ZipState } from "../../src/lib/types";

const s = (n: number) => `${n}B`;
const game = (name: string, more: Partial<BangjuGame> = {}): BangjuGame => ({
  path: `D:\\게임\\${name}`, name, folder: name, engine: "쯔구르 MV", platform: "", exe: "", size: 10, files: 1, last_save: null, installer: "", steam_appid: "", steam_managed: false,
  saves: [], state: "folder", archive: null, running: false, can_archive: true, why: "", can_unpack: false, ...more,
});
const zip = (n: number, name: string, status: ZipState, more: Partial<ZipRow> = {}): ZipRow => ({
  n, path: `D:\\받은 것\\${name}`, size: 10 * (n + 1), mtime: null, status, matched: 1, total: 1, percent: 100, folder: status === "none" ? "" : "D:\\게임\\가", game: true, engine: "", note: "", encoding: "", missing: [], ...more,
});
const side = (path: string, last_save: string | null) => ({ path, name: path, folder: path, size: 1, last_save, exe: "" });
const twin = (n: number, a: string | null, b: string | null): TwinRow => ({ n, similarity: 0.9, same: 1, changed: 0, only_a: 0, only_b: 0, examples: [], sides: [side(`A${n}`, a), side(`B${n}`, b)] });

test("목록에서 찾기: 단어 모두, 띄어쓰기 무시, 첫소리", () => {
  assert.ok(hasWords("용사 mv", "용사 이야기", "쯔구르 MV"));
  assert.ok(hasWords("용사이야기", "용사 이야기"));
  assert.ok(hasWords("ㅇㅅㅇㅇㄱ", "용사 이야기", null));
  assert.ok(hasWords("ＲＪ01", "RJ01234567"), "전각 글자");
  assert.ok(!hasWords("용사 마왕", "용사 이야기"));
  assert.ok(hasWords("  ", "아무것"));
});

test("게임 목록: 참고 칸과 정렬 (모르는 것은 늘 맨 뒤)", () => {
  const a = game("가", { last_save: "2026-12-01T00:00:00", size: 5 });
  const b = game("나", { running: true, installer: "unins000.exe" });
  const c = game("다", { last_save: "2026-12-20T00:00:00", steam_managed: true, installer: "x", size: 7 });
  const cmp = { scan: "1", when: null, notes: [], total: 1, next: 0, archives: [zip(0, "가.zip", "full")], pairs: [{ ...twin(0, null, null), sides: [side("D:\\게임\\가\\", null), side("X", null)] as TwinRow["sides"] }] } satisfies GameCompare;
  assert.deepEqual([notesOf(a, cmp), notesOf(b, cmp), notesOf(c, null)], [["압축파일 있음", "두 벌"], ["실행 중", "설치형"], ["Steam 설치"]]);
  const names = (k: "last_save" | "size" | "name", d: boolean) => sortGames([a, b, c], k, d, () => "").map((g) => g.name).join("");
  assert.deepEqual([names("last_save", true), names("last_save", false), names("size", true), names("name", true)], ["다가나", "가다나", "나다가", "다나가"]);
});

test("압축파일: 다 풀린 게임만 처음에 고르고, 사람이 바꾼 것은 그대로", () => {
  const rows = [zip(0, "a.zip", "full"), zip(1, "b.zip", "almost"), zip(2, "그림.zip", "full", { game: false }), zip(3, "c.zip", "none")];
  assert.deepEqual([...firstZips(rows, new Set(), new Set())], [rows[0].path]);
  assert.deepEqual([...firstZips(rows, new Set(rows.map((r) => r.path)), new Set([rows[1].path]))], [rows[1].path]);
  const by = new Map(rows.map((r) => [r.path, r]));
  assert.deepEqual(pickableZips(by, rows.map((r) => r.path)), { keys: rows.slice(0, 3).map((r) => r.path), left: 1 });
  assert.deepEqual(pickableZips(by, [rows[3].path]), { keys: [rows[3].path], left: 0 });
  assert.deepEqual(sortZips(rows, "status", true).map((r) => r.status), ["none", "almost", "full", "full"]);
  const l = zipLines([rows[0], rows[1], rows[3]], s);
  assert.equal(l[0], "압축파일 3개(70B)를 보관함으로 옮길까요?");
  assert.ok(l.some((x) => x.startsWith("그중 1개는 다 풀린 게")) && l.some((x) => x.includes("압축파일에만") && x.includes("c.zip")));
  assert.equal(zipLines([rows[0]], s).length, 2);
});

test("같은 게임 두 벌: 한쪽만, 남길 쪽을 같이 보낸다", () => {
  const ps = [twin(0, "2026-01-01", "2026-02-01"), twin(1, null, null), twin(2, "2026-01-01", null)];
  assert.deepEqual(ps.map(newerSide), [1, -1, 0]);
  const sel = new Set([sideKey(ps[0], 0), sideKey(ps[1], 0), sideKey(ps[1], 1), sideKey(ps[2], 1)]);
  assert.deepEqual(twinPicks(ps, sel), { items: [{ path: "A0", keep: "B0" }, { path: "B2", keep: "A2" }], both: 1 });
});

test("지우기 글", () => {
  const row = (name: string, reason?: string): GameRemoveRow => ({ path: name, name, size: 1, save_files: 0, block: reason ? { reason, text: "이유" } : null, installer: "", archive: "", shortcuts: 0 });
  const { ok, skip } = splitRemove([row("가"), row("나", "steam")]);
  assert.deepEqual([ok.length, skip[0].name], [1, "나"]);
  const r: GamesRemoved = { batches: ["b"], ok: 2, bytes: 30, saves: 3, backup_dir: "", asked: 5, failed: [], failed_count: 1, stopped: true, moved: [] };
  assert.deepEqual(removedText(r, s), ["게임 2개(30B)를 보관함으로 옮겼어요.", "세이브 3개를 먼저 백업했어요. 중지해서 2개는 하지 않았어요. 못 옮긴 것 1개."]);
  const arc = { archive: "a.7z", archive_size: 4 } as BangjuGame["archive"];
  assert.ok(packedLines([game("가", { state: "archived", archive: arc })], s)[1].includes("압축본에만"));
  assert.ok(packedLines([game("가", { state: "unpacked", archive: arc })], s)[1].includes("그대로 남아요"));
  assert.ok(packedLines([game("가", { state: "unpacked", archive: arc }), game("나", { state: "archived", archive: arc })], s)[1].startsWith("이 가운데 1개"));
});
