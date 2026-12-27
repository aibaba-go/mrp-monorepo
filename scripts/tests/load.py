"""Steady requests through the HTTPS entry until stopped: load.py <host> <port> <stop file>.

Reads (GET) and writes (POST; no write endpoint exists yet, so the backend's own 404 is the
right answer). Exits 1 when any request fails or is answered by anyone but the backend."""

import http.client
import json
import os
import ssl
import sys
import threading
import time

HOST, PORT, STOP = sys.argv[1], int(sys.argv[2]), sys.argv[3]
REQUESTS = [("GET", "/api/v1/health/live", 200), ("POST", "/api/v1/nothing", 404)]
counts, failures, lock = {"requests": 0}, [], threading.Lock()


class Entry(http.client.HTTPSConnection):
    """Connects to this computer, whatever the host name resolves to."""

    def connect(self):
        self.host, name = "127.0.0.1", self.host
        http.client.HTTPConnection.connect(self)
        self.host = name
        self.sock = CONTEXT.wrap_socket(self.sock, server_hostname=HOST)


CONTEXT = ssl.create_default_context()
CONTEXT.check_hostname = False
CONTEXT.verify_mode = ssl.CERT_NONE


def client(number: int) -> None:
    connection = Entry(HOST, PORT, timeout=40)
    turn = number
    while not os.path.exists(STOP):
        method, path, expected = REQUESTS[turn % len(REQUESTS)]
        turn += 1
        try:
            connection.request(method, path, headers={"Host": HOST})
            response = connection.getresponse()
            body = response.read()
            if response.status != expected or not isinstance(json.loads(body), dict):
                raise RuntimeError(f"status {response.status}")
        except Exception as error:
            connection.close()
            with lock:
                failures.append(f"{time.strftime('%X')} {method} {path}: {error!r}")
        with lock:
            counts["requests"] += 1
        time.sleep(0.01)


threads = [threading.Thread(target=client, args=(i,)) for i in range(8)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print(f"load: {counts['requests']} requests, {len(failures)} failed")
print("\n".join(failures[:20]))
sys.exit(1 if failures or counts["requests"] < 100 else 0)
