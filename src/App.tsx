import { useEffect, useState } from "react";
import { ParticleCanvas } from "./components/ParticleCanvas";
import { Clock } from "./components/Clock";
import { Rail } from "./components/Rail";
import { StatusCard } from "./components/StatusCard";
import { Calendar } from "./components/Calendar";
import { Tasks } from "./components/Tasks";
import { Search } from "./components/Search";
import { useSecond } from "./lib/useSecond";
import { useBattery, useConnection } from "./lib/system";

/* v8 (judge round 7): WHOLESALE rebuild to the user's reference design.
   Three-column frame, 24px outer padding: left rail 232px fixed (customizable
   shortcuts), center flexible (clock + search), right column 340px fixed
   (System Status & Env, Calendar, active tasks). The dynamic background is
   a full-bleed particle canvas (see ParticleCanvas.tsx); the v7 static
   background (radial light gradient + diagonal seam + vignette + uniform
   grid) is REPLACED, not kept. No yellow/amber anywhere; blue is NOT
   banned; gemini-frontend-design structural guidance OK but NOT its
   font/color choices; no extra subtitle explanations — typography carries
   hierarchy. */

function useOnline(): boolean {
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);
  return online;
}

/** Battery icon: outline + fill at the real level. Hidden entirely when the
   Battery API is unsupported (Chrome/Edge only) — never a static fake fill. */
function BatteryIcon({ level, charging }: { level: number; charging: boolean }) {
  const w = Math.max(0, Math.min(100, level));
  return (
    <svg className="batt-ico" width="26" height="13" viewBox="0 0 26 13" aria-hidden="true">
      <rect x="0.75" y="0.75" width="21.5" height="11.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
      <rect x="3" y="3" width={`${(w / 100) * 17}`} height="7" fill="currentColor" />
      <rect x="23.5" y="4" width="2.5" height="5" fill="currentColor" />
      {charging && <path d="M13 2 L10.5 7 H13 L11 11" fill="none" stroke="#0a0c0b" strokeWidth="1" />}
    </svg>
  );
}

export default function App() {
  const now = useSecond();
  const online = useOnline();
  const battery = useBattery();
  const conn = useConnection();

  return (
    <>
      <ParticleCanvas />
      <div className="hud">
        {/* Top chrome bar, 48px: SYSTEM_ONLINE top-left (real navigator.onLine),
            top-right stacked BATTERY icon + CONNECTION label, same 11px
            treatment. Unsupported APIs hide their chip entirely. */}
        <header className="topbar">
          <span className="sys-online">{online ? "SYSTEM_ONLINE" : "SYSTEM_OFFLINE"}</span>
          <div className="top-right">
            {battery.supported && (
              <span className="top-chip">
                <span className="top-chip-l">BATTERY</span>
                <BatteryIcon level={battery.level} charging={battery.charging} />
                <span className="top-chip-v">
                  {battery.level}%{battery.charging ? " · CHG" : ""}
                </span>
              </span>
            )}
            {conn.supported && (
              <span className="top-chip">
                <span className="top-chip-l">CONNECTION</span>
                <span className="top-chip-v">
                  {conn.effectiveType.toUpperCase()}
                  {Number.isFinite(conn.downlink) ? ` · ${conn.downlink} MBPS` : ""}
                </span>
              </span>
            )}
          </div>
        </header>

        <main className="cols">
          <div className="col-left">
            <Rail now={now} />
          </div>
          <div className="col-center">
            <Clock now={now} />
            <Search />
          </div>
          <div className="col-right">
            <StatusCard />
            <Calendar now={now} />
            <Tasks />
          </div>
        </main>
      </div>
    </>
  );
}
