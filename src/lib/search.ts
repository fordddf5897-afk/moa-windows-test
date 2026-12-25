// Search tuned for Korean users:
//   "크롬"   -> 크롬              (normal match)
//   "ㅋㄹ"   -> 크롬              (초성 search)
//   "zmfha" -> 크롬              (typed with the IME in English mode)
//   "크ㄹ"   -> 크롬              (half-typed syllable while the IME is composing)
//   "vsc"   -> Visual Studio Code (word initials)
//   "chrome" -> also matches the file name of the target (chrome.exe)
//
// The trick for the last three Korean cases: convert both the query and the
// app name into the QWERTY keys you would press on a 2-beolsik keyboard, then
// compare those key strings.

import type { AppView, SortKey } from "./types";

const CHO = ["ㄱ", "ㄲ", "ㄴ", "ㄷ", "ㄸ", "ㄹ", "ㅁ", "ㅂ", "ㅃ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅉ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"];
const JUNG = ["ㅏ", "ㅐ", "ㅑ", "ㅒ", "ㅓ", "ㅔ", "ㅕ", "ㅖ", "ㅗ", "ㅘ", "ㅙ", "ㅚ", "ㅛ", "ㅜ", "ㅝ", "ㅞ", "ㅟ", "ㅠ", "ㅡ", "ㅢ", "ㅣ"];
const JONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"];

// 2-beolsik layout (lowercased: ㄲ and ㄱ both become "r", good enough for search).
const KEY: Record<string, string> = {
  ㄱ: "r", ㄲ: "r", ㄴ: "s", ㄷ: "e", ㄸ: "e", ㄹ: "f", ㅁ: "a", ㅂ: "q", ㅃ: "q", ㅅ: "t", ㅆ: "t",
  ㅇ: "d", ㅈ: "w", ㅉ: "w", ㅊ: "c", ㅋ: "z", ㅌ: "x", ㅍ: "v", ㅎ: "g",
  ㅏ: "k", ㅐ: "o", ㅑ: "i", ㅒ: "o", ㅓ: "j", ㅔ: "p", ㅕ: "u", ㅖ: "p", ㅗ: "h", ㅘ: "hk", ㅙ: "ho",
  ㅚ: "hl", ㅛ: "y", ㅜ: "n", ㅝ: "nj", ㅞ: "np", ㅟ: "nl", ㅠ: "b", ㅡ: "m", ㅢ: "ml", ㅣ: "l",
  ㄳ: "rt", ㄵ: "sw", ㄶ: "sg", ㄺ: "fr", ㄻ: "fa", ㄼ: "fq", ㄽ: "ft", ㄾ: "fx", ㄿ: "fv", ㅀ: "fg", ㅄ: "qt",
};

const SYL_START = 0xac00;
const SYL_END = 0xd7a3;

function isSyllable(code: number) {
  return code >= SYL_START && code <= SYL_END;
}

/** "크롬 Chrome" -> "zmfha chrome" */
export function toKeys(text: string): string {
  let out = "";
  for (const ch of text.toLowerCase()) {
    const code = ch.charCodeAt(0);
    if (isSyllable(code)) {
      const i = code - SYL_START;
      out += KEY[CHO[Math.floor(i / 588)]] + KEY[JUNG[Math.floor((i % 588) / 28)]];
      const jong = JONG[i % 28];
      if (jong) out += KEY[jong];
    } else if (KEY[ch]) {
      out += KEY[ch];
    } else {
      out += ch;
    }
  }
  return out;
}

/** "카카오톡" -> "ㅋㅋㅇㅌ" (other characters kept, lowercased) */
export function toChosung(text: string): string {
  let out = "";
  for (const ch of text.toLowerCase()) {
    const code = ch.charCodeAt(0);
    out += isSyllable(code) ? CHO[Math.floor((code - SYL_START) / 588)] : ch;
  }
  return out;
}

function isConsonantOnly(q: string): boolean {
  const s = q.replace(/\s/g, "");
  return s.length > 0 && [...s].every((c) => c >= "ㄱ" && c <= "ㅎ");
}

function hasHangul(q: string): boolean {
  return /[ㄱ-ㆎ가-힣]/.test(q);
}

interface Index {
  name: string;
  words: string[];
  keys: string;
  cho: string;
  initials: string;
  file: string;
}

const indexCache = new Map<string, Index>();

function indexOf(app: AppView): Index {
  const cacheKey = app.id + "\u0000" + app.name;
  let idx = indexCache.get(cacheKey);
  if (!idx) {
    const name = app.name.toLowerCase();
    const words = name.split(/[\s\-_.()[\]]+/).filter(Boolean);
    const file = (app.location || app.target).split(/[\\/]/).pop()?.toLowerCase() ?? "";
    idx = {
      name,
      words,
      keys: toKeys(name).replace(/\s/g, ""),
      cho: toChosung(name).replace(/\s/g, ""),
      initials: words.map((w) => w[0]).join(""),
      file,
    };
    indexCache.set(cacheKey, idx);
  }
  return idx;
}

