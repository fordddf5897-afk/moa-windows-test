// 0.19.0: 갤러리·영상·음악에서 사진이나 영상을 오른쪽 클릭했을 때 나오는 '중복 찾기' 줄 (사용자 요청 12-24).
// 누르면 [방주] 탭의 [중복 찾기]가 열리면서 바로 찾는다. ← 로 보던 탭에 돌아온다.
import { folderOf } from "./media";
import type { DupArgs, DupKind } from "./types";

/** roots = 그 탭에 넣은 폴더들 ('같은 것 찾기'는 그 안을 모두 본다) */
export function dupItems(paths: string[], kind: DupKind, roots: string[], go: (want: DupArgs) => void): { label: string; separatorBefore?: boolean; onClick: () => void }[] {
  const what = kind === "video" ? "영상과" : kind === "audio" ? "곡과" : "사진과";
  const folders = [...new Set(paths.map(folderOf))];
  if (paths.length === 1)
    return [
      { label: `이 ${what} 같은 파일 찾기`, separatorBefore: true, onClick: () => go({ folders: roots, only: paths[0] }) },
      { label: "이 폴더에서 중복 찾기", onClick: () => go({ folders, kind }) },
    ];
  return [{ label: folders.length === 1 ? "이 폴더에서 중복 찾기" : `선택한 것이 있는 폴더 ${folders.length.toLocaleString()}개에서 중복 찾기`, separatorBefore: true, onClick: () => go({ folders, kind }) }];
}
