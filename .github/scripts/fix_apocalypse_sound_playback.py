from pathlib import Path
import sys

root = Path(sys.argv[1])
matches = list(root.rglob("ApocalypseSounds.java"))
if len(matches) != 1:
    raise SystemExit(f"Expected one ApocalypseSounds.java, found {len(matches)}")
path = matches[0]
source = path.read_text(encoding="utf-8")
old = "player.playNotifySound(sound, SoundSource.AMBIENT, volume, pitch);"
bad = "player.serverLevel().playSound(null, player.blockPosition(), sound, SoundSource.AMBIENT, volume, pitch);"
new = "player.level().playSound(null, player.blockPosition(), sound, SoundSource.AMBIENT, volume, pitch);"
if old in source or bad in source:
    source = source.replace(old, new).replace(bad, new)
    path.write_text(source, encoding="utf-8")
    print("Patched Apocalypse sound playback using the Entity level API")
elif new in source:
    print("Apocalypse sound playback compatibility patch already applied")
else:
    raise SystemExit("Could not locate the expected Apocalypse sound playback call")
