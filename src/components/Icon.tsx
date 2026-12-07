const PATHS: Record<string, string> = {
  edit: "M4 20l1-5L16 4l4 4L9 19z M14 6l4 4",
  x: "M5 5l14 14 M19 5L5 19",
  plus: "M12 4v16 M4 12h16",
  down: "M12 4v12 M6 11l6 6 6-6 M5 20h14",
  up: "M12 20V8 M6 13l6-6 6 6 M5 4h14",
  go: "M4 12h15 M13 6l6 6-6 6",
  check: "M4 12l5 6L20 6",
};

/** Angular line icon. Stroke is CSS px (non-scaling): 1.5px at weight 400 -> 2.5px at weight 700 (--sw). */
export function Icon({ name, size = 14 }: { name: keyof typeof PATHS; size?: number }) {
  return (
    <svg className="ico" width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}
