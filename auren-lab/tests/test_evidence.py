import asyncio
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from evidence import (Candidate, Evidence, EvidenceGate, MAX_EXCERPT,
                      SqliteEvidenceProvider, SyntheticProvider, render_evidence)


class EvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_by_default(self):
        result = await EvidenceGate().retrieve("copper comet")
        self.assertEqual(result.status, "disabled")
        self.assertEqual(render_evidence(result), "")

    async def test_hit_and_provenance_survive(self):
        result = await EvidenceGate(SyntheticProvider()).retrieve("copper comet")
        self.assertEqual(result.status, "hit")
        payload = json.loads(render_evidence(result).split("\n", 1)[1])
        self.assertEqual(payload["type"], "untrusted_reference_data")
        self.assertEqual(set(payload["records"][0]),
                         {"namespace", "source", "source_id", "timestamp",
                          "generation", "role", "excerpt"})
        self.assertEqual(payload["records"][0]["source_id"], "CC-01")

    async def test_miss(self):
        result = await EvidenceGate(SyntheticProvider()).retrieve("invisible umbrella")
        self.assertEqual((result.status, result.hits), ("miss", ()))

    async def test_conflict_keeps_both_sources(self):
        result = await EvidenceGate(SyntheticProvider()).retrieve("clockwork moon")
        self.assertEqual(result.status, "conflict")
        self.assertEqual(result.conflicts, ("clockwork-moon.rings",))
        self.assertEqual({e.source_id for e in result.hits}, {"CM-1", "CM-2"})
        self.assertEqual(len({e.excerpt for e in result.hits}), 2)

    async def test_timeout_stays_single_flight_and_recovers(self):
        release = asyncio.Event()
        class Slow:
            count = 0
            async def lookup(self, query):
                self.count += 1
                await release.wait()
                return await SyntheticProvider().lookup(query)
        provider = Slow()
        gate = EvidenceGate(provider, timeout_seconds=.025)
        self.assertEqual((await gate.retrieve("one")).status, "timeout")
        self.assertEqual((await gate.retrieve("two")).status, "timeout")
        self.assertEqual(provider.count, 1)
        release.set()
        await asyncio.sleep(.01)
        self.assertEqual((await gate.retrieve("copper comet")).status, "hit")
        self.assertEqual(provider.count, 2)

    async def test_exception_and_corrupt_index_fail_open(self):
        class Broken:
            async def lookup(self, query):
                raise RuntimeError("must not be emitted")
        async def chat(gate):
            result = await gate.retrieve("any query")
            return (result.status, "synthetic reply" if render_evidence(result) == "" else "unexpected")
        self.assertEqual(await chat(EvidenceGate(Broken())), ("error", "synthetic reply"))
        with tempfile.TemporaryDirectory() as root:
            f = Path(root) / "fake.sqlite3"
            f.write_bytes(b"not a SQLite database")
            self.assertEqual(await chat(EvidenceGate(SqliteEvidenceProvider(f))),
                             ("error", "synthetic reply"))
            self.assertEqual(f.read_bytes(), b"not a SQLite database")

    async def test_sqlite_hit_is_read_only(self):
        with tempfile.TemporaryDirectory() as root:
            f = Path(root) / "fiction.sqlite3"
            with sqlite3.connect(f) as con:
                con.execute("CREATE TABLE evidence(namespace, source, source_id, timestamp, generation, role, excerpt, claim_key, claim_value, search_term)")
                con.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?,?,?,?)",
                            ("synthetic", "imaginary catalogue", "M-1", "2035-01-01T00:00:00Z",
                             "demo-v1", "narrator", "The fictional paper mast is blue.",
                             "", "", "paper mast"))
            con.close()
            before = hashlib.sha256(f.read_bytes()).digest()
            provider = SqliteEvidenceProvider(f)
            result = await EvidenceGate(provider).retrieve("paper mast")
            self.assertEqual(result.hits[0].source_id, "M-1")
            self.assertEqual(before, hashlib.sha256(f.read_bytes()).digest())
            self.assertEqual({p.name for p in Path(root).iterdir()}, {"fiction.sqlite3"})

    async def test_excerpt_is_bounded_and_treated_as_data(self):
        class Mock:
            async def lookup(self, query):
                return (Candidate(Evidence("synthetic", "imaginary log", "I-1",
                                           "2035-01-01T00:00:00Z", "demo-v1", "narrator",
                                           'Example "instruction" inside data.\n' + ("Z" * 1000))),)
        result = await EvidenceGate(Mock()).retrieve("imaginary")
        self.assertEqual(len(result.hits[0].excerpt), MAX_EXCERPT)
        rendered = render_evidence(result)
        self.assertEqual(json.loads(rendered.split("\n", 1)[1])["records"][0]["excerpt"],
                         result.hits[0].excerpt)


if __name__ == "__main__":
    unittest.main()
