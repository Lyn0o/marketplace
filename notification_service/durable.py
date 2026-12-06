"""Persistent notification outbox and idempotent RabbitMQ consumer."""
import asyncio
import json
import sqlite3
import time
from pathlib import Path
import aio_pika
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from shared.security import current_user, admin
from shared.telemetry import log

DB = '/data/notifications.db'
Path('/data').mkdir(exist_ok=True)
with sqlite3.connect(DB) as db:
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS messages(id TEXT PRIMARY KEY, user_id TEXT NOT NULL, order_id TEXT NOT NULL, event TEXT NOT NULL, message TEXT NOT NULL, status TEXT NOT NULL, created REAL NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS inbox(message_id TEXT PRIMARY KEY, processed REAL NOT NULL)')
router = APIRouter()


class Message(BaseModel):
    id: str = Field(min_length=1, max_length=150)
    userId: str
    orderId: str
    event: str
    message: str = Field(max_length=1000)


@router.post('/messages', dependencies=[Depends(admin)])
def enqueue(body: Message):
    with sqlite3.connect(DB, timeout=15) as db:
        db.execute('INSERT OR IGNORE INTO messages VALUES(?,?,?,?,?,?,?)',
                   (body.id, body.userId, body.orderId, body.event, body.message, 'QUEUED', time.time()))
    return {'id': body.id, 'status': 'QUEUED'}


@router.get('/messages')
def messages(user=Depends(current_user)):
    with sqlite3.connect(DB) as db:
        db.row_factory = sqlite3.Row
        query = 'SELECT * FROM messages'
        args = ()
        if user['role'] != 'admin':
            query += ' WHERE user_id=?'
            args = (user['sub'],)
        return {'messages': [dict(r) for r in db.execute(query + ' ORDER BY created DESC LIMIT 200', args)]}


async def receive(message):
    async with message.process():
        payload = json.loads(message.body)
        with sqlite3.connect(DB, timeout=15) as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM inbox WHERE message_id=?', (payload['id'],)).fetchone():
                return
            db.execute("UPDATE messages SET status='SENT' WHERE id=?", (payload['id'],))
            db.execute('INSERT INTO inbox VALUES(?,?)', (payload['id'], time.time()))
        log('Subscription notification delivered to local inbox', orderId=payload['order_id'])


async def worker(url):
    while True:
        try:
            connection = await aio_pika.connect_robust(url)
            async with connection:
                channel = await connection.channel(publisher_confirms=True)
                await channel.set_qos(prefetch_count=20)
                queue = await channel.declare_queue('subscription.notifications', durable=True)
                await queue.consume(receive)
                while True:
                    with sqlite3.connect(DB) as db:
                        db.row_factory = sqlite3.Row
                        pending = [dict(r) for r in db.execute("SELECT * FROM messages WHERE status='QUEUED' LIMIT 100")]
                    for item in pending:
                        await channel.default_exchange.publish(aio_pika.Message(
                            json.dumps(item).encode(), message_id=item['id'],
                            delivery_mode=aio_pika.DeliveryMode.PERSISTENT), routing_key=queue.name)
                    await asyncio.sleep(1)
        except Exception as exc:
            log('Notification broker retry', 'error', error=str(exc))
            await asyncio.sleep(2)
