r"""Copy only the QualTrack Python environment to a fresh or compatible venv.
Run: D:\INprog\Qualtrack\venv\Scripts\python.exe copy_qualtrack_venv.py
"""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

from copy_qualtrack_libraries import ROOT, copy_python, python_dependencies
from packaging.utils import canonicalize_name

DEFAULT_DESTINATION = Path(r"D:\tanmoy_p\Qualtrack\qualtrackenv")
SOURCE = ROOT / "venv"


def environment_info(python):
    code = """
import importlib.metadata as metadata
import json, platform, sys
print(json.dumps({
    'prefix': sys.prefix,
    'base_prefix': sys.base_prefix,
    'version': list(sys.version_info[:3]),
    'machine': platform.machine(),
    'packages': {d.metadata['Name']: d.version for d in metadata.distributions()},
}))
"""
    return json.loads(subprocess.check_output([str(python), "-B", "-c", code], text=True))


def validate_destination(destination, selected):
    if destination == SOURCE or SOURCE.is_relative_to(destination) or destination.is_relative_to(SOURCE):
        raise ValueError("The destination must be separate from the source virtual environment.")
    if not destination.exists():
        return
    python = destination / "Scripts/python.exe"
    if not (destination / "pyvenv.cfg").is_file() or not python.is_file():
        if any(destination.iterdir()):
            raise ValueError(f"Existing destination is not an empty directory or a virtual environment: {destination}")
        return
    info = environment_info(python)
    if (Path(info["prefix"]).resolve() != destination or info["prefix"] == info["base_prefix"]
            or info["version"][:2] != list(sys.version_info[:2]) or info["machine"] != platform.machine()):
        raise ValueError("Destination Python is not a compatible isolated virtual environment.")
    conflicts = []
    for name, version in info["packages"].items():
        key = canonicalize_name(name)
        if key == "pip":
            continue
        if key not in selected or selected[key].version != version:
            conflicts.append(f"{name}=={version}")
    if conflicts:
        raise ValueError("Destination contains unrelated or different package versions: " + ", ".join(conflicts))
    print(f"Compatible existing virtual environment: {destination}", flush=True)


def verify(destination, selected):
    python = destination / "Scripts/python.exe"
    info = environment_info(python)
    installed = {canonicalize_name(name): version for name, version in info["packages"].items()}
    missing = [f"{name}=={dist.version}" for name, dist in selected.items() if installed.get(name) != dist.version]
    if missing:
        raise RuntimeError("Missing or mismatched packages: " + ", ".join(missing))
    if any("whisper" in name for name in installed):
        raise RuntimeError("Whisper is installed in the destination.")
    env = os.environ.copy()
    env.update({"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK": "True",
                "UNSTRUCTURED_DISABLE_NOTICE": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    code = """
import importlib
from io import BytesIO
for name in ('fastapi', 'uvicorn', 'sqlalchemy', 'alembic', 'requests', 'numpy', 'cv2',
             'openpyxl', 'pptx', 'docx', 'pymupdf', 'torch', 'sentence_transformers',
             'paddle', 'paddleocr', 'unstructured.partition.docx', 'unstructured.partition.pptx',
             'unstructured.partition.csv', 'unstructured.partition.text'):
    importlib.import_module(name)
    print('OK:', name, flush=True)
from unstructured.partition.csv import partition_csv
assert partition_csv(file=BytesIO(b'issue,count\\nOil leak,2\\n'))
print('OK: CSV extraction', flush=True)
"""
    subprocess.run([str(python), "-B", "-c", code], env=env, check=True)
    subprocess.run([str(python), "-m", "pip", "check"], env=env, check=True)
    subprocess.run([str(destination / "Scripts/uvicorn.exe"), "--version"], env=env, check=True)
    print(f"Verified {len(selected)} required packages and destination Python: {info['prefix']}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", nargs="?", type=Path, default=DEFAULT_DESTINATION)
    parser.add_argument("--dry-run", action="store_true", help="Check the target and dependency selection without copying")
    parser.add_argument("--verify-only", action="store_true", help="Verify an already populated destination")
    parser.add_argument("--include-tests", action="store_true", help="Include Python coverage test dependencies")
    args = parser.parse_args()
    if Path(sys.prefix).resolve() != SOURCE.resolve():
        parser.error(f"Run with {SOURCE / 'Scripts/python.exe'}")
    destination = args.destination.resolve()
    selected = python_dependencies(args.include_tests)
    if any("whisper" in name for name in selected):
        raise RuntimeError("Whisper is now a required dependency; review requirements before copying.")
    validate_destination(destination, selected)
    print(f"Source: {SOURCE}\nDestination: {destination}\nRequired Python packages: {len(selected)}", flush=True)
    if args.dry_run:
        print("Dry run passed. No files copied.")
        return
    if not args.verify_only:
        copy_python(destination, selected)
    verify(destination, selected)


if __name__ == "__main__":
    main()

