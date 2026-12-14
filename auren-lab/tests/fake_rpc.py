"""Fictional NDJSON model for tests only. Never networks or opens user files."""
import json
import sys

def out(value):
    print(json.dumps(value),flush=True)

for line in sys.stdin:
    x=json.loads(line); method=x.get("method")
    if method=="initialize":
        out({"id":x["id"],"result":{}})
    elif method=="thread/start":
        assert x["params"]["sandbox"]=="read-only"
        assert x["params"]["approvalPolicy"]=="never" and x["params"]["ephemeral"]
        out({"id":x["id"],"result":{"thread":{"id":"fictional-thread"}}})
    elif method=="turn/start":
        payload=x["params"]["input"]; assert len(payload)==1 and payload[0]["type"]=="text"
        assert "paper moon" in payload[0]["text"]
        if "EXPECT_HIT" in sys.argv: assert "CC-01" in payload[0]["text"]
        if "EXPECT_CONFLICT" in sys.argv: assert "CM-1" in payload[0]["text"] and "CM-2" in payload[0]["text"]
        out({"id":x["id"],"result":{"turn":{"id":"fictional-turn"}}})
        out({"method":"item/agentMessage/delta","params":{"delta":"Hello, paper moon. Fictional model."}})
        out({"method":"turn/completed","params":{"turn":{"status":"completed"}}})
