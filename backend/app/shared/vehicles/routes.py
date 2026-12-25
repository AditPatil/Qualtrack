from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.shared.vehicles.positions import (
    VehicleSide, latest_vehicle_model_version, vehicle_model_ids,
    vehicle_model_path, vehicle_views,
)

router = APIRouter(prefix="/api/inspections")


@router.get("/vehicles")
def list_vehicles():
    vehicles = []
    for model in vehicle_model_ids():
        views = vehicle_views(model)
        version = latest_vehicle_model_version(model)
        vehicles.append({
            "id": model,
            "name": model.replace("_", " "),
            "views": {side: f"/api/inspections/vehicles/{model}/{side}" for side in views},
            "model_3d": {"version": version, "url": model_url(model, version)} if version else None,
        })
    return vehicles


def model_url(vehicle_model: str, version: str) -> str:
    return f"/api/inspections/vehicles/{vehicle_model}/models/{version}"


@router.get("/vehicles/{vehicle_model}/models/{version}")
def get_vehicle_model(vehicle_model: str, version: str):
    path = vehicle_model_path(vehicle_model, version)
    if path is None:
        raise HTTPException(404, "Vehicle model was not found.")
    return FileResponse(path, media_type="model/gltf-binary")


@router.get("/vehicles/{vehicle_model}/{side}")
def get_vehicle_view(vehicle_model: str, side: VehicleSide):
    path = vehicle_views(vehicle_model).get(side)
    if path is None:
        raise HTTPException(404, "Vehicle view was not found.")
    return FileResponse(path, media_type="image/png")

