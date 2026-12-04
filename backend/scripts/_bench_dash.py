import json, time, urllib.request
BASE='http://127.0.0.1:8000'

def call(method, path, body=None, token=None, timeout=90):
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(BASE+path, data=data, method=method)
    req.add_header('Content-Type','application/json')
    if token: req.add_header('Authorization','Bearer '+token)
    t0=time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        payload=json.loads(r.read().decode() or '{}')
        return r.status, payload, round((time.perf_counter()-t0)*1000)

# wait for server
for i in range(40):
    try:
        urllib.request.urlopen(BASE+'/api/health', timeout=2)
        break
    except Exception:
        time.sleep(1)
else:
    raise SystemExit('server not up')

_, d, ms = call('POST','/api/auth/login',{'username':'demo','password':'demo1234'})
print('login', ms, 'ms')
tok=d['access_token']
for path in ['/api/goals','/api/dashboard?goal_id=1']:
    code, p, ms = call('GET', path, token=tok)
    extra=''
    if 'dashboard' in path:
        extra=f" tasks={len(p.get('today_tasks') or [])} coach_len={len(p.get('coach_message') or '')}"
    print(code, ms, 'ms', path, extra)
