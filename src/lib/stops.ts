// 0.18.1 뒤로·앞으로 (사용자 요청: 갤러리·영상·음악에서도 마우스 옆 버튼). 들렀던 곳을 차례로 기억한다.
import { useEffect, useRef } from "react";

/** 들렀던 곳. 바로 앞에 있던 곳으로 가면 '뒤로'와 같아서, 그다음에 앞으로를 누르면 돌아온다 (← 버튼이나 Esc 로 나왔을 때도) */
export class Stops<T> {
  private list: T[];
  private at = 0;
  constructor(
    first: T,
    private same: (a: T, b: T) => boolean = Object.is,
  ) {
    this.list = [first];
  }
  go(to: T) {
    if (this.same(this.list[this.at], to)) return;
    if (this.at > 0 && this.same(this.list[this.at - 1], to)) return void this.at--;
    this.list = [...this.list.slice(0, this.at + 1), to].slice(-60);
    this.at = this.list.length - 1;
  }
  /** -1 뒤로, 1 앞으로. 더 갈 곳이 없으면 null */
  move(d: -1 | 1): { to: T } | null {
    if (!(this.at + d in this.list)) return null;
    this.at += d;
    return { to: this.list[this.at] };
  }
}

const taken = new WeakSet<Event>();
/** 마우스 옆 버튼. move 가 false 를 돌려주면 하지 않은 것 (위에 다른 화면이 있을 때 그 화면이 받게).
 *  웹 화면의 원래 '뒤로'(페이지 이동)는 늘 막는다 — App 이 빈 것으로 하나 걸어 둔다. */
export function useSideButtons(move: (d: -1 | 1) => boolean | void) {
  const live = useRef(move);
  live.current = move;
  useEffect(() => {
    // 누를 때 창이나 메뉴가 떠 있었으면 그것만 닫힌다 (바깥을 누른 것이라서)
    let layer = false;
    const down = () => (layer = !!document.querySelector(".modal-backdrop, .menu-backdrop"));
    const up = (e: MouseEvent) => {
      if (e.button !== 3 && e.button !== 4) return;
      e.preventDefault();
      if (layer || taken.has(e)) return;
      if (live.current(e.button === 3 ? -1 : 1) !== false) taken.add(e);
    };
    window.addEventListener("mousedown", down, true);
    window.addEventListener("mouseup", up);
    return () => {
      window.removeEventListener("mousedown", down, true);
      window.removeEventListener("mouseup", up);
    };
  }, []);
}
