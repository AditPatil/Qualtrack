"""Copy QualTrack's installed Windows dependencies without downloading packages.
Run with the project's venv Python. Use --dry-run to list the selected packages.
"""
import argparse
import importlib.metadata as metadata
import json
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
VOICE_PACKAGES = {"@picovoice/porcupine-react", "@ricky0123/vad-web"}


def python_dependencies(include_tests):
    roots = [Requirement(line) for line in (ROOT / "requirements.txt").read_text().splitlines()
             if line.strip() and not line.startswith("#")]
    # CSV parsing and the local embedding tokenizer need these optional dependencies.
    roots += [Requirement("unstructured[csv]"), Requirement("sentencepiece"), Requirement("setuptools")]
    if (ROOT / "models/easyocr/craft_mlt_25k.pth").is_file() and (ROOT / "models/easyocr/english_g2.pth").is_file():
        roots.append(Requirement("easyocr"))
    if include_tests:
        roots += [Requirement(line) for line in (ROOT / "requirements-test.txt").read_text().splitlines()
                  if line.strip() and not line.startswith("#")]
    selected = {}
    visited = set()
    while roots:
        requirement = roots.pop()
        name = canonicalize_name(requirement.name)
        extras = frozenset(requirement.extras)
        if (name, extras) in visited:
            continue
        visited.add((name, extras))
        dist = metadata.distribution(name)
        selected[name] = dist
        if requirement.specifier and not requirement.specifier.contains(dist.version, prereleases=True):
            print(f"Installed version differs from {requirement}: {dist.version}")
        for raw in dist.requires or []:
            dependency = Requirement(raw)
            if dependency.marker is None or any(dependency.marker.evaluate({"extra": extra}) for extra in extras | {""}):
                roots.append(dependency)
    return selected


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def node_dependencies(include_tests):
    manifest = read_json(FRONTEND / "package.json")
    roots = {name: version for name, version in manifest["dependencies"].items() if name not in VOICE_PACKAGES}
    dev = {name: version for name, version in manifest["devDependencies"].items() if include_tests or name != "playwright"}
    manifest["dependencies"], manifest["devDependencies"] = roots, dev
    selected = {}
    pending = [(FRONTEND, name, False) for name in roots | dev]
    while pending:
        parent, name, optional = pending.pop()
        directory = parent
        while not (directory / "node_modules" / name / "package.json").is_file() and directory != FRONTEND:
            directory = directory.parent
        package = directory / "node_modules" / name
        if not (package / "package.json").is_file():
            if optional:
                continue
            raise FileNotFoundError(f"Missing frontend dependency {name} required by {parent}")
        if package in selected:
            continue
        info = read_json(package / "package.json")
        selected[package] = info
        optional_deps = info.get("optionalDependencies", {})
        for dependency in info.get("dependencies", {}) | optional_deps:
            pending.append((package, dependency, dependency in optional_deps))
        for dependency in info.get("peerDependencies", {}):
            optional_peer = info.get("peerDependenciesMeta", {}).get(dependency, {}).get("optional", False)
            pending.append((package, dependency, optional_peer))
    return manifest, selected


def copy_python(destination, distributions):
    source_site = Path(sysconfig.get_path("purelib")).resolve()
    subprocess.run([sys.executable, "-m", "venv", str(destination)], check=True)
    target_site = destination / "Lib/site-packages"
    copied = set()
    for name, dist in sorted(distributions.items()):
        print(f"Copy Python: {name} {dist.version}")
        if dist.files is None:
            raise RuntimeError(f"No installed file inventory for {name}")
        for entry in dist.files:
            source = Path(dist.locate_file(entry)).resolve()
            if not source.is_relative_to(source_site) or source.suffix == ".pyc":
                continue
            relative = source.relative_to(source_site)
            if relative in copied:
                continue
            if not source.is_file():
                raise FileNotFoundError(f"Missing installed file: {source}")
            target = target_site / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied.add(relative)
    # Generate executable wrappers for the new venv using its own Python path.
    from pip._vendor.distlib.scripts import ScriptMaker
    maker = ScriptMaker(None, str(destination / "Scripts"))
    maker.executable = str(destination / "Scripts/python.exe")
    maker.variants = {""}
    maker.clobber = True
    for dist in distributions.values():
        for entry in dist.entry_points:
            if entry.group == "console_scripts":
                maker.make(f"{entry.name} = {entry.value}")


