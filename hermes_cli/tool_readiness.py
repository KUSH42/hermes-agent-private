"""Process-local discovery gate owned by the interactive CLI."""

import logging
import threading

_log = logging.getLogger(__name__)


class ToolReadiness:
    """Share one discovery result without blocking local presentation."""

    def __init__(self, deferred=False):
        self.deferred = deferred
        self._condition = threading.Condition()
        self._reload_lock = threading.Lock()
        self._thread = None
        self._job_kind = None
        self._app = None
        self._retired = False
        self._waiting = False
        self._cancelled = False
        self._error_message = ""
        self.enabled = ()
        self._failures = ()
        if deferred:
            from tools.mcp_tool import get_mcp_readiness
            self.enabled, _ = get_mcp_readiness()
        self._state = "pending" if self.enabled else "ready"

    def snapshot(self):
        with self._condition:
            return self._state, self._failures, self._waiting

    def start(self):
        with self._condition:
            if self._retired or not self.deferred:
                return
            if self._state == "failed":
                self._state = "pending"
                self._job_kind = "retry"
            elif self._state == "pending" and self._thread is None:
                self._job_kind = "initial"
            else:
                return
            self._thread = threading.Thread(target=self._discover, daemon=True,
                                            name="hermes-tool-discovery")
            self._thread.start()
        self._publish()

    def _discover(self):
        try:
            from tools.mcp_tool import discover_mcp_tools
            discover_mcp_tools()
            self._settle()
        except Exception:
            _log.exception("Tool discovery failed")
            self._settle(failed=True)

    def _settle(self, failed=False):
        if failed:
            state, failures = "failed", ()
        else:
            from tools.mcp_tool import get_mcp_readiness
            enabled, failures = get_mcp_readiness()
            state = "ready_with_failures" if failures else "ready"
        with self._condition:
            if self._retired:
                return
            if not failed:
                self.enabled = enabled
            self._state, self._failures = state, failures
            self._condition.notify_all()
        self._publish()

    def wait_for_turn(self):
        if not self.deferred:
            return True
        with self._condition:
            if self._retired:
                return False
            self._cancelled = False
            self._waiting = True
        self._publish()
        try:
            with self._condition:
                self._condition.wait_for(lambda: self._retired or self._cancelled or
                                         self._state in ("ready", "ready_with_failures"))
                return not (self._retired or self._cancelled)
        finally:
            with self._condition:
                self._waiting = False
            self._publish()

    def cancel_wait(self):
        with self._condition:
            if not self._waiting:
                return False
            self._cancelled = True
            self._condition.notify_all()
        return True

    def wait_until_settled(self):
        with self._condition:
            self._condition.wait_for(lambda: self._retired or self._state != "pending")
            return not self._retired

    def reload(self, operation):
        """Serialize existing reloads and share failed-discovery replacements."""
        with self._condition:
            retry = self._state == "failed" or (
                self._state == "pending" and self._job_kind == "retry")
        if retry:
            self.start()
            return self.wait_until_settled() and self.snapshot()[0] != "failed"
        if not self.wait_until_settled():
            return False
        with self._reload_lock:
            if not self.wait_until_settled():
                return False
            with self._condition:
                if self._state == "failed":
                    retry = True
                else:
                    self._state = "pending"
                    self._job_kind = "reload"
            if retry:
                self.start()
                return self.wait_until_settled() and self.snapshot()[0] != "failed"
            self._publish()
            try:
                result = operation()
                self._settle(failed=result is False)
                return result is not False and not self._retired
            except Exception:
                _log.exception("Tool reload failed")
                self._settle(failed=True)
                return False

    def attach(self, app):
        with self._condition:
            if self._retired:
                return
            self._app = app
        self._publish()

    def retire(self):
        with self._condition:
            self._retired = True
            self._app = None
            self._condition.notify_all()

    def _publish(self):
        with self._condition:
            if self._retired or self._app is None:
                return
            app = self._app
        from hermes_cli.tui.services._thread_utils import safe_call_from_thread
        safe_call_from_thread(app, self._apply, app)

    def _apply(self, app):
        with self._condition:
            if self._retired or self._app is not app:
                return
            state, failures, waiting = self.snapshot()
        app.tool_readiness = (("Waiting for tools…" if waiting else "Connecting tools…")
                              if state == "pending" else "")
        error = ""
        if state == "failed":
            error = "Tool setup failed · /reload-mcp to retry"
        elif state == "ready_with_failures":
            error = "Some tools are unavailable: " + ", ".join(failures)
        if error:
            if app.status_error != error:
                app._svc_theme.set_status_error(error)
            self._error_message = error
        elif self._error_message and app.status_error == self._error_message:
            app.status_error = ""
            self._error_message = ""
