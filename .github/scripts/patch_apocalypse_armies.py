from pathlib import Path
import sys

project = Path(sys.argv[1] if len(sys.argv) > 1 else "project/heaven-hell-fabric")
java_root = project / "src/main/java/com/kuku/heavenhell/apocalypse"

state_file = java_root / "ApocalypseEventState.java"
state = state_file.read_text(encoding="utf-8")
state_anchor = "    public Map<String, String> playerFactions = new LinkedHashMap<>();"
state_addition = state_anchor + """
    /** Original scoreboard teams are restored when the event ends. Keys are player UUID strings. */
    public Map<String, String> originalPlayerTeams = new LinkedHashMap<>();
    public Map<String, String> playerScoreboardNames = new LinkedHashMap<>();
    public int heavenArmyAlive = 0;
    public int hellArmyAlive = 0;
"""
if "originalPlayerTeams" not in state:
    if state.count(state_anchor) != 1:
        raise SystemExit("Could not locate Apocalypse player faction state insertion point.")
    state = state.replace(state_anchor, state_addition)
    state = state.replace(
        "        playerFactions.clear();\n",
        "        playerFactions.clear();\n        heavenArmyAlive = 0;\n        hellArmyAlive = 0;\n",
        1
    )
    normalize_anchor = "        if (playerFactions == null) playerFactions = new LinkedHashMap<>();"
    if state.count(normalize_anchor) != 1:
        raise SystemExit("Could not locate Apocalypse state normalization insertion point.")
    state = state.replace(normalize_anchor, normalize_anchor + """
        if (originalPlayerTeams == null) originalPlayerTeams = new LinkedHashMap<>();
        if (playerScoreboardNames == null) playerScoreboardNames = new LinkedHashMap<>();
        heavenArmyAlive = Math.max(0, Math.min(256, heavenArmyAlive));
        hellArmyAlive = Math.max(0, Math.min(256, hellArmyAlive));
""")
    state_file.write_text(state, encoding="utf-8")

