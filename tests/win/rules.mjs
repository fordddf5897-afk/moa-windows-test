// 0.22.0 [자동 분류]를 진짜 exe 와 진짜 방주로 확인한다 (GitHub 윈도우 시험).
// 지어낸 '받은 것' 폴더로: 메모장으로 고친 기준 읽기 → 기준 고치기·순서 → 미리 보기(통째로 건너뛰는 폴더) → 옮기기 → 되돌리기 → 매일 자동 분류 등록과 진짜 실행까지.
//   node tests/win/rules.mjs <exe> <결과 폴더> <ffmpeg>   (media.ps1 -Script rules.mjs 가 부른다)
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, utimesSync, writeFileSync } from "node:fs";
import { dirname, join, parse, relative, resolve } from "node:path";
import { sleep, start } from "./webview.mjs";

const [exe, out] = [resolve(process.argv[2]), resolve(process.argv[3])];
mkdirSync(out, { recursive: true });
const root = join(parse(process.cwd()).root, "moa-rules-test"); // 임시 폴더(AppData)가 아니라 보통 폴더에
rmSync(root, { recursive: true, force: true });
const lib = join(root, "받은 것 [모음] 100%");
const to = join(root, "정리한 것");
const day = 86400;
const put = (rel, days = 5, base = lib) => {
  const p = join(base, rel);
  mkdirSync(dirname(p), { recursive: true });
  writeFileSync(p, rel);
  const t = Date.now() / 1000 - days * day;
  utimesSync(p, t, t);
  return p;
};
const deep = "아주 긴 이름의 폴더 ".repeat(6).trim();
put("보고서 #1 & 메모.pdf");
put("보고서.pdf");
put("보고서.pdf", 9, join(to, "문서")); // 이름이 겹친다
put("사진 1.jpg", 40);
put("사진 2.png", 3);
put("옛 설치.msi", 60);
put("새 설치.msi", 2);
put("방금 받은 것.pdf", -1); // 시험이 오래 걸려도 '방금 바뀐 파일'이게
put("받는 중.mp4.crdownload");
put(`묶음\\${deep}\\${deep}\\${deep}\\${deep}\\긴 경로.pdf`); // 260자가 넘는 경로
put("모험 게임\\Game.exe");
put("모험 게임\\www\\img\\얼굴.png");
put("그림판 자료\\견본.png"); // 모양으로는 알 수 없고, 설치 목록에만 있는 프로그램 폴더
const KEY = "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\MoaRulesTest";
for (const [n, v] of [["DisplayName", "모아 시험 그림판"], ["InstallLocation", join(lib, "그림판 자료")], ["UninstallString", `"${join(lib, "그림판 자료", "un.exe")}"`]])
  execFileSync("reg", ["add", KEY, "/v", n, "/t", "REG_SZ", "/d", v, "/f"], { stdio: "ignore", windowsHide: true });
/** 시험 폴더의 모든 파일 (내용까지) */
const snap = (dir = root) =>
  readdirSync(dir, { withFileTypes: true })
    .flatMap((e) => (e.isDirectory() ? snap(join(dir, e.name)) : [`${relative(root, join(dir, e.name))} = ${readFileSync(join(dir, e.name), "utf8").slice(0, 60)}`]))
    .sort();
const TASK = "방주 정리기 규칙 정리";
const task = () => {
  try {
    return execFileSync("schtasks", ["/Query", "/TN", TASK, "/XML"], { encoding: "latin1", windowsHide: true, stdio: ["ignore", "pipe", "ignore"] }).replaceAll("\0", "");
  } catch {
    return "";
  }
};

const { js, until, shot, check, finish, invoke } = await start({
  exe,
  out,
  title: "15. 자동 분류 (진짜 exe + 진짜 방주)",
  report: "9f-rules.md",
  temp: root,
  settings: { galleryFolders: [], videoFolders: [], theme: "light", bangjuDir: resolve("Bangju") },
});
const click = (sel, text = "") => js(`const e = $$(${JSON.stringify(sel)}).find((x) => x.textContent.includes(${JSON.stringify(text)})); e?.click(); return !!e`);
const texts = (sel) => js(`return $$(${JSON.stringify(sel)}).map((c) => c.innerText.replace(/\\s+/g, " ").trim())`);
const fill = (sel, v) => js(`const i = $(${JSON.stringify(sel)}); const P = i.tagName === "SELECT" ? HTMLSelectElement : HTMLInputElement; Object.getOwnPropertyDescriptor(P.prototype, "value").set.call(i, ${JSON.stringify(v)}); i.dispatchEvent(new Event(i.tagName === "SELECT" ? "change" : "input", { bubbles: true }))`);
const rules = () => js(`return $$(".rl-rule").map((r) => r.querySelector("b").textContent)`);
const looked = () => until(`return !!$(".jk-about") && !$(".jk-scan")`, 60000);
let file = "";

