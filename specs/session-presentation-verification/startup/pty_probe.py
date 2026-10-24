"""Prove held discovery through the public Hermes executable and a Linux PTY."""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import signal
import struct
import subprocess
import sys
import termios
import time
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def install():
    """Install observers and a provider stub in the scratch-profile child only."""
    import cli
    from hermes_cli.tui.app import HermesApp
    from textual.screen import Screen

    case = Path(os.environ["SPR_STARTUP_CASE"])
    baseline = case / "baseline-main.py"
    if baseline.exists():
        import importlib.util
        spec = importlib.util.spec_from_file_location("hermes_cli.main", baseline)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    marker_fd = int(os.environ["SPR_STARTUP_MARKERS"])

    def mark(stage, **values):
        os.write(marker_fd, (json.dumps(dict(stage=stage, time=time.monotonic(),
                                            **values)) + "\n").encode())

    mark("python.entry", interpreter=sys.executable)
    credentials = cli.HermesCLI._ensure_runtime_credentials

    def ensure(instance):
        mark("credentials")
        if os.environ.get("SPR_STARTUP_SEND") == "1" and not real_provider:
            instance.api_key = "synthetic-fixture-key"
            return True
        return credentials(instance)

    cli.HermesCLI._ensure_runtime_credentials = ensure
    original_chat = cli.HermesCLI.chat

    def chat(instance, *args, **kwargs):
        mark("chat.enter")
        try:
            return original_chat(instance, *args, **kwargs)
        finally:
            mark("chat.return")

    cli.HermesCLI.chat = chat
    original_command = cli.HermesCLI.process_command

    def command(instance, text):
        mark("command.enter", command=text)
        result = original_command(instance, text)
        mark("command.return", command=text, result=result)
        return result

    cli.HermesCLI.process_command = command
    original_submit = HermesApp.on_hermes_input_submitted

    def submitted(app, event):
        mark("input.submitted", text=event.value)
        return original_submit(app, event)

    HermesApp.on_hermes_input_submitted = submitted
    from hermes_cli.tui.services.stream_ingress import StreamIngress
    original_insert = StreamIngress._insert

    def insert(ingress, event, *args, **kwargs):
        result = original_insert(ingress, event, *args, **kwargs)
        if not result.accepted:
            mark("stream.rejected", kind=event.kind, reason=result.reason,
                 event_identity=[event.session_id, event.session_generation,
                                 event.capture_generation, event.turn_id],
                 current_identity=list(ingress._identity()))
        return result

    StreamIngress._insert = insert

    class ProviderStub:
        def __init__(self, **kwargs):
            self.session_id = kwargs["session_id"]
            self.tools = cli.get_tool_definitions(
                enabled_toolsets=kwargs.get("enabled_toolsets"), quiet_mode=True)
            self.context_compressor = SimpleNamespace(context_length=8192)
            mark("schema", tools=[tool["function"]["name"] for tool in self.tools])

        def run_conversation(self, **kwargs):
            mark("provider.stub", prompt=kwargs["user_message"])
            return dict(final_response="", messages=[*kwargs["conversation_history"],
                        {"role": "user", "content": kwargs["user_message"]}],
                        completed=True, api_calls=0)

        def interrupt(self):
            mark("provider.interrupt")

    real_provider = os.environ.get("SPR_STARTUP_REAL") == "1"
    if real_provider:
        class ObservedAgent(cli.AIAgent):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                mark("schema", tools=[tool["function"]["name"] for tool in self.tools])

            def run_conversation(self, **kwargs):
                mark("provider.real", prompt=kwargs["user_message"])
                result = super().run_conversation(**kwargs)
                mark("provider.return", api_calls=result.get("api_calls"),
                     completed=result.get("completed"),
                     response_present=bool(result.get("final_response")))
                return result

        cli.AIAgent = ObservedAgent
    else:
        cli.AIAgent = ProviderStub
    original = Screen._compositor_refresh
    announced = False

    def capture(app, phase):
        composer = app.query_one("#input-area")
        panel = app._output_panel
        if phase == "provider.follow":
            panel.action_scroll_end()
        rows = [strip.text for strip in app.screen._compositor.render_strips()]
        (case / f"{phase}.cells.json").write_text(json.dumps(rows), encoding="utf-8")
        gate = app.cli._tool_readiness
        service = app._svc_transcript
        messages = app.cli._session_db.get_messages(app.cli.session_id)
        mark(phase, input=composer.text, size=list(app.size),
             gate=list(gate.snapshot()), scroll=float(panel.scroll_y),
             entries=list(panel.history_window.views) if panel.history_window else [],
             model_user_messages=sum(message["role"] == "user" for message in messages),
             model_assistant_messages=sum(message["role"] == "assistant" for message in messages),
             expected_assistant_saved=any(message["role"] == "assistant" and
                 message.get("content") == "LOCAL_PROVIDER_OK" for message in messages),
             archive_turn=service.turn_id,
             agent_running=app.agent_running, cli_agent_running=app.cli._agent_running,
             selected=bool(app.theming.get_selected_text()),
             pending_input=app.cli._pending_input.qsize())
        if phase == "baseline.exit":
            app.exit()

    def refresh(screen):
        nonlocal announced
        result = original(screen)
        app = screen.app
        if not announced and isinstance(app, HermesApp) and not app._unmounting:
            try:
                composer = app.query_one("#input-area")
                if (composer.region.width and (app.tool_readiness or baseline.exists()) and
                        app._svc_transcript.ready and app._output_panel.history_window and
                        app._output_panel.history_window.views and
                        any("saved-history-" in strip.text for strip in
                            screen._compositor.render_strips())):
                    announced = True
                    capture(app, "local.ready")
            except Exception:
                import logging
                logging.getLogger(__name__).exception("Startup paint observer failed")
                raise
        return result

    Screen._compositor_refresh = refresh

    def snapshot(*_):
        app = cli._hermes_app
        if app is not None and app._loop is not None:
            phase = (case / "request").read_text(encoding="utf-8")
            app._loop.call_soon_threadsafe(app.call_after_refresh, capture, app, phase)

    signal.signal(signal.SIGUSR1, snapshot)


