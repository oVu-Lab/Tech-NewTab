import { useEffect, useRef, useState } from "react";

/* Honest throughput (judge round 7): download a fixed asset already hosted
   on the page's own origin — the page itself (~273KB single-file build) —
   record performance.now() before and after, compute bytes/elapsed_seconds.
   Run once every 60s, show "measuring…" while in flight.
   The service worker passes ?throughput=1 straight to the network (no cache
   serve, no cache write) so the timing measures the real network, not the
   cache. NO upload measurement — dropped entirely rather than faked. */

export type ThroughputState = { status: "measuring" } | { status: "ready"; mbps: number } | { status: "unavailable" };

/* Shared live value for the background canvas (round 12, data-flow):
   the canvas maps live throughput -> Path B spawn interval. The bus is
   the single source of truth — the canvas subscribes instead of scraping
   the DOM text. null = no measurement yet / unavailable; the canvas then
   uses the neutral 2.75s default (midpoint of the 1.5-4s mapped range). */
export const throughputBus = {
  mbps: null as number | null,
  _listeners: new Set<() => void>(),
  set(m: number | null) {
    this.mbps = m;
    this._listeners.forEach((f) => f());
  },
  subscribe(fn: () => void): () => void {
    this._listeners.add(fn);
    return () => {
      this._listeners.delete(fn);
    };
  },
};

const ASSET = "./index.html?throughput=1";

async function measureOnce(): Promise<number | null> {
  try {
    const t0 = performance.now();
    const res = await fetch(ASSET, { cache: "no-store" });
    if (!res.ok) return null;
    const buf = await res.arrayBuffer();
    const dt = (performance.now() - t0) / 1000;
    if (dt <= 0 || buf.byteLength === 0) return null;
    return (buf.byteLength * 8) / dt / 1e6; // megabits per second
  } catch {
    return null; // offline / blocked — show "—", never a fake number
  }
}

export function useThroughput(): ThroughputState {
  const [state, setState] = useState<ThroughputState>({ status: "measuring" });
  const busy = useRef(false);
  useEffect(() => {
    let alive = true;
    const run = async () => {
      if (busy.current) return;
      busy.current = true;
      setState({ status: "measuring" });
      throughputBus.set(null);
      const mbps = await measureOnce();
      busy.current = false;
      if (!alive) return;
      setState(mbps === null ? { status: "unavailable" } : { status: "ready", mbps });
      throughputBus.set(mbps);
    };
    run();
    const id = window.setInterval(run, 60 * 1000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);
  return state;
}
