// `npm run dev` 에서만 쓰는 가짜 방주 [게임 관리] (games.options·compare·hold_archives·remove_many·backup…). 이름은 모두 지어낸 것.
import type { BangjuEvent, BangjuGame, GameCompare, GameRemoveRow, TwinRow, ZipRow, ZipState } from "./types";

const GB = 1024 ** 3;
const G = "D:\\Games\\";
const q = new URLSearchParams(typeof location === "undefined" ? "" : location.search);
let zn = 0;
const zip = (name: string, size: number, status: ZipState, folder: string, more: Partial<ZipRow> = {}): ZipRow => {
  const total = 420;
  const matched = { full: total, almost: 414, partial: 180, none: 0 }[status];
  return {
    n: zn++, path: G + name, size: size * GB, mtime: "2026-11-02T20:14:00", status, matched, total, percent: { full: 100, almost: 99.1, partial: 41.7, none: 0 }[status], folder: folder && G + folder,
    game: true, engine: "쯔구르 MV", note: "", encoding: "", missing: status === "almost" ? ["www\\save\\config.rpgsave", "www\\data\\Map012.json", "읽어 주세요.txt"] : status === "partial" ? ["www\\movies\\op.webm", "www\\movies\\ed.webm"] : [], ...more,
  };
};
const zips = () => [
  zip("용사 이야기.zip", 1.1, "full", "용사 이야기"),
  zip("옛 모험 v1.02 완전판 아주 긴 이름의 압축파일입니다 (한국어).7z", 4.2, "full", "옛 모험", { engine: "Unity" }),
  zip("달빛 카페.zip", 0.7, "almost", "달빛 카페", { engine: "Ren'Py", encoding: "일본어 Windows (Shift-JIS) 이름", note: "세이브처럼 하면서 바뀐 파일이 있어요." }),
  zip("봄날의 편지.rar", 1.9, "partial", "봄날의 편지", { engine: "쯔구르 MZ" }),
  zip("아직 안 푼 게임.zip", 2.4, "none", "", { engine: "" }),
  zip("그림 모음.zip", 0.3, "full", "용사 이야기\\그림", { game: false, engine: "" }),
  zip("설명서 모음.zip", 0.01, "none", "", { game: false, engine: "" }),
  ...(q.has("manyzips") ? Array.from({ length: 700 }, (_x, i) => zip(`받은 것 ${String(i + 1).padStart(3, "0")}.zip`, 0.1, i % 3 ? "none" : "full", i % 3 ? "" : "용사 이야기", { game: i % 2 === 0 })) : []),
];
const twins = (): TwinRow[] => [
  {
    n: 0, similarity: 0.981, same: 402, changed: 6, only_a: 1, only_b: 5, examples: ["www\\data\\Map001.json", "www\\data\\Map002.json", "www\\fonts\\korean.ttf", "한글패치 설명.txt"],
    sides: [
      { path: G + "용사 이야기", name: "용사 이야기", folder: "용사 이야기", size: 1.2 * GB, last_save: "2026-12-18T22:10:00", exe: G + "용사 이야기\\Game.exe" },
      { path: G + "용사 이야기 (한글 패치)", name: "용사 이야기", folder: "용사 이야기 (한글 패치)", size: 1.25 * GB, last_save: "2026-10-02T09:00:00", exe: G + "용사 이야기 (한글 패치)\\Game.exe" },
    ],
  },
  {
    n: 1, similarity: 1, same: 911, changed: 0, only_a: 0, only_b: 0, examples: [],
    sides: [
      { path: G + "달빛 카페", name: "달빛 카페", folder: "달빛 카페", size: 0.9 * GB, last_save: "2026-08-03T21:00:00", exe: G + "달빛 카페\\Game.exe" },
      { path: "E:\\백업\\옛 게임들\\달빛 카페 - 복사본", name: "달빛 카페", folder: "달빛 카페 - 복사본", size: 0.9 * GB, last_save: null, exe: "E:\\백업\\옛 게임들\\달빛 카페 - 복사본\\Game.exe" },
    ],
  },
];
const st = { scan: q.has("compared") ? 1 : 0, jobs: 0, folders: q.has("nogamedir") ? [] : [G.slice(0, -1), "F:\\연결 안 한 하드\\게임"], zips: zips(), twins: twins(), back: [] as (() => void)[] };
export const mockGameManageBack = () => st.back.splice(0).forEach((f) => f());

