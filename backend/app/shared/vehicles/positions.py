import base64
from binascii import Error as Base64Error
from io import BytesIO
from pathlib import Path
import re
from typing import Annotated, Literal

from fastapi import HTTPException
from PIL import Image, ImageDraw, ImageOps
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.paths import INSPECTION_IMAGES_DIR, VEHICLE_MODELS_DIR

IMAGE_ROOT = INSPECTION_IMAGES_DIR
VEHICLE_MODELS = {
    "Tata_Tiago": {
        "v1": VEHICLE_MODELS_DIR / "Tata_Tiago" / "tata_tiago_360_moulded.glb",
        "v2": VEHICLE_MODELS_DIR / "Tata_Tiago" / "tata_tiago_with_interior_rhd.glb",
        "v3": VEHICLE_MODELS_DIR / "Tata_Tiago" / "tata_tiago_with_interior_rhd-v2.glb",
    },
    "Tata_Tigor": {"v1": VEHICLE_MODELS_DIR / "Tata_Tigor" / "tata_tigor_with_interior_rhd.glb"},
    "Tata_Curvv": {"v1": VEHICLE_MODELS_DIR / "Tata_Curvv" / "tata_curvv_with_interior_rhd.glb"},
    "Tata_Nexon": {"v1": VEHICLE_MODELS_DIR / "Tata_Nexon" / "tata_nexon_with_interior_rhd.glb"},
    "Tata_Sierra": {"v1": VEHICLE_MODELS_DIR / "Tata_Sierra" / "tata_sierra_360_moulded.glb"},
    "Tata_Altroz": {
        "v4": VEHICLE_MODELS_DIR / "Tata_Altroz" / "tata_altroz_360_moulded-v4.glb",
        "v5": VEHICLE_MODELS_DIR / "Tata_Altroz" / "tata_altroz_360_moulded-v5.glb",
    },
    "Tata_Harrier": {
        "v2": VEHICLE_MODELS_DIR / "Tara_Harrier" / "tata_harrier_360_moulded-v2.glb",
        "v3": VEHICLE_MODELS_DIR / "Tara_Harrier" / "tata_harrier_360_moulded-v3.glb",
    },
    "Tata_Safari": {
        "v1": VEHICLE_MODELS_DIR / "Tata_Safari" / "tata_safari_360_moulded.glb",
        "v2": VEHICLE_MODELS_DIR / "Tata_Safari" / "tata_safari_360_moulded-v2.glb",
    },
    "Tata_Punch": {
        "v1": VEHICLE_MODELS_DIR / "Tata_Punch" / "tata_punch_360_moulded.glb",
        "v2": VEHICLE_MODELS_DIR / "Tata_Punch" / "tata_punch_360_moulded-v2.glb",
    },
}
KNOWN_MODELS = {"Tata_Harrier_EV", "Tata_Nexon", "Tata_Nexon_EV", "Tata_Punch_EV",
                "Tata_Tiago_EV", "Tata_Tigor_EV", "Tata_Curvv", "Tata_Curvv_EV", "Tata_Sierra"}
