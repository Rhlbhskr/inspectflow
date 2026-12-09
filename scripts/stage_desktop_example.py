"""Stage the shipped fictional invoice and label for the desktop workflow."""
import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--automation-root", type=Path, default=ROOT / "workspace-data" / "automation")
    args = parser.parse_args()
    target = args.automation_root / "inbox" / "demo-2100"
    target.mkdir(parents=True, exist_ok=True)
    manifest = ROOT / "automation" / "example-payloads" / "intake.json"
    value = json.loads(manifest.read_text(encoding="utf-8"))
    for document in value["documents"]:
        filename = document["filename"]
        shutil.copyfile(ROOT / "public" / "demo" / filename, target / filename)
    temporary = target / "inspection.json.part"
    shutil.copyfile(manifest, temporary)
    temporary.replace(target / "inspection.json")
    print(json.dumps({"manifest": str(target / "inspection.json")}))


if __name__ == "__main__":
    main()

