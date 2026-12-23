# -*- coding: utf-8 -*-
"""通过 Jupyter API 在远端执行命令，诊断 ComfyUI 进程状态。"""
import sys, json, urllib.request, urllib.parse, ssl, time

ctx = ssl.create_default_context()
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE

IID = '1o28zwtvwg1i88ct'
BASE = 'https://%s-8888.container.x-gpu.com' % IID
TOK = 'fzis25xbnet1388rmkg4d1fax8e31kwx'


def jget(path):
    u = BASE + '/api/contents' + path + '?token=' + TOK
    req = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
        return json.loads(r.read().decode('utf-8', 'replace'))


def jput(path, model, content, fmt='text'):
    u = BASE + '/api/contents' + path + '?token=' + TOK
    body = json.dumps({'type': 'file', 'format': fmt, 'content': content}).encode()
    req = urllib.request.Request(u, data=body, method='PUT',
                                 headers={'Content-Type': 'application/json',
                                          'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
        return json.loads(r.read().decode('utf-8', 'replace'))


def run_shell(cmd, wait=25):
    """建一个 .ipynb 执行 shell，读输出。"""
    import uuid
    nbname = 'diag_%s.ipynb' % uuid.uuid4().hex[:8]
    nb = {
        'cells': [{
            'cell_type': 'code',
            'execution_count': None,
            'metadata': {},
            'outputs': [],
            'source': ['import subprocess\n',
                       'print(subprocess.run(%r, shell=True, capture_output=True, text=True).stdout)\n'
                       'print(subprocess.run(%r, shell=True, capture_output=True, text=True).stderr)\n'
                       % (cmd, cmd)],
        }],
        'metadata': {'kernelspec': {'display_name': 'Python 3', 'language': 'python',
                                    'name': 'python3'}},
        'nbformat': 4,
        'nbformat_minor': 5,
    }
    jput('/' + nbname, 'json', nb, fmt='json')
    # 通过 nbconvert 执行
    return nbname


print('=== 尝试用 Jupyter 的 terminals API ===')
try:
    u = BASE + '/api/terminals?token=' + TOK
    req = urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
        print('terminals:', r.read().decode()[:200])
except Exception as e:
    print('terminals ERR:', str(e)[:120])

print()
print('=== 列出 /root 找 ComfyUI 目录 ===')
try:
    j = jget('/root')
    for it in (j.get('content') or []):
        print('  ', it.get('name'), it.get('type'))
except Exception as e:
    print('ERR', str(e)[:100])
