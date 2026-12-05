from pathlib import Path
import sys

project = Path(sys.argv[1] if len(sys.argv) > 1 else "project/heaven-hell-fabric")
root = project / "src/main/java/com/kuku/heavenhell/apocalypse"
boss_file = root / "ApocalypseGeneralService.java"
source = boss_file.read_text(encoding="utf-8")

if "APOCALYPSE_GENERAL_PHASES" in source:
    print("Apocalypse general awakening/phase combat is already applied.")
    raise SystemExit(0)

def replace_once(old: str, new: str, label: str) -> None:
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Could not safely apply {label}: expected one anchor, found {count}.")
    source = source.replace(old, new, 1)

# Shared combat state is created before vanilla AI is allowed to run, so the
# entrance sequence can actually hold both commanders in place.
replace_once(
'''                if (state.paused) {
                    boss.setNoAi(true);
                    bar.removeAllPlayers();
                    continue;
                }
                boss.setNoAi(false);''',
'''                if (state.paused) {
                    boss.setNoAi(true);
                    bar.removeAllPlayers();
                    continue;
                }
                CombatState combat = COMBAT.computeIfAbsent(boss.getUUID(),
                        ignored -> new CombatState(level.getGameTime() + 110L));
                boss.setNoAi(combat.entranceTicks > 0);''',
"entrance AI lock"
)

replace_once(
'''                bar.setName(boss.getName());
                bar.setProgress(Math.max(0.0F, Math.min(1.0F, boss.getHealth() / boss.getMaxHealth())));''',
'''                bar.setName(combat.telegraphTicks > 0
                        ? Component.literal(attackName(heaven, combat.ability) + " — MOVE!")
                        : boss.getName());
                bar.setProgress(Math.max(0.0F, Math.min(1.0F, boss.getHealth() / boss.getMaxHealth())));''',
"persistent boss-bar attack callout"
)

# Expand the existing two-attack rotation to a four-attack kit per commander,
# plus an explicit no-status-effect mark policy.
replace_once(
'''        long now = level.getGameTime();
        CombatState combat = COMBAT.computeIfAbsent(boss.getUUID(), ignored -> new CombatState(now + 70L));

        if (combat.telegraphTicks > 0) {''',
'''        long now = level.getGameTime();
        CombatState combat = COMBAT.computeIfAbsent(boss.getUUID(), ignored -> new CombatState(now + 110L));

        if (combat.entranceTicks > 0) {
            boss.setNoAi(true);
            combat.entranceTicks--;
            if (combat.entranceTicks % 4 == 0) drawEntrance(level, boss, heaven, combat.entranceTicks);
            if (combat.entranceTicks == 0) {
                boss.setNoAi(false);
                combat.nextAttackAt = now + 70L;
                bar.setName(boss.getName());
                announceNearby(level, boss, heaven,
                        heaven ? "Aurelion has entered the battlefield!" : "Varkhaz has entered the battlefield!");
            }
            return;
        }
        boss.setNoAi(false);

        int currentPhase = boss.getHealth() / boss.getMaxHealth() > 0.66F ? 1
                : boss.getHealth() / boss.getMaxHealth() > 0.33F ? 2 : 3;
        if (currentPhase > combat.phase) {
            combat.phase = currentPhase;
            combat.nextAttackAt = now + 55L;
            combat.telegraphTicks = 0;
            String phaseName = currentPhase == 2 ? "PHASE II — AWAKENED WRATH" : "PHASE III — FINAL ONSLAUGHT";
            bar.setName(Component.literal((heaven ? "AURELION" : "VARKHAZ") + " • " + phaseName));
            announceNearby(level, boss, heaven, heaven
                    ? (currentPhase == 2 ? "Aurelion's radiance intensifies!" : "Aurelion unleashes his final power!")
                    : (currentPhase == 2 ? "Varkhaz's fury erupts!" : "Varkhaz enters his final rampage!"));
            level.sendParticles(heaven ? ParticleTypes.END_ROD : ParticleTypes.SOUL_FIRE_FLAME,
                    boss.getX(), boss.getY() + 1.0, boss.getZ(), 100, 2.5, 1.5, 2.5, 0.08);
            level.sendParticles(heaven ? ParticleTypes.ELECTRIC_SPARK : ParticleTypes.FLAME,
                    boss.getX(), boss.getY() + 1.0, boss.getZ(), 65, 1.8, 1.2, 1.8, 0.06);
            return;
        }

        if (combat.telegraphTicks > 0) {''',
"entrance and phase transitions"
)