army_source = r'''package com.kuku.heavenhell.apocalypse;

import net.fabricmc.fabric.api.entity.event.v1.ServerLivingEntityEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import net.fabricmc.fabric.api.loot.v3.LootTableEvents;
import net.minecraft.ChatFormatting;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.particles.ParticleOptions;
import net.minecraft.core.particles.ParticleTypes;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.storage.loot.LootContext;
import net.minecraft.world.level.storage.loot.parameters.LootContextParams;
import net.minecraft.world.scores.PlayerTeam;
import net.minecraft.world.scores.Scoreboard;
import net.minecraft.world.phys.AABB;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.WeakHashMap;
import java.util.concurrent.ThreadLocalRandom;

/**
 * Event-only Heaven and Hell armies.
 *
 * Uses vanilla mob bodies and their normal melee/ranged goals. This avoids
 * custom entity registration and client renderer dependencies while still
 * providing real, server-authoritative combatants.
 */
public final class ApocalypseArmyService {
    private static final Logger LOGGER = LoggerFactory.getLogger("HeavenAndHell/Apocalypse");
    private static final String ARMY_TAG = "apocalypse_army";
    private static final int MAX_LIVE_PER_FACTION = 32;
    private static final int TARGET_REFRESH_TICKS = 20;
    private static final int TARGET_RANGE = 48;
    private static final Map<MinecraftServer, ArmyRuntime> RUNTIMES = new WeakHashMap<>();

    private ApocalypseArmyService() {
    }

    public static void register() {
        ServerTickEvents.END_SERVER_TICK.register(ApocalypseArmyService::tick);
        ServerLivingEntityEvents.AFTER_DEATH.register(ApocalypseArmyService::onArmyDeath);
        net.fabricmc.fabric.api.event.lifecycle.v1.ServerEntityEvents.ENTITY_LOAD.register((entity, level) -> {
            if (entity instanceof Mob mob && mob.getTags().contains(ARMY_TAG)) {
                ApocalypseEventState state = ApocalypseStateStore.get(level.getServer());
                if (!state.active || !mob.getTags().contains(runTag(state.runId))) {
                    level.getServer().getScoreboard().removePlayerFromTeam(mob.getScoreboardName());
                    mob.discard();
                } else if (state.paused) {
                    mob.setNoAi(true);
                }
            }
        });
        LootTableEvents.MODIFY_DROPS.register((table, context, drops) -> {
            Entity entity = context.getOptionalParameter(LootContextParams.THIS_ENTITY);
            if (entity != null && entity.getTags().contains(ARMY_TAG)) {
                // Army troops are battlefield units, not a new loot or material farm.
                drops.clear();
            }
        });
    }

    public static void onPlayerJoin(MinecraftServer server, ServerPlayer player) {
        ApocalypseEventState state = ApocalypseStateStore.get(server);
        String playerId = player.getUUID().toString();
        if (state.active) {
            String factionName = state.playerFactions.get(playerId);
            if (factionName != null) {
                try {
                    assignPlayer(server, state, player, ApocalypseEventState.Faction.valueOf(factionName));
                    ApocalypseStateStore.save(server, state);
                } catch (IllegalArgumentException ignored) {
                    LOGGER.warn("Ignoring invalid saved Apocalypse faction '{}' for player {}", factionName, player.getName().getString());
                }
            }
        } else if (state.originalPlayerTeams.containsKey(playerId)) {
            restoreOnePlayer(server, state, playerId);
            ApocalypseStateStore.save(server, state);
        }
    }

    public static void assignPlayer(MinecraftServer server, ApocalypseEventState state,
                                    ServerPlayer player, ApocalypseEventState.Faction faction) {
        Scoreboard scoreboard = server.getScoreboard();
        String playerId = player.getUUID().toString();
        String scoreboardName = player.getScoreboardName();

        if (!state.originalPlayerTeams.containsKey(playerId)) {
            PlayerTeam previous = scoreboard.getPlayersTeam(scoreboardName);
            state.originalPlayerTeams.put(playerId, previous == null ? "" : previous.getName());
        }
        state.playerScoreboardNames.put(playerId, scoreboardName);
        scoreboard.addPlayerToTeam(scoreboardName, getOrCreateTeam(scoreboard, state.runId, faction));
    }

    public static void setPaused(MinecraftServer server, long runId, boolean paused) {
        String runTag = runTag(runId);
        for (ServerLevel level : server.getAllLevels()) {
            for (Entity entity : level.getAllEntities()) {
                if (entity instanceof Mob mob && mob.getTags().contains(ARMY_TAG)
                        && mob.getTags().contains(runTag)) {
                    mob.setNoAi(paused);
                }
            }
        }
        ArmyRuntime runtime = RUNTIMES.computeIfAbsent(server, ignored -> new ArmyRuntime());
        runtime.aiPaused = paused;
    }

    public static void applyPausedState(MinecraftServer server) {
        ApocalypseEventState state = ApocalypseStateStore.get(server);
        if (state.active && state.paused) {
            setPaused(server, state.runId, true);
        }
    }

    public static int spawnManual(MinecraftServer server, ApocalypseEventState state,
                                  ApocalypseEventState.Faction faction, int requested) {
        if (!state.active || state.paused) return -1;
        if (!fortressesReady(state)) return -2;
        int alive = aliveCount(state, faction);
        int allowance = Math.max(0, MAX_LIVE_PER_FACTION - alive);
        int amount = Math.min(Math.max(0, requested), allowance);
        int spawned = 0;
        for (int i = 0; i < amount; i++) {
            UnitRole role = roleForIndex(i);
            if (spawnOne(server.overworld(), state, faction, role)) spawned++;
        }
        saveCounts(server, state);
        return spawned;
    }

    public static int reinforceNow(MinecraftServer server, ApocalypseEventState state,
                                   ApocalypseEventState.Faction faction) {
        if (!state.active || state.paused) return -1;
        if (!fortressesReady(state)) return -2;
        ArmyRuntime runtime = runtime(server, state);
        int wave = faction == ApocalypseEventState.Faction.HEAVEN
                ? runtime.heavenWave++ : runtime.hellWave++;
        return spawnWave(server, state, faction, wave, state.stage);
    }

    public static String status(ApocalypseEventState state) {
        return "Heaven army: " + state.heavenArmyAlive + "/" + MAX_LIVE_PER_FACTION
                + " | Hell army: " + state.hellArmyAlive + "/" + MAX_LIVE_PER_FACTION
                + " | Reinforcements: " + (state.active && !state.paused && state.stage.ordinal() >= ApocalypseEventState.Stage.DESCENT.ordinal()
                && state.stage.ordinal() < ApocalypseEventState.Stage.JUDGMENT.ordinal() ? "active" : "inactive");
    }

    public static int clearArmies(MinecraftServer server, ApocalypseEventState state) {
        int removed = removeRunEntities(server, state.runId);
        state.heavenArmyAlive = 0;
        state.hellArmyAlive = 0;
        saveCounts(server, state);
        ArmyRuntime runtime = RUNTIMES.get(server);
        if (runtime != null) {
            runtime.heavenWave = 0;
            runtime.hellWave = 0;
        }
        return removed;
    }

    public static void endRun(MinecraftServer server, ApocalypseEventState state, long runId) {
        removeRunEntities(server, runId);
        restorePlayers(server, state);
        removeRunTeams(server, runId);
        state.heavenArmyAlive = 0;
        state.hellArmyAlive = 0;
        ArmyRuntime runtime = RUNTIMES.remove(server);
        if (runtime != null) runtime.aiPaused = false;
    }

    public static void restorePlayers(MinecraftServer server, ApocalypseEventState state) {
        List<String> playerIds = new ArrayList<>(state.originalPlayerTeams.keySet());
        for (String playerId : playerIds) {
            restoreOnePlayer(server, state, playerId);
        }
        state.originalPlayerTeams.clear();
        state.playerScoreboardNames.clear();
        state.playerFactions.clear();
    }

    private static void restoreOnePlayer(MinecraftServer server, ApocalypseEventState state, String playerId) {
        Scoreboard scoreboard = server.getScoreboard();
        String scoreboardName = state.playerScoreboardNames.get(playerId);
        if (scoreboardName == null || scoreboardName.isBlank()) {
            // Player scoreboard names are captured when allegiance is assigned.
            // If an older/corrupt save lacks one, leave its restoration record untouched.
            return;
        }

        scoreboard.removePlayerFromTeam(scoreboardName);
        String previousName = state.originalPlayerTeams.getOrDefault(playerId, "");
        if (previousName != null && !previousName.isBlank()) {
            PlayerTeam previous = scoreboard.getPlayerTeam(previousName);
            if (previous != null) scoreboard.addPlayerToTeam(scoreboardName, previous);
        }
        state.originalPlayerTeams.remove(playerId);
        state.playerScoreboardNames.remove(playerId);
        state.playerFactions.remove(playerId);
    }

    private static void tick(MinecraftServer server) {
        ApocalypseEventState state = ApocalypseStateStore.get(server);
        if (!state.active || state.paused || !fortressesReady(state)
                || state.stage.ordinal() < ApocalypseEventState.Stage.DESCENT.ordinal()
                || state.stage.ordinal() >= ApocalypseEventState.Stage.JUDGMENT.ordinal()) {
            return;
        }

        ServerLevel level = server.overworld();
        ArmyRuntime runtime = runtime(server, state);
        long now = level.getGameTime();

        if (runtime.aiPaused) {
            setPaused(server, state.runId, false);
        }
        if (now - runtime.lastTargetRefresh >= TARGET_REFRESH_TICKS) {
            updateTargets(level, state);
            runtime.lastTargetRefresh = now;
        }

        int interval = switch (state.stage) {
            case DESCENT -> 160;
            case WAR -> 120;
            case CONFRONTATION -> 90;
            default -> 160;
        };
        if (now - runtime.lastWaveTick < interval) return;
        runtime.lastWaveTick = now;

        spawnWave(server, state, ApocalypseEventState.Faction.HEAVEN, runtime.heavenWave++, state.stage);
        spawnWave(server, state, ApocalypseEventState.Faction.HELL, runtime.hellWave++, state.stage);
        ApocalypseStateStore.save(server, state);
    }

    private static ArmyRuntime runtime(MinecraftServer server, ApocalypseEventState state) {
        ArmyRuntime runtime = RUNTIMES.computeIfAbsent(server, ignored -> new ArmyRuntime());
        if (runtime.runId != state.runId) {
            runtime.runId = state.runId;
            runtime.lastWaveTick = Long.MIN_VALUE / 2;
            runtime.lastTargetRefresh = Long.MIN_VALUE / 2;
            runtime.heavenWave = 0;
            runtime.hellWave = 0;
            runtime.aiPaused = state.paused;
        }
        return runtime;
    }

    private static int spawnWave(MinecraftServer server, ApocalypseEventState state,
                                 ApocalypseEventState.Faction faction, int wave, ApocalypseEventState.Stage stage) {
        int alive = aliveCount(state, faction);
        int limit = MAX_LIVE_PER_FACTION;
        int waveSize = switch (stage) {
            case DESCENT -> 4;
            case WAR -> 6;
            case CONFRONTATION -> 8;
            default -> 4;
        };
        int desired = Math.min(waveSize, Math.max(0, limit - alive));
        int spawned = 0;
        for (int i = 0; i < desired; i++) {
            UnitRole role = waveRole(stage, wave, i);
            if (spawnOne(server.overworld(), state, faction, role)) spawned++;
        }
        return spawned;
    }

    private static UnitRole waveRole(ApocalypseEventState.Stage stage, int wave, int index) {
        if (stage == ApocalypseEventState.Stage.DESCENT) {
            return switch (index) {
                case 0, 1 -> UnitRole.INFANTRY;
                case 2 -> UnitRole.ARCHER;
                default -> wave % 2 == 0 ? UnitRole.HEAVY : UnitRole.ELITE;
            };
        }
        if (stage == ApocalypseEventState.Stage.CONFRONTATION) {
            return switch (index) {
                case 0, 4 -> UnitRole.INFANTRY;
                case 1, 5 -> UnitRole.ARCHER;
                case 3 -> UnitRole.HEAVY;
                default -> UnitRole.ELITE;
            };
        }
        return switch (index) {
            case 0, 1, 3 -> UnitRole.INFANTRY;
            case 2, 4 -> UnitRole.ARCHER;
            default -> wave % 3 == 0 ? UnitRole.ELITE : UnitRole.HEAVY;
        };
    }

    private static UnitRole roleForIndex(int index) {
        return switch (index % 8) {
            case 0, 1, 4 -> UnitRole.INFANTRY;
            case 2, 5 -> UnitRole.ARCHER;
            case 3 -> UnitRole.HEAVY;
            default -> UnitRole.ELITE;
        };
    }

    private static boolean spawnOne(ServerLevel level, ApocalypseEventState state,
                                    ApocalypseEventState.Faction faction, UnitRole role) {
        BlockPos origin = gatewayOrigin(state, faction);
        BlockPos spawnPos = findSpawnPosition(level, origin);
        if (spawnPos == null) return false;

        EntityType<? extends Mob> type = entityType(faction, role);
        Mob mob = type.create(level, EntitySpawnReason.TRIGGERED);
        if (mob == null) return false;

        configureMob(mob, faction, role);
        mob.moveTo(spawnPos.getX() + 0.5, spawnPos.getY(), spawnPos.getZ() + 0.5,
                ThreadLocalRandom.current().nextFloat() * 360.0F, 0.0F);
        mob.setPersistenceRequired();
        mob.setCanPickUpLoot(false);
        mob.addTag(ARMY_TAG);
        mob.addTag(runTag(state.runId));
        mob.addTag(factionTag(faction));
        mob.addTag("apocalypse_role_" + role.name().toLowerCase(java.util.Locale.ROOT));

        if (!level.addFreshEntity(mob)) return false;

        PlayerTeam team = getOrCreateTeam(level.getServer().getScoreboard(), state.runId, faction);
        level.getServer().getScoreboard().addPlayerToTeam(mob.getScoreboardName(), team);
        if (faction == ApocalypseEventState.Faction.HEAVEN) state.heavenArmyAlive++;
        else if (faction == ApocalypseEventState.Faction.HELL) state.hellArmyAlive++;

        ParticleOptions particles = faction == ApocalypseEventState.Faction.HEAVEN
                ? ParticleTypes.END_ROD : ParticleTypes.SOUL_FIRE_FLAME;
        level.sendParticles(particles, spawnPos.getX() + 0.5, spawnPos.getY() + 1.0, spawnPos.getZ() + 0.5,
                14, 0.5, 0.8, 0.5, 0.02);
        return true;
    }

    private static EntityType<? extends Mob> entityType(ApocalypseEventState.Faction faction, UnitRole role) {
        if (faction == ApocalypseEventState.Faction.HEAVEN) {
            return switch (role) {
                case INFANTRY -> EntityType.VINDICATOR;
                case ARCHER -> EntityType.PILLAGER;
                case HEAVY -> EntityType.IRON_GOLEM;
                case ELITE -> EntityType.VINDICATOR;
            };
        }
        return switch (role) {
            case INFANTRY -> EntityType.WITHER_SKELETON;
            case ARCHER -> EntityType.SKELETON;
            case HEAVY -> EntityType.RAVAGER;
            case ELITE -> EntityType.PIGLIN_BRUTE;
        };
    }

    private static void configureMob(Mob mob, ApocalypseEventState.Faction faction, UnitRole role) {
        String name = switch (faction) {
            case HEAVEN -> switch (role) {
                case INFANTRY -> "Celestial Vanguard";
                case ARCHER -> "Radiant Archer";
                case HEAVY -> "Aegis Colossus";
                case ELITE -> "Seraph Guard";
            };
            case HELL -> switch (role) {
                case INFANTRY -> "Infernal Legionnaire";
                case ARCHER -> "Hellfire Archer";
                case HEAVY -> "Abyssal Ravager";
                case ELITE -> "Nether Champion";
            };
            case NEUTRAL -> "Wanderer";
        };

        double health = switch (role) {
            case INFANTRY -> 34.0;
            case ARCHER -> 26.0;
            case HEAVY -> 120.0;
            case ELITE -> 58.0;
        };
        double attack = switch (role) {
            case INFANTRY -> 7.0;
            case ARCHER -> 4.0;
            case HEAVY -> 17.0;
            case ELITE -> 11.0;
        };
        double armor = switch (role) {
            case INFANTRY -> 5.0;
            case ARCHER -> 3.0;
            case HEAVY -> 14.0;
            case ELITE -> 9.0;
        };

        setAttribute(mob, Attributes.MAX_HEALTH, health);
        setAttribute(mob, Attributes.ATTACK_DAMAGE, attack);
        setAttribute(mob, Attributes.ARMOR, armor);
        mob.setHealth((float) health);
        mob.setCustomName(net.minecraft.network.chat.Component.literal(name).withStyle(
                faction == ApocalypseEventState.Faction.HEAVEN ? ChatFormatting.GOLD : ChatFormatting.RED));
        mob.setCustomNameVisible(false);

        if (role == UnitRole.HEAVY) return;
        if (faction == ApocalypseEventState.Faction.HEAVEN) {
            switch (role) {
                case INFANTRY -> {
                    equip(mob, EquipmentSlot.MAINHAND, Items.IRON_SWORD);
                    equipArmor(mob, Items.GOLDEN_HELMET, Items.IRON_CHESTPLATE, Items.IRON_LEGGINGS, Items.GOLDEN_BOOTS);
                }
                case ARCHER -> {
                    equip(mob, EquipmentSlot.MAINHAND, Items.CROSSBOW);
                    equipArmor(mob, Items.GOLDEN_HELMET, Items.CHAINMAIL_CHESTPLATE, Items.CHAINMAIL_LEGGINGS, Items.GOLDEN_BOOTS);
                }
                case ELITE -> {
                    equip(mob, EquipmentSlot.MAINHAND, Items.DIAMOND_AXE);
                    equipArmor(mob, Items.IRON_HELMET, Items.DIAMOND_CHESTPLATE, Items.IRON_LEGGINGS, Items.IRON_BOOTS);
                }
                default -> {
                }
            }
        } else {
            switch (role) {
                case INFANTRY -> {
                    equip(mob, EquipmentSlot.MAINHAND, Items.STONE_SWORD);
                    equipArmor(mob, Items.CHAINMAIL_HELMET, Items.IRON_CHESTPLATE, Items.CHAINMAIL_LEGGINGS, Items.IRON_BOOTS);
                }
                case ARCHER -> {
                    equip(mob, EquipmentSlot.MAINHAND, Items.BOW);
                    equipArmor(mob, Items.CHAINMAIL_HELMET, Items.CHAINMAIL_CHESTPLATE, Items.CHAINMAIL_LEGGINGS, Items.GOLDEN_BOOTS);
                }
                case ELITE -> {
                    equip(mob, EquipmentSlot.MAINHAND, Items.NETHERITE_AXE);
                    equipArmor(mob, Items.GOLDEN_HELMET, Items.NETHERITE_CHESTPLATE, Items.IRON_LEGGINGS, Items.IRON_BOOTS);
                }
                default -> {
                }
            }
        }

        for (EquipmentSlot slot : EquipmentSlot.values()) {
            mob.setDropChance(slot, 0.0F);
        }
    }

    private static void setAttribute(Mob mob, Holder<Attribute> attribute, double value) {
        AttributeInstance instance = mob.getAttribute(attribute);
        if (instance != null) instance.setBaseValue(value);
    }

    private static void equip(Mob mob, EquipmentSlot slot, net.minecraft.world.item.Item item) {
        mob.setItemSlot(slot, new ItemStack(item));
        mob.setDropChance(slot, 0.0F);
    }

    private static void equipArmor(Mob mob, net.minecraft.world.item.Item helmet,
                                   net.minecraft.world.item.Item chest,
                                   net.minecraft.world.item.Item legs,
                                   net.minecraft.world.item.Item boots) {
        equip(mob, EquipmentSlot.HEAD, helmet);
        equip(mob, EquipmentSlot.CHEST, chest);
        equip(mob, EquipmentSlot.LEGS, legs);
        equip(mob, EquipmentSlot.FEET, boots);
    }

    private static BlockPos gatewayOrigin(ApocalypseEventState state, ApocalypseEventState.Faction faction) {
        if (faction == ApocalypseEventState.Faction.HEAVEN) {
            // Front approach of the Celestial Bastion, just outside its north-facing entrance.
            return new BlockPos(state.celestialX, state.celestialY + 1, state.celestialZ - 78);
        }
        // The Infernal Citadel's 15 x 21 portal is centered at local x=60, y=30, z=38.
        // The spawn point is three blocks in front of that portal plane.
        return new BlockPos(state.infernalX, state.infernalY + 20, state.infernalZ - 37);
    }

    private static BlockPos findSpawnPosition(ServerLevel level, BlockPos origin) {
        for (int attempt = 0; attempt < 40; attempt++) {
            int dx = ThreadLocalRandom.current().nextInt(-6, 7);
            int dz = ThreadLocalRandom.current().nextInt(-4, 5);
            int x = origin.getX() + dx;
            int z = origin.getZ() + dz;
            int y = level.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, x, z);
            if (y <= level.getMinY() || y >= level.getMaxY() - 2) continue;
            BlockPos feet = new BlockPos(x, y, z);
            BlockState feetState = level.getBlockState(feet);
            BlockState ground = level.getBlockState(feet.below());
            if (!feetState.isAir() || !level.getFluidState(feet).isEmpty() || !ground.blocksMotion()) continue;
            return feet;
        }
        return null;
    }

    private static void updateTargets(ServerLevel level, ApocalypseEventState state) {
        String run = runTag(state.runId);
        for (Entity entity : level.getAllEntities()) {
            if (!(entity instanceof Mob mob) || !mob.isAlive() || !mob.getTags().contains(ARMY_TAG)
                    || !mob.getTags().contains(run) || mob.isNoAi()) continue;

            ApocalypseEventState.Faction faction = mob.getTags().contains(factionTag(ApocalypseEventState.Faction.HEAVEN))
                    ? ApocalypseEventState.Faction.HEAVEN : ApocalypseEventState.Faction.HELL;
            LivingEntity current = mob.getTarget();
            if (current != null && !isHostileTarget(state, mob, faction, current)) {
                mob.setTarget(null);
                current = null;
            }
            if (current != null) continue;

            AABB search = mob.getBoundingBox().inflate(TARGET_RANGE, 18.0, TARGET_RANGE);
            LivingEntity nearest = null;
            double nearestDistance = TARGET_RANGE * TARGET_RANGE;
            for (LivingEntity candidate : level.getEntitiesOfClass(LivingEntity.class, search,
                    target -> isHostileTarget(state, mob, faction, target))) {
                double distance = mob.distanceToSqr(candidate);
                if (distance < nearestDistance) {
                    nearestDistance = distance;
                    nearest = candidate;
                }
            }
            if (nearest != null) mob.setTarget(nearest);
        }
    }

    private static boolean isHostileTarget(ApocalypseEventState state, Mob source,
                                           ApocalypseEventState.Faction sourceFaction, LivingEntity target) {
        if (target == source || !target.isAlive() || !target.isPickable()) return false;
        if (target instanceof ServerPlayer player) {
            if (player.isSpectator() || player.isCreative()) return false;
            String allegiance = state.playerFactions.get(player.getUUID().toString());
            return !sourceFaction.name().equals(allegiance);
        }
        if (target instanceof Mob other && other.getTags().contains(ARMY_TAG)
                && other.getTags().contains(runTag(state.runId))) {
            return sourceFaction == ApocalypseEventState.Faction.HEAVEN
                    ? other.getTags().contains(factionTag(ApocalypseEventState.Faction.HELL))
                    : other.getTags().contains(factionTag(ApocalypseEventState.Faction.HEAVEN));
        }
        return false;
    }

    private static void onArmyDeath(LivingEntity entity, net.minecraft.world.damagesource.DamageSource source) {
        if (!(entity instanceof Mob mob) || !mob.getTags().contains(ARMY_TAG)) return;
        if (!(mob.level() instanceof ServerLevel level)) return;

        MinecraftServer server = level.getServer();
        ApocalypseEventState state = ApocalypseStateStore.get(server);
        if (!state.active || !mob.getTags().contains(runTag(state.runId))) return;
        server.getScoreboard().removePlayerFromTeam(mob.getScoreboardName());
        if (mob.getTags().contains(factionTag(ApocalypseEventState.Faction.HEAVEN))) {
            state.heavenArmyAlive = Math.max(0, state.heavenArmyAlive - 1);
        } else if (mob.getTags().contains(factionTag(ApocalypseEventState.Faction.HELL))) {
            state.hellArmyAlive = Math.max(0, state.hellArmyAlive - 1);
        }
        ApocalypseStateStore.save(server, state);
    }

    private static int removeRunEntities(MinecraftServer server, long runId) {
        int removed = 0;
        String run = runTag(runId);
        Scoreboard scoreboard = server.getScoreboard();
        for (ServerLevel level : server.getAllLevels()) {
            for (Entity entity : level.getAllEntities()) {
                if (entity instanceof Mob mob && mob.getTags().contains(ARMY_TAG) && mob.getTags().contains(run)) {
                    scoreboard.removePlayerFromTeam(mob.getScoreboardName());
                    mob.discard();
                    removed++;
                }
            }
        }
        return removed;
    }

    private static void removeRunTeams(MinecraftServer server, long runId) {
        Scoreboard scoreboard = server.getScoreboard();
        for (ApocalypseEventState.Faction faction : ApocalypseEventState.Faction.values()) {
            PlayerTeam team = scoreboard.getPlayerTeam(teamName(runId, faction));
            if (team != null) scoreboard.removePlayerTeam(team);
        }
    }

    private static PlayerTeam getOrCreateTeam(Scoreboard scoreboard, long runId,
                                              ApocalypseEventState.Faction faction) {
        String name = teamName(runId, faction);
        PlayerTeam team = scoreboard.getPlayerTeam(name);
        if (team == null) team = scoreboard.addPlayerTeam(name);
        team.setAllowFriendlyFire(false);
        team.setColor(switch (faction) {
            case HEAVEN -> ChatFormatting.GOLD;
            case HELL -> ChatFormatting.DARK_RED;
            case NEUTRAL -> ChatFormatting.GRAY;
        });
        return team;
    }

    private static String teamName(long runId, ApocalypseEventState.Faction faction) {
        String id = Long.toString(Math.max(0L, runId), 36);
        if (id.length() > 13) id = id.substring(id.length() - 13);
        return switch (faction) {
            case HEAVEN -> "aph" + id;
            case HELL -> "apd" + id;
            case NEUTRAL -> "apn" + id;
        };
    }

    private static boolean fortressesReady(ApocalypseEventState state) {
        return state.celestialFortressGenerated && state.infernalFortressGenerated
                && !state.fortressGenerationInProgress;
    }

    private static int aliveCount(ApocalypseEventState state, ApocalypseEventState.Faction faction) {
        return faction == ApocalypseEventState.Faction.HEAVEN
                ? state.heavenArmyAlive : state.hellArmyAlive;
    }

    private static void saveCounts(MinecraftServer server, ApocalypseEventState state) {
        state.heavenArmyAlive = Math.max(0, Math.min(MAX_LIVE_PER_FACTION, state.heavenArmyAlive));
        state.hellArmyAlive = Math.max(0, Math.min(MAX_LIVE_PER_FACTION, state.hellArmyAlive));
        ApocalypseStateStore.save(server, state);
    }

    private static String runTag(long runId) {
        return "apocalypse_run_" + runId;
    }

    private static String factionTag(ApocalypseEventState.Faction faction) {
        return "apocalypse_" + faction.name().toLowerCase(java.util.Locale.ROOT);
    }

    private enum UnitRole {
        INFANTRY, ARCHER, HEAVY, ELITE
    }

    private static final class ArmyRuntime {
        private long runId = -1L;
        private long lastWaveTick = Long.MIN_VALUE / 2;
        private long lastTargetRefresh = Long.MIN_VALUE / 2;
        private int heavenWave;
        private int hellWave;
        private boolean aiPaused;
    }
}
'''
(java_root / "ApocalypseArmyService.java").write_text(army_source, encoding="utf-8")

