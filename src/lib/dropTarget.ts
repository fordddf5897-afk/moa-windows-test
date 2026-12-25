// 0.12.0: 탐색기에서 끌어다 놓은 것을 지금 화면이 받게 한다 (이름 바꾸기). 받는 화면이 없으면 전처럼 홈에 추가한다 (App.tsx).
export interface DropTarget {
  title: string;
  hint: string;
  onDrop: (paths: string[]) => void;
}

let target: DropTarget | null = null;
export const dropTarget = () => target;
/** 화면이 떠 있는 동안만: 돌려받은 함수로 내려놓는다. */
export function takeDrops(t: DropTarget): () => void {
  target = t;
  return () => {
    if (target === t) target = null;
  };
}
