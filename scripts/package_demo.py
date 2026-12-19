"""Build the portable, offline-only skill from repository sources."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

repo = Path(__file__).resolve().parents[1]
skill = repo / "skills" / "outbound-autopilot"
dest = repo / ".outbound-state" / "outbound-autopilot.zip"
dest.parent.mkdir(exist_ok=True)
with ZipFile(dest, "w", compression=ZIP_DEFLATED) as archive:
    for path in sorted(skill.rglob("*")):
        if path.is_file() and path.suffix in {".md", ".py", ".json", ".csv"}:
            archive.write(path, path.relative_to(skill.parent))
print(dest)
