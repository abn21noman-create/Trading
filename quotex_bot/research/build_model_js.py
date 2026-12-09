"""extension/model.js বানায়: v3 মডেল (next_candle_model_v3.json) + গরম হওয়ার সময়ের দ্রুত v1 মডেল
(next_candle_model.json, ৬০ ক্যান্ডেলেই চলে)। train_final শেষে নিজেই ডাকে; আলাদাও চালানো যায়।"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def build():
    with open(os.path.join(HERE, "next_candle_model_v3.json")) as f:
        v3 = json.load(f)["model"]
    with open(os.path.join(HERE, "next_candle_model.json")) as f:
        v1 = json.load(f)
    fast = {k: v1[k] for k in ("features", "mu", "sd", "w", "b")}
    fast.update(kind="logit", v=1,
                # |p−0.5| কাট-অফ (v1 গবেষণা): 0.035 ≈ সেরা ২–৩%, 0.045 ≈ ১%, 0.06 ≈ ০.৩%
                levels=dict(c2=0.035, c1=0.045, c05=0.06))
    g = "(typeof window !== 'undefined' ? window : globalThis)"
    path = os.path.join(ROOT, "extension", "model.js")
    with open(path, "w") as f:
        f.write("// স্বয়ংক্রিয়ভাবে তৈরি: python research/build_model_js.py — হাতে বদলাবে না\n")
        f.write(f"{g}.QXModel = " + json.dumps(v3, separators=(",", ":")) + ";\n")
        f.write(f"{g}.QXModelFast = " + json.dumps(fast, separators=(",", ":")) + ";\n")
    return path


if __name__ == "__main__":
    print("লেখা হলো:", build())
