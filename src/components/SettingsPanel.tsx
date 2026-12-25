import { useEffect, useState, type ReactNode } from "react";
import { BackdropSeg, ThemeSeg, TransparencySlider, transparencyText } from "./LookControls";
import type { Api } from "../lib/api";
import { errorText } from "../lib/api";
import type { AppInfo, AppView, LocaleTools, PlaySummary, Settings } from "../lib/types";
import { deleteRow } from "../lib/deleteKey";
import { canHide, stepTab, tabName } from "../lib/tabs";
import { ConfirmDialog, type ConfirmState } from "./ConfirmDialog";
import { CloseIcon, DownIcon, EditIcon, FolderIcon, PlusIcon, TrashIcon, UpIcon } from "./Icons";

interface Props {
  api: Api;
  settings: Settings;
  categories: string[];
  hiddenApps: AppView[];
  onChange: (s: Settings) => void;
  onClose: () => void;
  onToast: (msg: string) => void;
  onAddFolder: (path: string, isGame: boolean) => void;
  onRenameCategory: (name: string) => void;
  /** 0.25.0: 모든 탭 (정한 순서대로, 숨긴 것도) */
  tabs: string[];
  hiddenTabs: string[];
  onTabs: (order: string[], hidden: string[]) => void;
  /** 0.26.0: 완전히 종료 (하던 일이 있으면 물어본다) */
  onQuit: () => void;
}

const ACCENTS = ["#7c6cff", "#4c8dff", "#10b981", "#f59e0b", "#ef4444", "#ec4899", "#06b6d4", "#a3a3a3"];

/** 3시간 20분 */
function playText(secs: number): string {
  const m = Math.round(secs / 60);
  return m < 60 ? `${m}분` : `${Math.floor(m / 60).toLocaleString()}시간${m % 60 ? ` ${m % 60}분` : ""}`;
}

/** "KeyK" -> "K", "Digit1" -> "1", "Space" -> "Space" (format the Rust side understands) */
function keyName(code: string): string | null {
  if (/^Key[A-Z]$/.test(code)) return code.slice(3);
  if (/^Digit\d$/.test(code)) return code.slice(5);
  if (/^F\d{1,2}$/.test(code)) return code;
  const ok = ["Space", "Backquote", "Minus", "Equal", "BracketLeft", "BracketRight", "Backslash", "Semicolon", "Quote", "Comma", "Period", "Slash", "Enter", "Tab", "Insert", "Home", "End", "PageUp", "PageDown"];
  return ok.includes(code) ? code : null;
}

