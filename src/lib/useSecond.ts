import { useEffect, useState } from "react";

/** Wall-clock ms, re-rendered exactly on each whole second of the visitor's system clock. */
export function useSecond(): number {
  const [t, setT] = useState(() => Date.now());
  useEffect(() => {
    let id = 0;
    const next = () => 1000 - (Date.now() % 1000) + 6;
    const tick = () => {
      setT(Date.now());
      id = window.setTimeout(tick, next());
    };
    id = window.setTimeout(tick, next());
    const wake = () => setT(Date.now());
    document.addEventListener("visibilitychange", wake);
    return () => {
      window.clearTimeout(id);
      document.removeEventListener("visibilitychange", wake);
    };
  }, []);
  return t;
}
