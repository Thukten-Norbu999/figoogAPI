# tests/test_scraper_basic.py

from app.scraper import scrape_google_finance,get_fx_matrix, get_crypto_quotes

def test_scrape_usd_btn():
    print("\n--- Testing scrape_google_finance('USD-BTN') ---")
    data = scrape_google_finance("USD-BTN")
    print(data)
    assert "price" in data
    assert data["price"] > 0


def test_scrape_usd_sgd():
    print("\n--- Testing scrape_google_finance('USD-SGD') ---")
    data = scrape_google_finance("USD-SGD")
    print(data)
    assert "price" in data
    assert data["price"] > 0


def test_crypto_btc():
    print("\n--- Testing scrape_google_finance('BTC-USD') ---")
    data = scrape_google_finance("BTC-USD")
    print(data)
    assert "price" in data
    assert data["price"] > 0


def test_fx_matrix():
    print("\n--- Testing get_fx_matrix() ---")
    fx = get_fx_matrix()
    print(fx)
    assert "pairs" in fx
    assert "USD/SGD" in fx["pairs"]
    assert "USD/BTN" in fx["pairs"]
    assert "BTN/SGD" in fx["pairs"]


def test_crypto_quotes():
    print("\n--- Testing get_crypto_quotes() ---")
    crypto = get_crypto_quotes()
    print(crypto)
    assert "pairs" in crypto
    assert "BTC/USD" in crypto["pairs"]
    assert "ETH/USD" in crypto["pairs"]
    assert "SOL/USD" in crypto["pairs"]
    assert "USDT/USD" in crypto["pairs"]
