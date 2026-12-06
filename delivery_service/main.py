"""Idempotent local delivery booking and customer tracking."""
import sqlite3
import time
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException
from pydantic import BaseModel, Field
from shared.security import admin, current_user, owner
from shared.telemetry import install
from shared.service_client import call

DB = '/data/deliveries.db'
Path('/data').mkdir(exist_ok=True)
with sqlite3.connect(DB) as db:
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS deliveries(order_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, address TEXT NOT NULL, status TEXT NOT NULL, created REAL NOT NULL)')
app = FastAPI(title='Delivery Service', root_path='/delivery')
install(app)


class Booking(BaseModel):
    orderId: str
    userId: str
    address: str = Field(min_length=8, max_length=400)
    simulateFailure: bool = False


@app.get('/health')
def health():
    return {'status': 'healthy'}


@app.post('/', dependencies=[Depends(admin)])
def book(body: Booking):
    with sqlite3.connect(DB, timeout=15) as db:
        db.row_factory = sqlite3.Row
        row = db.execute('SELECT * FROM deliveries WHERE order_id=?', (body.orderId,)).fetchone()
        if row:
            if row['user_id'] != body.userId or row['address'] != body.address:
                raise HTTPException(409, 'Booking already has different data')
            return dict(row)
        if body.simulateFailure:
            raise HTTPException(409, 'Delivery address is outside service area')
        db.execute('INSERT INTO deliveries VALUES(?,?,?,?,?)', (body.orderId, body.userId, body.address, 'SCHEDULED', time.time()))
        return {'order_id': body.orderId, 'status': 'SCHEDULED'}


@app.get('/')
def deliveries(user=Depends(current_user)):
    with sqlite3.connect(DB) as db:
        db.row_factory = sqlite3.Row
        query = 'SELECT * FROM deliveries'
        args = ()
        if user['role'] != 'admin':
            query += ' WHERE user_id=?'
            args = (user['sub'],)
        return {'deliveries': [dict(row) for row in db.execute(query + ' ORDER BY created DESC', args)]}


@app.post('/{order_id}/complete', dependencies=[Depends(admin)])
async def complete(order_id: str):
    with sqlite3.connect(DB) as db:
        row = db.execute('SELECT user_id FROM deliveries WHERE order_id=?', (order_id,)).fetchone()
        if not row:
            raise HTTPException(404, 'Delivery not found')
    await call('POST', 'http://notification:8006/messages', dict(id=order_id + ':delivered',
               userId=row[0], orderId=order_id, event='DeliveryCompleted', message='Заказ доставлен. Спасибо, что выбираете Ритм!'))
    with sqlite3.connect(DB) as db:
        db.execute("UPDATE deliveries SET status='DELIVERED' WHERE order_id=?", (order_id,))
    return {'order_id': order_id, 'status': 'DELIVERED'}
