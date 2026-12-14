"""
The INFORM Risk formula.

INFORM combines three dimensions, each scored 0-10, with a geometric mean:

    INFORM risk = (hazard & exposure x vulnerability x lack of coping capacity) ^ (1/3)

A geometric mean means a country needs to score badly on all three to get a
high risk: a big hazard in a country that copes well still gives a moderate
result. RiskMap recalculates it from the published dimensions and checks it
matches the published risk score, as a check that the data was read correctly.
"""

# INFORM publishes each figure to one decimal place, so a recalculation from
# the rounded dimensions can differ from the published score by up to 0.1.
TOLERANCE = 0.1


def inform_risk(hazard, vulnerability, coping):
    """The INFORM risk score (0-10, one decimal) from its three dimensions."""
    for name, value in (("hazard", hazard), ("vulnerability", vulnerability), ("coping", coping)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 10:
            raise ValueError(f"INFORM {name} must be a number from 0 to 10.")
    return round((hazard * vulnerability * coping) ** (1 / 3), 1)


def check_published_score(inform):
    """Recalculate a country's INFORM risk and compare it with the published one."""
    calculated = inform_risk(inform["hazard"], inform["vulnerability"], inform["coping"])
    return {
        "published": inform["risk"],
        "calculated": calculated,
        "matches": abs(calculated - inform["risk"]) <= TOLERANCE + 1e-9,
    }
