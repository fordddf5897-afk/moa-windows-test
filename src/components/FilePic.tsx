// 0.20.0: 파일의 작은 그림 하나 — [중복 찾기]와 [사진 고르기]가 같이 쓴다 (DupView 에 있던 것).
import { useState } from "react";
import type { Api } from "../lib/api";
import { openWith } from "../lib/dups";
import { extOf } from "../lib/media";
import { useThumb } from "../lib/thumbs";

export function FilePic({ api, f, px }: { api: Api; f: { path: string; mtime: number }; px: number }) {
  const [bad, setBad] = useState("");
  const kind = openWith(f.path);
  const url = kind === "photo" || kind === "video" ? api.mediaUrl(f.path, { thumb: px, v: f.mtime }) : null;
  const { src, ready, onLoad } = useThumb(url && bad !== url ? url : null);
  if (!url || bad === url) return <span className="ph-none">.{extOf(f.path)}</span>;
  return src ? <img key={src} className={ready ? "on" : ""} src={src} alt="" draggable={false} onLoad={onLoad} onError={() => setBad(url)} /> : null;
}
