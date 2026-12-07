#!/usr/bin/env python3
"""Build dist/index.hardened.html for v14 by TWO independent constructions
that must agree byte-for-byte.

Construction B (fresh hardening): apply the three hardening edits, taken
verbatim from the v13 hardened file, to the NEW plain dist/index.html:
  H1  <script type="module" crossorigin>  ->  <script>
      (module -> classic script)
  H2  mount tail (createRoot(...).render(...); SW register ...) ->
      EB error-boundary class + __hudBooted/__hudBoot/__hudTryBoot +
      DOMContentLoaded/pageshow/visibilitychange retries + 30s polling
      + try/catch-guarded SW registration
  H3  <div id="root"></div> -> <div id="root">HUD · STARTING</div>
      + 12s watchdog script (HUD · FAILED TO START + RELOAD)

Construction A (delta on old hardened): take the v13 hardened file and
apply ONLY the v13-plain -> v14-plain source delta, derived by chunked
diff (difflib on ;-split chunks):
  D1  ly=900, -> ly=300,        (SPAWN_MS 900 -> 300)
  D2  insert .shrink{flex-shrink:1} after .table{display:table}
      (dead Tailwind utility emitted by the v14 build; no element uses
      class "shrink"; build is deterministic, verified by rebuild md5)

Reverse-apply check: inverting H1/H2/H3 on the hardened output must
reproduce the new plain dist byte-for-byte.

Usage: python3 v14_harden.py --plain dist/index.html \
         --old-hardened /tmp/v14work/hardened-v13.html \
         --old-plain /tmp/v14work/plain-v13.html \
         --out dist/index.hardened.html
"""
import argparse
import difflib
import re
import sys

MOUNT_TAIL = (
    '$h.createRoot(document.getElementById("root"))'
    '.render(v.jsx(w.StrictMode,{children:v.jsx(Py,{})}));'
    '"serviceWorker"in navigator&&(location.protocol==="https:"'
    '||location.hostname==="localhost")&&window.addEventListener("load",'
    '()=>{navigator.serviceWorker.register("./sw.js").catch(()=>{})});'
    '</script>'
)


def chunks(s):
    return re.split(r"(?<=[;{}])", s)


def derive_delta(old_plain: str, new_plain: str):
    """Return list of (old_chunk, new_chunk) replacements + inserts."""
    co, cn = chunks(old_plain), chunks(new_plain)
    sm = difflib.SequenceMatcher(None, co, cn, autojunk=False)
    ops = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        ops.append((tag, "".join(co[i1:i2]), "".join(cn[j1:j2])))
    return ops


def extract_hardening_blocks(old_hardened: str):
    """Pull the H2 and H3 replacement blocks verbatim from v13 hardened."""
    lines = old_hardened.split("\n")
    # H2: lines 28..35 (0-indexed) — EB class + boot code, ending with </script>
    assert lines[29] == "window.__hudBooted=false;", lines[29]
    assert lines[28].startswith("class EB extends w.Component{"), lines[28][:60]
    assert lines[35].endswith("}catch(e){}</script>"), lines[35][-40:]
    h2_block = "\n".join(lines[28:36])
    # H3: root div + watchdog script (find by anchors). The first line is
    # stored WITHOUT its leading indent: construction B replaces only the
    # "<div id="root"></div>" text inside the plain line, which already
    # carries the 4-space indent.
    ri = next(i for i, l in enumerate(lines) if l.strip() == '<div id="root">HUD · STARTING</div>')
    assert lines[ri + 1].strip() == "<script>", lines[ri + 1]
    assert lines[ri + 3].strip() == "</script>", lines[ri + 3]
    h3_block = lines[ri].lstrip() + "\n" + "\n".join(lines[ri + 1:ri + 4])
    return h2_block, h3_block


