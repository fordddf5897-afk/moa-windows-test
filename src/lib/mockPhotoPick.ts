// `npm run dev` 에서만 쓰는 가짜 방주 [사진 고르기] (photos.*). 이름은 모두 지어낸 것.
import type { BangjuEvent, PickCollectCheck, PickGroupRaw, PickInfo, PickMode, PickOptions, PickOpts, PickRaw, PickResult } from "./types";

interface Fake {
  path: string;
  size: number;
  when: string;
  time: number;
  sharp: number;
  w: number;
  h: number;
  place?: string;
  ai?: { tool: string; model: string; artists: string[]; prompt: string; negative: string };
}
const root = "D:\\사진";
const at = (day: number, sec: number) => new Date(2026, 4, day, 10, 0, sec).getTime();
const text = (t: number) => new Date(t + 9 * 3600_000).toISOString().slice(0, 19).replace("T", " ");
const every: Fake[] = [];
const add = (dir: string, name: string, t: number, sharp: number, more: Partial<Fake> = {}) => every.push({ path: `${root}\\${dir}\\${name}`, size: 2_400_000 + ((every.length * 377_113) % 4_000_000), when: text(t), time: t, sharp, w: 4032, h: 3024, ...more });
const bursts: number[][] = [];
for (let b = 0; b < 14; b++) {
  const ids: number[] = [];
  for (let i = 0; i < 2 + (b % 4); i++) ids.push(add(b % 2 ? "2026 봄 여행" : "폰", `IMG_${2000 + b * 10 + i}.jpg`, at(1 + b, i * 2), [412.4, 255.1, 390.2, 18.3, 120][(i + b) % 5], { place: b % 2 ? "오사카 (3km)" : "서울 (1km)" }) - 1);
  bursts.push(ids);
}
const fails: [string, string, number[]][] = [
  ["거의 한 색", "사진 전체가 거의 한 색이에요(주머니 속·렌즈를 손가락으로 가림·바닥).", [0, 1].map((i) => add("폰", `IMG_310${i}.jpg`, at(20, i), 1.2) - 1)],
  ["흐림·흔들림", "가장자리가 거의 없을 만큼 흐려요(초점이 안 맞았거나 손이 흔들림).", [0, 1, 2, 3].map((i) => add("폰", `IMG_320${i}.jpg`, at(21, i), 14 + i) - 1)],
  ["너무 어두움", "많이 어두워요. 밤 사진이면 일부러 그런 것일 수 있어요.", [0].map((i) => add("폰", `IMG_330${i}.jpg`, at(22, i), 60) - 1)],
];
const ARTISTS = [["wlop", "ask (askzy)"], ["mika pikazo"], ["지어낸 작가", "wlop"]];
const drawn = Array.from({ length: 17 }, (_, i) => {
  const who = ARTISTS[i % 3];
  const tool = i % 7 === 3 ? "ComfyUI" : "NovelAI";
  return add("AI 그림", `그림 ${1000 + i}.png`, at(2 + (i % 9), i), 300, { w: 832, h: 1216, when: text(at(2 + (i % 9), i)).slice(0, 16), ai: { tool, model: tool === "NovelAI" ? "NovelAI Diffusion V4.5" : "지어낸모델XL", artists: who, prompt: `1girl, ${who.map((a) => "artist:" + a).join(", ")}, cherry blossoms, sitting on a bench, looking at viewer, wind, best quality, very aesthetic, masterpiece, absurdres, text: (봄이에요)`, negative: "lowres, bad anatomy, bad hands, blurry, worst quality" } }) - 1;
});

const CHOICES: PickOptions["choices"] = {
  mode: [["all", "모든 사진"], ["similar", "비슷한 사진"], ["fail", "실패 사진"], ["trips", "여행·날짜별"], ["ai", "AI 그림"]],
  all_by: [["folder", "폴더별"], ["month", "찍은 달별"], ["none", "한 묶음"]],
  gap: [[3, "연사 (3초 안)"], [10, "10초 안"], [60, "1분 안"], [300, "5분 안"], [1800, "30분 안"], [86400, "하루 안"]],
  ai_by: [["artist", "작가 태그"], ["style", "그림체 (작가 + LoRA)"], ["character", "캐릭터"], ["series", "작품"], ["prompt", "비슷한 프롬프트"], ["tool", "만든 도구·모델"]],
};
const pp = {
  scan: "",
  state: "done" as "run" | "done",
  jobs: 0,
  turn: 1,
  folder: "",
  sub: true,
  gone: new Set<number>(),
  last: [] as number[],
  star: new Map<number, number>(),
  names: new Map<number, string>(),
  clock: 0,
  opts: { mode: "similar" as PickMode, all_by: "folder", gap: 300, similarity: 80, soft: false, trip_gap: 24, trips_only: false, ai_by: "artist", ai_similarity: 60, ai_singles: false } as PickOpts,
};
const mb = (n: number) => (n / 1e6).toFixed(1) + " MB";

