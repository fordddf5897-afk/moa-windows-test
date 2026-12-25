// `npm run dev` 에서만 쓰는 가짜 방주 [하위 폴더 풀기] (unwrap.*). 이름은 모두 지어낸 것. 작은 폴더 나무를 진짜로 풀어 본다.
import type { BangjuEvent, HoldLevel, UnwrapDone, UnwrapKid, UnwrapList, UnwrapMode, UnwrapOptions, UnwrapPreview, UnwrapRaw } from "./types";

type Tree = { [name: string]: number | Tree };
const ROOT = "C:\\Users\\me\\Downloads";
const MB = 1e6;
const fresh = (): Tree => {
  const t: Tree = { "읽어 주세요.txt": 1200, "표지.jpg": 2.1 * MB };
  for (let i = 1; i <= 9; i++) t[`바람 언덕 ${String(i).padStart(2, "0")}화`] = { [`바람 언덕 ${String(i).padStart(2, "0")}화.mkv`]: (700 + i * 31) * MB, "표지.jpg": 0.4 * MB, 자막: { "한국어.smi": 48_000, "일본어.ass": 91_000 } };
  t["여름 사진 모음"] = { 바다: { "IMG_0101.jpg": 4 * MB, "IMG_0102.jpg": 3.7 * MB }, 산: { "IMG_0101.jpg": 5 * MB }, "메모.txt": 300 };
  t["그림 도구 설치"] = { "setup.exe": 61 * MB, "읽어 주세요.txt": 900 };
  t["노래 묶음"] = { "노래 묶음": Object.fromEntries(Array.from({ length: 230 }, (_, i) => [`${String(i + 1).padStart(3, "0")} 지어낸 노래.flac`, 24 * MB + i * 1000])) };
  t["모험 게임 데모"] = { "Game.exe": 1.8 * MB, www: { "data.json": 80_000 } };
  t["실행 중인 도구"] = { "tool.exe": 9 * MB };
  t["빈 폴더"] = {};
  return t;
};
let root = fresh();
let before: Tree = root;
const st = { scan: "", mode: "one" as UnwrapMode, folder: "", jobs: 0, names: [] as string[] };

const isDir = (v: number | Tree): v is Tree => typeof v === "object";
const at = (folder: string): Tree | null => {
  if (!folder.toLowerCase().startsWith(ROOT.toLowerCase())) return {};
  let t: number | Tree | undefined = root;
  for (const p of folder.slice(ROOT.length).split("\\").filter(Boolean)) t = t !== undefined && isDir(t) ? t[p] : undefined;
  return t !== undefined && isDir(t) ? t : null;
};
const sizeOf = (v: number | Tree): number => (isDir(v) ? Object.values(v).reduce<number>((a, x) => a + sizeOf(x), 0) : v);
const deep = (t: Tree, pre = ""): [string, number][] => Object.entries(t).flatMap(([n, v]) => (isDir(v) ? deep(v, `${pre}${n}\\`) : [[pre + n, v] as [string, number]]));
const dirs = (t: Tree): number => Object.values(t).reduce<number>((a, v) => a + (isDir(v) ? 1 + dirs(v) : 0), 0);
const kids = (t: Tree, mode: UnwrapMode): [string, number | Tree][] => (mode === "one" ? Object.entries(t) : deep(t));
const look = (name: string, t: Tree, mode: UnwrapMode): [HoldLevel, string[]] => {
  if (name === "실행 중인 도구") return ["block", ["지금 켜져 있는 프로그램이 들어 있어요 (tool.exe). 끈 뒤에 다시 해 주세요."]];
  if (t.www) return ["danger", ["게임 폴더(쯔꾸르 MV/MZ)예요. 풀면 게임이 켜지지 않을 수 있어요."]];
  if (Object.keys(t).some((n) => n.endsWith(".exe"))) return [mode === "one" ? "caution" : "danger", ["프로그램이 든 폴더예요. 쓰는 프로그램이면 켜지지 않을 수 있어요."]];
  return ["ok", []];
};
const free = (name: string, taken: Set<string>): string => {
  if (!taken.has(name.toLowerCase())) return name;
  const dot = name.lastIndexOf(".");
  const [a, b] = dot > 0 ? [name.slice(0, dot), name.slice(dot)] : [name, ""];
  for (let i = 1; ; i++) if (!taken.has(`${a} (${i})${b}`.toLowerCase())) return `${a} (${i})${b}`;
};
/** 고른 폴더를 차례로 풀 때의 새 이름: "폴더\안에서의 경로" → [이름, 어떻게] */
function plan(names: string[], mode: UnwrapMode): Map<string, [string, UnwrapKid[4]]> {
  const parent = at(st.folder) ?? {};
  const taken = new Set(Object.keys(parent).map((n) => n.toLowerCase()));
  const out = new Map<string, [string, UnwrapKid[4]]>();
  for (const f of names) {
    let same = false;
    for (const [rel] of kids(parent[f] as Tree, mode)) {
      const n = rel.split("\\").pop()!;
      if (n.toLowerCase() === f.toLowerCase() && !same) {
        same = true;
        out.set(`${f}\\${rel}`, [f, "same"]);
        continue;
      }
      const to = free(n, taken);
      taken.add(to.toLowerCase());
      out.set(`${f}\\${rel}`, [to, to === n ? "" : "new"]);
    }
    if (!same) taken.delete(f.toLowerCase());
  }
  return out;
}
export function mockUnwrapBack() {
  root = before;
}

