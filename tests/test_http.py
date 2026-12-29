import json
import re
import sys
import threading
import unittest
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app


class HttpTests(unittest.TestCase):
    def test_home_health_reject_and_approve(self):
        today = date(2026, 12, 28)
        agent = app.SweaterAgent(app.load_seed_snapshot(today), today=today)
        server = app.create_server("127.0.0.1", 0, agent)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=3) as response:
                health = json.load(response)
            self.assertTrue(health["ok"])
            self.assertEqual(health["source_mode"], "seed")
            self.assertEqual(health["open_count"], 9)

            with urllib.request.urlopen(base + "/", timeout=3) as response:
                page = response.read().decode()
            self.assertIn("FAKE DATA ONLY", page)
            self.assertIn("SEED FALLBACK", page)
            csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
            task_id = re.search(r'name="task_id" value="([^"]+)"', page).group(1)

            def post(path):
                data = urllib.parse.urlencode({"csrf": csrf, "task_id": task_id}).encode()
                request = urllib.request.Request(base + path, data=data, method="POST")
                with urllib.request.urlopen(request, timeout=3) as response:
                    return response.read().decode()

            self.assertIn("byte-for-byte unchanged", post("/reject"))
            with urllib.request.urlopen(base + "/api/state", timeout=3) as response:
                after_reject = json.load(response)
            self.assertFalse(after_reject["last_decision"]["changed"])
            self.assertEqual(after_reject["open_count"], 9)
            self.assertNotIn("source_file_id", after_reject["proposal"])
            self.assertTrue(all("source_file_id" not in task for task in after_reject["tasks"]))

            self.assertIn("exactly one item", post("/approve"))
            with urllib.request.urlopen(base + "/api/state", timeout=3) as response:
                after_approve = json.load(response)
            self.assertEqual(after_approve["open_count"], 8)
            self.assertEqual(after_approve["done_count"], 1)
            self.assertNotEqual(after_approve["proposal"]["task_id"], task_id)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
