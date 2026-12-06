"""Recurring orders with durable Saga orchestration and compensation."""
import asyncio
import json
import time
import uuid
from contextlib import asynccontextmanager, suppress
from typing import Literal
import httpx
from fastapi import FastAPI, Depends, HTTPException
from pydantic import BaseModel, Field
from shared.security import current_user, owner, admin
from shared.service_client import call
from shared.telemetry import install, log, tracer, propagation
from subscription_service.store import connect, initialize, load, append, rebuild

initialize()


class SubscriptionCreate(BaseModel):
    productId: int = Field(gt=0)
    quantity: int = Field(default=1, ge=1, le=20)
    intervalDays: Literal[7, 14, 30] = 30
    address: str = Field(min_length=8, max_length=400)


class StatusChange(BaseModel):
    status: Literal['ACTIVE', 'PAUSED', 'CANCELLED']


class DemoCycle(BaseModel):
    paymentMode: Literal['success', 'decline', 'unavailable'] = 'success'
    deliveryFailure: bool = False


def schedule(db, state, mode='success', delivery_failure=False):
    if db.execute("SELECT 1 FROM cycles WHERE subscription_id=? AND stage NOT IN ('COMPLETED','COMPENSATED')", (state['id'],)).fetchone():
        raise HTTPException(409, 'A cycle is already running')
    number = state.get('cycleNumber', 0) + 1
    cycle_id = str(uuid.uuid5(uuid.NAMESPACE_URL, state['id'] + '/' + str(number)))
    snapshot = dict(state, paymentMode=mode, deliveryFailure=delivery_failure)
    snapshot['context'] = {}
    propagation.inject(snapshot['context'])
    db.execute('INSERT INTO cycles(id,subscription_id,cycle_number,stage,body) VALUES(?,?,?,?,?)',
               (cycle_id, state['id'], number, 'NEW', json.dumps(snapshot)))
    append(db, state['id'], 'CycleScheduled', {'cycleNumber': number, 'lastOrderId': cycle_id})
    return cycle_id


def stage(cycle_id, value, error=None):
    with connect() as db:
        db.execute('UPDATE cycles SET stage=?,attempts=0,retry_at=0,error=? WHERE id=?', (value, error, cycle_id))
    log('Saga transition', orderId=cycle_id, stage=value)


async def process_cycle(cycle):
    data = json.loads(cycle['body'])
    oid, sid, step = cycle['id'], cycle['subscription_id'], cycle['stage']
    if step == 'NEW':
        await call('POST', 'http://order:8003/', dict(userId=data['userId'],
                   items=[dict(productId=str(data['productId']), quantity=data['quantity'])],
                   totalAmount=data['amount'], subscriptionId=sid, recurringOrderId=oid))
        stage(oid, 'ORDER_CREATED')
    elif step == 'ORDER_CREATED':
        payment = await call('POST', 'http://payment:8004/charges',
                             dict(orderId=oid, amount=data['amount'], mode=data['paymentMode']))
        if payment['status'] != 'PAID':
            stage(oid, 'COMPENSATING', 'Payment declined')
        else:
            stage(oid, 'CHARGED')
    elif step == 'CHARGED':
        await call('POST', f'http://order:8003/{oid}/pay', {'paymentMethod': 'recurring'})
        stage(oid, 'ORDER_PAID')
    elif step == 'ORDER_PAID':
        try:
            await call('POST', 'http://delivery:8009/', dict(orderId=oid, userId=data['userId'],
                       address=data['address'], simulateFailure=data['deliveryFailure']))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 409:
                raise
            stage(oid, 'COMPENSATING', 'Delivery rejected')
        else:
            stage(oid, 'DELIVERY_BOOKED')
    elif step == 'DELIVERY_BOOKED':
        await call('POST', 'http://notification:8006/messages', dict(id=oid + ':ready',
                   orderId=oid, userId=data['userId'], event='DeliveryScheduled',
                   message='Заказ оплачен. Доставка запланирована.'))
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            append(db, sid, 'CycleCompleted', {'lastResult': 'COMPLETED',
                   'nextAt': time.time() + data['intervalDays'] * 86400})
            db.execute("UPDATE cycles SET stage='COMPLETED',error=NULL WHERE id=?", (oid,))
    elif step == 'COMPENSATING':
        try:
            await call('POST', f'http://payment:8004/charges/{oid}/refund')
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
        await call('POST', f'http://order:8003/{oid}/cancel', {'reason': cycle['error'] or 'Saga compensation'})
        stage(oid, 'CANCELLED', cycle['error'])
    elif step == 'CANCELLED':
        await call('POST', 'http://notification:8006/messages', dict(id=oid + ':failed',
                   orderId=oid, userId=data['userId'], event='CycleFailed',
                   message='Регулярный заказ отменён. Подписка приостановлена; выполнена компенсация платежа.'))
        with connect() as db:
            db.execute('BEGIN IMMEDIATE')
            state = load(db, sid)
            append(db, sid, 'CycleCompensated', {'lastResult': 'COMPENSATED',
                   'status': 'CANCELLED' if state['status'] == 'CANCELLED' else 'PAST_DUE'})
            db.execute("UPDATE cycles SET stage='COMPENSATED' WHERE id=?", (oid,))


