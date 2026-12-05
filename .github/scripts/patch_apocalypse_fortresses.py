from pathlib import Path
import json
import sys

project = Path(sys.argv[1] if len(sys.argv) > 1 else "project/heaven-hell-fabric")
java_root = project / "src/main/java/com/kuku/heavenhell/apocalypse"
resources = project / "src/main/resources/data/heavenhell/apocalypse/structures"
assets = Path(".github/assets/apocalypse")

if not project.is_dir():
    raise SystemExit(f"Could not find extracted Heaven & Hell project: {project}")

resources.mkdir(parents=True, exist_ok=True)
for source_name, target_name in (
    ("celestial_bastion.json", "celestial_bastion.json"),
    ("infernal_citadel.json", "infernal_citadel.json"),
):
    source = assets / source_name
    if not source.is_file():
        raise SystemExit(f"Missing user-provided Apocalypse structure asset: {source}")
    (resources / target_name).write_bytes(source.read_bytes())

state_source = r'''package com.kuku.heavenhell.apocalypse;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/** Persisted metadata for one repeatable Apocalypse run. */
public final class ApocalypseEventState {
    public int schemaVersion = 2;
    public long runCounter = 0L;
    public long runId = 0L;
    public boolean active = false;
    public boolean paused = false;
    public boolean factionLocked = false;
    public Mode mode = Mode.NONE;
    public Stage stage = Stage.IDLE;
    public Map<String, String> playerFactions = new LinkedHashMap<>();

    public boolean celestialFortressGenerated = false;
    public boolean infernalFortressGenerated = false;
    public boolean fortressGenerationInProgress = false;
    /** 0 = celestial, 1 = infernal, 2 = finished. */
    public int fortressGenerationStage = 0;
    public int fortressGenerationBlockIndex = 0;
    public int celestialX;
    public int celestialY;
    public int celestialZ;
    public int infernalX;
    public int infernalY;
    public int infernalZ;
    public List<String> previousFortressAnchors = new ArrayList<>();

    public enum Mode {
        NONE, TEST, SMP
    }

    public enum Stage {
        IDLE, DECLARATION, DESCENT, WAR, CONFRONTATION, JUDGMENT
    }

    public enum Faction {
        HEAVEN, HELL, NEUTRAL
    }

    public void beginRun(Mode selectedMode) {
        if (celestialFortressGenerated || infernalFortressGenerated || fortressGenerationInProgress) {
            previousFortressAnchors.add(celestialX + "," + celestialZ);
            previousFortressAnchors.add(infernalX + "," + infernalZ);
        }
        runCounter++;
        runId = runCounter;
        mode = selectedMode;
        active = true;
        paused = false;
        factionLocked = false;
        stage = Stage.DECLARATION;
        playerFactions.clear();
        celestialFortressGenerated = false;
        infernalFortressGenerated = false;
        fortressGenerationInProgress = false;
        fortressGenerationStage = 0;
        fortressGenerationBlockIndex = 0;
        celestialX = celestialY = celestialZ = 0;
        infernalX = infernalY = infernalZ = 0;
    }

    public void endRun() {
        active = false;
        paused = false;
        factionLocked = false;
        stage = Stage.IDLE;
        playerFactions.clear();
    }

    public boolean canChangeFaction() {
        return active && !paused && !factionLocked
                && stage.ordinal() < Stage.CONFRONTATION.ordinal();
    }

    public boolean setPlayerFaction(UUID playerId, Faction faction) {
        if (!canChangeFaction()) return false;
        playerFactions.put(playerId.toString(), faction.name());
        return true;
    }

    public boolean advanceTo(Stage requestedStage) {
        if (!active || requestedStage == Stage.IDLE || requestedStage.ordinal() < stage.ordinal()) {
            return false;
        }
        stage = requestedStage;
        if (stage.ordinal() >= Stage.CONFRONTATION.ordinal()) factionLocked = true;
        return true;
    }

    public void lockFactions() {
        if (active && stage.ordinal() < Stage.CONFRONTATION.ordinal()) factionLocked = true;
    }

    public void normalizeAfterLoad() {
        if (mode == null) mode = Mode.NONE;
        if (stage == null) stage = active ? Stage.DECLARATION : Stage.IDLE;
        if (playerFactions == null) playerFactions = new LinkedHashMap<>();
        if (previousFortressAnchors == null) previousFortressAnchors = new ArrayList<>();
        if (runCounter < runId) runCounter = runId;
        if (!active) {
            paused = false;
            stage = Stage.IDLE;
            factionLocked = false;
        }
        if (active && stage.ordinal() >= Stage.CONFRONTATION.ordinal()) factionLocked = true;
        if (fortressGenerationStage < 0 || fortressGenerationStage > 2) fortressGenerationStage = 0;
        if (fortressGenerationBlockIndex < 0) fortressGenerationBlockIndex = 0;
    }
}
'''
(java_root / "ApocalypseEventState.java").write_text(state_source, encoding="utf-8")

