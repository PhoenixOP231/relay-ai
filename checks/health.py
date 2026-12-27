import http.client
import json
import os

connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=4)
connection.request(
    "GET",
    "/healthz",
    headers={
        "Host": os.getenv("ALLOWED_HOSTS", "localhost").split(",")[0],
        "X-Forwarded-Proto": "https",
    },
)
response = connection.getresponse()
if response.status != 200 or not json.load(response)["ok"]:
    raise SystemExit(1)