commands_file = java_root / "ApocalypseCommands.java"
commands = commands_file.read_text(encoding="utf-8")
commands = commands.replace(
    "import com.mojang.brigadier.CommandDispatcher;\n",
    "import com.mojang.brigadier.CommandDispatcher;\nimport com.mojang.brigadier.arguments.IntegerArgumentType;\n"
)
register_start = commands.index("    public static void register(")
register_end = commands.index("\n    private static int start(", register_start)
new_register = r'''    public static void register(CommandDispatcher<CommandSourceStack> dispatcher) {
        dispatcher.register(Commands.literal("apocalypse")
                .then(Commands.literal("start")
                        .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                        .then(Commands.literal("test").executes(context -> start(context.getSource(),
                                ApocalypseEventState.Mode.TEST)))
                        .then(Commands.literal("smp").executes(context -> start(context.getSource(),
                                ApocalypseEventState.Mode.SMP))))
                .then(Commands.literal("stop")
                        .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                        .executes(context -> stop(context.getSource())))
                .then(Commands.literal("pause")
                        .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                        .executes(context -> pause(context.getSource())))
                .then(Commands.literal("resume")
                        .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                        .executes(context -> resume(context.getSource())))
                .then(Commands.literal("status")
                        .executes(context -> status(context.getSource())))
                .then(Commands.literal("stage")
                        .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                        .then(Commands.literal("declaration").executes(context -> setStage(context.getSource(),
                                ApocalypseEventState.Stage.DECLARATION)))
                        .then(Commands.literal("descent").executes(context -> setStage(context.getSource(),
                                ApocalypseEventState.Stage.DESCENT)))
                        .then(Commands.literal("war").executes(context -> setStage(context.getSource(),
                                ApocalypseEventState.Stage.WAR)))
                        .then(Commands.literal("confrontation").executes(context -> setStage(context.getSource(),
                                ApocalypseEventState.Stage.CONFRONTATION)))
                        .then(Commands.literal("judgment").executes(context -> setStage(context.getSource(),
                                ApocalypseEventState.Stage.JUDGMENT))))
                .then(Commands.literal("join")
                        .then(Commands.literal("heaven").executes(context -> join(context.getSource(),
                                ApocalypseEventState.Faction.HEAVEN)))
                        .then(Commands.literal("hell").executes(context -> join(context.getSource(),
                                ApocalypseEventState.Faction.HELL)))
                        .then(Commands.literal("neutral").executes(context -> join(context.getSource(),
                                ApocalypseEventState.Faction.NEUTRAL))))
                .then(Commands.literal("faction")
                        .then(Commands.literal("set")
                                .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                                .then(Commands.argument("player", EntityArgument.player())
                                        .then(Commands.literal("heaven").executes(context -> setFaction(
                                                context.getSource(), EntityArgument.getPlayer(context, "player"),
                                                ApocalypseEventState.Faction.HEAVEN)))
                                        .then(Commands.literal("hell").executes(context -> setFaction(
                                                context.getSource(), EntityArgument.getPlayer(context, "player"),
                                                ApocalypseEventState.Faction.HELL)))
                                        .then(Commands.literal("neutral").executes(context -> setFaction(
                                                context.getSource(), EntityArgument.getPlayer(context, "player"),
                                                ApocalypseEventState.Faction.NEUTRAL)))))
                        .then(Commands.literal("lock")
                                .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                                .executes(context -> lockFactions(context.getSource()))))
                .then(Commands.literal("fortress")
                        .then(Commands.literal("generate")
                                .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                                .executes(context -> generateFortresses(context.getSource())))
                        .then(Commands.literal("status")
                                .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                                .executes(context -> fortressStatus(context.getSource())))
                        .then(Commands.literal("locate")
                                .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                                .then(Commands.literal("heaven").executes(context -> locateFortress(context.getSource(), true)))
                                .then(Commands.literal("hell").executes(context -> locateFortress(context.getSource(), false)))))
                .then(Commands.literal("army")
                        .then(Commands.literal("status")
                                .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                                .executes(context -> armyStatus(context.getSource())))
                        .then(Commands.literal("clear")
                                .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                                .executes(context -> clearArmies(context.getSource())))
                        .then(Commands.literal("reinforce")
                                .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                                .then(Commands.literal("heaven").executes(context -> reinforceArmy(
                                        context.getSource(), ApocalypseEventState.Faction.HEAVEN)))
                                .then(Commands.literal("hell").executes(context -> reinforceArmy(
                                        context.getSource(), ApocalypseEventState.Faction.HELL))))
                        .then(Commands.literal("spawn")
                                .requires(Commands.hasPermission(Commands.LEVEL_GAMEMASTERS))
                                .then(Commands.literal("heaven")
                                        .then(Commands.argument("amount", IntegerArgumentType.integer(1, 64))
                                                .executes(context -> spawnArmy(context.getSource(),
                                                        ApocalypseEventState.Faction.HEAVEN,
                                                        IntegerArgumentType.getInteger(context, "amount")))))
                                .then(Commands.literal("hell")
                                        .then(Commands.argument("amount", IntegerArgumentType.integer(1, 64))
                                                .executes(context -> spawnArmy(context.getSource(),
                                                        ApocalypseEventState.Faction.HELL,
                                                        IntegerArgumentType.getInteger(context, "amount"))))))));
    }
'''
commands = commands[:register_start] + new_register + commands[register_end:]