def construction_b(new_plain: str, h2_block: str, h3_block: str) -> str:
    out = new_plain
    # H1: module -> classic (first script tag only)
    old_tag = '<script type="module" crossorigin>'
    assert out.count(old_tag) == 1, f"H1 tag count {out.count(old_tag)}"
    out = out.replace(old_tag, "<script>", 1)
    # H2: mount tail -> EB + boot block. The replacement begins with a
    # newline: in the v13 hardened file the bundle line ends right before
    # "$h.createRoot" and the EB class starts on the NEXT line.
    assert out.count(MOUNT_TAIL) == 1, f"H2 tail count {out.count(MOUNT_TAIL)}"
    out = out.replace(MOUNT_TAIL, "\n" + h2_block, 1)
    # H3: root div -> placeholder + watchdog
    old_root = '<div id="root"></div>'
    assert out.count(old_root) == 1, f"H3 root count {out.count(old_root)}"
    out = out.replace(old_root, h3_block, 1)
    return out


def construction_a(old_hardened: str, ops) -> str:
    out = old_hardened
    for tag, old_c, new_c in ops:
        if tag == "replace":
            assert out.count(old_c) == 1, f"A replace not unique: {old_c[:80]!r} x{out.count(old_c)}"
            out = out.replace(old_c, new_c, 1)
        elif tag == "insert":
            # new_c is inserted text; find its anchor from the new plain:
            # the chunk after the insert point in the new plain is the anchor.
            raise AssertionError("insert ops handled by caller with anchor")
        else:
            raise AssertionError(f"unexpected op {tag}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plain", required=True)
    ap.add_argument("--old-hardened", required=True)
    ap.add_argument("--old-plain", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    new_plain = open(args.plain).read()
    old_plain = open(args.old_plain).read()
    old_hardened = open(args.old_hardened).read()

    ops = derive_delta(old_plain, new_plain)
    print("delta ops:")
    for tag, o, n in ops:
        print(f"  {tag}: {o[:100]!r} -> {n[:100]!r}")
    assert len(ops) == 2, ops

    h2_block, h3_block = extract_hardening_blocks(old_hardened)
    print(f"H2 block: {len(h2_block)} chars, {h2_block.count(chr(10))+1} lines")
    print(f"H3 block: {len(h3_block)} chars, {h3_block.count(chr(10))+1} lines")

    b = construction_b(new_plain, h2_block, h3_block)

    # Construction A: apply delta ops to old hardened. The insert op needs
    # its anchor: in the new plain, the chunk following the inserted text.
    a = old_hardened
    cn = chunks(new_plain)
    # locate insert position in new plain chunks
    co = chunks(old_plain)
    sm = difflib.SequenceMatcher(None, co, cn, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if tag == "replace":
            old_c, new_c = "".join(co[i1:i2]), "".join(cn[j1:j2])
            assert a.count(old_c) == 1, f"A replace not unique: {old_c[:80]!r}"
            a = a.replace(old_c, new_c, 1)
        elif tag == "insert":
            ins = "".join(cn[j1:j2])
            anchor = cn[j2]  # chunk immediately after the insert
            assert a.count(anchor) == 1, f"A insert anchor not unique: {anchor[:80]!r}"
            a = a.replace(anchor, ins + anchor, 1)
        else:
            raise AssertionError(tag)

    print(f"A bytes: {len(a)}  B bytes: {len(b)}  agree: {a == b}")
    if a != b:
        # locate first difference
        n = 0
        while n < min(len(a), len(b)) and a[n] == b[n]:
            n += 1
        print("first diff at", n)
        print("A:", repr(a[n - 80:n + 200]))
        print("B:", repr(b[n - 80:n + 200]))
        sys.exit(1)

    # Reverse-apply check: hardened -> plain byte-for-byte
    rev = b
    rev = rev.replace("<script>", '<script type="module" crossorigin>', 1)
    assert rev.count("\n" + h2_block) == 1
    rev = rev.replace("\n" + h2_block, MOUNT_TAIL, 1)
    assert rev.count(h3_block) == 1
    rev = rev.replace(h3_block, '<div id="root"></div>', 1)
    print(f"reverse-apply == new plain: {rev == new_plain}")
    assert rev == new_plain, "reverse-apply mismatch"

    open(args.out, "w").write(b)
    print(f"wrote {args.out} ({len(b)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
