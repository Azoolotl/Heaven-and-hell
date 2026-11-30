#!/usr/bin/env python3
from pathlib import Path
import sys

root = Path(sys.argv[1])
java = root / "src/main/java/com/kuku/heavenhell"
def edit(rel, old, new, label):
    p = java / rel
    s = p.read_text()
    if old not in s:
        raise SystemExit(f"Expected source anchor missing for {label}: {rel}")
    p.write_text(s.replace(old, new, 1))

# Trust is server-authoritative and stored separately from progression data.
trust = r'''package com.kuku.heavenhell.gameplay;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.reflect.TypeToken;
import com.mojang.brigadier.arguments.StringArgumentType;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.entity.event.v1.ServerLivingEntityEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import net.minecraft.commands.Commands;
import net.minecraft.commands.arguments.EntityArgument;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.damagesource.DamageSource;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.level.storage.LevelResource;
import java.io.IOException;
import java.lang.reflect.Type;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.UUID;

public final class TrustService {
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();
    private static final Type TYPE = new TypeToken<Map<String, Set<String>>>() {}.getType();
    private static final Map<UUID, Set<UUID>> TRUSTED = new HashMap<>();
    private static Path file;

    private TrustService() {}

    public static void register() {
        CommandRegistrationCallback.EVENT.register((dispatcher, registryAccess, environment) -> {
            dispatcher.register(Commands.literal("trust")
                .then(Commands.argument("player", EntityArgument.player()).executes(ctx -> {
                    ServerPlayer actor = ctx.getSource().getPlayerOrException();
                    ServerPlayer target = EntityArgument.getPlayer(ctx, "player");
                    if (actor == target) {
                        actor.sendSystemMessage(Component.literal("You cannot trust yourself."));
                        return 0;
                    }
                    trust(actor.getUUID(), target.getUUID());
                    actor.sendSystemMessage(Component.literal("§aYou will no longer harm " + target.getName().getString() + "."));
                    return 1;
                })));
            dispatcher.register(Commands.literal("untrust")
                .then(Commands.argument("player", EntityArgument.player()).executes(ctx -> {
                    ServerPlayer actor = ctx.getSource().getPlayerOrException();
                    ServerPlayer target = EntityArgument.getPlayer(ctx, "player");
                    boolean removed = untrust(actor.getUUID(), target.getUUID());
                    actor.sendSystemMessage(Component.literal(removed
                        ? "§eYou may now harm " + target.getName().getString() + "."
                        : "§7That player was not trusted."));
                    return 1;
                })));
        });
        ServerLifecycleEvents.SERVER_STARTED.register(TrustService::load);
        ServerLifecycleEvents.SERVER_STOPPING.register(server -> save());
        ServerLivingEntityEvents.ALLOW_DAMAGE.register(TrustService::allowDamage);
    }

    private static synchronized void load(MinecraftServer server) {
        file = server.getWorldPath(LevelResource.ROOT).resolve("data/heavenhell_trust.json");
        TRUSTED.clear();
        if (!Files.exists(file)) return;
        try {
            Map<String, Set<String>> stored = GSON.fromJson(Files.readString(file), TYPE);
            if (stored == null) return;
            stored.forEach((owner, targets) -> {
                try {
                    UUID ownerId = UUID.fromString(owner);
                    Set<UUID> ids = new HashSet<>();
                    if (targets != null) for (String target : targets) {
                        try { ids.add(UUID.fromString(target)); } catch (IllegalArgumentException ignored) {}
                    }
                    TRUSTED.put(ownerId, ids);
                } catch (IllegalArgumentException ignored) {}
            });
        } catch (IOException | RuntimeException error) {
            com.kuku.heavenhell.HeavenHell.LOGGER.error("Could not load Heaven & Hell trust data", error);
        }
    }

    private static synchronized void save() {
        if (file == null) return;
        Map<String, Set<String>> stored = new HashMap<>();
        TRUSTED.forEach((owner, targets) -> {
            Set<String> ids = new HashSet<>();
            for (UUID target : targets) ids.add(target.toString());
            stored.put(owner.toString(), ids);
        });
        try {
            Files.createDirectories(file.getParent());
            Files.writeString(file, GSON.toJson(stored));
        } catch (IOException error) {
            com.kuku.heavenhell.HeavenHell.LOGGER.error("Could not save Heaven & Hell trust data", error);
        }
    }

    public static synchronized void trust(UUID owner, UUID target) {
        TRUSTED.computeIfAbsent(owner, ignored -> new HashSet<>()).add(target);
        save();
    }

    public static synchronized boolean untrust(UUID owner, UUID target) {
        Set<UUID> targets = TRUSTED.get(owner);
        if (targets == null || !targets.remove(target)) return false;
        if (targets.isEmpty()) TRUSTED.remove(owner);
        save();
        return true;
    }

    public static synchronized boolean isTrusted(UUID owner, UUID target) {
        return TRUSTED.getOrDefault(owner, Set.of()).contains(target);
    }

    private static boolean allowDamage(LivingEntity victim, DamageSource source, float amount) {
        if (!(victim instanceof ServerPlayer protectedPlayer)) return true;
        if (!(source.getEntity() instanceof ServerPlayer attacker)) return true;
        return !isTrusted(attacker.getUUID(), protectedPlayer.getUUID());
    }
}
'''''
trust_path = java / "gameplay/TrustService.java"
trust_path.parent.mkdir(parents=True, exist_ok=True)
trust_path.write_text(trust)

