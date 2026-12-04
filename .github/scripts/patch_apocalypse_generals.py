from pathlib import Path
import sys

project = Path(sys.argv[1] if len(sys.argv) > 1 else "project/heaven-hell-fabric")
root = project / "src/main/java/com/kuku/heavenhell/apocalypse"
state_file = root / "ApocalypseEventState.java"
state = state_file.read_text(encoding="utf-8")

anchor = "    public int hellArmyAlive = 0;"
if "heavenCommanderDefeated" not in state:
    if state.count(anchor) != 1:
        raise SystemExit("Could not locate Apocalypse commander state anchor.")
    state = state.replace(anchor, anchor + """
    public boolean heavenCommanderDefeated = false;
    public boolean hellCommanderDefeated = false;
""")
    state = state.replace("        hellArmyAlive = 0;\n", "        hellArmyAlive = 0;\n        heavenCommanderDefeated = false;\n        hellCommanderDefeated = false;\n", 1)
    state_file.write_text(state, encoding="utf-8")

boss_source = r'''package com.kuku.heavenhell.apocalypse;

import net.fabricmc.fabric.api.entity.event.v1.ServerLivingEntityEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerBossEvent;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.BossEvent;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.monster.Evoker;
import net.minecraft.world.entity.monster.piglin.PiglinBrute;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.phys.AABB;

import java.util.Map;
import java.util.WeakHashMap;

/** Two original Apocalypse commanders. Their entities are event-owned and never drop loot. */
public final class ApocalypseGeneralService {
    private static final String BOSS_TAG = "apocalypse_general";
    private static final Map<MinecraftServer, Runtime> RUNTIMES = new WeakHashMap<>();

    private ApocalypseGeneralService() {}

    public static void register() {
        ServerTickEvents.END_SERVER_TICK.register(ApocalypseGeneralService::tick);
        ServerLivingEntityEvents.AFTER_DEATH.register((entity, source) -> {
            if (!(entity instanceof Mob mob) || !mob.getTags().contains(BOSS_TAG)
                    || !(mob.level() instanceof ServerLevel level)) return;
            ApocalypseEventState state = ApocalypseStateStore.get(level.getServer());
            if (mob.getTags().contains(tag(state.runId, ApocalypseEventState.Faction.HEAVEN))) {
                state.heavenCommanderDefeated = true;
            } else if (mob.getTags().contains(tag(state.runId, ApocalypseEventState.Faction.HELL))) {
                state.hellCommanderDefeated = true;
            }
            Runtime runtime = RUNTIMES.get(level.getServer());
            if (runtime != null) {
                if (mob.getTags().contains("apocalypse_general_heaven")) runtime.heaven.removeAllPlayers();
                if (mob.getTags().contains("apocalypse_general_hell")) runtime.hell.removeAllPlayers();
            }
            ApocalypseStateStore.save(level.getServer(), state);
            level.getServer().getPlayerList().broadcastSystemMessage(
                    Component.literal(mob.getName().getString() + " has fallen!").withStyle(ChatFormatting.GOLD), false);
        });
    }

    public static int summon(MinecraftServer server, ApocalypseEventState state,
                             ApocalypseEventState.Faction faction) {
        if (!state.active || state.paused) return -1;
        if (!state.celestialFortressGenerated || !state.infernalFortressGenerated) return -2;
        boolean heaven = faction == ApocalypseEventState.Faction.HEAVEN;
        if (heaven ? state.heavenCommanderDefeated : state.hellCommanderDefeated) return -3;
        String bossTag = tag(state.runId, faction);
        for (ServerLevel level : server.getAllLevels()) {
            for (Entity entity : level.getAllEntities()) {
                if (entity.getTags().contains(bossTag) && entity.isAlive()) return -4;
            }
        }

        ServerLevel level = server.overworld();
        int x = heaven ? state.celestialX + 64 : state.infernalX + 60;
        int z = heaven ? state.celestialZ + 82 : state.infernalZ + 86;
        int y = level.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, x, z);
        if (y <= level.getMinY() || y >= level.getMaxY() - 3) return 0;
        Mob boss = heaven
                ? EntityType.EVOKER.create(level, EntitySpawnReason.TRIGGERED)
                : EntityType.PIGLIN_BRUTE.create(level, EntitySpawnReason.TRIGGERED);
        if (boss == null) return 0;

        double health = heaven ? 720.0 : 820.0;
        double damage = heaven ? 19.0 : 23.0;
        double armor = heaven ? 18.0 : 22.0;
        set(boss, Attributes.MAX_HEALTH, health);
        set(boss, Attributes.ATTACK_DAMAGE, damage);
        set(boss, Attributes.ARMOR, armor);
        set(boss, Attributes.MOVEMENT_SPEED, heaven ? 0.34 : 0.38);
        boss.setHealth((float) health);
        boss.setPersistenceRequired();
        boss.setCanPickUpLoot(false);
        boss.addTag(BOSS_TAG);
        boss.addTag(bossTag);
        boss.addTag(heaven ? "apocalypse_general_heaven" : "apocalypse_general_hell");
        boss.addTag("apocalypse_run_" + state.runId);
        boss.setCustomName(Component.literal(heaven ? "AURELION, THE DAWN MARSHAL"
                : "VARKHAZ, THE ASHEN WARLORD").withStyle(heaven ? ChatFormatting.GOLD : ChatFormatting.DARK_RED));
        boss.setCustomNameVisible(true);
        if (heaven) {
            equip(boss, EquipmentSlot.MAINHAND, Items.GOLDEN_SWORD);
            equip(boss, EquipmentSlot.HEAD, Items.GOLDEN_HELMET);
            equip(boss, EquipmentSlot.CHEST, Items.DIAMOND_CHESTPLATE);
            equip(boss, EquipmentSlot.LEGS, Items.GOLDEN_LEGGINGS);
            equip(boss, EquipmentSlot.FEET, Items.GOLDEN_BOOTS);
        } else {
            equip(boss, EquipmentSlot.MAINHAND, Items.NETHERITE_AXE);
            equip(boss, EquipmentSlot.HEAD, Items.NETHERITE_HELMET);
            equip(boss, EquipmentSlot.CHEST, Items.NETHERITE_CHESTPLATE);
            equip(boss, EquipmentSlot.LEGS, Items.NETHERITE_LEGGINGS);
            equip(boss, EquipmentSlot.FEET, Items.NETHERITE_BOOTS);
        }
        for (EquipmentSlot slot : EquipmentSlot.values()) boss.setDropChance(slot, 0.0F);
        boss.snapTo(x + 0.5, y, z + 0.5, 0.0F, 0.0F);
        if (!level.addFreshEntity(boss)) return 0;
        Runtime runtime = RUNTIMES.computeIfAbsent(server, ignored -> new Runtime());
        ServerBossEvent bar = heaven ? runtime.heaven : runtime.hell;
        bar.setName(boss.getName());
        bar.setProgress(1.0F);
        for (ServerPlayer player : server.getPlayerList().getPlayers()) bar.addPlayer(player);
        ApocalypseStateStore.save(server, state);
        server.getPlayerList().broadcastSystemMessage(Component.literal(
                heaven ? "THE HEAVENS HAVE SENT AURELION, THE DAWN MARSHAL!"
                        : "HELL HAS UNLEASHED VARKHAZ, THE ASHEN WARLORD!").withStyle(
                        heaven ? ChatFormatting.YELLOW : ChatFormatting.RED), false);
        return 1;
    }

    public static int summonBoth(MinecraftServer server, ApocalypseEventState state) {
        int heaven = summon(server, state, ApocalypseEventState.Faction.HEAVEN);
        int hell = summon(server, state, ApocalypseEventState.Faction.HELL);
        return Math.max(0, heaven) + Math.max(0, hell);
    }

    public static int clear(MinecraftServer server, ApocalypseEventState state) {
        int removed = 0;
        for (ServerLevel level : server.getAllLevels()) {
            for (Entity entity : level.getAllEntities()) {
                if (entity instanceof Mob mob && mob.getTags().contains(BOSS_TAG)
                        && mob.getTags().contains("apocalypse_run_" + state.runId)) {
                    mob.discard();
                    removed++;
                }
            }
        }
        Runtime runtime = RUNTIMES.get(server);
        if (runtime != null) {
            runtime.heaven.removeAllPlayers();
            runtime.hell.removeAllPlayers();
        }
        return removed;
    }

    public static String status(MinecraftServer server, ApocalypseEventState state) {
        boolean heaven = false, hell = false;
        for (ServerLevel level : server.getAllLevels()) {
            for (Entity entity : level.getAllEntities()) {
                if (!entity.isAlive()) continue;
                if (entity.getTags().contains(tag(state.runId, ApocalypseEventState.Faction.HEAVEN))) heaven = true;
                if (entity.getTags().contains(tag(state.runId, ApocalypseEventState.Faction.HELL))) hell = true;
            }
        }
        return "Aurelion: " + (state.heavenCommanderDefeated ? "defeated" : heaven ? "alive" : "not summoned")
                + " | Varkhaz: " + (state.hellCommanderDefeated ? "defeated" : hell ? "alive" : "not summoned");
    }

    private static void tick(MinecraftServer server) {
        ApocalypseEventState state = ApocalypseStateStore.get(server);
        Runtime runtime = RUNTIMES.computeIfAbsent(server, ignored -> new Runtime());
        if (!state.active || state.paused) {
            runtime.heaven.removeAllPlayers();
            runtime.hell.removeAllPlayers();
            return;
        }
        for (ServerLevel level : server.getAllLevels()) {
            for (Entity entity : level.getAllEntities()) {
                if (!(entity instanceof Mob boss) || !boss.isAlive() || !boss.getTags().contains(BOSS_TAG)) continue;
                if (!boss.getTags().contains("apocalypse_run_" + state.runId)) {
                    boss.discard();
                    continue;
                }
                boolean heaven = boss.getTags().contains("apocalypse_general_heaven");
                ServerBossEvent bar = heaven ? runtime.heaven : runtime.hell;
                bar.setName(boss.getName());
                bar.setProgress(Math.max(0.0F, Math.min(1.0F, boss.getHealth() / boss.getMaxHealth())));
                for (ServerPlayer player : server.getPlayerList().getPlayers()) {
                    if (player.level() == level && player.distanceToSqr(boss) <= 96.0 * 96.0) bar.addPlayer(player);
                    else bar.removePlayer(player);
                }
                LivingEntity target = boss.getTarget();
                if (target == null || !target.isAlive() || boss.distanceToSqr(target) > 64.0 * 64.0) {
                    target = level.getEntitiesOfClass(LivingEntity.class, boss.getBoundingBox().inflate(48.0),
                            candidate -> candidate != boss && candidate.isAlive()
                                    && (candidate instanceof ServerPlayer p
                                    && !p.isCreative() && !p.isSpectator()
                                    && !state.playerFactions.getOrDefault(p.getUUID().toString(), "NEUTRAL")
                                    .equals(heaven ? "HEAVEN" : "HELL")
                                    || candidate instanceof Mob m && m.getTags().contains("apocalypse_army")
                                    && m.getTags().contains(heaven ? "apocalypse_hell" : "apocalypse_heaven")))
                            .stream().min(java.util.Comparator.comparingDouble(boss::distanceToSqr)).orElse(null);
                    boss.setTarget(target);
                }
            }
        }
    }

    private static void set(Mob mob, net.minecraft.core.Holder<net.minecraft.world.entity.ai.attributes.Attribute> key,
                            double value) {
        AttributeInstance attribute = mob.getAttribute(key);
        if (attribute != null) attribute.setBaseValue(value);
    }

    private static void equip(Mob mob, EquipmentSlot slot, net.minecraft.world.item.Item item) {
        mob.setItemSlot(slot, new ItemStack(item));
    }

    private static String tag(long run, ApocalypseEventState.Faction faction) {
        return "apocalypse_general_" + faction.name().toLowerCase(java.util.Locale.ROOT) + "_" + run;
    }

    private static final class Runtime {
        private final ServerBossEvent heaven = new ServerBossEvent(
                Component.literal("Aurelion, the Dawn Marshal"), BossEvent.BossBarColor.YELLOW, BossEvent.BossBarOverlay.PROGRESS);
        private final ServerBossEvent hell = new ServerBossEvent(
                Component.literal("Varkhaz, the Ashen Warlord"), BossEvent.BossBarColor.RED, BossEvent.BossBarOverlay.PROGRESS);
    }
}
'''
(root / "ApocalypseGeneralService.java").write_text(boss_source, encoding="utf-8")

