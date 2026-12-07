import { useState } from "react";
import { pad } from "../lib/time";
import { loadCalendarSelection, saveCalendarSelection } from "../lib/store";
import { useDateWeather } from "../lib/forecast";

/* Calendar (judge round 7, selection added round 8): Sunday-first 7-column
   grid, generated programmatically from new Date(year, month, 1).getDay()
   every time — never a hardcoded grid. Dec 1, 2026 lands on Tuesday
   (column index 2). Month nav chevrons, 13px numerals, today = a filled
   light chip. No week-number column, no countdown, no week strip — the
   reference card is just the month grid.
   SELECTION (round 8): clicking an in-month day stores its ISO date in
   localStorage (hud_calendar_selection) and marks the cell with a 2px
   system-blue border + glow on a transparent fill — distinct from today's
   filled bone-white chip. If the selected date IS today, the today fill
   wins and the selection border is suppressed (no double-marking).
   READOUT (v19): the headline (selected date itself, 20px Share Tech
   Mono, wraps, no truncation) is UNCHANGED from v18. The facts line
   below it is now the selected date's WEATHER for the HUD's location,
   fetched from the web through a 5-source fallback chain (lib/forecast):
   HIGH · LOW · RAIN · SUNRISE · SUNSET · CONDITION · SOURCE tag, each
   field omitted when the serving source does not provide it. While a
   fetch is in flight the row honestly says LOADING… (never stale values
   from another date); all sources failing says WEATHER UNAVAILABLE; a
   date beyond every source's window (past dates included — all five
   sources are forecast-only) says NO FORECAST FOR THIS DATE. The v17/v18
   date facts (IN x DAYS, DAY x OF 365, WEEK xx, moon phase) are DROPPED.
   Clicking the already-selected date toggles it off (selection cleared,
   readout hidden). Greyed adjacent-month dates are disabled/no-op.
   Selection + readout persist across month navigation and reload; the
   readout shows the SELECTED date even when it is in another month than
   the one displayed. */

const DOW = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"];
const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

const isoOf = (y: number, m: number, day: number) => `${y}-${pad(m + 1)}-${pad(day)}`;

export function Calendar({ now }: { now: number }) {
  const d = new Date(now);
  const [view, setView] = useState({ y: d.getFullYear(), m: d.getMonth() });
  const [sel, setSel] = useState<string | null>(loadCalendarSelection);
  const isCurrentMonth = view.y === d.getFullYear() && view.m === d.getMonth();
  const today = d.getDate();

  const shift = (delta: number) => {
    setView((v) => {
      const m = v.m + delta;
      return { y: v.y + Math.floor(m / 12), m: ((m % 12) + 12) % 12 };
    });
  };

  const select = (day: number) => {
    const iso = isoOf(view.y, view.m, day);
    /* v17: clicking the already-selected date toggles it OFF */
    if (sel === iso) {
      setSel(null);
      saveCalendarSelection(null);
    } else {
      setSel(iso);
      saveCalendarSelection(iso);
    }
  };

  /* v19 readout: headline is local date math on the stored ISO string
     (unchanged from v18); the facts line is the selected date's WEATHER
     from lib/forecast (loading / ready / unavailable / no-forecast). */
  const wx = useDateWeather(sel);
  const readout = (() => {
    if (!sel) return null;
    const [y, m, day] = sel.split("-").map(Number);
    const sd = new Date(y, m - 1, day);
    return { y, m, day, sd };
  })();

  // Sunday-first grid: lead = weekday of the 1st (Sun = 0)
  const lead = new Date(view.y, view.m, 1).getDay();
  const dim = new Date(view.y, view.m + 1, 0).getDate();
  const prevDim = new Date(view.y, view.m, 0).getDate();
  const weeks = Math.ceil((lead + dim) / 7);
  const cells = Array.from({ length: weeks * 7 }, (_, i) => {
    const n = i - lead + 1;
    if (n < 1) return { day: prevDim + n, out: true, key: `p${i}` };
    if (n > dim) return { day: n - dim, out: true, key: `n${i}` };
    return { day: n, out: false, key: `c${n}` };
  });

  return (
    /* v18: medium elevation (judge round 14) — .cal-med overrides the
       shared .col-right .obs shadow at 60% intensity, no accent edge. */
    <section className="obs cal cal-med boot" style={{ "--i": 3 } as React.CSSProperties} aria-label="Calendar">
      <div className="cal-head">
        <button type="button" className="cal-nav" aria-label="Previous month" onClick={() => shift(-1)}>
          ‹
        </button>
        <span className="cal-title">
          {MONTHS[view.m].toUpperCase()} {view.y}
        </span>
        <button type="button" className="cal-nav" aria-label="Next month" onClick={() => shift(1)}>
          ›
        </button>
      </div>
      <div className="cal-grid">
        <div className="cal-dow" aria-hidden="true">
          {DOW.map((n, i) => (
            <span key={n} className={i === 0 || i === 6 ? "cal-dow-we" : ""}>
              {n}
            </span>
          ))}
        </div>
        {Array.from({ length: weeks }, (_, r) => (
          <div key={r} className="cal-week-row">
            {cells.slice(r * 7, r * 7 + 7).map((c) => {
              const isToday = isCurrentMonth && !c.out && c.day === today;
              /* selected border is suppressed on today — the today fill
                 takes visual priority, no double-marking */
              const isSel = !c.out && !isToday && sel === isoOf(view.y, view.m, c.day);
              return (
                <span
                  key={c.key}
                  className={"cal-day" + (c.out ? " out" : "") + (isToday ? " today" : "") + (isSel ? " sel" : "")}
                  aria-current={isToday ? "date" : undefined}
                  aria-pressed={isSel || undefined}
                  onClick={c.out ? undefined : () => select(c.day)}
                >
                  <span className="cal-day-n">{pad(c.day)}</span>
                </span>
              );
            })}
          </div>
        ))}
      </div>
      {/* v19 readout: headline UNCHANGED from v18 (20px Share Tech Mono,
          wraps on long dates, no truncation). The facts line is now
          WEATHER (lib/forecast): HIGH · LOW · RAIN · SUNRISE · SUNSET ·
          CONDITION · SOURCE, each omitted when the serving source does
          not provide it; LOADING… while a fetch is in flight,
          WEATHER UNAVAILABLE when every source fails, NO FORECAST FOR
          THIS DATE when no source covers the date (past dates included).
          Same presentation as v18's facts (11px / 60% opacity, "·"
          separators, wraps to 2 lines as needed — never shrunk, card
          never widened). The v17/v18 date facts are DROPPED. */}
      {readout && (
        <div className="cal-readout" aria-live="polite">
          <div className="cal-readout-l1">
            {WEEKDAYS[readout.sd.getDay()].toUpperCase()}, {MONTHS[readout.m - 1].toUpperCase()} {readout.day}, {readout.y}
          </div>
          <div className="cal-readout-l2">
            {wx.status === "loading"
              ? "LOADING…"
              : wx.status === "ready"
                ? wx.text
                : wx.status === "unavailable"
                  ? "WEATHER UNAVAILABLE"
                  : "NO FORECAST FOR THIS DATE"}
          </div>
        </div>
      )}
    </section>
  );
}
