"""
🤖 AI Agent (optional LLM news reasoner — Hermes/Llama/OpenAI)
=============================================================
একটা ভাষা-মডেল (LLM) দিয়ে সাম্প্রতিক খবর পড়ে gold-এ এর প্রভাব বিচার করে
এবং একটা bias দেয় (+1 bullish .. -1 bearish)। এটা একটা "AI agent" — সিদ্ধান্তে
সাহায্য করে ও ব্যাখ্যা দেয়।

⚠️ সততা: LLM নিজে থেকে ভালো trade দেয় না; আসল edge ML/RL + price থেকে।
   এটা শুধু news-context যোগ করে। তাই ডিফল্টে **বন্ধ** (ভারী ও ধীর)।

৩টা backend (যেটা পাওয়া যায়):
  1. "ollama"  -> লোকাল ফ্রি LLM (Hermes/Llama) — http://localhost:11434
                  (ল্যাপটপে ফ্রি চালাতে: ollama pull hermes3  → ollama serve)
  2. "openai"  -> OpenAI API (key লাগে, ফ্রি নয়)
  3. "keyword" -> LLM ছাড়াই keyword fallback (sentiment.py-র মতো, সবসময় চলে)

ডিফল্ট keyword — কোনো ইনস্টল/RAM ছাড়াই চলে।
"""
import json
import urllib.request
from settings import CONFIG
from utils.logger import get_logger

log = get_logger("ai-agent")

_PROMPT = (
    "You are a gold (XAUUSD) trading analyst. Given these news headlines, "
    "reply with ONLY a JSON object: {\"bias\": <number -1..1>, \"reason\": "
    "\"<short>\"}. bias>0 means bullish for gold, bias<0 bearish. "
    "Headlines:\n"
)


def _ollama(headlines):
    """লোকাল ফ্রি LLM (Hermes/Llama via Ollama)।"""
    body = {
        "model": CONFIG.ai_agent.ollama_model,
        "prompt": _PROMPT + "\n".join(f"- {h}" for h in headlines[:12]),
        "stream": False,
        "options": {"temperature": 0.2},
    }
    req = urllib.request.Request(
        CONFIG.ai_agent.ollama_url + "/api/generate",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=CONFIG.ai_agent.timeout) as r:
        resp = json.load(r).get("response", "")
    return _parse(resp)


def _openai(headlines):
    import os
    key = CONFIG.ai_agent.openai_key or os.environ.get("OPENAI_API_KEY", "")
    if not key:
        return None
    body = {
        "model": CONFIG.ai_agent.openai_model,
        "messages": [{"role": "user",
                      "content": _PROMPT + "\n".join(headlines[:12])}],
        "temperature": 0.2,
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=CONFIG.ai_agent.timeout) as r:
        resp = json.load(r)["choices"][0]["message"]["content"]
    return _parse(resp)


def _keyword(headlines):
    """LLM ছাড়াই — keyword fallback (সবসময় চলে)।"""
    from alpha.sentiment import _keyword_score
    if not headlines:
        return 0.0, "no news"
    score = sum(_keyword_score(h) for h in headlines) / len(headlines)
    reason = "bullish keywords" if score > 0 else ("bearish keywords"
             if score < 0 else "neutral")
    return float(score), reason


def _parse(text):
    """LLM আউটপুট থেকে bias/reason বের করে।"""
    try:
        start = text.index("{")
        end = text.rindex("}") + 1
        d = json.loads(text[start:end])
        bias = float(d.get("bias", 0))
        return max(-1, min(1, bias)), str(d.get("reason", ""))[:80]
    except Exception:
        return 0.0, "parse failed"


class AIAgent:
    """খবর থেকে gold bias (+1..-1) ও ব্যাখ্যা দেয়।"""

    def analyze(self, headlines: list) -> tuple:
        """ফেরত: (bias -1..1, reason)। backend chain: ollama -> openai -> keyword।"""
        if not CONFIG.ai_agent.enabled:
            return 0.0, "ai-agent off"
        mode = CONFIG.ai_agent.backend
        try:
            if mode in ("auto", "ollama"):
                try:
                    return _ollama(headlines)
                except Exception as e:
                    if mode == "ollama":
                        log.warning(f"ollama ব্যর্থ: {e}")
            if mode in ("auto", "openai"):
                r = _openai(headlines)
                if r is not None:
                    return r
        except Exception as e:
            log.warning(f"AI agent ব্যর্থ: {e}")
        return _keyword(headlines)


def explain_trade(symbol, analysis: dict) -> str:
    """trade-এর একটা মানুষ-বোধগম্য ব্যাখ্যা (LLM ছাড়াও কাজ করে)।"""
    parts = []
    b = analysis.get("alpha_breakdown", {})
    if b:
        top = max(b.items(), key=lambda kv: abs(kv[1]))
        parts.append(f"মূল চালিকা: {top[0]} ({top[1]:+.2f})")
    parts.append(f"{analysis.get('direction','')} "
                 f"{analysis.get('probability',0)}% সম্ভাবনা")
    parts.append(f"target ±${analysis.get('target_usd',0)} "
                 f"~{analysis.get('horizon_hours',0)}h")
    return f"{symbol}: " + " | ".join(parts)
