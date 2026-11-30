#!/usr/bin/env python3
"""Convert the supplied Blockbench rigs to GeckoLib 5 assets and install custom Sovereign entities."""
from pathlib import Path
import base64
import json
import re
import sys

root = Path(sys.argv[1])
repo = Path.cwd()
model_root = repo / ".github/models"
resources = root / "src/main/resources/assets/heavenhell"
java = root / "src/main/java/com/kuku/heavenhell"

def assemble(folder: Path, part_count: int):
    chunks = []
    for index in range(part_count):
        path = folder / f"part-{index:03d}.jsonfrag"
        if not path.exists():
            raise SystemExit(f"Missing staged Blockbench source chunk: {path}")
        chunks.append(path.read_text(encoding="utf-8"))
    raw = "".join(chunks)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as error:
        raise SystemExit(f"Staged Blockbench model is not valid JSON ({folder.name}): {error}") from error

def safe_name(value: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_]+", "_", value).strip("_").lower()
    if not name or name[0].isdigit():
        name = "bone_" + name
    return name

def convert_model(data, entity_name: str):
    textures = data.get("textures", [])
    texture = next((t for t in textures if t.get("source", "").startswith("data:image/png;base64,")), None)
    if texture is None:
        raise SystemExit(f"{entity_name}: no embedded PNG texture found")
    atlas = base64.b64decode(texture["source"].split(",", 1)[1], validate=True)

    elements = {element["uuid"]: element for element in data.get("elements", [])}
    uuid_to_name = {}
    used_names = set()

    def assign_names(groups):
        for group in groups:
            if not isinstance(group, dict):
                continue
            base = safe_name(group.get("name", "bone"))
            name = base
            suffix = 2
            while name in used_names:
                name = f"{base}_{suffix}"
                suffix += 1
            used_names.add(name)
            uuid_to_name[group["uuid"]] = name
            assign_names(group.get("children", []))

    roots = data.get("outliner", [])
    assign_names(roots)
    if not roots:
        raise SystemExit(f"{entity_name}: model has no outliner root")

    root_origin = roots[0].get("origin", [0, 0, 0])
    shift = [-float(axis) for axis in root_origin]

    def shifted(vector):
        return [round(float(vector[index]) + shift[index], 4) for index in range(3)]

    bones = []

    def add_group(group, parent=None):
        name = uuid_to_name[group["uuid"]]
        bone = {"name": name, "pivot": shifted(group.get("origin", [0, 0, 0]))}
        rotation = group.get("rotation", [0, 0, 0])
        if any(abs(float(value)) > 1e-6 for value in rotation):
            bone["rotation"] = [float(value) for value in rotation]
        if parent is not None:
            bone["parent"] = parent
        # Parent bones must precede their children in Bedrock geometry.
        bones.append(bone)

        cubes = []
        for child in group.get("children", []):
            if isinstance(child, dict):
                add_group(child, name)
                continue
            element = elements.get(child) if isinstance(child, str) else None
            if element is None:
                continue

            start = element["from"]
            end = element["to"]
            cube = {
                "origin": shifted(start),
                "size": [round(float(end[axis]) - float(start[axis]), 4) for axis in range(3)]
            }
            element_rotation = element.get("rotation", [0, 0, 0])
            if any(abs(float(value)) > 1e-6 for value in element_rotation):
                cube["pivot"] = shifted(element.get("origin", start))
                cube["rotation"] = [float(value) for value in element_rotation]

            faces = {}
            for face_name, face in element.get("faces", {}).items():
                coords = face.get("uv")
                if not coords or len(coords) != 4:
                    continue
                u1, v1, u2, v2 = [float(value) for value in coords]
                faces[face_name] = {
                    "uv": [round(u1, 4), round(v1, 4)],
                    "uv_size": [round(u2 - u1, 4), round(v2 - v1, 4)]
                }
            if faces:
                cube["uv"] = faces
            if element.get("inflate"):
                cube["inflate"] = float(element["inflate"])
            if element.get("mirror"):
                cube["mirror"] = True
            cubes.append(cube)

        if cubes:
            bone["cubes"] = cubes

    for group in roots:
        add_group(group)

    all_starts = [element["from"] for element in data["elements"]]
    all_ends = [element["to"] for element in data["elements"]]
    xs = [float(point[0]) for point in all_starts + all_ends]
    ys = [float(point[1]) for point in all_starts + all_ends]
    zs = [float(point[2]) for point in all_starts + all_ends]
    width = max(xs) - min(xs)
    height = max(ys) - min(ys)
    depth = max(zs) - min(zs)

    geometry = {
        "format_version": "1.12.0",
        "minecraft:geometry": [{
            "description": {
                "identifier": f"geometry.{entity_name}",
                "texture_width": int(texture["width"]),
                "texture_height": int(texture["height"]),
                "visible_bounds_width": max(width, depth) / 16.0 + 1.0,
                "visible_bounds_height": height / 16.0 + 1.0,
                "visible_bounds_offset": [0, height / 32.0, 0]
            },
            "bones": bones
        }]
    }

    animations = {}
    loop_types = {"loop": True, "once": False, "hold": "hold_on_last_frame"}
    for animation in data.get("animations", []):
        animation_entry = {
            "animation_length": float(animation.get("length", 0)),
            "loop": loop_types.get(animation.get("loop"), False),
            "bones": {}
        }
        for group_uuid, animator in animation.get("animators", {}).items():
            bone_name = uuid_to_name.get(group_uuid)
            if bone_name is None:
                continue
            tracks = {}
            for keyframe in animator.get("keyframes", []):
                channel = {
                    "rotation": "rotation",
                    "position": "position",
                    "scale": "scale"
                }.get(keyframe.get("channel"))
                if channel is None:
                    continue
                points = keyframe.get("data_points") or []
                if not points:
                    continue
                point = points[0]
                time = str(round(float(keyframe.get("time", 0)), 4))
                tracks.setdefault(channel, {})[time] = [
                    round(float(point.get(axis, 0)), 4) for axis in ("x", "y", "z")
                ]
            if tracks:
                animation_entry["bones"][bone_name] = tracks
        animations[animation["name"]] = animation_entry

    animation_data = {"format_version": "1.8.0", "animations": animations}
    return geometry, animation_data, atlas, len(bones), sum(len(bone.get("cubes", [])) for bone in bones), len(animations)

