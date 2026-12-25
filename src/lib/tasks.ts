// 0.15.0: 작업 관리 화면의 계산 (화면 부품 없이, tools/ui-tests 에서 시험).
// 실행 중인 것을 읽고 끝내는 일은 방주(tasks.*)가 하고, 여기서는 받은 줄을 거르고 늘어놓고 물어볼 말을 만든다.
import { compare } from "./compare";
import type { StartupRow, TaskEnd, TaskRow } from "./types";

export type TaskSort = "name" | "safety" | "mem" | "cpu" | "count" | "startup" | "desc";
export type TaskKind = "app" | "back" | "windows";
export type TaskFilter = "all" | TaskKind | "unneeded";
/** 윈도우 작업 관리자의 나누기와 같은 이름·차례 (0.16.0) */
export const TASK_KINDS: { key: TaskKind; label: string; about: string }[] = [
  { key: "app", label: "앱", about: "지금 창이 떠 있는 프로그램이에요 (최소화한 것도)" },
  { key: "back", label: "백그라운드 프로세스", about: "창 없이 뒤에서 도는 프로그램이에요. 트레이에만 있는 것도 여기예요" },
  { key: "windows", label: "윈도우 프로세스", about: "윈도우에 딸린 것이에요" },
];
export const TASK_FILTERS: { key: TaskFilter; label: string }[] = [{ key: "all", label: "모두" }, ...TASK_KINDS, { key: "unneeded", label: "필요 없음 표시" }];
/** 안전도 차례: 끝내도 되는 것부터 */
const RANK: Record<string, number> = { app: 0, unknown: 1, windows: 2, self: 3, core: 4 };
const num = (n: number) => n.toLocaleString();

/** 어느 묶음인지. 방주 1.17.0부터 방주가 알려 주고, 그 전 방주면 창이 있는지로 짐작한다. */
export const kindOf = (r: TaskRow): TaskKind => r.kind ?? (r.windows > 0 ? "app" : r.safety === "core" || r.safety === "windows" ? "windows" : "back");

export interface TaskGroup {
  kind: TaskKind;
  label: string;
  about: string;
  rows: TaskRow[];
  mem: number;
}
/** 앱 → 백그라운드 → 윈도우로 묶는다. 줄 차례는 받은 그대로, 빈 묶음은 뺀다. */
export function groupTasks(rows: TaskRow[]): TaskGroup[] {
  return TASK_KINDS.map((k) => {
    const own = rows.filter((r) => kindOf(r) === k.key);
    return { kind: k.key, label: k.label, about: k.about, rows: own, mem: own.reduce((a, r) => a + r.mem, 0) };
  }).filter((g) => g.rows.length);
}

export function filterRows(rows: TaskRow[], view: TaskFilter, text: string): TaskRow[] {
  const q = text.trim().toLowerCase();
  return rows.filter(
    (r) =>
      (!q || r.name.toLowerCase().includes(q) || r.exe.toLowerCase().includes(q) || r.desc.toLowerCase().includes(q)) &&
      (view === "all" || (view === "unneeded" ? r.unneeded : kindOf(r) === view)),
  );
}

export function sortRows(rows: TaskRow[], key: TaskSort, desc: boolean): TaskRow[] {
  const val = (r: TaskRow) => (key === "safety" ? RANK[r.safety] : r[key]);
  const out = [...rows].sort((a, b) => compare(val(a), val(b)) || compare(b.mem, a.mem) * (desc ? -1 : 1));
  return desc ? out.reverse() : out;
}

/** 몇 초마다 새로 받아도 줄이 마우스 밑에서 움직이지 않게: 보던 차례를 지키고, 새로 생긴 것만 뒤에 붙인다. */
export function keepOrder(rows: TaskRow[], before: string[]): TaskRow[] {
  const by = new Map(rows.map((r) => [r.key, r]));
  const old = before.flatMap((k) => by.get(k) ?? []);
  const had = new Set(before);
  return [...old, ...rows.filter((r) => !had.has(r.key))];
}

