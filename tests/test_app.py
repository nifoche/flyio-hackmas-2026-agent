import json
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app


TODAY = date(2026, 12, 28)


class FakeResponse:
    def __init__(self, body: bytes, status: int = 200, headers=None):
        self._body = body
        self.status = status
        self.headers = headers or {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class SeedAndRankingTests(unittest.TestCase):
    def test_seed_has_at_least_five_fake_tasks_from_multiple_files(self):
        snapshot = app.load_seed_snapshot(TODAY)
        self.assertGreaterEqual(len(snapshot.tasks), 5)
        self.assertGreaterEqual(len(snapshot.files_read), 5)
        self.assertTrue(all(task.task_id.startswith("FAKE-") for task in snapshot.tasks))
        self.assertTrue(all("FAKE DATA" in task.evidence for task in snapshot.tasks))

    def test_ranking_explains_priority(self):
        snapshot = app.load_seed_snapshot(TODAY)
        proposal = snapshot.tasks[0]
        self.assertTrue(proposal.is_open)
        self.assertGreater(proposal.score, snapshot.tasks[-1].score)
        self.assertTrue(proposal.reasons)
        self.assertTrue(any("due" in reason or "overdue" in reason for reason in proposal.reasons))

    def test_csv_and_text_parsers(self):
        csv_tasks = app.parse_task_file(
            "x-FAKE.csv",
            b"task_id,title,category,due_date,amount_jpy,age_days,status,next_action,evidence\n"
            b"FAKE-1,Demo,expense,2026-12-29,100,2,open,Do it,FAKE DATA\n",
        )
        text_tasks = app.parse_task_file(
            "x-FAKE.txt",
            b"FAKE DATA\n\ntask_id: FAKE-2\ntitle: Demo two\ncategory: personal\n"
            b"due_date: 2026-12-30\namount_jpy: 0\nage_days: 1\nstatus: open\n"
            b"next_action: Mail it\nevidence: FAKE DATA\n",
        )
        self.assertEqual([task.task_id for task in csv_tasks], ["FAKE-1"])
        self.assertEqual([task.task_id for task in text_tasks], ["FAKE-2"])


class DecisionTests(unittest.TestCase):
    def test_reject_changes_nothing(self):
        agent = app.SweaterAgent(app.load_seed_snapshot(TODAY), today=TODAY)
        proposal = agent.proposal
        self.assertIsNotNone(proposal)
        before = agent.snapshot.fingerprint
        result = agent.reject(proposal.task_id)
        self.assertFalse(result.changed)
        self.assertEqual(result.before_fingerprint, result.after_fingerprint)
        self.assertEqual(before, agent.snapshot.fingerprint)
        self.assertEqual(agent.proposal.task_id, proposal.task_id)

    def test_approve_processes_exactly_one(self):
        agent = app.SweaterAgent(app.load_seed_snapshot(TODAY), today=TODAY)
        proposal = agent.proposal
        before_open = len(agent.open_tasks)
        result = agent.approve(proposal.task_id)
        self.assertTrue(result.changed)
        self.assertEqual(len(agent.open_tasks), before_open - 1)
        self.assertEqual(len(agent.done_tasks), 1)
        self.assertNotEqual(agent.proposal.task_id, proposal.task_id)

    def test_box_write_failure_does_not_mark_done(self):
        snapshot = app.load_seed_snapshot(TODAY)
        snapshot.mode = "box"
        snapshot.label = "BOX CONNECTED"
        snapshot.gateway_base_url = "http://sprite.internal/v1/gateway/box/test"

        class FailingClient:
            def __init__(self, gateway):
                self.gateway = gateway

            def upload_status(self, **kwargs):
                raise app.BoxError("simulated upload failure")

        agent = app.SweaterAgent(snapshot, today=TODAY, box_client_factory=FailingClient)
        proposal = agent.proposal
        with self.assertRaises(app.BoxError):
            agent.approve(proposal.task_id)
        self.assertEqual(agent.proposal.task_id, proposal.task_id)
        self.assertEqual(len(agent.done_tasks), 0)


class DiscoveryAndBoxClientTests(unittest.TestCase):
    def test_extract_gateway_from_sprite_env_shape(self):
        payload = {
            "match": "connected",
            "connector": {
                "provider": "box",
                "gateway_base_url": "http://sprite.internal/v1/gateway/box/abc",
            },
        }
        self.assertEqual(
            app.extract_box_gateway(payload),
            "http://sprite.internal/v1/gateway/box/abc",
        )

    def test_restricted_connector_is_not_usable(self):
        payload = {
            "match": "restricted",
            "connector": {
                "provider": "box",
                "gateway_base_url": "http://sprite.internal/v1/gateway/box/abc",
            },
        }
        self.assertIsNone(app.extract_box_gateway(payload))

    def test_explicit_gateway_env_wins(self):
        with patch.dict(os.environ, {"BOX_GATEWAY_BASE_URL": "https://api.sprites.dev/v1/gateway/box/xyz/"}, clear=False):
            gateway, detail = app.discover_box_gateway()
        self.assertEqual(gateway, "https://api.sprites.dev/v1/gateway/box/xyz")
        self.assertIn("override", detail)

    def test_box_paths_and_multipart_order(self):
        requests = []

        def opener(request, timeout=0):
            requests.append(request)
            url = request.full_url
            if url.endswith("/2.0/folders/0/items?limit=1000&fields=id%2Ctype%2Cname%2Csize%2Cmodified_at%2Cparent"):
                return FakeResponse(json.dumps({"entries": []}).encode())
            if "/2.0/files/file-1/content" in url:
                return FakeResponse(b"FAKE DATA")
            if url.endswith("/upload/files/content"):
                return FakeResponse(json.dumps({"entries": [{"id": "status-1"}]}).encode(), status=201)
            raise AssertionError(url)

        client = app.BoxGatewayClient("http://sprite.internal/v1/gateway/box/abc", opener=opener)
        self.assertEqual(client.list_folder_items("0"), [])
        self.assertEqual(client.download_file("file-1"), b"FAKE DATA")
        response = client.upload_status(content=b"{}", parent_id="0", existing_file_id=None)
        self.assertEqual(response["entries"][0]["id"], "status-1")

        upload = requests[-1]
        self.assertNotIn("Authorization", upload.headers)
        body = upload.data
        self.assertLess(body.index(b'name="attributes"'), body.index(b'name="file"'))
        self.assertIn(app.STATUS_FILENAME.encode(), body)

    def test_load_snapshot_falls_back_when_discovery_fails(self):
        with patch.object(app, "discover_box_gateway", return_value=(None, "simulated no connector")):
            snapshot = app.load_snapshot(TODAY)
        self.assertEqual(snapshot.mode, "seed")
        self.assertIn("Seed fallback", snapshot.detail)


class HtmlTests(unittest.TestCase):
    def test_page_has_fake_data_status_and_decision_buttons(self):
        agent = app.SweaterAgent(app.load_seed_snapshot(TODAY), today=TODAY)
        page = app.render_page(agent, "csrf-test")
        self.assertIn("FAKE DATA ONLY", page)
        self.assertIn("SEED FALLBACK", page)
        self.assertIn("Approve this one", page)
        self.assertIn("Reject — change nothing", page)
        self.assertIn("Before / after proof", page)
        self.assertIn("csrf-test", page)


if __name__ == "__main__":
    unittest.main()


class AgentLoopTests(unittest.TestCase):
    def test_agent_loop_compare_and_counterfactual(self):
        agent = app.SweaterAgent(app.load_seed_snapshot(TODAY), today=TODAY)
        loop = app.agent_loop(agent)
        self.assertIn("scored 9 open", loop["plan"])
        self.assertIn("Runner-up", loop["compare"])
        self.assertIn("What would change my mind", loop["counterfactual"])
        self.assertEqual(loop["demo_date"], "2026-12-28")
        state = agent.public_state()
        self.assertEqual(state["demo_date"], "2026-12-28")
        page = app.render_page(agent, "csrf")
        self.assertIn("DEMO DATE 2026-12-28 (FIXED)", page)
        self.assertIn("Agent loop", page)
