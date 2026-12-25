"""Read-only execution history through the in-process MCP dispatcher."""
import json
import unittest
from unittest.mock import Mock

from agent_tools import respond


class ExecutionMCP(unittest.TestCase):
    def setUp(self):
        self.service = Mock()
        self.args = {"kind": "simulation", "id": "ab" * 16}

    def call(self, args):
        params = {"name": "get_execution", "arguments": args}
        return respond(self.service, dict(jsonrpc="2.0", id=1, method="tools/call", params=params),
                       read_only=True)["result"]

    def test_read_only_discovery(self):
        request = dict(jsonrpc="2.0", id=1, method="tools/list")
        tools = respond(self.service, request, read_only=True)["result"]["tools"]
        tool = next(item for item in tools if item["name"] == "get_execution")
        self.assertEqual(tool["annotations"], {"readOnlyHint": True, "openWorldHint": False})
        self.assertEqual(set(tool["inputSchema"]["required"]), {"kind", "id"})
        self.assertFalse(tool["inputSchema"]["additionalProperties"])

    def test_fixed_get_and_incremental_results(self):
        for kind, after, suffix in [("simulation", None, ""), ("job", 0, "/0"), ("job", 8, "/8")]:
            with self.subTest(kind=kind, after=after):
                args = dict(self.args, kind=kind)
                record = dict(args, schema=1, version=3, team=None, status="succeeded",
                              events=[dict(seq=(after or 0) + 1, type="status", status="succeeded",
                                           basis="observed" if kind == "job" else "simulated")])
                self.service.request.return_value = (200, record)
                if after is not None:
                    args["after_seq"] = after
                result = self.call(args)
                self.service.request.assert_called_once_with("GET", f"/api/execution/{kind}/{args['id']}{suffix}", b"")
                self.service.request.reset_mock()
                self.assertFalse(result["isError"])
                self.assertEqual(result["structuredContent"], record)
                self.assertEqual(json.loads(result["content"][0]["text"]), record)

    def test_invalid_arguments_never_reach_service(self):
        for args in [{}, {"kind": "job"}, dict(self.args, kind="../runs"), dict(self.args, id="../"),
                     dict(self.args, id="g" * 32), dict(self.args, id="a" * 32 + "\n"),
                     dict(self.args, raw=True), *(dict(self.args, after_seq=value)
                     for value in [True, -1, 2**53, 1.5, "1", None])]:
            with self.subTest(args=args):
                result = self.call(args)
                self.assertTrue(result["isError"])
                self.assertEqual(result["structuredContent"]["http_status"], 422)
        self.service.request.assert_not_called()

    def test_missing_record_never_falls_back_to_raw_run(self):
        self.service.request.return_value = (404, {"error": "Missing"})
        result = self.call(self.args)
        self.assertTrue(result["isError"])
        self.assertEqual(result["structuredContent"]["http_status"], 404)
        self.service.request.assert_called_once_with("GET", "/api/execution/simulation/" + self.args["id"], b"")
