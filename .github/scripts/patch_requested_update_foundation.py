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
import net.minecraft.class_1282;
import net.minecraft.class_1309;
import net.minecraft.class_2170;
import net.minecraft.class_2186;
import net.minecraft.class_2561;
import net.minecraft.class_3222;
import net.minecraft.class_5218;
import net.minecraft.server.MinecraftServer;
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
            dispatcher.register(class_2170.method_9247("trust")
                .then(class_2170.method_9244("player", class_2186.method_9305()).executes(ctx -> {
                    class_3222 actor = ctx.getSource().method_9207();
                    class_3222 target = class_2186.method_9315(ctx, "player");
                    if (actor == target) {
                        actor.method_7353(class_2561.method_43470("You cannot trust yourself."), false);
                        return 0;
                    }
                    trust(actor.method_5667(), target.method_5667());
                    actor.method_7353(class_2561.method_43470("§aYou will no longer harm " + target.method_5477().getString() + "."), false);
                    return 1;
                })));
            dispatcher.register(class_2170.method_9247("untrust")
                .then(class_2170.method_9244("player", class_2186.method_9305()).executes(ctx -> {
                    class_3222 actor = ctx.getSource().method_9207();
                    class_3222 target = class_2186.method_9315(ctx, "player");
                    boolean removed = untrust(actor.method_5667(), target.method_5667());
                    actor.method_7353(class_2561.method_43470(removed
                        ? "§eYou may now harm " + target.method_5477().getString() + "."
                        : "§7That player was not trusted."), false);
                    return 1;
                })));
        });
        ServerLifecycleEvents.SERVER_STARTED.register(TrustService::load);
        ServerLifecycleEvents.SERVER_STOPPING.register(server -> save());
        ServerLivingEntityEvents.ALLOW_DAMAGE.register(TrustService::allowDamage);
    }

    private static synchronized void load(MinecraftServer server) {
        file = server.method_27050(class_5218.field_24188).resolve("data/heavenhell_trust.json");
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

    private static boolean allowDamage(class_1309 victim, class_1282 source, float amount) {
        if (!(victim instanceof class_3222 protectedPlayer)) return true;
        if (!(source.method_5529() instanceof class_3222 attacker)) return true;
        return !isTrusted(attacker.method_5667(), protectedPlayer.method_5667());
    }
}
'''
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
     "        PlayerData data = HeavenHell.DATA.get(actor.method_5667());\n        int amount = Math.max(-100, Math.min(100, requestedAmount));",
     """        PlayerData data = HeavenHell.DATA.get(actor.method_5667());
        int amount = Math.max(-100, Math.min(100, requestedAmount));
        if (event == KarmaEvent.PLAYER_KILL && target != null) {
            Race killerRace = data.race;
            Race victimRace = HeavenHell.DATA.get(target.method_5667()).race;
            int pvpDelta = Math.max(1, Math.abs(HeavenHell.CONFIG.karmaPlayerKill));
            amount = victimRace == Race.DEMON ? pvpDelta
                    : victimRace == Race.ANGEL ? -pvpDelta
                    : killerRace == Race.ANGEL ? 0 : -pvpDelta;
        }""",
     "race-specific PvP karma")

# Give both Sovereigns an occasional gap-closing leap/dash instead of relying only on walking.
edit("gameplay/SovereignBossService.java",
     "        class_3222 target = nearestPlayer(boss, 48.0);\n        if (target != null) boss.method_5980(target);",
     """        class_3222 target = nearestPlayer(boss, 48.0);
        if (target != null) {
            boss.method_5980(target);
            int mobilityInterval = runtime.seraphiel ? 100 : 80;
            if (runtime.age % mobilityInterval == 0) {
                class_243 direction = target.method_73189().method_1020(boss.method_73189()).method_1029();
                double horizontalBoost = runtime.seraphiel ? 0.62 : 0.82;
                double verticalBoost = runtime.seraphiel ? 0.48 : 0.34;
                boss.method_18799(boss.method_18798().method_1019(direction.method_1021(horizontalBoost))
                        .method_1031(0.0, verticalBoost, 0.0));
                ((class_3218) boss.method_73183()).method_65096(
                        runtime.seraphiel ? class_2398.field_11207 : class_2398.field_22246,
                        boss.method_23317(), boss.method_23318() + 1.0, boss.method_23321(),
                        28, 0.55, 0.65, 0.55, 0.035);
            }
        }""",
     "Sovereign mobility")

# Keep the objectives above the boss's collision volume; later placement refinement can
# select nearby solid block faces once the custom node renderer is integrated.
edit("gameplay/SovereignBossService.java",
     "            double radius = 10.0;",
     "            double radius = 8.0;",
     "objective radius")
edit("gameplay/SovereignBossService.java",
     "            node.method_5814(x, boss.method_23318() + 0.5, z);",
     "            node.method_5814(x, boss.method_23318() + 3.0, z);",
     "objective vertical placement")
print("Applied Heaven & Hell requested update foundation.")
