"""One-shot resume transport and bounded, read-only reconciliation."""
import asyncio
import json
import time

REQUEST_TIMEOUT = 60
VERIFY_TIMEOUT = 60
POLL_INTERVAL = 2
# Guard must not expire while a legitimate request/verification is pending.
GUARD_TIMEOUT = REQUEST_TIMEOUT + VERIFY_TIMEOUT + 15


def clean(value, secret=''):
    text = str(value)
    if secret:
        text = text.replace(secret, '[REDACTED]')
    return text[:2000]


def exception_detail(exc, secret=''):
    chain = []
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        chain.append({'type': f'{type(exc).__module__}.{type(exc).__qualname__}',
                      'message': clean(str(exc), secret), 'repr': clean(repr(exc), secret)})
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return chain


async def request(session, url, key, timeout=REQUEST_TIMEOUT):
    """Exactly one POST, never retry; distinguish rejection from uncertainty."""
    report = {'endpoint': '/printer/print/resume', 'timeout_s': timeout, 'outcome': 'uncertain'}
    started = time.monotonic()
    try:
        async with session.post(url, headers={'X-Api-Key': key}, timeout=timeout, allow_redirects=False) as response:
            report['http_status'] = response.status
            body = await response.text()
            report['body'] = clean(body, key)
            if not 200 <= response.status < 300:
                report['outcome'] = 'rejected' if 400 <= response.status < 500 and response.status != 408 else 'uncertain'
            else:
                try:
                    payload = json.loads(body)
                    if isinstance(payload, dict) and 'error' in payload:
                        report['outcome'] = 'rejected'
                    elif isinstance(payload, dict) and payload.get('result') == 'ok':
                        report['outcome'] = 'acknowledged'
                except (ValueError, TypeError) as exc:
                    report['exception'] = exception_detail(exc, key)
    except Exception as exc:
        report['exception'] = exception_detail(exc, key)
        report['outcome'] = 'timeout' if isinstance(exc, TimeoutError) else 'uncertain'
    report['elapsed_s'] = round(time.monotonic() - started, 3)
    return report


async def verify(observe, original, secret='', timeout=VERIFY_TIMEOUT, interval=POLL_INTERVAL):
    """Read-only verification, requiring the same job AND filename."""
    deadline = time.monotonic() + timeout
    observations = []
    while time.monotonic() < deadline:
        try:
            current = await asyncio.wait_for(observe(), timeout=min(8, max(.001, deadline-time.monotonic())))
            snapshot = {k: current.get(k) for k in ('online','job','filename','state','pause','message')}
            if snapshot.get('message') is not None:
                snapshot['message'] = clean(snapshot['message'], secret)
            observations.append(snapshot)
            if current.get('online'):
                if current.get('job') != original.get('job') or current.get('filename') != original.get('filename'):
                    return {'outcome':'job_changed','observations':observations}
                state = current.get('state')
                if state == 'printing':
                    return {'outcome':'printing','observations':observations}
                if state != 'paused' or current.get('pause') != original.get('pause'):
                    return {'outcome':'state_changed','observations':observations}
        except Exception as exc:
            observations.append({'exception':exception_detail(exc, secret)})
        remaining = deadline-time.monotonic()
        if remaining > 0:
            await asyncio.sleep(min(interval, remaining))
    return {'outcome':'unconfirmed','observations':observations}
