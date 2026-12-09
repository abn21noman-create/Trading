# ============================================================
#  settings.py  --  পুরো সিস্টেমের কেন্দ্রীয় কনফিগ
#  (হেজ ফান্ড স্টাইল: সব প্যারামিটার এক জায়গায়, version-controlled)
# ============================================================
from dataclasses import dataclass, field
from typing import List
import os

# ---- গোপন তথ্য (password/token) কোডে নয়, .env ফাইল বা environment variable থেকে আসে ----
try:  # python-dotenv থাকলে hedge_fund/.env ফাইল অটো লোড হবে
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int = 0) -> int:
    try:
        return int(_env(name, str(default)) or default)
    except ValueError:
        return default


@dataclass
class DataConfig:
    symbol: str = "XAUUSDm"          # প্রধান instrument (single-symbol mode)
    # ---- watchlist: সব instrument (forex+crypto+metals+indices) ----
    # dashboard-এ এগুলোর analysis দেখাবে; যেগুলো ☑️ select করবেন সেগুলোই trade হবে
    symbols: tuple = (
        "XAUUSDm",    # Gold
        "XAGUSDm",    # Silver
        "EURUSDm", "GBPUSDm", "USDJPYm", "AUDUSDm",   # major forex
        "BTCUSDm", "ETHUSDm",                          # crypto
        "US30m", "USTECm",                             # indices (Dow, Nasdaq)
    )
    yf_map: tuple = (                # প্রতিটা symbol-এর yfinance ticker (আসল data)
        ("XAUUSDm", "GC=F"),
        ("XAGUSDm", "SI=F"),
        ("EURUSDm", "EURUSD=X"),
        ("GBPUSDm", "GBPUSD=X"),
        ("USDJPYm", "JPY=X"),
        ("AUDUSDm", "AUDUSD=X"),
        ("BTCUSDm", "BTC-USD"),
        ("ETHUSDm", "ETH-USD"),
        ("US30m", "^DJI"),
        ("USTECm", "^NDX"),
    )
    timeframe: str = "M15"           # M1,M5,M15,M30,H1,H4,D1
    history_bars: int = 50000        # live loop-এ কত bar টানবে (recent)
    history_years: int = 10          # backtest/training-এ কত বছরের MT5 data
                                     # (বেশি data = ML/RL আরও accurate শেখে)


@dataclass
class AlphaConfig:
    # ---- technical alpha ----
    ema_fast: int = 12
    ema_slow: int = 26
    macd_signal: int = 9
    rsi_period: int = 14
    bb_period: int = 20
    bb_std: float = 2.0
    atr_period: int = 14
    # ---- ML alpha ----
    use_ml: bool = True              # XGBoost/GBM directional model চালু
    ml_lookahead: int = 4            # কত bar পরের return predict করবে
    ml_min_train: int = 800          # ML train করতে নূন্যতম সারি
    ml_prob_threshold: float = 0.55  # এর উপরে confidence থাকলে trade
    # ---- deep learning alpha (LSTM/Transformer) ----
    use_deep: bool = False           # True করলে deep model চালু (ধীর)
    deep_kind: str = "lstm"          # "lstm" / "transformer"
    deep_seq_len: int = 24           # কত bar-এর ক্রম দেখবে
    deep_epochs: int = 12
    # ---- reinforcement learning alpha (Q-learning / DQN) ----
    use_rl: bool = True              # RL agent চালু (policy শেখে)
    rl_mode: str = "auto"            # "auto"/"qtable"/"dqn"
    rl_episodes: int = 8             # training episode সংখ্যা
    rl_state_features: int = 5       # state-এ কয়টা feature
    # ---- PPO alpha (advanced policy-gradient RL) ----
    use_ppo: bool = True             # PPO agent চালু (DQN-এর চেয়ে উন্নত)
    ppo_mode: str = "auto"           # "auto"/"torch"/"numpy"
    ppo_epochs: int = 6
    ppo_state_features: int = 6
    # ---- extra strategies (breakout / statarb / grid) ----
    use_extra_strategies: bool = True
    # ---- signal threshold: যত কম, তত বেশি trade (কিন্তু quality কমতে পারে) ----
    signal_threshold: float = 0.15   # (legacy) 0.0 মানে প্রায় প্রতি bar-এ trade — বাড়ানো হলো
    # ---- signal blend weights (Inside the Black Box style) ----
    w_trend: float = 0.22
    w_reversion: float = 0.13
    w_ml: float = 0.20
    w_deep: float = 0.10
    w_extra: float = 0.13
    w_rl: float = 0.10               # reinforcement learning (DQN) ওজন
    w_ppo: float = 0.12              # PPO (advanced RL) ওজন
    # ---- ensemble meta-model (stacking) ----
    use_ensemble: bool = True        # ৭ সোর্স meta-ML দিয়ে combine
    ensemble_weight: float = 0.4     # চূড়ান্ত score-এ meta vs blend মিশ্রণ (0..1)
    # ---- adaptive auto-weight (performance-ভিত্তিক dynamic ওজন) ----
    use_adaptive: bool = True        # সাম্প্রতিক ভালো-পারফর্মকারী সোর্সে বেশি ঝোঁক
    adaptive_weight: float = 0.3     # চূড়ান্ত score-এ adaptive-এর অংশ (0..1)
    adaptive_lookback: int = 200     # hit-rate মাপার window


