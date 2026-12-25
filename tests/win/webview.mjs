// 진짜 exe 를 켜고 WebView2 의 디버그 통로로 화면을 눌러 보고 읽는 도구 (media.mjs · video.mjs 가 같이 쓴다).
// 통로를 여는 정책은 media.ps1 이 켠다. GitHub 윈도우 시험기에서만 쓴다.
import { execFileSync, spawn } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const PORT = 9333;
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const kill = () => {
  try {
    execFileSync("taskkill", ["/F", "/IM", "moa-launcher.exe"], { stdio: "ignore" });
  } catch {}
};
export const settingsFile = join(process.env.APPDATA ?? "", "com.moa.launcher", "settings.json");

/** 설정을 바꿔 놓고 exe 를 켜서 화면에 이어진다. title·report = 결과 글의 제목과 파일 이름, temp = 끝나면 지울 폴더 */
export async function start({ exe, out, title, report, temp, settings }) {
  kill();
  await sleep(1500);
  mkdirSync(join(settingsFile, ".."), { recursive: true });
  const old = existsSync(settingsFile) ? JSON.parse(readFileSync(settingsFile, "utf8")) : { settingsVersion: 1 };
  writeFileSync(settingsFile, JSON.stringify({ ...old, ...settings }));
  for (const f of ["gallery.json", "music.json", "video.json"]) rmSync(join(process.env.LOCALAPPDATA, "com.moa.launcher", f), { force: true });
  rmSync(join(process.env.LOCALAPPDATA, "com.moa.launcher", "thumbs"), { recursive: true, force: true });
  spawn(exe, [], { env: { ...process.env, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: `--remote-debugging-port=${PORT} --remote-allow-origins=*` }, stdio: "ignore", detached: true }).unref();

  let ws;
  let target = "";
  for (let i = 0; i < 60 && !ws; i++) {
    await sleep(500);
    try {
      const list = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json();
      const page = list.find((t) => t.type === "page");
      if (page) {
        target = page.url;
        ws = new WebSocket(page.webSocketDebuggerUrl);
        await new Promise((ok, no) => ((ws.onopen = ok), (ws.onerror = no)));
      }
    } catch {
      ws = undefined;
    }
  }
  const rows = [];
  const check = (ok, what, note = "") => {
    rows.push([!!ok, what, String(note)]);
    console.log(ok ? "✅" : "❌", what, "·", note);
  };
  const finish = () => {
    kill();
    const md = [`## ${title}`, "", `화면 주소: ${target}`, "", "| 확인 | 결과 |", "| --- | --- |", ...rows.map(([ok, w, n]) => `| ${w} | ${ok ? "✅" : "❌"} ${n.replaceAll("|", "/")} |`), ""];
    writeFileSync(join(out, report), md.join("\n"));
    rmSync(temp, { recursive: true, force: true });
    process.exit(rows.length && rows.every((r) => r[0]) ? 0 : 1);
  };
  if (!ws) {
    let how = "";
    try {
      how = execFileSync("powershell", ["-NoProfile", "-Command", "Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'moa-launcher|msedgewebview2' } | ForEach-Object { $_.Name + ' ' + $_.CommandLine }"], { encoding: "utf8" });
    } catch {}
    console.log(how);
    check(false, "화면에 이어지기", "디버그 통로가 열리지 않았어요 · 인자에 포트 " + (how.includes(String(PORT)) ? "있음" : "없음"));
    finish();
  }
  let id = 0;
  const waiting = new Map();
  ws.onmessage = (m) => {
    const r = JSON.parse(m.data);
    if (r.method === "Runtime.exceptionThrown") console.log("화면 오류:", r.params.exceptionDetails?.exception?.description ?? r.params.exceptionDetails?.text);
    if (r.method === "Log.entryAdded" && r.params.entry.level === "error") console.log("화면 기록:", r.params.entry.text, r.params.entry.url ?? "");
    waiting.get(r.id)?.(r);
    waiting.delete(r.id);
  };
  const cdp = (method, params = {}) => new Promise((ok) => (waiting.set(++id, ok), ws.send(JSON.stringify({ id, method, params }))));
  const js = async (code) => {
    const r = await cdp("Runtime.evaluate", { expression: `(async () => { const $ = (s) => document.querySelector(s); const $$ = (s) => [...document.querySelectorAll(s)]; ${code} })()`, awaitPromise: true, returnByValue: true, userGesture: true });
    if (r.result?.exceptionDetails) throw new Error(r.result.exceptionDetails.exception?.description ?? "js");
    return r.result?.result?.value;
  };
  const until = async (code, ms = 15000) => {
    const end = Date.now() + ms;
    for (;;) {
      const v = await js(code);
      if (v || Date.now() > end) return v;
      await sleep(150);
    }
  };
  const shot = async (name) => {
    const r = await cdp("Page.captureScreenshot", { format: "png" });
    if (r.result?.data) writeFileSync(join(out, `${report.replace(/^\w+?-|\.md$/g, "")}-${name}.png`), Buffer.from(r.result.data, "base64"));
  };
  /** 진짜 마우스 (mouse.ps1). 창이 맨 앞에 있어야 한다 */
  const hand = (what) => execFileSync("powershell", ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "tests/win/mouse.ps1", what], { stdio: ["ignore", "inherit", "inherit"], windowsHide: true });
  /** 이것의 화면 좌표 "x y". fx·fy = 그 안에서의 자리 (0~1) */
  const spot = (sel, i = 0, fx = 0.5, fy = 0.5) => js(`const r = $$(${JSON.stringify(sel)}).at(${i}).getBoundingClientRect(); const k = devicePixelRatio; return Math.round((screenX + r.left + r.width * ${fx}) * k) + " " + Math.round((screenY + r.top + r.height * ${fy}) * k)`);
  await cdp("Runtime.enable");
  await cdp("Log.enable");
  return { cdp, js, until, shot, check, finish, hand, spot, invoke: (cmd, args) => js(`try { return { ok: await window.__TAURI_INTERNALS__.invoke("${cmd}", ${JSON.stringify(args)}) } } catch (e) { return { err: String(e) } }`) };
}
