#!/usr/bin/env python3
"""Add natural Sovereign world events and crafted, deliberate summon relics."""
from pathlib import Path
import json
import sys

root = Path(sys.argv[1])
java = root / "src/main/java/com/kuku/heavenhell"
res = root / "src/main/resources"

# --- New server-authoritative event / ritual service ---
event_service = r'''package com.kuku.heavenhell.gameplay;

import com.kuku.heavenhell.HeavenHell;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.util.RandomSource;
import net.minecraft.world.phys.Vec3;

import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.WeakHashMap;

/** Rare natural incursions plus one-use player rituals. All scheduling and spawning is server-side. */
public final class SovereignEventService {
    private static final RandomSource RANDOM = RandomSource.create();
    private static final Map<MinecraftServer, Long> NEXT_NATURAL_EVENT = new WeakHashMap<>();
    private static final List<PendingEvent> PENDING = new ArrayList<>();
    private static final long FIRST_EVENT_DELAY = 36_000L; // 30 minutes after server start
    private static final long MIN_EVENT_INTERVAL = 24_000L; // 20 minutes
    private static final long EVENT_INTERVAL_VARIANCE = 12_000L; // up to 30 minutes

    private SovereignEventService() {}

    public static void register() {
        ServerTickEvents.END_SERVER_TICK.register(SovereignEventService::tick);
    }

    /** Called by the crafted beacon / sigil. The item is consumed only if the ritual is accepted. */
    public static boolean startRitual(ServerPlayer player, String boss) {
        ServerLevel level = (ServerLevel) player.level();
        if (!isCorrectDimension(level, boss)) {
            player.displayClientMessage(Component.literal("§cThat Sovereign can only be called in its own realm: Seraphiel in the Overworld, Malachar in the Nether."), false);
            return false;
        }
        boolean started = beginEvent(level, player.position(), boss, 200, "§6A summoning relic answers your call!", 14.0, 26.0);
        if (!started) player.displayClientMessage(Component.literal("§cA Sovereign is already active, another rift is forming, or no safe summoning ground could be found."), false);
        return started;
    }

    /** Admin command entry point for testing or orchestrating an encounter. */
    public static boolean startAdminEvent(ServerLevel level, Vec3 origin, String boss) {
        if (!isCorrectDimension(level, boss)) return false;
        return beginEvent(level, origin, boss, 120, "§6A Sovereign ritual has been commanded!", 14.0, 26.0);
    }

    private static boolean beginEvent(ServerLevel level, Vec3 origin, String boss, int countdown,
                                      String announcement, double minRadius, double maxRadius) {
        String key = normalizeBoss(boss);
        if (key == null || !PENDING.isEmpty() || SovereignBossService.isBossActive(level.getServer(), key)) return false;
        Vec3 spawn = findSafePosition(level, origin, minRadius, maxRadius);
        if (spawn == null) return false;
        PENDING.add(new PendingEvent(level, spawn, key, countdown));
        announce(level, announcement + (key.equals("seraphiel")
                ? " §bThe heavens are gathering above the Overworld…"
                : " §cThe Nether is tearing open…"));
        return true;
    }

    private static void tick(MinecraftServer server) {
        long now = server.overworld().getGameTime();
        Long next = NEXT_NATURAL_EVENT.get(server);
        if (next == null) {
            NEXT_NATURAL_EVENT.put(server, now + FIRST_EVENT_DELAY);
        } else if (now >= next) {
            if (PENDING.isEmpty() && tryStartNaturalEvent(server)) {
                NEXT_NATURAL_EVENT.put(server, now + MIN_EVENT_INTERVAL + RANDOM.nextInt((int) EVENT_INTERVAL_VARIANCE + 1));
            } else {
                // Don't spin every tick when the right dimension has no players or a boss is active.
                NEXT_NATURAL_EVENT.put(server, now + 1_200L);
            }
        }

        Iterator<PendingEvent> iterator = PENDING.iterator();
        while (iterator.hasNext()) {
            PendingEvent event = iterator.next();
            if (event.level.getServer() != server) {
                iterator.remove();
                continue;
            }
            boolean holy = event.boss.equals("seraphiel");
            var particle = holy ? ParticleTypes.END_ROD : ParticleTypes.SOUL_FIRE_FLAME;
            if (event.ticksLeft % 10 == 0) {
                event.level.sendParticles(particle, event.position.x, event.position.y + 1.2,
                        event.position.z, 10, 0.65, 0.7, 0.65, 0.025);
            }
            if (event.ticksLeft == 200 || event.ticksLeft == 100 || event.ticksLeft == 40 || event.ticksLeft == 20) {
                announce(event.level, event.ticksLeft <= 40
                        ? (holy ? "§bSERAPHIEL IS DESCENDING — PREPARE YOURSELVES!" : "§cMALACHAR IS EMERGING — FLEE OR FIGHT!")
                        : (holy ? "§bA celestial rift is widening…" : "§cAn infernal breach is widening…"));
            }
            if (--event.ticksLeft <= 0) {
                if (SovereignBossService.spawnBoss(event.level, event.position, event.boss)) {
                    announce(event.level, holy
                            ? "§b✦ SERAPHIEL, THE FIRST SERAPH, HAS DESCENDED!"
                            : "§c☠ MALACHAR, THE INFERNAL SOVEREIGN, HAS RISEN!");
                } else {
                    announce(event.level, "§eThe unstable rift collapses before the Sovereign can cross.");
                }
                iterator.remove();
            }
        }
    }

    private static boolean tryStartNaturalEvent(MinecraftServer server) {
        List<ServerPlayer> overworld = new ArrayList<>();
        List<ServerPlayer> nether = new ArrayList<>();
        for (ServerPlayer player : server.getPlayerList().getPlayers()) {
            if (!player.isAlive() || player.isSpectator()) continue;
            if (player.level().dimension().equals(Level.OVERWORLD)) overworld.add(player);
            else if (player.level().dimension().equals(Level.NETHER)) nether.add(player);
        }
        List<ServerPlayer> candidates = new ArrayList<>();
        if (!overworld.isEmpty() && !SovereignBossService.isBossActive(server, "seraphiel")) candidates.addAll(overworld);
        if (!nether.isEmpty() && !SovereignBossService.isBossActive(server, "malachar")) candidates.addAll(nether);
        if (candidates.isEmpty()) return false;
        ServerPlayer chosen = candidates.get(RANDOM.nextInt(candidates.size()));
        boolean holy = chosen.level().dimension().equals(Level.OVERWORLD);
        String boss = holy ? "seraphiel" : "malachar";
        return beginEvent((ServerLevel) chosen.level(), chosen.position(), boss, 600,
                holy ? "§b✦ CELESTIAL INCURSION DETECTED!" : "§c☠ INFERNAL BREACH DETECTED!",
                36.0, 54.0);
    }

    private static Vec3 findSafePosition(ServerLevel level, Vec3 origin, double minRadius, double maxRadius) {
        for (int attempt = 0; attempt < 36; attempt++) {
            double angle = RANDOM.nextDouble() * Math.PI * 2.0;
            double radius = minRadius + RANDOM.nextDouble() * (maxRadius - minRadius);
            int x = (int) Math.floor(origin.x + Math.cos(angle) * radius);
            int z = (int) Math.floor(origin.z + Math.sin(angle) * radius);
            if (!level.hasChunkAt(new BlockPos(x, level.getMinY(), z))) continue;
            int y = level.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, x, z);
            if (y <= level.getMinY() + 1 || y >= level.getMaxY() - 2) continue;
            BlockPos feet = new BlockPos(x, y, z);
            BlockPos floor = feet.below();
            if (!level.getBlockState(floor).isFaceSturdy(level, floor, Direction.UP)) continue;
            if (!level.getBlockState(feet).isAir() || !level.getBlockState(feet.above()).isAir()) continue;
            if (!level.getFluidState(feet).isEmpty() || !level.getFluidState(feet.above()).isEmpty()) continue;
            return Vec3.atBottomCenterOf(feet);
        }
        return null;
    }

    private static boolean isCorrectDimension(ServerLevel level, String boss) {
        String key = normalizeBoss(boss);
        return key != null && (key.equals("seraphiel")
                ? level.dimension().equals(Level.OVERWORLD)
                : level.dimension().equals(Level.NETHER));
    }

    private static String normalizeBoss(String boss) {
        if (boss == null) return null;
        return switch (boss.toLowerCase()) {
            case "seraphiel", "celestial", "celestial_beacon" -> "seraphiel";
            case "malachar", "infernal", "infernal_sigil" -> "malachar";
            default -> null;
        };
    }

    private static void announce(ServerLevel level, String message) {
        for (ServerPlayer player : level.getServer().getPlayerList().getPlayers()) {
            if (player.level() == level) player.displayClientMessage(Component.literal(message), false);
        }
        HeavenHell.LOGGER.info("[Sovereign Event] {} ({})", message.replaceAll("§.", ""), level.dimension().toString());
    }

    private static final class PendingEvent {
        final ServerLevel level;
        final Vec3 position;
        final String boss;
        int ticksLeft;
        PendingEvent(ServerLevel level, Vec3 position, String boss, int ticksLeft) {
            this.level = level;
            this.position = position;
            this.boss = boss;
            this.ticksLeft = ticksLeft;
        }
    }
}
'''
(java / "gameplay/SovereignEventService.java").write_text(event_service, encoding="utf-8")

