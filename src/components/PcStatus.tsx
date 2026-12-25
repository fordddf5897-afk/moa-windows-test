// 0.8.0 (A단계 4단계): 방주 탭 맨 위의 PC 상태 — 방주 health.status (읽기만).
// 보고 있을 때만 새로 읽는다: 모아 창이 떠 있고 방주 탭일 때. 다른 창을 쓰는 중이면 뜸하게.
// 프로그램 끄기는 여기 없다 — [작업 관리](TaskView, 0.15.0)에서.

import { Fragment, useEffect, useRef, useState } from "react";
import { errorText, type Api } from "../lib/api";
import type { PcAlert, PcHealth } from "../lib/types";
import { fmtSize } from "./BangjuHistory";

const EVERY = 4_000;
const EVERY_AWAY = 12_000; // 모아가 떠 있지만 다른 창을 쓰는 중

type Level = "" | "warn" | "danger";

/** 경고(key)가 어느 칸 것인지. */
function levelOf(alerts: PcAlert[], ...kinds: string[]): Level {
  const mine = alerts.filter((a) => kinds.some((k) => a.key === k || a.key.startsWith(k)));
  return mine.some((a) => a.level === "danger") ? "danger" : mine.length ? "warn" : "";
}

function Meter({ label, value, pct, level, title }: { label: string; value: string; pct?: number; level: Level; title?: string }) {
  return (
    <div className={"pc-meter" + (level ? " " + level : "")} title={title}>
      <div className="pc-meter-top">
        <span>
          {level && <span aria-label={level === "danger" ? "위험" : "주의"}>{level === "danger" ? "⛔ " : "⚠ "}</span>}
          {label}
        </span>
        <b>{value}</b>
      </div>
      {pct !== undefined && (
        <div className="pc-track" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)}>
          <div className="pc-fill" style={{ width: `${Math.max(0, Math.min(100, pct))}%` }} />
        </div>
      )}
    </div>
  );
}

export function PcStatus({ api, shown, onOpen }: { api: Api; shown: boolean; onOpen: (tab: "usage" | "tasks") => void }) {
  const [h, setH] = useState<PcHealth | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fails = useRef(0);

  useEffect(() => {
    if (!shown) return;
    let alive = true;
    let t = 0;
    const tick = async () => {
      try {
        if (!(await api.bangjuStatus()).connected) return; // 주문은 꺼진 방주를 켠다 → 저절로 켜지 않게 먼저 본다
        const v = await api.bangjuCall<PcHealth>("health.status", { top: 5 });
        if (!alive) return;
        fails.current = 0;
        setH(v);
        setError(null);
      } catch (e) {
        if (!alive) return;
        setError(errorText(e));
        if (++fails.current >= 3) return; // 방주가 답하지 않으면 그만 묻는다
      }
      if (alive) t = window.setTimeout(tick, document.hasFocus() ? EVERY : EVERY_AWAY);
    };
    fails.current = 0;
    void tick();
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [api, shown]);

  if (!h) return <div className="pc-status muted">{error ?? "PC 상태를 재는 중…"}</div>;
  const m = h.memory;
  const used = h.disk.total - h.disk.free;
  const top = h.top ?? [];
  const most = Math.max(1, ...top.map((p) => p.mem));
  return (
    <div className="pc-status">
      <div className="pc-meters">
        <Meter
          label="메모리"
          value={`${m.used_pct.toFixed(0)}%`}
          pct={m.used_pct}
          level={levelOf(h.alerts, "ram", "commit")}
          title={`쓰는 중 ${fmtSize(m.used)} / 전체 ${fmtSize(m.total)}\n남음 ${fmtSize(m.available)}\n가상 메모리까지 잡아 둔 양 ${m.commit_pct.toFixed(0)}%`}
        />
        {h.psutil !== false && <Meter label="CPU" value={`${h.cpu_pct.toFixed(0)}%`} pct={h.cpu_pct} level={h.alerts.some((a) => a.key === "cpu") ? "warn" : ""} />}
        <Meter
          label={`${h.disk.drive.replace(/[\\/]+$/, "") || "드라이브"} 남은 용량`}
          value={fmtSize(h.disk.free)}
          pct={h.disk.total ? (used / h.disk.total) * 100 : undefined}
          level={levelOf(h.alerts, "disk")}
          title={`쓰는 중 ${fmtSize(used)} / 전체 ${fmtSize(h.disk.total)}`}
        />
        {h.gpus.map((g, i) => {
          const no = h.gpus.length > 1 ? ` ${i + 1}` : "";
          const mem = g.mem_total ? (g.mem_used / g.mem_total) * 100 : 0;
          return (
            <Fragment key={i}>
              <Meter
                label={`그래픽카드${no}`}
                value={[g.load == null ? "" : `${g.load}%`, g.temp == null ? "" : `${g.temp}°C`].filter(Boolean).join(" · ") || "-"}
                pct={g.load ?? undefined}
                level={levelOf(h.alerts, `gputemp${i}`)}
                title={g.name}
              />
              {g.mem_total > 0 && (
                <Meter
                  label={`그래픽 메모리${no}`}
                  value={`${mem.toFixed(0)}%`}
                  pct={mem}
                  level={levelOf(h.alerts, `vram${i}`)}
                  title={`${g.name}\n쓰는 중 ${fmtSize(g.mem_used)} / 전체 ${fmtSize(g.mem_total)}`}
                />
              )}
            </Fragment>
          );
        })}
        {h.cpu_temp && <Meter label="CPU 온도" value={`${h.cpu_temp.temp.toFixed(0)}°C`} level={levelOf(h.alerts, "cputemp")} title={h.cpu_temp.name + (h.cpu_temp.source ? `\n${h.cpu_temp.source}에서 읽어요` : "")} />}
      </div>
      {h.alerts.length > 0 && (
        <ul className="pc-alerts">
          {h.alerts.map((a) => (
            <li key={a.key} className={a.level}>
              <div>
                <b>
                  {a.level === "danger" ? "⛔" : "⚠"} {a.title}
                </b>
                <span className="muted">{a.text}</span>
              </div>
              <button className="btn small" onClick={() => onOpen(a.action === "usage" ? "usage" : "tasks")}>
                {a.action === "usage" ? "용량 보기" : "작업 관리"}
              </button>
            </li>
          ))}
        </ul>
      )}
      {top.length > 0 && (
        <div className="pc-top">
          <div className="pc-top-head">
            <span>메모리를 많이 쓰는 프로그램</span>
            <button className="link-btn inline" onClick={() => onOpen("tasks")} title="작업 관리에서 더 보고, 끝낼 수 있어요">
              작업 관리 열기
            </button>
          </div>
          <ol>
            {top.map((p) => (
              <li key={p.name + p.exe} title={`${p.exe}${p.count > 1 ? ` · ${p.count}개` : ""}`}>
                <span className="pc-name">
                  {p.name}
                  {p.hung && <em> 응답 없음</em>}
                </span>
                <span className="pc-track">
                  <span className="pc-fill" style={{ width: `${(p.mem / most) * 100}%` }} />
                </span>
                <span className="pc-num">{fmtSize(p.mem)}</span>
                <span className="pc-num cpu">CPU {p.cpu.toFixed(0)}%</span>
              </li>
            ))}
          </ol>
        </div>
      )}
      {h.psutil === false && <p className="muted">CPU와 프로그램 목록은 방주의 작업 관리 구성 요소(psutil)가 있어야 보여요. 방주 폴더의 run.bat 을 한 번 켜면 설치해요.</p>}
      {error && <p className="muted">마지막으로 읽은 값이에요: {error}</p>}
    </div>
  );
}