@dataclass
class CorrConfig:
    """Intermarket correlation filter (gold vs DXY)।"""
    enabled: bool = False            # ঐচ্ছিক — DXY data ধীর ও সবসময় সাহায্য করে না।
                                     # চালু করতে চাইলে True; live-এ ভালো কাজ করে।
    min_abs_corr: float = 0.25       # এর কম |correlation| হলে filter নিরপেক্ষ
    block_threshold: float = 0.5     # এর চেয়ে শক্ত বিপরীত bias হলে trade বাদ


@dataclass
class MTFConfig:
    """Multi-Timeframe Confirmation।"""
    enabled: bool = True             # higher-TF trend filter (legacy engine) — আবার চালু
    htf_multiplier: int = 16         # বর্তমান TF × এই গুণ ≈ higher TF (M15×16≈H4)
    strict: bool = False             # True হলে শুধু trend-aligned trade (flat-ও বাদ)
    use_real_htf: bool = False       # True => আসল H4 data; ⚠️ ফ্রি data-তে M15 মাত্র
                                     # ৬০ দিন, তাই খুব restrictive হয়। MT5 (বহু বছর
                                     # M15) থাকলে True করুন — তখন সবচেয়ে নির্ভুল।
    htf_timeframe: str = "H4"        # confirm timeframe


@dataclass
class RegimeConfig:
    lookback: int = 50               # regime নির্ণয়ের window
    trend_threshold: float = 0.0     # rolling return > 0 => bull
    vol_high_pct: float = 0.75       # এর উপরে volatility = high-vol regime


@dataclass
class RiskConfig:
    risk_per_trade: float = 0.004    # প্রতি ট্রেডে ব্যালেন্সের 0.4% রিস্ক
                                     # (3টা trade একসাথে হলেও মোট ~1.2% — নিরাপদ)
    max_position_risk: float = 0.02  # একসাথে সর্বোচ্চ 2% রিস্ক
    target_annual_vol: float = 0.15  # volatility targeting (15%)
    max_drawdown_stop: float = 0.10  # 10% drawdown হলে সব বন্ধ
    daily_loss_limit: float = 0.03   # দিনে 3% লস হলে থামবে
    atr_sl_mult: float = 1.5         # SL = entry ± 1.5*ATR
    atr_tp_mult: float = 2.5         # TP = entry ± 2.5*ATR (R:R ≈ 1.67)
    max_open_trades: int = 3         # একসাথে সর্বোচ্চ trade (আগে 10 — অতিরিক্ত ঝুঁকি)
    # drawdown-based de-risking (arxiv FinAgent থেকে নেওয়া)
    derisk_levels: tuple = ((0.01, 0.8), (0.02, 0.7), (0.03, 0.5))
    # ---- Gold-specific protective rules ----
    two_loss_rule: bool = True       # পরপর ২ লস => সেদিন বন্ধ (revenge-trade রোধ)
    max_trades_per_day: int = 3      # দিনে সর্বোচ্চ ৩ trade (আগে সীমাহীন — journal-এ ২৮৭টা/৩৮ ঘণ্টা)