/** 끝내기 전에 물어볼 말. */
export function endLines(rows: TaskRow[], sizeText: (n: number) => string): string[] {
  const names = rows.slice(0, 8).map((r) => `${r.name}${r.count > 1 ? ` (${num(r.count)}개)` : ""} · ${sizeText(r.mem)}`);
  const out = [rows.length > 1 ? `${num(rows.length)}개를 끝낼까요?` : "이 프로그램을 끝낼까요?", ...names];
  if (rows.length > 8) out.push(`… 외 ${num(rows.length - 8)}개`);
  if (rows.some((r) => r.windows > 0)) out.push("창이 있는 프로그램에는 먼저 '닫기'를 보내요(X 버튼과 같아요). 저장할지 물으면 답해 주세요.");
  if (rows.some((r) => r.windows === 0)) out.push("창이 없는 것은 바로 끝내요.");
  if (rows.some((r) => r.safety === "windows")) out.push("윈도우 기능이 들어 있어요. 끝내면 그 기능이 잠깐 안 될 수 있어요(대부분 윈도우가 다시 켜요).");
  if (rows.some((r) => r.safety === "unknown")) out.push("권한이 없어서 어떤 프로그램인지 못 본 것이 있어요. 모르는 것이면 먼저 확인해 주세요.");
  return out;
}

/** 안 꺼진 것을 강제로 끝낸 뒤: 앞의 결과에 이어 붙인다 (앞에서 못 끝낸 것도 계속 보이게). */
export function mergeEnd(before: TaskEnd, after: TaskEnd): TaskEnd {
  return {
    closed: [...before.closed, ...after.closed],
    failed: [...before.failed, ...after.failed],
    again: [...before.again, ...after.again],
    again_text: after.again_text || before.again_text,
    left: after.left,
    blocked: [...before.blocked, ...after.blocked],
    admin: before.admin || after.admin,
  };
}

/** 끝낸 뒤 한 줄. 못 끝낸 것과 스스로 다시 켜진 것은 아래에 따로 (failLines). */
export function endSummary(r: TaskEnd): string {
  const parts = [];
  if (r.closed.length) parts.push(r.closed.length > 3 ? `${r.closed.slice(0, 3).join(", ")} 외 ${num(r.closed.length - 3)}개를 끝냈어요.` : `${r.closed.join(", ")}: 끝냈어요.`);
  const bad = r.failed.length + r.left.length;
  if (bad) parts.push(`끝내지 못한 것 ${num(bad)}개`);
  if (r.again.length) parts.push(`스스로 다시 켜진 것 ${num(r.again.length)}개`);
  if (!parts.length) parts.push("이미 꺼져 있었어요.");
  return parts.join(" ");
}

export function failLines(r: TaskEnd): string[] {
  const out = [...r.failed.map((f) => `${f.name} — ${f.why}`), ...r.left.map((f) => `${f.name} — 아직 켜져 있어요`), ...r.blocked.map((f) => `${f.name} — ${f.why}`)];
  if (r.again.length) out.push(`${r.again.join(", ")} — ${r.again_text}`);
  if (r.admin) out.push("관리자 권한으로 도는 프로그램은 방주 창 [작업 관리]에서 방주를 관리자 권한으로 다시 열어야 끝낼 수 있어요.");
  return out;
}

export type StartupSort = "name" | "state" | "desc" | "path" | "where";
/** 다시 켜짐(손봐야 할 것) → 켜짐 → 꺼 둠 */
const stateOf = (r: StartupRow) => (r.again ? 0 : r.on ? 1 : 2);
export const stateText = (r: StartupRow) => (r.again ? "다시 켜짐" : r.on ? "켜짐" : "꺼 둠");

export function sortStartup(rows: StartupRow[], key: StartupSort, desc: boolean): StartupRow[] {
  const val = (r: StartupRow) => (key === "state" ? stateOf(r) : r[key]);
  const out = [...rows].sort((a, b) => compare(val(a), val(b)) || compare(a.name, b.name));
  return desc ? out.reverse() : out;
}

export const LOCK_TEXT: Record<"admin" | "policy", string> = {
  admin: "모든 사용자용이라 관리자 권한이 있어야 바꿀 수 있어요. 방주 창 [작업 관리]에서 [관리자 권한으로 다시 열기]를 눌러 주세요.",
  policy: "회사·학교 정책으로 정해져 있어서 바꿀 수 없어요.",
};

export function startupLines(rows: StartupRow[], on: boolean): string[] {
  const names = rows.map((r) => r.name);
  return [
    `${names.slice(0, 8).join(", ")}${names.length > 8 ? ` 외 ${num(names.length - 8)}개` : ""}: 윈도우에 로그인할 때 ${on ? "다시 켜지게" : "안 켜지게"} 할까요?`,
    "다음에 로그인할 때부터 적용돼요. 지금 켜져 있는 것은 그대로예요.",
    "지우는 것이 아니라 윈도우 작업 관리자의 '시작 앱'처럼 표시만 바꿔서, 언제든 다시 바꿀 수 있어요.",
  ];
}