function build(): PickGroupRaw[] {
  const o = pp.opts;
  const out: PickGroupRaw[] = [];
  const put = (ids: number[], title: (ids: number[], bytes: number) => string, f: (n: number, ids: number[]) => Partial<{ keep: boolean; first: boolean; info: string; why: string }>, more: Partial<PickGroupRaw> = {}) => {
    ids = ids.filter((n) => !pp.gone.has(n));
    if (!ids.length) return;
    const files = ids.map((n): PickRaw => {
      const x = every[n];
      const v = f(n, ids);
      return [n, x.path, x.size, x.time, !!v.keep, !!v.first, v.info ?? "", v.why ?? "", x.when + (pp.clock ? " (맞춤)" : ""), x.time + pp.clock * 60_000, x.w, x.h, x.sharp];
    });
    const bytes = files.reduce((a, x) => a + x[2], 0);
    out.push({ g: out.length, title: title(ids, bytes), tip: "", folder: "", away: false, count: files.length, free: bytes, files, ...more });
  };
  if (o.mode === "similar")
    for (const b of bursts) {
      const ids = b.filter((n) => !pp.gone.has(n));
      if (ids.length < 2) continue;
      const best = ids.find((n) => pp.star.get(b[0]) === n) ?? ids.reduce((a, n) => (every[n].sharp > every[a].sharp ? n : a));
      put(ids, (x) => `${every[x[0]].when} · ${x.length}장 · ${(x.length - 1) * 2}.0초 동안 · 지어낸 폰 15 · 지우면 ${mb(x.filter((n) => n !== best).reduce((a, n) => a + every[n].size, 0))}`, (n) => {
        const pct = Math.round((every[n].sharp / every[best].sharp) * 100);
        return { keep: n === best, first: n !== best, info: every[n].sharp.toFixed(0), why: n === best ? (pp.star.get(b[0]) === n ? "직접 골라서 남겨요" : "가장 선명해서 남겨요") : every[n].sharp < 25 ? "실패로 보여요 (흐림·흔들림)" : pct > 101 ? "남길 사진보다 선명해요" : pct >= 90 ? "남길 사진과 선명함이 거의 같아요" : `남길 사진보다 덜 선명해요 (선명함 ${pct}%)` };
      });
    }
  else if (o.mode === "fail") for (const [why, tip, ids] of fails) put(ids, (x, s) => `${why} · ${x.length}장 · ${mb(s)}`, () => ({ first: why !== "너무 어두움", info: why, why: tip }), { tip });
  else if (o.mode === "trips") {
    const name = (i: number) => (i ? "2026-05-02~14 오사카(일본)" : "2026-05-01~13 서울");
    for (const i of [1, 0]) if (i || !o.trips_only) put(bursts.filter((_, k) => k % 2 === i).flat(), (x, s) => `${i ? "✈ " : ""}${name(i)} · ${x.length}장 · 13일 · ${mb(s)}`, (n) => ({ info: every[n].place }), { folder: pp.names.get(i) ?? name(i), away: !!i, tip: i ? "찍은 곳: 오사카(일본) 24장" : "찍은 곳: 서울 22장" });
  } else if (o.mode === "ai") {
    const by = o.ai_by === "tool" ? ["NovelAI", "ComfyUI"].map((t): [string, number[]] => [t, drawn.filter((n) => every[n].ai!.tool === t)]) : ARTISTS.map((a): [string, number[]] => ["작가: " + a.join(", "), drawn.filter((n) => every[n].ai!.artists === a)]);
    by.forEach(([t, ids], i) => put(ids, (x, s) => `${t} · ${x.length}장 · ${mb(s)}`, (n) => ({ info: `${every[n].ai!.tool} · ${every[n].ai!.artists.join(", ")}` }), { folder: pp.names.get(10 + i) ?? t.replace(": ", " ") }));
  } else {
    const dirs = o.all_by === "folder" ? ["2026 봄 여행", "AI 그림", "폰"] : [""];
    for (const d of dirs) put(every.map((_, n) => n).filter((n) => !d || every[n].path.startsWith(`${root}\\${d}\\`)), (x, s) => `${d || "모든 사진"} · ${x.length}장 · ${mb(s)}`, (n) => ({ info: every[n].ai ? "AI · " + every[n].ai!.tool : "지어낸 폰 15" }));
  }
  return out;
}

