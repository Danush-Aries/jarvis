"""Offline API contract and provider fallback checks."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from jarvis.agents.registry import AGENTS
from jarvis.core.capabilities import CapabilityReport
from jarvis.core.config import Settings
from jarvis.core.context import RequestContext, Response
from jarvis.interfaces.web.server import build_app
from jarvis.providers import keychain
from jarvis.providers.router import NoUsableModelError, Router


class WebTests(unittest.TestCase):
    def test_dashboard_schema_validation_and_dispatch(self):
        kernel = AsyncMock()
        kernel.handle.return_value = Response(text="done")
        with patch("jarvis.core.kernel.Kernel.create", return_value=kernel), TestClient(build_app()) as client:
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/static/index.html").status_code, 200)
            schema = client.get("/openapi.json").json()
            self.assertIn("requestBody", schema["paths"]["/api/ask"]["post"])
            self.assertEqual(client.post("/api/ask", json={}).status_code, 422)
            kernel.handle.assert_not_called()
            result = client.post("/api/ask", json={"text": "hello", "session_id": "test"})
            self.assertEqual(result.json()["text"], "done")
            self.assertEqual(kernel.handle.await_args.args[0].session_id, "test")
        kernel.close.assert_awaited_once()


class RouterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.settings = Settings(raw={"providers": {"tiers": {"chat": ["gpt-4o"]}}})

    def test_ollama_tags(self):
        caps = CapabilityReport(ollama=True, ollama_models=["llama3.1:latest", "qwen:7b"])
        self.assertTrue(keychain.is_usable("ollama/llama3.1", caps))
        self.assertTrue(keychain.is_usable("ollama/qwen:7b", caps))
        self.assertFalse(keychain.is_usable("ollama/qwen:14b", caps))

    def test_unreachable_ollama_is_not_a_provider(self):
        import httpx

        from jarvis.core.capabilities import probe

        with (patch("httpx.get", side_effect=httpx.ConnectError("offline")),
              patch("shutil.which", return_value="/bin/ollama")):
            self.assertFalse(probe().ollama)

    async def test_cli_failure_falls_back(self):
        self.settings.tiers["chat"] = ["claude-code/sonnet", "gpt-4o"]
        caps = CapabilityReport(claude_code=True, providers=["openai"])
        reply = SimpleNamespace(choices=[SimpleNamespace(message={"content": "ok"})])
        sdk = SimpleNamespace(acompletion=AsyncMock(return_value=reply))
        with (patch.dict(sys.modules, {"litellm": sdk}),
              patch("jarvis.providers.claude_code.acomplete", side_effect=RuntimeError("offline"))):
            result = await Router(self.settings, caps).complete([])
        self.assertEqual(result["model"], "gpt-4o")

    async def test_rate_limit_retries_locally(self):
        caps = CapabilityReport(providers=["openai"], ollama=True, ollama_models=["llama3.1"])
        reply = SimpleNamespace(choices=[SimpleNamespace(message={"content": "local"})])
        sdk = SimpleNamespace(acompletion=AsyncMock(side_effect=[RuntimeError("429"), reply]))
        with patch.dict(sys.modules, {"litellm": sdk}):
            result = await Router(self.settings, caps).complete([{"role": "user", "content": "hi"}])
        self.assertEqual(result["content"], "local")
        self.assertEqual([c.kwargs["model"] for c in sdk.acompletion.await_args_list],
                         ["gpt-4o", "ollama/llama3.1"])

    async def test_missing_provider_and_final_error(self):
        sdk = SimpleNamespace(acompletion=AsyncMock(side_effect=RuntimeError("private detail")))
        with patch.dict(sys.modules, {"litellm": sdk}):
            with self.assertRaises(NoUsableModelError):
                await Router(self.settings, CapabilityReport()).complete([])
            sdk.acompletion.assert_not_called()
            with self.assertRaises(NoUsableModelError) as caught:
                await Router(self.settings, CapabilityReport(providers=["openai"])).complete([])
            self.assertNotIn("private detail", str(caught.exception))


class GateTests(unittest.IsolatedAsyncioTestCase):
    def test_send_gate_in_autonomous_mode(self):
        settings = Settings(raw={"autonomy": {"approval_required_for": ["net.send"]}})
        ctx = RequestContext(text="test", autonomous=True)
        for name in ("net.send", "http.post"):
            allowed, _ = AGENTS["chat"]._gate_allows(settings, ctx, name, {})
            self.assertFalse(allowed)

    async def test_approval_mode_does_not_auto_delegate(self):
        ctx = RequestContext(text="test", autonomous=False)
        with (patch("jarvis.providers.claude_code.available", return_value=True),
              patch("jarvis.providers.claude_code.adelegate") as delegate):
            await AGENTS["chat"]._delegate_fallback(ctx, Settings(), Response())
            delegate.assert_not_awaited()
