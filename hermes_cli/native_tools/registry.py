"""Session-scoped native probes, selection, settings, and diagnostics."""

import json
import logging
import os
import threading
import time
import uuid
from dataclasses import dataclass, field, replace

from . import execution
from .descriptors import BACKEND_ORDER, DEFAULT_SETTINGS, REFERENCES, validate_settings
from .execution import ExecutionError, HostExecutor, PROBE_BYTES, check_deadline


_log = logging.getLogger(__name__)
_HOST_SESSION = uuid.uuid4().hex
_UNSET = object()
DEMOTION_FAILURES = 3


@dataclass(frozen=True)
class Context:
    plane: str
    session_id: str
    cwd: str
    generation: object
    executor: object
    cancel: object = field(default_factory=threading.Event)

    @classmethod
    def host(cls, cwd=None, generation=None, cancel=None):
        return cls("host", _HOST_SESSION, os.path.abspath(cwd or os.getcwd()), generation,
                   HostExecutor(), cancel if cancel is not None else threading.Event())


@dataclass(frozen=True)
class Request:
    payload: object
    backend: str | None = None


@dataclass(frozen=True)
class Attempt:
    descriptor: str
    outcome: str
    exit_code: int | None = None


@dataclass(frozen=True)
class Result:
    ok: bool
    value: object
    capability: str
    plane: str
    session_id: str
    generation: object
    descriptor: str | None
    attempts: tuple[Attempt, ...]
    reason: str | None = None


@dataclass(frozen=True)
class Probe:
    path: str | None = None
    version: str = "unknown"
    pin_state: str = "unknown"
    outcome: str = "missing"
    exit_code: int | None = None


@dataclass
class _ProbeSlot:
    done: threading.Event = field(default_factory=threading.Event)
    cancel: threading.Event = field(default_factory=threading.Event)
    waiters: int = 0
    result: Probe | None = None


class _Cancellation:
    """Combine caller and registry cancellation without changing caller state."""

    def __init__(self, caller, owned):
        self.caller = caller
        self.owned = owned

    def is_set(self):
        return self.caller.is_set() or self.owned.is_set()


def on_textual_loop():
    from textual._context import active_app

    app = active_app.get(None)
    return app is not None and app._thread_id == threading.get_ident()


def no_bench_report(capability, context):
    """The bench owner replaces this adapter when its implementation exists."""
    return (), frozenset()