/** 0 = no match. Higher = better. `alias` = other names of a game (원래 제목·만든 곳·번호), lowercase. */
export function scoreApp(app: AppView, query: string, alias = ""): number {
  const q = query.trim().toLowerCase();
  if (!q) return 0;
  const idx = indexOf(app);
  let s = 0;

  if (idx.name === q) s = 1000;
  else if (idx.name.startsWith(q)) s = 900;
  else if (idx.words.some((w) => w.startsWith(q))) s = 800;
  else if (idx.name.includes(q)) s = 600;
  else if (isConsonantOnly(q)) {
    const c = q.replace(/\s/g, "");
    if (idx.cho.startsWith(c)) s = 750;
    else if (idx.cho.includes(c)) s = 550;
  }

  if (!s && q.length >= 2 && /^[a-z0-9]+$/.test(q) && idx.initials.startsWith(q)) s = 700;

  if (!s && (hasHangul(q) || /^[a-z]+$/.test(q))) {
    const qk = toKeys(q).replace(/\s/g, "");
    if (qk.length >= 2) {
      if (idx.keys.startsWith(qk)) s = 650;
      else if (hasHangul(q) && idx.keys.includes(qk)) s = 450;
      else if (qk.length >= 4 && idx.keys.includes(qk)) s = 350;
    }
  }

  if (!s && q.length >= 2 && idx.file.includes(q)) s = 400;
  if (!s && alias && q.length >= 2 && alias.includes(q)) s = 380;
  // Loose match ("vstdo" -> Visual Studio), only if the query starts like one of the words.
  if (!s && q.length >= 3 && idx.words.some((w) => w[0] === q[0]) && isSubsequence(q.replace(/\s/g, ""), idx.name))
    s = 200;

  if (s) s += Math.min(80, Math.log2(1 + app.launchCount) * 15);
  return s;
}

function isSubsequence(needle: string, hay: string): boolean {
  let i = 0;
  for (const ch of hay) {
    if (ch === needle[i]) i++;
    if (i === needle.length) return true;
  }
  return false;
}

export function searchApps(apps: AppView[], query: string, alias?: Map<string, string>, limit = 60): AppView[] {
  return apps
    .filter((a) => !a.hidden)
    .map((a) => ({ a, s: scoreApp(a, query, alias?.get(a.id)) }))
    .filter((x) => x.s > 0)
    .sort((x, y) => y.s - x.s || y.a.launchCount - x.a.launchCount || x.a.name.localeCompare(y.a.name, "ko"))
    .slice(0, limit)
    .map((x) => x.a);
}

/** Launch count weighted by recency (half-life 14 days). */
export function frecency(app: AppView, now = Date.now()): number {
  if (!app.launchCount) return 0;
  const days = app.lastLaunched ? (now - app.lastLaunched) / 86_400_000 : 365;
  return app.launchCount * Math.pow(0.5, days / 14) + 0.01 * app.launchCount;
}

const byName = (a: AppView, b: AppView) => a.name.localeCompare(b.name, "ko", { sensitivity: "base", numeric: true });

export function sortByName(apps: AppView[]): AppView[] {
  return [...apps].sort(byName);
}

/** Which way a sort goes when its button is first pressed. */
export const SORT_DEFAULT_DESC: Record<SortKey, boolean> = {
  name: false, // 가 → 하
  installed: true, // newest first
  launches: true, // most used first
  recent: true, // last used first
  played: true, // longest played first (게임 tab)
};

/**
 * Order for the 전체 / 게임 / category tabs. `desc` flips the order; apps with
 * an unknown date (0) stay at the end either way, ties go by name.
 * `played` = play time per app id (0.12.0); games without any stay at the end.
 */
export function sortApps(apps: AppView[], key: SortKey, desc: boolean, played?: Map<string, number>): AppView[] {
  if (key === "name") {
    const out = sortByName(apps);
    return desc ? out.reverse() : out;
  }
  const value = (a: AppView) => (key === "installed" ? a.installed : key === "launches" ? a.launchCount : key === "played" ? (played?.get(a.id) ?? 0) : a.lastLaunched);
  const unknownLast = key !== "launches"; // 0 uses is a real count, 0 dates are "don't know"
  return [...apps].sort((a, b) => {
    const va = value(a);
    const vb = value(b);
    if (unknownLast && (va === 0) !== (vb === 0)) return va === 0 ? 1 : -1;
    if (va !== vb) return desc ? vb - va : va - vb;
    return byName(a, b);
  });
}
