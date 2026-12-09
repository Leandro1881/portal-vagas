from . import ats, getonboard, remotive, weworkremotely

# nome -> (função fetch, rótulo exibido como "Fonte: ...")
REGISTRY = {
    "remotive": (remotive.fetch, "Remotive"),
    "getonboard": (getonboard.fetch, "Get on Board"),
    "greenhouse": (ats.fetch_greenhouse, "Greenhouse"),
    "lever": (ats.fetch_lever, "Lever"),
    "workable": (ats.fetch_workable, "Workable"),
    "weworkremotely": (weworkremotely.fetch, "We Work Remotely"),
}
LABELS = {k: v[1] for k, v in REGISTRY.items()}
