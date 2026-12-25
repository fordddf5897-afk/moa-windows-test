// 0.16.0: 프로그램 지우기 화면의 계산 (화면 부품 없이, tools/ui-tests 에서 시험).
// 읽고 지우는 일은 방주(programs.*)가 하고, 여기서는 받은 줄을 거르고 늘어놓고 물어볼 말을 만든다.
import { compare } from "./compare";
import type { OrphanRow, ProgramRow, TraceRow } from "./types";

const num = (n: number) => n.toLocaleString();
const some = (names: string[], max: number) => names.slice(0, max).join(", ") + (names.length > max ? ` 외 ${num(names.length - max)}개` : "");

export type ProgramFilter = "all" | "game" | "care" | "stale";
export const PROGRAM_FILTERS: { key: ProgramFilter; label: string }[] = [
  { key: "all", label: "모두" },
  { key: "game", label: "게임" },
  { key: "care", label: "조심할 것" },
  { key: "stale", label: "이름만 남은 것" },
];
export type ProgramSort = "name" | "tags" | "publisher" | "size" | "install_date" | "version" | "install_dir";

/** 모아에서 고를 수 없는 이유 ("" = 고를 수 있다). */
export function programLock(p: ProgramRow): string {
  if (p.protect === "block") return p.notes.join(" ") || "윈도우나 다른 프로그램에 필요한 것이라 막아 뒀어요.";
  if (!p.can_remove && !p.stale) return "제거 프로그램이 등록되어 있지 않아요.";
  return "";
}

export function filterPrograms(rows: ProgramRow[], view: ProgramFilter, hidden: boolean, text: string): ProgramRow[] {
  const q = text.trim().toLowerCase();
  return rows.filter(
    (p) =>
      (hidden || !p.hidden || (view === "stale" && p.stale)) &&
      (!q || [p.name, p.publisher, ...p.tags].some((x) => x.toLowerCase().includes(q))) &&
      (view === "all" || (view === "game" && (p.game || p.tags.includes("게임") || p.tags.includes("Steam"))) || (view === "care" && p.protect === "caution") || (view === "stale" && p.stale)),
  );
}

export function sortPrograms(rows: ProgramRow[], key: ProgramSort, desc: boolean): ProgramRow[] {
  const val = (p: ProgramRow) => (key === "tags" ? p.tags.join(" ") : p[key]);
  const out = [...rows].sort((a, b) => compare(val(a), val(b)) || compare(a.name, b.name) * (desc ? -1 : 1));
  return desc ? out.reverse() : out;
}

export type OrphanSort = "name" | "size" | "mtime" | "save" | "notes" | "area";
export function sortOrphans(rows: OrphanRow[], key: OrphanSort, desc: boolean): OrphanRow[] {
  const val = (o: OrphanRow) => (key === "save" ? (o.save_hint ? 0 : 1) : key === "notes" ? o.notes.join(" ") : o[key]);
  const out = [...rows].sort((a, b) => compare(val(a), val(b)) || compare(a.path, b.path) * (desc ? -1 : 1));
  return desc ? out.reverse() : out;
}
/** 이 줄을 고를 수 없는 이유 ("" = 고를 수 있다). */
export const orphanLock = (o: OrphanRow) => (o.level === "block" ? o.reasons.join(" ") : o.needs_admin ? "관리자 권한이 있어야 옮길 수 있어요. 방주 창에서 [관리자 권한으로 다시 열기]를 눌러 주세요." : "");

