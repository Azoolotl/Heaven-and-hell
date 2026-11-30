#!/usr/bin/env python3
"""Register Sovereign-specific sound events and wire boss summon/ambient/phase cues."""
from pathlib import Path
import json
import re
import sys

root = Path(sys.argv[1])
resource_root = root / "src/main/resources/assets/heavenhell"
sounds_path = resource_root / "sounds.json"
sounds = json.loads(sounds_path.read_text(encoding="utf-8"))
fallbacks = {
    "seraphiel_summon": "holy_burst",
    "seraphiel_ultimate": "heavens_wrath",
    "malachar_summon": "infernal_blast",
    "malachar_ambient": "hellfire_chains_miss",
    "malachar_ultimate": "infernal_cataclysm",
}
for event, existing_sound in fallbacks.items():
    sounds[event] = {"sounds": [{"name": f"heavenhell:{existing_sound}"}]}
sounds_path.write_text(json.dumps(sounds, indent=2) + chr(10), encoding="utf-8")

audio_path = root / "src/main/java/com/kuku/heavenhell/audio/AbilitySounds.java"
audio = audio_path.read_text(encoding="utf-8")
if "SERAPHIEL_SUMMON" not in audio:
    pattern = r'public static final ([A-Za-z0-9_]+) INFERNAL_CATACLYSM = register\("infernal_cataclysm"\);'
    match = re.search(pattern, audio)
    if not match:
        raise SystemExit("AbilitySounds registration anchor not found")
    event_type = match.group(1)
    additions = chr(10).join([
        f'    public static final {event_type} SERAPHIEL_SUMMON = register("seraphiel_summon");',
        f'    public static final {event_type} SERAPHIEL_ULTIMATE = register("seraphiel_ultimate");',
        f'    public static final {event_type} MALACHAR_SUMMON = register("malachar_summon");',
        f'    public static final {event_type} MALACHAR_AMBIENT = register("malachar_ambient");',
        f'    public static final {event_type} MALACHAR_ULTIMATE = register("malachar_ultimate");',
    ])
    audio = audio[:match.end()] + chr(10) + additions + audio[match.end():]
audio_path.write_text(audio, encoding="utf-8")

boss_path = root / "src/main/java/com/kuku/heavenhell/gameplay/SovereignBossService.java"
source = boss_path.read_text(encoding="utf-8")
if "import com.kuku.heavenhell.audio.AbilitySounds;" not in source:
    package_marker = "package com.kuku.heavenhell.gameplay;" + chr(10)
    source = source.replace(
        package_marker,
        package_marker + chr(10) + "import com.kuku.heavenhell.audio.AbilitySounds;" + chr(10),
        1
    )

old_spawn = """        if (!level.addFreshEntity(boss)) return false;
        return true;"""
new_spawn = """        if (!level.addFreshEntity(boss)) return false;
        level.playSound(null, boss.blockPosition(),
                key.equals("seraphiel") ? AbilitySounds.SERAPHIEL_SUMMON : AbilitySounds.MALACHAR_SUMMON,
                net.minecraft.sounds.SoundSource.HOSTILE, 3.0F, 0.82F);
        return true;"""
if old_spawn not in source:
    raise SystemExit("Sovereign spawn audio anchor not found")
source = source.replace(old_spawn, new_spawn, 1)

old_phase = """            runtime.bar.setName(bossName(runtime.seraphiel, phase));
            announcePhase(boss, runtime.seraphiel, phase);"""
new_phase = """            runtime.bar.setName(bossName(runtime.seraphiel, phase));
            announcePhase(boss, runtime.seraphiel, phase);
            if (phase == 3) {
                ((net.minecraft.server.level.ServerLevel) boss.level()).playSound(null, boss.blockPosition(),
                        runtime.seraphiel ? AbilitySounds.SERAPHIEL_ULTIMATE : AbilitySounds.MALACHAR_ULTIMATE,
                        net.minecraft.sounds.SoundSource.HOSTILE, 2.6F, 0.78F);
            }"""
if old_phase not in source:
    raise SystemExit("Sovereign phase audio anchor not found")
source = source.replace(old_phase, new_phase, 1)

old_age = """        runtime.age++;
        float progress = boss.getHealth()"""
new_age = """        runtime.age++;
        if (!runtime.seraphiel && runtime.age % 600 == 0) {
            ((net.minecraft.server.level.ServerLevel) boss.level()).playSound(null, boss.blockPosition(),
                    AbilitySounds.MALACHAR_AMBIENT, net.minecraft.sounds.SoundSource.HOSTILE, 1.35F, 0.72F);
        }
        float progress = boss.getHealth()"""
if old_age not in source:
    raise SystemExit("Sovereign ambient audio tick anchor not found")
source = source.replace(old_age, new_age, 1)

boss_path.write_text(source, encoding="utf-8")
print("Registered five Sovereign sound events with safe fallback assets and wired summon, phase-three, and Malachar ambient cues.")
