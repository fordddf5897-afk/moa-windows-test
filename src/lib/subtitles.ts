// 0.18.0 자막: smi · srt · vtt · ass 의 글을 시각과 줄로 나눈다. 화면 없이 시험한다.
// 파일 속 글은 그대로 화면에 넣지 않는다 — 굵게·기울임·색만 알아듣고 나머지 꾸밈은 버린다 (Run 으로만 내어 준다).

export interface Run {
  text: string;
  b?: boolean;
  i?: boolean;
  u?: boolean;
  color?: string;
  /** 한자 위에 작게 다는 읽는 법 */
  ruby?: string;
}
export interface Cue {
  from: number;
  to: number;
  lines: Run[][];
  /** 화면 위쪽에 ({\an8}) */
  top?: boolean;
}
export interface SubTrack {
  /** smi 하나에 여러 말이 들어 있을 때의 이름 ("한국어"). 하나뿐이면 "" */
  name: string;
  cues: Cue[];
}

const NAMED: Record<string, string> = { nbsp: " ", lt: "<", gt: ">", amp: "&", quot: '"', apos: "'", hellip: "…", middot: "·", copy: "©", reg: "®", hearts: "♥", ldquo: "“", rdquo: "”", lsquo: "‘", rsquo: "’" };
export function entities(s: string): string {
  return s.replace(/&(#x?[0-9a-f]+|[a-z]+);?/gi, (all, k: string) => {
    if (k[0] === "#") {
      const n = /^#x/i.test(k) ? parseInt(k.slice(2), 16) : parseInt(k.slice(1), 10);
      return n > 0 && n < 0x110000 && !(n >= 0xd800 && n < 0xe000) ? String.fromCodePoint(n) : "";
    }
    return NAMED[k.toLowerCase()] ?? all;
  });
}
function colorOf(v: string | undefined): string | undefined {
  const c = (v ?? "").trim().replace(/^["']|["']$/g, "");
  if (/^#?[0-9a-f]{6}$/i.test(c)) return "#" + c.replace("#", "").toLowerCase();
  return /^[a-z]{3,20}$/i.test(c) ? c.toLowerCase() : undefined;
}

/** 꾸밈이 섞인 글 → 줄마다 조각들. 빈 줄은 뺀다. */
export function runsOf(text: string): Run[][] {
  const lines: Run[][] = [[]];
  let [b, i, u] = [0, 0, 0];
  const colors: (string | undefined)[] = [];
  let rt = false;
  const put = (raw: string) => {
    entities(raw)
      .split("\n")
      .forEach((t, k) => {
        if (k) lines.push([]);
        if (!t) return;
        const line = lines[lines.length - 1];
        const last = line[line.length - 1];
        if (rt) {
          if (last) last.ruby = (last.ruby ?? "") + t.trim();
          return;
        }
        const run: Run = { text: t, ...(b > 0 && { b: true }), ...(i > 0 && { i: true }), ...(u > 0 && { u: true }) };
        const color = [...colors].reverse().find(Boolean);
        if (color) run.color = color;
        if (last && !last.ruby && !!last.b === !!run.b && !!last.i === !!run.i && !!last.u === !!run.u && last.color === run.color) last.text += t;
        else line.push(run);
      });
  };
  let at = 0;
  for (const m of text.matchAll(/<(\/?)([a-z][a-z0-9]*)((?:[\s.][^<>]*)?)\/?>|\{\\[^{}]*\}/gi)) {
    put(text.slice(at, m.index));
    at = m.index + m[0].length;
    const tag = (m[2] ?? "").toLowerCase();
    const d = m[1] ? -1 : 1;
    if (tag === "b") b = Math.max(0, b + d);
    else if (tag === "i") i = Math.max(0, i + d);
    else if (tag === "u") u = Math.max(0, u + d);
    else if (tag === "br") lines.push([]);
    else if (tag === "rt") rt = d > 0;
    else if (tag === "font") d > 0 ? colors.push(colorOf(/color\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/i.exec(m[3])?.[1])) : colors.pop();
  }
  put(text.slice(at));
  return lines
    .map((l) => {
      if (l.length) l[0].text = l[0].text.replace(/^\s+/, "");
      const end = l[l.length - 1];
      if (end) end.text = end.text.replace(/\s+$/, "");
      return l.filter((r) => r.text);
    })
    .filter((l) => l.some((r) => r.text.trim()));
}

const clock = (h: string | undefined, m: string, s: string, f: string) => Number(h ?? 0) * 3600 + Number(m) * 60 + Number(s) + Number((f + "00").slice(0, 3)) / 1000;
const TIME = String.raw`(?:(\d+):)?(\d{1,2}):(\d{2})[,.:](\d{1,3})`;
const ARROW = new RegExp(String.raw`^\s*${TIME}\s*-+>\s*${TIME}(.*)$`);

/** srt 와 vtt */
export function parseSrt(text: string): Cue[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const out: Cue[] = [];
  for (let k = 0; k < lines.length; k++) {
    const m = ARROW.exec(lines[k]);
    if (!m) continue;
    const body: string[] = [];
    let j = k + 1;
    // 다음 시각 줄 앞까지. 빈 줄 뒤에도 글이 이어지는 파일이 있어서 시각 줄로 끝을 안다
    while (j < lines.length && !ARROW.test(lines[j])) body.push(lines[j++]);
    if (j < lines.length && /^\s*\d+\s*$/.test(body[body.length - 1] ?? "") && (body.length === 1 || !body[body.length - 2].trim())) body.pop();
    while (body.length && !body[body.length - 1].trim()) body.pop();
    const raw = body.join("\n");
    const cue: Cue = { from: clock(m[1], m[2], m[3], m[4]), to: clock(m[5], m[6], m[7], m[8]), lines: runsOf(raw.replace(/<v(?:\.[^\s>]*)?\s+[^>]*>/gi, "")) };
    if (/\{\\an?[789]\}/.test(raw) || /line:\s*(?:0|[1-3]\d?)%?(?:\s|,|$)/.test(m[9])) cue.top = true;
    if (cue.lines.length && cue.to > cue.from) out.push(cue);
    k = j - 1;
  }
  return out.sort((a, b) => a.from - b.from);
}

const LANG: [RegExp, string][] = [
  [/^(kr|ko|kor|korean|한국어|한글)/i, "한국어"],
  [/^(en|eg|eng|english|영어)/i, "영어"],
  [/^(jp|ja|jpn|japanese|일본어)/i, "일본어"],
  [/^(cn|zh|ch|chi|chinese|중국어)/i, "중국어"],
];
export const langName = (code: string) => LANG.find(([r]) => r.test(code))?.[1] ?? code;

export function parseSmi(text: string): SubTrack[] {
  const src = text.replace(/<!--|-->/g, "").replace(/\r\n?/g, "\n");
  const style = /<style[^>]*>([\s\S]*?)<\/style>/i.exec(src)?.[1] ?? "";
  const names = new Map<string, string>();
  for (const m of style.matchAll(/\.([a-z0-9_]+)\s*\{([^}]*)\}/gi)) names.set(m[1].toLowerCase(), langName(/lang\s*:\s*["']?([a-z가-힣-]+)/i.exec(m[2])?.[1] ?? /name\s*:\s*["']?([^;"']+)/i.exec(m[2])?.[1]?.trim() ?? m[1]));
  const syncs = [...src.matchAll(/<sync\s[^>]*?start\s*=\s*["']?\s*(-?\d+)[^>]*>/gi)].map((m, k, all) => ({ at: Number(m[1]) / 1000, body: src.slice(m.index + m[0].length, all[k + 1]?.index ?? src.length).replace(/<\/?(?:body|sami)[^>]*>[\s\S]*$/i, "") }));
  const tracks = new Map<string, { at: number; lines: Run[][] }[]>();
  for (const s of syncs) {
    const parts = s.body.split(/<p(?=[\s>])/i);
    const add = (cls: string, raw: string) => {
      const t = tracks.get(cls);
      const one = { at: s.at, lines: runsOf(raw.replace(/\s*\n\s*/g, " ").replace(/<\/p>/gi, "")) };
      if (t) t.push(one);
      else tracks.set(cls, [one]);
    };
    if (parts.length === 1) add([...tracks.keys()][0] ?? "", parts[0]);
    for (const p of parts.slice(1)) {
      const end = p.indexOf(">");
      add((/class\s*=\s*["']?([a-z0-9_]+)/i.exec(p.slice(0, end))?.[1] ?? "").toLowerCase(), p.slice(end + 1));
    }
  }
  const out: SubTrack[] = [];
  for (const [cls, list] of tracks) {
    list.sort((a, b) => a.at - b.at);
    const cues: Cue[] = [];
    list.forEach((x, k) => {
      if (!x.lines.length) return;
      // 같은 시각에 두 번 적은 것은 한 자막으로
      const next = list.slice(k + 1).find((y) => y.at > x.at);
      cues.push({ from: Math.max(0, x.at), to: next ? next.at : x.at + 5, lines: x.lines });
    });
    if (cues.length) out.push({ name: names.get(cls) ?? langName(cls), cues });
  }
  // 글이 많은 것이 먼저. 한국어가 있으면 그것부터
  out.sort((a, b) => Number(b.name === "한국어") - Number(a.name === "한국어") || b.cues.length - a.cues.length);
  if (out.length === 1) out[0].name = "";
  return out;
}

/** ass 를 꾸밈 없이 글만 (자막 모양을 내가 정한 대로 볼 때) */
export function parseAss(text: string): Cue[] {
  const out: Cue[] = [];
  let order: string[] = [];
  let events = false;
  for (const line of text.replace(/\r\n?/g, "\n").split("\n")) {
    const head = /^\s*\[(.+)\]\s*$/.exec(line);
    if (head) events = head[1].toLowerCase() === "events";
    else if (events && /^format\s*:/i.test(line)) order = line.slice(line.indexOf(":") + 1).split(",").map((x) => x.trim().toLowerCase());
    else if (events && /^dialogue\s*:/i.test(line)) {
      const n = order.length || 10;
      const p = line.slice(line.indexOf(":") + 1).split(",");
      const get = (k: string, d: number) => (p[order.length ? order.indexOf(k) : d] ?? "").trim();
      const raw = p.slice(n - 1).join(",");
      const [a, b] = [get("start", 1), get("end", 2)].map((t) => new RegExp(`^${TIME}$`).exec(t));
      if (!a || !b || /\{[^}]*\\p[1-9]/.test(raw)) continue; // 그림을 그리는 줄
      const cue: Cue = { from: clock(a[1], a[2], a[3], a[4]), to: clock(b[1], b[2], b[3], b[4]), lines: runsOf(raw.replace(/\{[^}]*\}/g, "").replace(/\\N/g, "\n").replace(/\\[nh]/g, " ").replace(/</g, "&lt;")) };
      if (/\{[^}]*\\an?[789]/.test(raw)) cue.top = true;
      if (cue.lines.length && cue.to > cue.from) out.push(cue);
    }
  }
  return out.sort((a, b) => a.from - b.from);
}

/** 이 시각에 보일 것들. 목록은 시작한 순서로 늘어서 있다. */
export function cuesAt(cues: Cue[], t: number): Cue[] {
  let a = 0;
  let b = cues.length;
  while (a < b) {
    const m = (a + b) >> 1;
    if (cues[m].from <= t) a = m + 1;
    else b = m;
  }
  const out: Cue[] = [];
  for (let k = a - 1; k >= 0 && k > a - 40; k--) if (cues[k].to > t) out.unshift(cues[k]);
  return out;
}

/** 자막 파일 하나를 읽는다. ass 는 꾸밈까지 그릴 수 있게 글도 그대로 준다. */
export function readSubtitle(kind: string, text: string): { tracks: SubTrack[]; ass?: string } {
  // 확장자가 틀린 파일이 많다 → 안을 보고 정한다
  if (/^\s*\[script info\]/im.test(text) || /^dialogue\s*:/im.test(text)) return { tracks: [{ name: "", cues: parseAss(text) }], ass: text };
  if (/<sync\s/i.test(text)) return { tracks: parseSmi(text) };
  const cues = parseSrt(text);
  return { tracks: cues.length || kind === "srt" || kind === "vtt" ? [{ name: "", cues }] : [] };
}
