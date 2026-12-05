from pathlib import Path
import sys

root = Path(sys.argv[1])
matches = list(root.rglob("ApocalypseSounds.java"))
if len(matches) != 1:
    raise SystemExit(f"Expected one ApocalypseSounds.java, found {len(matches)}")
path = matches[0]
source = path.read_text(encoding="utf-8")
old = "player.playNotifySound(sound, SoundSource.AMBIENT, volume, pitch);"
new = "player.serverLevel().playSound(null, player.blockPosition(), sound, SoundSource.AMBIENT, volume, pitch);"
if old in source:
    path.write_text(source.replace(old, new), encoding="utf-8")
    print("Patched Apocalypse sound playback for Minecraft 1.21.11")
elif new in source:
    print("Apocalypse sound playback compatibility patch already applied")
else:
    raise SystemExit("Could not locate the expected Apocalypse sound playback call")