async def handle_cycle(cycle):
    context = json.loads(cycle['body']).get('context', {})
    with tracer.start_as_current_span('recurring_saga', context=propagation.extract(context)) as span:
        span.set_attribute('order.id', cycle['id'])
        span.set_attribute('saga.stage', cycle['stage'])
        try:
            await process_cycle(cycle)
        except Exception as exc:
            attempts = cycle['attempts'] + 1
            # Uncertain payment results are retried with the same idempotency key.
            # After repeated provider failures, compensate the order. Durable refund
            # remains retryable until Payment becomes reachable again.
            target = 'COMPENSATING' if cycle['stage'] == 'ORDER_CREATED' and attempts >= 4 else cycle['stage']
            with connect() as db:
                db.execute('UPDATE cycles SET attempts=?,retry_at=?,error=?,stage=? WHERE id=?',
                           (attempts, time.time() + min(2 ** attempts, 15), str(exc)[:300], target, cycle['id']))
            log('Saga retry', 'error', orderId=cycle['id'], stage=target, attempts=attempts)


async def worker():
    while True:
        try:
            with connect() as db:
                db.execute('BEGIN IMMEDIATE')
                for row in db.execute('SELECT body FROM subscriptions').fetchall():
                    state = json.loads(row['body'])
                    if state['status'] == 'ACTIVE' and state['nextAt'] <= time.time():
                        try:
                            schedule(db, state)
                        except HTTPException:
                            pass
                cycles = [dict(row) for row in db.execute("SELECT * FROM cycles WHERE stage NOT IN ('COMPLETED','COMPENSATED') AND retry_at<=? ORDER BY rowid LIMIT 20", (time.time(),))]
            await asyncio.gather(*(handle_cycle(c) for c in cycles))
        except Exception as exc:
            log('Scheduler error', 'error', error=str(exc))
        await asyncio.sleep(.5)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(worker())
    yield
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


app = FastAPI(title='Subscription Event Sourcing and Recurring Saga', lifespan=lifespan, root_path='/subscriptions')
install(app)


def authorized(db, sid, user):
    state = load(db, sid)
    if not state:
        raise HTTPException(404, 'Subscription not found')
    owner(user, state)
    return state


@app.get('/health')
def health():
    return {'status': 'healthy'}


@app.post('/', status_code=201)
async def create(body: SubscriptionCreate, user=Depends(current_user)):
    catalog = await call('GET', 'http://catalog-replicas:8002/products')
    product = next((p for p in catalog['products'] if p['id'] == body.productId), None)
    if not product:
        raise HTTPException(404, 'Product not found')
    sid = str(uuid.uuid4())
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        state = append(db, sid, 'SubscriptionCreated', dict(body.model_dump(), userId=user['sub'],
                       productName=product['name'], amount=round(product['price'] * body.quantity, 2),
                       status='ACTIVE', nextAt=time.time(), cycleNumber=0, createdAt=time.time()))
        schedule(db, state)
        return load(db, sid)


@app.get('/')
def subscriptions(user=Depends(current_user)):
    with connect() as db:
        states = [json.loads(row['body']) for row in db.execute('SELECT body FROM subscriptions ORDER BY rowid DESC')]
    return {'subscriptions': [s for s in states if user['role'] == 'admin' or s['userId'] == user['sub']]}


@app.get('/{sid}')
def subscription(sid: str, user=Depends(current_user)):
    with connect() as db:
        state = authorized(db, sid, user)
        cycles = [dict(row) for row in db.execute('SELECT id,cycle_number,stage,attempts,error FROM cycles WHERE subscription_id=? ORDER BY cycle_number', (sid,))]
        events = [dict(row) for row in db.execute('SELECT version,kind,payload,created FROM events WHERE subscription_id=? ORDER BY version', (sid,))]
        return {**state, 'cycles': cycles, 'events': events}


@app.patch('/{sid}')
def change(sid: str, body: StatusChange, user=Depends(current_user)):
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        state = authorized(db, sid, user)
        if state['status'] == 'CANCELLED':
            raise HTTPException(409, 'Cancelled subscription is final')
        return append(db, sid, 'SubscriptionStatusChanged', {'status': body.status})


@app.post('/{sid}/renew')
def renew(sid: str, user=Depends(current_user)):
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        state = authorized(db, sid, user)
        if state['status'] != 'ACTIVE':
            raise HTTPException(409, 'Subscription is not active')
        return {'orderId': schedule(db, state)}


@app.post('/{sid}/demo-cycle', dependencies=[Depends(admin)])
def demo_cycle(sid: str, body: DemoCycle, user=Depends(current_user)):
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        state = authorized(db, sid, user)
        if state['status'] == 'CANCELLED':
            raise HTTPException(409, 'Subscription is cancelled')
        return {'orderId': schedule(db, state, body.paymentMode, body.deliveryFailure)}


@app.post('/admin/rebuild', dependencies=[Depends(admin)])
def rebuild_projection():
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        return {'rebuilt': rebuild(db)}
