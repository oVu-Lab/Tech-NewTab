#!/usr/bin/env node
// v19 mock weather servers — ONE Node http server (port 8911) with a route
// per source, each serving canned JSON in that source's DOCUMENTED shape.
// The HUD is pointed at it via ?wxmock=http://localhost:8911 (or
// window.__hudWxEndpoints); the mock proves the parse + fallback logic
// only — the VM's egress proxy blocks the real APIs, so live verification
// is impossible here.
//
// Canned values are generated relative to TODAY (the server's start date,
// UTC). Only the asserted days carry distinctive values; all other days
// are valid-but-generic (HIGH 60°F · LOW 40°F · RAIN 0% · MAINLY CLEAR).
//   Open-Meteo Dec 15 (i=8): 68/41, rain 20, code 2, 07:12/17:28
//   Open-Meteo Dec 7  (i=0): 66/44, rain 10, code 0, 07:11/17:27
//   NWS Dec 10: day 64°F "Partly Cloudy" rain 30, night 45°F rain 10
//   MET Dec 12: instant °C 5/12/15/9 -> 59/41°F, rain max 10, partlycloudy
//   7Timer Dec 13: temp2m °C 8..18 -> 64/46°F, pcloudy
//   wttr.in Dec 9: maxtempF "66", mintempF "44", rain max 40, "Light rain",
//     astronomy 07:14 AM / 05:26 PM (12-hour strings, used as-is)
//
// Control (GET):
//   /__control?reset=1                       clear fail/delay state + counts
//   /__control?fail=om,nws                   those sources answer HTTP 500
//   /__control?failTimeout=om                those sources hang 30s (the
//                                             HUD's 5s AbortController fires)
//   /__control?delayMs=1200&delaySource=om   delay that source's response
//   /__counts  -> { counts, fail, failTimeout, delayMs, delaySource, today }
//   /__ping    -> { ok: true, today }
// All responses carry Access-Control-Allow-Origin: * .
import http from "node:http";

const PORT = 8911;
const today = new Date();
const iso = (d) => d.toISOString().slice(0, 10);
const addDays = (n) => {
  const d = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() + n));
  return iso(d);
};
const ymd = (s) => s.replace(/-/g, "");

const state = { fail: new Set(), failTimeout: new Set(), delayMs: 0, delaySource: "" };
const counts = { om: 0, nwsPoints: 0, nwsForecast: 0, met: 0, seven: 0, wttr: 0 };

/* ---- canned payloads ---- */
function omPayload() {
  const time = [], tmax = [], tmin = [], rain = [], code = [], sr = [], ss = [];
  for (let i = 0; i < 16; i++) {
    const d = addDays(i);
    time.push(d);
    if (i === 0) { tmax.push(66); tmin.push(44); rain.push(10); code.push(0); sr.push(`${d}T07:11`); ss.push(`${d}T17:27`); }
    else if (i === 8) { tmax.push(68); tmin.push(41); rain.push(20); code.push(2); sr.push(`${d}T07:12`); ss.push(`${d}T17:28`); }
    else { tmax.push(60); tmin.push(40); rain.push(0); code.push(1); sr.push(`${d}T07:13`); ss.push(`${d}T17:28`); }
  }
  return { daily: { time, temperature_2m_max: tmax, temperature_2m_min: tmin, precipitation_probability_max: rain, weather_code: code, sunrise: sr, sunset: ss } };
}

function nwsPayload() {
  const periods = [];
  for (let i = 0; i < 7; i++) {
    const d = addDays(i);
    const is10 = i === 3; // Dec 10
    periods.push({
      name: "Today", isDaytime: true, temperature: is10 ? 64 : 60, temperatureUnit: "F",
      shortForecast: is10 ? "Partly Cloudy" : "Sunny",
      probabilityOfPrecipitation: { value: is10 ? 30 : 0 },
      startTime: `${d}T06:00:00-06:00`,
    });
    periods.push({
      name: "Tonight", isDaytime: false, temperature: is10 ? 45 : 42, temperatureUnit: "F",
      shortForecast: is10 ? "Partly Cloudy" : "Clear",
      probabilityOfPrecipitation: { value: is10 ? 10 : 0 },
      startTime: `${d}T18:00:00-06:00`,
    });
  }
  return { properties: { periods } };
}

function metPayload() {
  const ts = [];
  for (let i = 0; i < 10; i++) {
    const d = addDays(i);
    const hours = [0, 6, 12, 18];
    const temps = i === 5 ? [5, 12, 15, 9] : [4, 7, 10, 6]; // i=5 is Dec 12
    const rains = i === 5 ? [0, 10, 5, 0] : [0, 0, 0, 0];
    hours.forEach((h, k) => {
      const entry = {
        time: `${d}T${String(h).padStart(2, "0")}:00:00Z`,
        data: { instant: { details: { air_temperature: temps[k] } } },
      };
      if (h !== 0) {
        entry.data.next_6_hours = {
          summary: { symbol_code: i === 5 ? "partlycloudy_day" : "cloudy_day" },
          details: { probability_of_precipitation: rains[k] },
        };
      }
      ts.push(entry);
    });
  }
  return { properties: { timeseries: ts } };
}

