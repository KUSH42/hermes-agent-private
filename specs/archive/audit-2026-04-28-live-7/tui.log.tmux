09:00:28 DEBUG hermes_cli.tui.services.watchers: on_approval_state: initial fire-through (no approval pending)
09:00:29 DEBUG hermes_cli.tui.app: [STARTUP] mount_ms=16.1
09:00:29 DEBUG hermes_cli.tui.widgets: new_message: no UMP found, mounting MP before anchor=ThinkingWidget children_count=3
09:00:29 DEBUG hermes_cli.tui.app: _init_workspace_tracker: git rev-parse failed; falling back to cwd
Traceback (most recent call last):
  File "/home/xush/.hermes/hermes-agent/hermes_cli/tui/app.py", line 1054, in _init_workspace_tracker
    root = _sp.check_output(
           ^^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/subprocess.py", line 466, in check_output
    return run(*popenargs, stdout=PIPE, timeout=timeout, check=True,
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/subprocess.py", line 571, in run
    raise CalledProcessError(retcode, process.args,
subprocess.CalledProcessError: Command '['git', 'rev-parse', '--show-toplevel']' returned non-zero exit status 128.
09:00:29 DEBUG hermes_cli.tui.services.io: [STREAM-SEQ] seq=1 size=1
09:00:29 DEBUG hermes_cli.tui.widgets.renderers: LiveLineWidget._commit_lines: engine missing on first chunk; line rendered direct + buffered for replay (recovered race, Streaming Exception Sweep H4)
09:00:31 DEBUG cli: Received signal 1, triggering graceful shutdown
09:00:31 DEBUG hermes_cli.tui.kitty_graphics: kitty_graphics._cell_px: TIOCGWINSZ ioctl failed
Traceback (most recent call last):
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 608, in run_forever
    self._run_once()
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 1936, in _run_once
    handle._run()
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/events.py", line 84, in _run
    self._context.run(self._callback, *self._args)
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/timer.py", line 146, in _run_timer
    await self._run()
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/timer.py", line 176, in _run
    await self._tick(next_timer=next_timer, count=count)
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/timer.py", line 189, in _tick
    await invoke(self._callback)
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/_callback.py", line 96, in invoke
    return await _invoke(callback, *params)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/_callback.py", line 56, in _invoke
    result = callback(*params[:parameter_count])
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/screen.py", line 1243, in _on_timer_update
    self._refresh_layout(scroll=self._scroll_required)
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/screen.py", line 1392, in _refresh_layout
    self._compositor_refresh()
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/screen.py", line 1223, in _compositor_refresh
    update = self._compositor.render_update(
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/_compositor.py", line 1115, in render_update
    return self.render_partial_update()
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/_compositor.py", line 1178, in render_partial_update
    chops = self._render_chops(crop, is_rendered_line)
            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/_compositor.py", line 1222, in _render_chops
    for region, clip, strips in renders:
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/_compositor.py", line 1083, in _get_renders
    widget.render_lines(
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/widget.py", line 4283, in render_lines
    strips = self._styles_cache.render_widget(self, crop)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/_styles_cache.py", line 115, in render_widget
    strips = self.render(
             ^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/_styles_cache.py", line 217, in render
    strip = render_line(
            ^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/_styles_cache.py", line 447, in render_line
    line = render_content_line(y - gutter.top)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/widget.py", line 4261, in render_line
    self._render_content()
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/widget.py", line 4244, in _render_content
    strips = Visual.to_strips(self, visual, width, height, self.visual_style)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/visual.py", line 230, in to_strips
    strips = visual.render_strips(
             ^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/content.py", line 748, in render_strips
    strip_lines = [Strip(*line.to_strip(style)) for line in lines]
                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/content.py", line 748, in <listcomp>
    strip_lines = [Strip(*line.to_strip(style)) for line in lines]
                          ^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/content.py", line 1800, in to_strip
    for text, text_style in content.render(style, end="", parse_style=get_style):
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/content.py", line 1415, in render
    yield text[offset:next_offset], get_current_style()
                                    ^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/content.py", line 1404, in get_current_style
    styles = [style_map[_style_id] for _style_id in cache_key]
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/content.py", line 1404, in <listcomp>
    styles = [style_map[_style_id] for _style_id in cache_key]
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.hermes/hermes-agent/cli.py", line 10704, in _signal_handler
    raise KeyboardInterrupt()
KeyboardInterrupt

During handling of the above exception, another exception occurred:

Traceback (most recent call last):
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/runners.py", line 190, in run
    return runner.run(main)
           ^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/runners.py", line 118, in run
    return self._loop.run_until_complete(task)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 641, in run_until_complete
    self.run_forever()
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/asyncio/base_events.py", line 614, in run_forever
    events._set_running_loop(None)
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
  File "/home/xush/.hermes/hermes-agent/hermes_cli/tui/kitty_graphics.py", line 343, in _cell_px
    result = fcntl.ioctl(1, _TIOCGWINSZ, buf)
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
OSError: [Errno 5] Input/output error
09:00:31 DEBUG cli: TTE frame producer cancelled at teardown
Traceback (most recent call last):
  File "/home/xush/.hermes/hermes-agent/cli.py", line 3573, in _play_tte_in_output_panel
    _queue_frame(rich_frame)
  File "/home/xush/.hermes/hermes-agent/cli.py", line 3550, in _queue_frame
    app.call_from_thread(_drain_latest)
  File "/home/xush/.hermes/hermes-agent/venv/lib/python3.11/site-packages/textual/app.py", line 1806, in call_from_thread
    result = future.result()
             ^^^^^^^^^^^^^^^
  File "/home/xush/.local/share/uv/python/cpython-3.11.13-linux-x86_64-gnu/lib/python3.11/concurrent/futures/_base.py", line 454, in result
    raise CancelledError()
concurrent.futures._base.CancelledError