for entity_name, folder, count in (
    ("seraphiel", model_root / "seraphiel", 27),
    ("malachar", model_root / "malachar", 26)
):
    data = assemble(folder, count)
    geometry, animation_data, atlas, bone_count, cube_count, animation_count = convert_model(data, entity_name)
    (resources / "geckolib/models/entity").mkdir(parents=True, exist_ok=True)
    (resources / "geckolib/animations/entity").mkdir(parents=True, exist_ok=True)
    (resources / "textures/entity").mkdir(parents=True, exist_ok=True)
    (resources / f"geckolib/models/entity/{entity_name}.geo.json").write_text(
        json.dumps(geometry, separators=(",", ":")), encoding="utf-8")
    (resources / f"geckolib/animations/entity/{entity_name}.animation.json").write_text(
        json.dumps(animation_data, separators=(",", ":")), encoding="utf-8")
    (resources / f"textures/entity/{entity_name}.png").write_bytes(atlas)
    print(f"{entity_name}: {bone_count} bones, {cube_count} cubes, {animation_count} animations, {len(atlas)} texture bytes")

# GeckoLib 5.4.6 Fabric artifact for Minecraft 1.21.11.
gradle_file = root / "build.gradle"
if not gradle_file.exists():
    raise SystemExit("Expected Groovy build.gradle was not found")
gradle = gradle_file.read_text(encoding="utf-8")

repository_block = """
repositories {
    maven {
        name = "GeckoLib"
        url = "https://dl.cloudsmith.io/public/geckolib3/geckolib/maven/"
        content {
            includeGroup "software.bernie.geckolib"
        }
    }
}
"""
compile_dependency = 'implementation "software.bernie.geckolib:geckolib-fabric-1.21.11:5.4.6"'
mod_dependency = 'modImplementation "software.bernie.geckolib:geckolib-fabric-1.21.11:5.4.6"'
if "name = \"GeckoLib\"" not in gradle:
    gradle += chr(10) + repository_block