service_source = r'''package com.kuku.heavenhell.apocalypse;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.NetherPortalBlock;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.levelgen.Heightmap;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerTickEvents;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.WeakHashMap;

/**
 * Batched placement for the two user-supplied Creativemode structure files.
 * Each block is placed by the server and progress is persisted between batches.
 */
public final class ApocalypseFortressService {
    private static final Logger LOGGER = LoggerFactory.getLogger("HeavenAndHell/Apocalypse");
    private static final int BLOCKS_PER_TICK = 900;
    private static final int TERRAIN_SAMPLE_STEP = 8;
    private static final Map<MinecraftServer, GenerationSession> SESSIONS = new WeakHashMap<>();

    private ApocalypseFortressService() {
    }

    public static void register() {
        ServerTickEvents.END_SERVER_TICK.register(ApocalypseFortressService::tick);
    }

    public static String generate(MinecraftServer server, BlockPos requestedCenter,
                                  ApocalypseEventState.Mode mode) {
        ApocalypseEventState state = ApocalypseStateStore.get(server);
        if (!state.active) return "Start an Apocalypse run before generating its fortresses.";
        if (state.paused) return "Resume the Apocalypse run before generating its fortresses.";
        if (state.fortressesAlreadyStarted()) return "Fortress generation has already started for this run.";
        if (SESSIONS.containsKey(server)) return "A fortress generation job is already active.";

        ServerLevel level = server.overworld();
        Blueprint celestial;
        Blueprint infernal;
        try {
            celestial = loadBlueprint("celestial_bastion.json");
            infernal = loadBlueprint("infernal_citadel.json");
        } catch (RuntimeException exception) {
            LOGGER.error("Could not load Apocalypse fortress structures.", exception);
            return "Could not load the fortress structure assets: " + exception.getMessage();
        }

        int baseX = requestedCenter.getX();
        int baseZ = requestedCenter.getZ();
        if (mode == ApocalypseEventState.Mode.SMP) {
            BlockPos spawn = level.getRespawnData().pos();
            baseX = spawn.getX();
            baseZ = spawn.getZ();
        }

        int runLane = (int) ((Math.max(1L, state.runId) - 1L) % 8L) * 320;
        int desiredZ = baseZ + runLane;
        BlockPos celestialAnchor = findSafeAnchor(level, celestial, baseX - 680, desiredZ, state, 0);
        if (celestialAnchor == null) {
            return "No safe location found for the Celestial Bastion. Try a less-developed region or move the world spawn.";
        }

        BlockPos infernalAnchor = findSafeAnchor(level, infernal, baseX + 680, desiredZ, state, 2);
        if (infernalAnchor == null || tooClose(celestialAnchor, infernalAnchor, 400)) {
            return "No safe, separate location found for the Infernal Citadel. Try a less-developed region or move the world spawn.";
        }

        state.celestialX = celestialAnchor.getX();
        state.celestialY = celestialAnchor.getY();
        state.celestialZ = celestialAnchor.getZ();
        state.infernalX = infernalAnchor.getX();
        state.infernalY = infernalAnchor.getY();
        state.infernalZ = infernalAnchor.getZ();
        state.celestialFortressGenerated = false;
        state.infernalFortressGenerated = false;
        state.fortressGenerationInProgress = true;
        state.fortressGenerationStage = 0;
        state.fortressGenerationBlockIndex = 0;
        ApocalypseStateStore.save(server, state);

        SESSIONS.put(server, new GenerationSession(level,
                new Task(celestial, celestialAnchor, false),
                new Task(infernal, infernalAnchor, true)));
        return "Safe sites selected. Generating both fortresses in batches; use /apocalypse fortress status to monitor progress.";
    }

    public static void resume(MinecraftServer server) {
        ApocalypseEventState state = ApocalypseStateStore.get(server);
        if (!state.active || state.paused || !state.fortressGenerationInProgress
                || SESSIONS.containsKey(server)) return;

        try {
            Blueprint celestial = loadBlueprint("celestial_bastion.json");
            Blueprint infernal = loadBlueprint("infernal_citadel.json");
            BlockPos celestialAnchor = new BlockPos(state.celestialX, state.celestialY, state.celestialZ);
            BlockPos infernalAnchor = new BlockPos(state.infernalX, state.infernalY, state.infernalZ);
            SESSIONS.put(server, new GenerationSession(server.overworld(),
                    new Task(celestial, celestialAnchor, false),
                    new Task(infernal, infernalAnchor, true)));
            LOGGER.info("Resumed Apocalypse fortress generation for run {} at structure {} block {}.",
                    state.runId, state.fortressGenerationStage, state.fortressGenerationBlockIndex);
        } catch (RuntimeException exception) {
            LOGGER.error("Could not resume Apocalypse fortress generation.", exception);
        }
    }

    public static String status(ApocalypseEventState state) {
        String celestial = state.celestialFortressGenerated ? "complete"
                : (state.fortressGenerationInProgress && state.fortressGenerationStage == 0 ? "building" : "not generated");
        String infernal = state.infernalFortressGenerated ? "complete"
                : (state.fortressGenerationInProgress && state.fortressGenerationStage == 1 ? "building" : "not generated");
        return "Celestial Bastion: " + celestial + " | Infernal Citadel: " + infernal
                + " | placement progress: " + state.fortressGenerationStage + "/2, block "
                + state.fortressGenerationBlockIndex;
    }

    public static String locate(ApocalypseEventState state, boolean heaven) {
        boolean generated = heaven ? state.celestialFortressGenerated : state.infernalFortressGenerated;
        boolean building = state.fortressGenerationInProgress
                && state.fortressGenerationStage == (heaven ? 0 : 1);
        if (!generated && !building) return (heaven ? "Celestial Bastion" : "Infernal Citadel") + " has not been placed in this run.";
        int x = heaven ? state.celestialX : state.infernalX;
        int y = heaven ? state.celestialY : state.infernalY;
        int z = heaven ? state.celestialZ : state.infernalZ;
        return (heaven ? "Celestial Bastion" : "Infernal Citadel")
                + (building ? " is being built at " : " is located at ")
                + "Overworld " + x + " " + y + " " + z + ".";
    }

    private static void tick(MinecraftServer server) {
        GenerationSession session = SESSIONS.get(server);
        if (session == null) return;

        ApocalypseEventState state = ApocalypseStateStore.get(server);
        if (!state.active || state.paused) return;

        int budget = BLOCKS_PER_TICK;
        while (budget > 0 && session.taskIndex < session.tasks.size()) {
            Task task = session.tasks.get(session.taskIndex);
            if (!task.chunksLoaded) {
                loadFootprintChunks(session.level, task);
                task.chunksLoaded = true;
            }

            while (budget > 0 && task.index < task.blueprint.blocks.size()) {
                BlockPlacement block = task.blueprint.blocks.get(task.index);
                BlockPos worldPos = new BlockPos(
                        task.anchor.getX() + block.x - task.blueprint.anchorX,
                        task.anchor.getY() + block.y - task.blueprint.anchorY,
                        task.anchor.getZ() + block.z - task.blueprint.anchorZ);
                session.level.setBlock(worldPos, block.state, Block.UPDATE_CLIENTS);
                task.index++;
                budget--;
            }

            state.fortressGenerationStage = session.taskIndex;
            state.fortressGenerationBlockIndex = task.index;
            if (task.index >= task.blueprint.blocks.size()) {
                if (task.infernal) placeInfernalPortal(session.level, task);
                if (session.taskIndex == 0) state.celestialFortressGenerated = true;
                if (session.taskIndex == 1) state.infernalFortressGenerated = true;
                session.taskIndex++;
                state.fortressGenerationStage = session.taskIndex;
                state.fortressGenerationBlockIndex = 0;
                ApocalypseStateStore.save(server, state);
                server.getPlayerList().broadcastSystemMessage(Component.literal(
                        (task.infernal ? "The Infernal Citadel" : "The Celestial Bastion")
                                + " has been generated."), false);
            }
        }

        ApocalypseStateStore.save(server, state);
        if (session.taskIndex >= session.tasks.size()) {
            state.fortressGenerationInProgress = false;
            state.fortressGenerationStage = 2;
            state.fortressGenerationBlockIndex = 0;
            ApocalypseStateStore.save(server, state);
            SESSIONS.remove(server);
            server.getPlayerList().broadcastSystemMessage(
                    Component.literal("Both Apocalypse fortresses are ready. The battlefield awaits."), false);
            LOGGER.info("Apocalypse run {} fortress generation completed.", state.runId);
        }
    }

    private static Blueprint loadBlueprint(String fileName) {
        String resource = "/data/heavenhell/apocalypse/structures/" + fileName;
        try (InputStream input = ApocalypseFortressService.class.getResourceAsStream(resource)) {
            if (input == null) throw new IllegalStateException("Missing bundled structure resource " + resource);
            JsonObject root = JsonParser.parseReader(new InputStreamReader(input, StandardCharsets.UTF_8)).getAsJsonObject();
            if (!"creativemode.structure".equals(root.get("format").getAsString())
                    || root.get("version").getAsInt() != 1) {
                throw new IllegalStateException("Unsupported structure format in " + fileName);
            }

            JsonArray paletteJson = root.getAsJsonArray("palette");
            List<BlockState> palette = new ArrayList<>(paletteJson.size());
            for (JsonElement element : paletteJson) {
                String blockId = element.getAsString();
                String[] parts = blockId.split(":", 2);
                if (parts.length != 2) throw new IllegalStateException("Invalid block identifier: " + blockId);
                Identifier id = Identifier.fromNamespaceAndPath(parts[0], parts[1]);
                Block block = BuiltInRegistries.BLOCK.getValue(id);
                if (block == Blocks.AIR && !"minecraft:air".equals(blockId)) {
                    throw new IllegalStateException("Unknown block in structure palette: " + blockId);
                }
                palette.add(block.defaultBlockState());
            }

            JsonArray anchor = root.getAsJsonArray("anchor");
            int anchorX = anchor.get(0).getAsInt();
            int anchorY = anchor.get(1).getAsInt();
            int anchorZ = anchor.get(2).getAsInt();
            JsonArray dimensions = root.getAsJsonObject("bounds").getAsJsonArray("dimensions");
            int width = dimensions.get(0).getAsInt();
            int height = dimensions.get(1).getAsInt();
            int depth = dimensions.get(2).getAsInt();

            JsonArray blocks = root.getAsJsonArray("blocks");
            List<BlockPlacement> placements = new ArrayList<>(blocks.size());
            for (JsonElement element : blocks) {
                JsonArray entry = element.getAsJsonArray();
                if (entry.size() != 4) throw new IllegalStateException("Invalid block entry in " + fileName);
                int paletteIndex = entry.get(3).getAsInt();
                if (paletteIndex < 0 || paletteIndex >= palette.size()) {
                    throw new IllegalStateException("Invalid palette index in " + fileName);
                }
                placements.add(new BlockPlacement(entry.get(0).getAsInt(), entry.get(1).getAsInt(),
                        entry.get(2).getAsInt(), palette.get(paletteIndex)));
            }
            return new Blueprint(anchorX, anchorY, anchorZ, width, height, depth, placements);
        } catch (IOException exception) {
            throw new IllegalStateException("Could not read " + fileName, exception);
        }
    }

    private static BlockPos findSafeAnchor(ServerLevel level, Blueprint blueprint,
                                           int preferredX, int preferredZ, ApocalypseEventState state, int groundOffset) {
        int[][] offsets = {
                {0, 0}, {0, 320}, {0, -320}, {320, 0}, {-320, 0},
                {0, 640}, {0, -640}, {640, 0}, {-640, 0},
                {320, 320}, {-320, 320}, {320, -320}, {-320, -320},
                {0, 960}, {0, -960}, {960, 0}, {-960, 0}
        };
        for (int[] offset : offsets) {
            int candidateX = preferredX + offset[0];
            int candidateZ = preferredZ + offset[1];
            int minX = candidateX - blueprint.anchorX;
            int maxX = minX + blueprint.width - 1;
            int minZ = candidateZ - blueprint.anchorZ;
            int maxZ = minZ + blueprint.depth - 1;
            if (!level.getWorldBorder().isWithinBounds(new BlockPos(minX, level.getMinY(), minZ))
                    || !level.getWorldBorder().isWithinBounds(new BlockPos(maxX, level.getMinY(), maxZ))) {
                continue;
            }
            if (nearPreviousFortress(candidateX, candidateZ, state)) continue;

            Set<Long> checkedChunks = new HashSet<>();
            boolean visited = false;
            for (int cx = minX >> 4; cx <= (maxX >> 4) && !visited; cx++) {
                for (int cz = minZ >> 4; cz <= (maxZ >> 4); cz++) {
                    long key = (((long) cx) << 32) | (cz & 0xffffffffL);
                    if (!checkedChunks.add(key)) continue;
                    ChunkAccess chunk = level.getChunkSource().getChunk(cx, cz, ChunkStatus.FULL, true);
                    if (chunk.getInhabitedTime() > 0L) {
                        visited = true;
                        break;
                    }
                }
            }
            if (visited) continue;

            int minSurface = Integer.MAX_VALUE;
            int maxSurface = Integer.MIN_VALUE;
            boolean natural = true;
            for (int x = minX; x <= maxX && natural; x += TERRAIN_SAMPLE_STEP) {
                for (int z = minZ; z <= maxZ; z += TERRAIN_SAMPLE_STEP) {
                    int surface = level.getHeight(Heightmap.Types.MOTION_BLOCKING_NO_LEAVES, x, z);
                    minSurface = Math.min(minSurface, surface);
                    maxSurface = Math.max(maxSurface, surface);
                    BlockState ground = level.getBlockState(new BlockPos(x, surface - 1, z));
                    if (!isNaturalSurface(ground)) {
                        natural = false;
                        break;
                    }
                }
            }
            if (!natural || maxSurface - minSurface > 10) continue;
            int baseY = maxSurface - groundOffset;
            if (baseY + blueprint.height >= level.getMaxY() - 4) continue;
            if (baseY < level.getMinY() + 1) continue;
            return new BlockPos(candidateX, baseY, candidateZ);
        }
        return null;
    }

    private static boolean isNaturalSurface(BlockState state) {
        String path = BuiltInRegistries.BLOCK.getKey(state.getBlock()).getPath();
        return path.equals("stone") || path.equals("granite") || path.equals("diorite")
                || path.equals("andesite") || path.equals("deepslate") || path.equals("tuff")
                || path.equals("calcite") || path.equals("dripstone_block") || path.equals("dirt")
                || path.equals("coarse_dirt") || path.equals("rooted_dirt") || path.equals("grass_block")
                || path.equals("podzol") || path.equals("mycelium") || path.equals("sand")
                || path.equals("red_sand") || path.equals("gravel") || path.equals("clay")
                || path.equals("mud") || path.equals("snow_block") || path.equals("ice")
                || path.equals("packed_ice") || path.equals("blue_ice") || path.equals("terracotta")
                || path.equals("sandstone") || path.equals("red_sandstone");
    }

    private static boolean nearPreviousFortress(int x, int z, ApocalypseEventState state) {
        for (String anchor : state.previousFortressAnchors) {
            String[] parts = anchor.split(",", 2);
            if (parts.length != 2) continue;
            try {
                int oldX = Integer.parseInt(parts[0]);
                int oldZ = Integer.parseInt(parts[1]);
                if (Math.abs(x - oldX) < 260 && Math.abs(z - oldZ) < 260) return true;
            } catch (NumberFormatException ignored) {
                // Ignore malformed history entries rather than blocking event setup.
            }
        }
        return false;
    }

    private static boolean tooClose(BlockPos first, BlockPos second, int distance) {
        long dx = (long) first.getX() - second.getX();
        long dz = (long) first.getZ() - second.getZ();
        return dx * dx + dz * dz < (long) distance * distance;
    }

    private static void loadFootprintChunks(ServerLevel level, Task task) {
        Blueprint b = task.blueprint;
        int minX = task.anchor.getX() - b.anchorX;
        int maxX = minX + b.width - 1;
        int minZ = task.anchor.getZ() - b.anchorZ;
        int maxZ = minZ + b.depth - 1;
        for (int cx = minX >> 4; cx <= (maxX >> 4); cx++) {
            for (int cz = minZ >> 4; cz <= (maxZ >> 4); cz++) {
                level.getChunkSource().getChunk(cx, cz, ChunkStatus.FULL, true);
            }
        }
    }

    /**
     * The uploaded Citadel includes a large portal alcove on its front façade.
     * Its opening is replaced by a 15 x 21 active Nether portal with an
     * obsidian surround; mobs will be wired to this gateway in the army milestone.
     */
    private static void placeInfernalPortal(ServerLevel level, Task task) {
        int portalZ = 38;
        for (int x = 52; x <= 68; x++) {
            for (int y = 19; y <= 41; y++) {
                boolean frame = x == 52 || x == 68 || y == 19 || y == 41;
                BlockState state = frame
                        ? Blocks.OBSIDIAN.defaultBlockState()
                        : Blocks.NETHER_PORTAL.defaultBlockState().setValue(NetherPortalBlock.AXIS, Direction.Axis.X);
                BlockPos pos = new BlockPos(
                        task.anchor.getX() + x - task.blueprint.anchorX,
                        task.anchor.getY() + y - task.blueprint.anchorY,
                        task.anchor.getZ() + portalZ - task.blueprint.anchorZ);
                level.setBlock(pos, state, Block.UPDATE_CLIENTS);
            }
        }
    }

    private static final class GenerationSession {
        private final ServerLevel level;
        private final List<Task> tasks;
        private int taskIndex;

        private GenerationSession(ServerLevel level, Task celestial, Task infernal) {
            this.level = level;
            this.tasks = List.of(celestial, infernal);
            ApocalypseEventState state = ApocalypseStateStore.get(level.getServer());
            this.taskIndex = Math.min(1, Math.max(0, state.fortressGenerationStage));
            if (state.fortressGenerationStage >= 2) this.taskIndex = 2;
            if (this.taskIndex < tasks.size()) {
                tasks.get(this.taskIndex).index = state.fortressGenerationBlockIndex;
            }
        }
    }

    private static final class Task {
        private final Blueprint blueprint;
        private final BlockPos anchor;
        private final boolean infernal;
        private int index;
        private boolean chunksLoaded;

        private Task(Blueprint blueprint, BlockPos anchor, boolean infernal) {
            this.blueprint = blueprint;
            this.anchor = anchor;
            this.infernal = infernal;
        }
    }

    private record Blueprint(int anchorX, int anchorY, int anchorZ, int width, int height, int depth,
                             List<BlockPlacement> blocks) {
    }

    private record BlockPlacement(int x, int y, int z, BlockState state) {
    }
}
'''
(java_root / "ApocalypseFortressService.java").write_text(service_source, encoding="utf-8")

