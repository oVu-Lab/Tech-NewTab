import { useEffect, useState } from "react";
import { resolveGeo, type Geo } from "./weather";

/* Selected-date WEATHER for the Calendar readout (v19).
   The headline (selected date itself) is unchanged from v18; the facts
   row below it is now the selected date's weather for the HUD's location,
   fetched from the web through a 5-source fallback chain. The v17/v18
   date facts (IN x DAYS, DAY x OF 365, WEEK xx, moon phase) are DROPPED.

   FALLBACK CHAIN (sequential, first source whose data COVERS the selected
   date wins — a source that succeeds but does not cover the date does NOT
   stop the chain):
     1. OPEN-METEO  16-day window. Daily parallel arrays; sunrise/sunset
        are local ISO datetimes — the HH:MM part is taken and formatted to
        12-hour h:mm AM/PM (parsed, never re-timezoned).
     2. NWS (api.weather.gov, US only)  7-day window. Day/night period
        pairs; HIGH = daytime temp, LOW = nighttime temp, RAIN = max
        probabilityOfPrecipitation across the date's periods. NO
        sunrise/sunset — omitted. CAVEAT: NWS asks for an identifying
        User-Agent header; a browser fetch sends the browser's own UA
        (fetch cannot override User-Agent) — this may or may not satisfy
        NWS, and a 403 falls through to MET Norway, which is what the
        chain is for. The /points response is cached per rounded location
        for 24h (hud_nws_points.v1) so repeat lookups skip it.
     3. MET.NO locationforecast 2.0 compact  ~9-10 day window. Daily
        HIGH/LOW = max/min of instant air_temperature across that date's
        entries (air_temperature_max/min exist ONLY in the /complete
        endpoint, NOT compact — that is why high/low come from instant
        values). Entries are grouped by UTC date (documented
        approximation: for US locations the UTC day covers 18:00 previous
        local -> 18:00 local; daily extremes are approximately right).
        RAIN = max probability_of_precipitation across that date's
        next_6_hours entries. No sunrise/sunset — omitted. CAVEAT: MET
        also asks for an identifying User-Agent; browsers send their own.
     4. 7TIMER civil  7-day window. dataseries entries have NO `date`
        field and temp2m is a NUMBER in °C (not {max,min}): each entry has
        timepoint (hours since init, 3-hourly steps); the slot's date is
        init + timepoint hours (UTC). Daily HIGH/LOW = max/min of temp2m
        across that date's slots. NO rain % and NO sunrise/sunset in
        civil — omitted. CAVEAT: 7Timer's CORS headers are UNVERIFIED —
        if the browser blocks the response (no Access-Control-Allow-
        Origin) the fetch rejects and the chain falls through to wttr.in.
     5. WTTR.IN  3-day window. weather[] entries have date "YYYY-MM-DD",
        maxtempF/mintempF as STRINGS, hourly[] chanceofrain as STRING,
        astronomy[] sunrise/sunset already in 12-hour "07:12 AM" form
        (used as-is).

   All five sources are forecast-only (no history): a PAST date is beyond
   every window and honestly reports NO FORECAST FOR THIS DATE. A date
   beyond the longest window (Open-Meteo's 16 days) reports the same.
   When every source fails to respond at all, the readout honestly says
   WEATHER UNAVAILABLE — never fake data, never a silent hide.

   TIMEOUTS: 5s per fetch call (AbortController), sequential.
   CACHE: fetched daily payloads are cached per rounded location with a
   ~1h TTL in localStorage (hud_forecast_cache.v1: {lat, lon, fetchedAt,
   payloads}). A reload reuses the cache while fresh; selecting another
   date reuses the cache (no re-fetch per click); re-fetch only on TTL
   expiry or location change. While the cache is fresh and no cached
   payload covers the date, the answer is NO FORECAST without a re-fetch:
   Open-Meteo's 16-day window is the longest, so a date outside every
   cached window is outside every source's window, and a re-fetch within
   the TTL cannot extend any window.

   TEST-ONLY ENDPOINT OVERRIDE: the module reads
   `window.__hudWxEndpoints` if set (an object mapping source id ->
   base URL, e.g. {"open-meteo": "http://localhost:8911/om"}) or a
   `wxmock=<base>` URL query param (each source is served under
   <base>/om, <base>/nws, <base>/met, <base>/7t, <base>/wttr, each
   serving that source's real path shape). Override bases replace the
   real hosts. This exists ONLY so the chain can be verified against
   local mock servers; it is never set in production. */

