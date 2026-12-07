import { useEffect, useState } from "react";

/* Weather (judge round 7): Open-Meteo, free, no key.
   https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=temperature_2m,weather_code&temperature_unit=fahrenheit
   Geolocation is asked once and cached in localStorage; on denial the
   fallback is Southlake, TX (32.94, -97.13) — Julian's area, the same city
   the reference showed. NO settings UI in v8; the fallback is a constant
   in one place. On fetch failure or offline the row HIDES entirely — never
   a stale or fake number. The icon is driven by the real weather_code. */

/** Fallback city (constant, one place): Southlake, TX — Julian's area. */
export const FALLBACK_CITY = { name: "Southlake, TX", lat: 32.94, lon: -97.13 };
const GEO_KEY = "hud.geo.v1";

export type WeatherState =
  | { status: "loading" }
  | { status: "ready"; tempF: number; code: number; place: string; updatedAt: number }
  | { status: "hidden" };

export type Geo = { lat: number; lon: number; place: string };

function loadGeo(): Geo | null {
  try {
    const raw = localStorage.getItem(GEO_KEY);
    if (!raw) return null;
    const o = JSON.parse(raw) as Partial<Geo>;
    if (typeof o.lat !== "number" || typeof o.lon !== "number" || typeof o.place !== "string") return null;
    return { lat: o.lat, lon: o.lon, place: o.place };
  } catch {
    return null;
  }
}

function saveGeo(g: Geo): void {
  try {
    localStorage.setItem(GEO_KEY, JSON.stringify(g));
  } catch {
    /* storage unavailable */
  }
}

/** WMO weather_code -> a small inline glyph. Pure function of the real code. */
export function codeGlyph(code: number): string {
  if (code === 0) return "☀";
  if (code === 1 || code === 2) return "⛅";
  if (code === 3) return "☁";
  if (code === 45 || code === 48) return "🌫";
  if (code >= 51 && code <= 57) return "🌦";
  if (code >= 61 && code <= 67) return "🌧";
  if (code >= 71 && code <= 77) return "🌨";
  if (code >= 80 && code <= 82) return "🌧";
  if (code >= 85 && code <= 86) return "🌨";
  if (code >= 95 && code <= 99) return "⛈";
  return "🌡";
}

export function weatherUrl(lat: number, lon: number): string {
  return `https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}&current=temperature_2m,weather_code&temperature_unit=fahrenheit`;
}

async function fetchWeather(g: Geo): Promise<{ tempF: number; code: number } | null> {
  try {
    const res = await fetch(weatherUrl(g.lat, g.lon));
    if (!res.ok) return null;
    const data = (await res.json()) as { current?: { temperature_2m?: number; weather_code?: number } };
    const t = data?.current?.temperature_2m;
    const c = data?.current?.weather_code;
    if (typeof t !== "number" || typeof c !== "number") return null;
    return { tempF: t, code: c };
  } catch {
    return null; // offline / blocked / DNS — the row hides, never a fake number
  }
}

/** One geolocation ask, cached; denial -> the Southlake fallback.
    Exported so the forecast chain (lib/forecast.ts) reuses this exact
    resolution instead of building a second geolocation flow. */
const fallbackGeo = (): Geo => ({ lat: FALLBACK_CITY.lat, lon: FALLBACK_CITY.lon, place: FALLBACK_CITY.name });

export function resolveGeo(): Promise<Geo> {
  const cached = loadGeo();
  if (cached) return Promise.resolve(cached);
  return new Promise((resolve) => {
    if (!("geolocation" in navigator)) {
      const g: Geo = fallbackGeo();
      saveGeo(g);
      return resolve(g);
    }
    let settled = false;
    const timer = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      const g: Geo = fallbackGeo();
      saveGeo(g);
      resolve(g);
    }, 8000);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        const g: Geo = { lat: pos.coords.latitude, lon: pos.coords.longitude, place: "Near you" };
        saveGeo(g);
        resolve(g);
      },
      () => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        const g: Geo = fallbackGeo();
        saveGeo(g);
        resolve(g);
      },
      { timeout: 7000, maximumAge: 86400000 }
    );
  });
}

export function useWeather(): WeatherState {
  const [state, setState] = useState<WeatherState>({ status: "loading" });
  useEffect(() => {
    let alive = true;
    let timer = 0;
    const load = async () => {
      const geo = await resolveGeo();
      if (!alive) return;
      const w = await fetchWeather(geo);
      if (!alive) return;
      setState(w ? { status: "ready", tempF: w.tempF, code: w.code, place: geo.place, updatedAt: Date.now() } : { status: "hidden" });
    };
    load();
    // refresh every 15 minutes; offline/failure hides the row on the next cycle too
    timer = window.setInterval(load, 15 * 60 * 1000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, []);
  return state;
}
