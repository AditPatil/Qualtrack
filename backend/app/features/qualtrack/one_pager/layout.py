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


def initial_values(complaint):
    vehicle = complaint.vehicle
    dealer = complaint.dealership
    values = dict.fromkeys(FIELD_LIMITS, "")
    values.update(
        model=complaint.model or complaint.car_line or "", vin=complaint.vin or "",
        production_batch=" ".join(str(v) for v in (vehicle.production_month, vehicle.production_year) if v),
        plant=vehicle.plant.name if vehicle.plant else "", sale_date=vehicle.sale_date.isoformat() if vehicle.sale_date else "",
        mileage=f"{complaint.mileage_km:.15g}" if complaint.mileage_km is not None else "",
        dealer=dealer.name if dealer else "", dealer_city=dealer.city if dealer else "",
        escalation_date=complaint.escalation_date, voc=complaint.complaint, reason=complaint.reason or "",
    )
    values.update({key: complaint.finding(key) or "" for key in SHOP_WORK_FIELDS})
    for key, value in values.items():
        if value.upper() in {"#N/A", "#VALUE!", "#REF!", "#ERROR!", "#DIV/0!", "#NUM!", "#NAME?", "#NULL!"}:
            values[key] = ""
    return values