/** 모르는 주문이면 undefined (mock.ts 의 mockGames 가 받는다) */
export function mockGameManage(cmd: string, args: Record<string, unknown>, games: BangjuGame[], send: (e: BangjuEvent) => void, stopped: Set<string>): unknown {
  const options = () => ({ folders: st.folders.map((path) => ({ path, there: !path.startsWith("F:") })), backup_dir: "C:\\Users\\me\\Documents\\방주 정리기 세이브 보관함", compare: st.scan ? String(st.scan) : "" });
  const job = `gm${++st.jobs}`;
  const work = (texts: string[], end: (stop: boolean) => unknown, stopEnds = false) => {
    let i = 0;
    const tick = () => {
      const stop = stopped.has(job);
      if (stop && !stopEnds) return send({ event: "job.failed", job, cmd, error: { code: "cancelled", message: "중지했어요." } });
      if (stop || i >= texts.length) {
        send({ event: "job.done", job, cmd, result: end(stop) });
        return send({ event: "changed", what: "games" });
      }
      send({ event: "job.progress", job, cmd, done: i, total: texts.length, text: texts[i++] });
      setTimeout(tick, 260);
    };
    setTimeout(tick, 120);
    return { job };
  };
  const nameOf = (p: string) => p.split("\\").pop()!;
  const blockOf = (p: string): GameRemoveRow["block"] => {
    const g = games.find((x) => x.path === p);
    if (g?.steam_managed) return { reason: "steam", text: "Steam이 설치한 게임이에요. Steam에서 지워야 해요." };
    if (p.startsWith("C:\\Program Files")) return { reason: "installed", text: "설치한 게임이에요. 제거 프로그램으로 지우는 게 좋아요." };
    return null;
  };
  if (cmd === "games.options") return options();
  if (cmd === "games.folders") {
    st.folders = args.folders as string[];
    return options();
  }
  if (cmd === "games.compare") {
    if (!st.scan) return { scan: "", when: null, notes: [], total: 0, archives: [], next: 0, pairs: [] } satisfies GameCompare;
    const at = Number(args.offset ?? 0);
    return {
      scan: String(st.scan), when: "2026-12-25T01:00:00", notes: ["'잠긴 파일.zip'은 비밀번호가 있어서 비교하지 못했어요."], total: st.zips.length,
      archives: st.zips.slice(at, at + 400), next: at + 400 < st.zips.length ? at + 400 : 0, pairs: at ? [] : st.twins,
    } satisfies GameCompare;
  }
  if (cmd === "games.scan" && args.full)
    return work(["폴더 1,204개 확인 · 게임 4개 찾음", "폴더 3,310개 확인 · 게임 7개 찾음", "세이브 위치 찾는 중…", "압축파일 비교하는 중… 3 / 7", "같은 게임이 두 벌 있는지 보는 중…"], () => {
      st.scan++;
      return { items: games.map((g) => ({ name: g.name })), roots: st.folders, missing_roots: st.folders.filter((f) => f.startsWith("F:")), errors: [], compared: true };
    });
  if (cmd === "games.remove_info" && args.paths)
    return {
      backup_dir: options().backup_dir,
      items: (args.paths as string[]).map((path): GameRemoveRow => {
        const g = games.find((x) => x.path === path);
        return { path, name: g?.name ?? nameOf(path), size: g?.size ?? 0.9 * GB, save_files: g?.last_save ? 6 : 0, block: blockOf(path), installer: "", archive: "", shortcuts: g?.name === "용사 이야기" ? 1 : 0 };
      }),
    };
  if (cmd === "games.trace_names") return { names: [nameOf(String(args.path))], publishers: [], folders: [String(args.path)] };
  if (!["games.hold_archives", "games.remove_many", "games.backup"].includes(cmd)) return undefined;
  if (args.confirmed !== true) throw "needs_confirm: 사람이 확인한 뒤 confirmed 를 붙여 다시 보내 주세요.";
  if (cmd === "games.hold_archives") {
    const go = st.zips.filter((z) => (args.items as number[]).includes(z.n));
    return work(["풀린 폴더가 그대로인지 확인하는 중…", "보관함으로 옮기는 중…"], () => {
      const was = st.zips;
      const bad = go.filter((z) => z.path.includes("옛 모험"));
      const ok = go.filter((z) => !bad.includes(z));
      st.zips = st.zips.filter((z) => !ok.includes(z));
      st.back.push(() => void (st.zips = was));
      return { batch: ok.length ? "games-zips" : "", ok: ok.length, bytes: ok.reduce((a, z) => a + z.size, 0), asked: go.length, failed: bad.map((z) => ({ path: z.path, why: "풀린 폴더의 파일이 비교할 때보다 줄어서 그대로 뒀어요" })), failed_count: bad.length };
    });
  }
  if (cmd === "games.backup") {
    const ps = args.paths as string[];
    return work(ps.map((p) => `세이브 백업 중 · ${nameOf(p)}`), () => ({
      dir: options().backup_dir,
      items: ps.map((path) => {
        const g = games.find((x) => x.path === path);
        return { path, name: nameOf(path), zip: g?.last_save ? `${options().backup_dir}\\${nameOf(path)}.zip` : "", saves: g?.last_save ? 6 : 0, why: g?.last_save ? "" : "세이브를 찾지 못했어요" };
      }),
    }));
  }
  const items = args.items as { path: string; keep?: string }[];
  let at = 0;
  return work(
    items.map((x, i) => `보관함으로 옮기는 중… ${i + 1} / ${items.length} · ${nameOf(x.path)}`),
    (stop) => {
      const go = items.slice(0, stop ? Math.max(1, at) : undefined).map((x) => x.path);
      const was = { games: [...games], twins: st.twins };
      const bytes = games.filter((g) => go.includes(g.path)).reduce((a, g) => a + g.size, 0);
      games.splice(0, games.length, ...games.filter((g) => !go.includes(g.path)));
      st.twins = st.twins.filter((t) => !t.sides.some((s) => go.includes(s.path)));
      st.back.push(() => {
        games.splice(0, games.length, ...was.games);
        st.twins = was.twins;
      });
      at = go.length;
      return { batches: go.map((_p, i) => `games-${i}`), ok: go.length, bytes: bytes || 0.9 * GB, saves: args.backup ? go.length * 6 : 0, backup_dir: options().backup_dir, asked: items.length, stopped: stop, moved: go, failed: [], failed_count: 0 };
    },
    true,
  );
}