@dataclass
class FilterConfig:
    """Gold trade-এর জন্য সুরক্ষা ফিল্টার (গবেষণা-ভিত্তিক)।"""
    # ---- Session filter (সময় GMT/UTC-তে) ----
    use_session_filter: bool = True
    # London(8-16) + NY(13-21) overlap সবচেয়ে ভালো; Asian (0-7) এড়াই
    allowed_hours_utc: tuple = (7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20)

    # ---- Spread filter ----
    use_spread_filter: bool = True
    max_spread_price: float = 0.60     # (legacy, gold) $0.60-এর বেশি spread হলে trade নয়
                                     # (news-এ gold spread 50+ pips হয়)

    # ---- News blackout (FOMC/NFP/CPI ইত্যাদির আশেপাশে trade বন্ধ) ----
    use_news_filter: bool = True
    news_block_minutes: int = 20     # high-impact news-এর ±২০ মিনিট trade বন্ধ
    news_min_impact: str = "high"    # "high" / "medium" — কোন level আটকাবে


@dataclass
class CostConfig:
    # Gold-এর জন্য বাস্তবসম্মত খরচ (Exness raw spread account ধরে)
    # সব কিছু PRICE UNIT (ডলার) এককে — points নয়, যাতে কোনো ভুল না হয়।
    contract_size: float = 100.0     # 1.00 lot XAUUSD = 100 oz => $1 move = $100/lot
    spread_price: float = 0.25       # গড় spread (Exness Standard XAUUSD ≈ $0.24)
    slippage_price: float = 0.10     # প্রতি দিকে গড় slippage ($)
    commission_per_lot: float = 0.0  # Exness Standard-এ commission নেই (spread-এ খরচ)


@dataclass
class ExecConfig:
    lot_min: float = 0.01
    lot_max: float = 0.10
    lot_step: float = 0.01
    deviation: int = 20
    magic: int = 770077
    # ডিফল্ট DRY_RUN (paper)। demo-তে আসল order চাইলে .env-এ DRY_RUN=0 দিন।
    dry_run: bool = field(default_factory=lambda: _env("DRY_RUN", "1") != "0")
    check_every_seconds: int = 15
    # ---- লাভ রক্ষার উন্নত feature (live-এ broker side) ----
    use_breakeven: bool = True       # লাভ হলে SL-কে entry-তে আনে (আর লস হবে না)
    breakeven_at_atr: float = 1.0    # +1·ATR লাভ হলে break-even চালু
    use_trailing: bool = True        # লাভ বাড়লে SL পিছু পিছু ওঠে (profit lock)
    trailing_atr: float = 1.5        # দাম থেকে 1.5·ATR পিছনে SL টানে
    # ---- Partial Take-Profit (লাভের অংশ আগে তুলে নেওয়া) ----
    use_partial_tp: bool = True      # TP1-এ position-এর অংশ ক্লোজ, বাকিটা trail
    partial_tp_at_atr: float = 1.5   # +1.5·ATR লাভে প্রথম partial নেয়
    partial_close_pct: float = 0.5   # কত অংশ ক্লোজ (0.5 = অর্ধেক)
    journal_file: str = "trades_journal.csv"  # প্রতি trade এখানে লগ হয়
    auto_reoptimize_days: int = 7    # প্রতি N দিনে নিজে re-optimize (0 = বন্ধ)
                                     # বাজার বদলালে system নিজেই adapt করে


@dataclass
class BacktestConfig:
    train_frac: float = 0.6
    test_frac: float = 0.2           # বাকি 0.2 = final validation (ছোঁবে না)
    wf_train: int = 1000             # walk-forward train window (bars)
    wf_test: int = 250               # walk-forward test window (bars)
    wf_embargo: int = 10             # leakage ঠেকাতে gap
    initial_capital: float = 5000.0  # আপনার Demo account ব্যালেন্স ($5000)
    n_trials_tried: int = 72         # optimizer-এ মোট কয়টা config চেষ্টা হয়েছে (DSR-এর জন্য)
    mc_runs: int = 500               # Monte Carlo simulation সংখ্যা