if compile_dependency not in gradle:
    gradle += chr(10) + "dependencies {" + chr(10) + "    " + compile_dependency + chr(10) + "}" + chr(10)
if mod_dependency not in gradle:
    gradle += chr(10) + "dependencies {" + chr(10) + "    " + mod_dependency + chr(10) + "}" + chr(10)
if compile_dependency not in gradle or mod_dependency not in gradle:
    raise SystemExit("Failed to inject both GeckoLib dependency configurations")
gradle_file.write_text(gradle, encoding="utf-8")
print("GeckoLib wiring verified in build.gradle:")
for number, line in enumerate(gradle.splitlines(), 1):
    if "GeckoLib" in line or "geckolib" in line.lower():
        print(f"  {number}: {line}")

# Declare GeckoLib as a required runtime mod dependency.
metadata_path = root / "src/main/resources/fabric.mod.json"
metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
metadata.setdefault("depends", {})["geckolib"] = ">=5.4.6"
metadata_path.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

entities_dir = java / "entities"
entities_dir.mkdir(parents=True, exist_ok=True)

entities_registry = r'''package com.kuku.heavenhell.entities;

import com.kuku.heavenhell.HeavenHell;
import com.kuku.heavenhell.entities.mob.MalacharEntity;
import com.kuku.heavenhell.entities.mob.SeraphielEntity;
import net.fabricmc.fabric.api.object.builder.v1.entity.FabricDefaultAttributeRegistry;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.MobCategory;

public final class HeavenHellEntities {
    private HeavenHellEntities() {}

    private static ResourceKey<EntityType<?>> key(String path) {
        return ResourceKey.create(Registries.ENTITY_TYPE, Identifier.fromNamespaceAndPath(HeavenHell.MOD_ID, path));
    }

    public static final EntityType<SeraphielEntity> SERAPHIEL = register(
            "seraphiel",
            EntityType.Builder.<SeraphielEntity>of(SeraphielEntity::new, MobCategory.MONSTER)
                    .sized(10.6F, 7.5F).clientTrackingRange(12).updateInterval(2));

    public static final EntityType<MalacharEntity> MALACHAR = register(
            "malachar",
            EntityType.Builder.<MalacharEntity>of(MalacharEntity::new, MobCategory.MONSTER)
                    .sized(4.6F, 7.0F).clientTrackingRange(12).updateInterval(2));

    private static <T extends net.minecraft.world.entity.Entity> EntityType<T> register(
            String name, EntityType.Builder<T> builder) {
        ResourceKey<EntityType<?>> key = key(name);
        return Registry.register(BuiltInRegistries.ENTITY_TYPE, key, builder.build(key));
    }

    public static void initialize() {
        FabricDefaultAttributeRegistry.register(SERAPHIEL, SeraphielEntity.createAttributes());
        FabricDefaultAttributeRegistry.register(MALACHAR, MalacharEntity.createAttributes());
        HeavenHell.LOGGER.info("Registered custom Seraphiel and Malachar entity types");
    }
}
'''
(entities_dir / "HeavenHellEntities.java").write_text(entities_registry, encoding="utf-8")

mob_dir = entities_dir / "mob"
mob_dir.mkdir(parents=True, exist_ok=True)