function sevenPayload() {
  const init = `${ymd(addDays(0))}00`;
  const series = [];
  for (let tp = 0; tp <= 168; tp += 3) {
    const slot = new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate()) + tp * 3600_000);
    const dayIdx = Math.floor(tp / 24);
    const hour = slot.getUTCHours();
    const night = hour < 6 || hour >= 18;
    let temp = 10, weather = night ? "clearnight" : "clearday";
    if (dayIdx === 6) { // Dec 13 slots: tp 144..165
      const t13 = [8, 10, 14, 18, 16, 12, 10, 9][(tp - 144) / 3];
      temp = t13;
      weather = night ? "pcloudynight" : "pcloudyday";
    }
    series.push({ timepoint: tp, temp2m: temp, weather, cloudcover: 3, prec_type: "none", prec_amount: 0, rh2m: 50, wind10m: { direction: "N", speed: 2 } });
  }
  return { init, dataseries: series };
}

function wttrPayload() {
  const weather = [];
  for (let i = 0; i < 3; i++) {
    const d = addDays(i);
    const is9 = i === 2; // Dec 9
    const hourly = ["0", "300", "600", "900", "1200", "1500", "1800", "2100"].map((t, k) => ({
      time: t,
      chanceofrain: is9 ? ["0", "0", "10", "20", "40", "30", "10", "0"][k] : "0",
      weatherDesc: [{ value: is9 && k === 4 ? "Light rain" : "Sunny" }],
    }));
    weather.push({
      date: d,
      maxtempF: is9 ? "66" : "60",
      mintempF: is9 ? "44" : "40",
      hourly,
      astronomy: [{ sunrise: is9 ? "07:14 AM" : "07:11 AM", sunset: is9 ? "05:26 PM" : "05:27 PM" }],
    });
  }
  return { weather };
}

/* ---- server ---- */
function send(res, status, obj, delay = 0) {
  const body = JSON.stringify(obj);
  const go = () => {
    res.writeHead(status, { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*" });
    res.end(body);
  };
  if (delay > 0) setTimeout(go, delay);
  else go();
}

function maybeFail(source, res, ok) {
  if (state.fail.has(source)) { send(res, 500, { error: `mock ${source} failure` }); return true; }
  if (state.failTimeout.has(source)) { setTimeout(() => { try { send(res, 500, { error: "mock timeout" }); } catch {} }, 30000); return true; }
  const delay = state.delaySource === source ? state.delayMs : 0;
  ok(delay);
  return false;
}

const server = http.createServer((req, res) => {
  const u = new URL(req.url, `http://localhost:${PORT}`);
  const p = u.pathname;
  if (p === "/__ping") return send(res, 200, { ok: true, today: addDays(0) });
  if (p === "/__counts") {
    return send(res, 200, {
      counts, fail: [...state.fail], failTimeout: [...state.failTimeout],
      delayMs: state.delayMs, delaySource: state.delaySource, today: addDays(0),
    });
  }
  if (p === "/__control") {
    if (u.searchParams.get("reset") === "1") {
      state.fail.clear(); state.failTimeout.clear(); state.delayMs = 0; state.delaySource = "";
      Object.keys(counts).forEach((k) => (counts[k] = 0));
    }
    const fail = u.searchParams.get("fail");
    if (fail !== null) state.fail = new Set(fail ? fail.split(",") : []);
    const ft = u.searchParams.get("failTimeout");
    if (ft !== null) state.failTimeout = new Set(ft ? ft.split(",") : []);
    const dm = u.searchParams.get("delayMs");
    if (dm !== null) state.delayMs = Number(dm) || 0;
    const ds = u.searchParams.get("delaySource");
    if (ds !== null) state.delaySource = ds;
    return send(res, 200, { ok: true, fail: [...state.fail], failTimeout: [...state.failTimeout], delayMs: state.delayMs, delaySource: state.delaySource });
  }
  if (p === "/om/v1/forecast") {
    counts.om++;
    return maybeFail("om", res, (d) => send(res, 200, omPayload(), d));
  }
  if (p.startsWith("/nws/points/")) {
    counts.nwsPoints++;
    return maybeFail("nws", res, (d) =>
      send(res, 200, { properties: { forecast: `http://localhost:${PORT}/nws/forecast/grid` } }, d));
  }
  if (p === "/nws/forecast/grid") {
    counts.nwsForecast++;
    return maybeFail("nws", res, (d) => send(res, 200, nwsPayload(), d));
  }
  if (p === "/met/weatherapi/locationforecast/2.0/compact") {
    counts.met++;
    return maybeFail("met", res, (d) => send(res, 200, metPayload(), d));
  }
  if (p === "/7t/bin/api.pl") {
    counts.seven++;
    return maybeFail("seven", res, (d) => send(res, 200, sevenPayload(), d));
  }
  if (p.startsWith("/wttr/")) {
    counts.wttr++;
    return maybeFail("wttr", res, (d) => send(res, 200, wttrPayload(), d));
  }
  return send(res, 404, { error: "unknown mock route", path: p });
});

server.listen(PORT, () => console.log(`v19 mock weather on :${PORT}, today=${addDays(0)}`));
