#!/usr/bin/env python3
"""Build dist/index.hardened.html for v19.

v19 change vs v18_harden.py: none (same construction-B method; only the
old-hardened input moves v17 -> v18).

v18 change vs v17_harden.py: extract_h2_h3 no longer hardcodes the v16
React identifier ("w") when finding the EB class line — v17's hardened
file uses "K" (identifiers shift every source change). The EB line is now
found by regex "class EB extends <id>.Component{". adapt_h2_identifiers
already derives all identifiers from the old H2 block itself.

Method: construction B ONLY (fresh hardening from the new plain build).
Construction A (delta on the old hardened file, as in v14) is INFEASIBLE
for v15: the v15 source change re-minifies the whole bundle with
different short identifiers (React internals A->M, D->U, jsx runtime
v->g, createRoot $h->Im, App Py->ov, ...), so the v16->v17 plain delta
is thousands of chunk ops of pure rename churn, not a source delta.
Applying that delta to the old hardened file cannot be done reliably.

Construction B applies the three hardening edits, taken verbatim from
the v16 hardened file, to the NEW plain dist/index.html:
  H1  <script type="module" crossorigin>  ->  <script>
      (module -> classic script)
  H2  mount tail (createRoot(...).render(...); SW register ...) ->
      EB error-boundary class + __hudBooted/__hudBoot/__hudTryBoot +
      DOMContentLoaded/pageshow/visibilitychange retries + 30s polling
      + try/catch-guarded SW registration
      (bundle identifiers inside the H2 block are DERIVED from the new
      plain file's mount tail — the minifier renames them on every
      source change, e.g. App ov -> rv across two v15 builds)
  H3  <div id="root"></div> -> <div id="root">HUD · STARTING</div>
      + 12s watchdog script (HUD · FAILED TO START + RELOAD)

Proof (byte-for-byte, no trust in the delta):
  reverse-apply check: inverting H1/H2/H3 on the hardened output must
  reproduce the new plain dist byte-for-byte.
  node --check on the extracted <script> bodies of both plain and
  hardened files.

Usage: python3 v19_harden.py --plain dist/index.html \
         --old-hardened ~/workspace/v18-space-hardened/index.html \
         --out dist/index.hardened.html
"""
import argparse
import re
import subprocess
import sys
import tempfile
import os


def extract_h2_h3(old_hardened: str):
    lines = old_hardened.split("\n")
    # H2: the EB class line through the line ending "}catch(e){}</script>"
    i0 = next(i for i, l in enumerate(lines) if re.match(r"class EB extends [A-Za-z_$][\w$]*\.Component\{", l))
    i1 = next(i for i, l in enumerate(lines) if l.endswith("}catch(e){}</script>"))
    assert lines[i0 + 1] == "window.__hudBooted=false;", lines[i0 + 1]
    assert lines[i0 + 2].startswith("function __hudBoot(){"), lines[i0 + 2][:60]
    h2_block = "\n".join(lines[i0:i1 + 1])
    # H3: root div + watchdog script (find by anchors)
    ri = next(i for i, l in enumerate(lines) if l.strip() == '<div id="root">HUD · STARTING</div>')
    assert lines[ri + 1].strip() == "<script>", lines[ri + 1]
    assert lines[ri + 3].strip() == "</script>", lines[ri + 3]
    h3_block = lines[ri].lstrip() + "\n" + "\n".join(lines[ri + 1:ri + 4])
    return h2_block, h3_block


