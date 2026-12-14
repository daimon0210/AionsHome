# AurenHome text-only lab

This optional entry point does not start the upstream app or its lifespan. It reuses the MIT-licensed AionsHome Codex app-server transport, generation-control helper and timing helper from the pinned upstream revision in `lab.py`. The SHA-256 manifest covers the copies; the upstream license is preserved. The app binds IPv4 loopback:8767 only, accepts a fixed synthetic text message, and stores only result/timing rows in a separate lab SQLite file. No conversation text, memory imports, sensors, or optional device integrations are enabled.

- Launch with Python 3.11+ and a dedicated environment: `python -m pip install -r requirements.txt`, then `python lab.py`. The default is an explicitly labeled offline stub.
- With an already installed official Codex CLI, `python lab.py --login` signs into the separate lab profile. No copy of prior auth is necessary or allowed. `python lab.py --model gpt-6.2-sol` requests one text reply through the AionsHome bridge, using that profile and a blank cwd within the lab. Availability is account-dependent. Alternatively select `gpt-6.3-astra` for text only.
- Open http://127.0.0.1:8767 , select the sole test button, and record the mode and result. The reported text timing is for the first visible SSE text; the bridge can batch token deltas. Do not use real text or connect this listener to another device.
- `python -m unittest discover -s tests -v` with requirements-test.txt covers the evidence module and full ASGI/SSE/NDJSON transcript with a subprocess substitute. It is not a live provider or Windows test.
- Never commit the runtime state, virtual environment, diagnostics, device images, credentials or any personal archives. Do not run the upstream install/restart scripts to start this lab.
