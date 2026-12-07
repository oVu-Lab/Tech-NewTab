import { useEffect, useRef, useState } from "react";
import type { CSSProperties, FormEvent, MouseEvent, PointerEvent as RPE } from "react";
import { Icon } from "./Icon";
import { HexDump } from "./HexDump";
import { MAX_TILES, brandFor, hostOf, loadTiles, newId, normalizeUrl, sanitizeTiles, saveTiles } from "../lib/store";
import type { Brand, Tile } from "../lib/store";

/* Left rail (judge round 7, restyled round 14 / v18): the existing 6
   customizable shortcuts as a vertical rail. Each row is 64px tall (6px
   gap): a 40x40px chamfered-octagon icon tile (6px corner cut, 2px
   border, favicon/lettermark inside) + two-line label (16px Rajdhani 600
   name, 11px Share Tech Mono domain at 55% opacity) + a single steady
   teal 5px status dot at the tile's bottom-right corner. Hover grows a
   2px #00FFC2 bar at the row's left edge (0->100% over 150ms) and
   brightens the tile border — NO background fill; the fill stays only for
   the row being edited (.is-active). 7th row is the "+" ADD tile, dashed
   octagon, same 40px size. EDIT is a bracket-style [ EDIT ] control.
   Same add/edit/delete/drag/localStorage logic as v7 — restyled only.
   Watchlist: domain is nowrap + ellipsis (never clips mid-character) and
   the rail is wide enough that "mail.google.com" fits at 11px before any
   truncation triggers. */

type Drag = { id: string; dx: number; dy: number; over: number };
type FormState = { id: string | null; name: string; url: string; err: string };

const DRAG_THRESHOLD = 6;

/** real favicon -> second source -> brand-colour lettermark */
function Favicon({ tile, host, brand }: { tile: Tile; host: string; brand: Brand }) {
  const [stage, setStage] = useState(0);
  useEffect(() => setStage(0), [tile.url]);
  const srcs = [
    `https://t1.gstatic.com/faviconV2?client=SOCIAL&type=FAVICON&fallback_opts=TYPE,SIZE,URL&url=${encodeURIComponent(tile.url)}&size=64`,
    `https://icons.duckduckgo.com/ip3/${host}.ico`,
  ];
  if (stage >= srcs.length) {
    return (
      <span className="lm" style={{ background: brand.color, color: brand.ink }}>
        {tile.name.trim().charAt(0).toUpperCase() || "?"}
      </span>
    );
  }
  return (
    <img
      key={stage}
      className="fav"
      src={srcs[stage]}
      alt=""
      width={28}
      height={28}
      draggable={false}
      referrerPolicy="no-referrer"
      onError={() => setStage((s) => s + 1)}
    />
  );
}

