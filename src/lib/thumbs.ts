// 0.18.2 썸네일: 한 번 나온 것은 기다리지 않고 바로, 연 폴더의 나머지는 뒤에서 미리. 만들고 기억하는 것은 본체(thumbs.rs)가 한다.
import { useEffect, useState } from "react";
import type { Api } from "./api";

interface File {
  path: string;
  mtime: number;
  cloud?: boolean;
}
/** 이번에 화면에 나온 적이 있는 주소 */
const seen = new Set<string>();

/** 썸네일 주소. 처음 보는 것은 잠깐 머문 칸만 받는다 (빨리 굴려 지나가면 받지 않는다) */
export function useThumb(url: string | null): { src: string; ready: boolean; onLoad: () => void } {
  const had = !!url && seen.has(url);
  const [on, setOn] = useState("");
  const [ready, setReady] = useState("");
  useEffect(() => {
    if (!url || seen.has(url)) return;
    const t = window.setTimeout(() => setOn(url), 60);
    return () => window.clearTimeout(t);
  }, [url]);
  return {
    src: url && (had || on === url) ? url : "",
    ready: had || (!!url && ready === url),
    onLoad: () => {
      if (!url) return;
      if (seen.size > 20_000) seen.clear();
      seen.add(url);
      setReady(url);
    },
  };
}

/** 이 목록의 썸네일을 미리 만들어 두게 한다. rest = 지금은 쉬기 (영상을 보는 중), reading = 새 파일을 읽는 중 */
export function useAhead(api: Api, list: File[], px: number, { rest = false, reading = false } = {}) {
  useEffect(() => {
    if (rest) return void api.mediaAhead([], px).catch(() => {});
    if (!list.length) return;
    const files = list.filter((f) => !f.cloud).slice(0, reading ? 300 : 1500);
    const t = window.setTimeout(() => void api.mediaAhead(files.map((f) => [f.path, f.mtime]), px).catch(() => {}), 700);
    return () => window.clearTimeout(t);
  }, [api, list, px, rest, reading]);
}
