// 0.16.0: 목록에 보이는 프로그램 파일의 아이콘 (작업 관리·프로그램 지우기).
// 본체(file_icons)가 윈도우에서 꺼내 그림 파일로 두고, 여기서는 한 번 받은 것을 기억한다. 조금씩 나눠 받아서 화면이 멈추지 않는다.
import { useEffect, useMemo, useState } from "react";
import type { Api } from "./api";

const CHUNK = 24;
const got = new Map<string, string | null>(); // 경로 → 그림 파일 (null = 아이콘이 없음)
const asking = new Set<string>();
const watchers = new Set<() => void>();

/** 아이콘을 물어볼 수 있는 경로만 (본체 icons.rs 의 is_icon_file 과 같은 뜻). */
export const canAsk = (p: string) => /^[a-z]:[\\/].+\.(exe|ico)$/i.test(p);

async function ask(api: Api, paths: string[]) {
  const want = [...new Set(paths)].filter((p) => canAsk(p) && !got.has(p) && !asking.has(p));
  want.forEach((p) => asking.add(p));
  for (let i = 0; i < want.length; i += CHUNK) {
    const part = want.slice(i, i + CHUNK);
    try {
      const r = await api.fileIcons(part);
      part.forEach((p) => got.set(p, r[p] ?? null));
    } catch {
      part.forEach((p) => got.set(p, null));
    }
    part.forEach((p) => asking.delete(p));
    watchers.forEach((w) => w());
  }
}

/** 이 경로들의 아이콘 주소. 아직 못 받았거나 없으면 undefined (글자 타일을 보여 준다). */
export function useFileIcons(api: Api, paths: string[]): (path: string) => string | undefined {
  const [, again] = useState(0);
  const key = useMemo(() => [...new Set(paths)].sort().join("|"), [paths]);
  useEffect(() => {
    const w = () => again((n) => n + 1);
    watchers.add(w);
    return () => void watchers.delete(w);
  }, []);
  useEffect(() => {
    void ask(api, paths);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, key]);
  return (path) => {
    const p = got.get(path);
    return p ? api.iconUrl(p) : undefined;
  };
}