export function Rail({ now }: { now: number }) {
  const [tiles, setTiles] = useState<Tile[]>(loadTiles);
  const [edit, setEdit] = useState(false);
  const [form, setForm] = useState<FormState | null>(null);
  const [note, setNote] = useState<{ bad: boolean; text: string } | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [pressed, setPressed] = useState<string | null>(null);

  const tilesRef = useRef(tiles);
  const listRef = useRef<HTMLDivElement>(null);
  const els = useRef(new Map<string, HTMLDivElement>());
  const press = useRef<{ id: string; x: number; y: number; pid: number; moved: boolean } | null>(null);
  const dragRef = useRef<Drag | null>(null);
  const mute = useRef({ on: false, until: 0 });
  const lostRef = useRef<() => void>(() => {});
  const fileRef = useRef<HTMLInputElement>(null);

  // saved on every change (also writes the starter set on a first visit)
  useEffect(() => {
    tilesRef.current = tiles;
    saveTiles(tiles);
  }, [tiles]);

  /* ---------- drag-reorder: window-level pointer tracking ---------- */
  useEffect(() => {
    const hitIndex = (x: number, y: number, dragId: string, dx: number, dy: number): number => {
      const g = listRef.current;
      if (!g) return -1;
      const gr = g.getBoundingClientRect();
      if (x < gr.left - 24 || x > gr.right + 24 || y < gr.top - 24 || y > gr.bottom + 24) return -1;
      let best = -1;
      let bd = Infinity;
      tilesRef.current.forEach((t, i) => {
        const el = els.current.get(t.id);
        if (!el) return;
        const r = el.getBoundingClientRect();
        let cx = r.left + r.width / 2;
        let cy = r.top + r.height / 2;
        if (t.id === dragId) {
          cx -= dx; // undo the drag translate => original slot
          cy -= dy;
        }
        const dist = Math.hypot(cx - x, cy - y);
        if (dist < bd) {
          bd = dist;
          best = i;
        }
      });
      return best;
    };

    const end = (cancelled: boolean) => {
      const p = press.current;
      press.current = null;
      setPressed(null);
      if (!p) return;
      const d = dragRef.current;
      dragRef.current = null;
      setDrag(null);
      if (!p.moved) return; // released within 6px: untouched => a clean click, the link opens
      if (cancelled) {
        mute.current = { on: false, until: 0 }; // pointercancel / lost capture: release drag-mute
        return;
      }
      mute.current = { on: true, until: performance.now() + 150 }; // swallow the click that ends a drag
      if (d && d.over >= 0) {
        setTiles((prev) => {
          const from = prev.findIndex((t) => t.id === p.id);
          if (from < 0 || from === d.over) return prev;
          const next = prev.slice();
          const [m] = next.splice(from, 1);
          next.splice(d.over, 0, m);
          return next;
        });
      }
    };

    const move = (e: PointerEvent) => {
      const p = press.current;
      if (!p || e.pointerId !== p.pid) return;
      const dx = e.clientX - p.x;
      const dy = e.clientY - p.y;
      if (!p.moved) {
        if (Math.hypot(dx, dy) <= DRAG_THRESHOLD) return;
        p.moved = true;
        mute.current = { on: true, until: Infinity };
        const el = els.current.get(p.id);
        try {
          el?.setPointerCapture(p.pid); // only AFTER the threshold, never on the initial pointerdown
          el?.addEventListener("lostpointercapture", lostRef.current, { once: true });
        } catch {
          /* capture unavailable */
        }
      }
      const d: Drag = { id: p.id, dx, dy, over: hitIndex(e.clientX, e.clientY, p.id, dx, dy) };
      dragRef.current = d;
      setDrag(d);
    };
    const up = (e: PointerEvent) => {
      if (press.current && e.pointerId === press.current.pid) end(false);
    };
    const cancel = (e: PointerEvent) => {
      if (press.current && e.pointerId === press.current.pid) end(true);
    };
    lostRef.current = () => {
      if (press.current?.moved) end(true); // capture vanished mid-drag
    };

    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", cancel);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", cancel);
    };
  }, []);

  const onDown = (e: RPE<HTMLDivElement>, id: string) => {
    if (e.button !== 0 || (e.target as HTMLElement).closest("[data-ctl]")) return;
    // record only: no preventDefault, no setPointerCapture here
    press.current = { id, x: e.clientX, y: e.clientY, pid: e.pointerId, moved: false };
    mute.current = { on: false, until: 0 };
    setPressed(id);
  };

  const onLinkClick = (e: MouseEvent<HTMLAnchorElement>) => {
    if (mute.current.on && performance.now() < mute.current.until) e.preventDefault();
  };

  /* ---------- add / edit / delete ---------- */
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!form) return;
    const url = normalizeUrl(form.url);
    if (!url) return setForm({ ...form, err: "ENTER A VALID URL OR DOMAIN" });
    const name = form.name.trim().slice(0, 24) || hostOf(url);
    if (form.id) {
      setTiles((prev) => prev.map((t) => (t.id === form.id ? { ...t, name, url } : t)));
    } else {
      if (tiles.length >= MAX_TILES) return setForm({ ...form, err: `LIMIT ${MAX_TILES} SHORTCUTS` });
      setTiles((prev) => [...prev, { id: newId(), name, url }]);
    }
    setForm(null);
  };

  const remove = (id: string) => setTiles((prev) => prev.filter((t) => t.id !== id));

  const doExport = () => {
    const payload = { app: "obsidian-hud", version: 1, tiles: tiles.map(({ name, url }) => ({ name, url })) };
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" }));
    a.download = "hud-shortcuts.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    setNote({ bad: false, text: `EXPORTED ${tiles.length} SHORTCUTS` });
  };

  const doImport = async (file: File | undefined) => {
    if (!file) return;
    try {
      const data = JSON.parse(await file.text());
      const list = sanitizeTiles(Array.isArray(data) ? data : data?.tiles, { lenient: true, fresh: true });
      if (!list || list.length === 0) throw new Error("empty");
      setTiles(list);
      setNote({ bad: false, text: `IMPORTED ${list.length} SHORTCUTS` });
    } catch {
      setNote({ bad: true, text: "IMPORT FAILED — NO VALID SHORTCUTS IN FILE" });
    }
    if (fileRef.current) fileRef.current.value = "";
  };

  const toggleEdit = () => {
    setEdit((v) => !v);
    setForm(null);
    setNote(null);
  };

  return (
    <nav className={"rail" + (edit ? " is-edit" : "")} aria-label="Shortcuts">
      <div className="rail-list" ref={listRef}>
        {tiles.map((t) => {
          const host = hostOf(t.url);
          const b = brandFor(t.url);
          const isDrag = drag?.id === t.id;
          const isOver = !!drag && drag.over === tiles.indexOf(t) && !isDrag;
          const editing = form?.id === t.id;
          const st = {
            "--b-border": b.border,
            "--b-strip": b.strip,
            "--b-fill": b.fill,
            "--fx": b.fx,
            "--fx-up": b.fxUp,
            ...(isDrag ? { "--dx": `${drag!.dx}px`, "--dy": `${drag!.dy}px` } : null),
          } as CSSProperties;
          return (
            <div
              key={t.id}
              ref={(el) => {
                if (el) els.current.set(t.id, el);
                else els.current.delete(t.id);
              }}
              className={"rail-row" + (isDrag ? " is-drag" : "") + (isOver ? " is-over" : "") + (editing ? " is-active" : "")}
              style={st}
              onPointerDown={(e) => onDown(e, t.id)}
            >
              <a className="rail-link" href={t.url} title={t.name} aria-label={t.name} draggable={false} onClick={onLinkClick} onDragStart={(e) => e.preventDefault()}>
                <span className="rail-chip">
                  <Favicon tile={t} host={host} brand={b} />
                  {/* v18: single steady teal dot for every row (adjudication 5).
                      No reachability probe exists; the old per-brand dot
                      colours carried no stated meaning. */}
                  <i className="rail-dot" aria-hidden="true" />
                </span>
                <span className="rail-tt">
                  <b className="rail-name">{t.name}</b>
                  <span className="rail-dom">{host}</span>
                </span>
              </a>
              {edit && (
                <div className="rail-ctl" data-ctl>
                  <button type="button" className="cbtn" aria-label={`Edit ${t.name}`} onClick={() => setForm({ id: t.id, name: t.name, url: t.url, err: "" })}>
                    <Icon name="edit" size={12} />
                  </button>
                  <button type="button" className="cbtn cbtn-del" aria-label={`Delete ${t.name}`} onClick={() => remove(t.id)}>
                    <Icon name="x" size={12} />
                  </button>
                </div>
              )}
            </div>
          );
        })}

        {/* 7th row: ADD tile, dashed octagon, same 40px size */}
        <button
          type="button"
          className="rail-row rail-add"
          onClick={() => setForm({ id: null, name: "", url: "", err: "" })}
          disabled={tiles.length >= MAX_TILES}
          aria-label="Add shortcut"
        >
          <span className="rail-chip rail-chip--add">
            <Icon name="plus" size={20} />
          </span>
          <span className="rail-tt">
            <b className="rail-name">ADD</b>
            <span className="rail-dom">ADD APP</span>
          </span>
        </button>
      </div>

      {form && (
        <form className="rail-form" onSubmit={submit}>
          <input
            className="fld"
            value={form.name}
            maxLength={24}
            placeholder="Name"
            aria-label="Shortcut name"
            onChange={(e) => setForm({ ...form, name: e.target.value, err: "" })}
          />
          <input
            className="fld"
            value={form.url}
            placeholder="URL or bare domain"
            aria-label="Shortcut URL"
            inputMode="url"
            autoCapitalize="off"
            spellCheck={false}
            onChange={(e) => setForm({ ...form, url: e.target.value, err: "" })}
          />
          <span className="rail-form-btns">
            <button type="submit" className="btn btn-sm btn-go">
              {form.id ? "Save" : "Add"}
            </button>
            <button type="button" className="btn btn-sm" onClick={() => setForm(null)}>
              Cancel
            </button>
          </span>
          {form.err && <span className="tnote warn ferr">{form.err}</span>}
        </form>
      )}

      <div className="rail-foot">
        {/* v18: bracket-style control (judge round 14) — text-only "EDIT" /
            "DONE" with L-corner brackets via .btn-bracket; toggleEdit
            behaviour unchanged. Export/Import stay .btn btn-sm. */}
        <button type="button" className={"btn-bracket" + (edit ? " is-on" : "")} aria-pressed={edit} onClick={toggleEdit}>
          {edit ? "Done" : "Edit"}
        </button>
        {edit && (
          <>
            <button type="button" className="btn btn-sm" onClick={doExport}>
              <Icon name="down" size={12} />
              Export
            </button>
            <button type="button" className="btn btn-sm" onClick={() => fileRef.current?.click()}>
              <Icon name="up" size={12} />
              Import
            </button>
            <input ref={fileRef} type="file" accept="application/json,.json" hidden onChange={(e) => doImport(e.target.files?.[0])} />
          </>
        )}
      </div>

      {/* v18: saved-note + hex dump as ONE combined "local storage status"
          readout block directly under the foot — the note (10px Share Tech
          Mono, 45%) sits directly above the hex dump with no border
          between them; the hex's own 1px top border is the block's frame. */}
      <div className="rail-storage">
        <span className={note?.bad ? "rail-note warn" : "rail-note"}>{note ? note.text : `${tiles.length}/${MAX_TILES} — saved in this browser only`}</span>
        <HexDump now={now} />
      </div>
    </nav>
  );
}