commands_source = r'''package com.kuku.heavenhell.apocalypse;

import com.mojang.brigadier.Command;
import com.mojang.brigadier.CommandDispatcher;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.commands.arguments.EntityArgument;
import net.minecraft.core.BlockPos;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;

import java.util.Locale;

public final class ApocalypseCommands {
    private ApocalypseCommands() {
    }

    public static void register(CommandDispatcher<CommandSourceStack> dispatcher) {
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
                                .then(Commands.literal("hell").executes(context -> locateFortress(context.getSource(), false))))));
    }

    private static int start(CommandSourceStack source, ApocalypseEventState.Mode mode) {
        MinecraftServer server = source.getServer();
        ApocalypseEventState state = ApocalypseStateStore.get(server);
        if (state.active) {
            source.sendFailure(Component.literal("An Apocalypse run is already active. Stop it before starting another."));
            return 0;
        }
        state.beginRun(mode);
        ApocalypseStateStore.save(server, state);
        source.sendSuccess(() -> Component.literal("Started Apocalypse run #" + state.runId + " in "
                + mode.name().toLowerCase(Locale.ROOT) + " mode. Stage: declaration."), true);
        return Command.SINGLE_SUCCESS;
    }

    private static int stop(CommandSourceStack source) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        if (!state.active) {
            source.sendFailure(Component.literal("There is no active Apocalypse run."));
            return 0;
        }
        if (state.fortressGenerationInProgress) {
            source.sendFailure(Component.literal("Fortress generation is in progress. Pause the event or allow generation to finish before stopping it."));
            return 0;
        }
        long stoppedRun = state.runId;
        state.endRun();
        ApocalypseStateStore.save(source.getServer(), state);
        source.sendSuccess(() -> Component.literal("Stopped Apocalypse run #" + stoppedRun
                + ". Run history counter was preserved."), true);
        return Command.SINGLE_SUCCESS;
    }

    private static int pause(CommandSourceStack source) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        if (!state.active || state.paused) {
            source.sendFailure(Component.literal("No running Apocalypse event can be paused."));
            return 0;
        }
        state.paused = true;
        ApocalypseStateStore.save(source.getServer(), state);
        source.sendSuccess(() -> Component.literal("Apocalypse run #" + state.runId + " paused."), true);
        return Command.SINGLE_SUCCESS;
    }

    private static int resume(CommandSourceStack source) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        if (!state.active || !state.paused) {
            source.sendFailure(Component.literal("There is no paused Apocalypse event to resume."));
            return 0;
        }
        state.paused = false;
        ApocalypseStateStore.save(source.getServer(), state);
        ApocalypseFortressService.resume(source.getServer());
        source.sendSuccess(() -> Component.literal("Apocalypse run #" + state.runId + " resumed at stage "
                + state.stage.name().toLowerCase(Locale.ROOT) + "."), true);
        return Command.SINGLE_SUCCESS;
    }

    private static int status(CommandSourceStack source) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        long heaven = state.playerFactions.values().stream()
                .filter(value -> value.equals(ApocalypseEventState.Faction.HEAVEN.name())).count();
        long hell = state.playerFactions.values().stream()
                .filter(value -> value.equals(ApocalypseEventState.Faction.HELL.name())).count();
        long neutral = state.playerFactions.values().stream()
                .filter(value -> value.equals(ApocalypseEventState.Faction.NEUTRAL.name())).count();
        String status = state.active ? (state.paused ? "PAUSED" : "ACTIVE") : "INACTIVE";
        source.sendSuccess(() -> Component.literal(
                "Apocalypse status: " + status
                        + " | run #" + state.runId
                        + " | mode: " + state.mode.name().toLowerCase(Locale.ROOT)
                        + " | stage: " + state.stage.name().toLowerCase(Locale.ROOT)
                        + " | allegiance locked: " + state.factionLocked
                        + " | players: Heaven " + heaven + ", Hell " + hell + ", Neutral " + neutral
                        + " | total runs: " + state.runCounter), false);
        return Command.SINGLE_SUCCESS;
    }

    private static int setStage(CommandSourceStack source, ApocalypseEventState.Stage requestedStage) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        if (!state.active) {
            source.sendFailure(Component.literal("Start an Apocalypse run before changing its stage."));
            return 0;
        }
        if (state.paused) {
            source.sendFailure(Component.literal("Resume the Apocalypse run before changing its stage."));
            return 0;
        }
        if (requestedStage.ordinal() >= ApocalypseEventState.Stage.DESCENT.ordinal()
                && (!state.celestialFortressGenerated || !state.infernalFortressGenerated)) {
            source.sendFailure(Component.literal("Generate both fortresses before advancing beyond the Declaration stage."));
            return 0;
        }
        if (requestedStage.ordinal() < state.stage.ordinal()) {
            source.sendFailure(Component.literal("Stages cannot move backwards. Stop and start a new run to retest an earlier stage."));
            return 0;
        }
        if (!state.advanceTo(requestedStage)) {
            source.sendFailure(Component.literal("That stage transition is not valid."));
            return 0;
        }
        ApocalypseStateStore.save(source.getServer(), state);
        source.sendSuccess(() -> Component.literal("Apocalypse run #" + state.runId + " advanced to "
                + requestedStage.name().toLowerCase(Locale.ROOT) + "."
                + (state.factionLocked ? " Player allegiance is now locked." : "")), true);
        return Command.SINGLE_SUCCESS;
    }

    private static int join(CommandSourceStack source, ApocalypseEventState.Faction faction)
            throws com.mojang.brigadier.exceptions.CommandSyntaxException {
        ServerPlayer player = source.getPlayerOrException();
        return setPlayerFaction(source, player, faction, true);
    }

    private static int setFaction(CommandSourceStack source, ServerPlayer player,
                                  ApocalypseEventState.Faction faction) {
        return setPlayerFaction(source, player, faction, false);
    }

    private static int setPlayerFaction(CommandSourceStack source, ServerPlayer player,
                                        ApocalypseEventState.Faction faction, boolean selfJoin) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        if (!state.canChangeFaction()) {
            source.sendFailure(Component.literal("Faction allegiance can only change during an active event before the Final Confrontation."));
            return 0;
        }
        if (!state.setPlayerFaction(player.getUUID(), faction)) {
            source.sendFailure(Component.literal("Could not update faction allegiance."));
            return 0;
        }
        ApocalypseStateStore.save(source.getServer(), state);
        String message = player.getName().getString() + " is now aligned with "
                + faction.name().toLowerCase(Locale.ROOT) + ".";
        if (selfJoin) {
            source.sendSuccess(() -> Component.literal("You are now aligned with "
                    + faction.name().toLowerCase(Locale.ROOT) + "."), false);
        } else {
            source.sendSuccess(() -> Component.literal(message), true);
        }
        return Command.SINGLE_SUCCESS;
    }

    private static int lockFactions(CommandSourceStack source) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        if (!state.active) {
            source.sendFailure(Component.literal("There is no active Apocalypse run."));
            return 0;
        }
        state.lockFactions();
        ApocalypseStateStore.save(source.getServer(), state);
        source.sendSuccess(() -> Component.literal("Faction allegiance is locked for Apocalypse run #"
                + state.runId + "."), true);
        return Command.SINGLE_SUCCESS;
    }

    private static int generateFortresses(CommandSourceStack source) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        BlockPos center;
        if (source.getLevel() == source.getServer().overworld()) {
            center = BlockPos.containing(source.getPosition());
        } else {
            center = source.getServer().overworld().getRespawnData().pos();
        }
        String result = ApocalypseFortressService.generate(source.getServer(), center, state.mode);
        if (result.startsWith("Safe sites selected")) {
            source.sendSuccess(() -> Component.literal(result), true);
            return Command.SINGLE_SUCCESS;
        }
        source.sendFailure(Component.literal(result));
        return 0;
    }

    private static int fortressStatus(CommandSourceStack source) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        source.sendSuccess(() -> Component.literal(ApocalypseFortressService.status(state)), false);
        return Command.SINGLE_SUCCESS;
    }

    private static int locateFortress(CommandSourceStack source, boolean heaven) {
        ApocalypseEventState state = ApocalypseStateStore.get(source.getServer());
        source.sendSuccess(() -> Component.literal(ApocalypseFortressService.locate(state, heaven)), false);
        return Command.SINGLE_SUCCESS;
    }
}
'''
(java_root / "ApocalypseCommands.java").write_text(commands_source, encoding="utf-8")