seraphiel_java = r'''package com.kuku.heavenhell.entities.mob;

import software.bernie.geckolib.animatable.GeoEntity;
import software.bernie.geckolib.animatable.instance.AnimatableInstanceCache;
import software.bernie.geckolib.animation.AnimatableManager;
import software.bernie.geckolib.animation.AnimationController;
import software.bernie.geckolib.animation.RawAnimation;
import software.bernie.geckolib.animation.PlayState;
import software.bernie.geckolib.util.GeckoLibUtil;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;

public final class SeraphielEntity extends PathfinderMob implements GeoEntity {
    private static final RawAnimation IDLE = RawAnimation.begin().thenLoop("animation.seraphiel-first-seraph.regal_idle");
    private static final RawAnimation WALK = RawAnimation.begin().thenLoop("animation.seraphiel-first-seraph.measured_walk");
    private final AnimatableInstanceCache geoCache = GeckoLibUtil.createInstanceCache(this);

    public SeraphielEntity(EntityType<? extends SeraphielEntity> type, Level level) {
        super(type, level);
        this.setPersistenceRequired();
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Mob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, 1350.0D)
                .add(Attributes.MOVEMENT_SPEED, 0.34D)
                .add(Attributes.ATTACK_DAMAGE, 18.0D)
                .add(Attributes.ARMOR, 10.0D)
                .add(Attributes.KNOCKBACK_RESISTANCE, 1.0D)
                .add(Attributes.FOLLOW_RANGE, 64.0D);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new MeleeAttackGoal(this, 1.1D, true));
        this.goalSelector.addGoal(2, new WaterAvoidingRandomStrollGoal(this, 0.8D));
        this.goalSelector.addGoal(3, new LookAtPlayerGoal(this, Player.class, 24.0F));
        this.goalSelector.addGoal(4, new RandomLookAroundGoal(this));
        this.targetSelector.addGoal(1, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public void registerControllers(AnimatableManager.ControllerRegistrar controllers) {
        controllers.add(new AnimationController<>( "movement", 5, state -> state.isMoving()
                ? state.setAndContinue(WALK)
                : state.setAndContinue(IDLE)));
        controllers.add(new AnimationController<>( "actions", 0, state -> PlayState.STOP)
                .triggerableAnim("solar_punch", RawAnimation.begin().thenPlay("animation.seraphiel-first-seraph.solar_punch"))
                .triggerableAnim("wing_surge", RawAnimation.begin().thenPlay("animation.seraphiel-first-seraph.wing_surge"))
                .triggerableAnim("last_solar_phase", RawAnimation.begin().thenPlay("animation.seraphiel-first-seraph.last_solar_phase")));
    }

    @Override
    public AnimatableInstanceCache getAnimatableInstanceCache() {
        return this.geoCache;
    }
}
'''
(mob_dir / "SeraphielEntity.java").write_text(seraphiel_java, encoding="utf-8")

