#!/usr/bin/env python3
"""Place Sovereign final-phase crystals/anchors on clear block surfaces."""
from pathlib import Path
import sys

root = Path(sys.argv[1])
path = root / "src/main/java/com/kuku/heavenhell/gameplay/SovereignBossService.java"
source = path.read_text(encoding="utf-8")

marker = "    /** Final phase objective gate: the Sovereign cannot be damaged until all three nodes fall. */"
helper = r"""
    /**
     * Finds a collision-free block surface near the intended ring point.
     * Nodes stand on top of sturdy blocks where possible; otherwise they attach
     * beside a sturdy horizontal face. No block is changed or replaced.
     */
    private static boolean placeObjectiveAtSurface(net.minecraft.server.level.ServerLevel level,
                                                   net.minecraft.world.entity.Mob node,
                                                   net.minecraft.world.entity.Mob boss,
                                                   double preferredX, double preferredZ) {
        int centerX = net.minecraft.util.Mth.floor(preferredX);
        int centerZ = net.minecraft.util.Mth.floor(preferredZ);
        int centerY = net.minecraft.util.Mth.floor(boss.getY());
        int[] offsets = {0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5};
        net.minecraft.core.Direction[] sides = {
            net.minecraft.core.Direction.NORTH,
            net.minecraft.core.Direction.SOUTH,
            net.minecraft.core.Direction.EAST,
            net.minecraft.core.Direction.WEST
        };

        for (int verticalDistance = 0; verticalDistance <= 10; verticalDistance++) {
            int[] ys = verticalDistance == 0
                ? new int[]{centerY}
                : new int[]{centerY + verticalDistance, centerY - verticalDistance};
            for (int y : ys) {
                for (int dx : offsets) {
                    for (int dz : offsets) {
                        if (Math.abs(dx) + Math.abs(dz) > 7) continue;
                        net.minecraft.core.BlockPos feet = new net.minecraft.core.BlockPos(centerX + dx, y, centerZ + dz);
                        net.minecraft.core.BlockPos below = feet.below();

                        // Preferred placement: a clear 1x2 column above a sturdy top face.
                        net.minecraft.world.level.block.state.BlockState floor = level.getBlockState(below);
                        boolean clearFeet = level.getBlockState(feet).getCollisionShape(level, feet).isEmpty();
                        boolean clearHead = level.getBlockState(feet.above()).getCollisionShape(level, feet.above()).isEmpty();
                        if (floor.isFaceSturdy(level, below, net.minecraft.core.Direction.UP) && clearFeet && clearHead) {
                            node.setPos(feet.getX() + 0.5, feet.getY(), feet.getZ() + 0.5);
                            if (level.noCollision(node)) return true;
                        }
                    }
                }

                // Fallback: occupy a clear cell directly beside a sturdy block face.
                for (int dx : offsets) {
                    for (int dz : offsets) {
                        if (Math.abs(dx) + Math.abs(dz) > 7) continue;
                        net.minecraft.core.BlockPos feet = new net.minecraft.core.BlockPos(centerX + dx, y, centerZ + dz);
                        if (!level.getBlockState(feet).getCollisionShape(level, feet).isEmpty()
                                || !level.getBlockState(feet.above()).getCollisionShape(level, feet.above()).isEmpty()) continue;
                        node.setPos(feet.getX() + 0.5, feet.getY(), feet.getZ() + 0.5);
                        if (!level.noCollision(node)) continue;
                        for (net.minecraft.core.Direction face : sides) {
                            net.minecraft.core.BlockPos support = feet.relative(face.getOpposite());
                            if (level.getBlockState(support).isFaceSturdy(level, support, face)) return true;
                        }
                    }
                }
            }
        }
        return false;
    }

"""
if marker not in source:
    raise SystemExit("Objective method insertion marker not found")
if "placeObjectiveAtSurface" not in source:
    source = source.replace(marker, helper + marker, 1)

old = """            node.setPos(x, boss.getY() + 0.5, z);
            if (level.addFreshEntity(node)) {"""
new = """            if (!placeObjectiveAtSurface(level, node, boss, x, z)) continue;
            if (level.addFreshEntity(node)) {"""
if old not in source:
    raise SystemExit("Objective spawn position anchor not found")
source = source.replace(old, new, 1)

path.write_text(source, encoding="utf-8")
print("Applied collision-safe top/side placement for Sovereign objectives.")