mod_source = r'''package com.kuku.heavenhell.apocalypse;

import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** Separate entrypoint for the Heaven & Hell SMP finale systems. */
public final class ApocalypseMod implements ModInitializer {
    private static final Logger LOGGER = LoggerFactory.getLogger("HeavenAndHell/Apocalypse");

    @Override
    public void onInitialize() {
        ServerLifecycleEvents.SERVER_STARTED.register(ApocalypseStateStore::load);
        ServerLifecycleEvents.SERVER_STOPPING.register(ApocalypseStateStore::save);
        CommandRegistrationCallback.EVENT.register((dispatcher, registryAccess, environment) ->
                ApocalypseCommands.register(dispatcher));
        ApocalypseFortressService.register();
        LOGGER.info("Apocalypse event and fortress systems initialized.");
    }
}
'''
(java_root / "ApocalypseMod.java").write_text(mod_source, encoding="utf-8")

state_path = java_root / "ApocalypseEventState.java"
state_text = state_path.read_text(encoding="utf-8")
marker = "    public boolean setPlayerFaction(UUID playerId, Faction faction) {"
if "fortressesAlreadyStarted()" not in state_text:
    state_text = state_text.replace(marker, """    public boolean fortressesAlreadyStarted() {
        return celestialFortressGenerated || infernalFortressGenerated || fortressGenerationInProgress;
    }

""" + marker)
    state_path.write_text(state_text, encoding="utf-8")

print("Applied Apocalypse fortress generator, user structure resources, active Infernal portal and fortress commands.")