function page(first: [number, number]): PickResult {
  const all = build();
  const MAX = 40;
  const groups: PickGroupRaw[] = [];
  let [g, i] = first;
  let room = MAX;
  while (g < all.length && room > 0) {
    const files = all[g].files.slice(i, i + room);
    groups.push({ ...all[g], files });
    room -= files.length;
    if (i + files.length >= all[g].files.length) (g += 1), (i = 0);
    else i += files.length;
  }
  const about = { similar: `사진 ${every.length}장 · 비슷한 사진 묶음 ${all.length}개 · 지우면 ${mb(all.reduce((a, x) => a + x.free, 0))} 늘어나요 · 프로그램·게임 폴더 2개는 건너뜀`, fail: `사진기·휴대폰 사진 53장 · 실패로 보이는 사진 7장`, trips: `사진 46장 · 묶음 ${all.length}개 · 집(가장 많이 찍은 곳): 서울 · 위치 있는 사진 46장`, ai: `AI 그림 ${drawn.length}장 (NovelAI 14, ComfyUI 3) · 묶음 ${all.length}개`, all: `사진 ${every.length}장 · 묶음 ${all.length}개` }[pp.opts.mode];
  return { scan: pp.scan, state: "done", args: { folder: pp.folder, subfolders: pp.sub }, turn: pp.turn, opts: pp.opts, about, tip: [], can_collect: pp.opts.mode === "trips" || pp.opts.mode === "ai", total: all.length, ai: drawn.length, next: g < all.length ? [g, i] : null, groups };
}

