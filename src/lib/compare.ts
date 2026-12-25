/** 목록 정렬: 숫자는 숫자로, 글은 한글 차례로 (이름 속 숫자는 크기대로). */
export function compare(a: string | number, b: string | number): number {
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), "ko", { sensitivity: "base", numeric: true });
}