def server(case):
    request = json.loads(sys.stdin.readline())
    (case / "handshake.held").touch()
    while not (case / "release").exists():
        time.sleep(0.01)
    print(json.dumps(dict(jsonrpc="2.0", id=request["id"], result=dict(
        protocolVersion=request["params"]["protocolVersion"], capabilities={"tools": {}},
        serverInfo={"name": "synthetic", "version": "1.0"}))), flush=True)
    for line in sys.stdin:
        request = json.loads(line)
        if request.get("method") == "tools/list":
            print(json.dumps(dict(jsonrpc="2.0", id=request["id"], result={"tools": [{
                "name": "ping", "description": "Synthetic local tool",
                "inputSchema": {"type": "object", "properties": {}},
            }]})), flush=True)


def run(out, width, height, send, before=None, commands=False, *, real_model=None):
    from tests.tui.test_transcript_store import make_store, batch
    case = out / f"{width}x{height}-{'send' if send else 'held-exit'}"
    case.mkdir(parents=True, exist_ok=False)
    home = case / "home"
    home.mkdir()
    if before:
        (case / "baseline-main.py").write_bytes(subprocess.check_output(
            ["git", "show", f"{before}:hermes_cli/main.py"], cwd=REPO))
    db, store = make_store(home)
    for index in range(80):
        store.append_batch("synthetic-capture", index + 1,
                           batch(f"saved-history-{index:03d}", f"e{index}",
                                 f"s{index}", f"p{index}"))
    db.close()
    config = dict(model=dict(default="synthetic-model", provider="custom",
                             base_url="http://127.0.0.1:9/v1"),
                  display=dict(startup_text_effect=dict(enabled=False),
                               startup_logo_text_effect=dict(enabled=False)),
                  tui=dict(reduced_motion=True),
                  onboarding=dict(seen=dict(openclaw_residue_cleanup=True)),
                  mcp_servers={"synthetic": {"command": sys.executable,
                      "args": [str(Path(__file__).resolve()), "--server", str(case)],
                      "env": {"PYTHONPATH": str(REPO)},
                      "sampling": {"enabled": False}}})
    if real_model is not None:
        assert send and commands and before is None
        config["model"] = real_model
    (home / "config.yaml").write_text(json.dumps(config), encoding="utf-8")
    inject = case / "inject"
    inject.mkdir()
    (inject / "sitecustomize.py").write_text("from pty_probe import install\ninstall()\n", encoding="utf-8")
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", height, width, 0, 0))
    reader, writer = os.pipe()
    os.set_blocking(reader, False)
    env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG", "LC_ALL") if key in os.environ}
    env.update(HERMES_HOME=str(home), XDG_CACHE_HOME=str(case / "cache"), TERM="xterm-256color",
               HERMES_CLIPBOARD="0", TIRITH_ENABLED="false", SPR_STARTUP_CASE=str(case),
               SPR_STARTUP_MARKERS=str(writer), SPR_STARTUP_SEND=str(int(send)),
               SPR_STARTUP_REAL=str(int(real_model is not None)),
               PYTHONPATH=os.pathsep.join((str(inject), str(HERE), str(REPO))))
    started = time.monotonic()
    child = subprocess.Popen([str(REPO / "venv/bin/hermes"), "--resume", "synthetic-session"],
                             cwd=REPO, env=env, stdin=slave, stdout=slave, stderr=slave,
                             pass_fds=(writer,), start_new_session=True)
    os.close(slave)
    os.close(writer)
    raw = bytearray()
    markers, buffer = [], b""
    trial_deadline = started + 30

    def pump():
        nonlocal buffer
        for fd in select.select([master, reader], [], [], 0.02)[0]:
            try:
                data = os.read(fd, 65536)
            except OSError:
                continue  # Linux reports EIO after the owned PTY closes.
            if fd == master:
                raw.extend(data)
            else:
                buffer += data
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    markers.append(json.loads(line))

    def wait(stage):
        while time.monotonic() < trial_deadline:
            pump()
            if commands:
                rejected = [marker for marker in markers if marker["stage"] == "stream.rejected"]
                assert not rejected, f"Required command output rejected: {rejected}"
            found = [marker for marker in markers if marker["stage"] == stage]
            if found:
                return found[-1]
            assert child.poll() is None, f"Public Hermes exited before {stage}"
        raise AssertionError(f"Public startup missed the 30-second deadline at {stage}")

    def snapshot(phase):
        (case / "request").write_text(phase, encoding="utf-8")
        os.kill(child.pid, signal.SIGUSR1)
        return wait(phase)

    try:
        if before:
            while time.monotonic() < trial_deadline:
                pump()
                assert not any(marker["stage"] == "local.ready" for marker in markers)
                assert child.poll() is None
            assert (case / "handshake.held").exists()
            markers.append(dict(stage="baseline.deadline", time=time.monotonic(),
                                painted=False, revision=before))
            (case / "release").touch()
            trial_deadline = time.monotonic() + 30
        ready = wait("local.ready")
        if before:
            snapshot("baseline.exit")
            deadline = time.monotonic() + 23
            while child.poll() is None and time.monotonic() < deadline:
                pump()
            assert child.poll() == 0
            return dict(case=case.name, before_revision=before,
                        baseline_dispatch_sha256=hashlib.sha256(
                            (case / "baseline-main.py").read_bytes()).hexdigest(),
                        missed_initial_deadline=True,
                        painted_after_release_ms=(ready["time"] - started) * 1000,
                        returncode=child.returncode, markers=markers)
        assert (case / "handshake.held").exists()
        assert not (case / "release").exists()
        assert ready["gate"][0] == "pending"
        assert "saved-history-" in (case / "local.ready.cells.json").read_text(encoding="utf-8")
        os.write(master, b"synthetic draft")
        for _ in range(15):
            pump()
        assert snapshot("typed")["input"] == "synthetic draft"
        os.write(master, b"\x15")
        for _ in range(10):
            pump()
        cleared = snapshot("cleared")
        assert cleared["input"] == ""
        os.write(master, b"\x1b[<64;10;5M" * 4)
        for _ in range(15):
            pump()
        scrolled = snapshot("scrolled")
        before_rows = json.loads((case / "cleared.cells.json").read_text(encoding="utf-8"))
        after_rows = json.loads((case / "scrolled.cells.json").read_text(encoding="utf-8"))
        assert (scrolled["scroll"] != cleared["scroll"] or
                [row for row in before_rows if "saved-history-" in row] !=
                [row for row in after_rows if "saved-history-" in row])
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 48 if height == 24 else 24,
                                                        160 if width == 80 else 80, 0, 0))
        os.kill(child.pid, signal.SIGWINCH)
        for _ in range(15):
            pump()
        resized = snapshot("resized")
        assert resized["size"] == ([160, 48] if width == 80 else [80, 24])
        assert not any(marker["stage"] in ("credentials", "schema", "provider.stub") for marker in markers)
        if send:
            prompt = ("Reply with exactly LOCAL_PROVIDER_OK. Do not use tools."
                      if real_model is not None else "synthetic prompt")
            os.write(master, (prompt + "\r").encode())
            for _ in range(25):
                pump()
            held = snapshot("send.held")
            attempt = 0
            while not held["gate"][2] and time.monotonic() - started < 30:
                for _ in range(10):
                    pump()
                attempt += 1
                held = snapshot(f"send.held-{attempt}")
            assert held["gate"][2] and held["archive_turn"] is None
            assert not any(marker["stage"] == "credentials" for marker in markers)
            markers.append(dict(stage="harness.release", time=time.monotonic()))
            (case / "release").touch()
            request = wait("provider.real" if real_model is not None else "provider.stub")
            assert request["prompt"] == prompt
            schema = wait("schema")
            assert "mcp_synthetic_ping" in schema["tools"]
            for _ in range(25):
                pump()
            provider_stage = "provider.real" if real_model is not None else "provider.stub"
            assert sum(marker["stage"] == provider_stage for marker in markers) == 1
            if real_model is not None:
                trial_deadline = time.monotonic() + 600
                returned = wait("provider.return")
                assert returned["response_present"] and returned["api_calls"] >= 1
                trial_deadline = time.monotonic() + 30
            wait("chat.return")
            finished = snapshot("send.finished")
            assert not finished["agent_running"] and not finished["cli_agent_running"]
            if real_model is not None:
                assert finished["model_assistant_messages"] >= 1
                assert finished["expected_assistant_saved"]
                snapshot("provider.follow")
                while time.monotonic() < trial_deadline:
                    snapshot("provider.visible")
                    if "LOCAL_PROVIDER_OK" in (case / "provider.visible.cells.json").read_text(encoding="utf-8"):
                        break
                    pump()
                else:
                    raise AssertionError("Saved provider output stays invisible after return to live")
            if commands:
                assert finished["archive_turn"] is None
                os.write(master, b"/status")
                for _ in range(25):
                    pump()
                assert snapshot("command.typed")["input"] == "/status"
                os.write(master, b"\x13")
                wait("command.return")
                assert any(marker["stage"] == "command.return" and
                           marker["command"] == "/status" and marker["result"]
                           for marker in markers)
        if commands:
            os.write(master, b"/quit")
            for _ in range(25):
                pump()
            assert snapshot("quit.typed")["input"] == "/quit"
            os.write(master, b"\x13")
        else:
            os.write(master, b"\x03" if send else b"/quit\r")
        deadline = time.monotonic() + 23
        while child.poll() is None and time.monotonic() < deadline:
            pump()
        assert child.poll() is not None, "Public exit exceeded cleanup's deadline"
        assert child.returncode == 0, f"Public exit returned {child.returncode}"
        if commands and send:
            assert any(marker["stage"] == "command.return" and
                       marker["command"] == "/quit" and not marker["result"]
                       for marker in markers)
            assert not any(marker["stage"] == "stream.rejected" for marker in markers)
        return dict(case=case.name, local_ready_ms=(ready["time"] - started) * 1000,
                    returncode=child.returncode, post_turn_commands=commands,
                    real_provider=real_model is not None,
                    markers=markers)
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(5)
        (case / "terminal.bin").write_bytes(raw)
        (case / "markers.json").write_text(json.dumps(markers, indent=2), encoding="utf-8")
        os.close(master)
        os.close(reader)


