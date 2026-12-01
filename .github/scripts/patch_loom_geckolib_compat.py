#!/usr/bin/env python3
"""Align the project Loom version with GeckoLib 5.4.6's published remap metadata."""
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
candidates = []
for pattern in ("gradle.properties", "*.gradle", "*.gradle.kts", "libs.versions.toml"):
    candidates.extend(root.rglob(pattern))

changed = []
for path in sorted(set(candidates)):
    if any(part in {".gradle", "build", ".git"} for part in path.parts):
        continue
    try:
        source = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        continue
    updated = source
    updated = re.sub(r"(?im)^(\s*loom_version\s*=\s*)['\"]?[^'\"\s]+['\"]?(\s*)$",
                     r"\g<1>1.19.6\2", updated)
    updated = re.sub(r"""(?i)(id\s*\(?\s*['"](?:fabric-loom|net\.fabricmc\.fabric-loom-remap)['"]\s*\)?\s+version\s+['"])[^'"]+(['"])""",
                     r"\g<1>1.19.6\2", updated)
    updated = re.sub(r"""(?i)(fabric-loom(?:-remap)?\s*:\s*)1\.14\.[0-9]+""",
                     r"\g<1>1.19.6", updated)
    if updated != source:
        path.write_text(updated, encoding="utf-8")
        changed.append(str(path.relative_to(root)))

if not changed:
    # Print candidate lines for diagnosis rather than silently proceeding with the old plugin.
    found = []
    for path in sorted(set(candidates)):
        if not path.is_file():
            continue
        try:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if "loom_version" in line.lower() or "fabric-loom" in line.lower():
                    found.append(f"{path.relative_to(root)}:{number}: {line}")
        except (UnicodeDecodeError, OSError):
            continue
    raise SystemExit("No Loom version declaration was updated. Matches:\n" + "\n".join(found))

print("Updated Loom to 1.19.6 in: " + ", ".join(changed))