export function orphanLines(rows: OrphanRow[], sizeText: (n: number) => string): string[] {
  const saves = rows.filter((o) => o.save_hint);
  const recent = rows.filter((o) => o.notes.some((n) => n.includes("최근")));
  const danger = rows.filter((o) => o.level === "danger");
  const out = [`${rows.length > 1 ? `폴더 ${num(rows.length)}개` : `'${rows[0]?.name}' 폴더`}(${sizeText(rows.reduce((a, o) => a + o.size, 0))})를 보관함으로 옮길까요?`];
  if (saves.length) out.push(`⚠ 게임 세이브가 있을 수 있어요: ${some(saves.map((o) => o.name), 5)}`);
  if (recent.length) out.push(`⚠ 최근 30일 안에 바뀐 파일이 있어요. 아직 쓰는 프로그램일 수 있어요: ${some(recent.map((o) => o.name), 5)}`);
  for (const o of danger.slice(0, 3)) out.push(`⚠ ${o.name}: ${o.reasons.join(" ")}`);
  out.push("지우지 않고 옮기는 거라 [기록]에서 되돌릴 수 있어요.");
  return out;
}

export type TraceSort = "path" | "confidence" | "what" | "name" | "reason";
const CONF = { high: 0, medium: 1, low: 2 };
export function sortTraces(rows: TraceRow[], key: TraceSort, desc: boolean): TraceRow[] {
  const val = (t: TraceRow) => (key === "confidence" ? CONF[t.confidence] : key === "what" ? t.what_label : t[key]);
  const out = [...rows].sort((a, b) => compare(val(a), val(b)) || compare(a.path, b.path) * (desc ? -1 : 1));
  return desc ? out.reverse() : out;
}
/** 확실한 것만 / 가능성 높은 것까지 고르기 (관리자 권한이 있어야 하는 것은 빼고). */
export const traceKeys = (rows: TraceRow[], upTo: "high" | "medium") => new Set(rows.filter((t) => !t.needs_admin && CONF[t.confidence] <= CONF[upTo]).map((t) => String(t.id)));

export function traceLines(rows: TraceRow[], alive: string[]): string[] {
  const out = [`레지스트리 ${num(rows.length)}개를 지울까요?`, some(rows.map((t) => `${t.name} (${t.what_label})`), 6)];
  if (alive.length) out.push(`⚠ ${some(alive, 3)}은(는) 아직 깔려 있어 보여요. 지우면 그 프로그램이 안 켜지거나 제거가 안 될 수 있어요.`);
  const low = rows.filter((t) => t.confidence === "low").length;
  if (low) out.push(`⚠ ${num(low)}개는 이름 일부만 겹쳐서 다른 프로그램 것일 수 있어요.`);
  const saves = rows.filter((t) => t.save).length;
  if (saves) out.push(`⚠ ${num(saves)}개는 게임 설정이에요. 세이브도 여기 있는 게임이면 처음부터 다시 하게 될 수 있어요.`);
  out.push("하나씩 백업한 뒤에 지워서 [기록]에서 되돌릴 수 있어요. 프로그램 파일과 폴더는 건드리지 않아요.");
  return out;
}

/** 남은 레지스트리를 찾은 뒤 위에 보여 줄 말. */
export function traceSummary(found: number, sure: number, whole: boolean, alive: string[]): string {
  if (!found) return whole ? "가리키는 폴더나 파일이 없는 흔적은 하나도 없어요. 깨끗해요." : "남은 흔적을 찾지 못했어요. 영어나 일본어 원래 이름, 회사 이름으로도 찾아 보세요.";
  if (alive.length) return `${num(found)}개를 찾았어요. ${some(alive, 3)}은(는) 아직 깔려 있어 보여서 하나도 미리 선택하지 않았어요. 먼저 [설치된 프로그램]에서 제거해 주세요.`;
  if (!whole) return `${num(found)}개를 찾았어요. 선택한 것만 지워요.`;
  return (sure ? `${num(found)}개를 찾았어요. 확실한 ${num(sure)}개만 미리 선택했어요.` : `${num(found)}개를 찾았는데 확실한 것은 없어요. 이유를 보고 필요한 것만 선택하세요.`) + " 지워도 PC가 빨라지지는 않아요. 다시 깔 때 꼬이는 것을 막는 용도예요.";
}
