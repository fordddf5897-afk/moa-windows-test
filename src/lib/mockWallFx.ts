// 미리보기(npm run dev)용: 바탕화면 변경기 6.12.0 이 주는 전환 효과 목록과 움직이는 장면. 이름은 그 프로그램의 Effects.cs 와 같다.
import type { WallEffects, WallFrames, WallNamed, WallSetMonitor } from "./types";

const named = (rows: string[]): WallNamed[] => rows.map((r) => r.split("|")).map(([id, name, note]) => ({ id, name, ...(note ? { note } : {}) }));
const AUTO = "Auto|자동|효과마다 어울리는 방향";
const ANY = "Random|무작위|바뀔 때마다 효과에 맞게 아무거나";
const DIRS: Record<string, string[]> = {
  Move: ["Left|← 왼쪽으로", "Right|→ 오른쪽으로", "Up|↑ 위로", "Down|↓ 아래로", "UpLeft|↖ 왼쪽 위로", "UpRight|↗ 오른쪽 위로", "DownLeft|↙ 왼쪽 아래로", "DownRight|↘ 오른쪽 아래로"],
  Spin: ["CW|↻ 시계 방향", "CCW|↺ 반시계 방향"],
  Open: ["Open|펼치기|모양이 커지며 새 사진", "Close|오므리기|이전 사진이 모양으로 작아지며"],
  Curtain: ["Side|좌우에서|양옆에서 닫혔다 열림", "Top|위에서|위에서 내려왔다 올라감"],
  Origin: ["Center|가운데에서", "Corner|모서리에서", "Bottom|아래쪽에서", "Spot|아무 곳에서"],
  Wind: ["Calm|바람 없이|곧게 떨어짐", "Left|← 바람|왼쪽으로 날림", "Right|→ 바람|오른쪽으로 날림"],
  Picture: ["구름", "물방울", "블라인드", "소용돌이", "체크무늬", "하트"].map((n) => `Mask:전환 그림\\${n}.png|${n}|그림`),
};
const OF: [string, string][] = [
  ["Move", "Slide|밀어내기,Cover|덮기,Reveal|걷어내기,Wipe|닦아내기,Scanner|스캐너,Wave|파도,Dust|가루로 흩어지기"],
  ["Spin", "Spiral|게임 화면 전환,Vortex|소용돌이,Shutter|카메라 셔터"],
  ["Open", "Zoom|확대 페이드,Heart|하트,Star|별,Coin|동전,Ripple|물결"],
  ["Curtain", "Curtain|커튼"],
  ["Origin", "Ink|잉크 번짐,Burn|불타는 종이,Shatter|유리 깨짐"],
  ["Wind", "Snow|눈 내리기,Petals|꽃잎·하트 날리기,Confetti|색종이,Bill|지폐,Stars|별똥별"],
  ["Picture", "Luma|흑백 그림"],
  ["None", "Fade|페이드,Black|검게 넘기기,Gacha|가챠,Tv|레트로 TV,Glitch|글리치,Mosaic|모자이크,Fireworks|폭죽"],
];
export const mockEffects = (): WallEffects => ({
  list: [
    { id: "None", name: "없음", group: "", dirs: [] },
    { id: "Random", name: "무작위", group: "", dirs: named([AUTO, ...["Left|← 왼쪽으로", "Right|→ 오른쪽으로", "Up|↑ 위로", "Down|↓ 아래로"].map((x) => x + "|8방향 효과에만"), ANY]) },
    ...OF.flatMap(([group, all]) => named(all.split(",")).map((e) => ({ ...e, group, dirs: DIRS[group] ? named([AUTO, ...DIRS[group], ANY]) : [] }))),
  ],
  groups: named(["Move|8방향|움직이는 방향: ←→↑↓와 대각선 ↖↗↙↘", "Spin|회전|도는 방향: 시계 방향 / 반시계 방향", "Open|펼침·모음|가운데서 펼치기 / 가운데로 모으기", "Curtain|여닫기|좌우에서 / 위에서", "Origin|시작점|시작하는 자리: 가운데 / 모서리 / 아래쪽 / 아무 곳", "Wind|바람|옆으로 부는 바람 (별똥별은 떨어지는 방향)", "Picture|그림|흑백 그림 모양대로 검은 곳부터 (설정 폴더 '전환 그림'·꾸미기 팩에 넣으면 늘어남)", "None|방향 없음|방향이 따로 없는 효과"]),
  flows: named(["Off|모니터마다 따로", "Right|이어서 흐르기 → (왼쪽부터)", "Left|이어서 흐르기 ← (오른쪽부터)"]),
  tiles: named(["Whole|화면 전체 하나", "Together|칸마다 동시에", "Cascade|칸마다 차례로", "Random|무작위 (셋 중)"]),
});

/** 밀어내기 흉내 (진짜 장면은 바탕화면 변경기가 그린다). 효과 없이 두 그림을 옆으로 민다 */
export async function mockFrames(m: WallSetMonitor, shot: (seed: number) => string | undefined, seed: number, name: string): Promise<WallFrames> {
  const load = async (n: number) => {
    const i = new Image();
    i.src = "data:image/jpeg;base64," + shot(n);
    await i.decode();
    return i;
  };
  if (!shot(seed)) return { message: "이 폴더에 사진·GIF·영상이 없어요." };
  const [a, b] = [await load(seed), await load(seed + 1)];
  const c = document.createElement("canvas");
  [c.width, c.height] = [a.width, a.height];
  const g = c.getContext("2d")!;
  const n = Math.max(8, Math.min(48, Math.floor((m.fxMs! * 24) / 1000)));
  const frames = Array.from({ length: n }, (_, i) => {
    const x = (0.5 - 0.5 * Math.cos((Math.PI * i) / (n - 1))) * c.width;
    g.drawImage(a, x, 0);
    g.drawImage(b, x - c.width, 0);
    return c.toDataURL("image/jpeg", 0.8).split(",")[1];
  });
  return { frames, ms: m.fxMs, name, seed: seed + 1, index: 0 };
}
