#!/usr/bin/env python3
"""List the drawing code that would make the machines differ with camera=own, and what the patcher does with it.

Usage: python3 tools/scan_camera_draw.py <folder with decompiled .gml files> [--all] [--objects] [--partial]
Run the patcher with --keep to get the folder (work/code; it also holds _object_parents.tsv, which this reads for
inheritance, and _export_complete.txt, which says that every code entry is there). The script only reads that folder and prints entry names, line numbers and lines, so its output stays
on your PC like the folder itself: don't paste it into issues.

For every Draw-time event with a hit it prints the line, what kind of state it reaches and the decision, the same
one the patcher makes (patcher/camera_scan.py, decide(), on the same code: the lines show the patcher's calls, such as
dro_audio_is_playing(), in place of the game's):
  fix       the patcher rewrites that line so that it is computed from the shared camera
  unsafe    the object keeps the own camera off while it exists (also a line that would be fixed but can't be
            rewritten, for example two statements on one line)
  harmless  only drawing code (or the object's own logic, which changes nothing outside it) reads the value
One line can have more than one decision (a value that gets fixed and a call on the same line that is unsafe): the
summary counts the lines of each decision on their own.
--all also shows the harmless lines; --objects prints one line per object that keeps the own camera off.
Like the patcher, it needs every code entry and a readable _object_parents.tsv (an empty one means that no object has
a parent): when an entry can't be decompiled or the parents can't be written, the patcher stops the build, so this
stops too. It also stops when the folder can't show that it is whole (an export by an older version, files added or
removed). --partial analyses such a folder anyway, with what is there; that output is not the patcher's decision.
When a file in the folder changes while this reads them (another build exports into it), this stops in any case.
The analysis itself is patcher/camera_scan.py (its docstring explains the rules).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "patcher"))
import camera_scan as cs  # noqa: E402
import dronline_patch  # noqa: E402


CHANGED = ("The files in this folder changed while this was reading them, so they can be from two exports. Run this "
           "again when the other build is done.")


def check_complete(folder, found):
    """Raises unless export_code.csx wrote this folder whole: _export_complete.txt, which it writes only when no entry
    failed, holds the number of entries, and that many .gml files must be there."""
    path = os.path.join(folder, "_export_complete.txt")
    with open(path, encoding="utf-8") as f:
        count = int(f.read())
    if count != found:
        raise ValueError("_export_complete.txt says %d code entries, the folder has %d%s"
                         % (count, found, " (.gml files of an earlier export are still there?)" if found > count else ""))


def folder_state(folder):
    """Every file in the folder with its size and the time of its last change: the same before and after reading them
    only when nothing was written there meanwhile."""
    state = {}
    for name in os.listdir(folder):
        try:
            st = os.stat(os.path.join(folder, name))
        except FileNotFoundError:       # deleted since the listing
            continue
        state[name] = (st.st_size, st.st_mtime_ns)
    return state


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(__doc__)
    folder = args[0]
    before = folder_state(folder)
    try:
        code = cs.load_folder(folder)
    except FileNotFoundError:           # one was deleted since the listing
        sys.exit(CHANGED)
    # as the patcher analyses it: with its own calls in place of the game's (dro_game_restart(), dro_audio_pause(), ...)
    texts = {name: dronline_patch.prepare(name, text)[0] for name, text in code.items()}
    path = os.path.join(folder, "_object_parents.tsv")
    partial = None
    try:
        check_complete(folder, len(texts))               # what the patcher requires: every entry ...
        parents = cs.read_parents(path, strict=True)     # ... and the object parents
    except (OSError, UnicodeDecodeError, ValueError) as e:
        if "--partial" not in sys.argv:
            sys.exit("%s: %s\nWithout every code entry and the object parents the patcher stops the build. "
                     "Export the code again with patcher/utmt/export_code.csx into an empty folder, since it leaves "
                     "the files of an earlier export there (the patcher empties its work/code itself; --keep keeps "
                     "it), or add --partial for an analysis of what is there." % (type(e).__name__, e))
        partial = "%s: %s" % (type(e).__name__, e)
        parents = cs.read_parents(path)
    if folder_state(folder) != before:
        sys.exit(CHANGED)
    report, _, _ = cs.analyze(texts, parents)
    fixes, unsafe = cs.decide(report, texts)
    show_all = "--all" in sys.argv
    counts = {"fix": set(), "unsafe": set(), "harmless": set()}
    for label, entry, obj, hits in report:
        rows = []
        for kind, n, what, s, via, direct in hits:
            if what in cs.HARMLESS:
                decision = "harmless"
            elif kind == "store" and what in cs.FIXABLE and direct and not via and n in fixes.get(entry, ()):
                decision = "fix"
            else:
                decision = "unsafe"
            counts[decision].add((entry or label, n))
            if decision != "harmless" or show_all:
                rows.append("   %-8s %-6s %4d  [%s%s]  %s" % (decision, kind, n, what, " via " + via if via else "",
                                                             s.strip()[:140]))
        if rows:
            print("== " + label)
            print("\n".join(rows))
    print("\n%d events with hits: %d lines fixed, %d with an unsafe hit, %d with a harmless one; %d objects keep the "
          "own camera off" % (len(report), len(counts["fix"]), len(counts["unsafe"]), len(counts["harmless"]),
                              len(unsafe)))
    if partial:
        print("PARTIAL ANALYSIS (%s): code or inheritance may be missing, so this is not the patcher's decision. "
              "Without every code entry and the object parents the patcher stops the build." % partial)
    if "--objects" in sys.argv:
        for obj in sorted(unsafe):
            print("%-45s %d: %s" % (obj, len(unsafe[obj]), unsafe[obj][0]))


if __name__ == "__main__":
    main()
