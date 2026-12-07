"""Reliability and resume tests; all HTTP is mocked."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import requests

import src.llm_client as client
from src.llm_client import LLMError, chat_completion
from src.pipeline import _atomic_text, _config_fingerprint, _input_fingerprint, run_pipeline


class Response:
    def __init__(self, status=200, text="{}", headers=None):
        self.status_code, self.text, self.headers = status, text, headers or {}

    def json(self):
        return {"choices": [{"message": {"content": self.text}}]}


class ClientReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict("os.environ", {"LLM_BASE_URL": "http://example.test/v1", "LLM_MODEL": "m",
                                              "LLM_MAX_ATTEMPTS": "3", "LLM_RETRY_BASE_SECONDS": "2",
                                              "LLM_RETRY_MAX_SECONDS": "8", "LLM_CIRCUIT_FAILURE_THRESHOLD": "5",
                                              "LLM_CIRCUIT_COOLDOWN_SECONDS": "0"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.reset()
        self.addCleanup(self.reset)

    @staticmethod
    def reset():
        client._breaker.state, client._breaker.failures = "closed", 0
        client._breaker.probe_active = False
        client._failures_in_a_row = 0
        client._plain_payload = False

    def test_transport_errors_retry(self):
        for error in (requests.ConnectTimeout, requests.ReadTimeout, requests.ConnectionError):
            self.reset()
            with self.subTest(error=error.__name__), patch("requests.post", side_effect=[error("x"), Response()]) as post, \
                    patch("src.llm_client.time.sleep"):
                self.assertEqual(chat_completion([], "A"), ("{}", "m"))
                self.assertEqual(post.call_count, 2)

    def test_backoff_is_exponential_ceiling_and_jitter_is_bounded(self):
        with patch("src.llm_client.random.uniform", return_value=1.25) as uniform:
            self.assertEqual(client._wait_seconds(None, 1), 1.25)
            uniform.assert_called_with(0.0, 2.0)
            client._wait_seconds(None, 2)
            uniform.assert_called_with(0.0, 4.0)
        for attempt in range(1, 5):
            delay = client._wait_seconds(None, attempt)
            self.assertGreaterEqual(delay, 0)
            self.assertLessEqual(delay, min(8, 2 * 2 ** (attempt - 1)))

    def test_numeric_and_http_date_retry_after(self):
        self.assertEqual(client._retry_after_seconds("7"), 7)
        future = datetime.now(timezone.utc) + timedelta(seconds=30)
        parsed = client._retry_after_seconds(future.strftime("%a, %d %b %Y %H:%M:%S GMT"))
        self.assertGreater(parsed, 25)
        self.assertLessEqual(parsed, 30)

    def test_retry_after_header_is_honored(self):
        with patch("requests.post", side_effect=[Response(429, headers={"Retry-After": "9"}), Response()]), \
                patch("src.llm_client.time.sleep") as sleep:
            chat_completion([])
        self.assertEqual(sleep.call_args_list[0].args[0], 9)

    def test_authentication_failure_is_not_retried(self):
        with patch("requests.post", return_value=Response(401, "bad")) as post:
            with self.assertRaises(LLMError):
                chat_completion([])
        self.assertEqual(post.call_count, 1)

    def test_circuit_opens_then_cooldown_allows_one_probe(self):
        with patch.dict("os.environ", {"LLM_CIRCUIT_FAILURE_THRESHOLD": "2", "LLM_CIRCUIT_COOLDOWN_SECONDS": "10"}):
            client._breaker.failure()
            client._breaker.failure()
            self.assertEqual(client._breaker.state, "open")
            with patch("src.llm_client.time.monotonic", return_value=client._breaker.opened_at + 2):
                with self.assertRaises(LLMError):
                    client._breaker.acquire()
            with patch("src.llm_client.time.monotonic", return_value=client._breaker.opened_at + 11):
                self.assertEqual(client._breaker.acquire(), "half_open")
                with self.assertRaises(LLMError):
                    client._breaker.acquire()
                client._breaker.success()
            self.assertEqual(client._breaker.state, "closed")

    def test_failed_half_open_probe_reopens_breaker(self):
        client._breaker.state, client._breaker.opened_at = "open", 0
        with patch("src.llm_client.time.monotonic", return_value=1000):
            client._breaker.acquire()
            client._breaker.failure()
        self.assertEqual(client._breaker.state, "open")
        self.assertFalse(client._breaker.probe_active)


class PipelineResumeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.data.mkdir()
        app = {"application_id": "A", "applicant": {"name": "Lee", "email": "lee@example.org"},
               "requested_areas": ["WOOD"], "experience": "wood", "project_idea": "shelf"}
        (self.data / "applications.jsonl").write_text(json.dumps(app) + "\n", encoding="utf-8")
        source_areas = Path(__file__).resolve().parents[1] / "data" / "areas.json"
        (self.data / "areas.json").write_text(source_areas.read_text(encoding="utf-8"), encoding="utf-8")
        self.app = app

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def llm_draft(aid="A", model="m"):
        return {"application_id": aid, "tags": [], "summary": "model note", "suggested_areas": [], "evidence": [],
                "questions_for_staff": [], "needs_review": True, "review_reasons": [], "drafted_by": "llm", "model": model}

    def test_resume_reuses_success_and_retry_only_preserves_success(self):
        previous = self.root / "previous"
        previous.mkdir()
        draft = self.llm_draft()
        state = {"version": 1, "applications": {"A": {"input_fingerprint": _input_fingerprint({**self.app, "_line_number": 1}),
                                                           "config_fingerprint": _config_fingerprint(True, "2026-12-01")}}}
        (previous / "drafts.jsonl").write_text(json.dumps(draft) + "\n", encoding="utf-8")
        (previous / ".pipeline_state.json").write_text(json.dumps(state), encoding="utf-8")
        with patch("src.pipeline.draft_application", side_effect=AssertionError("must reuse")):
            stats = run_pipeline(self.data, self.root / "resumed", offline=True, resume_from=previous)
        self.assertEqual(stats["drafted_by"], {"llm": 1})

    def test_retry_fallbacks_retries_only_failed_and_preserves_llm(self):
        # Use two applications to prove an existing successful draft is untouched.
        app_b = {**self.app, "application_id": "B", "applicant": {"name": "Morgan", "email": "morgan@example.org"}}
        with (self.data / "applications.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(app_b) + "\n")
        source = self.root / "source"
        source.mkdir()
        good = self.llm_draft("A")
        fallback = {**self.llm_draft("B"), "drafted_by": "offline_fallback"}
        (source / "drafts.jsonl").write_text(json.dumps(good) + "\n" + json.dumps(fallback) + "\n", encoding="utf-8")
        generated = {**self.llm_draft("B"), "summary": "retried"}
        with patch.dict("os.environ", {"LLM_BASE_URL": "http://model.test/v1", "LLM_MODEL": "m"}), \
                patch("src.pipeline.draft_application", return_value=generated) as draft:
            run_pipeline(self.data, self.root / "retry", offline=False, resume_from=source, retry_fallbacks=True)
        self.assertEqual(draft.call_count, 1)
        result = [json.loads(line) for line in (self.root / "retry" / "drafts.jsonl").read_text().splitlines()]
        self.assertEqual([x["summary"] for x in result], ["model note", "retried"])

    def test_fallback_is_not_reused_as_success_on_resume(self):
        source = self.root / "source"
        source.mkdir()
        fb = {**self.llm_draft(), "drafted_by": "offline_fallback"}
        (source / "drafts.jsonl").write_text(json.dumps(fb) + "\n")
        with patch.dict("os.environ", {"LLM_BASE_URL": "http://model.test/v1", "LLM_MODEL": "m"}), \
                patch("src.pipeline.draft_application", return_value=self.llm_draft()) as call:
            run_pipeline(self.data, self.root / "resumed", offline=False, resume_from=source)
        call.assert_called_once()

    def test_output_requires_explicit_overwrite_and_atomic_writer_replaces(self):
        target = self.root / "exists"
        target.mkdir()
        (target / "keep.txt").write_text("unchanged")
        with self.assertRaises(LLMError):
            run_pipeline(self.data, target, offline=True)
        self.assertEqual((target / "keep.txt").read_text(), "unchanged")
        run_pipeline(self.data, target, offline=True, overwrite=True)
        self.assertEqual(json.loads((target / "drafts.jsonl").read_text()) ["drafted_by"], "offline")

    def test_input_and_configuration_fingerprints_change(self):
        self.assertNotEqual(_input_fingerprint(self.app), _input_fingerprint({**self.app, "experience": "new"}))
        self.assertNotEqual(_config_fingerprint(False, "2026-12-01", "m", "url"),
                            _config_fingerprint(False, "2026-12-01", "other", "url"))

    def test_configuration_change_invalidates_resume(self):
        previous = self.root / "previous"
        previous.mkdir()
        (previous / "drafts.jsonl").write_text(json.dumps(self.llm_draft()) + "\n")
        meta = {"input_fingerprint": _input_fingerprint({**self.app, "_line_number": 1}),
                "config_fingerprint": "old-config"}
        (previous / ".pipeline_state.json").write_text(json.dumps({"applications": {"A": meta}}))
        with patch("src.pipeline.draft_application", return_value=self.llm_draft()) as drafter:
            run_pipeline(self.data, self.root / "new", offline=True, resume_from=previous)
        drafter.assert_called_once()

    def test_interrupted_run_recovers_completed_checkpoint(self):
        app_b = {**self.app, "application_id": "B", "applicant": {"name": "Morgan", "email": "morgan@example.org"}}
        with (self.data / "applications.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(app_b) + "\n")
        target = self.root / "partial"
        with patch.dict("os.environ", {"LLM_BASE_URL": "http://model.test/v1", "LLM_MODEL": "m"}), \
                patch("src.pipeline.draft_application", side_effect=[self.llm_draft("A"), KeyboardInterrupt()]):
            with self.assertRaises(KeyboardInterrupt):
                run_pipeline(self.data, target, offline=False)
        self.assertTrue((target / "drafts.jsonl").exists())
        with patch.dict("os.environ", {"LLM_BASE_URL": "http://model.test/v1", "LLM_MODEL": "m"}), \
                patch("src.pipeline.draft_application", return_value=self.llm_draft("B")) as drafter:
            stats = run_pipeline(self.data, target, offline=False, resume_from=target)
        self.assertEqual(stats["drafts"], 2)
        drafter.assert_called_once()

    def test_atomic_replace_failure_keeps_existing_file(self):
        target = self.root / "report.txt"
        target.write_text("old")
        with patch("src.pipeline.os.replace", side_effect=OSError("simulated interruption")):
            with self.assertRaises(OSError):
                _atomic_text(target, "new")
        self.assertEqual(target.read_text(), "old")


if __name__ == "__main__":
    unittest.main()
