import re

from app.features.qualtrack.intake.parser import (
    ASD_HEADERS, FAILURE_MODE_HEADERS, MCE_HEADERS, NEW_KNOWN_HEADERS, RAYBG_HEADERS,
    SOFTWARE_HEADERS, WARRANTY_FLAG_HEADERS, WARRANTY_STATUS_HEADERS, normalized,
)

UNKNOWN = "unknown"


def lookup(fields, *names):
    for name in names:
        value = str(fields.get(name) or "").strip()
        if value and not value.startswith("#") and value.casefold() not in {
            "-", "na", "n/a", "none", "unknown", "not available", "not recorded", "not applicable", "tbd", "0",
        }:
            return value
    return ""


def classification(value, aliases):
    return aliases.get(normalized(value), UNKNOWN)


def asd_category(value):
    parts = normalized(value).split()
    letters = {"a": "a", "assembly": "a", "s": "s", "supplier": "s", "d": "d", "design": "d"}
    if not parts or any(part not in letters for part in parts):
        return UNKNOWN
    codes = "/".join(code for code in "asd" if code in {letters[part] for part in parts})
    return {"a": "assembly", "s": "supplier", "d": "design"}.get(codes, codes)


def mce_category(value):
    key = normalized(value).replace(" ", "")
    if re.fullmatch(r"premce\d*", key):
        return "pre-mce"
    if re.fullmatch(r"mce\d*", key):
        return "mce"
    return UNKNOWN


def parse_classifications(fields):
    label = lookup(fields, *FAILURE_MODE_HEADERS)
    warranty_flag = lookup(fields, *WARRANTY_FLAG_HEADERS)
    warranty_status = lookup(fields, *WARRANTY_STATUS_HEADERS)
    warranty = classification(warranty_flag or warranty_status,
                              {"out of warranty": "out", "out": "out", "ow": "out",
                               "within warranty": "within", "in warranty": "within", "within": "within", "iw": "within"})
    if warranty == UNKNOWN and warranty_flag:
        warranty = classification(warranty_flag, {"yes": "out", "y": "out", "no": "within", "n": "within"})
    return (
        label,
        classification(lookup(fields, *NEW_KNOWN_HEADERS),
                       {"new": "new", "unique": "new", "known": "known", "existing": "known"}),
        asd_category(lookup(fields, *ASD_HEADERS)),
        classification(lookup(fields, *RAYBG_HEADERS),
                       {"r": "r", "red": "r", "root cause under analysis": "r", "a": "a", "amber": "a",
                        "improvement action identified": "a", "y": "y", "yellow": "y", "ica implemented": "y",
                        "b": "b", "blue": "b", "pca implemented": "b", "g": "g", "green": "g", "action effective": "g"}),
        classification(lookup(fields, *SOFTWARE_HEADERS),
                       {"software": "software", "sw": "software", "non software": "non-software", "nonsoftware": "non-software",
                        "non sw": "non-software", "hardware": "non-software"}),
        mce_category(lookup(fields, *MCE_HEADERS)),
        warranty,
    )
