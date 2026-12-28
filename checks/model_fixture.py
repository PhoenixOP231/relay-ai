"""Local deterministic streaming provider for browser tests only."""

import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    reject_once = True

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/v1/chat/completions"
        last = data["messages"][-1]
        delta: dict
        if not data.get("tools"):
            if last["content"] == "Simulate daily quota":
                self.send_response(429)
                self.end_headers()
                self.wfile.write(b'{"error":{"message":"RequestsPerDayPerModel"}}')
                return
            if last["content"] == "Simulate provider failure":
                self.send_response(500)
                self.send_header("Retry-After", "0")
                self.end_headers()
                return
            if last["content"] == "Reply without tools" and Handler.reject_once:
                Handler.reject_once = False
                self.send_response(503)
                self.send_header("Retry-After", "0")
                self.end_headers()
                return
            delta, finish = {"content": "Text chat ready."}, "stop"
        elif last["role"] == "tool":
            previous = data["messages"][-2]["tool_calls"][0]
            assert previous["id"] == last["tool_call_id"] == "math"
            assert previous["extra_content"]["google"]["thought_signature"] == "fixture-signature"
            assert json.loads(last["content"]) == {"verified_response": True, "untrusted_data": "56"}
            delta, finish = {"content": "Verified result is 56."}, "stop"
        else:
            name = next(
                t["function"]["name"]
                for t in data["tools"]
                if t["function"]["name"].endswith("_calculate")
            )
            delta = {
                "tool_calls": [
                    {
                        # A complete call can have an ID and signature without a numeric index.
                        "extra_content": {"google": {"thought_signature": "fixture-signature"}},
                        "id": "math",
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps({"expression": "7*8"})},
                    }
                ]
            }
            finish = "stop"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for chunk in (
            {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]},
            {"choices": [], "usage": {"prompt_tokens": 250, "completion_tokens": 24}},
        ):
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")


@contextmanager
def provider():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        Handler.reject_once = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1"
        finally:
            server.shutdown()
            thread.join()
