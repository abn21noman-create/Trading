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
    signal_threshold: float = 0.00   # কম = বেশি trade (live-এ আরও active ট্রেডের জন্য)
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
    enabled: bool = False            # higher-TF trend filter disabled for immediate trading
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
    max_open_trades: int = 10        # একসাথে সর্বোচ্চ trade (বেশি active)
    # drawdown-based de-risking (arxiv FinAgent থেকে নেওয়া)
    derisk_levels: tuple = ((0.01, 0.8), (0.02, 0.7), (0.03, 0.5))
    # ---- Gold-specific protective rules ----
    two_loss_rule: bool = False      # বন্ধ — ভালো trade পেলেই নেবে (আপনার চাওয়া)
    max_trades_per_day: int = 0      # 0 = সীমাহীন (যত ভালো signal তত trade)


@dataclass
class FilterConfig:
    """Gold trade-এর জন্য সুরক্ষা ফিল্টার (গবেষণা-ভিত্তিক)।"""
    # ---- Session filter (সময় GMT/UTC-তে) ----
    use_session_filter: bool = False
    # London(8-16) + NY(13-21) overlap সবচেয়ে ভালো; Asian (0-7) এড়াই
    allowed_hours_utc: tuple = (7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20)

    # ---- Spread filter ----
    use_spread_filter: bool = False
    max_spread_price: float = 1000.0   # spread filter disabled for live trading
                                     # (news-এ gold spread 50+ pips হয়)

    # ---- News blackout (FOMC/NFP/CPI ইত্যাদির আশেপাশে trade বন্ধ) ----
    use_news_filter: bool = False
    news_block_minutes: int = 20     # high-impact news-এর ±২০ মিনিট trade বন্ধ
    news_min_impact: str = "high"    # "high" / "medium" — কোন level আটকাবে


@dataclass
class CostConfig:
    # Gold-এর জন্য বাস্তবসম্মত খরচ (Exness raw spread account ধরে)
    # সব কিছু PRICE UNIT (ডলার) এককে — points নয়, যাতে কোনো ভুল না হয়।
    contract_size: float = 100.0     # 1.00 lot XAUUSD = 100 oz => $1 move = $100/lot
    spread_price: float = 0.20       # গড় spread ($0.20 = 20 cents)
    slippage_price: float = 0.10     # প্রতি দিকে গড় slippage ($)
    commission_per_lot: float = 7.0  # round-turn commission ($ per 1.0 lot)


@dataclass
class ExecConfig:
    lot_min: float = 0.01
    lot_max: float = 1.0
    lot_step: float = 0.01
    deviation: int = 20
    magic: int = 770077
    dry_run: bool = False            # False = live trading mode (real orders enabled)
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
    chat_id: str = field(default_factory=lambda: _env("TELEGRAM_CHAT_ID"))   # ফাঁকা থাকলে auto খুঁজে নেবে (bot-এ "hi" পাঠান)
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


# গ্লোবাল একটাই instance — সব module এটা import করে
CONFIG = Settings()