@dataclass
class MT5Config:
    login: int = field(default_factory=lambda: _env_int("MT5_LOGIN"))          # .env: MT5_LOGIN
    password: str = field(default_factory=lambda: _env("MT5_PASSWORD"))      # .env: MT5_PASSWORD (কোডে কখনো নয়)
    server: str = field(default_factory=lambda: _env("MT5_SERVER", "Exness-MT5Trial6"))  # .env: MT5_SERVER
    path: str = r"C:\Program Files\MetaTrader 5\terminal64.exe"


@dataclass
class SentimentConfig:
    enabled: bool = False            # True করলে news sentiment filter চালু
    use_finbert: bool = True         # transformers থাকলে আসল FinBERT, নাহলে keyword
    block_below: float = -0.70       # গড় sentiment এর নিচে => সব trade বন্ধ
    block_above_for_short: float = 0.30  # খবর +ve হলে SELL বাদ (ও উল্টোটা)
    # live-এ headline কোথা থেকে আসবে তা আপনি দেবেন (RSS/API/manual)


@dataclass
class NotifyConfig:
    enabled: bool = True             # Telegram alert চালু
    token: str = field(default_factory=lambda: _env("TELEGRAM_BOT_TOKEN"))   # .env: TELEGRAM_BOT_TOKEN
    # বাধ্যতামূলক: আপনার নিজের chat_id। ফাঁকা থাকলে Telegram বন্ধ থাকে
    # (আগে auto-detect হতো — যে কেউ প্রথমে message দিলে সে-ই bot নিয়ন্ত্রণ পেত!)
    chat_id: str = field(default_factory=lambda: _env("TELEGRAM_CHAT_ID"))
    notify_signals: bool = True      # signal হলেও জানাবে
    notify_trades: bool = True       # trade খুললে জানাবে
    notify_risk: bool = True         # risk-stop হলে জানাবে
    # ⚠️ নিরাপত্তা: token কখনো কোডে/GitHub-এ রাখবেন না — শুধু .env ফাইলে।


@dataclass
class AIAgentConfig:
    """Optional LLM news-reasoner (Hermes/Llama/OpenAI)। ডিফল্ট বন্ধ — ভারী।"""
    enabled: bool = False            # True করলে LLM খবর বিশ্লেষণ করে
    backend: str = "auto"            # "auto"/"ollama"/"openai"/"keyword"
    weight: float = 0.10             # alpha blend-এ AI bias-এর ওজন
    # ---- লোকাল ফ্রি LLM (Ollama — ল্যাপটপে free, ৮GB+ RAM লাগে) ----
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "hermes3"    # বা "llama3.2" / "mistral"
    # ---- OpenAI (ঐচ্ছিক, key লাগে, ফ্রি নয়) ----
    openai_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))  # .env: OPENAI_API_KEY (ঐচ্ছিক)
    openai_model: str = "gpt-4o-mini"
    timeout: int = 30


def _env_list(name: str, default: str) -> tuple:
    return tuple(x.strip() for x in _env(name, default).split(",") if x.strip())


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name, str(default)) or default)
    except ValueError:
        return default