export type SourceId = "open-meteo" | "nws" | "metno" | "7timer" | "wttr";
export type SourceTag = "OPEN-METEO" | "NWS" | "MET.NO" | "7TIMER" | "WTTR.IN";

export type ForecastDay = {
  highF?: number;
  lowF?: number;
  rainPct?: number;
  sunrise?: string; // already "h:mm AM/PM"
  sunset?: string; // already "h:mm AM/PM"
  condition?: string; // one short word/phrase, see the mapping tables
  source: SourceTag;
};

export type DateWx =
  | { status: "loading" }
  | { status: "ready"; text: string }
  | { status: "unavailable" }
  | { status: "no-forecast" };

const FETCH_TIMEOUT_MS = 5000;
const CACHE_KEY = "hud_forecast_cache.v1";
const CACHE_TTL_MS = 3600_000; // ~1h
const NWS_POINTS_KEY = "hud_nws_points.v1";
const NWS_POINTS_TTL_MS = 24 * 3600_000; // 24h

const REAL_BASES: Record<SourceId, string> = {
  "open-meteo": "https://api.open-meteo.com",
  nws: "https://api.weather.gov",
  metno: "https://api.met.no",
  "7timer": "https://www.7timer.info",
  wttr: "https://wttr.in",
};

/** TEST-ONLY override (see header). __hudWxEndpoints wins over wxmock. */
export function getEndpoints(): Record<SourceId, string> {
  const w = window as unknown as { __hudWxEndpoints?: Partial<Record<SourceId, string>> };
  const ov = w.__hudWxEndpoints;
  if (ov && typeof ov === "object") {
    const out = { ...REAL_BASES };
    (Object.keys(REAL_BASES) as SourceId[]).forEach((id) => {
      if (typeof ov[id] === "string" && ov[id]) out[id] = (ov[id] as string).replace(/\/$/, "");
    });
    return out;
  }
  try {
    const m = new URLSearchParams(window.location.search).get("wxmock");
    if (m) {
      const b = m.replace(/\/$/, "");
      return {
        "open-meteo": `${b}/om`,
        nws: `${b}/nws`,
        metno: `${b}/met`,
        "7timer": `${b}/7t`,
        wttr: `${b}/wttr`,
      };
    }
  } catch {
    /* no query param */
  }
  return { ...REAL_BASES };
}

/* ---------------- small helpers ---------------- */

const cToF = (c: number) => Math.round((c * 9) / 5 + 32);

/** "2026-12-15T07:12" or "07:12" -> "7:12 AM". Parses the string; never re-timezones. */
export function fmt12(hhmm: string): string | undefined {
  const m = /(\d{1,2}):(\d{2})/.exec(hhmm);
  if (!m) return undefined;
  const h24 = Number(m[1]);
  const min = m[2];
  const ampm = h24 >= 12 ? "PM" : "AM";
  const h12 = h24 % 12 === 0 ? 12 : h24 % 12;
  return `${h12}:${min} ${ampm}`;
}

async function fetchJson(url: string): Promise<unknown | null> {
  const ctl = new AbortController();
  const timer = window.setTimeout(() => ctl.abort(), FETCH_TIMEOUT_MS);
  try {
    const res = await fetch(url, { signal: ctl.signal });
    if (!res.ok) return null;
    return (await res.json()) as unknown;
  } catch {
    return null; // network error / timeout / CORS block — the chain moves on
  } finally {
    window.clearTimeout(timer);
  }
}

/* ---------------- condition mappings ---------------- */

/* WMO weather_code -> CONDITION (Open-Meteo daily weather_code).
   Table (verbatim from the v19 spec):
     0 CLEAR, 1 MAINLY CLEAR, 2 PARTLY CLOUDY, 3 OVERCAST,
     45/48 FOG, 51/53/55 DRIZZLE, 56/57 DRIZZLE,
     61/63/65 RAIN, 66/67 RAIN, 71/73/75 SNOW, 77 SNOW,
     80/81/82 RAIN, 85/86 SNOW, 95/96/99 STORM.
   An unlisted code returns undefined (field omitted, never invented). */
