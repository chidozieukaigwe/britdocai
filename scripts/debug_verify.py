import httpx
import time
import json
from pymongo import MongoClient

base = 'http://test-api:8000'
email = 'debug_e2e_' + str(int(time.time())) + '@example.com'
payload = {
    'email': email,
    'password': 'TestPassword123!',
    'full_name': 'Debug User',
    'company': 'Debug Co',
    'role': 'end_user'
}
print('Registering', email)
with httpx.Client(base_url=base, timeout=10.0) as c:
    r = c.post('/api/auth/register', json=payload)
    print('register status', r.status_code)
    try:
        print('register body', r.json())
    except Exception:
        print('register text', r.text[:400])

# Poll MailDev for verification token
maildev = 'http://maildev:1080'
token = None
for _ in range(30):
    try:
        mr = httpx.get(f'{maildev}/email')
        if mr.status_code == 200 and email in mr.text:
            msgs = mr.json()
            for m in msgs:
                content = (m.get('html') or '') + '\n' + (m.get('text') or '')
                if email in content:
                    idx = content.find('token=')
                    if idx != -1:
                        candidate = content[idx+6:idx+6+400]
                        # strip common delimiters
                        for sep in ['"', "'", '\n', ' ']:
                            if sep in candidate:
                                candidate = candidate.split(sep)[0]
                        token = candidate
                        break
            if token:
                break
    except Exception:
        pass
    time.sleep(1)

print('extracted token', token)

if token:
    try:
        r = httpx.post(f'{base}/api/auth/verify-email', json={'token': token}, timeout=10.0)
        print('verify POST', r.status_code)
        try:
            print('verify body', r.json())
        except Exception:
            print('verify text', r.text[:400])
    except Exception as e:
        print('verify POST error', e)

# Inspect DB
try:
    client = MongoClient('mongodb://test-mongodb:27017', serverSelectionTimeoutMS=5000)
    db = client['ocr_test']
    tokens = list(db.email_verification_tokens.find({'email': email}))
    users = list(db.users.find({'email': email}))
    def clean(doc):
        return {k: (str(v) if k == '_id' else (v.isoformat() if hasattr(v,'isoformat') else v)) for k, v in doc.items()}
    print('TOKENS', json.dumps([clean(t) for t in tokens], default=str))
    print('USERS', json.dumps([clean(u) for u in users], default=str))
except Exception as e:
    print('DB ERROR', e)