commands = commands.replace(
    "        state.beginRun(mode);\n",
    """        if (state.runId > 0L) ApocalypseArmyService.endRun(server, state, state.runId);
        else ApocalypseArmyService.restorePlayers(server, state);
        state.beginRun(mode);
"""
)
commands = commands.replace(
    "        long stoppedRun = state.runId;\n        state.endRun();\n",
    "        long stoppedRun = state.runId;\n        ApocalypseArmyService.endRun(source.getServer(), state, stoppedRun);\n        state.endRun();\n"
)
commands = commands.replace(
    "        state.paused = true;\n        ApocalypseStateStore.save(source.getServer(), state);\n",
    "        state.paused = true;\n        ApocalypseStateStore.save(source.getServer(), state);\n        ApocalypseArmyService.setPaused(source.getServer(), state.runId, true);\n"
)
commands = commands.replace(
    "        state.paused = false;\n        ApocalypseStateStore.save(source.getServer(), state);\n        ApocalypseFortressService.resume(source.getServer());\n",
    "        state.paused = false;\n        ApocalypseStateStore.save(source.getServer(), state);\n        ApocalypseArmyService.setPaused(source.getServer(), state.runId, false);\n        ApocalypseFortressService.resume(source.getServer());\n"
)
commands = commands.replace(
    "        ApocalypseStateStore.save(source.getServer(), state);\n        String message = player.getName().getString() + \" is now aligned with \"\n",
    "        ApocalypseArmyService.assignPlayer(source.getServer(), state, player, faction);\n        ApocalypseStateStore.save(source.getServer(), state);\n        String message = player.getName().getString() + \" is now aligned with \"\n"
)
if "private static int armyStatus(" not in commands:
    method_anchor = "    private static int locateFortress(CommandSourceStack source, boolean heaven) {"
    add_methods = r'''    private static int armyStatus(CommandSourceStack source) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        source.sendSuccess(() -> Component.literal(ApocalypseArmyService.status(state)), false);
        return Command.SINGLE_SUCCESS;
    }

    private static int clearArmies(CommandSourceStack source) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        if (state.runId <= 0L) {
            source.sendFailure(Component.literal("No Apocalypse run has been created yet."));
            return 0;
        }
        int removed = ApocalypseArmyService.clearArmies(source.getServer(), state);
        source.sendSuccess(() -> Component.literal("Removed " + removed + " event army units."), true);
        return Command.SINGLE_SUCCESS;
    }

    private static int reinforceArmy(CommandSourceStack source, ApocalypseEventState.Faction faction) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        int spawned = ApocalypseArmyService.reinforceNow(source.getServer(), state, faction);
        if (spawned == -1) {
            source.sendFailure(Component.literal("The event must be active and unpaused before armies can be reinforced."));
            return 0;
        }
        if (spawned == -2) {
            source.sendFailure(Component.literal("Generate both fortresses before spawning reinforcements."));
            return 0;
        }
        int count = spawned;
        source.sendSuccess(() -> Component.literal("Released " + count + " "
                + faction.name().toLowerCase(Locale.ROOT) + " reinforcements."), true);
        return Command.SINGLE_SUCCESS;
    }

    private static int spawnArmy(CommandSourceStack source, ApocalypseEventState.Faction faction, int amount) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        int spawned = ApocalypseArmyService.spawnManual(source.getServer(), state, faction, amount);
        if (spawned == -1) {
            source.sendFailure(Component.literal("The event must be active and unpaused before armies can spawn."));
            return 0;
        }
        if (spawned == -2) {
            source.sendFailure(Component.literal("Generate both fortresses before spawning army units."));
            return 0;
        }
        int count = spawned;
        source.sendSuccess(() -> Component.literal("Spawned " + count + " "
                + faction.name().toLowerCase(Locale.ROOT) + " army units."), true);
        return Command.SINGLE_SUCCESS;
    }

'''
    if commands.count(method_anchor) != 1:
        raise SystemExit("Could not locate fortress locate helper for army command methods.")
    commands = commands.replace(method_anchor, add_methods + method_anchor)
