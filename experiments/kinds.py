MODES = {
    "qa": ["A", "B", "C", "D"],
    "memory": ["M0", "M1", "M2", "M3"],
    "multi": ["single", "team"],
    "route": ["single", "routed"],
    "chartcheck": ["D"],
    "generalization": ["D"],
    "retrieval": ["bm25", "dense", "hybrid", "improved"],
    "ablation": ["V0", "V1", "V2", "V3"],
    "intent": ["DeepSeek"],
    "joint": ["single", "joint"],
}


def configuration(kind, suite=None, version=None, scorer=None):
    from .data import DS, read

    if (
        kind not in MODES
        or suite not in (None, kind)
        and (kind, suite)
        not in {("qa", "qa-independent"), ("ablation", "ablation-independent")}
    ):
        raise ValueError("Unknown suite")
    label = (
        "expanded-v2"
        if suite == "qa-independent"
        else "expanded"
        if kind in ("generalization", "chartcheck")
        else "base"
    )
    meta = read(DS / (label + ".json"))
    if version not in (None, meta["dataset"], meta["version"]):
        raise ValueError("Data version incompatible with frozen labels")
    if scorer not in (None, "3.1"):
        raise ValueError("Unknown scorer version")
    return meta
