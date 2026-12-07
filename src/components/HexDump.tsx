/* Bottom-left hex (judge round 7): REAL epoch hex, never decorative fake
   hex. Four lines — the current epoch second and the three before it,
   Math.floor(Date.now()/1000).toString(16).toUpperCase(), updating once per
   second. 10px monospace, 40% opacity. */

export function HexDump({ now }: { now: number }) {
  const lines = [0, 1, 2, 3].map((i) =>
    Math.floor((now - i * 1000) / 1000)
      .toString(16)
      .toUpperCase()
      .padStart(8, "0")
  );
  return (
    <div className="hexdump" aria-hidden="true">
      {lines.map((l, i) => (
        <div key={i} className="hex-line">
          {l}
        </div>
      ))}
    </div>
  );
}
