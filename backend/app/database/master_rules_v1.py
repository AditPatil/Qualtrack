"""Deterministic baseline master vocabulary, shared with Alembic revision 0002.

Keep these rules stable for reproducible migration. Add future vocabulary
changes in a new version and migrate affected records explicitly.
"""
import re
import unicodedata


def clean_label(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).replace("\u200b", "").split()).strip()


def label_key(value):
    text = clean_label(value).rstrip(".").strip().casefold()
    return re.sub(r"\s*([/&,()\-])\s*", r"\1", text)


def aliases(groups):
    return {label_key(value): canonical for canonical, variants in groups.items()
            for value in (canonical, *variants)}


MODELS = ("Altroz", "Curvv", "Harrier", "Nexon", "Punch", "Safari", "Sierra", "Tiago", "Tigor")

ALIASES = {
    "vehicle_models": aliases({model: ("Tata " + model,) for model in MODELS}),
    "car_lines": aliases({
        **{model: () for model in MODELS},
        "Altroz Punch": ("Punch Altroz", "Altroz / Punch", "Punch / Altroz", "Altroz & Punch", "Altroz-Punch"),
        "Harrier Safari": ("Safari Harrier", "Harrier / Safari", "Safari / Harrier", "Harrier & Safari", "Harrier-Safari"),
        "Tiago Tigor": ("Tigor Tiago", "Tiago / Tigor", "Tigor / Tiago", "Tiago & Tigor", "Tiago-Tigor"),
        "Nexon Curvv": ("Curvv Nexon", "Nexon / Curvv", "Curvv / Nexon"),
    }),
    "plants": aliases({
        "FIAPL": (), "RJV": (), "TML": (),
        "SND1": ("SND 1", "SND-1"), "SND2": ("SND 2", "SND-2"),
        "TCF1": ("TCF 1", "TCF-1"), "TCF2": ("TCF 2", "TCF-2"),
    }),
    "aggregates": aliases({
        "Battery": (), "Cab": (), "Chassis": (), "Electrical": (), "Engine": (),
        "DCT": (), "HVAC": (), "TA": (), "Cabin": (), "Transmission": (), "Powertrain": (),
        "Software": ("SW", "S/W"),
        "Paint & Rust": ("Paint/Rust", "Paint / Rust", "Paint and Rust"),
        "Cab/Rust": ("Cab / Rust",), "Electrical/Battery": ("Electrical / Battery",),
    }),
    "administrative_reasons": aliases({
        "Early KMS Failure": (
            "Early KM Failure", "Early KM Failures", "Early KMS Failures", "Early KM Issue",
            "Early KM Issues", "Early KMS Issue", "Early KMS Issues", "Early KM-Issue", "Early KMS-Issue", "Early Kms Complaint",
            "Early Kms Complaints", "Early Km Complaint", "Early Km Complaints",
        ),
        "Repeat Complaint": ("Repeat Complaints", "Repeated complaint", "Repeated complaints",
                             "Repeat complain", "Repeat Issue", "Repeat Issues", "Repeated Issue", "Repeated Issues"),
        "Safety Issue": ("Safety issues", "Safety Concern", "Safety Concerns"),
        "Delay in Diagnosis": (), "Delay in RSA Support": (),
        "Delay in Repair": ("Delay in repairs",),
        "Delay in Part Availability": (),
        "Delay in Diagnosis/Service": ("Delay in diagnosis / Service",),
        "Multiple Issues": ("Multiple issue", "Multipleissues"),
        "Multiple Complaints": (),
        "Multiple Failures": ("Multiple failure",),
        "Reliability Failure": ("Relibility Failure",),
        "Reliability Issue": (),
        "High Cost of Repair": (),
        "Out of Warranty / High Cost of Repair": (
            "Out of warranty / High repair cost", "Out of warranty high cost of repair",
            "Out of warranty, high cost of repair", "High Cost of repair/ Out of warranty",
        ),
        "Post Warranty High Repair Cost": (
            "High cost of repair post warranty", "Post warranty, High cost of repair",
        ),
        "Out of Warranty / FOC Demand": ("Out of warranty, FOC demand", "Out of warranty/ FOC demand",
                                         "Out of warranty/FOC demand"),
        "High Cost of Repair, FOC Demand": ("High Cost of repair /Demanding on FOC basis",),
        "Poor Response from Dealer": ("Poor dealer response", "Poor dealership response"),
        "Poor Handling by Dealer": ("Poor dealership handling",),
        "Repeat Breakdown": (),
    }),
    "failure_modes": aliases({
        "AC less Cooling": ("AC less Colling",),
        "Antenna Dummy Cap Failure": ("Anttena Dummy cap failure",),
        "Drive Shaft Oil Seal Leakage": ("Drive shaft oil seal lakage",),
        "Fuel Connector Loose": ("Fuel Connecter loose",),
        "Engine Shut-off in Running": ("Engine shut off while running",),
        "Infotainment System Hang": ("Infotainment hang",),
        "Battery Failure": (), "Battery Discharged": (), "DCT Failure": (),
        "Engine Noise": (), "Engine Overheating": (), "Door Noise": (),
    }),
    "dealerships": aliases({
        "Auto Vikas": ("Autovikas",),
        "Automatrix": ("Auto matrix",),
        "Saibaba Autowheels": ("Sai Baba Autowheels",),
        "Malik Autoworld": ("Malik Auto world",),
        "Adishakti Cars": ("Adishakti Casrs",),
        "TAFE Access": (), "FPL EAuto": (), "ABC Autolink": (),
        "Autovikas Sales": (),
    }),
    "dealer_cities": aliases({
        "Bengaluru": ("Bangalore", "Banglore"),
        "Gurugram": ("Gurgaon",),
        "Ahmedabad": ("Ahemdabad",),
        "Ahmednagar": ("Ahmadnagar",),
        "Bhubaneswar": ("Bhubaneshwar",),
        "Chandigarh": ("Chandigargh",),
        "Dehradun": ("Dheradun",),
        "Gorakhpur": ("Gorakpur",),
        "Kochi": ("Cochin",),
    }),
}


def canonical_label(table, value):
    value = clean_label(value).rstrip(".").strip()
    return ALIASES.get(table, {}).get(label_key(value), value)


def dealership_labels(name, city):
    return canonical_label("dealerships", name), canonical_label("dealer_cities", city)


def reason_priority(value):
    key = " ".join(re.findall(r"[a-z0-9]+", label_key(value)))
    if re.search(r"\bsafety\b", key):
        return "safety"
    if re.search(r"\bearly\b", key) and re.search(r"\b(km|kms|failure|failures)\b", key):
        return "early_failure"
    if re.search(r"\b(repeat|repeated|repetitive)\b", key):
        return "repetitive"
    return None
