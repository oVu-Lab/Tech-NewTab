#!/usr/bin/env node
// Minimal CDP driver over Node's built-in WebSocket (no deps).
// Usage: node cdp.mjs <command-json-file> — commands are executed in order,
// results appended to the output JSON file.
// Command shapes:
//  {"op":"launch","port":9223,"profile":"/tmp/...","width":1440,"height":900}
//  {"op":"newTab"}  -> creates a fresh target, attaches
//  {"op":"emulate","width":1440,"height":900,"reducedMotion":false}
//  {"op":"navigate","url":"http://localhost:8901/"}
//  {"op":"eval","expr":"...","await":true} -> {result}
//  {"op":"evalFile","path":"..."}  (JS file whose last expression is returned)
//  {"op":"shot","path":"..."}  -> viewport PNG
//  {"op":"shotClip","path":"...","x":..,"y":..,"w":..,"h":..,"scale":1}
//  {"op":"click","x":..,"y":..}
//  {"op":"sleep","ms":..}
//  {"op":"errors"} -> {exceptions, consoleErrors, consoleAll}
//  {"op":"close"}
import { spawn, execSync } from "node:child_process";
import fs from "node:fs";

const CHROME = process.env.CHROME || `${process.env.HOME}/.cache/ms-playwright/chromium-1255/chrome-linux64/chrome`;

let ws = null;
let nextId = 1;
const pending = new Map();
const events = { exceptions: [], consoleErrors: [], consoleAll: [] };
let chromeProc = null;

function send(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
}

async function evalJs(expr, awaitPromise = false) {
  const r = await send("Runtime.evaluate", {
    expression: expr,
    awaitPromise,
    returnByValue: true,
  });
  if (r.exceptionDetails) {
    throw new Error("eval exception: " + JSON.stringify(r.exceptionDetails).slice(0, 500));
  }
  return r.result ? r.result.value : undefined;
}

async function connect(port) {
  for (let i = 0; i < 50; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
      const page = list.find((t) => t.type === "page");
      if (page) {
        ws = new WebSocket(page.webSocketDebuggerUrl);
        await new Promise((res, rej) => {
          ws.onopen = res;
          ws.onerror = rej;
        });
        ws.onmessage = (m) => {
          const d = JSON.parse(m.data);
          if (d.id && pending.has(d.id)) {
            const { resolve, reject } = pending.get(d.id);
            pending.delete(d.id);
            if (d.error) reject(new Error(d.error.message));
            else resolve(d.result);
          } else if (d.method) {
            onEvent(d.method, d.params || {});
          }
        };
        return;
      }
    } catch {}
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error("could not connect to chrome on port " + port);
}

function onEvent(method, p) {
  if (method === "Runtime.exceptionThrown") {
    events.exceptions.push(JSON.stringify(p.exceptionDetails).slice(0, 600));
  } else if (method === "Runtime.consoleAPICalled") {
    const text = (p.args || []).map((a) => a.value ?? a.description ?? a.type).join(" ");
    events.consoleAll.push(p.type + ": " + text.slice(0, 300));
    if (p.type === "error") events.consoleErrors.push(text.slice(0, 500));
  } else if (method === "Log.entryAdded") {
    const e = p.entry || {};
    if (e.level === "error") events.consoleErrors.push("log:" + (e.text || e.url || "").slice(0, 300) + " @ " + (e.url || "").slice(0, 160));
    events.consoleAll.push("log/" + e.level + ": " + (e.text || e.url || "").slice(0, 200));
  }
}

