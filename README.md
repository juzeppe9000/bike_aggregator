# EU Bike Parts Price Comparator & Cart Optimizer (Portugal Edition)

Local full-stack web application that searches bicycle parts across major European online stores, normalizes prices for **delivery to Portugal (EUR, 23% PT VAT)**, lets you build multi-part **Cart Slots** (with 1-click **"Not available"** marking when a store doesn't carry an item), and computes the cheapest **turnkey total** (`items + Portugal shipping`) both per single store and across optimal multi-store cart splits.

## Target Stores
- **Bikeinn (Tradeinn):** `https://www.tradeinn.com/bikeinn/en`
- **Bike24:** `https://www.bike24.com/`
- **Bike-Discount:** `https://www.bike-discount.de/en`
- **Bike-Components:** `https://www.bike-components.com/en-eu`

## Prerequisites
Before setting up the project, install:
- **Git**
- **Python 3.11+** (Python 3.12 recommended; check with `python3 --version`)
- **Node.js 20+** and **npm** (check with `node -v && npm -v`)
- **Google Chrome** (or another Chromium-based browser, needed if you use the Chrome Extension for bot-protected stores)

---

## Step-by-Step Local Setup

### 1. Clone the repository
```bash
git clone https://github.com/juzeppe9000/bike_aggregator.git
cd bike_aggregator
```

### 2. Set up the Backend (Python + FastAPI + Playwright)

**macOS / Linux:**
```bash
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e "./backend[dev]"
.venv/bin/playwright install chromium
```

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\pip install --upgrade pip
.venv\Scripts\pip install -e ".\backend[dev]"
.venv\Scripts\playwright install chromium
```

*(Optional, if you use `uv`:)*
```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e "./backend[dev]"
.venv/bin/playwright install chromium
```

### 3. Set up the Frontend (React + Vite + TypeScript)
```bash
cd frontend
npm install
cd ..
```

---

## Running the App Locally

Run the backend and frontend in **two separate terminals** from the repository root (`bike_aggregator/`).

### Terminal 1 — FastAPI Backend (port `8000`)

**macOS / Linux:**
```bash
PYTHONPATH=backend .venv/bin/uvicorn app.main:app --reload --port 8000
```

**Windows (PowerShell):**
```powershell
$env:PYTHONPATH="backend"
.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

> On the first startup, the backend automatically creates `data/app.db` (SQLite database seeded from `config/stores.yaml`) and `data/profiles/` (persistent Playwright browser profiles).

### Terminal 2 — React + Vite Frontend (port `5173`)
```bash
cd frontend
npm run dev
```

Open **`http://localhost:5173`** in your browser. Vite proxies all `/api/*` requests to `http://127.0.0.1:8000`.

---

## Chrome Extension (`extension/`) for Bot-Gated Stores

Some stores (for example **Bike24** via Akamai and **Bike-Discount** via Cloudflare) often block headless browser requests. The repository includes a **Manifest V3 Chrome Extension** (`extension/`) so you can capture live search results or product pages directly from your regular Chrome browser in 1 click without typing anything manually.

### Install the extension
1. Open `chrome://extensions` in Google Chrome.
2. Enable **Developer mode** (toggle in the top-right corner).
3. Click **Load unpacked** and select the `extension/` directory inside this repository.
4. Pin **EU Bike Parts Collector (Portugal)** to your Chrome toolbar for quick access.

### Daily workflow
1. In Chrome, make sure your shipping country on **Bike24** / **Bike-Discount** is set to **Portugal** so store prices reflect **23% PT VAT**.
2. In the local web app (`http://localhost:5173`), run a search in **Unified Multi-Store Search** (Bikeinn and Bike-Components fetch automatically, or open any store directly from a Cart Slot).
3. For a blocked store, click **Open Search on Bike24 / Bike-Discount** (or **Open Search ↗** in an empty cart cell) to open the search in your Chrome tab.
4. Click the **EU Bike Parts Collector** extension icon and choose **Send Results to App** (on a search results page) or **Pin Product to Cart** (on a product page).
5. Return to the app — imported results appear in the store column so you can pin the exact item/variant with 1 click (or click **Not available** if the store doesn't carry that part).

*(You can also use the UI's **Manual Setup** button to open a headed Playwright window per store if you want to confirm Portugal country selection or pass a check in the Playwright profile.)*

---

## Configuration (`config/stores.yaml`) & Adding New Stores

### Editing shipping rules & cache TTLs
Edit `config/stores.yaml` to adjust:
- `settings.search_cache_ttl_minutes` (default: `60`), `settings.price_refresh_ttl_minutes` (default: `30`), `settings.default_search_limit` (`5`), `settings.country` (`"PT"`), and `settings.vat_rate` (`0.23`).
- Per-store `shipping_pt` rules:
  - `flat_rate`: fixed `base_rate_eur` (+ optional `bulky_surcharge_eur`).
  - `tiered_threshold`: `base_rate_eur` below `threshold_eur`, switching to `above_threshold_rate_eur` once the store subtotal reaches `threshold_eur`.
  - `weight_range`: estimated range between `base_rate_eur` and `max_rate_eur` (e.g., Bikeinn; supports per-cart manual shipping override in the UI).

Optional environment variable overrides (`backend/app/config.py`):
- `BIKE_AGG_CONFIG_PATH` — path to custom `stores.yaml`
- `BIKE_AGG_DB_PATH` — path to SQLite DB (default `data/app.db`)
- `BIKE_AGG_PROFILES_DIR` — path to Playwright persistent profiles (default `data/profiles`)

### Per-Store Browser Configuration
Each store can be configured independently to run with a different Playwright browser engine, release channel, custom locally installed binary, or headless/headed mode:

- **`engine`**: `"chromium"` (default), `"firefox"`, or `"webkit"`
- **`channel`** *(optional)*: system browser release channel such as `"chrome"`, `"msedge"`, or `"chrome-beta"` (ignored when `executable_path` is set)
- **`executable_path`** *(optional)*: path to a custom browser binary on your machine (must match the selected `engine` family)
- **`headless`**: `true` (default) or `false` to show the browser window during automated searches

#### 1. Install additional Playwright engines (optional)
```bash
.venv/bin/playwright install firefox webkit
```

#### 2. Configure via the UI or `config/stores.yaml`
- **In the UI (applies immediately without restarting the backend):** click the **Settings gear** icon on any store card in the top status bar, edit **Browser Engine & Binary**, and click **Save Store Rules**. UI overrides are persisted in SQLite (`data/app.db`).
- **In `config/stores.yaml` (defaults when no UI override is set):**
  ```yaml
  stores:
    bike24:
      browser:
        engine: "firefox"         # chromium | firefox | webkit
        channel: null             # e.g. "chrome" or "msedge" (ignored if executable_path is set)
        executable_path: null     # custom binary path (see examples below)
        headless: true
  ```
  To reset a store's UI/DB override back to `config/stores.yaml`, send `PATCH /api/stores/<store_id>` with `{"browser_config": {}}`.

#### 3. Examples for `executable_path` (custom browser binaries)
`executable_path` must point to the actual **executable binary** (not the folder or `.app` bundle directory), and `engine` must match the browser's family:
- **macOS:** `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome` (`chromium`) or `/Applications/Firefox.app/Contents/MacOS/firefox` (`firefox`)
- **Linux:** `/usr/bin/google-chrome` (`chromium`) or `/usr/bin/firefox` (`firefox`)
- **Windows:** `C:\Program Files\Google\Chrome\Application\chrome.exe` (`chromium`) or `C:\Program Files\Mozilla Firefox\firefox.exe` (`firefox`)

#### 4. Profile isolation & Portugal confirmation
Each `(store, engine, channel / executable_path)` combination automatically gets its own isolated profile directory under `data/profiles/` (`<store_id>` for default Chromium, `<store_id>__<key>` otherwise) so incompatible browser profiles never collide. Whenever you switch a store to a new engine or custom binary, run **Manual Setup** once in the UI if needed to confirm Portugal shipping (EUR, 23% PT VAT) in that new profile.

### Adding a new store adapter
1. Create a new module in `backend/app/adapters/<store_id>.py` implementing `BaseStoreAdapter` (`ensure_portugal_context`, `search`, `get_product_details`) and decorate the class with `@register_adapter("<store_id>")`.
2. Add the store metadata and `shipping_pt` rule to `config/stores.yaml`.

---

## Running Tests & Production Build

```bash
# Backend unit & FastAPI integration tests
PYTHONPATH=backend .venv/bin/pytest backend/tests -v

# Frontend TypeScript check + Vite production bundle
cd frontend && npm run build
```

---

## Troubleshooting

- **`ModuleNotFoundError: No module named 'app'`**
  Make sure you run `uvicorn` from the **repository root** (`bike_aggregator/`) with `PYTHONPATH=backend` set (or after installing `pip install -e "./backend[dev]"` inside `.venv`).
- **Python version / syntax errors on startup (`>=3.11` required)**
  Verify `.venv/bin/python --version` is Python **3.11+** (macOS system Python 3.9 is not supported). Recreate `.venv` with Python 3.11/3.12 if needed.
- **Playwright fails with missing browser executable**
  Run `.venv/bin/playwright install` (or `.venv/bin/playwright install chromium firefox webkit`) inside the project root after installing or upgrading Playwright.
- **`spawn ... EACCES` when using a custom `executable_path`**
  Verify `executable_path` points directly to the executable file (for example `.../Contents/MacOS/firefox` on macOS rather than a folder or `.app` bundle) and that the binary has execute permissions (`chmod +x`).
- **Port `8000` or `5173` already in use**
  Pass `--port 8001` to `uvicorn` (and update `frontend/vite.config.ts` proxy target if needed) or stop the conflicting process using `lsof -i :8000` / `lsof -i :5173`.
