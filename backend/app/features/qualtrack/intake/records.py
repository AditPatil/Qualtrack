"""Map a parsed snapshot to authoritative entities inside the import transaction."""
import re
from datetime import datetime

from sqlalchemy import select

from app.database.models import Aggregate, CarLine, FailureMode, Plant, Reason, ShopModel, Vehicle, VehicleModel
from app.database.master_data import register, resolve_master, resolve_dealership, shop_id
from app.features.qualtrack.tasks import now
from app.features.qualtrack.models import Classification, Complaint, Investigation
from app.features.qualtrack.intake.parser import ANALYSIS_HEADERS, car_line_shop, first_value, normalized, parse_date
from app.features.qualtrack.intake.classifications import parse_classifications

ACTION_LABEL = re.compile(r"(?im)^\s*(dealer observations?|action taken(?: on (?:veh(?:icle)?|car))?)\s*:\s*")


def split_observations(raw):
    vehicle_action = raw.get("action taken on veh") or raw.get("action taken on vehicle") or raw.get("action taken", "")
    observations = raw.get("dealer observations") or raw.get("dealer observation", "")
    headings = list(ACTION_LABEL.finditer(vehicle_action))
    if [match.group(1).casefold().startswith("dealer") for match in headings] == [True, False] \
            and not vehicle_action[:headings[0].start()].strip():
        observations = observations or vehicle_action[headings[0].end():headings[1].start()].strip()
        vehicle_action = vehicle_action[headings[1].end():].strip()
    return observations, vehicle_action


def production_period(raw):
    batch = first_value(raw, "prod batch", "production batch", "prodbatch", "productionbatch")
    year = first_value(raw, "prod year", "production year", "prodyear", "productionyear")
    for fmt in ("%Y-%m-%d", "%Y-%m", "%b-%y", "%b-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            parsed = datetime.strptime(batch, fmt)
        except ValueError:
            continue
        return parsed.year, parsed.month
    value = batch if re.fullmatch(r"[1-9]\d{3}", batch) else year[:4]
    return (int(value), None) if re.fullmatch(r"[1-9]\d{3}", value) else (None, None)


def identify_vehicle(db, complaint, values, raw):
    vin = values["vin"]
    model = resolve_master(db, VehicleModel, values["model"])
    if model:
        default_shop = shop_id(db, car_line_shop(model.name))
        if default_shop:
            register(db, ShopModel, model_id=model.id, shop_id=default_shop)
    vehicle = db.scalar(select(Vehicle).where(Vehicle.vin == vin)) if vin else None
    previous = complaint.vehicle
    if vehicle is None:
        if previous and (not vin or not previous.vin):
            vehicle = previous
            if vin:
                vehicle.vin = vin
        else:
            vehicle = Vehicle(vin=vin)
    if model and (not vehicle.model or not vehicle.vin):
        vehicle.model = model
    complaint.exception_model = model if model and vehicle.model and vehicle.model.id != model.id else None
    if not complaint.exception_model:
        if plant := raw.get("plant"):
            vehicle.plant = vehicle.plant or resolve_master(db, Plant, plant)
        year, month = production_period(raw)
        if year and (not vehicle.production_year or vehicle.production_year == year):
            vehicle.production_year = year
            vehicle.production_month = vehicle.production_month or month
        vehicle.sale_date = vehicle.sale_date or parse_date(first_value(raw, "dos", "date of sale"))
    complaint.vehicle = vehicle


def apply_snapshot(db, complaint, values):
    with db.no_autoflush:
        return _apply_snapshot(db, complaint, values)


def _apply_snapshot(db, complaint, values):
    raw = {normalized(k): v for k, v in values["fields"].items()}
    identify_vehicle(db, complaint, values, raw)
    for key in ("complaint", "escalated_on", "mileage_km", "vehicle_age_days", "external_id"):
        setattr(complaint, key, values[key])
    complaint.aggregate_record = resolve_master(db, Aggregate, values["aggregate"])
    complaint.administrative_reason = resolve_master(db, Reason, values["reason"])
    complaint.line = resolve_master(db, CarLine, values["car_line"],
                                    default_shop_id=shop_id(db, car_line_shop(values["car_line"])))
    dealer = raw.get("dealership", "")
    city = first_value(raw, "dealership location", "dealership city")
    if dealer or city:
        complaint.dealership = resolve_dealership(db, dealer, city)

    update_classification(db, complaint, raw)
    update_observations(complaint, raw)
    if complaint.task:
        complaint.task.version += 1
        complaint.task.updated_at = now()
    db.add(complaint)
    db.flush()
    db.expire(complaint, ["excel_priority"])
    return complaint


def accept_source(db, complaint, source):
    if source.outcome in {"updated", "resolved"} and complaint.source:
        complaint.source.current_revision = None
        db.flush()
    source.complaint_id = complaint.id
    source.current_revision = True
    db.add(source)
    db.flush()
    db.expire(complaint, ["source"])


def update_classification(db, complaint, raw):
    data = complaint.classification or Classification()
    names = ("failure_mode", "new_known", "asd", "raybg", "software", "mce", "warranty")
    for key, headers, value in zip(names, ANALYSIS_HEADERS, parse_classifications(raw), strict=True):
        if raw.keys().isdisjoint(headers):
            continue
        if key == "failure_mode":
            data.mode = resolve_master(db, FailureMode, value) if value and value != "unknown" else None
        else:
            setattr(data, key, None if value in ("", "unknown") else value)
    complaint.classification = data


def update_observations(complaint, raw):
    # Only the tracker layer is refreshed. A shop correction, including an
    # explicitly cleared value, takes precedence until another shop edit.
    actions = complaint.tracker or Investigation(origin="tracker")
    actions.dealer_observations, actions.vehicle_action = split_observations(raw)
    actions.plant_action = first_value(raw, "plant action", "plant actions")
    for key in ("background", "root_cause", "ica", "pca", "planned_action", "dealer_action", "remarks"):
        setattr(actions, key, raw.get(key.replace("_", " ")))
    actions.operation_feedback = raw.get("operation call feedback")
    for key, header in (("ica_date", "ica date"), ("pca_date", "pca date"),
                        ("plant_response", "plant rrt response date"), ("vehicle_reported", "vehicle reported date"),
                        ("delivered", "car delivery date"), ("closed", "rrt closure date")):
        setattr(actions, key, parse_date(raw.get(header, "")))
    complaint.tracker = actions
