# app/scraper.py

import asyncio
from typing import Dict, Any, List, Tuple

import requests
import httpx
from bs4 import BeautifulSoup


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


class GoogleFinanceScrapeError(Exception):
    """Custom exception for Google Finance scraping errors."""
    pass


# ---------- LOW-LEVEL FETCHERS (SYNC & ASYNC) ----------

def _fetch_page(path: str) -> BeautifulSoup:
    """
    Sync: Fetch a Google Finance quote page and return BeautifulSoup.
    'path' is the part after /finance/quote/, e.g. 'USD-SGD' or 'BTC-USD'.
    """
    url = f"https://www.google.com/finance/quote/{path}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
    except requests.RequestException as e:
        raise GoogleFinanceScrapeError(f"HTTP error while fetching {url}: {e}") from e

    return BeautifulSoup(resp.text, "html.parser")


async def _fetch_page_async(path: str) -> BeautifulSoup:
    """
    Async: Fetch a Google Finance quote page and return BeautifulSoup.
    """
    url = f"https://www.google.com/finance/quote/{path}"
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=10) as client:
            resp = await client.get(url)
            resp.raise_for_status()
    except httpx.HTTPError as e:
        raise GoogleFinanceScrapeError(f"HTTP error while fetching {url}: {e}") from e

    return BeautifulSoup(resp.text, "html.parser")


# ---------- SHARED PARSING LOGIC ----------

def _parse_price_text(text: str) -> float:
    """
    Parse numeric price string like '1,295.45' or '89,589.87' into float.
    """
    if text is None:
        raise ValueError("Empty price text")
    cleaned = text.replace(",", "").strip()
    return float(cleaned)


def _parse_quote_from_soup(path: str, soup: BeautifulSoup) -> Dict[str, Any]:
    """
    Shared parser: turn a Google Finance quote page soup into a dict.
    Used by both sync and async scrapers.
    """

    # --- Core fields ---
    # Pair / asset title – e.g. "USD / BTN"
    name_el = soup.select_one("div.zzDege[aria-level='1']") or soup.select_one("div.zzDege")
    # Main price – e.g. <div class="YMlKec fxKbKc">89.9086</div>
    price_el = soup.select_one("div.YMlKec.fxKbKc")
    # Price change – near the price – e.g. <div class="JwB6zf">0.036%</div>
    change_el = soup.select_one("div.JwB6zf")

    name = name_el.get_text(strip=True) if name_el else None
    price_text = price_el.get_text(strip=True) if price_el else None
    change = change_el.get_text(strip=True) if change_el else None

    if not price_text:
        raise GoogleFinanceScrapeError(
            f"Could not locate price for quote path '{path}'. Layout might have changed."
        )

    try:
        price = _parse_price_text(price_text)
    except ValueError as e:
        raise GoogleFinanceScrapeError(f"Failed to parse price '{price_text}': {e}") from e

    # --- Details: handle currency layout like your USD/BTN HTML first ---
    details: Dict[str, str] = {}

    # Currency-style key stats blocks
    # <div class="gyFHrc">
    #   <div class="mfs7Fc">Previous close</div>
    #   <div class="P6K39c">89.88</div>
    # </div>
    for block in soup.select("div.gyFHrc"):
        label_el = block.select_one("div.mfs7Fc")
        value_el = block.select_one("div.P6K39c")
        if label_el and value_el:
            label = label_el.get_text(strip=True)
            value = value_el.get_text(strip=True)
            if label and value:
                details[label] = value

    # Fallback: older or stock-style layout where we had generic div.P6K39c rows
    if not details:
        rows = soup.select("div.P6K39c")
        for row in rows:
            label_el = row.select_one("div.mfs7Fc")
            value_el = row.select_one("div[jsname]") or row.select_one("div.P6K39c")
            label = label_el.get_text(strip=True) if label_el else None
            value = value_el.get_text(strip=True) if value_el else None
            if label and value:
                details[label] = value

    return {
        "path": path,
        "name": name,
        "price": price,
        "change": change,
        "details": details,
        "source": f"https://www.google.com/finance/quote/{path}",
    }


# ---------- PUBLIC SYNC SCRAPERS (BACKWARDS COMPATIBLE) ----------

def scrape_google_finance(path: str) -> Dict[str, Any]:
    """
    Sync scraper – existing behaviour, used by tests and any sync callers.
    """
    soup = _fetch_page(path)
    return _parse_quote_from_soup(path, soup)


# ---------- PUBLIC ASYNC SCRAPERS ----------

async def scrape_google_finance_async(path: str) -> Dict[str, Any]:
    """
    Async scraper – to be used from FastAPI endpoints.
    """
    soup = await _fetch_page_async(path)
    return _parse_quote_from_soup(path, soup)


# --------- FX HELPERS: USD, BTN, SGD ---------

FX_CURRENCIES: List[str] = ["USD", "BTN", "SGD"]


