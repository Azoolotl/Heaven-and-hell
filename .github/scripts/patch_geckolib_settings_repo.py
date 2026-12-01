#!/usr/bin/env python3
"""Expose GeckoLib Maven through Gradle settings-level dependency repositories."""
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
settings = next((root / name for name in ("settings.gradle", "settings.gradle.kts") if (root / name).exists()), None)
if settings is None:
    raise SystemExit("No settings.gradle(.kts) found for GeckoLib repository registration")

source = settings.read_text(encoding="utf-8")
maven = '''
            maven {
                name = "GeckoLib"
                url = uri("https://dl.cloudsmith.io/public/geckolib3/geckolib/maven/")
                content { includeGroup("software.bernie.geckolib") }
            }
'''

start = source.find("dependencyResolutionManagement")
if start < 0:
    source += '''
 
dependencyResolutionManagement {
    repositories {
''' + maven + '''    }
}
'''
else:
    repos = source.find("repositories", start)
    if repos < 0:
        # Create a repositories block inside dependencyResolutionManagement.
        open_brace = source.find("{", start)
        if open_brace < 0:
            raise SystemExit("Malformed dependencyResolutionManagement block")
        source = source[:open_brace + 1] + '''
    repositories {
''' + maven + '''    }
''' + source[open_brace + 1:]
    else:
        open_brace = source.find("{", repos)
        if open_brace < 0:
            raise SystemExit("Malformed dependency repositories block")
        # Avoid a duplicate if a later run already inserted it.
        if "dl.cloudsmith.io/public/geckolib3/geckolib/maven/" not in source[start:]:
            source = source[:open_brace + 1] + maven + source[open_brace + 1:]

settings.write_text(source, encoding="utf-8")
print(f"Registered GeckoLib Cloudsmith repository in {settings.name}")