class Registry:
    def __init__(self, descriptors=None, settings=_UNSET, order=None, references=None,
                 eligibility=no_bench_report, managed_lookup=_UNSET):
        from .descriptors import default_descriptors
        from .pins import managed_lookup_argv as pinned_lookup

        self.descriptors = tuple(default_descriptors() if descriptors is None else descriptors)
        self.order = dict(BACKEND_ORDER if order is None else order)
        self.references = dict(REFERENCES if references is None else references)
        self._descriptors = {(d.capability, d.identity): d for d in self.descriptors}
        if len(self._descriptors) != len(self.descriptors):
            raise ValueError("Duplicate native descriptor")
        self.eligibility = eligibility
        self.managed_lookup = pinned_lookup if managed_lookup is _UNSET else managed_lookup
        self._lock = threading.RLock()
        self._settings = {key: value for key, value in DEFAULT_SETTINGS.items()
                          if key == "registry_enabled" or key.upper() in self.order}
        self._probes = {}
        self._failures = {}
        self._last = {}
        self._closed = set()
        self._active = {}
        self.setting_errors = self.update_settings({} if settings is _UNSET else settings)

    @property
    def settings(self):
        with self._lock:
            return dict(self._settings)

    def update_settings(self, settings):
        updates, errors = validate_settings(settings, self._descriptors)
        with self._lock:
            self._settings.update(updates)
        for error in errors:
            _log.error(error)
        return errors

    def _context_error(self, context):
        if (not isinstance(context, Context) or not isinstance(context.plane, str)
                or context.plane not in {"host", "environment"}
                or not isinstance(context.session_id, str) or not context.session_id
                or not isinstance(context.cwd, str) or not os.path.isabs(context.cwd)
                or not callable(getattr(context.cancel, "is_set", None))):
            return "invalid_request"
        if on_textual_loop():
            return "wrong_thread"
        if context.cancel.is_set() or (context.plane, context.session_id) in self._closed:
            return "cancelled"
        executor = context.executor
        if context.plane == "environment" and getattr(executor, "bounded_cleanup", False) is not True:
            return "unsupported_executor"
        if (context.plane not in getattr(executor, "supported_planes", ())
                or not callable(getattr(executor, "resolve", None))
                or not callable(getattr(executor, "run", None))):
            return "unsupported_executor"
        return None

    def _admit(self, context):
        with self._lock:
            owned = threading.Event()
            prefix = (context.plane, context.session_id)
            if prefix in self._closed:
                owned.set()
            else:
                self._active.setdefault(prefix, set()).add(owned)
            return replace(context, cancel=_Cancellation(context.cancel, owned)), owned

    def _finish(self, context, owned):
        with self._lock:
            prefix = (context.plane, context.session_id)
            active = self._active.get(prefix)
            if active is not None:
                active.discard(owned)
                if not active:
                    del self._active[prefix]

    def _dispatch(self, context):
        with self._lock:
            if context.cancel.is_set() or (context.plane, context.session_id) in self._closed:
                raise ExecutionError("cancelled")

    def _probe(self, descriptor, context):
        with self._lock:
            if context.cancel.is_set() or (context.plane, context.session_id) in self._closed:
                raise ExecutionError("cancelled")
            if descriptor.executable is None:
                return Probe(outcome="success") if descriptor.adapter else Probe()
            if getattr(context.executor, "bounded_cleanup", False) is not True:
                return Probe(outcome="unsupported_executor")
            key = (context.plane, context.session_id, descriptor.executable)
            slot = self._probes.get(key)
            if slot is None:
                slot = _ProbeSlot()
                self._probes[key] = slot
                threading.Thread(target=self._resolve_probe, args=(descriptor, context, slot), daemon=True).start()
            slot.waiters += 1
        try:
            while not slot.done.wait(0.01):
                if context.cancel.is_set():
                    raise ExecutionError("cancelled")
            if slot.result.outcome == "unsupported_executor":
                return slot.result
            self._dispatch(context)
            return slot.result
        finally:
            abandoned = False
            with self._lock:
                slot.waiters -= 1
                if not slot.waiters and (not slot.done.is_set() or slot.result.outcome == "cancelled"):
                    slot.cancel.set()
                    abandoned = True
            if abandoned:
                # Conforming executors stop all owned work before completing.
                slot.done.wait()
                with self._lock:
                    if self._probes.get(key) is slot and slot.result.outcome != "unsupported_executor":
                        del self._probes[key]
                if slot.result.outcome == "unsupported_executor":
                    raise ExecutionError("unsupported_executor")

    def _resolve_probe(self, descriptor, context, slot):
        started = time.monotonic()
        budget, cleanup = execution.PROBE_SECONDS, execution.CLEANUP_SECONDS
        deadline = started + budget
        managed = context.plane == "host" and self.managed_lookup is not None
        result = Probe()
        try:
            if managed and budget <= 2 * cleanup:
                raise ExecutionError("timeout")
            for source in (("managed", "path") if managed else ("path",)):
                stage_deadline = started + budget / 2 if source == "managed" else deadline
                try:
                    check_deadline(stage_deadline, slot.cancel)
                    candidate = None
                    if source == "managed":
                        output = context.executor.run(
                            self.managed_lookup(descriptor.executable),
                            os.path.dirname(os.path.dirname(os.path.dirname(__file__))), None,
                            stage_deadline, PROBE_BYTES, PROBE_BYTES, slot.cancel,
                        )
                        if not output.cleaned_up:
                            raise ExecutionError("unsupported_executor")
                        if output.exit_code == 1:
                            continue
                        if output.exit_code != 0:
                            raise ExecutionError("launch_error", output.exit_code)
                        try:
                            candidate = json.loads(output.stdout.decode("ascii"))
                            if (not isinstance(candidate, list) or len(candidate) != 2
                                    or any(not isinstance(value, str) or not value for value in candidate)
                                    or not os.path.isabs(candidate[0])):
                                raise ValueError("invalid_lookup_pair")
                        except (ValueError, UnicodeError):
                            raise ExecutionError("launch_error") from None
                        path = candidate[0]
                    else:
                        path = context.executor.resolve(descriptor.executable, stage_deadline, slot.cancel)
                    check_deadline(stage_deadline, slot.cancel)
                    if not path:
                        continue
                    output = context.executor.run([path, "--version"], context.cwd, None, stage_deadline,
                                                  PROBE_BYTES, PROBE_BYTES, slot.cancel)
                    if not output.cleaned_up:
                        raise ExecutionError("unsupported_executor")
                    if output.exit_code != 0:
                        raise ExecutionError("exit_error", output.exit_code)
                    try:
                        version = descriptor.version(output.stdout or output.stderr)
                    except Exception:
                        raise ExecutionError("parse_error", output.exit_code) from None
                    pinned = candidate is not None and version == candidate[1]
                    if candidate is not None and not pinned:
                        _log.warning("Managed native version differs from pin: %s", descriptor.executable)
                    result = Probe(path, version, "pinned" if pinned else "unpinned", "success", output.exit_code)
                    break
                except Exception as error:
                    if not isinstance(error, ExecutionError):
                        error = ExecutionError("launch_error")
                    try:
                        raise ExecutionError(error.outcome, error.exit_code) from None
                    except ExecutionError:
                        _log.warning("Native probe failed: %s (%s)", descriptor.identity,
                                     getattr(error, "original_outcome", None) or error.outcome, exc_info=True)
                    result = Probe(outcome=error.outcome, exit_code=error.exit_code)
                    if error.outcome in {"cancelled", "unsupported_executor"}:
                        break
        except ExecutionError as error:
            _log.warning("Native resolution failed: %s", descriptor.identity, exc_info=True)
            result = Probe(outcome=error.outcome, exit_code=error.exit_code)
        finally:
            slot.result = result
            slot.done.set()

    def refresh(self, capability, context):
        """Clear only the measured capability's state in its execution session."""
        prefix = (context.plane, context.session_id)
        executables = {d.executable for d in self.descriptors if d.capability == capability}
        with self._lock:
            if prefix in self._closed:
                return
            for key in list(self._probes):
                if key[:2] == prefix and key[2] in executables:
                    self._probes.pop(key)
            for key in list(self._failures):
                if key[:2] == prefix and key[2] == capability:
                    del self._failures[key]

    def release_session(self, plane, session_id):
        with self._lock:
            prefix = (plane, session_id)
            self._closed.add(prefix)
            for cancel in self._active.pop(prefix, ()):
                cancel.set()
            for store in (self._probes, self._failures, self._last):
                for key in list(store):
                    if key[:2] == (plane, session_id):
                        value = store.pop(key)
                        if isinstance(value, _ProbeSlot):
                            value.cancel.set()

    def _ordered(self, capability, setting, context, exact=None):
        if exact is not None:
            return (exact,)
        registered = self.order[capability]
        ranking, rejected = self.eligibility(capability, context) if setting == "auto" else ((), ())
        preferred = tuple(ranking) if setting == "auto" else (setting,)
        sequence = (*preferred, self.references.get(capability), *registered)
        return tuple(dict.fromkeys(name for name in sequence if name in registered and name not in rejected))

    def call(self, capability, request, context):
        if isinstance(context, Context) and self._context_error(context) is None:
            derived, owned = self._admit(context)
            try:
                return self._call(capability, request, derived)
            finally:
                self._finish(context, owned)
        return self._call(capability, request, context)

    def _call(self, capability, request, context):
        def failure(reason, attempts=()):
            return Result(False, None, capability, getattr(context, "plane", None),
                          getattr(context, "session_id", None), getattr(context, "generation", None),
                          None, tuple(attempts), reason)

        with self._lock:
            error = self._context_error(context)
        if error:
            return failure(error)
        if (not isinstance(capability, str) or capability not in self.order
                or not isinstance(request, Request)
                or (request.backend is not None and (not isinstance(request.backend, str)
                    or (capability, request.backend) not in self._descriptors))):
            return failure("invalid_request")
        with self._lock:
            setting = self._settings[capability.lower()]
            order = self._ordered(capability, setting, context, request.backend)
        eligible = []
        for name in order:
            descriptor = self._descriptors.get((capability, name))
            if descriptor is None or descriptor.interactive or context.plane not in descriptor.planes:
                if request.backend is not None:
                    return failure("invalid_request")
                continue
            try:
                valid = descriptor.validate is not None and descriptor.validate(request.payload)
            except Exception:
                # Validation errors reject the request; request contents stay private.
                valid = False
            if valid:
                eligible.append(descriptor)
            elif request.backend is not None:
                return failure("invalid_request")
        if not eligible:
            return failure("invalid_request")
        attempts = []
        invoked = False
        for descriptor in eligible:
            if context.cancel.is_set():
                return failure("cancelled", attempts)
            key = (context.plane, context.session_id, capability, descriptor.identity)
            with self._lock:
                demoted = self._failures.get(key, 0) >= DEMOTION_FAILURES
            if demoted:
                attempts.append(Attempt(descriptor.identity, "demoted"))
                continue
            if descriptor.executable is not None and getattr(context.executor, "bounded_cleanup", False) is not True:
                attempts.append(Attempt(descriptor.identity, "unsupported_executor"))
                if request.backend is not None:
                    return failure("unsupported_executor", attempts)
                continue
            try:
                probe = self._probe(descriptor, context)
            except ExecutionError as error:
                return failure(error.outcome, attempts)
            if probe.outcome != "success":
                if probe.outcome in {"cancelled", "unsupported_executor"}:
                    return failure(probe.outcome, attempts)
                attempts.append(Attempt(descriptor.identity, probe.outcome, probe.exit_code))
                continue
            exit_code = None
            invoked = True
            try:
                deadline = time.monotonic() + descriptor.seconds
                check_deadline(deadline, context.cancel)
                self._dispatch(context)
                if descriptor.adapter:
                    value = descriptor.adapter(request.payload, context, deadline)
                else:
                    job = descriptor.build(request.payload)
                    output = context.executor.run([probe.path, *job.argv], context.cwd, job.stdin_bytes,
                                                  deadline, descriptor.stdout_limit, descriptor.stderr_limit, context.cancel)
                    exit_code = output.exit_code
                    if not output.cleaned_up:
                        raise ExecutionError("unsupported_executor")
                    if exit_code not in descriptor.accepted_exits:
                        raise ExecutionError("exit_error", exit_code)
                    try:
                        value = descriptor.parse(output)
                    except Exception:
                        raise ExecutionError("parse_error", exit_code) from None
                check_deadline(deadline, context.cancel)
            except Exception as error:
                if not isinstance(error, ExecutionError):
                    error = ExecutionError("launch_error", exit_code)
                try:
                    raise error from None
                except ExecutionError:
                    _log.warning("Native invocation failed: %s (%s)", descriptor.identity,
                                 getattr(error, "original_outcome", None) or error.outcome, exc_info=True)
                if error.outcome in {"cancelled", "unsupported_executor"}:
                    return failure(error.outcome, attempts)
                with self._lock:
                    if context.cancel.is_set() or (context.plane, context.session_id) in self._closed:
                        return failure("cancelled", attempts)
                    self._failures[key] = self._failures.get(key, 0) + 1
                attempts.append(Attempt(descriptor.identity, error.outcome, error.exit_code))
                continue
            attempts.append(Attempt(descriptor.identity, "success", exit_code))
            with self._lock:
                if context.cancel.is_set() or (context.plane, context.session_id) in self._closed:
                    return failure("cancelled", attempts)
                self._last[(context.plane, context.session_id, capability)] = descriptor.identity
            return Result(True, value, capability, context.plane, context.session_id,
                          context.generation, descriptor.identity, tuple(attempts))
        reason = "unavailable" if request.backend is not None and not invoked else "exhausted"
        return failure(reason, attempts)

    def status(self, context):
        if isinstance(context, Context) and self._context_error(context) is None:
            derived, owned = self._admit(context)
            try:
                return self._status(derived)
            finally:
                self._finish(context, owned)
        return self._status(context)

    def _status(self, context):
        error = self._context_error(context)
        settings = self.settings
        rows = []
        for descriptor in self.descriptors:
            if descriptor.interactive or context.plane not in descriptor.planes:
                continue
            key = (context.plane, context.session_id, descriptor.capability, descriptor.identity)
            probe = Probe()
            if not error:
                try:
                    probe = self._probe(descriptor, context)
                    if (probe.outcome == "unsupported_executor"
                            and getattr(context.executor, "bounded_cleanup", False) is True):
                        error = "unsupported_executor"
                except ExecutionError as failure:
                    # Status exposes the stable error instead of request data.
                    error = failure.outcome
            with self._lock:
                if (context.plane, context.session_id) in self._closed:
                    error = error if error == "unsupported_executor" else "cancelled"
                    probe = Probe()
                count = self._failures.get(key, 0)
                last = self._last.get(key[:3])
            rows.append({
                "capability": descriptor.capability, "descriptor": descriptor.identity,
                "plane": context.plane, "session_id": context.session_id,
                "requested_setting": settings[descriptor.capability.lower()],
                "prospective_selection": None, "path": probe.path, "version": probe.version,
                "pin_state": probe.pin_state, "available": not error and probe.outcome == "success",
                "failure_count": count, "demoted": count >= DEMOTION_FAILURES,
                "degraded_reason": error or (None if probe.outcome == "success" else probe.outcome),
                "last_actual_backend": last,
            })
        for capability in self.order:
            order = self._ordered(capability, settings[capability.lower()], context) if not error else ()
            available = {r["descriptor"] for r in rows if r["capability"] == capability and r["available"] and not r["demoted"]}
            selected = next((name for name in order if name in available), None)
            for row in rows:
                if row["capability"] == capability and row["path"] is not None:
                    row["prospective_selection"] = selected
        with self._lock:
            if (context.plane, context.session_id) in self._closed:
                for row in rows:
                    row.update(available=False, path=None, version="unknown", pin_state="unknown",
                               prospective_selection=None, failure_count=0, demoted=False,
                               last_actual_backend=None, degraded_reason=(
                                   "unsupported_executor" if error == "unsupported_executor" else "cancelled"))
        return rows