# --- Dedicated one-use ritual item ---
summon_item = r'''package com.kuku.heavenhell.items;

import com.kuku.heavenhell.gameplay.SovereignEventService;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.InteractionResult;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.TooltipFlag;
import net.minecraft.world.item.component.TooltipDisplay;
import net.minecraft.world.level.Level;

import java.util.function.Consumer;

/** One-use catalyst that opens a short, telegraphed Sovereign summoning rift. */
public final class SovereignSummonItem extends Item {
    private final String boss;
    private final String description;

    public SovereignSummonItem(Properties properties, String boss, String description) {
        super(properties);
        this.boss = boss;
        this.description = description;
    }

    @Override
    public void appendHoverText(ItemStack stack, Item.TooltipContext context, TooltipDisplay display,
                                Consumer<Component> textConsumer, TooltipFlag flag) {
        textConsumer.accept(Component.translatable(description));
    }

    @Override
    public InteractionResult use(Level level, Player player, InteractionHand hand) {
        if (!(player instanceof ServerPlayer serverPlayer)) return InteractionResult.SUCCESS;
        if (!SovereignEventService.startRitual(serverPlayer, boss)) return InteractionResult.FAIL;
        if (!serverPlayer.getAbilities().instabuild) serverPlayer.getItemInHand(hand).shrink(1);
        return InteractionResult.SUCCESS;
    }
}
'''
(java / "items/SovereignSummonItem.java").write_text(summon_item, encoding="utf-8")

