// 0.11.0: 파일 찾기 (방주 1.12.0 의 search.*). 화면 두 곳이 같이 쓴다:
// 방주 탭의 [파일 찾기](FindView)와 검색 칸 아래의 '파일에서도 찾기'(FileHits).
// Everything(voidtools)이 꺼져 있으면 방주 창과 똑같이 켠다 — 방주 설정에서 '저절로 켜기'를 꺼 두었으면 켜지 않고 알려 준다.
// 둘 다 사람이 화면을 열거나 누른 뒤에만 부른다 (모아가 방주를 저절로 켜지 않는 규칙).

import type { Api } from "./api";
import type { FindKind, FindRequest, FindResult, FindRow } from "./types";

export const FIND_KINDS: { key: FindKind; label: string }[] = [
  { key: "", label: "전체" },
  { key: "file", label: "파일만" },
  { key: "folder", label: "폴더만" },
  { key: "video", label: "영상" },
  { key: "pic", label: "사진·그림" },
  { key: "audio", label: "음악·소리" },
  { key: "doc", label: "문서" },
  { key: "zip", label: "압축파일" },
  { key: "exe", label: "프로그램" },
];

export const FIND_PAGE = 200;

export const plainRequest = (text: string): FindRequest => ({
  text,
  kind: "",
  folder: "",
  deep: true,
  case: false,
  path: false,
  regex: false,
  sort: "name",
  desc: false,
});

/** 찾기 한 번. Everything이 꺼져 있고 '저절로 켜기'가 켜져 있으면 켜고 다시 찾는다 (onStart: 켜는 중이라고 알리기). */
export async function findFiles(api: Api, req: FindRequest, offset: number, limit: number, onStart?: () => void): Promise<FindResult> {
  const ask = () => api.bangjuCall<FindResult>("search.find", { ...req, offset, limit });
  const r = await ask();
  if (r.engine !== "off" || !r.installed || !r.auto) return r;
  onStart?.();
  await api.bangjuCall("search.start");
  return ask();
}

const norm = (p: string) => p.replace(/[\\/]+$/, "").toLowerCase();
export const samePath = (a: string, b: string) => norm(a) === norm(b);

/** 옮긴 것(과 그 폴더 안에 있던 것)을 목록에서 뺀다 — Everything 색인은 한 박자 늦게 바뀐다. */
export function withoutMoved(rows: FindRow[], moved: string[]): FindRow[] {
  const gone = moved.map(norm);
  return rows.filter((r) => {
    const p = norm(r.path);
    return !gone.some((g) => p === g || p.startsWith(g + "\\"));
  });
}

/** 위 폴더 ("C:\\" 위는 없음 = ""). */
export function parentOf(path: string): string {
  const p = path.replace(/[\\/]+$/, "");
  const i = p.lastIndexOf("\\");
  if (i < 0) return "";
  const up = p.slice(0, i);
  return /^[A-Za-z]:$/.test(up) ? up + "\\" : up;
}

/** 길을 조각으로: C:\\ › 사진 › 여름 */
export function crumbsOf(path: string): { name: string; path: string }[] {
  const out: { name: string; path: string }[] = [];
  for (let p = path; p; p = parentOf(p)) {
    const name = p.replace(/[\\/]+$/, "").split("\\").pop() || p;
    out.unshift({ name, path: p });
    if (out.length > 60) break;
  }
  return path.startsWith("\\\\") ? out.filter((c) => c.path.replace(/^\\\\/, "").includes("\\")) : out; // 네트워크 자리: \\컴퓨터\공유 부터
}

const ARCHIVE = /\.(zip|cbz|7z|rar|cbr|tar|gz|tgz|bz2|xz|iso)$/i;
/** 방주 창에서 안을 볼 수 있는 압축파일 (방주 core/archive_view.py 와 같은 목록) */
export const isArchive = (name: string) => ARCHIVE.test(name);