export function omCondition(code: number): string | undefined {
  if (code === 0) return "CLEAR";
  if (code === 1) return "MAINLY CLEAR";
  if (code === 2) return "PARTLY CLOUDY";
  if (code === 3) return "OVERCAST";
  if (code === 45 || code === 48) return "FOG";
  if (code >= 51 && code <= 57) return "DRIZZLE";
  if (code >= 61 && code <= 67) return "RAIN";
  if (code >= 71 && code <= 77) return "SNOW";
  if (code >= 80 && code <= 82) return "RAIN";
  if (code >= 85 && code <= 86) return "SNOW";
  if (code >= 95 && code <= 99) return "STORM";
  return undefined;
}

/* Free-text short forecast -> CONDITION (NWS shortForecast and wttr.in
   midday weatherDesc). Checks in the spec's listed order:
   "rain"->RAIN, "snow"->SNOW, "thunder"->STORM, "cloud"->CLOUDY,
   "clear"/"sunny"->CLEAR, "fog"->FOG, "shower"->SHOWERS, else PARTLY CLOUDY. */
export function conditionFromWords(s: string): string {
  const t = s.toLowerCase();
  if (t.includes("rain")) return "RAIN";
  if (t.includes("snow")) return "SNOW";
  if (t.includes("thunder")) return "STORM";
  if (t.includes("cloud")) return "CLOUDY";
  if (t.includes("clear") || t.includes("sunny")) return "CLEAR";
  if (t.includes("fog")) return "FOG";
  if (t.includes("shower")) return "SHOWERS";
  return "PARTLY CLOUDY";
}

/* MET Norway symbol_code -> CONDITION. The _day/_night suffix is stripped
   first. Exact list from the spec: clearsky/fair->CLEAR,
   partlycloudy->PARTLY CLOUDY, cloudy->CLOUDY, fog->FOG,
   lightrain/rain/heavyrain/rainandthunder->RAIN,
   lightsnow/snow/heavysnow/sleet->SNOW, thunder->STORM. Unlisted codes
   (e.g. lightrainshowers) fall back to a substring read in the same
   vocabulary; a code matching nothing returns undefined (omitted). */
export function metCondition(symbolCode: string): string | undefined {
  const b = symbolCode.replace(/_(day|night)$/, "");
  if (b === "clearsky" || b === "fair") return "CLEAR";
  if (b === "partlycloudy") return "PARTLY CLOUDY";
  if (b === "cloudy") return "CLOUDY";
  if (b === "fog") return "FOG";
  if (b === "lightrain" || b === "rain" || b === "heavyrain" || b === "rainandthunder") return "RAIN";
  if (b === "lightsnow" || b === "snow" || b === "heavysnow" || b === "sleet") return "SNOW";
  if (b === "thunder") return "STORM";
  if (b.includes("thunder")) return "STORM";
  if (b.includes("snow") || b.includes("sleet")) return "SNOW";
  if (b.includes("shower")) return "SHOWERS";
  if (b.includes("rain")) return "RAIN";
  if (b.includes("cloud")) return "CLOUDY";
  return undefined;
}

/* 7Timer civil `weather` string -> CONDITION. The day/night suffix is
   stripped first. Exact map from the spec: clear->CLEAR,
   pcloudy->PARTLY CLOUDY, mcloudy/cloudy->CLOUDY, lightrain/rain->RAIN,
   ishower/oshower->SHOWERS, lightsnow/snow->SNOW, rainsnow->RAIN,
   ts/tsrain->STORM, fog->FOG, humid->CLOUDY. Unlisted strings return
   undefined (omitted). */
export function sevenTimerCondition(w: string): string | undefined {
  const b = w.replace(/(day|night)$/, "");
  if (b === "clear") return "CLEAR";
  if (b === "pcloudy") return "PARTLY CLOUDY";
  if (b === "mcloudy" || b === "cloudy") return "CLOUDY";
  if (b === "lightrain" || b === "rain") return "RAIN";
  if (b === "ishower" || b === "oshower") return "SHOWERS";
  if (b === "lightsnow" || b === "snow") return "SNOW";
  if (b === "rainsnow") return "RAIN";
  if (b === "ts" || b === "tsrain") return "STORM";
  if (b === "fog") return "FOG";
  if (b === "humid") return "CLOUDY";
  return undefined;
}

