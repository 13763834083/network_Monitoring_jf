import requests

DAEMON_URL = "http://127.0.0.1:9998"
TIMEOUT = 5


def _post(path):
    try:
        r = requests.post(f"{DAEMON_URL}{path}", timeout=TIMEOUT)
        return r.json()
    except requests.exceptions.RequestException:
        return None


def _get(path):
    try:
        r = requests.get(f"{DAEMON_URL}{path}", timeout=TIMEOUT)
        return r.json()
    except requests.exceptions.RequestException:
        return None


def status():
    return _get("/status")


def start():
    return _post("/capture/start")


def stop():
    return _post("/capture/stop")


def is_alive():
    try:
        r = requests.get(f"{DAEMON_URL}/health", timeout=2)
        return r.status_code == 200
    except requests.exceptions.RequestException:
        return False