# --- Expose active-state query to event service ---
boss_path = java / "gameplay/SovereignBossService.java"
boss = boss_path.read_text(encoding="utf-8")
needle = '''    private static boolean hasActiveBoss(MinecraftServer server, String tag) {'''
replacement = '''    public static boolean isBossActive(MinecraftServer server, String requested) {
        String tag = "seraphiel".equalsIgnoreCase(requested) ? SERAPHIEL_TAG
                : "malachar".equalsIgnoreCase(requested) ? MALACHAR_TAG : null;
        return tag != null && hasActiveBoss(server, tag);
    }

    private static boolean hasActiveBoss(MinecraftServer server, String tag) {'''
if "public static boolean isBossActive(" not in boss:
    if needle not in boss: raise SystemExit("Could not find Sovereign active-boss insertion point")
    boss = boss.replace(needle, replacement, 1)
boss_path.write_text(boss, encoding="utf-8")

# --- Register two summon artifacts ---
items_path = java / "items/ModItems.java"
items = items_path.read_text(encoding="utf-8")
if "SovereignSummonItem" not in items:
    items = items.replace("import com.kuku.heavenhell.data.Race;", "import com.kuku.heavenhell.data.Race;\nimport com.kuku.heavenhell.items.SovereignSummonItem;")
needle = '''    private ModItems() {}'''
addition = '''    public static final Item CELESTIAL_BEACON = register("celestial_beacon",
            properties -> new SovereignSummonItem(properties, "seraphiel", "item.heavenhell.celestial_beacon.desc"),
            new Item.Properties().stacksTo(1).rarity(Rarity.EPIC).fireResistant());
    public static final Item INFERNAL_SIGIL = register("infernal_sigil",
            properties -> new SovereignSummonItem(properties, "malachar", "item.heavenhell.infernal_sigil.desc"),
            new Item.Properties().stacksTo(1).rarity(Rarity.EPIC).fireResistant());

    private ModItems() {}'''
