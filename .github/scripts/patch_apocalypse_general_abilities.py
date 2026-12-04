from pathlib import Path
import sys

project = Path(sys.argv[1] if len(sys.argv) > 1 else "project/heaven-hell-fabric")
root = project / "src/main/java/com/kuku/heavenhell/apocalypse"
boss_file = root / "ApocalypseGeneralService.java"
source = boss_file.read_text(encoding="utf-8")

def once(old, new, label):
    global source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Expected one {label} anchor, found {count}.")
    source = source.replace(old, new, 1)

if "private static final Map<java.util.UUID, CombatState> COMBAT" not in source:
    once("import net.minecraft.world.phys.AABB;\n",
         "import net.minecraft.world.phys.AABB;\n"
         "import net.minecraft.world.phys.Vec3;\n"
         "import net.minecraft.core.particles.ParticleTypes;\n"
         "import net.fabricmc.fabric.api.loot.v3.LootTableEvents;\n"
         "import net.minecraft.world.level.storage.loot.parameters.LootContextParams;\n"
         "import java.util.HashMap;\n"
         "import java.util.UUID;\n",
         "combat imports")
    once("    private static final Map<MinecraftServer, Runtime> RUNTIMES = new WeakHashMap<>();",
         "    private static final Map<MinecraftServer, Runtime> RUNTIMES = new WeakHashMap<>();\n"
         "    private static final Map<UUID, CombatState> COMBAT = new HashMap<>();",
         "combat runtime")
    once("        ServerTickEvents.END_SERVER_TICK.register(ApocalypseGeneralService::tick);",
         "        ServerTickEvents.END_SERVER_TICK.register(ApocalypseGeneralService::tick);\n"
         "        LootTableEvents.MODIFY_DROPS.register((table, context, drops) -> {\n"
         "            Entity entity = context.getOptionalParameter(LootContextParams.THIS_ENTITY);\n"
         "            if (entity != null && entity.getTags().contains(BOSS_TAG)) drops.clear();\n"
         "        });",
         "boss loot suppression")
    tick_start = source.index("    private static void tick(MinecraftServer server) {")
    tick_end = source.index("\n    private static void set(", tick_start)
    tick_method = r'''    private static void tick(MinecraftServer server) {
        ApocalypseEventState state = ApocalypseStateStore.get(server);
        Runtime runtime = RUNTIMES.computeIfAbsent(server, ignored -> new Runtime());
        if (!state.active) {
            runtime.heaven.removeAllPlayers();
            runtime.hell.removeAllPlayers();
            return;
        }

        for (ServerLevel level : server.getAllLevels()) {
            for (Entity entity : level.getAllEntities()) {
                if (!(entity instanceof Mob boss) || !boss.getTags().contains(BOSS_TAG)) continue;
                if (!boss.isAlive() || !boss.getTags().contains("apocalypse_run_" + state.runId)) {
                    COMBAT.remove(boss.getUUID());
                    if (boss.isAlive()) boss.discard();
                    continue;
                }

                boolean heaven = boss.getTags().contains("apocalypse_general_heaven");
                ServerBossEvent bar = heaven ? runtime.heaven : runtime.hell;
                if (state.paused) {
                    boss.setNoAi(true);
                    bar.removeAllPlayers();
                    continue;
                }
                boss.setNoAi(false);
                bar.setName(boss.getName());
                bar.setProgress(Math.max(0.0F, Math.min(1.0F, boss.getHealth() / boss.getMaxHealth())));
                for (ServerPlayer player : server.getPlayerList().getPlayers()) {
                    if (player.level() == level && player.distanceToSqr(boss) <= 96.0 * 96.0) bar.addPlayer(player);
                    else bar.removePlayer(player);
                }

                LivingEntity target = boss.getTarget();
                if (target == null || !isHostileTarget(state, boss, heaven, target)
                        || boss.distanceToSqr(target) > 64.0 * 64.0) {
                    target = level.getEntitiesOfClass(LivingEntity.class, boss.getBoundingBox().inflate(48.0),
                            candidate -> isHostileTarget(state, boss, heaven, candidate))
                            .stream().min(java.util.Comparator.comparingDouble(boss::distanceToSqr)).orElse(null);
                    boss.setTarget(target);
                }
                if (target != null) tickCombat(level, boss, target, bar, heaven);
            }
        }
    }

    private static boolean isHostileTarget(ApocalypseEventState state, Mob boss,
                                           boolean heaven, LivingEntity candidate) {
        if (candidate == boss || !candidate.isAlive() || !candidate.isPickable()
                || candidate.getTags().contains(BOSS_TAG)) return false;
        if (candidate instanceof ServerPlayer player) {
            if (player.isCreative() || player.isSpectator()) return false;
            String faction = state.playerFactions.getOrDefault(player.getUUID().toString(), "NEUTRAL");
            return !faction.equals(heaven ? "HEAVEN" : "HELL");
        }
        if (candidate instanceof Mob mob && mob.getTags().contains("apocalypse_army")) {
            return mob.getTags().contains(heaven ? "apocalypse_hell" : "apocalypse_heaven");
        }
        return false;
    }

    private static void tickCombat(ServerLevel level, Mob boss, LivingEntity target,
                                   ServerBossEvent bar, boolean heaven) {
        long now = level.getGameTime();
        CombatState combat = COMBAT.computeIfAbsent(boss.getUUID(), ignored -> new CombatState(now + 70L));

        if (combat.telegraphTicks > 0) {
            combat.telegraphTicks--;
            drawWarning(level, combat, heaven, combat.telegraphTicks);
            if (combat.telegraphTicks == 0) {
                resolveAbility(level, boss, combat, heaven);
                combat.nextAttackAt = now + 155L;
                bar.setName(boss.getName());
            }
            return;
        }
        if (now < combat.nextAttackAt) return;

        combat.ability = (combat.ability + 1) % 2;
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
        warnNearbyPlayers(level, boss, heaven, combat.ability);
        drawWarning(level, combat, heaven, combat.telegraphTicks);
    }

    private static void warnNearbyPlayers(ServerLevel level, Mob boss, boolean heaven, int ability) {
        String warning = heaven
                ? (ability == 0 ? "Aurelion is marking a Solar Judgment zone! Get clear!"
                                : "Aurelion is charging a Dawn Pulse! Keep your distance!")
                : (ability == 0 ? "Varkhaz is igniting an Ashen Crater! Get clear!"
                                : "Varkhaz is preparing a Warlord's Stomp! Keep your distance!");
        for (ServerPlayer player : level.getEntitiesOfClass(ServerPlayer.class, boss.getBoundingBox().inflate(40.0))) {
            player.sendSystemMessage(Component.literal(warning).withStyle(heaven
                    ? ChatFormatting.GOLD : ChatFormatting.RED));
        }
    }

    private static void drawWarning(ServerLevel level, CombatState combat, boolean heaven, int ticksLeft) {
        net.minecraft.core.particles.SimpleParticleType particle = heaven
                ? ParticleTypes.END_ROD : ParticleTypes.SOUL_FIRE_FLAME;
        double y = combat.markY + 0.12;
        for (int i = 0; i < 16; i++) {
            double angle = (Math.PI * 2.0 * i) / 16.0;
            double x = combat.markX + Math.cos(angle) * combat.radius;
            double z = combat.markZ + Math.sin(angle) * combat.radius;
            level.sendParticles(particle, x, y, z, 2, 0.08, 0.04, 0.08, 0.0);
        }
        if (ticksLeft % 10 == 0) {
            level.sendParticles(heaven ? ParticleTypes.ELECTRIC_SPARK : ParticleTypes.SMOKE,
                    combat.markX, combat.markY + 0.35, combat.markZ, 12,
                    combat.radius * 0.35, 0.2, combat.radius * 0.35, 0.01);
        }
    }

    private static void resolveAbility(ServerLevel level, Mob boss, CombatState combat, boolean heaven) {
        double radius = combat.radius;
        AABB area = new AABB(combat.markX - radius, combat.markY - 4.0, combat.markZ - radius,
                combat.markX + radius, combat.markY + 5.0, combat.markZ + radius);
        float damage = heaven ? (combat.ability == 0 ? 14.0F : 11.0F)
                : (combat.ability == 0 ? 16.0F : 13.0F);
        double knockback = heaven ? 1.05 : 1.25;
        for (LivingEntity target : level.getEntitiesOfClass(LivingEntity.class, area,
                candidate -> isHostileTarget(ApocalypseStateStore.get(level.getServer()), boss, heaven, candidate))) {
            double dx = target.getX() - combat.markX;
            double dz = target.getZ() - combat.markZ;
            double distance = Math.sqrt(dx * dx + dz * dz);
            if (distance > radius || Math.abs(target.getY() - combat.markY) > 4.5) continue;
            target.hurt(boss.damageSources().magic(), damage);
            double divisor = Math.max(1.0, distance);
            Vec3 impulse = new Vec3(dx / divisor * knockback, heaven ? 0.42 : 0.55,
                    dz / divisor * knockback);
            target.setDeltaMovement(target.getDeltaMovement().add(impulse));
            if (!heaven) target.igniteForSeconds(combat.ability == 0 ? 5.0F : 3.0F);
        }
        level.sendParticles(ParticleTypes.EXPLOSION_EMITTER, combat.markX, combat.markY + 0.3,
                combat.markZ, 1, 0.0, 0.0, 0.0, 0.0);
        level.sendParticles(heaven ? ParticleTypes.END_ROD : ParticleTypes.FLAME,
                combat.markX, combat.markY + 0.4, combat.markZ, heaven ? 80 : 90,
                radius * 0.55, 0.6, radius * 0.55, 0.08);
        if (heaven) {
            level.sendParticles(ParticleTypes.ELECTRIC_SPARK, combat.markX, combat.markY + 0.3,
                    combat.markZ, 35, radius * 0.4, 0.4, radius * 0.4, 0.05);
        } else {
            level.sendParticles(ParticleTypes.SOUL_FIRE_FLAME, combat.markX, combat.markY + 0.3,
                    combat.markZ, 45, radius * 0.45, 0.5, radius * 0.45, 0.06);
        }
    }
'''
    source = source[:tick_start] + tick_method + source[tick_end:]
    once("                    mob.discard();\\n                    removed++;",
         "                    COMBAT.remove(mob.getUUID());\\n                    mob.discard();\\n                    removed++;",
         "commander combat-state cleanup")
    once("    private static final class Runtime {",
         "    private static final class CombatState {\n"
         "        private long nextAttackAt;\n"
         "        private int telegraphTicks;\n"
         "        private int ability = -1;\n"
         "        private double markX, markY, markZ, radius;\n"
         "        private CombatState(long firstAttackAt) { this.nextAttackAt = firstAttackAt; }\n"
         "    }\n\n"
         "    private static final class Runtime {",
         "combat state class")
    boss_file.write_text(source, encoding="utf-8")

# Ensure stopped or replaced runs do not leave either general in the world.
commands_file = root / "ApocalypseCommands.java"
commands = commands_file.read_text(encoding="utf-8")
commands = commands.replace(
    "if (state.runId > 0L) ApocalypseArmyService.endRun(server, state, state.runId);\n        else ApocalypseArmyService.restorePlayers(server, state);",
    "if (state.runId > 0L) {\n            ApocalypseGeneralService.clear(server, state);\n            ApocalypseArmyService.endRun(server, state, state.runId);\n        } else ApocalypseArmyService.restorePlayers(server, state);"
)
commands = commands.replace(
    "ApocalypseArmyService.endRun(source.getServer(), state, stoppedRun);",
    "ApocalypseGeneralService.clear(source.getServer(), state);\n        ApocalypseArmyService.endRun(source.getServer(), state, stoppedRun);"
)
commands_file.write_text(commands, encoding="utf-8")

print("Applied telegraphed Aurelion and Varkhaz abilities, faction-safe area damage, boss-bar callouts, loot suppression and end-run cleanup.")