/* ---------------- per-source fetch + parse ----------------
   Each parser takes its source's raw payload and the selected ISO date
   and returns a ForecastDay when the payload COVERS the date, or null
   when it parsed fine but does not cover it (the chain continues).
   A fetch/parse failure is reported by fetchX returning null (the chain
   moves on); the payload is also returned so the chain can cache it. */

type Parsed = { day: ForecastDay | null; payload: unknown };

function parseOpenMeteo(payload: unknown, iso: string): ForecastDay | null {
  const d = (payload ?? {}) as { daily?: Record<string, unknown[]> };
  const daily = d.daily;
  if (!daily || !Array.isArray(daily.time)) return null;
  const i = daily.time.indexOf(iso);
  if (i < 0) return null;
  const at = (k: string) => (Array.isArray(daily[k]) ? daily[k][i] : undefined);
  const hi = at("temperature_2m_max");
  const lo = at("temperature_2m_min");
  const rain = at("precipitation_probability_max");
  const code = at("weather_code");
  const sr = at("sunrise");
  const ss = at("sunset");
  const day: ForecastDay = { source: "OPEN-METEO" };
  if (typeof hi === "number") day.highF = Math.round(hi);
  if (typeof lo === "number") day.lowF = Math.round(lo);
  if (typeof rain === "number") day.rainPct = Math.round(rain);
  if (typeof sr === "string") day.sunrise = fmt12(sr.slice(sr.indexOf("T") + 1));
  if (typeof ss === "string") day.sunset = fmt12(ss.slice(ss.indexOf("T") + 1));
  if (typeof code === "number") day.condition = omCondition(code);
  return day;
}

async function fetchOpenMeteo(geo: Geo, iso: string, base: string): Promise<Parsed | null> {
  const url =
    `${base}/v1/forecast?latitude=${geo.lat}&longitude=${geo.lon}` +
    `&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code,sunrise,sunset` +
    `&temperature_unit=fahrenheit&timezone=auto&forecast_days=16`;
  const payload = await fetchJson(url);
  if (payload === null) return null;
  return { day: parseOpenMeteo(payload, iso), payload };
}

function parseNws(payload: unknown, iso: string): ForecastDay | null {
  const p = (payload ?? {}) as { properties?: { periods?: unknown[] } };
  const periods = p.properties?.periods;
  if (!Array.isArray(periods)) return null;
  const dayPs = periods.filter(
    (x) => x && typeof x === "object" && typeof (x as { startTime?: unknown }).startTime === "string" &&
      ((x as { startTime: string }).startTime.slice(0, 10) === iso)
  ) as { isDaytime?: boolean; temperature?: unknown; temperatureUnit?: string; shortForecast?: string; probabilityOfPrecipitation?: { value?: unknown } }[];
  if (dayPs.length === 0) return null;
  const day: ForecastDay = { source: "NWS" };
  const dayP = dayPs.find((x) => x.isDaytime === true);
  const nightP = dayPs.find((x) => x.isDaytime === false);
  // NWS temperatures are already °F (temperatureUnit "F"); only accept F.
  if (dayP && typeof dayP.temperature === "number" && dayP.temperatureUnit !== "C") day.highF = Math.round(dayP.temperature);
  if (nightP && typeof nightP.temperature === "number" && nightP.temperatureUnit !== "C") day.lowF = Math.round(nightP.temperature);
  const rains = dayPs
    .map((x) => x.probabilityOfPrecipitation?.value)
    .filter((v): v is number => typeof v === "number");
  if (rains.length) day.rainPct = Math.round(Math.max(...rains));
  const fc = (dayP ?? dayPs[0]).shortForecast;
  if (typeof fc === "string" && fc) day.condition = conditionFromWords(fc);
  return day;
}

function loadNwsPoints(): { lat: number; lon: number; fetchedAt: number; forecastUrl: string } | null {
  try {
    const o = JSON.parse(localStorage.getItem(NWS_POINTS_KEY) ?? "null") as {
      lat?: unknown; lon?: unknown; fetchedAt?: unknown; forecastUrl?: unknown;
    } | null;
    if (!o || typeof o.lat !== "number" || typeof o.lon !== "number" ||
        typeof o.fetchedAt !== "number" || typeof o.forecastUrl !== "string") return null;
    return { lat: o.lat, lon: o.lon, fetchedAt: o.fetchedAt, forecastUrl: o.forecastUrl };
  } catch {
    return null;
  }
}