async function main() {
  const cmdFile = process.argv[2];
  const outFile = process.argv[3];
  const cmds = JSON.parse(fs.readFileSync(cmdFile, "utf8"));
  const results = [];
  for (const c of cmds) {
    try {
      switch (c.op) {
        case "launch": {
          chromeProc = spawn(CHROME, [
            "--headless=new",
            `--remote-debugging-port=${c.port}`,
            "--no-sandbox",
            "--disable-gpu",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            `--user-data-dir=${c.profile}`,
            `--window-size=${c.width},${c.height}`,
            "about:blank",
          ], { stdio: "ignore" });
          await connect(c.port);
          await send("Runtime.enable");
          await send("Page.enable");
          await send("Log.enable");
          results.push({ op: "launch", ok: true });
          break;
        }
        case "initScript": {
          // c.expr: JS evaluated on every new document BEFORE page scripts
          await send("Page.addScriptToEvaluateOnNewDocument", { source: c.expr });
          results.push({ op: "initScript", ok: true });
          break;
        }
        case "emulate": {
          await send("Emulation.setDeviceMetricsOverride", {
            width: c.width, height: c.height, deviceScaleFactor: 1, mobile: c.width < 500,
          });
          if (c.reducedMotion) {
            await send("Emulation.setEmulatedMedia", {
              features: [{ name: "prefers-reduced-motion", value: "reduce" }],
            });
          }
          results.push({ op: "emulate", ok: true });
          break;
        }
        case "navigate": {
          await send("Page.navigate", { url: c.url });
          results.push({ op: "navigate", ok: true });
          break;
        }
        case "eval": {
          const v = await evalJs(c.expr, !!c.await);
          results.push({ op: "eval", value: v });
          break;
        }
        case "evalFile": {
          const expr = fs.readFileSync(c.path, "utf8");
          const v = await evalJs(expr, true);
          results.push({ op: "eval", value: v });
          break;
        }
        case "shot": {
          const r = await send("Page.captureScreenshot", { format: "png" });
          fs.writeFileSync(c.path, Buffer.from(r.data, "base64"));
          results.push({ op: "shot", ok: true, path: c.path });
          break;
        }
        case "shotClip": {
          const r = await send("Page.captureScreenshot", {
            format: "png",
            clip: { x: c.x, y: c.y, width: c.w, height: c.h, scale: c.scale || 1 },
            captureBeyondViewport: false,
          });
          fs.writeFileSync(c.path, Buffer.from(r.data, "base64"));
          results.push({ op: "shotClip", ok: true, path: c.path });
          break;
        }
        case "clickEval": {
          // expr must evaluate (awaitPromise) to [x, y] viewport coords, or null
          const pt = await evalJs(c.expr, true);
          if (!pt) throw new Error("clickEval: no point returned");
          await send("Input.dispatchMouseEvent", { type: "mousePressed", x: pt[0], y: pt[1], button: "left", clickCount: 1 });
          await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: pt[0], y: pt[1], button: "left", clickCount: 1 });
          results.push({ op: "clickEval", ok: true, at: pt });
          break;
        }
        case "move": {
          await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: c.x, y: c.y, button: "none" });
          results.push({ op: "move", ok: true });
          break;
        }
        case "click": {
          await send("Input.dispatchMouseEvent", { type: "mousePressed", x: c.x, y: c.y, button: "left", clickCount: 1 });
          await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: c.x, y: c.y, button: "left", clickCount: 1 });
          results.push({ op: "click", ok: true });
          break;
        }
        case "type": {
          // c.selector: CSS selector to focus; c.text: text to insert; c.enter: bool
          await evalJs(`document.querySelector(${JSON.stringify(c.selector)}).focus()`);
          if (c.text) await send("Input.insertText", { text: c.text });
          if (c.enter) {
            for (const type of ["rawKeyDown", "keyUp"]) {
              await send("Input.dispatchKeyEvent", { type, key: "Enter", code: "Enter", text: type === "rawKeyDown" ? "\r" : undefined, windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13 });
            }
          }
          results.push({ op: "type", ok: true });
          break;
        }
        case "sleep": {
          await new Promise((r) => setTimeout(r, c.ms));
          results.push({ op: "sleep", ok: true });
          break;
        }
        case "errors": {
          results.push({ op: "errors", ...JSON.parse(JSON.stringify(events)) });
          break;
        }
        case "close": {
          try { ws.close(); } catch {}
          try { chromeProc.kill("SIGTERM"); } catch {}
          results.push({ op: "close", ok: true });
          break;
        }
        default:
          throw new Error("unknown op " + c.op);
      }
    } catch (e) {
      results.push({ op: c.op, ok: false, error: String(e).slice(0, 500) });
    }
  }
  fs.writeFileSync(outFile, JSON.stringify(results, null, 1));
  try { chromeProc && chromeProc.kill("SIGTERM"); } catch {}
  process.exit(0);
}
main();
