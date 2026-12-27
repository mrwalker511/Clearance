"""The client, tested against a small fake server on this machine."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from clearance.extract import config
from clearance.extract.llm import FIELDS, ask_model
from clearance.models import NDA

ANSWER = {"term_months": {"quote": "24 months", "page": 1, "value": 24}}


@pytest.fixture
def server(monkeypatch):
    """Records each request, and replies with `reply` and `status`."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            fake.path = self.path
            fake.body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(fake.status)
            self.end_headers()
            self.wfile.write(json.dumps(fake.reply).encode())

        def log_message(self, *args):
            pass

    fake = HTTPServer(("127.0.0.1", 0), Handler)
    fake.status = 200
    fake.reply = {
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(ANSWER)}}]
    }
    threading.Thread(target=fake.serve_forever, args=(0.01,), daemon=True).start()
    monkeypatch.setattr(config, "LLM_URL", f"http://127.0.0.1:{fake.server_port}")
    yield fake
    fake.shutdown()
    fake.server_close()


def test_request_and_answer(server, monkeypatch):
    monkeypatch.setenv("http_proxy", "http://proxy.invalid:1")  # must be ignored
    monkeypatch.setattr(config, "LLM_MODEL", "some-model")
    assert ask_model({1: "a term of 24 months"}, ["Example Corp"]) == ANSWER

    assert server.path == "/v1/chat/completions"
    assert server.body["model"] == "some-model"
    assert server.body["temperature"] == 0
    prompt = server.body["messages"][0]["content"]
    assert "## Page 1\na term of 24 months" in prompt and "Example Corp" in prompt

    schema = server.body["response_format"]["json_schema"]["schema"]
    assert schema["required"] == list(FIELDS)
    for answer in schema["properties"].values():
        assert answer["required"] == ["quote", "page", "value"]


def test_every_field_is_in_the_shared_model():
    extra = {name for name in FIELDS if name not in NDA.model_fields}
    assert extra == {"engagement_name", "engagement_start_date", "engagement_end_date"}


@pytest.mark.parametrize(
    "url", ["https://api.example.com", "http://10.0.0.5:8080", "http://127.0.0.1.example.com"]
)
def test_only_this_machine_is_allowed(monkeypatch, url):
    monkeypatch.setattr(config, "LLM_URL", url)
    with pytest.raises(ValueError, match="must run on this machine"):
        ask_model({1: "text"}, [])


def test_a_cut_off_answer_is_an_error(server):
    server.reply["choices"][0]["finish_reason"] = "length"
    with pytest.raises(RuntimeError, match="stopped early"):
        ask_model({1: "text"}, [])


def test_a_server_error_is_reported(server):
    server.status, server.reply = 400, {"error": "too long"}
    with pytest.raises(RuntimeError, match="400.*too long"):
        ask_model({1: "text"}, [])


def test_server_not_running(server):
    server.shutdown()
    server.server_close()
    with pytest.raises(RuntimeError, match="not running"):
        ask_model({1: "text"}, [])
