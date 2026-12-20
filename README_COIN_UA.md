# COIN Bot — Binance Futures (PAPER)

Дублікат торгового бота з назвою **COIN**, адаптований під **Binance USD-M Futures**.

## Основні параметри (`coin_config.py`)

| Параметр | Значення |
| --- | --- |
| Назва | `COIN` |
| Платформа | Binance USD-M Futures (`https://fapi.binance.com`) |
| Монети (11) | `FARTCOINUSDT`, `1000PEPEUSDT`, `MEGAUSDT`, `IDOLUSDT`, `LAYERUSDT`, `AGTUSDT`, `SAHARAUSDT`, `ALPINEUSDT`, `AKEUSDT`, `BANKUSDT`, `BTRUSDT` |
| Плече | **1×** (фіксовано) |
| Стоп-лосс | **Без стоп-лоссу** до моменту фіксації Б/У (`COIN_NO_STOP_LOSS=1`) |
| Тейк-профіт | **+10.5%** від **100 USDT** (10.50 USDT валового прибутку на 1×) |
| Макс. угод одночасно | **2** незахищені угоди (`MAX_UNPROTECTED = 2`) |
| Правило Б/У | Коли угода переходить у зафіксований беззбиток (за замовчуванням при `+2.5%` руху ціни, фіксація на `+0.25%` для покриття комісій Binance), вона **звільняє слот** і бот відкриває нову угоду |
| Початковий баланс (PAPER) | **200.0 USDT** (2 × 100 USDT на 1×; змінюється через `COIN_INITIAL_BALANCE`) |
| Тайм-стоп 18 год | Вимкнено за замовчуванням (`COIN_DISABLE_TIME_EXIT=1`) |

## Сетапи + Теорія ймовірності (`coin_probability_v1.py`)

Збережені **усі існуючі сетапи** базового бота (`ST_M15_CONTROL`, `RETEST_12`, `MEMORY_RETEST`, `LIQUIDITY_SWEEP`, SMC/Early/Confluence, H1-тренд, BTC-фільтр) та доданий шар **теорії ймовірності**:

1. **Байєсівська модель (Beta-Binomial)** — оцінює апостеріорну ймовірність перемоги `P_bayes` з урахуванням історії монети/сетапу та поточного режиму ринку (H1-тренд, RVOL, ефективність тренду, тип сетапу, BTC).
2. **Модель GBM (геометричний броунівський рух)** — обчислює ймовірність першого досягнення бар'єру **TP +10.5%** (`P_gbm`) за реальною волатильністю та дрейфом останніх закритих свічок M15.
3. **Математичне очікування (EV)** у USDT на угоду 100 USDT (з урахуванням комісій Binance Futures) та інформаційний **критерій Келлі**.

Кожен сигнал у `multi_scanner_state.json` отримує поле `probability` (`p_win_pct`, `p_bayes_pct`, `p_gbm_pct`, `ev_usdt`, `kelly_pct`, `verdict_ua`).

## Нові та змінені файли

- **Нові:**
  - `coin_config.py` — центральна конфігурація COIN
  - `binance_futures_api.py` — публічний REST-адаптер Binance USD-M Futures
  - `coin_probability_v1.py` — модуль теорії ймовірності (Bayes + GBM + EV)
  - `README_COIN_UA.md` — ця інструкція
- **Оновлені:**
  - `mexc_risk_v172.py` — плече 1×, алокація 100 USDT
  - `mexc_universe_v1718.py` — 11 монет Binance Futures
  - `mexc_lifecycle.py` — режим без стоп-лоссу до Б/У, авто-фіксація Б/У, опція вимкнення тайм-стопу 18 год
  - `mexc_profit_v168.py` — ліміт 2 одночасні угоди + звільнення слоту при зафіксованому Б/У, фіксований TP +10.5%, плече 1×, стартовий баланс 200 USDT
  - `mexc_multi_scanner.py` — підключення Binance API, метаданих COIN та теорії ймовірності
  - `index.html`, `multi_scanner.js` — оновлений дашборд COIN (назва, монети, панель параметрів, ризики, підвал)
  - `multi_scanner_state.json`, `multi_scanner_memory.json`, `multi_scanner_events.json` — чистий старт для нового бота

## Розгортання на GitHub

1. Створіть новий репозиторій на GitHub (наприклад, `COIN`).
2. Завантажте / замініть усі файли з цього архіву в корінь репозиторію (увага: у GitHub Actions увімкніть permissions `Read and write`).
3. Для Telegram-сповіщень додайте у GitHub Secrets власні `TELEGRAM_BOT_TOKEN` та `TELEGRAM_CHAT_ID`.
4. При потребі змінити параметри через env:
   - `COIN_INITIAL_BALANCE=200`
   - `COIN_MAX_UNPROTECTED=2`
   - `COIN_NO_STOP_LOSS=1`
   - `COIN_BE_ARM_PCT=0.025` (поріг переведення в Б/У, за замовчуванням +2.5%)
   - `COIN_BE_LOCK_BUFFER_PCT=0.0025` (запас Б/У на комісії Binance, +0.25%)
   - `COIN_PROB_GATE_STRICT=0` (`1` — блокувати сигнали з `p_win_pct < COIN_MIN_PROB_PCT`, `0` — лише оцінювати та ранжувати)
   - `COIN_MIN_PROB_PCT=48.0`

> **Важливо щодо символів на Binance:** перед запуском у проді перевірте, чи всі 11 тікерів (`FARTCOINUSDT`, `1000PEPEUSDT`, `MEGAUSDT`, `IDOLUSDT`, `LAYERUSDT`, `AGTUSDT`, `SAHARAUSDT`, `ALPINEUSDT`, `AKEUSDT`, `BANKUSDT`, `BTRUSDT`) доступні як USDT-M PERPETUAL на вашому регіональному ендпоінті Binance Futures — відсутні тимчасово контракти сканер пропускає без падіння.