def get_fx_matrix() -> Dict[str, Any]:
    """
    SYNC VERSION

    Returns FX info for:
        - USD/SGD  (direct from Google Finance: 'USD-SGD')
        - USD/BTN  (direct from Google Finance: 'USD-BTN')
        - BTN/SGD  (derived as (USD/SGD) / (USD/BTN))

    All prices are 'quote per 1 base'.
    """
    pairs: List[Tuple[str, str, str, str]] = [
        ("USD/SGD", "USD-SGD", "USD", "SGD"),
        ("USD/BTN", "USD-BTN", "USD", "BTN"),
    ]

    fx_data: Dict[str, Any] = {}

    # Get direct pairs first
    for display, path, base, quote in pairs:
        info = scrape_google_finance(path)
        fx_data[display] = {
            "base": base,
            "quote": quote,
            "price": info["price"],  # quote per 1 base
            "change": info["change"],
            "name": info["name"],
            "source": info["source"],
        }

    # Derive BTN/SGD using cross-rate:
    # USD/SGD = s (SGD per 1 USD)
    # USD/BTN = b (BTN per 1 USD)
    # Then 1 BTN = (s / b) SGD
    usd_sgd = fx_data["USD/SGD"]["price"]
    usd_btn = fx_data["USD/BTN"]["price"]

    btn_sgd_rate = usd_sgd / usd_btn

    fx_data["BTN/SGD"] = {
        "base": "BTN",
        "quote": "SGD",
        "price": btn_sgd_rate,
        "derived_from": ["USD/SGD", "USD/BTN"],
    }

    return {
        "currencies": FX_CURRENCIES,
        "pairs": fx_data,
    }


async def get_fx_matrix_async() -> Dict[str, Any]:
    """
    ASYNC VERSION – fetch USD/SGD and USD/BTN concurrently.
    """
    tasks = [
        asyncio.create_task(scrape_google_finance_async("USD-SGD")),
        asyncio.create_task(scrape_google_finance_async("USD-BTN")),
    ]
    usd_sgd_info, usd_btn_info = await asyncio.gather(*tasks)

    fx_data: Dict[str, Any] = {
        "USD/SGD": {
            "base": "USD",
            "quote": "SGD",
            "price": usd_sgd_info["price"],
            "change": usd_sgd_info["change"],
            "name": usd_sgd_info["name"],
            "source": usd_sgd_info["source"],
        },
        "USD/BTN": {
            "base": "USD",
            "quote": "BTN",
            "price": usd_btn_info["price"],
            "change": usd_btn_info["change"],
            "name": usd_btn_info["name"],
            "source": usd_btn_info["source"],
        },
    }

    usd_sgd = fx_data["USD/SGD"]["price"]
    usd_btn = fx_data["USD/BTN"]["price"]
    btn_sgd_rate = usd_sgd / usd_btn

    fx_data["BTN/SGD"] = {
        "base": "BTN",
        "quote": "SGD",
        "price": btn_sgd_rate,
        "derived_from": ["USD/SGD", "USD/BTN"],
    }

    return {
        "currencies": FX_CURRENCIES,
        "pairs": fx_data,
    }


# --------- CRYPTO HELPERS: USDT, ETH, BTC, SOL vs USD ---------

CRYPTO_SYMBOLS: List[str] = ["USDT", "ETH", "BTC", "SOL"]

CRYPTO_PATHS: Dict[str, str] = {
    "USDT": "USDT-USD",
    "ETH": "ETH-USD",
    "BTC": "BTC-USD",
    "SOL": "SOL-USD",
}


def get_crypto_quotes() -> Dict[str, Any]:
    """
    SYNC VERSION

    Returns crypto prices vs USD for:
        - USDT, ETH, BTC, SOL
    using Google Finance pages like 'BTC-USD'.
    """
    data: Dict[str, Any] = {}

    for symbol, path in CRYPTO_PATHS.items():
        info = scrape_google_finance(path)
        data[f"{symbol}/USD"] = {
            "symbol": symbol,
            "base": symbol,
            "quote": "USD",
            "price": info["price"],  # USD per 1 coin
            "change": info["change"],
            "name": info["name"],
            "source": info["source"],
        }

    return {
        "symbols": CRYPTO_SYMBOLS,
        "pairs": data,
    }


async def get_crypto_quotes_async() -> Dict[str, Any]:
    """
    ASYNC VERSION – fetch all crypto quotes concurrently.
    """
    # Start all tasks
    tasks = {
        symbol: asyncio.create_task(scrape_google_finance_async(path))
        for symbol, path in CRYPTO_PATHS.items()
    }

    data: Dict[str, Any] = {}
    for symbol, task in tasks.items():
        info = await task
        data[f"{symbol}/USD"] = {
            "symbol": symbol,
            "base": symbol,
            "quote": "USD",
            "price": info["price"],
            "change": info["change"],
            "name": info["name"],
            "source": info["source"],
        }

    return {
        "symbols": CRYPTO_SYMBOLS,
        "pairs": data,
    }


# No top-level network calls!
# If you want a quick manual test:
if __name__ == "__main__":
    print(scrape_google_finance("USD-BTN"))
    print(scrape_google_finance("USD-SGD"))
    print(scrape_google_finance("BTC-USD"))
    print(get_fx_matrix())
    print(get_crypto_quotes())  
