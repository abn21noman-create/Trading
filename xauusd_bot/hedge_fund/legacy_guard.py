"""
🚧 Legacy guard — পুরোনো ML/RL engine সরাসরি চালানো বন্ধ
=========================================================
পুরোনো engine.py / live_trade.py / multi_trade.py walk-forward-এ লস করেছে
(XAU −2.05%, PF 0.96; default settings-এ −4.67%) এবং একই magic number দিয়ে
একাধিক entry point একসাথে চললে দ্বিগুণ trade হতো। এখন একমাত্র entry point:

    python bot.py

গবেষণার জন্য পুরোনো engine দেখতে চাইলে:  LEGACY_ENGINE=1 python engine.py
(তখনও জোর করে DRY_RUN — কোনো আসল order যাবে না)।
"""
import os
import sys


def check(name: str):
    if os.environ.get("LEGACY_ENGINE") != "1":
        print("=" * 62)
        print(f"  🚧 {name} এখন বন্ধ (legacy)। চালান:  python bot.py")
        print("  কারণ: docs/RESEARCH_AND_FIX_বাংলা.md")
        print("  শুধু গবেষণার জন্য: LEGACY_ENGINE=1 (তখনও DRY_RUN বাধ্যতামূলক)")
        print("=" * 62)
        sys.exit(3)
    from settings import CONFIG
    CONFIG.exec.dry_run = True
    print(f"⚠️ {name}: LEGACY mode — জোর করে DRY_RUN (paper)।")
