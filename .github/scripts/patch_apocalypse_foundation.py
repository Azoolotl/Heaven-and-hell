from pathlib import Path
import json
import sys

project = Path(sys.argv[1] if len(sys.argv) > 1 else "project/heaven-hell-fabric")
java_root = project / "src/main/java/com/kuku/heavenhell/apocalypse"
resources = project / "src/main/resources"

if not project.is_dir():
    raise SystemExit(f"Apocalypse patch could not find project directory: {project}")

sources = {
    "ApocalypseEventState.java": r'''package com.kuku.heavenhell.apocalypse;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;

/**
 * Persisted state for one Apocalypse run.
 *
 * This class deliberately contains event metadata only. World structures,
 * spawned armies and boss entities are added by later Apocalypse milestones.
 */
public final class ApocalypseEventState {
    public int schemaVersion = 1;
    public long runCounter = 0L;
    public long runId = 0L;
    public boolean active = false;
    public boolean paused = false;
    public boolean factionLocked = false;
    public Mode mode = Mode.NONE;
    public Stage stage = Stage.IDLE;
    public Map<String, String> playerFactions = new LinkedHashMap<>();

    public enum Mode {
        NONE,
        TEST,
        SMP
    }

    public enum Stage {
        IDLE,
        DECLARATION,
        DESCENT,
        WAR,
        CONFRONTATION,
        JUDGMENT
    }

    public enum Faction {
        HEAVEN,
        HELL,
        NEUTRAL
    }

    public void beginRun(Mode selectedMode) {
        runCounter++;
        runId = runCounter;
        mode = selectedMode;
        active = true;
        paused = false;
        factionLocked = false;
        stage = Stage.DECLARATION;
        playerFactions.clear();
    }

    public void endRun() {
        active = false;
        paused = false;
        factionLocked = false;
        stage = Stage.IDLE;
        playerFactions.clear();
    }

    public boolean canChangeFaction() {
        return active
                && !paused
                && !factionLocked
                && stage.ordinal() < Stage.CONFRONTATION.ordinal();
    }

    public boolean setPlayerFaction(UUID playerId, Faction faction) {
        if (!canChangeFaction()) {
            return false;
        }
        playerFactions.put(playerId.toString(), faction.name());
        return true;
    }

    public boolean advanceTo(Stage requestedStage) {
        if (!active || requestedStage == Stage.IDLE || requestedStage.ordinal() < stage.ordinal()) {
            return false;
        }
        stage = requestedStage;
        if (stage.ordinal() >= Stage.CONFRONTATION.ordinal()) {
            factionLocked = true;
        }
        return true;
    }

    public void lockFactions() {
        if (active && stage.ordinal() < Stage.CONFRONTATION.ordinal()) {
            factionLocked = true;
        }
    }

    public void normalizeAfterLoad() {
        if (mode == null) mode = Mode.NONE;
        if (stage == null) stage = active ? Stage.DECLARATION : Stage.IDLE;
        if (playerFactions == null) playerFactions = new LinkedHashMap<>();
        if (runCounter < runId) runCounter = runId;
        if (!active) {
            paused = false;
            stage = Stage.IDLE;
            factionLocked = false;
        }
        if (active && stage.ordinal() >= Stage.CONFRONTATION.ordinal()) {
            factionLocked = true;
        }
    }
}
''',
    "ApocalypseStateStore.java": r'''package com.kuku.heavenhell.apocalypse;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonParseException;
import net.minecraft.server.MinecraftServer;
import net.minecraft.world.level.storage.LevelResource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Map;
import java.util.WeakHashMap;

/**
 * Stores Apocalypse run metadata in the world's data directory.
 * Writes happen on explicit state changes and during server shutdown, not on
 * every tick. An in-progress event is paused automatically after a restart.
 */
public final class ApocalypseStateStore {
    private static final Logger LOGGER = LoggerFactory.getLogger("HeavenAndHell/Apocalypse");
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();
    private static final Map<MinecraftServer, ApocalypseEventState> STATES = new WeakHashMap<>();

    private ApocalypseStateStore() {
    }

    public static void load(MinecraftServer server) {
        ApocalypseEventState state = read(server);
        if (state.active) {
            state.paused = true;
            write(server, state);
            LOGGER.info("Paused Apocalypse run {} after server startup; an administrator can resume it.", state.runId);
        }
        STATES.put(server, state);
    }

    public static ApocalypseEventState get(MinecraftServer server) {
        return STATES.computeIfAbsent(server, ApocalypseStateStore::read);
    }

    public static void save(MinecraftServer server) {
        ApocalypseEventState state = STATES.get(server);
        if (state != null) {
            write(server, state);
        }
    }

    public static void save(MinecraftServer server, ApocalypseEventState state) {
        STATES.put(server, state);
        write(server, state);
    }

    private static ApocalypseEventState read(MinecraftServer server) {
        Path file = stateFile(server);
        if (!Files.exists(file)) {
            return new ApocalypseEventState();
        }

        try {
            ApocalypseEventState state = GSON.fromJson(Files.readString(file, StandardCharsets.UTF_8),
                    ApocalypseEventState.class);
            if (state == null) state = new ApocalypseEventState();
            state.normalizeAfterLoad();
            return state;
        } catch (IOException | JsonParseException exception) {
            Path backup = file.resolveSibling("apocalypse_state.json.corrupt");
            try {
                Files.move(file, backup, StandardCopyOption.REPLACE_EXISTING);
            } catch (IOException moveException) {
                LOGGER.error("Could not quarantine invalid Apocalypse state file {}", file, moveException);
            }
            LOGGER.error("Could not read Apocalypse state. A fresh event state will be created.", exception);
            return new ApocalypseEventState();
        }
    }

    private static void write(MinecraftServer server, ApocalypseEventState state) {
        Path file = stateFile(server);
        Path temporary = file.resolveSibling(file.getFileName() + ".tmp");
        try {
            Files.createDirectories(file.getParent());
            Files.writeString(temporary, GSON.toJson(state), StandardCharsets.UTF_8);
            try {
                Files.move(temporary, file, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException exception) {
                Files.move(temporary, file, StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (IOException exception) {
            LOGGER.error("Failed to save Apocalypse state to {}", file, exception);
        }
    }

    private static Path stateFile(MinecraftServer server) {
        return server.getWorldPath(LevelResource.ROOT)
                .resolve("data")
                .resolve("apocalypse_state.json");
    }
}
''',
    "ApocalypseCommands.java": r'''package com.kuku.heavenhell.apocalypse;

import com.mojang.brigadier.Command;
import com.mojang.brigadier.CommandDispatcher;
import net.minecraft.commands.CommandSourceStack;
import net.minecraft.commands.Commands;
import net.minecraft.commands.arguments.EntityArgument;
import net.minecraft.network.chat.Component;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerPlayer;

import java.util.Locale;
import java.util.Map;
import java.util.UUID;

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
                                .executes(context -> lockFactions(context.getSource())))));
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
        String message = player.getGameProfile().getName() + " is now aligned with "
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
}
''',
    "ApocalypseMod.java": r'''package com.kuku.heavenhell.apocalypse;

import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.command.v2.CommandRegistrationCallback;
import net.fabricmc.fabric.api.event.lifecycle.v1.ServerLifecycleEvents;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Separate Fabric entrypoint for the Apocalypse finale systems.
 * Keeping this isolated avoids modifying Heaven & Hell's existing initializer.
 */
public final class ApocalypseMod implements ModInitializer {
    private static final Logger LOGGER = LoggerFactory.getLogger("HeavenAndHell/Apocalypse");

    @Override
    public void onInitialize() {
        ServerLifecycleEvents.SERVER_STARTED.register(ApocalypseStateStore::load);
        ServerLifecycleEvents.SERVER_STOPPING.register(ApocalypseStateStore::save);
        CommandRegistrationCallback.EVENT.register((dispatcher, registryAccess, environment) ->
                ApocalypseCommands.register(dispatcher));
        LOGGER.info("Apocalypse event foundation initialized.");
    }
}
'''
}

for name, content in sources.items():
    target = java_root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")

mod_json_path = resources / "fabric.mod.json"
if not mod_json_path.is_file():
    raise SystemExit(f"Could not find Fabric metadata at {mod_json_path}")

metadata = json.loads(mod_json_path.read_text(encoding="utf-8"))
entrypoints = metadata.setdefault("entrypoints", {})
main_entrypoints = entrypoints.get("main", [])
if isinstance(main_entrypoints, str):
    main_entrypoints = [main_entrypoints]
if not isinstance(main_entrypoints, list):
    raise SystemExit("fabric.mod.json entrypoints.main must be a string or array")

new_entrypoint = "com.kuku.heavenhell.apocalypse.ApocalypseMod"
if new_entrypoint not in main_entrypoints:
    main_entrypoints.append(new_entrypoint)
entrypoints["main"] = main_entrypoints
mod_json_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

print("Applied Apocalypse foundation: persisted run state, admin commands, player allegiance commands and Fabric entrypoint.")