async function fetchNws(geo: Geo, iso: string, base: string): Promise<Parsed | null> {
  const rlat = Math.round(geo.lat * 100) / 100;
  const rlon = Math.round(geo.lon * 100) / 100;
  let forecastUrl: string | null = null;
  const cached = loadNwsPoints();
  if (cached && cached.lat === rlat && cached.lon === rlon && Date.now() - cached.fetchedAt < NWS_POINTS_TTL_MS) {
    forecastUrl = cached.forecastUrl;
  } else {
    const pts = await fetchJson(`${base}/points/${geo.lat},${geo.lon}`);
    const url = (pts as { properties?: { forecast?: unknown } } | null)?.properties?.forecast;
    if (typeof url !== "string" || !url) return null;
    forecastUrl = url;
    try {
      localStorage.setItem(NWS_POINTS_KEY, JSON.stringify({ lat: rlat, lon: rlon, fetchedAt: Date.now(), forecastUrl }));
    } catch {
      /* storage unavailable */
    }
  }
  const payload = await fetchJson(forecastUrl);
  if (payload === null) return null;
  return { day: parseNws(payload, iso), payload };
}

function parseMetno(payload: unknown, iso: string): ForecastDay | null {
  const ts = (payload as { properties?: { timeseries?: unknown[] } } | null)?.properties?.timeseries;
  if (!Array.isArray(ts)) return null;
  const entries = ts.filter(
    (x) => x && typeof x === "object" && typeof (x as { time?: unknown }).time === "string" &&
      ((x as { time: string }).time.slice(0, 10) === iso)
  ) as {
    data?: {
      instant?: { details?: { air_temperature?: unknown } };
      next_6_hours?: { summary?: { symbol_code?: unknown }; details?: { probability_of_precipitation?: unknown } };
      next_1_hours?: { summary?: { symbol_code?: unknown }; details?: { probability_of_precipitation?: unknown } };
      next_12_hours?: { summary?: { symbol_code?: unknown } };
    };
  }[];
  if (entries.length === 0) return null;
  const temps = entries
    .map((e) => e.data?.instant?.details?.air_temperature)
    .filter((v): v is number => typeof v === "number");
  if (temps.length === 0) return null;
  const day: ForecastDay = { source: "MET.NO" };
  day.highF = cToF(Math.max(...temps));
  day.lowF = cToF(Math.min(...temps));
  const rains = entries
    .map((e) => e.data?.next_6_hours?.details?.probability_of_precipitation)
    .filter((v): v is number => typeof v === "number");
  if (rains.length) day.rainPct = Math.round(Math.max(...rains));
  const sym = entries.find((e) => typeof e.data?.next_6_hours?.summary?.symbol_code === "string")?.data?.next_6_hours?.summary?.symbol_code as string | undefined;
  if (sym) day.condition = metCondition(sym);
  return day;
}

async function fetchMetno(geo: Geo, iso: string, base: string): Promise<Parsed | null> {
  const payload = await fetchJson(
    `${base}/weatherapi/locationforecast/2.0/compact?lat=${geo.lat}&lon=${geo.lon}`
  );
  if (payload === null) return null;
  return { day: parseMetno(payload, iso), payload };
}

function parse7Timer(payload: unknown, iso: string): ForecastDay | null {
  const p = (payload ?? {}) as { init?: unknown; dataseries?: unknown[] };
  if (typeof p.init !== "string" || !Array.isArray(p.dataseries)) return null;
  const m = /^(\d{4})(\d{2})(\d{2})(\d{2})/.exec(p.init);
  if (!m) return null;
  const initMs = Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]));
  const slots = p.dataseries.filter((x) => {
    if (!x || typeof x !== "object") return false;
    const tp = (x as { timepoint?: unknown }).timepoint;
    if (typeof tp !== "number") return false;
    const d = new Date(initMs + tp * 3600_000);
    return d.toISOString().slice(0, 10) === iso;
  }) as { temp2m?: unknown; weather?: unknown }[];
  if (slots.length === 0) return null;
  const temps = slots.map((s) => s.temp2m).filter((v): v is number => typeof v === "number");
  if (temps.length === 0) return null;
  const day: ForecastDay = { source: "7TIMER" };
  day.highF = cToF(Math.max(...temps));
  day.lowF = cToF(Math.min(...temps));
  const w = slots.find((s) => typeof s.weather === "string")?.weather as string | undefined;
  if (w) day.condition = sevenTimerCondition(w);
  return day;
}