def copy_node(destination, manifest, packages):
    for source, info in sorted(packages.items()):
        relative = source.relative_to(FRONTEND)
        print(f"Copy Node: {relative} {info['version']}")
        shutil.copytree(source, destination / relative, dirs_exist_ok=True, ignore=shutil.ignore_patterns("node_modules"))
    bins = destination / "node_modules/.bin"
    bins.mkdir(parents=True, exist_ok=True)
    for source, info in packages.items():
        if source.parent != FRONTEND / "node_modules" and source.parent.parent != FRONTEND / "node_modules":
            continue
        names = info.get("bin", {})
        if isinstance(names, str):
            names = {info["name"].split("/")[-1]: names}
        for name in names:
            for suffix in ("", ".cmd", ".ps1"):
                shim = FRONTEND / "node_modules/.bin" / (name + suffix)
                if shim.is_file():
                    shutil.copy2(shim, bins / shim.name)
    # Preserve existing project manifests if copying into an existing checkout.
    if not (destination / "package.json").exists():
        (destination / "package.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--include-tests", action="store_true", help="Include coverage and Playwright libraries")
    parser.add_argument("--include-models", action="store_true", help="Copy local BGE-M3 and PaddleOCR weights and llama.cpp runtime/preset")
    args = parser.parse_args()
    destination = args.destination.resolve()
    if sys.prefix == sys.base_prefix or Path(sys.prefix).resolve() != (ROOT / "venv").resolve():
        parser.error("Run with .\\venv\\Scripts\\python.exe")
    if destination == ROOT or ROOT.is_relative_to(destination) or any(destination.is_relative_to(path) for path in (ROOT / "venv", FRONTEND, ROOT / "models", ROOT / "runtime")):
        parser.error("Choose a separate destination, not the source or its parent")
    distributions = python_dependencies(args.include_tests)
    manifest, packages = node_dependencies(args.include_tests)
    print(f"Python packages ({len(distributions)}): " + ", ".join(sorted(distributions)))
    print(f"Node packages ({len(packages)}): " + ", ".join(str(p.relative_to(FRONTEND)) for p in sorted(packages)))
    if any("whisper" in name for name in distributions):
        raise RuntimeError("Whisper is now in the required dependency tree; review before copying.")
    if args.dry_run:
        return
    targets = [destination / "venv", destination / "frontend/node_modules"]
    assets = [ROOT / "models" / name for name in ("bge-m3", "paddleocr", "Llama", "easyocr")] + [ROOT / "runtime/llama-server"]
    assets = [path for path in assets if path.is_dir()] if args.include_models else []
    targets += [destination / path.relative_to(ROOT) for path in assets]
    for target in targets:
        if target.exists():
            parser.error(f"Destination already exists: {target}. Choose a new library directory.")
    copy_python(destination / "venv", distributions)
    copy_node(destination / "frontend", manifest, packages)
    for source in assets:
        target = destination / source.relative_to(ROOT)
        print(f"Copy assets: {source}")
        shutil.copytree(source, target)
    preset = destination / "models/Llama/vision.ini"
    if args.include_models and preset.is_file():
        preset.write_text(preset.read_text(encoding="utf-8").replace(str(ROOT), str(destination)), encoding="utf-8")
    inventory = {"python": {name: dist.version for name, dist in sorted(distributions.items())},
                 "node": {str(path.relative_to(FRONTEND)): info["version"] for path, info in sorted(packages.items())}}
    (destination / "qualtrack-dependencies.json").write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf-8")
    print(f"Copied dependencies to {destination}")


if __name__ == "__main__":
    main()

