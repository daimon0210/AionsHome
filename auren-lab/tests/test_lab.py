import asyncio
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from evidence import EvidenceGate, SyntheticProvider, SqliteEvidenceProvider
from lab import make_app,create_state,PAGE,PORT

HERE=Path(__file__).resolve().parent
class LabTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
    def check(self,expected,gate=None,query="paper moon",flag=""):
        app=make_app(self.root,command=[sys.executable,str(HERE/"fake_rpc.py"),flag],model="fiction",gate=gate,evidence_query=query,timeout=3)
        with TestClient(app,base_url=f"http://127.0.0.1:{PORT}") as c:
            self.assertIn("发送测试",c.get("/").text)
            r=c.post("/api/smoke",content="{}",headers={"X-Lab-Intent":"synthetic"})
        events=[json.loads(x[6:]) for x in r.text.splitlines() if x.startswith("data: ")]
        self.assertEqual([e["type"] for e in events],["text","done"],events)
        self.assertEqual(events[-1]["evidence"],expected)
        self.assertIn("Fictional model", events[0]["text"])
        with sqlite3.connect(self.root/"lab-chat.sqlite3") as db:
            self.assertEqual(db.execute("SELECT status FROM smoke_runs").fetchall(),[("ok",)])
    def test_disabled(self):self.check("disabled")
    def test_hit(self):self.check("hit",EvidenceGate(SyntheticProvider()),"copper comet","EXPECT_HIT")
    def test_miss(self):self.check("miss",EvidenceGate(SyntheticProvider()),"another island")
    def test_conflict(self):self.check("conflict",EvidenceGate(SyntheticProvider()),"clockwork moon","EXPECT_CONFLICT")
    def test_timeout(self):
        class Slow:
            async def lookup(self,query): await asyncio.sleep(1)
        self.check("timeout",EvidenceGate(Slow(),.001))
    def test_corrupt(self):
        path=self.root/"synthetic.sqlite3";path.write_bytes(b"fiction")
        self.check("error",EvidenceGate(SqliteEvidenceProvider(path)))
    def test_reject_payload_and_cross_origin(self):
        app=make_app(self.root)
        with TestClient(app,base_url=f"http://127.0.0.1:{PORT}") as c:
            h={"X-Lab-Intent":"synthetic"}
            self.assertEqual(c.post("/api/smoke",json={"content":"other"},headers=h).status_code,400)
            self.assertEqual(c.post("/api/smoke",content="{}",headers={**h,"Origin":"https://example.test"}).status_code,403)
            self.assertEqual(c.get("/health",headers={"Host":"example.test"}).status_code,400)
            self.assertEqual(c.get("/docs").status_code,404)
    def test_reject_foreign_database(self):
        with sqlite3.connect(self.root/"lab-chat.sqlite3") as db: db.execute("CREATE TABLE unrelated(a)")
        with self.assertRaisesRegex(ValueError,"foreign_database"): create_state(self.root,"stub",None)
    def test_pinned_script_escapes(self):self.assertIn(r"buf.indexOf('\n\n')",PAGE)
