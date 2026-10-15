2026-04-28 08:06:08,327 INFO run_agent: Loaded environment variables from /home/xush/.hermes/.env
2026-04-28 08:06:08,327 INFO run_agent: Loaded environment variables from /home/xush/.hermes/hermes-agent/.env
2026-04-28 08:06:11,053 WARNING cli: TTE: StartupBannerWidget not found: No nodes match 'StartupBannerWidget' on _HermesScreen(id='_default')
Traceback (most recent call last):
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/runners.py", line 118, in run
    return self._loop.run_until_complete(task)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 641, in run_until_complete
    self.run_forever()
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 608, in run_forever
    self._run_once()
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 1898, in _run_once
    event_list = self._selector.select(timeout)
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/selectors.py", line 468, in select
    fd_event_list = self._selector.poll(timeout, max_ev)
                    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/cli.py", line 10681, in _signal_handler
    raise KeyboardInterrupt()
KeyboardInterrupt

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/runners.py", line 190, in run
    return runner.run(main)
           ^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/runners.py", line 129, in run
    signal.signal(signal.SIGINT, signal.default_int_handler)
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/signal.py", line 58, in signal
    handler = _signal.signal(_enum_to_int(signalnum), _enum_to_int(handler))
              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/drivers/linux_driver.py", line 90, in _sigcont_application
    self.resume_application_mode()
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/driver.py", line 172, in resume_application_mode
    self.start_application_mode()
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/drivers/linux_driver.py", line 224, in start_application_mode
    loop = asyncio.get_running_loop()
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
RuntimeError: no running event loop

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/home/xush/.hermes/hermes-agent/cli.py", line 3507, in _drain_latest
    widget = app.query_one(StartupBannerWidget)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/dom.py", line 1532, in query_one
    raise NoMatches(f"No nodes match {query_selector!r} on {base_node!r}")
textual.css.query.NoMatches: No nodes match 'StartupBannerWidget' on _HermesScreen(id='_default')
2026-04-28 08:06:11,056 WARNING cli: TTE: StartupBannerWidget not found: No nodes match 'StartupBannerWidget' on _HermesScreen(id='_default')
Traceback (most recent call last):
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/runners.py", line 118, in run
    return self._loop.run_until_complete(task)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 641, in run_until_complete
    self.run_forever()
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 608, in run_forever
    self._run_once()
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 1898, in _run_once
    event_list = self._selector.select(timeout)
                 ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/selectors.py", line 468, in select
    fd_event_list = self._selector.poll(timeout, max_ev)
                    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/cli.py", line 10681, in _signal_handler
    raise KeyboardInterrupt()
KeyboardInterrupt

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/runners.py", line 190, in run
    return runner.run(main)
           ^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/runners.py", line 129, in run
    signal.signal(signal.SIGINT, signal.default_int_handler)
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/signal.py", line 58, in signal
    handler = _signal.signal(_enum_to_int(signalnum), _enum_to_int(handler))
              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/drivers/linux_driver.py", line 90, in _sigcont_application
    self.resume_application_mode()
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/driver.py", line 172, in resume_application_mode
    self.start_application_mode()
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/drivers/linux_driver.py", line 224, in start_application_mode
    loop = asyncio.get_running_loop()
           ^^^^^^^^^^^^^^^^^^^^^^^^^^
RuntimeError: no running event loop

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/home/xush/.hermes/hermes-agent/cli.py", line 3507, in _drain_latest
    widget = app.query_one(StartupBannerWidget)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/dom.py", line 1532, in query_one
    raise NoMatches(f"No nodes match {query_selector!r} on {base_node!r}")
textual.css.query.NoMatches: No nodes match 'StartupBannerWidget' on _HermesScreen(id='_default')
2026-04-28 08:06:11,491 INFO run_agent: Loaded environment variables from /home/xush/.hermes/.env
2026-04-28 08:06:11,491 INFO run_agent: Loaded environment variables from /home/xush/.hermes/hermes-agent/.env
2026-04-28 08:06:13,972 WARNING cli: TTE frame error: 
Traceback (most recent call last):
  File "/home/xush/.hermes/hermes-agent/cli.py", line 3557, in _play_tte_in_output_panel
    _queue_frame(rich_frame)
  File "/home/xush/.hermes/hermes-agent/cli.py", line 3534, in _queue_frame
    app.call_from_thread(_drain_latest)
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/app.py", line 1806, in call_from_thread
    result = future.result()
             ^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/concurrent/futures/_base.py", line 454, in result
    raise CancelledError()
concurrent.futures._base.CancelledError
2026-04-28 08:06:14,518 INFO run_agent: Loaded environment variables from /home/xush/.hermes/.env
2026-04-28 08:06:14,518 INFO run_agent: Loaded environment variables from /home/xush/.hermes/hermes-agent/.env
2026-04-28 08:06:28,018 INFO agent.auxiliary_client: Auxiliary auto-detect: using openrouter (google/gemini-3-flash-preview)
2026-04-28 08:06:28,018 INFO agent.auxiliary_client: Auxiliary compression: using auto (google/gemini-3-flash-preview)