@dataclass
class BotConfig:
    """
    ⭐ নতুন bot.py (v2)-এর সব সেটিং: সহজ trend strategy + কঠোর risk।
    কারণ ও প্রমাণ: docs/RESEARCH_AND_FIX_বাংলা.md
    """
    # Round 4 (research/validate_default.py): একই DEFAULT নিয়ম কোনো tuning ছাড়া BTC/ETH-এ
    # ২০১৭–২৩ সালে শক্তভাবে টেকে (Holm পাস, long ও short দুদিকেই, দ্বিগুণ খরচেও)।
    # silver/তেল/index-এ টেকে না, তাই সেগুলো নেই।
    symbols: tuple = field(default_factory=lambda: _env_list("BOT_SYMBOLS",
                                                             "XAUUSDm,BTCUSDm,ETHUSDm"))
    # H1: research round 3-এ gold-এর trend নিয়ম H1-এ ১০ বছর টেকে, M15-এ নয়
    # (M15-এ ATR ছোট => stop অর্ধেক => খরচ/R দ্বিগুণ ও noise-এ stop-out)
    timeframe: str = field(default_factory=lambda: _env("BOT_TIMEFRAME", "H1"))
    history_bars: int = 1500             # signal-এর জন্য কত বন্ধ bar টানবে
    risk_frac: float = field(default_factory=lambda: _env_float("BOT_RISK_PCT", 0.5) / 100)
    max_risk_usd: float = field(default_factory=lambda: _env_float("BOT_MAX_RISK_USD", 50.0))
    max_open_total: int = 3              # সব symbol মিলিয়ে সর্বোচ্চ খোলা position
    max_per_symbol: int = 1              # এক symbol-এ একটাই position (আগে একই bar-এ ৫টা!)
    max_trades_per_day: int = 3          # প্রতি symbol-এ দিনে সর্বোচ্চ নতুন trade
    daily_loss_limit: float = 0.02       # দিনে equity 2% কমলে সেদিন আর নতুন trade নয়
    max_dd_stop: float = 0.10            # peak থেকে 10% কমলে bot halt (হাতে reset লাগবে)
    two_loss_rule: bool = True           # পরপর ২ লস => সেদিন বন্ধ
    max_spread_mult: float = 2.5         # spread > গড়ের 2.5 গুণ => skip (fail-closed)
    news_block_minutes: int = 30         # high-impact news-এর ±30 মিনিট নতুন trade নয়
    news_fail_closed: bool = True        # calendar পুরোনো হলে US-data সময়ে (12-15 UTC) trade নয়
    require_demo: bool = True            # 🔒 শুধু DEMO account — real account-এ চালু হবে না
    magic: int = 770078                  # legacy (770077) থেকে আলাদা
    deviation: int = 20
    poll_seconds: int = 10               # কত সেকেন্ড পরপর নতুন bar দেখে
    # ---- 👻 Shadow learning: সব variant × সব symbol virtual trade => নিজে শেখা ----
    shadow_learning: bool = True
    shadow_symbols: tuple = field(default_factory=lambda: _env_list(
        "BOT_SHADOW_SYMBOLS",
        "XAUUSDm,XAGUSDm,EURUSDm,GBPUSDm,USDJPYm,AUDUSDm,BTCUSDm,ETHUSDm,US30m,USTECm"))
    auto_promote: bool = field(default_factory=lambda: _env("BOT_AUTO_PROMOTE", "1") != "0")
    learn_min_trades: int = 50           # promote-এর আগে ন্যূনতম forward shadow trade
    learn_min_days: int = 30             # ন্যূনতম forward দিন
    lock_file: str = "bot.lock"          # একসাথে দুটো bot চলা ঠেকায়
    state_file: str = "bot_state.json"   # peak equity / halt অবস্থা restart-এও মনে রাখে


@dataclass
class Settings:
    data: DataConfig = field(default_factory=DataConfig)
    alpha: AlphaConfig = field(default_factory=AlphaConfig)
    regime: RegimeConfig = field(default_factory=RegimeConfig)
    mtf: MTFConfig = field(default_factory=MTFConfig)
    corr: CorrConfig = field(default_factory=CorrConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    filters: FilterConfig = field(default_factory=FilterConfig)
    cost: CostConfig = field(default_factory=CostConfig)
    exec: ExecConfig = field(default_factory=ExecConfig)
    backtest: BacktestConfig = field(default_factory=BacktestConfig)
    mt5: MT5Config = field(default_factory=MT5Config)
    sentiment: SentimentConfig = field(default_factory=SentimentConfig)
    ai_agent: AIAgentConfig = field(default_factory=AIAgentConfig)
    notify: NotifyConfig = field(default_factory=NotifyConfig)
    bot: BotConfig = field(default_factory=BotConfig)


# গ্লোবাল একটাই instance — সব module এটা import করে
CONFIG = Settings()