if "CELESTIAL_BEACON" not in items:
    if needle not in items: raise SystemExit("Could not find ModItems registration insertion point")
    items = items.replace(needle, addition, 1)
# Place ritual items in ingredients tab, with other rare artifacts.
needle = '''            entries.accept(INFERNAL_PURIFICATION);
            // Deliberately omitted from creative tabs: admins grant it or the quest awards it.'''
replacement = '''            entries.accept(INFERNAL_PURIFICATION);
            entries.accept(CELESTIAL_BEACON);
            entries.accept(INFERNAL_SIGIL);
            // Deliberately omitted from creative tabs: admins grant it or the quest awards it.'''
if "entries.accept(CELESTIAL_BEACON)" not in items:
    if needle not in items: raise SystemExit("Could not find ModItems ingredient-tab insertion point")
    items = items.replace(needle, replacement, 1)
items_path.write_text(items, encoding="utf-8")

# --- Initialize event service ---
main_path = java / "HeavenHell.java"
main = main_path.read_text(encoding="utf-8")
if "SovereignEventService" not in main:
    main = main.replace("import com.kuku.heavenhell.gameplay.SovereignBossService;", "import com.kuku.heavenhell.gameplay.SovereignBossService;\nimport com.kuku.heavenhell.gameplay.SovereignEventService;")
    needle = "        SovereignBossService.register();"
    if needle not in main: raise SystemExit("Could not find HeavenHell service registration point")
    main = main.replace(needle, needle + "\n        SovereignEventService.register();", 1)
main_path.write_text(main, encoding="utf-8")

# --- Add command controls: test event start and admin-grant ritual items ---
command_path = java / "command/HeavenHellCommands.java"
commands = command_path.read_text(encoding="utf-8")
needle = '''                .then(Commands.literal("despawn")'''
insert = '''                .then(Commands.literal("event")
                    .then(Commands.literal("start")
                        .then(Commands.argument("boss", com.mojang.brigadier.arguments.StringArgumentType.word())
                            .suggests((c, b) -> net.minecraft.commands.SharedSuggestionProvider.suggest(new String[]{"seraphiel", "malachar"}, b))
                            .executes(ctx -> {
                                String id = com.mojang.brigadier.arguments.StringArgumentType.getString(ctx, "boss");
                                if (!com.kuku.heavenhell.gameplay.SovereignEventService.startAdminEvent(
                                        ctx.getSource().getLevel(), ctx.getSource().getPosition(), id)) {
                                    ctx.getSource().sendFailure(Component.literal("Could not start that event. Check the dimension, active bosses, and nearby safe ground."));
                                    return 0;
                                }
                                ctx.getSource().sendSuccess(() -> Component.literal("Started the " + id + " summoning event."), true);
                                return 1;
                            }))))
                .then(Commands.literal("item")
                    .then(Commands.literal("give")
                        .then(Commands.argument("player", EntityArgument.player())
                            .then(Commands.argument("item", com.mojang.brigadier.arguments.StringArgumentType.word())
                                .suggests((c, b) -> net.minecraft.commands.SharedSuggestionProvider.suggest(new String[]{"celestial_beacon", "infernal_sigil"}, b))
                                .executes(ctx -> {
                                    ServerPlayer target = EntityArgument.getPlayer(ctx, "player");
                                    String id = com.mojang.brigadier.arguments.StringArgumentType.getString(ctx, "item");
                                    net.minecraft.world.item.Item item = switch (id) {
                                        case "celestial_beacon" -> com.kuku.heavenhell.items.ModItems.CELESTIAL_BEACON;
                                        case "infernal_sigil" -> com.kuku.heavenhell.items.ModItems.INFERNAL_SIGIL;
                                        default -> null;
                                    };
                                    if (item == null) { ctx.getSource().sendFailure(Component.literal("Unknown Sovereign summon item.")); return 0; }
                                    net.minecraft.world.item.ItemStack stack = new net.minecraft.world.item.ItemStack(item);
                                    if (!target.getInventory().add(stack)) target.drop(stack, false);
                                    ctx.getSource().sendSuccess(() -> Component.literal("Granted " + id + " to " + target.getName().getString() + "."), true);
                                    return 1;
                                })))))
                .then(Commands.literal("despawn")'''