export async function mockUnwrap(cmd: string, args: Record<string, unknown>, send: (e: BangjuEvent) => void, cancelled: Set<string>): Promise<unknown> {
  await new Promise((r) => setTimeout(r, 50));
  if (cmd === "unwrap.options")
    return { folder: st.folder, suggest: ROOT, mode: st.mode, modes: [["one", "한 단계만 풀기", "바로 안의 파일·폴더를 그대로 꺼내요"], ["flat", "파일만 모두 꺼내기", "안쪽 깊은 곳의 파일까지 꺼내고, 폴더 구조는 없애요"]] } satisfies UnwrapOptions;
  if (cmd === "unwrap.preview") {
    const mode = args.mode as UnwrapMode;
    if (args.scan !== st.scan) return { again: "stale" };
    if (mode === "flat" && st.mode !== "flat") return { again: "deep" };
    const parent = at(st.folder) ?? {};
    const names = ((args.items as number[]) ?? []).map((n) => st.names[n]);
    const p = plan(names, mode);
    const open: UnwrapPreview["open"] = {};
    for (const n of (args.open as number[]) ?? []) {
      const f = st.names[n];
      const all = kids(parent[f] as Tree, mode);
      open[n] = { total: all.length, rows: all.slice(0, 200).map(([rel, v]): UnwrapKid => [rel, isDir(v), sizeOf(v), ...(p.get(`${f}\\${rel}`) ?? (["", ""] as [string, ""]))]) };
    }
    return { folders: names.length, moves: p.size, bytes: names.reduce((a, f) => a + sizeOf(parent[f]), 0), renamed: [...p.values()].filter((x) => x[1] === "new").length, open } satisfies UnwrapPreview;
  }
  const job = `u${++st.jobs}`;
  const steps = (n: number, tick: (i: number) => BangjuEvent, end: () => void) => {
    let i = 0;
    const next = () => {
      if (cancelled.has(job)) return send({ event: "job.failed", job, cmd, error: { code: "cancelled", message: "중지했어요." } });
      if (i++ < n) return send(tick(i)), void setTimeout(next, 130);
      end();
    };
    setTimeout(next, 60);
  };
  if (cmd === "unwrap.scan") {
    const folder = String(args.folder);
    const t = at(folder);
    if (!t) throw "폴더를 찾을 수 없어요: " + folder;
    const mode = args.mode as UnwrapMode;
    const names = Object.keys(t).filter((n) => isDir(t[n])).sort((a, b) => a.localeCompare(b, "ko"));
    steps(4, (i) => ({ event: "job.progress", job, cmd, done: 0, total: 0, text: `'${names[i * 2] ?? "하위 폴더"}' 안을 살펴보는 중…` }), () => {
      Object.assign(st, { scan: job, mode, folder, names });
      const items = names.map((n, i): UnwrapRaw => {
        const x = t[n] as Tree;
        return [i, n, `${folder}\\${n}`, deep(x).length, dirs(x), sizeOf(x), `2026-1${i % 3}-1${i % 9}T21:0${i % 6}:00`, Object.keys(x).length, mode === "flat" ? deep(x).length : -1, { one: look(n, x, "one"), flat: look(n, x, "flat") }];
      });
      send({ event: "job.done", job, cmd, result: { scan: job, folder, mode, skipped: [{ path: `${folder}\\_정리대기`, why: "건너뛰는 폴더 이름" }], skipped_count: 1, errors: 0, items } satisfies UnwrapList });
    });
    return { job };
  }
  // unwrap.run
  if (args.confirmed !== true) throw "needs_confirm: 사람이 확인한 뒤 confirmed 를 붙여 다시 보내 주세요.";
  const mode = args.mode as UnwrapMode;
  const names = (args.items as number[]).map((n) => st.names[n]);
  const p = plan(names, mode);
  steps(10, (i) => ({ event: "job.progress", job, cmd, done: Math.round((p.size * i) / 10), total: p.size, text: `꺼내는 중… ${Math.round((p.size * i) / 10)} / ${p.size}` }), () => {
    before = structuredClone(root);
    const parent = at(st.folder)!;
    const bytes = names.reduce((a, f) => a + sizeOf(parent[f]), 0);
    const moved: Tree = {};
    for (const f of names) {
      for (const [rel, v] of kids(parent[f] as Tree, mode)) moved[p.get(`${f}\\${rel}`)![0]] = v;
      delete parent[f];
    }
    Object.assign(parent, moved);
    send({ event: "job.done", job, cmd, result: { batch: "unwrap-run", ok: p.size, bytes, folders: names.length, asked: names.length, renamed: [...p.values()].filter((x) => x[1] === "new").length, failed: [], failed_count: 0, left: [], left_count: 0 } satisfies UnwrapDone });
  });
  return { job };
}
