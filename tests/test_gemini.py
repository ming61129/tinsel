import copy, json, os, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import server as app

class MockGateway(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data, code=200):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        t = self.server.test
        t.calls.append(("GET", self.path, {k.lower(): v for k, v in self.headers.items()}, None))
        if self.path != "/gateway/list":
            return self.reply({"error": "not found"}, 404)
        connections = []
        for provider in t.providers:
            base = f"{t.base}/gateway/{provider}/test"
            suffix = t.snippet if provider == "gemini" else "/v1/chat/completions"
            connections.append({"provider": provider, "gateway_base_url": base,
                                "usage_snippet": f'curl -X POST "{base}{suffix}"' if suffix is not None else ""})
        self.reply({"connections": connections})

    def do_POST(self):
        t = self.server.test
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        t.calls.append(("POST", self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        if self.path not in t.allowed:
            return self.reply({"error": "not found"}, t.missing_code)
        if t.outage:
            return self.reply({"error": "unavailable"}, 503)
        if t.malformed:
            return self.reply({"promptFeedback": {"blockReason": "OTHER"}})
        if self.path.endswith(":generateContent"):
            # Native flow is driven by the number of model turns already present.
            turns = sum(1 for c in body["contents"] if c["role"] == "model"
                        and any("functionCall" in p for p in c["parts"]))
            if turns == 0:
                parts = [
                    {"text": "private reasoning", "thought": True},
                    {"functionCall": {"id": "inspect-1", "name": "inspect_calendar"},
                     "thoughtSignature": "signature-1"},
                    {"functionCall": {"name": "unknown_tool"}}
                ]
                return self.reply({"candidates": [{"content": {"role": "model", "parts": parts}}]})
            if turns == 1:
                parts = [{"functionCall": {"name": "preview_changes", "args": {
                    "operations": [{"op": "block", "title": "Dentist", "day": 0,
                                    "start": "09:00", "end": "12:00"}]}}}]
                return self.reply({"candidates": [{"content": {"role": "model", "parts": parts}}]})
            return self.reply({"candidates": [{"content": {"role": "model", "parts": [
                {"text": "Review both schedules."}]}}]})
        last = body["messages"][-1]
        if last["role"] == "tool":
            return self.reply({"choices": [{"message": {"role": "assistant", "content": "Review both schedules."}}]})
        if last["content"] == "Hello":
            return self.reply({"choices": [{"message": {"role": "assistant",
                                "content": [{"type": "text", "text": "Hello there."}]}}]})
        return self.reply({"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
            {"id": "call_1", "type": "function",
             "extra_content": {"google": {"thought_signature": "signature-openai"}},
             "function": {"name": "preview_changes", "arguments": json.dumps({"operations": [
                 {"op": "block", "title": "Dentist", "day": 0, "start": "09:00", "end": "12:00"}]})}}
        ]}}]})

COMPAT = "/gateway/gemini/test/v1beta/openai/chat/completions"
NATIVE = "/gateway/gemini/test/v1beta/models/gemini-3.1-flash-lite:generateContent"
OPENROUTER = "/gateway/openrouter/test/v1/chat/completions"

class GeminiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), MockGateway)
        self.server.test = self
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.env = patch.dict(os.environ, {
            "TINSEL_MODE": "live", "SPRITES_GATEWAY": self.base + "/gateway",
            "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"
        }, clear=True)
        self.env.start()
        self.db = patch.object(app, "DB_PATH", str(Path(self.tmp.name) / "test.sqlite3"))
        self.db.start()
        app.CACHE.update(at=0, connections={})
        self.providers = ["gemini"]
        self.snippet = "/v1beta/openai/chat/completions"
        self.allowed = {COMPAT}
        self.missing_code = 404
        self.calls = []
        self.outage = False
        self.malformed = False
        self.original = app.fresh()
        with app.LOCK:
            app.save("session", copy.deepcopy(self.original))

    def tearDown(self):
        self.db.stop()
        self.env.stop()
        app.CACHE.update(at=0, connections={})
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def posts(self):
        return [c for c in self.calls if c[0] == "POST"]

    def assert_no_keys(self):
        for call in self.calls:
            self.assertFalse({"authorization", "x-goog-api-key", "x-api-key"} & set(call[2]))
            self.assertNotIn("key=", call[1])

    def test_gemini_preferred_and_compatible_tools(self):
        self.providers = ["openrouter", "gemini", "github"]
        self.allowed = {COMPAT, OPENROUTER}
        st = app.status()
        self.assertEqual(st["engine"], "gemini")
        self.assertEqual(st["model"], "gemini-3.1-flash-lite")
        self.assertIn("gemini", st["connectors"])
        result = app.chat("session", "The dentist took my Monday morning")
        self.assertIsNotNone(result["proposal"])
        self.assertEqual(result["state"]["chat"][-1]["engine"], "gemini")
        self.assertEqual([c[1] for c in self.posts()], [COMPAT, COMPAT])
        first, second = [c[3] for c in self.posts()]
        self.assertEqual(first["model"], "gemini-3.1-flash-lite")
        self.assertNotIn("temperature", first)
        self.assertEqual(first["tools"][0]["function"]["name"], "inspect_calendar")
        tool_call = next(m for m in second["messages"] if m.get("tool_calls"))["tool_calls"][0]
        self.assertEqual(tool_call["extra_content"]["google"]["thought_signature"], "signature-openai")
        self.assertEqual(app.load("session")["plan"], self.original["plan"])
        self.assert_no_keys()

    def test_openrouter_fallback(self):
        self.providers = ["openrouter"]
        self.allowed = {OPENROUTER}
        st = app.status()
        self.assertEqual((st["engine"], st["model"]), ("openrouter", "openai/gpt-4o-mini"))
        result = app.chat("session", "The dentist took my Monday morning")
        self.assertEqual(result["state"]["chat"][-1]["engine"], "openrouter")
        self.assertEqual(self.posts()[0][3]["model"], "openai/gpt-4o-mini")

    def native_flow(self, model="gemini-3.1-flash-lite"):
        self.snippet = "/v1beta/models/gemini-3.1-flash-lite:generateContent"
        path = f"/gateway/gemini/test/v1beta/models/{model}:generateContent"
        self.allowed = {path}
        return path

    def test_native_function_calling_and_history(self):
        path = self.native_flow()
        session = app.load("session")
        session["chat"] = [
            {"role": "assistant", "content": "Previous answer", "engine": "gemini"},
            {"role": "user", "content": "Earlier question"},
            {"role": "assistant", "content": "Earlier answer", "engine": "gemini"}
        ]
        app.save("session", session)
        result = app.chat("session", "The dentist took my Monday morning")
        self.assertIsNotNone(result["proposal"])
        self.assertTrue(result["state"]["chat"][-1]["content"].startswith("I prepared two possible schedules."))
        self.assertIn("Keep as much as possible", result["state"]["chat"][-1]["content"])
        self.assertEqual([c[1] for c in self.posts()], [path, path, path])
        first, second, third = [c[3] for c in self.posts()]
        self.assertIn("You are Tinsel", first["systemInstruction"]["parts"][0]["text"])
        self.assertEqual(first["contents"][0]["role"], "user")
        declarations = first["tools"][0]["functionDeclarations"]
        self.assertEqual([d["name"] for d in declarations], ["inspect_calendar", "preview_changes"])
        self.assertNotIn("parameters", declarations[0])
        self.assertNotIn("additionalProperties", json.dumps(declarations))
        self.assertNotIn("messages", first)

        signed = [p for c in second["contents"] for p in c["parts"] if p.get("thoughtSignature")]
        self.assertEqual(signed[0]["thoughtSignature"], "signature-1")
        responses = [p["functionResponse"] for c in second["contents"] for p in c["parts"]
                     if "functionResponse" in p]
        self.assertEqual(responses[0]["id"], "inspect-1")
        self.assertEqual(responses[0]["name"], "inspect_calendar")
        self.assertIn("items", responses[0]["response"])
        self.assertEqual(responses[1]["name"], "unknown_tool")
        self.assertNotIn("id", responses[1])
        self.assertIn("error", responses[1]["response"])
        preview = [p["functionResponse"] for c in third["contents"] for p in c["parts"]
                   if "functionResponse" in p][-1]
        self.assertEqual(preview["name"], "preview_changes")
        self.assertIn("alternatives", preview["response"])
        self.assertEqual(app.load("session")["plan"], self.original["plan"])
        self.assert_no_keys()

    def test_model_and_path_overrides(self):
        os.environ["TINSEL_MODEL"] = "gemini-3.5-flash-lite"
        path = self.native_flow("gemini-3.5-flash-lite")
        self.assertEqual(app.status()["model"], "gemini-3.5-flash-lite")
        app.chat("session", "The dentist took my Monday morning")
        self.assertEqual(self.posts()[0][1], path)

        self.calls.clear()
        os.environ["SPRITES_GEMINI_CHAT_PATH"] = "/custom/{model}"
        self.allowed = {"/gateway/gemini/test/custom/gemini-3.5-flash-lite"}
        app.chat("session", "The dentist took my Monday morning")
        self.assertEqual(self.posts()[0][1], "/gateway/gemini/test/custom/gemini-3.5-flash-lite")
        self.assertEqual(self.posts()[0][3]["model"], "gemini-3.5-flash-lite")

    def test_snippet_selection_and_default_fallback(self):
        base = self.base + "/gateway/gemini/test"
        both = {"base": base, "snippet":
                f'{base}/v1beta/models/gemini-3.1-flash-lite:generateContent\n{base}/v1beta/openai/'}
        self.assertEqual(app.gemini_paths(both), [
            "/v1beta/openai/chat/completions",
            "/v1beta/models/gemini-3.1-flash-lite:generateContent"])
        stream = {"base": base, "snippet":
                  f'{base}/v1beta/models/{{model}}:streamGenerateContent?alt=sse'}
        self.assertEqual(app.gemini_paths(stream), ["/v1beta/models/gemini-3.1-flash-lite:generateContent"])

        self.snippet = None
        self.allowed = {NATIVE}
        self.missing_code = 403
        result = app.chat("session", "The dentist took my Monday morning")
        self.assertEqual(result["state"]["chat"][-1]["engine"], "gemini")
        self.assertEqual([c[1] for c in self.posts()], [COMPAT, NATIVE, NATIVE, NATIVE])

    def test_default_compatible_path_and_document_import(self):
        self.snippet = None
        hello = app.chat("session", "Hello")
        self.assertEqual(hello["state"]["chat"][-1]["content"], "Hello there.")
        self.assertEqual(self.posts()[0][1], COMPAT)
        imported = app.import_document("session", {"text": "I have a dentist appointment on Monday morning."})
        self.assertIsNotNone(imported["proposal"])
        self.assertEqual(imported["state"]["chat"][-1]["engine"], "gemini")

    def test_failures_and_offline_planner(self):
        self.outage = True
        with self.assertRaises(app.ConnectorError):
            app.chat("session", "Block Monday 09:00-12:00 for travel")
        os.environ["TINSEL_MODE"] = "auto"
        result = app.chat("session", "Block Monday 09:00-12:00 for travel")
        self.assertEqual(result["state"]["chat"][-1]["engine"], "offline")

        self.outage = False
        self.malformed = True
        self.native_flow()
        app.CACHE.update(at=0, connections={})
        result = app.chat("session", "Block Monday 09:00-12:00 for travel")
        self.assertEqual(result["state"]["chat"][-1]["engine"], "offline")

        os.environ["TINSEL_MODE"] = "offline"
        self.calls.clear()
        self.assertEqual(app.status()["engine"], "offline")
        result = app.chat("session", "Block Monday 09:00-12:00 for travel")
        self.assertEqual(result["state"]["chat"][-1]["engine"], "offline")
        self.assertIsNotNone(result["proposal"])
        self.assertEqual(self.calls, [])

    def test_missing_connector(self):
        self.providers = []
        with self.assertRaisesRegex(app.Problem, "Google Gemini connector is not available"):
            app.chat("session", "Hello")

if __name__ == "__main__":
    unittest.main(verbosity=2)