commands_file.write_text(commands, encoding="utf-8")

mod_file = java_root / "ApocalypseMod.java"
mod_source = r'''package com.kuku.heavenhell.apocalypse;

import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.entity.event.v1.ServerPlayConnectionEvents;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** Separate entrypoint for the Heaven & Hell SMP finale systems. */
public final class ApocalypseMod implements ModInitializer {
    private static final Logger LOGGER = LoggerFactory.getLogger("HeavenAndHell/Apocalypse");

    @Override
    public void onInitialize() {
        ServerLifecycleEvents.SERVER_STARTED.register(server -> {
            ApocalypseStateStore.load(server);
            ApocalypseArmyService.applyPausedState(server);
        });
        ServerLifecycleEvents.SERVER_STOPPING.register(ApocalypseStateStore::save);
        ServerPlayConnectionEvents.JOIN.register((handler, sender, server) ->
                ApocalypseArmyService.onPlayerJoin(server, handler.player));
        CommandRegistrationCallback.EVENT.register((dispatcher, registryAccess, environment) ->
                ApocalypseCommands.register(dispatcher));
        ApocalypseFortressService.register();
        ApocalypseArmyService.register();
        LOGGER.info("Apocalypse event, fortress and army systems initialized.");
    }
}
'''
mod_file.write_text(mod_source, encoding="utf-8")

print("Applied Apocalypse army milestone: continuous reinforcements, faction-aligned vanilla combat units, team safety, pause/cleanup controls and loot suppression.")
