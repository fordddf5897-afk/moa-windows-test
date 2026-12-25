// 단축키 글 ("Ctrl+Shift+Q")과 누른 키 맞춰 보기 (화면 없이, `npm test`). 글의 모양은 본체(hotkey.rs)가 알아듣는 것과 같다.
type Key = Pick<KeyboardEvent, "ctrlKey" | "altKey" | "metaKey" | "shiftKey" | "code" | "key">;

/** "KeyK" -> "K", "Digit1" -> "1", "Space" -> "Space" (format the Rust side understands) */
export function keyName(code: string): string | null {
  if (/^Key[A-Z]$/.test(code)) return code.slice(3);
  if (/^Digit\d$/.test(code)) return code.slice(5);
  if (/^F\d{1,2}$/.test(code)) return code;
  const ok = ["Space", "Backquote", "Minus", "Equal", "BracketLeft", "BracketRight", "Backslash", "Semicolon", "Quote", "Comma", "Period", "Slash", "Enter", "Tab", "Insert", "Home", "End", "PageUp", "PageDown"];
  return ok.includes(code) ? code : null;
}

export const modsOf = (e: Key) => [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Super"].filter(Boolean) as string[];

/** 누른 키를 단축키 글로. 한글 상태에서도 되게 자리(code)로 보고, 자리 없이 글자만 보내는 키보드·매크로는 글자로 */
export function comboOf(e: Key): string | null {
  const k = e.code ? keyName(e.code) : /^[a-z0-9]$/i.test(e.key) ? e.key.toUpperCase() : null;
  return k && [...modsOf(e), k].join("+");
}

const parts = (s: string) =>
  s
    .toLowerCase()
    .split("+")
    .map((p) => p.trim())
    .sort()
    .join("+");
export const sameKey = (a: string, b: string) => !!a.trim() && parts(a) === parts(b);

/** 모아 안이나 윈도우에서 이미 쓰는 키 (App.tsx · tabs.ts · dragPick.ts · 글자 칸) */
const TAKEN = new Set([..."ACVXZYFLRPJU123456789"].map((k) => "ctrl+" + k.toLowerCase()).concat(["ctrl+enter", "ctrl+tab", "ctrl+shift+tab", "ctrl+space", "alt+f4", "alt+tab", "alt+enter"]).map(parts));

/** 완전히 종료하는 단축키로 쓸 수 없는 이유. 써도 되면 "" */
export function quitKeyProblem(key: string, open: string): string {
  const p = parts(key).split("+");
  if (p.includes("super") || !(p.includes("ctrl") || p.includes("alt"))) return "Ctrl이나 Alt와 함께 눌러 주세요";
  if (sameKey(key, open)) return "열기 단축키와 같아요. 다른 키를 눌러 주세요";
  return TAKEN.has(parts(key)) ? "이미 쓰는 키예요. 다른 키를 눌러 주세요" : "";
}
/** 여는 단축키로 쓸 수 없는 이유 (모아가 아는 것만. 다른 프로그램이 쓰는지는 본체가 등록하면서 안다) */
export const openKeyProblem = (key: string, quit: string) => (sameKey(key, quit) ? "완전히 종료 단축키와 같아요. 다른 키를 눌러 주세요" : "");
