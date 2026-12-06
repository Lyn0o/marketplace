"""Authenticated service calls with propagated trace context."""
import time
import jwt
import httpx
from shared.security import SECRET, ISSUER, AUDIENCE
from shared.telemetry import propagation


def headers():
    now = int(time.time())
    token = jwt.encode(dict(sub='subscription-worker', role='admin', iat=now,
                            exp=now + 60, iss=ISSUER, aud=AUDIENCE), SECRET, algorithm='HS256')
    result = {'Authorization': 'Bearer ' + token}
    propagation.inject(result)
    return result


async def call(method, url, body=None):
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.request(method, url, json=body, headers=headers())
        response.raise_for_status()
        return response.json()
