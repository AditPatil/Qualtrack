import re

from app.features.qualtrack.intake.parser import normalized

SECTIONS = (
    ("Customer Details", (
        ("model", "Model / variant"), ("customer_name", "Customer name"), ("vin", "Chassis no. / VIN"),
        ("production_batch", "Production batch"), ("plant", "Production plant"), ("sale_date", "Date of sale"),
        ("mileage", "Odometer (km)"), ("dealer", "Dealership"), ("dealer_city", "Dealership city"),
        ("escalation_date", "Tracker escalation date"), ("complaint_date", "Customer complaint date"),
        ("plant_report_date", "Plant report date"), ("escalated_to", "Escalated to"),
    )),
    ("VOC", (
        ("voc", "Voice of Customer"), ("reason", "Administrative Reason"), ("background", "Background"),
    )),
    ("Actions Taken / Planned", (
        ("dealer_observations", "Dealer observations"), ("vehicle_action", "Action taken on vehicle"),
        ("plant_action", "Plant actions"), ("planned_action", "Planned actions"),
        ("root_cause", "Root cause"), ("ica", "Interim corrective action (ICA)"), ("pca", "Permanent corrective action (PCA)"),
    )),
    ("Plant History", (
        ("vin_generated", "VIN generation date"), ("dropping_date", "Dropping date"),
        ("rollout_date", "Roll-out date"), ("iok_date", "IOK date"),
    )),
    ("Remarks", (
        ("abp_bbp", "ABP / BBP"), ("failure_mode", "Failure mode"),
        ("fy26_complaints", "Complaints reported in FY26"), ("faf", "FAF / FAF"),
        ("vehicle_status", "Vehicle status"), ("remarks", "Other remarks"),
    )),
)
LONG_FIELDS = {
    "voc", "background", "dealer_observations", "vehicle_action", "plant_action", "planned_action", "remarks",
    "root_cause", "ica", "pca",
}
FIELD_LIMITS = {key: 12000 if key in LONG_FIELDS else 350 for _, fields in SECTIONS for key, _ in fields}
SHOP_WORK_FIELDS = ("background", "dealer_observations", "failure_mode", "root_cause", "vehicle_action", "plant_action",
                    "ica", "pca", "planned_action", "remarks")
PHOTO_LABELS = {"complaint": "Complaint Photos", "plant_action": "Plant Action Photos"}
PHOTOS_PER_CATEGORY = 4
ACTION_LABEL = re.compile(r"(?im)^\s*(dealer observations?|action taken(?: on (?:veh(?:icle)?|car))?)\s*:\s*")


def initial_values(complaint):
    raw = {normalized(key): value for key, value in complaint.fields.items()}
    vehicle_action = raw.get("action taken on veh") or raw.get("action taken on vehicle") or raw.get("action taken", "")
    observations = raw.get("dealer observations") or raw.get("dealer observation", "")
    headings = list(ACTION_LABEL.finditer(vehicle_action))
    if [match.group(1).casefold().startswith("dealer") for match in headings] == [True, False] \
            and not vehicle_action[:headings[0].start()].strip():
        observations = observations or vehicle_action[headings[0].end():headings[1].start()].strip()
        vehicle_action = vehicle_action[headings[1].end():].strip()
    values = dict.fromkeys(FIELD_LIMITS, "")
    values.update(
        model=complaint.model or complaint.car_line,
        vin=complaint.vin or raw.get("vin", ""),
        production_batch=" ".join(filter(None, [raw.get("prod batch"), raw.get("prod year")])),
        plant=raw.get("plant", ""), sale_date=raw.get("dos", ""), mileage=raw.get("kms", ""),
        dealer=raw.get("dealership", ""), dealer_city=raw.get("dealership location", ""),
        escalation_date=complaint.escalation_date, voc=complaint.complaint, reason=complaint.reason,
        dealer_observations=observations, vehicle_action=vehicle_action,
        plant_action=raw.get("plant action") or raw.get("plant actions", ""),
        failure_mode=raw.get("voc failure mode") or raw.get("failure mode") or raw.get("failure mode description") or raw.get("fm", ""),
        root_cause=raw.get("root cause", ""), ica=raw.get("ica", ""), pca=raw.get("pca", ""),
    )
    for key, value in values.items():
        if value.upper() in {"#N/A", "#VALUE!", "#REF!", "#ERROR!", "#DIV/0!", "#NUM!", "#NAME?", "#NULL!"}:
            values[key] = ""
    return values
