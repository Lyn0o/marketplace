"""Restart recovery and automatic due-date scheduling on the local demo stack."""
import json
import subprocess
import time
from pathlib import Path
from check_subscription import account, call, wait_cycle


def compose(*args):
    subprocess.run(['docker', 'compose', *args], check=True, capture_output=True)


def main():
    user, token = account()
    body = dict(productId=103, quantity=1, intervalDays=7, address='Томск, проверка восстановления, дом 2')
    try:
        compose('stop', 'payment')
        s = call('/subscriptions/', body, token, expected=201)
        time.sleep(2)
        before = call('/subscriptions/' + s['id'], token=token)
        compose('restart', 'subscription')
        compose('start', 'payment')
        state, seconds = wait_cycle(s['id'], token, 1, 'COMPLETED', timeout=100)
        assert len(state['cycles']) == 1
        # Move the next due date with an explicit event to exercise the scheduler
        # without waiting seven calendar days. This is a local test fixture.
        script = "from subscription_service.store import connect,append; import time; db=connect(); db.execute('BEGIN IMMEDIATE'); append(db, %r, 'TestDueDateAdvanced', {'nextAt':time.time()}); db.commit()" % s['id']
        compose('exec', '-T', 'subscription', 'python', '-c', script)
        state, automatic_seconds = wait_cycle(s['id'], token, 2, 'COMPLETED', timeout=100)
        call('/subscriptions/' + s['id'], {'status': 'PAUSED'}, token, method='PATCH')
        result = dict(passed=True, beforeRestart=before['cycles'], afterRestart=state['cycles'],
                      recoverySeconds=seconds, scheduledCycleSeconds=automatic_seconds,
                      time=time.time(), fixture='TestDueDateAdvanced event moves nextAt to now')
        Path('reports/course/recovery.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')
        print('RECOVERY AND AUTOMATIC SCHEDULER PASS', flush=True)
    finally:
        compose('start', 'payment', 'subscription')


if __name__ == '__main__':
    main()
