# app/main.py

import asyncio
import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from .scraper import (
    GoogleFinanceScrapeError,
    scrape_google_finance_async,
    get_fx_matrix_async,
    get_crypto_quotes_async,
)

app = FastAPI(
    title="Fioog Finance API",
    version="1.0.0",
    description="Async scraper API for USD/BTN/SGD FX and USDT/ETH/BTC/SOL crypto using Google Finance.",
)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/quote/{path}")
async def get_quote(path: str):
    """
    Fetch a single quote from Google Finance.

    Examples:
    - /quote/USD-BTN
    - /quote/USD-SGD
    - /quote/BTC-USD
    - /quote/USDT-USD
    """
    try:
        data = await scrape_google_finance_async(path)
        return JSONResponse(content=data, status_code=200)
    except GoogleFinanceScrapeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.get("/fx")
async def get_fx():
    """
    Returns FX matrix for:
    - USD/SGD
    - USD/BTN
    - BTN/SGD (derived)
    """
    try:
        data = await get_fx_matrix_async()
        return JSONResponse(content=data, status_code=200)
    except GoogleFinanceScrapeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.get("/crypto")
async def get_crypto():
    """
    Returns crypto quotes for:
    - USDT/USD
    - ETH/USD
    - BTC/USD
    - SOL/USD
    """
    try:
        data = await get_crypto_quotes_async()
        return JSONResponse(content=data, status_code=200)
    except GoogleFinanceScrapeError as e:
        raise HTTPException(status_code=502, detail=str(e))


@app.get("/snapshot")
async def snapshot():
    """
    One-shot snapshot for your frontend:
    - FX matrix (USD/BTN/SGD)
    - Crypto (USDT, ETH, BTC, SOL)
    """
    try:
        fx_task = get_fx_matrix_async()
        crypto_task = get_crypto_quotes_async()
        fx, crypto = await asyncio.gather(fx_task, crypto_task)

        return JSONResponse(
            content={
                "fx": fx,
                "crypto": crypto,
            },
            status_code=200,
        )
    except GoogleFinanceScrapeError as e:
        raise HTTPException(status_code=502, detail=str(e))


# Optional: allow `python -m app.main` local run
if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=True)