mod_file = root / "ApocalypseMod.java"
mod = mod_file.read_text(encoding="utf-8")
if "ApocalypseGeneralService.register()" not in mod:
    mod = mod.replace("        ApocalypseFortressService.register();",
                      "        ApocalypseFortressService.register();\n        ApocalypseGeneralService.register();")
    mod_file.write_text(mod, encoding="utf-8")

commands_file = root / "ApocalypseCommands.java"
commands = commands_file.read_text(encoding="utf-8")
register_method_end = commands.index("\n    private static int start(")
register_body_start = commands.index("    public static void register(")
register_close = commands.rfind("    }", register_body_start, register_method_end)
if 'Commands.literal("general")' not in commands:
    extra = r'''
        dispatcher.register(Commands.literal("apocalypse")
                .then(Commands.literal("general")
                        .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                        .then(Commands.literal("status").executes(context -> {
                            ApocalypseEventState state = ApocalypseStateStore.get(context.getSource().getServer());
                            context.getSource().sendSuccess(() -> Component.literal(
                                    ApocalypseGeneralService.status(context.getSource().getServer(), state)), false);
                            return Command.SINGLE_SUCCESS;
                        }))
                        .then(Commands.literal("clear").executes(context -> {
                            ApocalypseEventState state = ApocalypseStateStore.get(context.getSource().getServer());
                            int removed = ApocalypseGeneralService.clear(context.getSource().getServer(), state);
                            context.getSource().sendSuccess(() -> Component.literal("Removed " + removed + " Apocalypse generals."), true);
                            return Command.SINGLE_SUCCESS;
                        }))
                        .then(Commands.literal("summon")
                                .then(Commands.literal("heaven").executes(context -> summonGeneral(
                                        context.getSource(), ApocalypseEventState.Faction.HEAVEN)))
                                .then(Commands.literal("hell").executes(context -> summonGeneral(
                                        context.getSource(), ApocalypseEventState.Faction.HELL)))
                                .then(Commands.literal("both").executes(context -> summonBothGenerals(context.getSource()))))));
'''
    commands = commands[:register_close] + "\n" + extra + commands[register_close:]

