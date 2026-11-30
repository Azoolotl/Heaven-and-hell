#!/usr/bin/env python3
"""Make Sovereign movement abilities ground-independent, aim-steered, and terrain-destructive."""
from pathlib import Path
import sys

root = Path(sys.argv[1])
path = root / "src/main/java/com/kuku/heavenhell/gameplay/SovereignWeaponService.java"
s = path.read_text(encoding="utf-8")

def replace(old, new, label):
    global s
    if old not in s:
        raise SystemExit(f"Missing Sovereign weapon source anchor: {label}")
    s = s.replace(old, new, 1)

# A short upward impulse clears ground friction/collision so the dash starts
# reliably from a standing position as well as in mid-air.
replace(
'''        DASHES.put(owner.getUUID(), new DashRuntime(owner, direction));
        owner.setDeltaMovement(direction.scale(3.2).add(0, 0.08, 0));''',
'''        DASHES.put(owner.getUUID(), new DashRuntime(owner, direction));
        owner.setOnGround(false);
        owner.fallDistance = 0.0F;
        owner.setDeltaMovement(direction.scale(3.2).add(0, 0.28, 0));
        owner.hasImpulse = true;
        owner.hurtMarked = true;''',
"standing dash launch")

replace(
'''            owner.setDeltaMovement(dash.direction.scale(3.2).add(0, 0.04, 0));
            owner.hurtMarked = true;''',
'''            owner.setOnGround(false);
            owner.fallDistance = 0.0F;
            owner.setDeltaMovement(dash.direction.scale(3.2).add(0, 0.22, 0));
            owner.hasImpulse = true;
            owner.hurtMarked = true;''',
"standing dash sustain")

# Flight is continuously steered by the player's live look vector. The
# fall-flying flag supplies the Elytra-style body pose even without an Elytra.
replace(
'''        FLIGHTS.put(owner.getUUID(), new FlightRuntime(owner, direction));
        owner.setDeltaMovement(direction.scale(1.7).add(0, 0.55, 0));
        owner.hurtMarked = true;''',
'''        FLIGHTS.put(owner.getUUID(), new FlightRuntime(owner, direction));
        owner.setOnGround(false);
        owner.startFallFlying();
        owner.setDeltaMovement(direction.scale(1.7).add(0, 0.35, 0));
        owner.hasImpulse = true;
        owner.hurtMarked = true;''',
"angel flight launch and Elytra pose")

replace(
'''            owner.setDeltaMovement(flight.direction.scale(1.75).add(0.0, 0.10, 0.0));
            owner.hurtMarked = true;''',
'''            flight.direction = owner.getLookAngle().normalize();
            if (flight.direction.lengthSqr() < 0.01) flight.direction = new Vec3(0, 0, 1);
            owner.setOnGround(false);
            owner.startFallFlying();
            owner.setDeltaMovement(flight.direction.scale(1.75).add(0.0, 0.12, 0.0));
            owner.hasImpulse = true;
            owner.hurtMarked = true;''',
"live aim-controlled angel flight")

replace(
'''            Vec3 from = skull.position();
            Vec3 to = from.add(ride.direction.scale(1.35));''',
'''            ride.direction = owner.getLookAngle().normalize();
            if (ride.direction.lengthSqr() < 0.01) ride.direction = new Vec3(0, 0, 1);
            Vec3 from = skull.position();
            Vec3 to = from.add(ride.direction.scale(1.35));''',
"live aim-controlled wither ride")

# Keep the skull ride steering responsive and the player's body aligned to the
# controlled flight vector. Direction is mutable for both runtime objects.
replace(
'''        final ServerPlayer owner; final Vec3 direction; int ticks = 300;
        FlightRuntime(ServerPlayer owner, Vec3 direction) { this.owner = owner; this.direction = direction; }''',
'''        final ServerPlayer owner; Vec3 direction; int ticks = 300;
        FlightRuntime(ServerPlayer owner, Vec3 direction) { this.owner = owner; this.direction = direction; }''',
"mutable angel flight direction")
replace(
'''        final ServerPlayer owner; final ServerLevel level; final Entity skull; final Vec3 direction; int ticks = 300;''',
'''        final ServerPlayer owner; final ServerLevel level; final Entity skull; Vec3 direction; int ticks = 300;''',
"mutable wither ride direction")

# The shared detonation routine is used by both second abilities and the
# Infernal Tide finisher. TNT interaction makes the impact actually break blocks.
replace(
'''        level.sendParticles(ParticleTypes.EXPLOSION_EMITTER, center.x, center.y, center.z, 1, 0, 0, 0, 0);''',
'''        level.explode(owner, center.x, center.y, center.z,
                (float) Math.max(2.0, radius * 0.72), Level.ExplosionInteraction.TNT);
        level.sendParticles(ParticleTypes.EXPLOSION_EMITTER, center.x, center.y, center.z, 1, 0, 0, 0, 0);''',
"terrain-breaking detonation")

path.write_text(s, encoding="utf-8")
print("Patched standing dash, live aim steering for both second abilities, Elytra-style flight pose, and terrain-breaking detonations.")
