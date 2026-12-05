#!/usr/bin/env python3
"""List the drawing code that would make the machines differ with camera=own, and what the patcher does with it.

Usage: python3 tools/scan_camera_draw.py <folder with decompiled .gml files> [--all] [--objects]
Run the patcher with --keep to get the folder (work/code; it also holds _object_parents.tsv, which this reads for
inheritance). The script only reads that folder and prints entry names, line numbers and lines, so its output stays
on your PC like the folder itself: don't paste it into issues.

For every Draw-time event with a hit it prints the line, what kind of state it reaches and the decision, the same
one the patcher makes (patcher/camera_scan.py, decide()):
  fix       the patcher rewrites that line so that it is computed from the shared camera
  unsafe    the object keeps the own camera off while it exists (also a line that would be fixed but can't be
            rewritten, for example two statements on one line)
  harmless  only drawing code (or the object's own logic, which changes nothing outside it) reads the value
--all also shows the harmless lines; --objects prints one line per object that keeps the own camera off.
The analysis itself is patcher/camera_scan.py (its docstring explains the rules).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "patcher"))
import camera_scan as cs  # noqa: E402


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        sys.exit(__doc__)
    folder = args[0]
    texts = cs.load_folder(folder)
    parents = cs.read_parents(os.path.join(folder, "_object_parents.tsv"))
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
            counts[decision].add((entry, n))
            if decision != "harmless" or show_all:
                rows.append("   %-8s %-6s %4d  [%s%s]  %s" % (decision, kind, n, what, " via " + via if via else "",
                                                             s.strip()[:140]))
        if rows:
            print("== " + label)
            print("\n".join(rows))
    print("\n%d events with hits: %d lines fixed, %d unsafe, %d harmless; %d objects keep the own camera off"
          % (len(report), len(counts["fix"]), len(counts["unsafe"] - counts["fix"]), len(counts["harmless"]),
             len(unsafe)))
    if not parents:
        print("(no _object_parents.tsv in the folder: inheritance not taken into account)")
    if "--objects" in sys.argv:
        for obj in sorted(unsafe):
            print("%-45s %d: %s" % (obj, len(unsafe[obj]), unsafe[obj][0]))


if __name__ == "__main__":
    main()