async function fetch7Timer(geo: Geo, iso: string, base: string): Promise<Parsed | null> {
  const payload = await fetchJson(
    `${base}/bin/api.pl?lon=${geo.lon}&lat=${geo.lat}&product=civil&output=json`
  );
  if (payload === null) return null;
  return { day: parse7Timer(payload, iso), payload };
}

function parseWttr(payload: unknown, iso: string): ForecastDay | null {
  const w = (payload as { weather?: unknown[] } | null)?.weather;
  if (!Array.isArray(w)) return null;
  const entry = w.find(
    (x) => x && typeof x === "object" && (x as { date?: unknown }).date === iso
  ) as {
    maxtempF?: unknown; mintempF?: unknown;
    hourly?: { chanceofrain?: unknown; weatherDesc?: { value?: unknown }[] }[];
    astronomy?: { sunrise?: unknown; sunset?: unknown }[];
  } | undefined;
  if (!entry) return null;
  const day: ForecastDay = { source: "WTTR.IN" };
  if (typeof entry.maxtempF === "string" && entry.maxtempF !== "") day.highF = Math.round(Number(entry.maxtempF));
  if (typeof entry.mintempF === "string" && entry.mintempF !== "") day.lowF = Math.round(Number(entry.mintempF));
  const hourly = Array.isArray(entry.hourly) ? entry.hourly : [];
  const rains = hourly
    .map((h) => (typeof h.chanceofrain === "string" ? Number(h.chanceofrain) : NaN))
    .filter((v) => Number.isFinite(v));
  if (rains.length) day.rainPct = Math.round(Math.max(...rains));
  const mid = hourly[Math.floor(hourly.length / 2)];
  const desc = mid?.weatherDesc?.[0]?.value;
  if (typeof desc === "string" && desc) day.condition = conditionFromWords(desc);
  const astro = Array.isArray(entry.astronomy) ? entry.astronomy[0] : undefined;
  if (typeof astro?.sunrise === "string") day.sunrise = astro.sunrise;
  if (typeof astro?.sunset === "string") day.sunset = astro.sunset;
  return day;
}

async function fetchWttr(geo: Geo, iso: string, base: string): Promise<Parsed | null> {
  const payload = await fetchJson(`${base}/${geo.lat},${geo.lon}?format=j1`);
  if (payload === null) return null;
  return { day: parseWttr(payload, iso), payload };
}

/* ---------------- formatting ---------------- */

/** Fields in spec order, each omitted when the serving source does not
   provide it; the SOURCE tag is always last and always present. */
export function formatForecast(day: ForecastDay): string {
  const parts: string[] = [];
  if (typeof day.highF === "number") parts.push(`HIGH ${day.highF}°F`);
  if (typeof day.lowF === "number") parts.push(`LOW ${day.lowF}°F`);
  if (typeof day.rainPct === "number") parts.push(`RAIN ${day.rainPct}%`);
  if (day.sunrise) parts.push(`SUNRISE ${day.sunrise}`);
  if (day.sunset) parts.push(`SUNSET ${day.sunset}`);
  if (day.condition) parts.push(day.condition);
  parts.push(day.source);
  return parts.join(" · ");
}

/* ---------------- cache ---------------- */

type CacheEntry = {
  lat: number; lon: number; fetchedAt: number;
  payloads: Partial<Record<SourceId, unknown>>;
};

const round2 = (n: number) => Math.round(n * 100) / 100;

function readCache(geo: Geo): CacheEntry | null {
  try {
    const o = JSON.parse(localStorage.getItem(CACHE_KEY) ?? "null") as CacheEntry | null;
    if (!o || o.lat !== round2(geo.lat) || o.lon !== round2(geo.lon)) return null;
    if (typeof o.fetchedAt !== "number" || Date.now() - o.fetchedAt >= CACHE_TTL_MS) return null;
    if (!o.payloads || typeof o.payloads !== "object") return null;
    return o;
  } catch {
    return null;
  }
}

