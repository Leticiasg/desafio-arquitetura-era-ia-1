"""Sobe o LiteLLM Proxy e cria as chaves virtuais do .env, para que nada dependa de passo manual.

O container só é considerado saudável depois que as chaves existem (arquivo READY).
Rodar de novo com o mesmo banco não duplica chaves: as que já existem são mantidas.
"""
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:4000"
READY = "/tmp/gateway-ready"
MASTER = os.environ["LITELLM_MASTER_KEY"]
# alias da chave -> (variável de ambiente com o valor, limites da chave). Governança no ADR 0005.
KEYS = {
    "helpdesk-app": ("GATEWAY_APP_KEY", {}),
    "demo-orcamento": ("GATEWAY_BUDGET_KEY", {"max_budget": 0.0001}),
    "demo-limite": ("GATEWAY_RPM_KEY", {"rpm_limit": 1}),
}


def request(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {MASTER}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return None


def wait_until_alive(proxy, limit_s=300):
    deadline = time.monotonic() + limit_s
    while time.monotonic() < deadline:
        if proxy.poll() is not None:
            sys.exit(f"o LiteLLM terminou durante a subida (código {proxy.returncode})")
        if request("GET", "/health/liveliness") == 200:
            return
        time.sleep(2)
    sys.exit("o LiteLLM não respondeu em 300 s")


def ensure_key(alias, value, limits):
    if request("GET", f"/key/info?key={value}") == 200:
        print(f"chave {alias}: já existe", flush=True)
        return
    status = request("POST", "/key/generate", {"key": value, "key_alias": alias, **limits})
    if status != 200:
        sys.exit(f"chave {alias}: /key/generate respondeu {status}")
    print(f"chave {alias}: criada", flush=True)


def main():
    if os.path.exists(READY):
        os.remove(READY)
    proxy = subprocess.Popen(["litellm", "--config", "/gateway/config.yaml", "--port", "4000"])
    signal.signal(signal.SIGTERM, lambda *_: proxy.terminate())
    wait_until_alive(proxy)
    for alias, (env_name, limits) in KEYS.items():
        ensure_key(alias, os.environ[env_name], limits)
    open(READY, "w").close()
    sys.exit(proxy.wait())


if __name__ == "__main__":
    main()