try {
  await until(`return $$(".tab").length > 4`);
  await invoke("window_size", { action: "maximize" });
  await sleep(700);
  const first = snap();
  const long = first.find((x) => x.includes("긴 경로.pdf"));
  check(join(root, long.split(" = ")[0]).length > 260, "시험 폴더를 만듦 (260자가 넘는 경로도)", `${first.length}개`);

  // ---------- 처음 기준 → 메모장으로 고친 것 읽기
  const got = await invoke("bangju_call", { cmd: "rules.get", args: {} }); // 방주가 켜지는 시간까지
  file = got.ok?.file ?? "";
  check(got.ok?.rules?.length === 6 && got.ok.sources[0].there && existsSync(file), "처음에는 다운로드 폴더의 기본 기준 6개", got.err ?? got.ok?.sources?.[0]?.path);
  await js(`$$(".tab").find((t) => t.textContent.trim() === "방주").click()`);
  await until(`return $$(".bj-card").length > 5`);
  await click(".bj-card", "자동 분류");
  await until(`return $$(".rl-rule").length === 6`, 20000);
  const q = (s) => `'${s.replaceAll("'", "''")}'`;
  writeFileSync(
    file,
    `sources:\n  - path: ${q(lib)}\n    subfolders: true\nrules:\n  - name: 옛 설치파일\n    ext: msi\n    older_than_days: 30\n    action: quarantine\n  - name: 그림\n    kind: image\n    move_to: ${q(join(to, "그림"))}\n  - name: 문서\n    ext: [pdf]\n    move_to: ${q(join(to, "문서"))}\n`,
    "utf8",
  );
  await js(`window.dispatchEvent(new Event("focus"))`);
  await until(`return $$(".rl-rule").length === 3`, 15000);
  await sleep(300);
  await shot("x1-rules");
  check((await rules()).join() === "옛 설치파일,그림,문서" && (await texts(".rl-folders li"))[0].includes("받은 것"), "메모장으로 고친 기준을 돌아오면 바로 읽음", (await texts(".rl-rule")).join(" / "));

  // ---------- 기준 고치기 · 순서 · 끄고 켜기 → 파일에 저장
  await js(`$$(".rl-rule")[1].dispatchEvent(new MouseEvent("dblclick", { bubbles: true }))`);
  await until(`return $(".rl-edit")`);
  await fill(".rl-path input", "그림");
  await click(".rl-edit button[type=submit]");
  await until(`return $(".rl-edit .fv-warn")`);
  const bad = (await texts(".rl-edit .fv-warn"))[0];
  await fill(".rl-path input", join(process.env.SystemRoot, "그림"));
  await sleep(100);
  await click(".rl-edit button[type=submit]");
  await until(`return $(".rl-edit .fv-warn")`);
  const win = (await texts(".rl-edit .fv-warn"))[0];
  await fill(".rl-path input", join(to, "그림"));
  await sleep(100);
  await fill(".rl-to select", "{year}-{month}");
  await sleep(200);
  await shot("x2-edit");
  await click(".rl-edit button[type=submit]");
  await until(`return !$(".rl-edit") && $$(".rl-does")[1].textContent.includes("{month}")`);
  check(bad?.includes("드라이브부터") && win?.includes("윈도우"), "쓸 수 없는 옮길 폴더는 저장하기 전에 알려 줌", `${bad} / ${win}`);
  await click("button[aria-label='아래로']");
  await until(`return $$(".rl-rule b")[2].textContent === "그림"`);
  await sleep(500);
  const text = readFileSync(file, "utf8");
  check(text.indexOf("name: 문서") < text.indexOf("name: 그림") && text.includes("{year}-{month}"), "고친 기준과 순서가 방주의 파일에 저장됨", (await rules()).join(" → "));

  // ---------- 미리 보기
  await click("button.jk-find");
  await looked();
  await until(`return $$(".rl-row").length > 0`, 20000);
  await click(".jk-about button", "건너뛴 폴더");
  await sleep(300);
  await shot("x3-look");
  const seen = await js(`return $$(".rl-row").map((r) => r.querySelector(".us-name").textContent.trim())`);
  const skip = (await texts(".rl-skips li")).join(" / ");
  check(seen.slice().sort().join() === ["긴 경로.pdf", "보고서 #1 & 메모.pdf", "보고서.pdf", "사진 1.jpg", "사진 2.png", "옛 설치.msi"].sort().join() && snap().join() === first.join(), "미리 보기: 옮길 것만, 아직 아무것도 옮기지 않음", `${seen.join(" · ")} — ${(await texts(".jk-about"))[0]}`);
  check(skip.includes("모험 게임") && skip.includes("모아 시험 그림판"), "게임 폴더와 깔린 프로그램의 폴더는 통째로 건너뜀", skip);
  check((await texts(".rl-dest i")).length === 1, "이름이 겹치는 것을 표시");

  // ---------- 옮기기 → 되돌리기
  await js(`$$(".rl-row").find((r) => r.textContent.includes("사진 2.png")).querySelector("input").click()`);
  await sleep(200);
  await click(".rn-go .btn.primary");
  await until(`return $(".modal")`);
  const ask = (await texts(".modal p")).join(" ");
  await click(".modal .btn.primary");
  await until(`return $(".rn-done") && !$(".jk-scan")`, 30000);
  await sleep(400);
  await shot("x4-done");
  const t = new Date(Date.now() - 40 * day * 1000);
  const month = `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}`;
  const want = [join(to, "문서", "보고서 (1).pdf"), join(to, "문서", "보고서 #1 & 메모.pdf"), join(to, "문서", "긴 경로.pdf"), join(to, "그림", month, "사진 1.jpg"), join(lib, "사진 2.png"), join(lib, "방금 받은 것.pdf"), join(lib, "그림판 자료", "견본.png"), join(lib, "모험 게임", "www", "img", "얼굴.png")];
  check(want.every(existsSync) && !existsSync(join(lib, "옛 설치.msi")) && !existsSync(join(lib, "보고서.pdf")) && readFileSync(join(to, "문서", "보고서.pdf"), "utf8"), "고른 것만 옮김 (덮어쓰지 않고, 긴 경로도, 뺀 것과 건너뛴 폴더는 그대로)", `${ask} → ${(await texts(".rn-done"))[0]} — 빠진 것: ${want.filter((w) => !existsSync(w)).join(", ") || "없음"}`);
  check((await js(`return $$(".rl-row").map((r) => r.querySelector("input").checked)`)).join() === "false", "남은 파일을 다시 보여 주고, 뺀 것은 뺀 채로");
  await click(".rn-done button", "되돌리기");
  await until(`return !$(".rn-done") && !$(".jk-scan") && $$(".rl-row").length === 6`, 30000);
  check(snap().join("\n") === first.join("\n"), "[되돌리기]로 옮기기 전과 똑같이", (await texts(".toast"))[0] ?? "");

  // ---------- 매일 자동 분류: 등록 → 시간 바꾸기 → 등록된 명령을 진짜로 실행 → 해제
  await fill(".rl-time", "07:30");
  await sleep(100);
  await click(".rl-auto .toggle");
  await until(`return $(".modal")`, 20000);
  const auto = (await texts(".modal p")).join(" ");
  await shot("x5-auto");
  await click(".modal .btn:not(.ghost)");
  await until(`return $(".rl-auto .toggle.on")`, 20000);
  const xml = task();
  check(auto.includes("파일 6개") && xml.includes("T07:30:00") && xml.includes("--run-rules"), "매일 자동 분류를 윈도우 작업 스케줄러에 등록", auto);
  await fill(".rl-time", "21:15");
  await until(`return $$(".rn-row button").length === 1`);
  await click(".rn-row button", "바꾸기");
  await until(`return $(".rn-group.on p")?.textContent.includes("21:15")`, 20000);
  check(task().includes("T21:15:00"), "시간 바꾸기");
  const un = (s) => s?.replaceAll("&quot;", '"').replaceAll("&amp;", "&");
  const [cmd, args, wd] = ["Command", "Arguments", "WorkingDirectory"].map((n) => un(xml.match(new RegExp(`<${n}>(.*?)</${n}>`, "s"))?.[1]));
  execFileSync(cmd, [args.match(/"(.+?)"/)[1], "--run-rules"], { cwd: wd, timeout: 120000, windowsHide: true });
  await js(`window.dispatchEvent(new Event("focus"))`);
  await until(`return $(".rl-last")`, 15000);
  const last = (await texts(".rl-last"))[0] ?? "";
  const h = await invoke("bangju_call", { cmd: "history.list", args: { limit: 1 } });
  check(last.includes("6개 옮김") && existsSync(want[0]) && existsSync(join(lib, "그림판 자료", "견본.png")), "등록된 그대로 실행하면 같은 기준으로 분류하고 결과가 보임", `${last} — [기록] ${h.ok?.items?.[0]?.title}`);
  await click(".rl-auto .toggle");
  await until(`return !$(".rl-auto .toggle.on")`, 20000);
  check(!task(), "끄면 작업 스케줄러에서도 없어짐");

  // ---------- 기준 파일이 깨졌을 때
  writeFileSync(file, "sources: [\n", "utf8");
  await js(`window.dispatchEvent(new Event("focus"))`);
  await until(`return $(".rl-broken")`, 15000);
  const broken = (await texts(".rl-broken"))[0] ?? "";
  await click(".rl-broken button", "기본 기준으로");
  await until(`return $(".modal")`);
  await click(".modal .btn.danger");
  await until(`return $$(".rl-rule").length === 6`, 15000);
  check(broken.includes("줄") && readFileSync(file + ".bak", "utf8") === "sources: [\n" && (await rules()).length === 6, "기준 파일이 깨졌으면 알려 주고, 기본 기준으로 되돌릴 때 지금 것을 남김", broken);
} catch (e) {
  check(false, "시험을 끝까지 하지 못함", String(e.stack ?? e).slice(0, 600));
  await shot("error-rules").catch(() => {});
}
for (const a of [["schtasks", ["/Delete", "/TN", TASK, "/F"]], ["reg", ["delete", KEY, "/f"]]])
  try {
    execFileSync(a[0], a[1], { stdio: "ignore", windowsHide: true });
  } catch {}
if (file) rmSync(file, { force: true });
await sleep(300);
finish();