if __name__ == "__main__":
    if sys.argv[1] == "--server":
        server(Path(sys.argv[2]))
    else:
        real_model = None
        if "--real-provider" in sys.argv:
            sys.argv.remove("--real-provider")
            assert sys.argv[2:] == ["80x24-send", "--commands"]
            from urllib.request import urlopen
            with urlopen("http://127.0.0.1:8080/v1/models", timeout=15) as response:
                models = json.load(response)["data"]
            assert len(models) == 1, "Select the local server's single loaded model"
            real_model = dict(default=models[0]["id"], provider="custom",
                              base_url="http://127.0.0.1:8080/v1")
        commands = "--commands" in sys.argv
        if commands:
            sys.argv.remove("--commands")
        from run import hashes, limits
        resources, boundary = limits()
        sys.path.insert(0, str(REPO))
        out = Path(sys.argv[1]).resolve()
        out.mkdir(exist_ok=False)
        results = []
        targets = [str(Path(__file__).relative_to(REPO)),
                   "tests/tui/test_transcript_store.py"]
        record = dict(limits=resources, source_hashes=hashes(targets), results=results)
        for width, height in ((80, 24), (160, 48)):
            for send in (False, True):
                name = f"{width}x{height}-{'send' if send else 'held-exit'}"
                if len(sys.argv) > 2 and sys.argv[2] not in ("*", name):
                    continue
                if len(sys.argv) > 3 and send:
                    continue
                results.append(run(out, width, height, send,
                                   before=sys.argv[3] if len(sys.argv) > 3 else None,
                                   commands=commands, real_model=real_model))
                record.update(source_hashes_after=hashes(targets),
                              memory_events=(boundary / "memory.events").read_text(encoding="utf-8"))
                (out / "results.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
                print(results[-1]["case"] + ": passed", flush=True)
