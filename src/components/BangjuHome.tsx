// 모아 in 의 '방주' 앱 자리 (A단계).
// 방주 계산대와 이어졌는지 보여 주고, 방주 화면을 방주 창으로 연다.
// 모아 in 으로 옮겨 온 방주 화면은 여기 안에서 열려요: [기록] (BangjuHistory) · [용량 보기] (UsageView, 0.9.0) · [파일 찾기] (FindView, 0.11.0) · [이름 바꾸기] (RenameView, 0.12.0) · [파일 변환] (ConvertView, 0.13.0) · [찌꺼기·깨진 파일] (JunkView, 0.14.0) · [작업 관리] (TaskView, 0.15.0) · [프로그램 지우기] (ProgramsView, 0.16.0) · [중복 찾기] (DupView, 0.19.0) · [사진 고르기] (PhotoPickView, 0.20.0) · [하위 폴더 풀기] (UnwrapView, 0.21.0) · [자동 분류] (RulesView, 0.22.0) · [게임 관리] (GamesView, 0.23.0). 이제 방주 화면은 모두 모아 안에서 열린다.
// 방주는 필요할 때만 켜요: 이 탭을 연다고 방주가 켜지지는 않아요 (켜져 있는지만 봐요).

import { useCallback, useEffect, useState } from "react";
import { errorText, type Api } from "../lib/api";
import type { BangjuStatus, Settings } from "../lib/types";
import { BangjuHistory } from "./BangjuHistory";
import { ConvertView, sendToConvert } from "./ConvertView";
import { DupView, sendToDup } from "./DupView";
import { GamesView, type GameHub } from "./GamesView";
import { PcStatus } from "./PcStatus";
import { PhotoPickView, sendToPick } from "./PhotoPickView";
import { ProgramsView, sendToTraces } from "./ProgramsView";
import { FindView } from "./FindView";
import { JunkView, sendToJunk } from "./JunkView";
import { RenameView, sendToRename } from "./RenameView";
import { RulesView } from "./RulesView";
import { TaskView } from "./TaskView";
import { sendToUnwrap, UnwrapView } from "./UnwrapView";
import { UsageView } from "./UsageView";

/** 방주 왼쪽 메뉴와 같은 순서·이름 (방주 설계 문서 2장). tab = 방주 `--tab` / `show` 이름. */
const SCREENS: { group: string; tab: string; title: string; desc: string }[] = [
  { group: "살펴보기", tab: "usage", title: "용량 보기", desc: "폴더·파일별 용량" },
  { group: "살펴보기", tab: "search", title: "파일 찾기", desc: "PC 전체에서 바로 찾기" },
  { group: "치우기", tab: "dup", title: "중복 찾기", desc: "같은 파일·비슷한 영상과 이미지" },
  { group: "치우기", tab: "junk", title: "찌꺼기·깨진 파일", desc: "빈 폴더·안 맞는 확장자·깨진 파일" },
  { group: "치우기", tab: "unwrap", title: "하위 폴더 풀기", desc: "폴더 안의 것을 한꺼번에 바깥으로" },
  { group: "치우기", tab: "photos", title: "사진 고르기", desc: "비슷한 사진·실패 사진·여행·AI 그림" },
  { group: "치우기", tab: "rules", title: "자동 분류", desc: "다운로드를 분류 기준대로" },
  { group: "바꾸기", tab: "rename", title: "이름 바꾸기", desc: "이름 한꺼번에 바꾸기" },
  { group: "바꾸기", tab: "convert", title: "파일 변환", desc: "사진·영상·소리 형식" },
  { group: "프로그램·게임", tab: "tasks", title: "작업 관리", desc: "실행 중·시작할 때 켜지는 프로그램" },
  { group: "프로그램·게임", tab: "programs", title: "프로그램 지우기", desc: "제거·남은 폴더·남은 레지스트리" },
  { group: "프로그램·게임", tab: "games", title: "게임 관리", desc: "게임 찾기·압축파일·두 벌·세이브 백업" },
  { group: "되돌리기", tab: "history", title: "기록", desc: "되돌리기·휴지통" },
];

const GROUPS = [...new Set(SCREENS.map((s) => s.group))];

interface Props {
  api: Api;
  settings: Settings;
  savePatch: (patch: Partial<Settings>) => Promise<void>;
  onToast: (msg: string) => void;
  /** 0.8.0: 모아 창이 떠 있는지 (PC 상태는 볼 때만 읽는다) */
  shown: boolean;
  /** 0.11.0: 이 화면부터 연다 (검색 칸의 [모두 보기] · Ctrl+F) */
  start?: string | null;
  onStarted?: () => void;
  /** 0.19.0: 다른 탭(갤러리·영상·음악)에서 왔으면 그 탭의 이름과 돌아가기 */
  back?: { title: string; go: () => void } | null;
  onMaximize: () => void;
  /** 0.23.0: 게임 탭과 같이 쓰는 게임 목록과 창들 */
  games: GameHub;
}