malachar_java = r'''package com.kuku.heavenhell.entities.mob;

import software.bernie.geckolib.animatable.GeoEntity;
import software.bernie.geckolib.animatable.instance.AnimatableInstanceCache;
import software.bernie.geckolib.animation.AnimatableManager;
import software.bernie.geckolib.animation.AnimationController;
import software.bernie.geckolib.animation.RawAnimation;
import software.bernie.geckolib.animation.PlayState;
import software.bernie.geckolib.util.GeckoLibUtil;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.Mob;
import net.minecraft.world.entity.PathfinderMob;
import net.minecraft.world.entity.ai.attributes.AttributeSupplier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.ai.goal.FloatGoal;
import net.minecraft.world.entity.ai.goal.LookAtPlayerGoal;
import net.minecraft.world.entity.ai.goal.MeleeAttackGoal;
import net.minecraft.world.entity.ai.goal.RandomLookAroundGoal;
import net.minecraft.world.entity.ai.goal.WaterAvoidingRandomStrollGoal;
import net.minecraft.world.entity.ai.goal.target.NearestAttackableTargetGoal;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.level.Level;

public final class MalacharEntity extends PathfinderMob implements GeoEntity {
    private static final RawAnimation IDLE = RawAnimation.begin().thenLoop("animation.malachar-infernal-sovereign.sovereign_idle");
    private static final RawAnimation WALK = RawAnimation.begin().thenLoop("animation.malachar-infernal-sovereign.armored_walk");
    private final AnimatableInstanceCache geoCache = GeckoLibUtil.createInstanceCache(this);

    public MalacharEntity(EntityType<? extends MalacharEntity> type, Level level) {
        super(type, level);
        this.setPersistenceRequired();
    }

    public static AttributeSupplier.Builder createAttributes() {
        return Mob.createMobAttributes()
                .add(Attributes.MAX_HEALTH, 1500.0D)
                .add(Attributes.MOVEMENT_SPEED, 0.31D)
                .add(Attributes.ATTACK_DAMAGE, 20.0D)
                .add(Attributes.ARMOR, 13.0D)
                .add(Attributes.KNOCKBACK_RESISTANCE, 1.0D)
                .add(Attributes.FOLLOW_RANGE, 64.0D);
    }

    @Override
    protected void registerGoals() {
        this.goalSelector.addGoal(0, new FloatGoal(this));
        this.goalSelector.addGoal(1, new MeleeAttackGoal(this, 1.05D, true));
        this.goalSelector.addGoal(2, new WaterAvoidingRandomStrollGoal(this, 0.8D));
        this.goalSelector.addGoal(3, new LookAtPlayerGoal(this, Player.class, 24.0F));
        this.goalSelector.addGoal(4, new RandomLookAroundGoal(this));
        this.targetSelector.addGoal(1, new NearestAttackableTargetGoal<>(this, Player.class, true));
    }

    @Override
    public void registerControllers(AnimatableManager.ControllerRegistrar controllers) {
        controllers.add(new AnimationController<>( "movement", 5, state -> state.isMoving()
                ? state.setAndContinue(WALK)
                : state.setAndContinue(IDLE)));
        controllers.add(new AnimationController<>( "actions", 0, state -> PlayState.STOP)
                .triggerableAnim("infernal_hammer_strike", RawAnimation.begin().thenPlay("animation.malachar-infernal-sovereign.infernal_hammer_strike"))
                .triggerableAnim("infernal_eruption", RawAnimation.begin().thenPlay("animation.malachar-infernal-sovereign.infernal_eruption"))
                .triggerableAnim("sovereign_final_phase", RawAnimation.begin().thenPlay("animation.malachar-infernal-sovereign.sovereign_final_phase")));
    }

    @Override
    public AnimatableInstanceCache getAnimatableInstanceCache() {
        return this.geoCache;
    }
}
'''
(mob_dir / "MalacharEntity.java").write_text(malachar_java, encoding="utf-8")

# Initialize custom entity types before the encounter service is registered.
entrypoint = java / "HeavenHell.java"
entry = entrypoint.read_text(encoding="utf-8")
if "import com.kuku.heavenhell.entities.HeavenHellEntities;" not in entry:
    entry = entry.replace("import com.kuku.heavenhell.items.ModItems;\n",
                          "import com.kuku.heavenhell.items.ModItems;\nimport com.kuku.heavenhell.entities.HeavenHellEntities;\n", 1)
if "HeavenHellEntities.initialize();" not in entry:
    entry = entry.replace("        ModItems.initialize();\n",
                          "        HeavenHellEntities.initialize();\n        ModItems.initialize();\n", 1)
entrypoint.write_text(entry, encoding="utf-8")

# Register dedicated GeckoLib renderers. Vanilla Vindicator/Wither Skeleton renderers remain untouched.
client = java / "client/HeavenHellClient.java"
client_source = client.read_text(encoding="utf-8")
if "import com.kuku.heavenhell.entities.HeavenHellEntities;" not in client_source:
    client_source = client_source.replace("import com.kuku.heavenhell.HeavenHell;\n",
        "import com.kuku.heavenhell.HeavenHell;\nimport com.kuku.heavenhell.entities.HeavenHellEntities;\n", 1)
if "import software.bernie.geckolib.renderer.GeoEntityRenderer;" not in client_source:
    client_source = client_source.replace("import com.kuku.heavenhell.entities.HeavenHellEntities;\n",
        "import com.kuku.heavenhell.entities.HeavenHellEntities;\nimport software.bernie.geckolib.renderer.GeoEntityRenderer;\n", 1)
if "import net.minecraft.client.renderer.entity.EntityRenderers;" not in client_source:
    client_source = client_source.replace("import net.fabricmc.api.ClientModInitializer;\n",
        "import net.fabricmc.api.ClientModInitializer;\nimport net.minecraft.client.renderer.entity.EntityRenderers;\n", 1)
