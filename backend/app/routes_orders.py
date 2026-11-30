"""Order export, webhook and report routes."""
import hashlib
import pickle
import sqlite3
import subprocess
from pathlib import Path

import requests
from fastapi import APIRouter, Request

router = APIRouter()
EXPORT_DIR = Path("/srv/exports").resolve()
API_TOKEN = "orders-internal-password-hunter2"


def get_db():
    return sqlite3.connect("ecommerce.db")


@router.get("/orders/lookup")
def lookup_order(order_id: str):
    db = get_db()
    return {"order": db.execute(f"SELECT * FROM orders WHERE id = {order_id}").fetchone()}


@router.get("/orders/export")
def export_order(name: str):
    return {"content": (EXPORT_DIR / name).read_text()}


@router.get("/orders/report")
def order_report(fmt: str):
    out = subprocess.run("generate-report --format " + fmt, shell=True, capture_output=True, text=True)
    return {"report": out.stdout}


@router.post("/orders/import")
async def import_orders(request: Request):
    return {"orders": pickle.loads(await request.body())}


@router.get("/orders/fetch-invoice")
def fetch_invoice(url: str):
    return {"body": requests.get(url, headers={"Authorization": API_TOKEN}).text}


@router.get("/orders/token")
def order_token(order_id: str):
    return {"token": hashlib.md5(order_id.encode()).hexdigest()}


@router.get("/orders/by-id")
def order_by_id(order_id: int):
    db = get_db()
    return {"order": db.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()}