replace_once(
'''                resolveAbility(level, boss, combat, heaven);
                combat.nextAttackAt = now + 155L;''',
'''                resolveAbility(level, boss, combat, heaven);
                combat.nextAttackAt = now + (combat.phase == 1 ? 155L : combat.phase == 2 ? 125L : 100L);''',
"phase-scaled attack cadence"
)

replace_once(
'''        combat.ability = (combat.ability + 1) % 2;
        if (heaven && combat.ability == 0 || !heaven && combat.ability == 0) {
            // Aurelion marks the player's position for a solar strike;
            // Varkhaz marks the ground for an expanding hellfire crater.
            combat.markX = target.getX();
            combat.markY = target.getY();
            combat.markZ = target.getZ();
        } else {
            // The second ability is a close-range burst centred on the commander.
            combat.markX = boss.getX();
            combat.markY = boss.getY();
            combat.markZ = boss.getZ();
        }
        combat.radius = heaven ? (combat.ability == 0 ? 5.5 : 8.0)
                : (combat.ability == 0 ? 6.5 : 7.5);
        combat.telegraphTicks = 40;
        bar.setName(Component.literal(heaven
                ? (combat.ability == 0 ? "AURELION • SOLAR JUDGMENT — MOVE!" : "AURELION • DAWN PULSE — MOVE!")
                : (combat.ability == 0 ? "VARKHAZ • ASHEN CRATER — MOVE!" : "VARKHAZ • WARLORD'S STOMP — MOVE!")));
        warnNearbyPlayers(level, boss, heaven, combat.ability);''',
'''        combat.ability = (combat.ability + 1) % 4;
        if (combat.ability == 0 || combat.ability == 2) {
            // Ground-targeted marks. They are visual telegraphs only: no Glowing
            // effect, potion effect, entity outline, or persistent target marker is applied.
            combat.markX = target.getX();
            combat.markY = target.getY();
            combat.markZ = target.getZ();
        } else {
            combat.markX = boss.getX();
            combat.markY = boss.getY();
            combat.markZ = boss.getZ();
        }
        combat.radius = heaven
                ? switch (combat.ability) { case 0 -> 5.5; case 1 -> 8.0; case 2 -> 4.5; default -> 10.0; }
                : switch (combat.ability) { case 0 -> 6.5; case 1 -> 7.5; case 2 -> 5.2; default -> 9.5; };
        combat.telegraphTicks = 40;
        bar.setName(Component.literal(attackName(heaven, combat.ability) + " — MOVE!"));
        warnNearbyPlayers(level, boss, heaven, combat.ability);''',
"four-attack rotation"
)