MAX_PREVIEW_BYTES = 700 * 1024
MAX_PREVIEW_LENGTH = 4 * ((MAX_PREVIEW_BYTES + 2) // 3)
Coordinate = Annotated[float, Field(ge=-1000, le=1000)]
Vector3 = tuple[Coordinate, Coordinate, Coordinate]
VehicleSide = Literal["left", "right", "front", "back"]
VehicleDoor = Literal["Door_FL", "Door_FR", "Door_RL", "Door_RR"]
DoorOpening = Annotated[float, Field(ge=0, le=1)]
SIDES = ("left", "right", "front", "back")
VEHICLE_FOLDER = re.compile(r"Tata_([a-zA-Z0-9]+(?:_[a-zA-Z0-9]+)*)")


class DefectPosition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    side: VehicleSide
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class CameraPose(BaseModel):
    position: Vector3
    target: Vector3


class SurfacePosition(BaseModel):
    kind: Literal["3d"]
    version: Annotated[str, StringConstraints(max_length=32)]
    point: Vector3
    normal: Vector3
    camera: CameraPose
    door: VehicleDoor | None = None
    door_positions: dict[VehicleDoor, DoorOpening] | None = None


InspectionPosition = DefectPosition | SurfacePosition


def vehicle_model_ids() -> list[str]:
    models = set(VEHICLE_MODELS) | KNOWN_MODELS
    if IMAGE_ROOT.is_dir():
        models.update(folder.name for folder in IMAGE_ROOT.iterdir() if folder.is_dir())
    return sorted(models)


def matching_vehicle_model(name: str) -> str | None:
    def key(value):
        return re.sub(r"[^a-z0-9]", "", value.casefold()).removeprefix("tata")

    wanted = key(name)
    return next((model for model in vehicle_model_ids() if wanted and key(model) == wanted), None)


def vehicle_model_path(model: str | None, version: str) -> Path | None:
    path = VEHICLE_MODELS.get(model, {}).get(version)
    return path if path is not None and path.is_file() else None


def latest_vehicle_model_version(model: str) -> str | None:
    return next((
        version
        for version in reversed(VEHICLE_MODELS.get(model, {}))
        if vehicle_model_path(model, version) is not None
    ), None)


def decode_surface_preview(encoded: str) -> bytes:
    if not encoded or len(encoded) > MAX_PREVIEW_LENGTH:
        raise ValueError("Invalid 3D preview length")
    try:
        data = base64.b64decode(encoded, validate=True)
        if len(data) > MAX_PREVIEW_BYTES:
            raise ValueError("3D preview is too large")
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            if max(image.size) > 1024 or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Invalid 3D preview dimensions")
            image.load()
    except (Base64Error, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid 3D preview image") from exc
    return data


def vehicle_views(model: str) -> dict[str, Path]:
    match = VEHICLE_FOLDER.fullmatch(model)
    if not match:
        return {}

    root = IMAGE_ROOT.resolve()
    folder = root / model
    name = match.group(1).lower()
    views = {}
    for side in SIDES:
        path = (folder / f"{name}_{side}.png").resolve()
        if path.parent != folder or not path.is_file():
            return {}
        views[side] = path
    return views


def render_marked_view(path: Path, position: DefectPosition) -> bytes:
    with Image.open(path, formats=["PNG"]) as original:
        image = ImageOps.exif_transpose(original).convert("RGBA")

    x = round(position.x * (image.width - 1))
    y = round(position.y * (image.height - 1))
    radius = max(6, round(min(image.size) * 0.045))
    stroke = max(2, radius // 5)
    draw = ImageDraw.Draw(image)
    draw.ellipse(
        (x - radius, y - radius, x + radius, y + radius),
        outline="white", width=stroke * 2,
    )
    inset = radius - stroke // 2
    draw.ellipse(
        (x - inset, y - inset, x + inset, y + inset),
        outline="#c02323", width=stroke,
    )
    draw.ellipse(
        (x - stroke, y - stroke, x + stroke, y + stroke),
        fill="#c02323", outline="white",
    )
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def position_values(
    vehicle_model: str | None,
    position: InspectionPosition | None,
    preview: str | None = None,
) -> dict:
    views = vehicle_views(vehicle_model) if vehicle_model else {}
    if position is not None and not vehicle_model:
        raise HTTPException(400, "Select a vehicle before marking a defect.")

    marked_image = None
    if isinstance(position, SurfacePosition):
        if vehicle_model_path(vehicle_model, position.version) is None:
            raise HTTPException(400, "The selected 3D model version is unavailable.")
        try:
            marked_image = decode_surface_preview(preview or "")
        except ValueError as exc:
            raise HTTPException(400, "A valid PNG preview is required for the 3D mark.") from exc
    elif position is not None:
        if position.side not in views:
            raise HTTPException(400, "The selected vehicle photo is unavailable.")
        try:
            marked_image = render_marked_view(views[position.side], position)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise HTTPException(400, "The selected vehicle image could not be marked.") from exc

    return {
        "vehicle_model": vehicle_model,
        "defect_position": position.model_dump(mode="json", exclude_none=True) if position is not None else None,
        "marked_image_data": marked_image,
    }
