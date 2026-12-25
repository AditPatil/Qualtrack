"""Discover local vision checkpoints and extend the managed llama-server preset."""

from configparser import ConfigParser
import os
from pathlib import Path


CHECKPOINTS = (
    ("extracto-qwen3vl-2b", "Qwen3-VL 2B (Q8_0)",
     "Qwen3VL-2B-Instruct-Q8_0.gguf", "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"),
    ("extracto-qwen3vl-4b", "Qwen3-VL 4B (Q4_K_M)",
     "Qwen3VL-4B-Instruct-Q4_K_M.gguf", "mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf"),
)


def default_vision_model():
    return os.getenv("QA_LLM_MODEL", "vlm2")


def inspect_preset(preset):
    config = ConfigParser(interpolation=None, strict=False)
    config.read(preset, encoding="utf-8-sig")

    options = {}
    template = None
    configured_weights = set()
    directories = [preset.parent]
    for section in config.sections():
        values = dict(config[section])
        if not values.get("model") or not values.get("mmproj"):
            continue
        model = Path(values["model"])
        if not model.is_absolute():
            model = preset.parent / model
        model = model.resolve()
        alias = values.get("alias", section)
        # The configured alias remains the default used by Defecto.
        aliases = [value.strip() for value in alias.split(",") if value.strip()] or [section]
        label = next((item[1] for item in CHECKPOINTS if item[2] == model.name), model.stem)
        for name in aliases:
            options[name] = label
        configured_weights.add(model)
        if model.parent not in directories:
            directories.append(model.parent)
        if template is None or default_vision_model() in aliases:
            template = values

    additions = {}
    if template is not None:
        for alias, label, weights, projector in CHECKPOINTS:
            if alias in options or config.has_section(alias):
                continue
            for directory in directories:
                model = (directory / weights).resolve()
                mmproj = (directory / projector).resolve()
                if model in configured_weights:
                    break
                if model.is_file() and mmproj.is_file():
                    values = dict(template)
                    values.update(model=str(model), mmproj=str(mmproj), alias=alias)
                    additions[alias] = values
                    options[alias] = label
                    configured_weights.add(model)
                    break
    return options, additions


def available_vision_models():
    default = default_vision_model()
    preset = os.getenv("MODEL_PRESET")
    if preset and Path(preset).is_file():
        options, additions = inspect_preset(Path(preset).resolve())
        if os.getenv("QA_DEFECTO_EXTERNAL_LLM") == "1":
            # Only the configured default is known to be served by an external runtime.
            options = {default: options.get(default, default)}
    else:
        options = {}
    options.setdefault(default, default)
    return [{"id": model, "label": label} for model, label in options.items()]


def managed_vision_preset(preset: Path, output_directory: Path) -> Path:
    _, additions = inspect_preset(preset)
    if not additions:
        return preset
    text = preset.read_text(encoding="utf-8-sig").rstrip()
    for alias, values in additions.items():
        text += "\n\n[" + alias + "]\n"
        text += "\n".join(f"{key} = {value}" for key, value in values.items())
    output = output_directory / "vision-models.ini"
    output.write_text(text + "\n", encoding="utf-8")
    return output
