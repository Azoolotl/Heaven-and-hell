#!/usr/bin/env python3
"""Install supplied Sovereign sound effects and wire boss summon/ambient/phase cues."""
from pathlib import Path
import base64
import io
import json
import sys
import zipfile

root = Path(sys.argv[1])
repo = Path.cwd()
audio_bundle = repo / ".github/assets/sovereign-audio.zip.b64"
resource_root = root / "src/main/resources/assets/heavenhell"
sound_dir = resource_root / "sounds"
sound_dir.mkdir(parents=True, exist_ok=True)

if not audio_bundle.exists():
    raise SystemExit(f"Missing supplied audio bundle: {audio_bundle}")
payload = base64.b64decode(audio_bundle.read_text(encoding="utf-8").strip(), validate=True)
with zipfile.ZipFile(io.BytesIO(payload)) as archive:
    for member in archive.infolist():
        if member.is_dir() or "/" in member.filename or "\\" in member.filename:
            raise SystemExit(f"Unexpected path in audio bundle: {member.filename}")
        if not member.filename.endswith(".ogg"):
            raise SystemExit(f"Unexpected non-OGG asset in audio bundle: {member.filename}")
        (sound_dir / member.filename).write_bytes(archive.read(member))

sounds_path = resource_root / "sounds.json"
sounds = json.loads(sounds_path.read_text(encoding="utf-8"))
mappings = {
    "holy_burst": "seraphiel_ability",
    "divine_judgement": "seraphiel_summon",
    "heavens_wrath": "seraphiel_ability",
    "infernal_blast": "malachar_summon",
    "hellfire_chains_hit": "malachar_ultimate",
    "hellfire_chains_miss": "malachar_ambient",
    "infernal_cataclysm": "malachar_ultimate",
}
for event, file_name in mappings.items():
    sounds[event] = {"sounds": [{"name": f"heavenhell:{file_name}"}]}
sounds_path.write_text(json.dumps(sounds, indent=2) + "\n", encoding="utf-8")

boss_path = root / "src/main/java/com/kuku/heavenhell/gameplay/SovereignBossService.java"
source = boss_path.read_text(encoding="utf-8")
if "import com.kuku.heavenhell.audio.AbilitySounds;" not in source:
    source = source.replace(
        "package com.kuku.heavenhell.gameplay;\n",
        "package com.kuku.heavenhell.gameplay;\n\nimport com.kuku.heavenhell.audio.AbilitySounds;\n",
        1
    )

old_spawn = """        if (!level.addFreshEntity(boss)) return false;
        return true;"""
new_spawn = """        if (!level.addFreshEntity(boss)) return false;
        level.playSound(null, boss.blockPosition(),
                key.equals("seraphiel") ? AbilitySounds.DIVINE_JUDGEMENT : AbilitySounds.INFERNAL_BLAST,
                net.minecraft.sounds.SoundSource.HOSTILE, 3.0F, 0.82F);
        return true;"""
if old_spawn not in source:
    raise SystemExit("Sovereign spawn audio anchor not found")
source = source.replace(old_spawn, new_spawn, 1)

old_phase = """            runtime.bar.setName(bossName(runtime.seraphiel, phase));
            announcePhase(boss, runtime.seraphiel, phase);"""
if old_phase not in source:
    raise SystemExit("Sovereign phase audio anchor not found")
new_phase = """            runtime.bar.setName(bossName(runtime.seraphiel, phase));
            announcePhase(boss, runtime.seraphiel, phase);
            if (phase == 3) {
                ((net.minecraft.server.level.ServerLevel) boss.level()).playSound(null, boss.blockPosition(),
                        runtime.seraphiel ? AbilitySounds.HEAVENS_WRATH : AbilitySounds.INFERNAL_CATACLYSM,
                        net.minecraft.sounds.SoundSource.HOSTILE, 2.6F, 0.78F);
            }"""
source = source.replace(old_phase, new_phase, 1)

old_age = """        runtime.age++;
        float progress = boss.getHealth()"""
if old_age not in source:
    raise SystemExit("Sovereign ambient audio tick anchor not found")
new_age = """        runtime.age++;
        if (!runtime.seraphiel && runtime.age % 600 == 0) {
            ((net.minecraft.server.level.ServerLevel) boss.level()).playSound(null, boss.blockPosition(),
                    AbilitySounds.HELLFIRE_CHAINS_MISS, net.minecraft.sounds.SoundSource.HOSTILE, 1.35F, 0.72F);
        }
        float progress = boss.getHealth()"""
source = source.replace(old_age, new_age, 1)
boss_path.write_text(source, encoding="utf-8")

print("Installed five OGG Sovereign assets, replaced seven legacy sound mappings, and wired boss audio cues.")