if 'Commands.literal("event")' not in commands:
    if needle not in commands: raise SystemExit("Could not find Sovereign boss command insertion point")
    commands = commands.replace(needle, insert, 1)
command_path.write_text(commands, encoding="utf-8")

# --- Recipes, models and names ---
recipe_dir = res / "data/heavenhell/recipe"
model_dir = res / "assets/heavenhell/models/item"
recipe_dir.mkdir(parents=True, exist_ok=True)
model_dir.mkdir(parents=True, exist_ok=True)
recipes = {
    "celestial_beacon": {
        "type": "minecraft:crafting_shaped", "category": "misc",
        "pattern": ["GCG", "ENE", "G G"],
        "key": {
            "G": {"item": "minecraft:gold_block"},
            "C": {"item": "heavenhell:celestial_core"},
            "E": {"item": "minecraft:ender_eye"},
            "N": {"item": "minecraft:nether_star"}
        },
        "result": {"id": "heavenhell:celestial_beacon", "count": 1}
    },
    "infernal_sigil": {
        "type": "minecraft:crafting_shaped", "category": "misc",
        "pattern": ["OIO", "BNE", "O O"],
        "key": {
            "O": {"item": "minecraft:obsidian"},
            "I": {"item": "heavenhell:infernal_core"},
            "B": {"item": "minecraft:blaze_powder"},
            "N": {"item": "minecraft:nether_star"},
            "E": {"item": "minecraft:magma_cream"}
        },
        "result": {"id": "heavenhell:infernal_sigil", "count": 1}
    }
}
for name, data in recipes.items():
    (recipe_dir / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

(model_dir / "celestial_beacon.json").write_text(json.dumps({"parent": "minecraft:item/nether_star"}, indent=2) + "\n", encoding="utf-8")
(model_dir / "infernal_sigil.json").write_text(json.dumps({"parent": "minecraft:item/ender_eye"}, indent=2) + "\n", encoding="utf-8")
lang_path = res / "assets/heavenhell/lang/en_us.json"
lang = json.loads(lang_path.read_text(encoding="utf-8"))
lang.update({
    "item.heavenhell.celestial_beacon": "Celestial Beacon",
    "item.heavenhell.celestial_beacon.desc": "A one-use summoning relic. Right-click in the Overworld to open a celestial rift and call Seraphiel.",
    "item.heavenhell.infernal_sigil": "Infernal Sigil",
    "item.heavenhell.infernal_sigil.desc": "A one-use summoning relic. Right-click in the Nether to open an infernal breach and call Malachar."
})
lang_path.write_text(json.dumps(lang, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

# --- Bump dev version ---
version_path = root / "gradle.properties"
version = version_path.read_text(encoding="utf-8")
if "mod_version=1.0.1-dev" in version:
    version = version.replace("mod_version=1.0.1-dev", "mod_version=1.0.2-dev", 1)
elif "mod_version=1.0.2-dev" not in version:
    raise SystemExit("Unexpected mod_version; refusing to overwrite an unknown version")
version_path.write_text(version, encoding="utf-8")

print("Added scheduled Overworld/Nether Sovereign events, summon relics, crafting recipes, and admin controls (1.0.2-dev).")