edit("HeavenHell.java",
     "import com.kuku.heavenhell.gameplay.SovereignWeaponService;",
     "import com.kuku.heavenhell.gameplay.SovereignWeaponService;\nimport com.kuku.heavenhell.gameplay.TrustService;",
     "TrustService import")
edit("HeavenHell.java",
     "        SovereignWeaponService.register();",
     "        SovereignWeaponService.register();\n        TrustService.register();",
     "TrustService registration")

# Race-specific PvP karma: killing a Demon rewards karma; killing an Angel costs karma;
# killing a Human costs karma to Humans and Demons, but not to Angels.
edit("api/KarmaService.java",
     "        int amount = Math.max(-100, Math.min(100, requestedAmount));",
     """        int amount = Math.max(-100, Math.min(100, requestedAmount));
        if (event == KarmaEvent.PLAYER_KILL && target != null) {
            Race killerRace = data.race;
            Race victimRace = HeavenHell.DATA.get(target.getUUID()).race;
            int pvpDelta = Math.max(1, Math.abs(HeavenHell.CONFIG.karmaPlayerKill));
            amount = victimRace == Race.DEMON ? pvpDelta
                    : victimRace == Race.ANGEL ? -pvpDelta
                    : killerRace == Race.ANGEL ? 0 : -pvpDelta;
        }""",
     "race-specific PvP karma")

# Give both Sovereigns an occasional gap-closing leap/dash instead of relying only on walking.
# Ensure named Mojang-mapped imports for the mobility effect.
boss_file = java / "gameplay/SovereignBossService.java"
boss_source = boss_file.read_text()
for imp in ["import net.minecraft.world.phys.Vec3;\n", "import net.minecraft.server.level.ServerLevel;\n", "import net.minecraft.core.particles.ParticleTypes;\n"]:
    if imp.strip() not in boss_source:
        boss_source = boss_source.replace("package com.kuku.heavenhell.gameplay;\n", "package com.kuku.heavenhell.gameplay;\n\n" + imp, 1)
boss_file.write_text(boss_source)

edit("gameplay/SovereignBossService.java",
     "        if (runtime.age >= runtime.nextAttackAt && target != null) {",
     """        if (target != null) {
            int mobilityInterval = runtime.seraphiel ? 100 : 80;
            if (runtime.age % mobilityInterval == 0) {
                Vec3 direction = target.position().subtract(boss.position()).normalize();
                double horizontalBoost = runtime.seraphiel ? 0.62 : 0.82;
                double verticalBoost = runtime.seraphiel ? 0.48 : 0.34;
                boss.setDeltaMovement(boss.getDeltaMovement().add(direction.scale(horizontalBoost)).add(0.0, verticalBoost, 0.0));
                ((ServerLevel) boss.level()).sendParticles(runtime.seraphiel ? ParticleTypes.END_ROD : ParticleTypes.SOUL_FIRE_FLAME,
                        boss.getX(), boss.getY() + 1.0, boss.getZ(), 28, 0.55, 0.65, 0.55, 0.035);
            }
        }
        if (runtime.age >= runtime.nextAttackAt && target != null) {""",
     "Sovereign mobility")
# Keep the objectives above the boss's collision volume; later placement refinement can
# select nearby solid block faces once the custom node renderer is integrated.
edit("gameplay/SovereignBossService.java",
     "            double radius = 10.0;",
     "            double radius = 8.0;",
     "objective radius")

print("Applied Heaven & Hell requested update foundation.")
