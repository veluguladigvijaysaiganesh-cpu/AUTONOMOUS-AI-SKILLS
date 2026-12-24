#!/usr/bin/env python3
"""Static workspace file/dependency index and change tracker in .aas/aas.db."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

IGNORE_DIRS = {".git", ".aas", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".pytest_cache"}
PY_EXTS = {".py"}
JS_TS_EXTS = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}
JS_IMPORT_RE = re.compile(
    r"""(?:import\s+(?:[\s\S]*?\s+from\s+)?|export\s+[\s\S]*?\s+from\s+|require\s*\(\s*)['"]([^'"]+)['"]"""
)
STATIC_NOTE = "Static graph only: dynamic imports and configuration-driven wiring may be missed."


def resolve_inside_workspace(target: str | Path, workspace: str | Path) -> Path:
    root = Path(workspace).expanduser().resolve()
    p = Path(target)
    if not p.is_absolute():
        p = root / p
    resolved = p.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"path resolves outside workspace: {target}") from exc
    return resolved


def rel_posix(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_tables(cx: sqlite3.Connection) -> None:
    cx.executescript("""
    CREATE TABLE IF NOT EXISTS files (
        path TEXT PRIMARY KEY,
        hash TEXT NOT NULL,
        language TEXT NOT NULL,
        purpose TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS deps (
        id INTEGER PRIMARY KEY,
        source TEXT NOT NULL,
        target TEXT NOT NULL,
        kind TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS deps_source_idx ON deps(source);
    CREATE INDEX IF NOT EXISTS deps_target_idx ON deps(target);
    CREATE TABLE IF NOT EXISTS changes (
        id INTEGER PRIMARY KEY,
        step TEXT NOT NULL,
        path TEXT NOT NULL,
        hash_before TEXT NOT NULL,
        hash_after TEXT NOT NULL,
        summary TEXT NOT NULL
    );
    """)


def connect_db(workspace: str | Path) -> sqlite3.Connection:
    root = Path(workspace).expanduser().resolve()
    db_path = resolve_inside_workspace(root / ".aas" / "aas.db", root)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    cx = sqlite3.connect(db_path)
    cx.row_factory = sqlite3.Row
    ensure_tables(cx)
    return cx


def detect_language(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in PY_EXTS:
        return "python"
    if ext in {".ts", ".tsx"}:
        return "typescript"
    if ext in {".js", ".jsx", ".mjs", ".cjs"}:
        return "javascript"
    if ext in {".md", ".txt"}:
        return "markdown"
    if ext in {".json", ".yaml", ".yml", ".toml"}:
        return "config"
    return ext.lstrip(".") or "other"


def infer_purpose(path: Path, rel: str) -> str:
    name = path.name.lower()
    if "test" in rel.lower().split("/") or name.startswith("test_") or ".test." in name or ".spec." in name:
        return "test"
    return "source"


def resolve_py_import(mod: str, source_rel: str, all_files: set[str]) -> str | None:
    parts = mod.split(".")
    candidates = [
        "/".join(parts) + ".py",
        "/".join(parts) + "/__init__.py",
    ]
    parent = Path(source_rel).parent.as_posix()
    if parent and parent != ".":
        candidates.extend([
            f"{parent}/{'/'.join(parts)}.py",
            f"{parent}/{'/'.join(parts)}/__init__.py",
        ])
    for cand in candidates:
        if cand in all_files:
            return cand
    return None


def resolve_js_import(spec: str, source_rel: str, all_files: set[str]) -> str | None:
    if not spec.startswith("."):
        return None
    base = (Path(source_rel).parent / spec).as_posix()
    norm = os.path.normpath(base).replace("\\", "/")
    if norm in all_files:
        return norm
    for ext in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"):
        if f"{norm}{ext}" in all_files:
            return f"{norm}{ext}"
        if f"{norm}/index{ext}" in all_files:
            return f"{norm}/index{ext}"
    return None


def extract_deps(path: Path, rel: str, lang: str, all_files: set[str]) -> list[tuple[str, str, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    deps: list[tuple[str, str, str]] = []
    if lang == "python":
        try:
            tree = ast.parse(text, filename=rel)
        except SyntaxError:
            return deps
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = resolve_py_import(alias.name, rel, all_files) or alias.name
                    deps.append((rel, target, "import"))
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    target = resolve_py_import(node.module, rel, all_files) or node.module
                    deps.append((rel, target, "from_import"))
                for alias in node.names:
                    if node.module:
                        sub = f"{node.module}.{alias.name}"
                        resolved = resolve_py_import(sub, rel, all_files)
                        if resolved:
                            deps.append((rel, resolved, "from_import"))
    elif lang in ("javascript", "typescript"):
        for match in JS_IMPORT_RE.finditer(text):
            spec = match.group(1)
            target = resolve_js_import(spec, rel, all_files) or spec
            deps.append((rel, target, "import"))
    return deps


def scan_workspace(workspace: str | Path) -> dict:
    root = Path(workspace).expanduser().resolve()
    disk_files: list[tuple[Path, str]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for fname in filenames:
            p = Path(dirpath) / fname
            disk_files.append((p, rel_posix(p, root)))

    all_rels = {rel for _, rel in disk_files}
    with connect_db(root) as cx:
        cx.execute("DELETE FROM files")
        cx.execute("DELETE FROM deps")
        for p, rel in disk_files:
            lang = detect_language(p)
            h = file_hash(p)
            purpose = infer_purpose(p, rel)
            cx.execute(
                "INSERT INTO files(path, hash, language, purpose) VALUES(?,?,?,?)",
                (rel, h, lang, purpose),
            )
            for src, tgt, kind in extract_deps(p, rel, lang, all_rels):
                cx.execute(
                    "INSERT INTO deps(source, target, kind) VALUES(?,?,?)",
                    (src, tgt, kind),
                )
        dep_count = cx.execute("SELECT COUNT(*) FROM deps").fetchone()[0]
    return {"scanned": len(disk_files), "deps": dep_count, "note": STATIC_NOTE}


def find_impact(workspace: str | Path, target: str) -> dict:
    root = Path(workspace).expanduser().resolve()
    target_norm = target.replace("\\", "/")
    if Path(target).is_absolute():
        target_norm = rel_posix(resolve_inside_workspace(target, root), root)

    with connect_db(root) as cx:
        all_files = {r["path"]: dict(r) for r in cx.execute("SELECT * FROM files").fetchall()}
        all_deps = cx.execute("SELECT source, target, kind FROM deps").fetchall()

    dependents_of: dict[str, set[str]] = {}
    for row in all_deps:
        dependents_of.setdefault(row["target"], set()).add(row["source"])

    direct_dependents: set[str] = set()
    if target_norm in all_files:
        queue = [target_norm]
        seen = {target_norm}
        while queue:
            cur = queue.pop()
            for src in dependents_of.get(cur, ()):
                if src not in seen:
                    seen.add(src)
                    direct_dependents.add(src)
                    queue.append(src)
    else:
        # Symbol/function name lookup across indexed workspace files
        pattern = re.compile(rf"\b{re.escape(target)}\b")
        for rel in all_files:
            p = root / rel
            if p.is_file() and pattern.search(p.read_text(encoding="utf-8", errors="replace")):
                direct_dependents.add(rel)
                direct_dependents.update(dependents_of.get(rel, ()))

    dependents = sorted(f for f in direct_dependents if all_files.get(f, {}).get("purpose") != "test")
    tests = sorted(f for f in direct_dependents if all_files.get(f, {}).get("purpose") == "test")
    return {"target": target_norm, "dependents": dependents, "tests": tests, "note": STATIC_NOTE}


def find_changed(workspace: str | Path) -> dict:
    root = Path(workspace).expanduser().resolve()
    with connect_db(root) as cx:
        indexed = {r["path"]: r["hash"] for r in cx.execute("SELECT path, hash FROM files").fetchall()}
        row = cx.execute(
            "SELECT file_hashes FROM checkpoints WHERE stage LIKE 'review%' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    last_review = json.loads(row["file_hashes"]) if row else {}
    # Normalize keys in last_review to relative posix paths if absolute
    baseline: dict[str, str] = {}
    for k, v in last_review.items():
        try:
            baseline[rel_posix(Path(k), root)] = v
        except ValueError:
            baseline[k] = v

    disk_hashes: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for fname in filenames:
            p = Path(dirpath) / fname
            disk_hashes[rel_posix(p, root)] = file_hash(p)

    # Reference = last full index, overridden by the last review checkpoint's hashes.
    # (Checkpoints usually hash only the files touched, so they must not be the sole baseline.)
    ref = {**indexed, **baseline}
    changed = sorted(p for p, h in disk_hashes.items() if p in ref and ref[p] != h)
    added = sorted(p for p in disk_hashes if p not in ref)
    deleted = sorted(p for p in ref if p not in disk_hashes)
    stale = sorted(p for p, h in disk_hashes.items() if p in indexed and indexed[p] != h)
    return {"changed": changed, "added": added, "deleted": deleted, "stale_index": stale, "note": STATIC_NOTE}


def record_change(
    workspace: str | Path, step: str, path: str, hash_before: str, hash_after: str, summary: str
) -> dict:
    root = Path(workspace).expanduser().resolve()
    resolved = resolve_inside_workspace(path, root)
    rel = rel_posix(resolved, root)
    with connect_db(root) as cx:
        cx.execute(
            "INSERT INTO changes(step, path, hash_before, hash_after, summary) VALUES(?,?,?,?,?)",
            (step, rel, hash_before, hash_after, summary),
        )
    return {"recorded": True, "step": step, "path": rel}


def write_context(workspace: str | Path, body: str) -> dict:
    root = Path(workspace).expanduser().resolve()
    ctx_path = resolve_inside_workspace(root / ".aas" / "context.md", root)
    ctx_path.parent.mkdir(parents=True, exist_ok=True)
    clean_body = re.sub(r"\n?<!--\s*context-hash:\s*[a-f0-9]+\s*-->\s*$", "", body.strip())
    h = hashlib.sha256(clean_body.encode("utf-8")).hexdigest()
    ctx_path.write_text(f"{clean_body}\n<!-- context-hash: {h} -->\n", encoding="utf-8")
    return {"written": True, "hash": h, "path": rel_posix(ctx_path, root)}


def verify_context(workspace: str | Path) -> dict:
    root = Path(workspace).expanduser().resolve()
    ctx_path = root / ".aas" / "context.md"
    if not ctx_path.exists():
        return {"valid": False, "stale": True, "reason": "missing context.md"}
    raw = ctx_path.read_text(encoding="utf-8")
    m = re.search(r"<!--\s*context-hash:\s*([a-f0-9]+)\s*-->", raw)
    if not m:
        return {"valid": False, "stale": True, "reason": "missing context-hash"}
    recorded = m.group(1)
    clean_body = re.sub(r"\n?<!--\s*context-hash:\s*[a-f0-9]+\s*-->\s*$", "", raw.strip())
    actual = hashlib.sha256(clean_body.encode("utf-8")).hexdigest()
    return {"valid": recorded == actual, "stale": recorded != actual, "recorded": recorded, "actual": actual}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    s_scan = sub.add_parser("scan")
    s_scan.add_argument("--workspace", required=True)

    s_imp = sub.add_parser("impact")
    s_imp.add_argument("--workspace", required=True)
    s_imp.add_argument("--target", required=True)

    s_chg = sub.add_parser("changed")
    s_chg.add_argument("--workspace", required=True)

    s_rec = sub.add_parser("record-change")
    s_rec.add_argument("--workspace", required=True)
    s_rec.add_argument("--step", required=True)
    s_rec.add_argument("--path", required=True)
    s_rec.add_argument("--hash-before", default="")
    s_rec.add_argument("--hash-after", default="")
    s_rec.add_argument("--summary", required=True)

    s_cw = sub.add_parser("context-write")
    s_cw.add_argument("--workspace", required=True)
    s_cw.add_argument("--body-file", required=True, help="draft context markdown inside the workspace")

    s_cv = sub.add_parser("context-verify")
    s_cv.add_argument("--workspace", required=True)
    return p


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "scan":
            out = scan_workspace(args.workspace)
        elif args.command == "impact":
            out = find_impact(args.workspace, args.target)
        elif args.command == "changed":
            out = find_changed(args.workspace)
        elif args.command == "record-change":
            out = record_change(
                args.workspace, args.step, args.path, args.hash_before, args.hash_after, args.summary
            )
        elif args.command == "context-write":
            body_path = resolve_inside_workspace(args.body_file, args.workspace)
            out = write_context(args.workspace, body_path.read_text(encoding="utf-8"))
        elif args.command == "context-verify":
            out = verify_context(args.workspace)
            print(json.dumps(out))
            return 0 if out["valid"] else 1
        else:
            raise ValueError(f"unknown command: {args.command}")
        print(json.dumps(out))
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

