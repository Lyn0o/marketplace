"""Durable, idempotent educational charges and provider Circuit Breaker."""
import sqlite3
import threading
from pathlib import Path
from typing import Literal
import grpc
import pybreaker
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from shared.security import admin
from shared.telemetry import log
import payment_pb2
import payment_pb2_grpc

DB = '/data/payments.db'
Path('/data').mkdir(exist_ok=True)
with sqlite3.connect(DB) as db:
    db.execute('CREATE TABLE IF NOT EXISTS charges(order_id TEXT PRIMARY KEY, amount REAL NOT NULL, status TEXT NOT NULL, transaction_id TEXT)')
breaker = pybreaker.CircuitBreaker(fail_max=3, reset_timeout=10)
lock = threading.Lock()
router = APIRouter(dependencies=[Depends(admin)])


class Charge(BaseModel):
    orderId: str = Field(min_length=1)
    amount: float = Field(gt=0, allow_inf_nan=False)
    mode: Literal['success', 'decline', 'unavailable'] = 'success'


@breaker
def provider(order_id, amount, failure):
    with grpc.insecure_channel('localhost:50051') as channel:
        return payment_pb2_grpc.PaymentServiceStub(channel).CheckPaymentStatus(
            payment_pb2.PaymentRequest(order_id=order_id, amount=amount, simulate_failure=failure), timeout=2)


@router.post('/charges')
def charge(body: Charge):
    with lock, sqlite3.connect(DB, timeout=15) as db:
        row = db.execute('SELECT amount,status,transaction_id FROM charges WHERE order_id=?', (body.orderId,)).fetchone()
        if row:
            if row[0] != body.amount:
                raise HTTPException(409, 'Idempotency key has another amount')
            return dict(orderId=body.orderId, status=row[1], transactionId=row[2])
        if body.mode == 'decline':
            status, transaction = 'DECLINED', None
        else:
            try:
                response = provider(body.orderId, body.amount, body.mode == 'unavailable')
            except (grpc.RpcError, pybreaker.CircuitBreakerError):
                log('Payment provider unavailable', 'error', breaker=breaker.current_state, orderId=body.orderId)
                raise HTTPException(503, dict(reason='provider_unavailable', breaker=breaker.current_state))
            status, transaction = 'PAID', response.transaction_id
        db.execute('INSERT INTO charges VALUES(?,?,?,?)', (body.orderId, body.amount, status, transaction))
        log('Recurring charge', orderId=body.orderId, status=status)
        return dict(orderId=body.orderId, status=status, transactionId=transaction)


@router.post('/charges/{order_id}/refund')
def refund(order_id: str):
    with lock, sqlite3.connect(DB) as db:
        row = db.execute('SELECT status FROM charges WHERE order_id=?', (order_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Charge not found')
        if row[0] == 'PAID':
            db.execute("UPDATE charges SET status='REFUNDED' WHERE order_id=?", (order_id,))
        return {'orderId': order_id, 'status': 'REFUNDED' if row[0] == 'PAID' else row[0]}


@router.get('/charges')
def charges():
    with sqlite3.connect(DB) as db:
        db.row_factory = sqlite3.Row
        return {'charges': [dict(row) for row in db.execute('SELECT * FROM charges ORDER BY rowid DESC LIMIT 200')]}


@router.get('/breaker')
def breaker_state():
    return {'state': breaker.current_state, 'failures': breaker.fail_counter, 'resetSeconds': 10}
