2026-04-28 09:00:04,881 INFO run_agent: Loaded environment variables from /home/xush/.hermes/.env
2026-04-28 09:00:04,881 INFO run_agent: Loaded environment variables from /home/xush/.hermes/hermes-agent/.env
2026-04-28 09:00:09,376 INFO run_agent: Loaded environment variables from /home/xush/.hermes/.env
2026-04-28 09:00:09,376 INFO run_agent: Loaded environment variables from /home/xush/.hermes/hermes-agent/.env
2026-04-28 09:00:16,988 INFO run_agent: Loaded environment variables from /home/xush/.hermes/.env
2026-04-28 09:00:16,988 INFO run_agent: Loaded environment variables from /home/xush/.hermes/hermes-agent/.env
2026-04-28 09:00:19,560 INFO agent.auxiliary_client: Auxiliary auto-detect: using openrouter (google/gemini-3-flash-preview)
2026-04-28 09:00:19,561 INFO agent.auxiliary_client: Auxiliary compression: using auto (google/gemini-3-flash-preview)
2026-04-28 09:00:20,440 INFO run_agent: Loaded environment variables from /home/xush/.hermes/.env
2026-04-28 09:00:20,440 INFO run_agent: Loaded environment variables from /home/xush/.hermes/hermes-agent/.env
2026-04-28 09:00:23,797 WARNING cli: TTE frame error: Event loop is closed
Traceback (most recent call last):
  File "/home/xush/.hermes/hermes-agent/cli.py", line 3573, in _play_tte_in_output_panel
    _queue_frame(rich_frame)
  File "/home/xush/.hermes/hermes-agent/cli.py", line 3550, in _queue_frame
    app.call_from_thread(_drain_latest)
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/app.py", line 1803, in call_from_thread
    future: Future[CallThreadReturnType] = asyncio.run_coroutine_threadsafe(
                                           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/tasks.py", line 936, in run_coroutine_threadsafe
    loop.call_soon_threadsafe(callback)
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 807, in call_soon_threadsafe
    self._check_closed()
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 520, in _check_closed
    raise RuntimeError('Event loop is closed')
RuntimeError: Event loop is closed
2026-04-28 09:00:24,164 INFO run_agent: Loaded environment variables from /home/xush/.hermes/.env
2026-04-28 09:00:24,164 INFO run_agent: Loaded environment variables from /home/xush/.hermes/hermes-agent/.env
2026-04-28 09:00:28,234 INFO run_agent: Loaded environment variables from /home/xush/.hermes/.env
2026-04-28 09:00:28,234 INFO run_agent: Loaded environment variables from /home/xush/.hermes/hermes-agent/.env
2026-04-28 09:00:45,222 INFO agent.auxiliary_client: Auxiliary auto-detect: using openrouter (google/gemini-3-flash-preview)
2026-04-28 09:00:45,222 INFO agent.auxiliary_client: Auxiliary compression: using auto (google/gemini-3-flash-preview)
