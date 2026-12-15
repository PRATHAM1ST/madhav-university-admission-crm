"""Generate, verify or watch the OpenAPI file from the app's Python source."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from university_communications.api_contract import openapi


def sync(check=False, inventory=False):
    contract = openapi()
    artifact = ROOT / "docs" / "api" / "openapi.json"
    content = json.dumps(contract, ensure_ascii=False, indent=2) + "\n"
    current = artifact.read_text(encoding="utf-8") if artifact.exists() else ""
    if current != content:
        if check:
            raise SystemExit("OpenAPI is out of date. Run python scripts/generate_openapi.py.")
        artifact.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=artifact.parent, mode="w", encoding="utf-8",
                                         newline="\n", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
        try:
            temporary.replace(artifact)
        finally:
            temporary.unlink(missing_ok=True)
    if inventory:
        for path, operations in contract["paths"].items():
            print(f"{', '.join(operations).upper():24} {path}")


def source_versions():
    paths = [Path(__file__), *(ROOT / "university_communications").rglob("*.py")]
    versions = {}
    for path in paths:
        try:
            info = path.stat()
        except FileNotFoundError:
            continue
        versions[path] = (info.st_mtime_ns, info.st_size)
    return versions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--watch", action="store_true")
    parser.add_argument("--inventory", action="store_true")
    args = parser.parse_args()
    sync(args.check, args.inventory)
    if args.watch:
        current = source_versions()
        try:
            while True:
                time.sleep(1)
                changed = source_versions()
                if changed != current:
                    current = changed
                    subprocess.run([sys.executable, str(Path(__file__).resolve())], check=False)
        except KeyboardInterrupt:
            pass
