#!/usr/bin/env python3
"""fimcheck - file integrity monitoring for a folder.

Take a snapshot of a directory (path, size, sha256 for every file), then
later compare the directory against that snapshot and report what was
added, changed or deleted. Local only: no network, and the scanned files
are never modified. The only file fimcheck writes is its own database.
"""

import argparse
import fnmatch
import hashlib
import json
import os
import sys
import time

DB_NAME = ".fimcheck.json"
DB_VERSION = 1
CHUNK = 1024 * 1024

DEFAULT_EXCLUDES = [".git", ".git/*", DB_NAME]

ADDED = "added"
CHANGED = "changed"
REMOVED = "removed"


class FimError(Exception):
    pass


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(CHUNK)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def matches_any(rel, patterns):
    return any(fnmatch.fnmatch(rel, pat) for pat in patterns)


def scan(root, excludes):
    """Walk root and return {relative path: {"sha256": ..., "size": ...}}.

    Unreadable files are skipped and collected in a second return value,
    so the caller can warn instead of silently trusting a partial scan.
    """
    root = os.path.abspath(root)
    entries = {}
    skipped = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root)
            if os.path.islink(full):
                skipped.append((rel, "symlink"))
                continue
            if matches_any(rel, excludes):
                continue
            try:
                st = os.stat(full)
                if not os.path.isfile(full):
                    skipped.append((rel, "not a regular file"))
                    continue
                entries[rel] = {"sha256": sha256_of(full), "size": st.st_size}
            except OSError as exc:
                skipped.append((rel, str(exc)))
    return entries, skipped


def load_db(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise FimError("no snapshot found at %s - run init first" % path)
    except (OSError, json.JSONDecodeError) as exc:
        raise FimError("cannot read snapshot %s: %s" % (path, exc))
    if data.get("version") != DB_VERSION or not isinstance(data.get("files"), dict):
        raise FimError("unsupported snapshot format in %s" % path)
    return data


def save_db(path, root, entries, excludes):
    data = {
        "version": DB_VERSION,
        "root": os.path.abspath(root),
        "created": int(time.time()),
        "exclude": excludes,
        "files": entries,
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def diff(old, new):
    report = {ADDED: [], CHANGED: [], REMOVED: []}
    for rel in sorted(new):
        if rel not in old:
            report[ADDED].append(rel)
        elif new[rel]["sha256"] != old[rel]["sha256"]:
            report[CHANGED].append(rel)
    for rel in sorted(old):
        if rel not in new:
            report[REMOVED].append(rel)
    return report


def total_changes(report):
    return sum(len(v) for v in report.values())


def db_path_for(root, override):
    return override if override else os.path.join(root, DB_NAME)


def cmd_init(args):
    root = os.path.abspath(args.directory)
    if not os.path.isdir(root):
        raise FimError("not a directory: %s" % root)
    excludes = DEFAULT_EXCLUDES + args.exclude
    entries, skipped = scan(root, excludes)
    db = db_path_for(root, args.db)
    save_db(db, root, entries, args.exclude)
    print("snapshot saved to %s (%d files)" % (db, len(entries)))
    for rel, why in skipped:
        print("skipped %s: %s" % (rel, why), file=sys.stderr)
    return 0


def cmd_check(args):
    root = os.path.abspath(args.directory)
    if not os.path.isdir(root):
        raise FimError("not a directory: %s" % root)
    db = db_path_for(root, args.db)
    data = load_db(db)
    old = data["files"]
    excludes = DEFAULT_EXCLUDES + data.get("exclude", []) + args.exclude
    new, skipped = scan(root, excludes)
    report = diff(old, new)

    if args.json:
        out = dict(report)
        out["skipped"] = [{"path": rel, "reason": why} for rel, why in skipped]
        json.dump(out, sys.stdout, indent=1)
        sys.stdout.write("\n")
    else:
        if total_changes(report) == 0:
            print("no changes (%d files checked)" % len(new))
        else:
            for kind in (ADDED, CHANGED, REMOVED):
                mark = {ADDED: "+", CHANGED: "~", REMOVED: "-"}[kind]
                for rel in report[kind]:
                    print("%s %s" % (mark, rel))
            print("%d added, %d changed, %d removed" % (
                len(report[ADDED]), len(report[CHANGED]), len(report[REMOVED])))
    for rel, why in skipped:
        print("skipped %s: %s" % (rel, why), file=sys.stderr)
    return 1 if total_changes(report) else 0


def build_parser():
    p = argparse.ArgumentParser(
        prog="fimcheck",
        description="Snapshot a folder, then report added, changed and "
                    "deleted files against that snapshot.")
    sub = p.add_subparsers(dest="command", required=True)
    for name, help_text in (("init", "record the current state as the snapshot"),
                            ("check", "compare the folder against the snapshot")):
        s = sub.add_parser(name, help=help_text)
        s.add_argument("directory", help="folder to watch")
        s.add_argument("--db", help="snapshot file location "
                                    "(default: DIRECTORY/%s)" % DB_NAME)
        s.add_argument("--exclude", action="append", default=[],
                       help="extra glob to ignore, repeatable")
        if name == "check":
            s.add_argument("--json", action="store_true",
                           help="print the report as JSON")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init":
            return cmd_init(args)
        return cmd_check(args)
    except FimError as exc:
        print("fimcheck: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
