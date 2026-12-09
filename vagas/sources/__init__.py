from . import ats, getonboard, himalayas, jobicy, remotive, weworkremotely

# nome -> (função fetch, rótulo exibido como "Fonte: ...")
REGISTRY = {
    "remotive": (remotive.fetch, "Remotive"),
    "getonboard": (getonboard.fetch, "Get on Board"),
    "greenhouse": (ats.fetch_greenhouse, "Greenhouse"),
    "lever": (ats.fetch_lever, "Lever"),
    "workable": (ats.fetch_workable, "Workable"),
    "weworkremotely": (weworkremotely.fetch, "We Work Remotely"),
    "ashby": (ats.fetch_ashby, "Ashby"),
    "himalayas": (himalayas.fetch, himalayas.LABEL),
    "jobicy": (jobicy.fetch, jobicy.LABEL),
}
LABELS = {k: v[1] for k, v in REGISTRY.items()}