function HotkeyInput({ value, onCommit }: { value: string; onCommit: (v: string) => void }) {
  const [recording, setRecording] = useState(false);
  const [preview, setPreview] = useState("");
  return (
    <button
      className={"hotkey-input" + (recording ? " recording" : "")}
      onClick={() => {
        setRecording(true);
        setPreview("");
      }}
      onBlur={() => setRecording(false)}
      onKeyDown={(e) => {
        if (!recording) return;
        e.preventDefault();
        e.stopPropagation();
        if (e.key === "Escape") {
          setRecording(false);
          return;
        }
        const mods = [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Super"].filter(Boolean) as string[];
        const k = keyName(e.code);
        setPreview(mods.join("+"));
        if (!k) return;
        if (!mods.length && !/^F\d/.test(k)) {
          setPreview("Ctrl, Alt, Shift 중 하나와 함께 눌러 주세요");
          return;
        }
        setRecording(false);
        onCommit([...mods, k].join("+"));
      }}
    >
      {recording ? preview || "원하는 키 조합을 누르세요…" : value}
    </button>
  );
}

export function Toggle({ checked, disabled, label, onChange }: { checked: boolean; disabled?: boolean; label?: string; onChange: (v: boolean) => void }) {
  return (
    <button role="switch" aria-checked={checked} aria-label={label} disabled={disabled} className={"toggle" + (checked ? " on" : "")} onClick={() => onChange(!checked)}>
      <span />
    </button>
  );
}

function Row({ title, desc, children }: { title: string; desc?: string; children: ReactNode }) {
  return (
    <div className="set-row">
      <div className="set-text">
        <div className="set-title">{title}</div>
        {desc && <div className="set-desc">{desc}</div>}
      </div>
      <div className="set-control">{children}</div>
    </div>
  );
}

export function SettingsPanel({ api, settings, categories, hiddenApps, onChange, onClose, onToast, onAddFolder, onRenameCategory, tabs, hiddenTabs, onTabs, onQuit }: Props) {
  const [info, setInfo] = useState<AppInfo | null>(null);
  useEffect(() => {
    api.appInfo().then(setInfo).catch(() => {});
  }, [api]);

  const save = async (patch: Partial<Settings>) => {
    try {
      const next = await api.saveSettings({ ...settings, ...patch });
      onChange(next);
    } catch (e) {
      onToast(errorText(e));
    }
  };

  // 0.11.0: 플레이 시간을 얼마나 적어 두었는지
  const [play, setPlay] = useState<PlaySummary | null>(null);
  useEffect(() => {
    api.playSummary().then(setPlay).catch(() => {});
  }, [api]);

  // 0.7.0: 일본어 환경 도구가 어디 있는지
  const [tools, setTools] = useState<LocaleTools | null>(null);
  useEffect(() => {
    api.localeTools().then(setTools).catch(() => {});
  }, [api, settings.localeDir, settings.bangjuDir]);
  const pickLocale = async () => {
    const path = await api.pickFolder();
    if (path) await save({ localeDir: path });
  };

  const pickWallpaper = async () => {
    const path = await api.pickFolder("바탕화면 변경기 폴더 고르기");
    if (path) await save({ wallpaperDir: path });
  };

  const addFolder = async () => {
    const path = await api.pickFolder();
    if (!path) return;
    if (!settings.watchFolders.some((f) => f.path.toLowerCase() === path.toLowerCase())) {
      await save({ watchFolders: [...settings.watchFolders, { path, isGame: true, depth: 3 }] });
    }
    onAddFolder(path, true);
  };

  // Delete 키 공통 규칙: 휴지통 버튼과 같은 일을, 확인 창을 거쳐서 한다.
  const [ask, setAsk] = useState<ConfirmState | null>(null);
  const removeFolder = (path: string) => save({ watchFolders: settings.watchFolders.filter((x) => x.path !== path) });
  const askFolder = (path: string) =>
    setAsk({ title: "폴더 빼기", lines: [`'${path}'을(를) 이 목록에서 뺄까요?`, "폴더와 안의 파일은 그대로예요. 이미 추가한 프로그램도 남아요."], confirmText: "빼기", onConfirm: () => void removeFolder(path) });
  const askCategory = (c: string) =>
    setAsk({ title: "카테고리 지우기", lines: [`'${c}' 카테고리를 지울까요?`, "안에 있던 앱은 그대로예요."], confirmText: "지우기", onConfirm: () => void api.deleteCategory(c) });

  return (
    <div className="settings-backdrop" onMouseDown={onClose}>
      <aside
        className="settings"
        onMouseDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            onClose();
          }
        }}
      >
        <header className="settings-head">
          <h2>설정</h2>
          <button className="icon-btn" onClick={onClose} title="닫기 (Esc)">
            <CloseIcon />
          </button>
        </header>

        <div className="settings-body">
          <section>
            <h4>일반</h4>
            <Row title="열기 단축키" desc="어디서든 이 키로 모아를 열고 숨겨요.">
              <HotkeyInput value={settings.hotkey} onCommit={(hotkey) => save({ hotkey })} />
            </Row>
            {info?.hotkeyError && <p className="error-text">{info.hotkeyError}</p>}
            <Row title="윈도우 시작할 때 자동 실행" desc="로그인하면 알림 아이콘에 조용히 켜져 있어요.">
              <Toggle checked={settings.autostart} onChange={(autostart) => save({ autostart })} />
            </Row>
            <Row title="다른 곳을 클릭하면 숨기기" desc="켜면 팝업처럼 바로 숨고, 끄면 보통 창처럼 남아 있어요.">
              <Toggle checked={settings.hideOnBlur} onChange={(hideOnBlur) => save({ hideOnBlur })} />
            </Row>
            <Row title="닫기 버튼(✕)을 누르면" desc={settings.closeQuits ? "완전히 꺼져요. 하던 일이 있으면 먼저 물어봐요. 다시 쓰려면 모아를 새로 켜야 해요." : `알림 아이콘에 남아 있어서 ${settings.hotkey}로 바로 열려요. 완전히 종료하려면 Ctrl+Q를 눌러요.`}>
              <div className="seg" role="radiogroup" aria-label="닫기 버튼을 누르면">
                {([[false, "숨기기"], [true, "완전히 종료"]] as const).map(([on, label]) => (
                  <button key={label} role="radio" aria-checked={settings.closeQuits === on} className={settings.closeQuits === on ? "on" : ""} onClick={() => save({ closeQuits: on })}>
                    {label}
                  </button>
                ))}
              </div>
            </Row>
            <Row title="프로그램을 실행하면 숨기기">
              <Toggle checked={settings.hideAfterLaunch} onChange={(hideAfterLaunch) => save({ hideAfterLaunch })} />
            </Row>
          </section>

          <section>
            <h4>모양</h4>
            <Row title="테마">
              <ThemeSeg settings={settings} save={save} />
            </Row>
            <Row title="강조 색">
              <div className="swatches">
                {ACCENTS.map((c) => (
                  <button key={c} className={"swatch" + (settings.accent === c ? " on" : "")} style={{ background: c }} onClick={() => save({ accent: c })} />
                ))}
                <input type="color" value={settings.accent} onChange={(e) => save({ accent: e.target.value })} title="직접 고르기" />
              </div>
            </Row>
            <Row title="아이콘 크기" desc={`${settings.iconSize}px`}>
              <input type="range" min={40} max={88} step={4} value={settings.iconSize} onChange={(e) => onChange({ ...settings, iconSize: Number(e.target.value) })} onPointerUp={(e) => save({ iconSize: Number((e.target as HTMLInputElement).value) })} onKeyUp={(e) => save({ iconSize: Number((e.target as HTMLInputElement).value) })} />
            </Row>
            <Row title="배경 투명도" desc={transparencyText(settings.transparency)}>
              <TransparencySlider settings={settings} onPreview={onChange} save={save} />
            </Row>
            <Row title="흐림 효과" desc="뒤가 뿌옇게 비쳐요. 미카는 윈도우 11에서만 돼요.">
              <BackdropSeg settings={settings} save={save} />
            </Row>
            <Row title="새로 설치된 앱에 점 표시">
              <Toggle checked={settings.showNewBadge} onChange={(showNewBadge) => save({ showNewBadge })} />
            </Row>
          </section>

          <section>
            <h4>프로그램 찾기</h4>
            <Row title="스토어 앱 포함" desc="계산기, 설정처럼 Microsoft Store로 설치된 앱">
              <Toggle checked={settings.scanStoreApps} onChange={(scanStoreApps) => save({ scanStoreApps })} />
            </Row>
            <Row title="바탕화면 바로가기 포함">
              <Toggle checked={settings.scanDesktop} onChange={(scanDesktop) => save({ scanDesktop })} />
            </Row>
            <div className="set-block">
              <div className="set-title">게임·포터블 프로그램 폴더</div>
              <div className="set-desc">설치 없이 쓰는 프로그램이나 게임이 모여 있는 폴더를 등록해 두면, 그 안에서 실행 파일을 골라 추가할 수 있어요.</div>
              <div className="folder-list">
                {settings.watchFolders.map((f) => (
                  <div key={f.path} className="folder-row" {...deleteRow(() => askFolder(f.path))}>
                    <FolderIcon />
                    <span className="folder-path" title={f.path}>{f.path}</span>
                    <button className="btn small" onClick={() => onAddFolder(f.path, f.isGame)}>다시 찾기</button>
                    <button
                      className="icon-btn"
                      title="목록에서 빼기 (이미 추가한 프로그램은 그대로 남아요) · Delete 키"
                      onClick={() => removeFolder(f.path)}
                    >
                      <TrashIcon width={16} height={16} />
                    </button>
                  </div>
                ))}
              </div>
              <button className="btn" onClick={addFolder}>
                <PlusIcon width={16} height={16} /> 폴더 추가
              </button>
            </div>
            <div className="btn-row">
              <button className="btn" onClick={() => api.rescan().then(() => onToast("프로그램을 다시 찾고 있어요"))}>지금 다시 찾기</button>
              <button className="btn" onClick={() => api.refreshIcons().then(() => onToast("아이콘을 새로 만들고 있어요"))}>아이콘 새로 고침</button>
            </div>
          </section>

          <section>
            <h4>탭</h4>
            <p className="muted">탭 줄에서 드래그해도 순서가 바뀌어요. Ctrl을 누르고 있으면 번호가 보이고, Ctrl+1~9나 Ctrl+Tab으로 옮겨 가요.</p>
            {tabs.map((t, i) => {
              const c = t.startsWith("cat:") ? t.slice(4) : "";
              const off = hiddenTabs.includes(t);
              return (
                <div key={t} className={"cat-row" + (off ? " off" : "")} {...(c ? deleteRow(() => askCategory(c)) : {})}>
                  <span>{tabName(t)}{c && <span className="cat-kind">카테고리</span>}</span>
                  {c && <button className="icon-btn" onClick={() => onRenameCategory(c)} title="이름 바꾸기"><EditIcon width={16} height={16} /></button>}
                  {c && <button className="icon-btn danger" onClick={() => api.deleteCategory(c)} title="삭제 (앱은 지워지지 않아요) · Delete 키"><TrashIcon width={16} height={16} /></button>}
                  <button className="icon-btn" disabled={i === 0} onClick={() => onTabs(stepTab(tabs, t, -1), hiddenTabs)} title="위로"><UpIcon width={16} height={16} /></button>
                  <button className="icon-btn" disabled={i === tabs.length - 1} onClick={() => onTabs(stepTab(tabs, t, 1), hiddenTabs)} title="아래로"><DownIcon width={16} height={16} /></button>
                  <div className="cat-show" title={canHide(t) ? "탭 줄에 보이기" : "홈은 늘 보여요"}>
                    <Toggle label={`${tabName(t)} 탭 보이기`} checked={!off} disabled={!canHide(t)} onChange={(on) => onTabs(tabs, on ? hiddenTabs.filter((x) => x !== t) : [...hiddenTabs, t])} />
                  </div>
                </div>
              );
            })}
            {categories.length === 0 && <p className="muted">탭 줄의 + 버튼으로 카테고리 탭을 만들 수 있어요.</p>}
          </section>

          <section>
            <h4>플레이 시간</h4>
            <Row title="플레이 시간 적기" desc="모아에서 켠 게임만, 켜져 있는 동안 세서 이 PC에만 적어요. 1분도 안 한 것과 PC가 잠든 시간은 빼요">
              <Toggle checked={settings.playLog} onChange={(playLog) => save({ playLog })} />
            </Row>
            {play && (
              <p className="muted">
                {play.count ? `지금까지 ${play.count.toLocaleString()}번 · 모두 ${playText(play.secs)} 적었어요.` : "아직 적은 것이 없어요."}
                {settings.playLog && play.playing.length > 0 && ` 지금 세는 중: ${play.playing.join(", ")}.`} 게임 탭 위의 [플레이 기록]에서 볼 수 있어요.
              </p>
            )}
          </section>

          <section>
            <h4>바탕화면</h4>
            <Row title="홈에 바탕화면 위젯" desc="지금 바탕화면과 남은 시간을 보고, 넘기거나 멈출 수 있어요.">
              <Toggle checked={settings.wallpaperHome} onChange={(wallpaperHome) => save({ wallpaperHome })} />
            </Row>
            <Row title="게임하는 동안 바탕화면 쉬기" desc="모아에서 켠 게임이 켜져 있는 동안 모든 모니터를 멈추고, 끝나면 다시 움직여요. 직접 멈춘 것은 그대로 둬요.">
              <Toggle checked={settings.wallpaperRest} onChange={(wallpaperRest) => save({ wallpaperRest })} />
            </Row>
            <Row title="바탕화면 변경기 폴더" desc={settings.wallpaperDir}>
              <button className="btn small" onClick={() => void pickWallpaper()}>바꾸기…</button>
            </Row>
          </section>

          <section>
            <h4>일본어 환경 (옛 일본 게임)</h4>
            <p className="muted">
              게임을 오른쪽 클릭 → <b>늘 일본어 환경으로 켜기</b>를 고르면 아래 도구로 켜요. 32비트 게임인지 64비트 게임인지는 모아가 보고 골라요.
            </p>
            {(
              [
                ["32비트 게임", "로캘 에뮬레이터", tools?.emulator],
                ["64비트 게임", "로캘 리뮬레이터", tools?.remulator],
              ] as [string, string, string | null | undefined][]
            ).map(([what, name, path]) => (
              <Row key={what} title={what} desc={path ?? `${name}를 못 찾았어요`}>
                <span className={path ? "tool-ok" : "muted"}>{path ? `✓ ${name}` : "없음"}</span>
              </Row>
            ))}
            <div className="btn-row">
              <button className="btn" onClick={() => void pickLocale()}>폴더 고르기…</button>
              {settings.localeDir && (
                <button className="btn" onClick={() => void save({ localeDir: "" })} title={settings.localeDir}>
                  자동으로 찾기로
                </button>
              )}
            </div>
          </section>

          <section>
            <h4>숨긴 앱 {hiddenApps.length > 0 && <span className="count">{hiddenApps.length}</span>}</h4>
            {hiddenApps.length === 0 && <p className="muted">숨긴 앱이 없어요.</p>}
            {hiddenApps.map((a) => (
              <div key={a.id} className="cat-row">
                <span>{a.name}</span>
                <button className="btn small" onClick={() => api.setHidden(a.id, false)}>다시 보이기</button>
              </div>
            ))}
          </section>

          <section>
            <h4>정보</h4>
            <p className="muted">Moa Launcher {info?.version}</p>
            <div className="btn-row">
              <button className="btn" onClick={() => api.openDataDir()}>설정 파일 폴더 열기</button>
              <button className="btn danger" onClick={onQuit} title="Ctrl+Q">모아 완전히 종료</button>
            </div>
          </section>
        </div>
      </aside>
      {/* 이 창 안을 눌러도 설정이 닫히지 않게 */}
      {ask && (
        <div onMouseDown={(e) => e.stopPropagation()}>
          <ConfirmDialog {...ask} onClose={() => setAsk(null)} />
        </div>
      )}
    </div>
  );
}
