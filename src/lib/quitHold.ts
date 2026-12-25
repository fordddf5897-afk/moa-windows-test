// 0.26.0: 모아가 직접 차례를 매기는 일(여러 개 압축 보관, 여러 개 제거)은 창이 떠 있는 동안 여기에 적어 둔다.
// 방주는 지금 하는 하나만 알고, 나머지는 모아가 꺼지면 시작하지 않기 때문이다.
import { useEffect } from "react";
import type { Api } from "./api";
import { player } from "./player";
import { doings, type Doing, type QuitJob } from "./quit";

const held = new Map<object, Doing>();

export function useHold(d: Doing | null) {
  const { what = "", note = "", cmd } = d ?? {};
  useEffect(() => {
    if (!what) return;
    const me = {};
    held.set(me, { what, note, cmd });
    return () => void held.delete(me);
  }, [what, note, cmd]);
}

/** 지금 하고 있는 일을 모아서 물어볼 줄로. 비어 있으면 바로 종료해도 된다.
 *  edits = 저장하지 않은 바탕화면 설정의 수. 방주에는 모아가 맡긴 일이 돌고 있을 때만 묻는다 (방주를 켜지 않고, 대답이 늦어도 기다리지 않는다) */
export async function whatIsOn(api: Api, edits: number): Promise<Doing[]> {
  const [jobs, play] = await Promise.all([bangjuJobs(api), api.playSummary().catch(() => null)]);
  return doings({ jobs, held: [...held.values()], playing: play?.playing ?? [], song: player.get().playing ? (player.song?.title ?? "재생 중") : "", edits });
}

async function bangjuJobs(api: Api): Promise<QuitJob[] | null> {
  const st = await api.bangjuStatus().catch(() => null);
  if (!st?.connected || !st.jobs) return [];
  const late = new Promise<null>((r) => setTimeout(() => r(null), 1500));
  return Promise.race([api.bangjuCall<{ jobs: QuitJob[] }>("job.list").then((r) => r.jobs).catch(() => null), late]);
}
