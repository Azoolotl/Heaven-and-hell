#!/usr/bin/env python3
"""Add safe, distinct visual arena fields to Sovereign encounters."""
from pathlib import Path
import sys

root = Path(sys.argv[1])
path = root / "src/main/java/com/kuku/heavenhell/gameplay/SovereignBossService.java"
s = path.read_text(encoding="utf-8")
needle = '''        if (runtime.age % 100 == 0) {
            ((ServerLevel) boss.level()).sendParticles(runtime.seraphiel ? ParticleTypes.END_ROD : ParticleTypes.SOUL_FIRE_FLAME,
                    boss.getX(), boss.getY() + 1.5, boss.getZ(), 10, 0.8, 0.8, 0.8, 0.02);
        }
    }

    private static ServerPlayer nearestPlayer'''
replacement = '''        if (runtime.age % 100 == 0) {
            ((ServerLevel) boss.level()).sendParticles(runtime.seraphiel ? ParticleTypes.END_ROD : ParticleTypes.SOUL_FIRE_FLAME,
                    boss.getX(), boss.getY() + 1.5, boss.getZ(), 10, 0.8, 0.8, 0.8, 0.02);
        }
        if (runtime.age % 10 == 0) emitArenaAtmosphere(boss, runtime);
    }

    /** A 26-block, particle-only arena boundary: deliberately never edits terrain. */
    private static void emitArenaAtmosphere(Mob boss, BossRuntime runtime) {
        ServerLevel level = (ServerLevel) boss.level();
        double radius = runtime.phase == 3 ? 29.0 : 26.0;
        double baseY = boss.getY() - 0.35;
        var boundary = runtime.seraphiel ? ParticleTypes.END_ROD : ParticleTypes.SOUL_FIRE_FLAME;
        var haze = runtime.seraphiel ? ParticleTypes.CLOUD : ParticleTypes.ASH;
        for (int i = 0; i < 36; i++) {
            double angle = (Math.PI * 2.0 * i) / 36.0;
            double x = boss.getX() + Math.cos(angle) * radius;
            double z = boss.getZ() + Math.sin(angle) * radius;
            level.sendParticles(boundary, x, baseY, z, runtime.phase == 3 ? 3 : 1,
                    0.12, 0.08, 0.12, 0.005);
        }
        // Four tall visual pylons make the arena readable from a distance.
        for (int i = 0; i < 4; i++) {
            double angle = i * (Math.PI / 2.0) + (runtime.age * 0.002);
            double x = boss.getX() + Math.cos(angle) * radius;
            double z = boss.getZ() + Math.sin(angle) * radius;
            level.sendParticles(boundary, x, boss.getY() + 3.0, z, 8,
                    0.18, 2.2, 0.18, 0.015);
        }
        level.sendParticles(haze, boss.getX(), boss.getY() + 1.0, boss.getZ(),
                runtime.seraphiel ? 8 : 14, 7.0, 2.0, 7.0, 0.015);
        if (runtime.phase == 3) {
            level.sendParticles(runtime.seraphiel ? ParticleTypes.FLASH : ParticleTypes.FLAME,
                    boss.getX(), boss.getY() + 2.0, boss.getZ(), 2, 2.0, 1.0, 2.0, 0.0);
        }
    }

    private static ServerPlayer nearestPlayer'''
if needle not in s:
    if "emitArenaAtmosphere(boss, runtime)" not in s:
        raise SystemExit("Could not find stable Sovereign tick insertion point")
else:
    s = s.replace(needle, replacement, 1)
path.write_text(s, encoding="utf-8")

version = root / "gradle.properties"
v = version.read_text(encoding="utf-8")
if "mod_version=1.0.0-dev" in v:
    v = v.replace("mod_version=1.0.0-dev", "mod_version=1.0.1-dev", 1)
elif "mod_version=1.0.1-dev" not in v:
    raise SystemExit("Unexpected mod_version; refusing to overwrite an unknown version")
version.write_text(v, encoding="utf-8")
print("Added particle-only Sovereign arena boundaries and bumped version to 1.0.1-dev.")