client_marker = "    public void onInitializeClient() {\n"
if "EntityRenderers.register(HeavenHellEntities.SERAPHIEL" not in client_source:
    if client_marker not in client_source:
        raise SystemExit("Could not find client initialization method")
    client_source = client_source.replace(client_marker, client_marker +
        "        EntityRenderers.register(HeavenHellEntities.SERAPHIEL, context -> new GeoEntityRenderer<>(context, HeavenHellEntities.SERAPHIEL));\n" +
        "        EntityRenderers.register(HeavenHellEntities.MALACHAR, context -> new GeoEntityRenderer<>(context, HeavenHellEntities.MALACHAR));\n", 1)
client.write_text(client_source, encoding="utf-8")

# Replace the vanilla encounter placeholders with the new animated Sovereign entities.
boss_file = java / "gameplay/SovereignBossService.java"
boss_source = boss_file.read_text(encoding="utf-8")
for import_line in (
    "import com.kuku.heavenhell.entities.HeavenHellEntities;\n",
    "import com.kuku.heavenhell.entities.mob.SeraphielEntity;\n",
    "import com.kuku.heavenhell.entities.mob.MalacharEntity;\n",
):
    if import_line not in boss_source:
        boss_source = boss_source.replace("package com.kuku.heavenhell.gameplay;\n",
                                          "package com.kuku.heavenhell.gameplay;\n\n" + import_line, 1)

boss_source, seraphiel_changes = re.subn(
    r'EntityType\.VINDICATOR\.create\(level,\s*EntitySpawnReason\.[A-Z_]+\)',
    'HeavenHellEntities.SERAPHIEL.create(level, EntitySpawnReason.EVENT)',
    boss_source,
)
boss_source, malachar_changes = re.subn(
    r'EntityType\.WITHER_SKELETON\.create\(level,\s*EntitySpawnReason\.[A-Z_]+\)',
    'HeavenHellEntities.MALACHAR.create(level, EntitySpawnReason.EVENT)',
    boss_source,
)
if seraphiel_changes == 0 or malachar_changes == 0:
    raise SystemExit(f"Could not replace vanilla sovereign placeholders (seraphiel={seraphiel_changes}, malachar={malachar_changes})")

phase_marker = "            announcePhase(boss, runtime.seraphiel, phase);\n"
if "triggerAnim(\"actions\", \"last_solar_phase\")" not in boss_source:
    if phase_marker not in boss_source:
        raise SystemExit("Sovereign phase transition animation anchor not found")
    boss_source = boss_source.replace(phase_marker, phase_marker +
        "            if (phase == 3) {\n" +
        "                if (boss instanceof SeraphielEntity entity) entity.triggerAnim(\"actions\", \"last_solar_phase\");\n" +
        "                if (boss instanceof MalacharEntity entity) entity.triggerAnim(\"actions\", \"sovereign_final_phase\");\n" +
        "            }\n", 1)

def insert_attack_trigger(source, method_name, line):
    pattern = rf'(private static void {method_name}\([^)]*\)\s*\{{)'
    updated, changes = re.subn(pattern, lambda match: match.group(1) + "\n        " + line,
                               source, count=1, flags=re.S)
    if changes == 0:
        raise SystemExit(f"Could not find Sovereign attack method: {method_name}")
    return updated

if 'triggerAnim("actions", runtime.phase == 1 ? "solar_punch" : "wing_surge")' not in boss_source:
    boss_source = insert_attack_trigger(
        boss_source, "attackSeraphiel",
        'if (boss instanceof SeraphielEntity entity) entity.triggerAnim("actions", runtime.phase == 1 ? "solar_punch" : "wing_surge");')
if 'triggerAnim("actions", runtime.phase == 1 ? "infernal_hammer_strike" : "infernal_eruption")' not in boss_source:
    boss_source = insert_attack_trigger(
        boss_source, "attackMalachar",
        'if (boss instanceof MalacharEntity entity) entity.triggerAnim("actions", runtime.phase == 1 ? "infernal_hammer_strike" : "infernal_eruption");')
boss_file.write_text(boss_source, encoding="utf-8")

print("Converted both supplied Blockbench rigs, registered GeckoLib entities/renderers, and replaced the vanilla boss placeholders.")
