import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from http.client import HTTPResponse

from .streaming import stream_turn, Problem


def event(body):
    return b"data: " + json.dumps(body,ensure_ascii=False).encode() + b"\r\n\r\n"


def chunk(text):
    return event({"choices":[{"delta":{"content":text}}]})


class Wire:
    def __init__(self, payload):
        self.payload = payload

    def makefile(self, *args):
        return io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\n\r\n" + self.payload)


class StreamTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.secret = "sample-never-show-gateway-key"
        self.config = {"gateway":{"bind":"loopback","port":18799,"auth":{"token":self.secret},
                       "http":{"endpoints":{"chatCompletions":{"enabled":True}}}},
                       "agents":{"entries":{"editor":{}}}}
        self.progress = []

    def receive(self, payload, stop=False):
        (self.folder / "openclaw.json").write_text(json.dumps(self.config))
        response = HTTPResponse(Wire(payload))
        response.begin()
        with patch("backend.streaming.HTTPConnection") as connect:
            conn = connect.return_value
            conn.getresponse.return_value = response
            try:
                result = stream_turn(self.folder, "editor", "질문", "session-test", lambda:stop, self.progress.append)
                connect.assert_called_once_with("127.0.0.1", 18799, timeout=330)
                request = json.loads(conn.request.call_args.kwargs["body"])
                self.assertEqual(request["model"], "openclaw/editor")
                self.assertTrue(request["stream"])
                self.assertEqual(request["user"], "session-test")
                self.assertTrue(conn.close.called)
                return result
            finally:
                self.assertLessEqual(conn.request.call_count, 1)
                response.close()

    def test_chunks_usage_and_redaction(self):
        data = b": ping\n\n" + chunk("검토 시작 "+self.secret[:12]) + chunk(self.secret[12:]+" 완료")
        data += event({"choices":[],"usage":{"prompt_tokens":4,"completion_tokens":2,"total_tokens":6}})
        step = self.receive(data+b"data: [DONE]\n\n")
        self.assertEqual(self.progress, ["검토 시작 "])
        self.assertEqual(step["output"], "검토 시작 [redacted] 완료")
        self.assertEqual(step["usage"], {"input":4,"output":2,"total":6})

    def test_incomplete_or_failed_output_is_not_a_checkpoint(self):
        for end in (b"", event({"error":{"message":self.secret}})+b"data: [DONE]\n\n",
                    b"data: {\n\n", event({"choices":[{"finish_reason":"length"}]})):
            with self.assertRaises(Problem) as caught:
                self.receive(chunk("임시 결과 ")+end)
            self.assertNotIn(self.secret, str(caught.exception))

    def test_cancel_and_invalid_bind(self):
        with self.assertRaises(Problem):
            self.receive(b"", True)
        self.config["gateway"]["bind"] = "lan"
        with self.assertRaises(Problem):
            self.receive(b"")
