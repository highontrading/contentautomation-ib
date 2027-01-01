"""Instagram video upload and status polling, against simulated replies. No network.
Run: python -m unittest discover tests"""
import tempfile
import unittest
from unittest import mock

from autopilot import graph

LOST = {"status_code": "IN_PROGRESS", "video_status": {"uploading_phase": {
    "status": "error", "bytes_transferred": 0, "errors": [{"code": 1363008, "message": "File not found"}]}}}
BUSY = {"status_code": "IN_PROGRESS", "video_status": {"uploading_phase": {"status": "complete"}}}
DONE = {"status_code": "FINISHED"}
LIMIT = {"error": {"code": 4, "message": "Application request limit reached"}}
OK = {"success": True}


def reply(d):
    return mock.Mock(status_code=200, text=str(d), json=lambda: d)


class Upload(unittest.TestCase):
    def setUp(self):
        self.now, self.sleeps = 0, []

        def sleep(s):
            self.now += s
            self.sleeps.append(s)
        self.http = mock.Mock()
        ids = iter(["c1", "c2", "c3"])
        self.http.post.side_effect = lambda *a, **k: reply({"id": next(ids)})
        for p in (mock.patch.object(graph, "http", self.http), mock.patch.object(graph, "_ig_token", lambda: "t"),
                  mock.patch.object(graph.time, "sleep", sleep), mock.patch.object(graph.time, "time", lambda: self.now),
                  mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)
        f = tempfile.NamedTemporaryFile(suffix=".mp4")
        self.addCleanup(f.close)
        self.path = f.name

    def run_video(self, statuses, uploads):
        self.http.get.side_effect = [reply(s) for s in statuses]
        with mock.patch.object(graph.requests, "post", side_effect=[reply(u) for u in uploads]) as up:
            self.up = up
            return graph.ig_video(self.path)

    def test_normal(self):
        self.assertEqual(self.run_video([BUSY, DONE], [OK]), "c1")

    def test_lost_upload_uses_a_fresh_container(self):
        self.assertEqual(self.run_video([LOST, BUSY, DONE], [OK, OK]), "c2")
        self.assertLess(self.now, 60)

    def test_refused_upload_is_noticed(self):
        self.assertEqual(self.run_video([DONE], [{"debug_info": {"type": "ProcessingFailedError"}}, OK]), "c2")

    def test_gives_up_after_two_uploads(self):
        with self.assertRaises(graph.UploadError):
            self.run_video([LOST, LOST], [OK, OK])
        self.assertEqual(self.up.call_count, 2)

    def test_request_limit_waits(self):
        self.assertEqual(self.run_video([LIMIT, DONE], [OK]), "c1")
        self.assertEqual(self.sleeps, [60])

    def test_slow_processing_times_out_without_reupload(self):
        with self.assertRaises(graph.GraphError) as e:
            self.run_video([BUSY] * 200, [OK])
        self.assertNotIsInstance(e.exception, graph.UploadError)
        self.assertLess(self.http.get.call_count, 30)  # was about 120
        self.assertLessEqual(self.now, 600)


if __name__ == "__main__":
    unittest.main()