function writeCache(geo: Geo, payloads: Partial<Record<SourceId, unknown>>, prev: CacheEntry | null): void {
  try {
    const merged: Partial<Record<SourceId, unknown>> = { ...(prev?.payloads ?? {}), ...payloads };
    localStorage.setItem(
      CACHE_KEY,
      JSON.stringify({ lat: round2(geo.lat), lon: round2(geo.lon), fetchedAt: Date.now(), payloads: merged })
    );
  } catch {
    /* storage unavailable */
  }
}

const PARSERS: Record<SourceId, (payload: unknown, iso: string) => ForecastDay | null> = {
  "open-meteo": parseOpenMeteo,
  nws: parseNws,
  metno: parseMetno,
  "7timer": parse7Timer,
  wttr: parseWttr,
};

const FETCHERS: Record<SourceId, (geo: Geo, iso: string, base: string) => Promise<Parsed | null>> = {
  "open-meteo": fetchOpenMeteo,
  nws: fetchNws,
  metno: fetchMetno,
  "7timer": fetch7Timer,
  wttr: fetchWttr,
};

const ORDER: SourceId[] = ["open-meteo", "nws", "metno", "7timer", "wttr"];

/** Try the cached payloads in chain order. Returns the day, or null when
   no cached payload covers the date. */
function tryCached(entry: CacheEntry, iso: string): ForecastDay | null {
  for (const id of ORDER) {
    const p = entry.payloads[id];
    if (p === undefined) continue;
    const day = PARSERS[id](p, iso);
    if (day) return day;
  }
  return null;
}

type ChainResult =
  | { kind: "ready"; day: ForecastDay }
  | { kind: "no-forecast" }
  | { kind: "unavailable" };

/** Sequential chain over live fetches. Any source that returns parseable
   data counts as "succeeded" even if it does not cover the date. */
async function runChain(geo: Geo, iso: string, prevCache: CacheEntry | null): Promise<ChainResult> {
  const endpoints = getEndpoints();
  const fresh: Partial<Record<SourceId, unknown>> = {};
  let anySucceeded = false;
  for (const id of ORDER) {
    const r = await FETCHERS[id](geo, iso, endpoints[id]);
    if (r === null) continue; // fetch failed — next source
    anySucceeded = true;
    fresh[id] = r.payload;
    if (r.day) {
      writeCache(geo, fresh, prevCache);
      return { kind: "ready", day: r.day };
    }
    // succeeded but does not cover the date — the chain continues
  }
  if (Object.keys(fresh).length) writeCache(geo, fresh, prevCache);
  return anySucceeded ? { kind: "no-forecast" } : { kind: "unavailable" };
}

/* ---------------- hook ---------------- */

/** Selected-date weather for the Calendar readout. Location reuses the
   EXISTING resolution (weather.ts resolveGeo: geolocation once, cached;
   denial -> Southlake, TX 32.94, -97.13) — no second geolocation flow.
   The returned state is keyed to the requested ISO: while a new date's
   fetch is in flight the hook reports "loading" for THAT date, never a
   stale value from another date. */
export function useDateWeather(iso: string | null): DateWx {
  const [state, setState] = useState<{ iso: string | null; wx: DateWx }>({ iso: null, wx: { status: "loading" } });
  useEffect(() => {
    if (!iso) return;
    let alive = true;
    const run = async () => {
      const geo = await resolveGeo();
      if (!alive) return;
      const cached = readCache(geo);
      if (cached) {
        const day = tryCached(cached, iso);
        if (!alive) return;
        // Fresh cache: either it covers the date (serve it, no fetch) or
        // no cached payload covers it (no-forecast, no re-fetch — see
        // the cache note in the header).
        setState({ iso, wx: day ? { status: "ready", text: formatForecast(day) } : { status: "no-forecast" } });
        return;
      }
      const res = await runChain(geo, iso, null);
      if (!alive) return;
      if (res.kind === "ready") setState({ iso, wx: { status: "ready", text: formatForecast(res.day) } });
      else if (res.kind === "no-forecast") setState({ iso, wx: { status: "no-forecast" } });
      else setState({ iso, wx: { status: "unavailable" } });
    };
    run();
    return () => {
      alive = false;
    };
  }, [iso]);
  if (!iso) return { status: "loading" };
  return state.iso === iso ? state.wx : { status: "loading" };
}
