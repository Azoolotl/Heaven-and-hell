#!/usr/bin/env python3
"""Compile mod bytecode for Java 21 while allowing Gradle/Loom to run on Java 25."""
from pathlib import Path
import sys

root = Path(sys.argv[1])
build_file = root / "build.gradle"
source = build_file.read_text(encoding="utf-8")
marker = "tasks.withType(org.gradle.api.tasks.compile.JavaCompile).configureEach {"
if marker not in source:
    source += """

// Loom 1.19.x runs on Java 25, but Minecraft 1.21.11 mods remain Java 21 compatible.
tasks.withType(org.gradle.api.tasks.compile.JavaCompile).configureEach {
    options.release = 21
}
"""
elif "options.release = 21" not in source:
    raise SystemExit("An existing JavaCompile block needs manual review before setting the release target")
build_file.write_text(source, encoding="utf-8")
print("Configured Java compilation to target class-file release 21.")
