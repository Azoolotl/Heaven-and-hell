#!/usr/bin/env python3
from pathlib import Path
import sys
p = Path(sys.argv[1]) / "src/main/java/com/kuku/heavenhell/gameplay/SovereignWeaponService.java"
s = p.read_text(encoding="utf-8")
print("===== SOVEREIGN WEAPON SERVICE BEGIN =====")
for i, line in enumerate(s.splitlines(), 1):
    print(f"{i:04d}: {line}")
print("===== SOVEREIGN WEAPON SERVICE END =====")
