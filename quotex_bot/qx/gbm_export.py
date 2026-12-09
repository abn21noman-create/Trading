"""LightGBM মডেল → ছোট JSON (extension-এর core.js `gbmRaw` এটা পড়ে) + pure-python evaluator (টেস্টের জন্য)।"""
import math


def compact(booster, features, num_iteration=None):
    dump = booster.dump_model(num_iteration=num_iteration)
    names = dump["feature_names"]
    fmap = [features.index(n) if n in features else int(n.split("_")[-1]) for n in names]
    trees = []
    for ti in dump["tree_info"]:
        f, t, lc, rc, v = [], [], [], [], []

        def walk(node):
            if "leaf_value" in node:
                v.append(float(node["leaf_value"]))
                return ~(len(v) - 1)
            assert node.get("decision_type", "<=") == "<=", node.get("decision_type")
            assert node.get("missing_type", "None") in ("None", "NaN"), node.get("missing_type")
            k = len(f)
            f.append(fmap[node["split_feature"]]); t.append(float(node["threshold"])); lc.append(0); rc.append(0)
            lc[k] = walk(node["left_child"])
            rc[k] = walk(node["right_child"])
            return k

        root = ti["tree_structure"]
        if "leaf_value" in root:            # এক-পাতার গাছ
            f, t, lc, rc, v = [0], [math.inf], [~0], [~0], [float(root["leaf_value"])]
        else:
            walk(root)
        trees.append(dict(f=f, t=t, l=lc, r=rc, v=v))
    return dict(kind="gbm", v=2, features=list(features), trees=trees)


def raw(model, row):
    """row: dict feature → value (বা list, features-এর ক্রমে)।"""
    get = (lambda j: row[model["features"][j]]) if isinstance(row, dict) else (lambda j: row[j])
    z = 0.0
    for tr in model["trees"]:
        n = 0
        while True:
            nx = tr["l"][n] if get(tr["f"][n]) <= tr["t"][n] else tr["r"][n]
            if nx < 0:
                z += tr["v"][~nx]
                break
            n = nx
    return z


def prob(model, row):
    return 1.0 / (1.0 + math.exp(-raw(model, row)))