if "private static int summonGeneral(" not in commands:
    method_anchor = "    private static int start("
    methods = r'''    private static int summonGeneral(CommandSourceStack source, ApocalypseEventState.Faction faction) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        int result = ApocalypseGeneralService.summon(source.getServer(), state, faction);
        if (result == 1) {
            source.sendSuccess(() -> Component.literal("The " + faction.name().toLowerCase(Locale.ROOT) + " commander has entered the battlefield."), true);
            return Command.SINGLE_SUCCESS;
        }
        String reason = switch (result) {
            case -1 -> "The Apocalypse must be active and unpaused.";
            case -2 -> "Generate both fortresses first.";
            case -3 -> "That commander has already been defeated this run.";
            case -4 -> "That commander is already alive.";
            default -> "Could not find a safe spawn position for the commander.";
        };
        source.sendFailure(Component.literal(reason));
        return 0;
    }

    private static int summonBothGenerals(CommandSourceStack source) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        int count = ApocalypseGeneralService.summonBoth(source.getServer(), state);
        source.sendSuccess(() -> Component.literal("Summoned " + count + " Apocalypse commander(s)."), true);
        return count > 0 ? Command.SINGLE_SUCCESS : 0;
    }

'''
    commands = commands.replace(method_anchor, methods + method_anchor, 1)

# Automatically call both generals once when the Final Confrontation stage begins.
stage_anchor = "        ApocalypseStateStore.save(source.getServer(), state);\n        source.sendSuccess(() -> Component.literal(\"Apocalypse run #\" + state.runId + \" advanced to \""
if "ApocalypseGeneralService.summonBoth(source.getServer(), state);" not in commands:
    if commands.count(stage_anchor) != 1:
        raise SystemExit("Could not locate Apocalypse stage transition hook.")
    commands = commands.replace(stage_anchor,
        "        if (requestedStage == ApocalypseEventState.Stage.CONFRONTATION) {\n"
        "            ApocalypseGeneralService.summonBoth(source.getServer(), state);\n"
        "        }\n" + stage_anchor, 1)

commands_file.write_text(commands, encoding="utf-8")
print("Applied original Apocalypse generals Aurelion and Varkhaz, boss bars, faction targeting, defeat tracking and admin summon controls.")