replace_once(
'''    private static void warnNearbyPlayers(ServerLevel level, Mob boss, boolean heaven, int ability) {
        String warning = heaven
                ? (ability == 0 ? "Aurelion is marking a Solar Judgment zone! Get clear!"
                                : "Aurelion is charging a Dawn Pulse! Keep your distance!")
                : (ability == 0 ? "Varkhaz is igniting an Ashen Crater! Get clear!"
                                : "Varkhaz is preparing a Warlord's Stomp! Keep your distance!");
        for (ServerPlayer player : level.getEntitiesOfClass(ServerPlayer.class, boss.getBoundingBox().inflate(40.0))) {
            player.sendSystemMessage(Component.literal(warning).withStyle(heaven
                    ? ChatFormatting.GOLD : ChatFormatting.RED));
        }
    }''',
'''    private static String attackName(boolean heaven, int ability) {
        if (heaven) return switch (ability) {
            case 0 -> "AURELION • SOLAR JUDGMENT";
            case 1 -> "AURELION • DAWN PULSE";
            case 2 -> "AURELION • SPEARFALL";
            default -> "AURELION • CELESTIAL NOVA";
        };
        return switch (ability) {
            case 0 -> "VARKHAZ • ASHEN CRATER";
            case 1 -> "VARKHAZ • WARLORD'S STOMP";
            case 2 -> "VARKHAZ • HELLFIRE VOLLEY";
            default -> "VARKHAZ • CINDER SURGE";
        };
    }

    private static void announceNearby(ServerLevel level, Mob boss, boolean heaven, String message) {
        for (ServerPlayer player : level.getEntitiesOfClass(ServerPlayer.class, boss.getBoundingBox().inflate(48.0))) {
            player.sendSystemMessage(Component.literal(message).withStyle(
                    heaven ? ChatFormatting.GOLD : ChatFormatting.RED));
        }
    }

    private static void drawEntrance(ServerLevel level, Mob boss, boolean heaven, int ticksLeft) {
        net.minecraft.core.particles.SimpleParticleType primary = heaven
                ? ParticleTypes.END_ROD : ParticleTypes.SOUL_FIRE_FLAME;
        double radius = 1.7 + (70 - ticksLeft) * 0.035;
        for (int i = 0; i < 18; i++) {
            double angle = (Math.PI * 2.0 * i) / 18.0;
            double x = boss.getX() + Math.cos(angle) * radius;
            double z = boss.getZ() + Math.sin(angle) * radius;
            level.sendParticles(primary, x, boss.getY() + 0.15, z, 2, 0.04, 0.12, 0.04, 0.01);
        }
        level.sendParticles(heaven ? ParticleTypes.ELECTRIC_SPARK : ParticleTypes.FLAME,
                boss.getX(), boss.getY() + 1.0, boss.getZ(), 8, 0.45, 0.7, 0.45, 0.035);
    }

    private static void warnNearbyPlayers(ServerLevel level, Mob boss, boolean heaven, int ability) {
        String warning = attackName(heaven, ability) + " is charging! Evacuate the marked zone!";
        announceNearby(level, boss, heaven, warning);
    }''',
"commander attack announcements"
)

replace_once(
'''        float damage = heaven ? (combat.ability == 0 ? 14.0F : 11.0F)
                : (combat.ability == 0 ? 16.0F : 13.0F);
        double knockback = heaven ? 1.05 : 1.25;''',
'''        float baseDamage = heaven
                ? switch (combat.ability) { case 0 -> 14.0F; case 1 -> 11.0F; case 2 -> 17.0F; default -> 10.0F; }
                : switch (combat.ability) { case 0 -> 16.0F; case 1 -> 13.0F; case 2 -> 18.0F; default -> 11.0F; };
        float damage = baseDamage * (1.0F + (combat.phase - 1) * 0.10F);
        double knockback = heaven ? 1.05 + (combat.phase - 1) * 0.10
                : 1.25 + (combat.phase - 1) * 0.12;''',
"phase and attack damage scaling"
)

replace_once(
'''            if (!heaven) target.igniteForSeconds(combat.ability == 0 ? 5.0F : 3.0F);''',
'''            if (!heaven) target.igniteForSeconds(combat.ability == 2 ? 6.0F : combat.ability == 3 ? 4.0F : 3.0F);''',
"hellfire attack variants"
)

replace_once(
'''        private long nextAttackAt;
        private int telegraphTicks;
        private int ability = -1;
        private double markX, markY, markZ, radius;
        private CombatState(long firstAttackAt) { this.nextAttackAt = firstAttackAt; }''',
'''        private long nextAttackAt;
        private int entranceTicks = 70;
        private int telegraphTicks;
        private int ability = -1;
        private int phase = 1;
        private double markX, markY, markZ, radius;
        private CombatState(long firstAttackAt) { this.nextAttackAt = firstAttackAt; }''',
"combat phase state"
)

source = source.replace(
    "        if (ticksLeft % 10 == 0) {",
    "        if (ticksLeft % 10 == 0) {",
    1
)

replace_once(
'''                if (target != null) tickCombat(level, boss, target, bar, heaven);''',
'''                tickCombat(level, boss, target, bar, heaven);''',
"advance commander entrance without a target"
)

replace_once(
'''        if (now < combat.nextAttackAt) return;''',
'''        if (target == null) return;
        if (now < combat.nextAttackAt) return;''',
"require a target before starting an attack"
)

if "MobEffects.GLOWING" in source or "addEffect(MobEffects.GLOWING" in source:
    raise SystemExit("Glowing effect reference found in general combat source; refusing to apply.")
boss_file.write_text(source, encoding="utf-8")
print("Applied commander entrance sequences, three health phases, four attacks per general, phase-scaled cadence/damage, and visual-only marks with no Glowing effect.")
