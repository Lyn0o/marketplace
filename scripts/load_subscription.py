"""Measured load, stress, spike and short soak profiles against public REST."""
import asyncio
import json
import math
import platform
import time
import uuid
from collections import Counter
from pathlib import Path
import httpx

BASE = 'http://127.0.0.1:18080'
OUT = Path('reports/course')
PROFILES = {'load': [(5, 20)], 'stress': [(10, 10), (40, 10), (100, 10)],
            'spike': [(2, 8), (120, 10), (2, 12)], 'soak': [(8, 45)]}


def percentile(values, ratio):
    values = sorted(values)
    return round(values[max(0, math.ceil(len(values) * ratio) - 1)], 2) if values else 0


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    credentials = dict(email='load-' + uuid.uuid4().hex[:12] + '@example.test', password='Course-load-password')
    async with httpx.AsyncClient(base_url=BASE, timeout=30, limits=httpx.Limits(max_connections=150)) as client:
        response = await client.post('/auth/register', json=credentials)
        response.raise_for_status()
        response = await client.post('/auth/login', json=credentials)
        response.raise_for_status()
        client.headers['Authorization'] = 'Bearer ' + response.json()['access_token']
        body = dict(productId=102, quantity=1, intervalDays=30, address='Томск, нагрузочный стенд, дом 1')
        results = {'host': platform.platform(), 'time': time.time(),
                   'workload': 'Closed loop, one shared test user, 90% GET catalog/subscriptions/delivery and up to 20 POST subscriptions per profile; 50ms think time',
                   'thresholds': {'http_p95_ms': 2000, 'error_rate': .01}, 'profiles': {}}
        for name, stages in PROFILES.items():
            samples, created = [], []
            started = time.perf_counter()
            counters = {'requests': 0, 'writes': 0}

            async def vu(until, stage_number):
                while time.perf_counter() < until:
                    counters['requests'] += 1
                    number = counters['requests']
                    writing = number % 10 == 0 and counters['writes'] < 20
                    if writing:
                        counters['writes'] += 1
                    path = '/subscriptions/' if writing else ['/catalog/store', '/subscriptions/', '/delivery/'][number % 3]
                    start = time.perf_counter()
                    try:
                        response = await client.request('POST' if writing else 'GET', path, json=body if writing else None)
                        status = response.status_code
                        if writing and status == 201:
                            created.append(response.json()['id'])
                    except httpx.HTTPError:
                        status = 0
                    samples.append(dict(second=round(time.perf_counter() - started, 3),
                                        milliseconds=(time.perf_counter() - start) * 1000,
                                        status=status, stage=stage_number, method='POST' if writing else 'GET'))
                    await asyncio.sleep(.05)

            for stage_number, (users, seconds) in enumerate(stages):
                deadline = time.perf_counter() + seconds
                await asyncio.gather(*(vu(deadline, stage_number) for _ in range(users)))
            elapsed = time.perf_counter() - started
            milliseconds = [s['milliseconds'] for s in samples]
            errors = sum(s['status'] not in (200, 201) for s in samples)
            # Settle every created subscription, and pause it to avoid future test renewals.
            settled = {}
            for _ in range(120):
                for sid in created:
                    if sid in settled:
                        continue
                    response = await client.get('/subscriptions/' + sid)
                    if response.status_code == 200:
                        cycles = response.json()['cycles']
                        if cycles and cycles[-1]['stage'] in ('COMPLETED', 'COMPENSATED'):
                            settled[sid] = cycles[-1]['stage']
                if len(settled) == len(created):
                    break
                await asyncio.sleep(1)
            for sid in created:
                await client.patch('/subscriptions/' + sid, json={'status': 'PAUSED'})
            summary = dict(stages=stages, requests=len(samples), durationSeconds=round(elapsed, 2),
                           requestsPerSecond=round(len(samples) / elapsed, 2), errors=errors,
                           errorRate=round(errors / len(samples), 4), p50=percentile(milliseconds,.5),
                           p95=percentile(milliseconds,.95), p99=percentile(milliseconds,.99),
                           maxMs=round(max(milliseconds), 2), statusCounts=dict(Counter(s['status'] for s in samples)),
                           subscriptionsCreated=len(created), cyclesCompleted=sum(s == 'COMPLETED' for s in settled.values()),
                           cyclesCompensated=sum(s == 'COMPENSATED' for s in settled.values()),
                           pending=len(created)-len(settled))
            summary['thresholdsPassed'] = summary['p95'] < 2000 and summary['errorRate'] < .01
            results['profiles'][name] = summary
            (OUT / ('samples-' + name + '.json')).write_text(json.dumps(samples), encoding='utf8')
            (OUT / 'load-results.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf8')
            print(name, json.dumps(summary), flush=True)


if __name__ == '__main__':
    asyncio.run(main())