def adapt_h2_identifiers(h2_block: str, tail: str) -> str:
    """Old bundle identifiers -> current bundle identifiers, token-wise,
    inside the H2 block only. The SOURCE identifiers are DERIVED from the
    old H2 block's own __hudBoot line (they shift with every source
    change — v14 used $h/v/Py/w, v16 uses Im/g/rv/w — so hardcoding the
    v14 set broke the v17 build). The CURRENT identifiers are derived
    from the new plain file's mount tail."""
    m_src = re.search(
        r"([A-Za-z_$][\w$]*)\.createRoot\(r\)\.render\("
        r"([A-Za-z_$][\w$]*)\.jsx\(([A-Za-z_$][\w$]*)\.StrictMode,\{children:\2\.jsx\(EB,\{children:\2\.jsx\(([A-Za-z_$][\w$]*),\{\}\)\}\)\}\)\);",
        h2_block,
    )
    assert m_src, f"could not parse source H2 identifiers: {h2_block[:300]!r}"
    root_src, jsx_src, react_src, app_src = m_src.groups()
    print(f"source H2 identifiers: createRoot={root_src} jsx={jsx_src} react={react_src} App={app_src}")
    m = re.search(
        r"([A-Za-z_$][\w$]*)\.createRoot\(document\.getElementById\(\"root\"\)\)\.render\("
        r"([A-Za-z_$][\w$]*)\.jsx\(([A-Za-z_$][\w$]*)\.StrictMode,\{children:\2\.jsx\(([A-Za-z_$][\w$]*),\{\}\)\}\)\);",
        tail,
    )
    assert m, f"could not parse mount tail identifiers: {tail[:160]!r}"
    root_ns, jsx_ns, react_ns, app = m.groups()
    print(f"bundle identifiers: createRoot={root_ns} jsx={jsx_ns} react={react_ns} App={app}")
    out = h2_block
    # sanity: the only bundle identifiers in the block are these four
    assert f"{root_src}.createRoot" in out and f"{jsx_src}.jsx" in out and f"{app_src}" in out and f"{react_src}.Component" in out
    out = re.sub(rf"\b{re.escape(root_src)}\b", root_ns, out)
    out = re.sub(rf"\b{re.escape(jsx_src)}\.jsxs\b", f"{jsx_ns}.jsxs", out)
    out = re.sub(rf"\b{re.escape(jsx_src)}\.jsx\b", f"{jsx_ns}.jsx", out)
    out = re.sub(rf"\b{re.escape(app_src)}\b", app, out)
    if react_ns != react_src:
        out = re.sub(rf"\b{re.escape(react_src)}\.Component\b", f"{react_ns}.Component", out)
        out = re.sub(rf"\b{re.escape(react_src)}\.StrictMode\b", f"{react_ns}.StrictMode", out)
    # Only identifiers that actually CHANGED must be absent afterwards —
    # v18 reuses ly/v/pv from v17 (only the React id K -> k changed), so
    # an unconditional "v.jsx not in out" assert fails on a no-op rename.
    if root_src != root_ns:
        assert f"{root_src}.createRoot" not in out
    if jsx_src != jsx_ns:
        assert f"{jsx_src}.jsx" not in out and f"{jsx_src}.jsxs" not in out
    if app_src != app:
        assert f"{app_src}" not in out
    if react_ns != react_src:
        assert f"{react_src}.Component" not in out and f"{react_src}.StrictMode" not in out
    assert f"{jsx_ns}.jsx({react_ns}.StrictMode" in out and f"{jsx_ns}.jsx({app},{{}})" in out
    return out


def mount_tail(plain: str) -> str:
    m = re.search(r"[A-Za-z_$][\w$]*\.createRoot\(document\.getElementById\(\"root\"\)\)\.render\(.*?</script>", plain, re.DOTALL)
    assert m, "mount tail not found"
    return m.group(0)


def extract_script_body(html: str) -> str:
    # the bundle script: the <script> (module or classic) whose body contains createRoot
    for m in re.finditer(r"<script(?: [^>]*)?>(.*?)</script>", html, re.DOTALL):
        if "createRoot" in m.group(1):
            return m.group(1)
    raise AssertionError("bundle script not found")


def node_check(name: str, code: str) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(code)
        path = f.name
    try:
        r = subprocess.run(["node", "--check", path], capture_output=True, text=True)
        print(f"node --check {name}: rc={r.returncode} {r.stderr.strip()[:200]}")
        assert r.returncode == 0, r.stderr
    finally:
        os.unlink(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plain", required=True)
    ap.add_argument("--old-hardened", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    new_plain = open(args.plain).read()
    old_hardened = open(args.old_hardened).read()

    h2_v14, h3_block = extract_h2_h3(old_hardened)
    print(f"H2 block (old): {len(h2_v14)} chars, {h2_v14.count(chr(10))+1} lines")
    print(f"H3 block: {len(h3_block)} chars, {h3_block.count(chr(10))+1} lines")

    tail = mount_tail(new_plain)
    print(f"mount tail ({len(tail)} chars): {tail[:120]!r} ...")
    h2_block = adapt_h2_identifiers(h2_v14, tail)
    print(f"H2 block (current ids): {len(h2_block)} chars")

    # ---- construction B ----
    out = new_plain
    old_tag = '<script type="module" crossorigin>'
    assert out.count(old_tag) == 1, f"H1 tag count {out.count(old_tag)}"
    out = out.replace(old_tag, "<script>", 1)
    assert out.count(tail) == 1, f"H2 tail count {out.count(tail)}"
    out = out.replace(tail, "\n" + h2_block, 1)
    old_root = '<div id="root"></div>'
    assert out.count(old_root) == 1, f"H3 root count {out.count(old_root)}"
    out = out.replace(old_root, h3_block, 1)

    # ---- reverse-apply check: hardened -> plain byte-for-byte ----
    rev = out
    rev = rev.replace("<script>", '<script type="module" crossorigin>', 1)
    assert rev.count("\n" + h2_block) == 1
    rev = rev.replace("\n" + h2_block, tail, 1)
    assert rev.count(h3_block) == 1
    rev = rev.replace(h3_block, '<div id="root"></div>', 1)
    print(f"reverse-apply == new plain: {rev == new_plain}")
    assert rev == new_plain, "reverse-apply mismatch"

    # ---- node --check both scripts ----
    node_check("plain bundle", extract_script_body(new_plain))
    node_check("hardened bundle", extract_script_body(out))

    open(args.out, "w").write(out)
    print(f"wrote {args.out} ({len(out)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