export async function mockPhotoPick(cmd: string, args: Record<string, unknown>, send: (e: BangjuEvent) => void, cancelled: Set<string>): Promise<unknown> {
  await new Promise((r) => setTimeout(r, cmd === "photos.view" ? 220 : 60));
  if (args.scan !== undefined && args.scan !== pp.scan) throw "그 사이 다시 찾았어요. 목록을 새로 보고 골라 주세요.";
  if (args.turn !== undefined && args.turn !== pp.turn) throw "그 사이 목록이 바뀌었어요. 새로 보고 골라 주세요.";
  const item = args.item as number;
  switch (cmd) {
    case "photos.options":
      return { folder: root, subfolders: true, pictures: "C:\\Users\\나\\Pictures", opts: pp.opts, choices: CHOICES, last: pp.scan ? { scan: pp.scan, state: pp.state, folder: pp.folder } : null } satisfies PickOptions;
    case "photos.result":
      if (pp.last.length) (pp.last = []), pp.turn;
      return pp.scan && pp.state === "done" ? page((args.at as [number, number]) ?? [0, 0]) : { scan: pp.scan, state: pp.state };
    case "photos.view":
      pp.opts = { ...pp.opts, ...(args.opts as Partial<PickOpts>) };
      pp.turn++;
      return page([0, 0]);
    case "photos.keep": {
      for (const n of args.items as number[]) pp.star.set(bursts.find((b) => b.includes(n))![0], n);
      pp.turn++;
      return { ...page([0, 0]), next: null, groups: build().filter((g) => g.files.some((f) => (args.items as number[]).includes(f[0]))) };
    }
    case "photos.info": {
      const x = every[item];
      const g = build().find((v) => v.files.some((f) => f[0] === item));
      const me = g?.files.find((f) => f[0] === item);
      const o = pp.opts.mode === "similar" && g && me ? (me[4] ? [...g.files].filter((f) => f !== me).sort((a, b) => b[12] - a[12])[0] : g.files.find((f) => f[4])!) : null;
      const row = (what: string, a: string, b: string): [string, string, string, boolean] => [what, a, b, a !== b];
      return {
        item,
        rows: [["파일", x.path], ["크기", `${mb(x.size)} · ${x.w}×${x.h}`], ...(x.ai ? ([["AI", `${x.ai.tool} · ${x.ai.model} (정보: PNG 글)`], ["작가", x.ai.artists.map((a) => a + " (artist:)").join(", ")], ["그림 속 글", "봄이에요"], ["프롬프트", x.ai.prompt], ["네거티브", x.ai.negative], ["설정", "시드 123456789 · 단계 28 · 샘플러 k_euler_ancestral · CFG 5.0"]] as [string, string][]) : ([["찍은 시각", x.when + " (사진 정보(EXIF))"], ["기종", "지어낸 폰 15"], ...(x.place ? [["위치", `34.66870, 135.50130 · ${x.place}`]] : []), ["선명도·밝기", `선명도 ${x.sharp.toFixed(0)} · 밝기 121/255 · 대비 54`]] as [string, string][]))],
        why: o ? me![7] : "",
        other: o ? o[0] : -1,
        compare: o ? [row("선명함", x.sharp.toFixed(0), o[12].toFixed(0)), row("찍은 시각", x.when, every[o[0]].when), row("해상도", `${x.w}×${x.h}`, `${o[10]}×${o[11]}`), row("크기", mb(x.size), mb(o[2])), row("밝기", "121", "118"), row("흐림·어두움", x.sharp < 25 ? "흐림·흔들림" : "없음", o[12] < 25 ? "흐림·흔들림" : "없음")] : [],
        copy: x.ai ? { prompt: x.ai.prompt, negative: x.ai.negative, artists: x.ai.artists.map((a) => "artist:" + a).join(", ") } : {},
        tags: x.ai ? [...x.ai.artists.map((a): [string, boolean, boolean] => [a, true, true]), ...["1girl", "cherry blossoms", "sitting on a bench", "looking at viewer", "wind"].map((t): [string, boolean, boolean] => [t, false, false])] : [],
        clock: x.ai ? null : { camera: "지어낸 폰 15", minutes: pp.clock, time: x.when.replace(" ", "T") },
      } satisfies PickInfo;
    }
    case "photos.group": {
      const g = build()[args.g as number];
      return { title: g.title, folder: g.folder, artists: pp.opts.mode === "ai" ? "artist:wlop, artist:ask (askzy)" : "", lines: pp.opts.mode === "trips" ? ["2026-05-02 10:00 ~ 2026-05-14 10:00 · 집에서 떨어진 곳(여행)", g.tip] : pp.opts.mode === "ai" ? ["작가: wlop (12), ask (askzy) (6)", "많이 쓴 태그: 1girl (6), cherry blossoms (6), sitting on a bench (6)"] : g.tip ? [g.tip] : [] };
    }
    case "photos.name":
      pp.names.set((pp.opts.mode === "ai" ? 10 : 0) + (pp.opts.mode === "ai" ? (args.g as number) : 1 - (args.g as number)), String(args.name).trim().replace(/[<>:"/\\|?*]/g, "_"));
      return { g: args.g, folder: String(args.name).trim().replace(/[<>:"/\\|?*]/g, "_") };
    case "photos.clock":
      pp.clock = args.time ? Math.round((new Date(String(args.time)).getTime() - new Date(every[item].when.replace(" ", "T")).getTime()) / 60_000) : 0;
      pp.turn++;
      return { minutes: pp.clock };
    case "photos.artists":
      pp.turn++;
      return { ok: true };
    case "photos.collect_check": {
      const ids = new Set(args.items as number[]);
      const by = build().map((g) => [g.folder, g.files.filter((f) => ids.has(f[0]))] as const).filter(([, f]) => f.length);
      const n = by.reduce((a, [, f]) => a + f.length, 0);
      return { base: String(args.base), folders: by.map(([name, f], i) => [name, f.length, i === 1]), same: 0, moves: n, bytes: by.flatMap(([, f]) => f).reduce((a, f) => a + f[2], 0), other_drive: !String(args.base).startsWith("D:") } satisfies PickCollectCheck;
    }
  }
  const job = `p${++pp.jobs}`;
  if (cmd === "photos.scan") {
    const before = { ...pp };
    Object.assign(pp, { scan: job, state: "run", folder: args.folder, sub: args.subfolders !== false, turn: 1 });
    let i = 0;
    const tick = () => {
      if (cancelled.has(job)) {
        Object.assign(pp, { scan: before.scan, state: "done", folder: before.folder, turn: before.turn });
        return send({ event: "job.failed", job, cmd, error: { code: "cancelled", message: "중지했어요." } });
      }
      if (i++ >= 7) {
        pp.state = "done";
        return send({ event: "job.done", job, cmd, result: { scan: job, total: every.length } });
      }
      send({ event: "job.progress", job, cmd, done: i * 10, total: 70, text: `사진 읽는 중… ${i * 10} / 70` });
      setTimeout(tick, 180);
    };
    setTimeout(tick, 60);
    return { job };
  }
  if (cmd === "photos.export") {
    setTimeout(() => send({ event: "job.done", job, cmd, result: { path: `${pp.folder}\\bangju-photos.json`, count: every.length } }), 300);
    return { job };
  }
  // photos.hold · photos.collect
  const ids = args.items as number[];
  setTimeout(() => send({ event: "job.progress", job, cmd, done: 1, total: ids.length, text: `옮기는 중… 1 / ${ids.length}` }), 200);
  setTimeout(() => {
    ids.forEach((n) => pp.gone.add(n));
    pp.last = ids;
    pp.turn++;
    send({ event: "job.done", job, cmd, result: { batch: "photos-move", ok: ids.length, bytes: ids.reduce((a, n) => a + every[n].size, 0), asked: ids.length, failed: [], failed_count: 0 } });
  }, 700);
  return { job };
}
/** [되돌리기] */
export function mockPhotoPickBack() {
  pp.gone.clear();
  pp.turn++;
}
