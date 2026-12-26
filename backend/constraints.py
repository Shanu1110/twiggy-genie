"""Chat restrictions layered over the profile checks in commerce."""
from types import SimpleNamespace

from .commerce import suitable


def merge_limits(memory, p):
    """Keep the strictest explicit restrictions across cart edits."""
    limits = dict(memory.get("limits", {}))
    for name in ("budget", "eta"):
        value = getattr(p, name)
        if value is not None:
            limits[name] = min(value, limits.get(name, value))
    limits["exclude"] = sorted(set(limits.get("exclude", []) + p.exclude))
    if p.diet and (not limits.get("diet") or
                   ["jain", "veg", "eggetarian", "nonveg"].index(p.diet) <
                   ["jain", "veg", "eggetarian", "nonveg"].index(limits["diet"])):
        limits["diet"] = p.diet
    return limits


def eligible_ids(menu, limits):
    return {d["id"] for d in menu["items"]
            if d["eta_minutes"] <= limits.get("eta", 10**9)
            and suitable(SimpleNamespace(**d), limits.get("diet", "nonveg"), limits.get("exclude", []))}
