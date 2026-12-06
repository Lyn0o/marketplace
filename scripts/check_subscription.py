"""Functional, negative and recovery checks through the public Gateway."""
import json
import time
import urllib.request
import urllib.error
import uuid
from pathlib import Path

BASE = 'http://127.0.0.1:18080'
OUT = Path('reports/course')
OUT.mkdir(parents=True, exist_ok=True)
evidence = {'checks': []}


def call(path, body=None, token=None, method=None, expected=200):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = urllib.request.Request(BASE + path, json.dumps(body).encode() if body is not None else None,
                                     headers, method=method or ('POST' if body is not None else 'GET'))
    try:
        response = urllib.request.urlopen(request, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        data = json.load(response)
        assert response.status == expected, (path, response.status, data)
        return data


def check(name, data):
    evidence['checks'].append({'name': name, 'passed': True, 'result': data})
    print('PASS', name, flush=True)


def account():
    credentials = {'email': 'course-' + uuid.uuid4().hex[:12] + '@example.test', 'password': 'Course-test-password'}
    user = call('/auth/register', credentials, expected=201)
    token = call('/auth/login', credentials)['access_token']
    return user, token


def wait_cycle(sid, token, number, terminal, timeout=100):
    start = time.perf_counter()
    while time.perf_counter() - start < timeout:
        state = call('/subscriptions/' + sid, token=token)
        if len(state['cycles']) >= number and state['cycles'][number - 1]['stage'] == terminal:
            return state, round(time.perf_counter() - start, 3)
        time.sleep(.5)
    raise AssertionError(state)


def main():
    cfg = dict(line.split('=', 1) for line in Path('.env').read_text().splitlines() if '=' in line)
    admin = call('/auth/login', {'email': 'admin', 'password': cfg['ADMIN_PASSWORD']})['access_token']
    user, token = account()
    _, other = account()
    items = call('/catalog/store')['products']
    assert len(items) >= 6
    body = dict(productId=101, quantity=1, intervalDays=30, address='Томск, учебная улица, дом 1')
    call('/subscriptions/', token=None, expected=401)
    call('/subscriptions/', {**body, 'quantity': 0}, token, expected=422)
    check('Authentication and validation', [401, 422])
    subscription = call('/subscriptions/', body, token, expected=201)
    sid = subscription['id']
    call('/subscriptions/' + sid, token=other, expected=403)
    call('/subscriptions/' + sid + '/demo-cycle', {}, token, expected=403)
    check('Owner isolation and admin scenarios', [403, 403])
    state, elapsed = wait_cycle(sid, token, 1, 'COMPLETED')
    oid = state['cycles'][0]['id']
    assert any(d['order_id'] == oid for d in call('/delivery/', token=token)['deliveries'])
    for _ in range(20):
        notes = call('/notifications/messages', token=token)['messages']
        if any(n['order_id'] == oid and n['status'] == 'SENT' for n in notes):
            break
        time.sleep(.5)
    else:
        raise AssertionError(notes)
    check('Subscription to delivery and RabbitMQ notification', {'subscriptionId': sid, 'orderId': oid, 'seconds': elapsed})
    first_charge = call('/payments/charges', dict(orderId=oid, amount=1490), admin)
    second_charge = call('/payments/charges', dict(orderId=oid, amount=1490), admin)
    assert first_charge == second_charge
    check('Payment idempotency', first_charge)
    call('/subscriptions/' + sid + '/renew', {}, token)
    state, elapsed = wait_cycle(sid, token, 2, 'COMPLETED')
    check('Second recurring order', {'orderId': state['cycles'][1]['id'], 'seconds': elapsed})
    call('/subscriptions/' + sid, {'status': 'PAUSED'}, token, method='PATCH')
    call('/subscriptions/' + sid + '/renew', {}, token, expected=409)
    before = call('/subscriptions/' + sid, token=token)
    call('/subscriptions/admin/rebuild', {}, admin)
    after = call('/subscriptions/' + sid, token=token)
    assert before == after
    check('Pause and Event Sourcing replay', {'events': len(after['events']), 'sameState': True})
    for scenario, expected_payment in [({'paymentMode': 'decline'}, 'DECLINED'), ({'deliveryFailure': True}, 'REFUNDED')]:
        call('/subscriptions/' + sid + '/demo-cycle', scenario, admin)
        number = len(state['cycles']) + 1
        state, elapsed = wait_cycle(sid, token, number, 'COMPENSATED')
        oid = state['cycles'][-1]['id']
        charges = call('/payments/charges', token=admin)['charges']
        assert next(c for c in charges if c['order_id'] == oid)['status'] == expected_payment
        assert call('/orders/' + oid, token=token)['status'] == 'CANCELLED'
        assert not any(d['order_id'] == oid for d in call('/delivery/', token=token)['deliveries'])
        check('Saga compensation ' + expected_payment, {'orderId': oid, 'seconds': elapsed, 'status': state['status']})
    for i in range(3):
        call('/payments/charges', dict(orderId=str(uuid.uuid4()), amount=100, mode='unavailable'), admin, expected=503)
    circuit = call('/payments/breaker', token=admin)
    assert circuit['state'] == 'open', circuit
    call('/payments/charges', dict(orderId=str(uuid.uuid4()), amount=100), admin, expected=503)
    check('Circuit Breaker open and short circuit', circuit)
    time.sleep(11)
    result = call('/payments/charges', dict(orderId=str(uuid.uuid4()), amount=100), admin)
    assert result['status'] == 'PAID'
    assert call('/payments/breaker', token=admin)['state'] == 'closed'
    check('Circuit Breaker recovery', 'closed')
    call('/subscriptions/' + sid + '/demo-cycle', {'paymentMode': 'unavailable'}, admin)
    number = len(state['cycles']) + 1
    state, elapsed = wait_cycle(sid, token, number, 'COMPENSATED')
    check('Provider failure retries and compensation', {'seconds': elapsed, 'cycle': state['cycles'][-1]})
    call('/subscriptions/' + sid, {'status': 'CANCELLED'}, token, method='PATCH')
    call('/subscriptions/' + sid, {'status': 'ACTIVE'}, token, method='PATCH', expected=409)
    check('Final cancellation', 409)
    evidence['timestamp'] = time.time()
    (OUT / 'functional.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding='utf8')


if __name__ == '__main__':
    main()