export function BangjuHome({ api, settings, savePatch, onToast, shown, start: startAt, onStarted, back, onMaximize, games }: Props) {
  const [st, setSt] = useState<BangjuStatus | null>(null);
  /** what is being done right now: "connect" or a screen tab */
  const [busy, setBusy] = useState<string | null>(null);
  /** a 방주 screen shown inside Moa (기록 · 0.9.0 용량 보기 · 0.11.0 파일 찾기) */
  const [inside, setInside] = useState<string | null>(startAt ?? null);
  /** 0.12.0: 이름 바꾸기·파일 변환 등을 어디서 열었는지 (← 로 그 화면에 돌아간다) */
  const [from, setFrom] = useState<string | null>(null);
  /** 0.19.0: 다른 탭에서 바로 연 화면 (← 로 그 탭에 돌아간다) */
  const [outer, setOuter] = useState<Props["back"]>(startAt ? back : null);
  useEffect(() => {
    if (!startAt) return;
    setInside(startAt);
    setFrom(null);
    setOuter(back ?? null);
    onStarted?.();
  }, [startAt, back, onStarted]);

  // Look (never start): is 방주 already running? Then link to it.
  useEffect(() => {
    let alive = true;
    let unlisten: (() => void) | undefined;
    api.onBangjuStatus((s) => alive && setSt(s)).then((u) => (unlisten = u));
    api.bangjuStatus().then(async (s) => {
      if (!alive) return;
      setSt(s);
      if (!s.connected && s.installed) {
        const s2 = await api.bangjuConnect(false);
        if (alive) setSt(s2);
      }
    });
    return () => {
      alive = false;
      unlisten?.();
    };
  }, [api, settings.bangjuDir]);

  const start = useCallback(async () => {
    setBusy("connect");
    try {
      const s = await api.bangjuConnect(true);
      setSt(s);
      if (!s.connected && s.error) onToast(s.error);
    } finally {
      setBusy(null);
    }
  }, [api, onToast]);

  const open = useCallback(
    async (tab: string) => {
      setBusy(tab);
      try {
        await api.bangjuOpen(tab);
      } catch (e) {
        onToast(errorText(e));
      } finally {
        setBusy(null);
        setSt(await api.bangjuStatus());
      }
    },
    [api, onToast],
  );

  const pickDir = useCallback(async () => {
    const dir = await api.pickFolder();
    if (!dir) return;
    await api.bangjuDisconnect();
    await savePatch({ bangjuDir: dir });
  }, [api, savePatch]);

  const connected = !!st?.connected;

  if (inside === "history") {
    return <BangjuHistory api={api} onBack={() => setInside(null)} onOpenWindow={() => void open("history")} onToast={onToast} />;
  }

  /** 0.19.0: 고른 폴더에서 중복 찾기 */
  const dup = (where: string) => (folder: string) => {
    sendToDup({ folders: [folder] });
    setFrom(where);
    setInside("dup");
  };

  /** 0.20.0: 고른 폴더의 사진 고르기 */
  const pick = (where: string) => (folder: string) => {
    sendToPick({ folder });
    setFrom(where);
    setInside("photos");
  };

  /** 0.21.0: 고른 폴더의 하위 폴더 풀기 */
  const unwrap = (where: string) => (folder: string) => {
    sendToUnwrap(folder);
    setFrom(where);
    setInside("unwrap");
  };

  const send = (to: "rename" | "convert") => (paths: string[]) => {
    (to === "rename" ? sendToRename : sendToConvert)(paths);
    setFrom("search");
    setInside(to);
  };

  if (inside === "usage") {
    const junk = (folder: string) => {
      sendToJunk(folder);
      setFrom("usage");
      setInside("junk");
    };
    return <UsageView api={api} onBack={() => setInside(null)} onOpenWindow={() => void open("usage")} onToast={onToast} onJunk={junk} onDup={dup("usage")} onPick={pick("usage")} onUnwrap={unwrap("usage")} />;
  }

  if (inside === "tasks") {
    return <TaskView api={api} shown={shown} onBack={() => setInside(null)} onOpenWindow={() => void open("tasks")} onToast={onToast} />;
  }

  if (inside === "programs") {
    const back1 = () => {
      setInside(from === "games" ? from : null);
      setFrom(null);
    };
    return <ProgramsView api={api} backTo={from === "games" ? "게임 관리" : "방주"} onBack={back1} onOpenWindow={() => void open("programs")} onHistory={() => setInside("history")} onToast={onToast} />;
  }

  if (inside === "games") {
    return (
      <GamesView
        api={api}
        hub={games}
        backTo={outer?.title ?? "방주"}
        onBack={() => (outer ? outer.go() : setInside(null))}
        onOpenWindow={() => void open("games")}
        onHistory={() => setInside("history")}
        onTraces={(look) => {
          sendToTraces(api, look);
          setFrom("games");
          setInside("programs");
        }}
        onToast={onToast}
      />
    );
  }

  if (inside === "search") {
    return <FindView api={api} onBack={() => setInside(null)} onToast={onToast} onRename={send("rename")} onConvert={send("convert")} onDup={dup("search")} onPick={pick("search")} onUnwrap={unwrap("search")} />;
  }

  if (inside === "dup" || inside === "photos") {
    const props = {
      api,
      backTo: outer?.title ?? (from === "search" ? "파일 찾기" : from === "usage" ? "용량 보기" : "방주"),
      onBack: () => {
        if (outer) return outer.go();
        setInside(from);
        setFrom(null);
      },
      onOpenWindow: () => void open(inside),
      onHistory: () => setInside("history"),
      onToast,
      onMaximize,
    };
    return inside === "dup" ? <DupView {...props} /> : <PhotoPickView {...props} folders={settings.galleryFolders} />;
  }

  if (inside === "rules") {
    return <RulesView api={api} onBack={() => setInside(null)} onOpenWindow={() => void open("rules")} onHistory={() => setInside("history")} onToast={onToast} />;
  }

  if (inside === "unwrap") {
    return (
      <UnwrapView
        api={api}
        backTo={from === "search" ? "파일 찾기" : from === "usage" ? "용량 보기" : "방주"}
        onBack={() => {
          setInside(from);
          setFrom(null);
        }}
        onOpenWindow={(folder) => (folder ? void api.bangjuOpenFolder("unwrap-in", folder).catch((e) => onToast(errorText(e))) : void open("folders"))}
        onHistory={() => setInside("history")}
        onToast={onToast}
      />
    );
  }

  if (inside === "rename" || inside === "convert" || inside === "junk") {
    const View = inside === "rename" ? RenameView : inside === "convert" ? ConvertView : JunkView;
    return (
      <View
        api={api}
        backTo={from === "search" ? "파일 찾기" : from === "usage" ? "용량 보기" : "방주"}
        onBack={() => {
          setInside(from);
          setFrom(null);
        }}
        onOpenWindow={() => void open(inside === "junk" ? "folders" : inside)}
        onHistory={() => setInside("history")}
        onToast={onToast}
      />
    );
  }

  return (
    <div className="bangju">
      {connected && (
        <>
          <div className="section-title">
            PC 상태<span className="section-hint">보는 동안만 새로 읽어요</span>
          </div>
          <PcStatus api={api} shown={shown} onOpen={setInside} />
        </>
      )}
      <div className="section-title">방주</div>
      <div className={"bj-status" + (connected ? " on" : "")}>
        <span className="bj-dot" />
        <div className="bj-status-text">
          {!st ? (
            <span className="muted">방주를 확인하는 중…</span>
          ) : connected ? (
            <>
              <b>방주 {st.version}와 이어져 있어요</b>
              <span className="muted">
                {st.window ? "방주 창이 열려 있어요." : "창 없이 대기 중이에요. 모아가 쓰지 않으면 자동으로 꺼져요."}
                {st.jobs > 0 && ` 하는 일 ${st.jobs}개.`}
              </span>
            </>
          ) : !st.installed ? (
            <>
              <b>방주를 찾을 수 없어요</b>
              <span className="muted">
                방주 폴더({st.dir})에 방주가 없거나, run.bat 을 아직 한 번도 켜지 않았어요. 방주 폴더의 run.bat 을 한 번
                켜면 필요한 것을 설치해요.
              </span>
            </>
          ) : (
            <>
              <b>방주가 꺼져 있어요</b>
              <span className="muted">
                [방주 켜기]를 누르면 PC 상태(메모리·CPU·남은 용량)를 여기서 볼 수 있어요. 아래 화면을 누르면 방주가 창 없이 켜지고 여기서 바로 열려요.
              </span>
            </>
          )}
        </div>
        {st && !connected && st.installed && (
          <button className="btn small" disabled={!!busy} onClick={start}>
            {busy === "connect" ? "켜는 중…" : "방주 켜기"}
          </button>
        )}
      </div>

      <div className="section-title">
        방주 화면<span className="section-hint">누르면 여기서 바로 열려요. 방주 창은 각 화면 오른쪽 위에서 열 수 있어요</span>
      </div>
      {GROUPS.map((g) => (
        <div key={g} className="bj-group">
          <div className="bj-group-title">{g}</div>
          <div className="bj-grid">
            {SCREENS.filter((s) => s.group === g).map((s) => (
              <button
                key={s.tab}
                className="bj-card"
                disabled={!!busy || (!!st && !st.installed)}
                onClick={() => (setFrom(null), setOuter(null), setInside(s.tab))}
                title={`[${s.title}] 화면을 열어요`}
              >
                <b>{s.title}</b>
                <span>{s.desc}</span>
              </button>
            ))}
          </div>
        </div>
      ))}

      <div className="section-title">설정</div>
      <div className="bj-foot">
        <span className="muted">
          방주 폴더: <span className="bj-path">{settings.bangjuDir}</span>
        </span>
        <button className="btn small" onClick={pickDir} disabled={!!busy}>
          바꾸기…
        </button>
      </div>
      {connected && st && (
        <details className="bj-menu">
          <summary>방주가 할 수 있는 일 ({st.menu.length}가지)</summary>
          <ul>
            {st.menu.map((m) => (
              <li key={m.cmd}>
                {m.title} <code>{m.cmd}</code>
                {m.long && <span className="muted"> · 오래 걸리는 일</span>}
                {m.changes !== "none" && <span className="muted"> · 바꾸기 전에 확인</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
