import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from shared.security import current_user, admin, owner


class OrderItem(BaseModel):
    productId: str = Field(min_length=1)
    quantity: int = Field(gt=0)


class OrderCreate(BaseModel):
    userId: str = Field(min_length=1)
    items: list[OrderItem] = Field(min_length=1)
    totalAmount: float = Field(gt=0, allow_inf_nan=False)
    subscriptionId: str | None = None
    recurringOrderId: str | None = None


class Payment(BaseModel):
    paymentMethod: str = Field(default='card', min_length=1)


class Cancellation(BaseModel):
    reason: str = Field(default='Customer request', min_length=1)


def router(store):
    routes = APIRouter(tags=['Commands'])

    def load(oid, user):
        state = store.replay(oid)
        if state is None:
            raise HTTPException(404, 'Order not found')
        owner(user, state)
        return state

    def save(oid, kind, payload, version):
        try:
            from shared.telemetry import orders, cancellations
            result = store.append(oid, kind, payload, version)
            if kind == 'OrderCreated': orders.inc()
            if kind == 'OrderCancelled': cancellations.inc()
            return result
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @routes.post('/', status_code=201)
    def create_order(body: OrderCreate, user=Depends(current_user)):
        owner(user, {'userId': body.userId})
        if body.recurringOrderId:
            if user['role'] != 'admin' or not body.subscriptionId:
                raise HTTPException(403, 'Recurring orders require service role')
            existing = store.replay(body.recurringOrderId)
            if existing:
                if existing['subscriptionId'] != body.subscriptionId or existing['totalAmount'] != body.totalAmount:
                    raise HTTPException(409, 'Idempotency key conflict')
                return existing
            try:
                return save(body.recurringOrderId, 'OrderCreated', body.model_dump(), 0)
            except HTTPException as exc:
                if exc.status_code != 409:
                    raise
                return store.replay(body.recurringOrderId)
        oid = str(uuid.uuid4())
        return save(oid, 'OrderCreated', body.model_dump(), 0)

    @routes.post('/{order_id}/pay')
    def pay(order_id: str, body: Payment = Payment(), user=Depends(current_user)):
        state = load(order_id, user)
        if state.get('subscriptionId'):
            if user['role'] != 'admin':
                raise HTTPException(403, 'Recurring payment is controlled by Saga')
            if state['status'] in ('PAID', 'CONFIRMED'):
                return state
        if state['status'] != 'CREATED':
            raise HTTPException(409, 'Only a created order can be paid')
        return save(order_id, 'OrderPaid', {'paidAmount': state['totalAmount'],
                    'paymentMethod': body.paymentMethod}, state['version'])

    @routes.post('/{order_id}/cancel')
    def cancel(order_id: str, body: Cancellation = Cancellation(), user=Depends(current_user)):
        state = load(order_id, user)
        if state.get('subscriptionId'):
            if user['role'] != 'admin':
                raise HTTPException(403, 'Manage future orders through your subscription')
            if state['status'] == 'CANCELLED':
                return state
        if state['status'] == 'CANCELLED':
            raise HTTPException(409, 'Order is already cancelled')
        # The lab explicitly demonstrates cancellation after payment.
        return save(order_id, 'OrderCancelled', body.model_dump(), state['version'])

    @routes.post('/admin/rebuild', dependencies=[Depends(admin)])
    def rebuild():
        return {'rebuilt': store.rebuild(), 'source': 'events'}

    return routes
