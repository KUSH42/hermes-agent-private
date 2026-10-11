"""Bounded optional animation computation. Workers publish immutable rows; the UI owns Rich objects."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, fields, replace
import logging
import math
import multiprocessing
import re
import threading
import time
import traceback
from types import SimpleNamespace

from hermes_cli.tui.anim_engines import ENGINES, AnimParams

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkerPolicy:
    process_count: int = 2
    owner_limit: int = 64
    result_bytes_max: int = 256 * 1024
    result_runs_max: int = 12000
    aggregate_bytes_max: int = 16 * 1024 * 1024
    catchup_steps: int = 4
    command_slots: int = 128
    reserved_slots: int = 65


WORKER_POLICY = WorkerPolicy()


@dataclass(frozen=True)
class EngineAdapter:
    eligible: bool = False
    stateful: bool = False
    factory: object = None


# Stateful includes retained trail, simulation, and signal state between calls.
_STATEFUL_ENGINES = frozenset({
    "double_helix", "double_helix_lit", "triple_helix", "perlin_flow", "fluid_field",
    "neural_pulse", "flock_swarm", "conway_life", "strange_attractor", "hyperspace",
    "lissajous_weave", "mandala_bloom", "aurora_ribbon", "wave_function", "rope_braid",
    "wireframe_cube", "sierpinski", "plasma", "torus_3d", "matrix_rain",
})
# Enable real adapters only after the C1b conversion acceptance benchmark passes.
ENGINE_ADAPTERS = {key: EngineAdapter(False, key in _STATEFUL_ENGINES, factory)
                   for key, factory in ENGINES.items()}
PARAM_FIELDS = tuple(field.name for field in fields(AnimParams))
SNAPSHOT_FIELDS = (
    "engine_key", "trail_decay", "color", "color_b", "multi_colors",
    "gradient", "hue_shift_speed",
)
ENVELOPE_FIELDS = (
    "kind", "owner_id", "session_id", "session_generation",
    "owner_generation", "config_revision",
)


@dataclass(frozen=True)
class Command:
    kind: str
    owner_id: int = 0
    session_id: str = ""
    session_generation: int = 0
    owner_generation: int = 0
    config_revision: int = 0
    snapshot: tuple = ()
    params: tuple = ()
    tick: int = 0
    render_t: float = 0.0
    alpha: float = 1.0
    fade_in_active: bool = False

    def to_wire(self):
        """Keep process stop and owner release free of unrelated fields."""
        if self.kind == "stop":
            return {"kind": "stop"}
        message = {name: getattr(self, name) for name in ENVELOPE_FIELDS}
        if self.kind in {"create", "update"}:
            message["snapshot"] = self.snapshot
        elif self.kind == "sample":
            for name in ("params", "tick", "render_t", "alpha", "fade_in_active"):
                message[name] = getattr(self, name)
        return message

    @classmethod
    def from_wire(cls, message):
        command = cls(**message)
        command.validate()
        if command.to_wire() != message:
            raise ValueError("unexpected animation wire fields")
        return command

    def validate(self) -> None:
        if self.kind == "stop":
            if self != Command("stop"):
                raise ValueError("stop is process-scoped")
            return
        if self.kind not in {"create", "update", "sample", "release"}:
            raise ValueError("unknown animation command")
        if (type(self.owner_id) is not int or self.owner_id <= 0
                or not isinstance(self.session_id, str)
                or any(type(value) is not int or value < 0 for value in (
                    self.session_generation, self.owner_generation, self.config_revision))):
            raise ValueError("invalid owner envelope")
        if self.kind in {"create", "update"}:
            if tuple(key for key, _ in self.snapshot) != SNAPSHOT_FIELDS:
                raise ValueError("configuration requires a complete snapshot")
            values = dict(self.snapshot)
            if (not isinstance(values["engine_key"], str)
                    or not isinstance(values["multi_colors"], tuple)
                    or not all(isinstance(color, str) for color in values["multi_colors"])
                    or not all(isinstance(values[key], str) for key in ("color", "color_b"))
                    or type(values["gradient"]) is not bool):
                raise ValueError("invalid configuration values")
            for key in ("trail_decay", "hue_shift_speed"):
                if not isinstance(values[key], (int, float)) or not math.isfinite(values[key]):
                    raise ValueError("invalid configuration number")
        elif self.kind == "sample":
            if tuple(key for key, _ in self.params) != PARAM_FIELDS:
                raise ValueError("sample requires all AnimParams fields")
            values = dict(self.params)
            for field in fields(AnimParams):
                value = values[field.name]
                expected = {"int": int, "float": float, "str": str, "bool": bool}.get(field.type, field.type)
                if expected is float:
                    valid = type(value) in (int, float) and math.isfinite(value)
                else:
                    valid = type(value) is expected
                if not valid:
                    raise ValueError("invalid AnimParams field type")
            params = AnimParams(**values)
            if (type(self.tick) is not int or self.tick <= 0 or params.dt <= 0
                    or not math.isfinite(params.t) or not math.isfinite(params.dt)
                    or self.render_t != params.t + params.dt
                    or type(params.width) is not int or type(params.height) is not int
                    or params.width <= 0 or params.height <= 0
                    or not math.isfinite(self.alpha) or not 0 <= self.alpha <= 1
                    or type(self.fade_in_active) is not bool):
                raise ValueError("invalid sample time or geometry")
        # Payloads must contain only immutable plain values.
        def plain(value):
            return type(value) in (str, int, float, bool, type(None)) or (
                type(value) is tuple and all(plain(item) for item in value))
        if not plain(self.snapshot) or not plain(self.params):
            raise ValueError("animation payload is not immutable plain data")


@dataclass(frozen=True)
class Result:
    command: Command
    rows: tuple = ()
    failure: tuple = ()

    @property
    def geometry(self):
        params = dict(self.command.params)
        return params["width"], params["height"]


@dataclass
class Owner:
    command: Command
    process: int
    state: str = "pending"
    tick: int = 0
    released: bool = False
    consumed_tick: int = 0
    visible: bool = True


class CommandQueue:
    """Preserve order while dropping payloads from superseded samples."""

    def __init__(self, policy=WORKER_POLICY):
        self.policy = policy
        self.items = deque()

    def put(self, command: Command) -> bool:
        reserved = command.kind in {"release", "stop"}
        if command.kind == "update":
            for index in range(len(self.items) - 1, -1, -1):
                previous = self.items[index]
                if previous is None or previous.kind != "update":
                    break
                if previous.owner_id == command.owner_id:
                    self.items[index] = command
                    return True
        count = sum((item is not None and item.kind in {"release", "stop"}) == reserved
                    for item in self.items)
        limit = self.policy.reserved_slots if reserved else self.policy.command_slots
        if count >= limit:
            return False
        if command.kind == "sample":
            for index, item in enumerate(self.items):
                if item is not None and item.kind == "sample" and item.owner_id == command.owner_id:
                    self.items[index] = None
        self.items.append(command)
        return True

    def pop(self):
        while self.items:
            item = self.items.popleft()
            if item is not None:
                return item
        return None


class WorkerEngine:
    """One process owns engine mutations, trail state, and row conversion."""

    def __init__(self, command, adapters):
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        from hermes_cli.tui.drawbraille_renderer import DrawbrailleRenderer
        self.adapters = adapters
        self.orchestrator = AnimOrchestrator(SimpleNamespace())
        self.renderer = DrawbrailleRenderer()
        self.last_tick = None
        self.snapshot = {}
        self.configure(command)

    def configure(self, command):
        snapshot = dict(command.snapshot)
        if self.snapshot.get("engine_key") != snapshot["engine_key"]:
            old = self.orchestrator._current_engine_instance
            if old is not None and hasattr(old, "on_reset"):
                old.on_reset()
            adapter = self.adapters[snapshot["engine_key"]]
            if not adapter.eligible or adapter.factory is None:
                raise ValueError("engine has no verified worker adapter")
            self.orchestrator._current_engine_instance = adapter.factory()
            self.orchestrator._external_trail = None
        self.snapshot = snapshot
        self.renderer._resolved_color = snapshot["color"]
        self.renderer._resolved_color_b = snapshot["color_b"]
        self.renderer._resolved_multi_colors = list(snapshot["multi_colors"])
        self.renderer._resolved_multi_color_rgbs = None

    def sample(self, command):
        params = AnimParams(**dict(command.params))
        adapter = self.adapters[self.snapshot["engine_key"]]
        steps = 1 if self.last_tick is None or not adapter.stateful else min(
            WORKER_POLICY.catchup_steps, command.tick - self.last_tick)
        engine = self.orchestrator._current_engine_instance
        for index in range(steps):
            frame = engine.next_frame(replace(params, t=params.t - (steps - 1 - index) * params.dt))
        cfg = SimpleNamespace(trail_decay=self.snapshot["trail_decay"])
        frame = self.orchestrator.apply_external_trail(frame, params, cfg)
        from hermes_cli.tui.drawbraille_renderer import resolve_frame_rows
        rows = resolve_frame_rows(
            frame, command.render_t, self.snapshot["gradient"],
            self.snapshot["hue_shift_speed"], command.alpha, command.fade_in_active,
            self.snapshot["color"], self.snapshot["color_b"], self.snapshot["multi_colors"],
        )
        self.last_tick = command.tick
        return Result(command, rows)


def _worker_main(connection, adapters):
    """Spawn target imports no widgets or application modules."""
    engines = {}
    try:
        while True:
            message = connection.recv()
            command = Command.from_wire(message)
            if command.kind == "stop":
                return
            try:
                command.validate()
                if command.kind == "create":
                    engines[command.owner_id] = WorkerEngine(command, adapters)
                elif command.kind == "update":
                    engines[command.owner_id].configure(command)
                elif command.kind == "release":
                    engine = engines.pop(command.owner_id, None)
                    if engine is not None:
                        engine.orchestrator.reset()
                else:
                    connection.send(("begin", command))
                    connection.send(("result", engines[command.owner_id].sample(command)))
                    continue
                connection.send(("ack", command))
            except Exception as exc:  # il-ex-1-exempt: failure is returned for controller redaction
                # The controller redacts these frame locations before publication.
                frames = tuple(f"{frame.filename}:{frame.lineno}:{frame.name}"
                               for frame in traceback.extract_tb(exc.__traceback__))
                connection.send(("result", Result(command, failure=(type(exc).__name__, *frames))))
    except EOFError:  # il-ex-1-exempt: controller disconnected; worker must exit
        # The controller closed its connection; no UI or storage work remains.
        return
    finally:
        connection.close()


class AnimationWorkerController:
    """UI submissions use a short mailbox lock; only the controller performs I/O."""

    def __init__(self, *, adapters=None, context=None):
        self.adapters = ENGINE_ADAPTERS if adapters is None else adapters
        self.context = context or multiprocessing.get_context("spawn")
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.queues = [CommandQueue() for _ in range(WORKER_POLICY.process_count)]
        self.states = ["unattempted"] * WORKER_POLICY.process_count
        self.owners = {}
        self.results = {}
        self.outcome_ticks = {}
        self.begins = {}
        self.next_id = 0
        self.closed = False
        self.running = {}
        self.row_slots = {}
        self.conversions = {}
        self.displayed = {}
        self.publication_sequence = 0
        self.processes = {}
        self.thread = None

    def request_spawn(self, slot):
        # Caller holds the mailbox lock. Mark the attempt before binding.
        if self.states[slot] == "unattempted":
            self.states[slot] = "pending"
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="animation-controller", daemon=True)
            self.thread.start()
        self.wake.set()

    def create(self, snapshot, session_id="", session_generation=0, owner_generation=0):
        with self.lock:
            if self.closed or len(self.owners) >= WORKER_POLICY.owner_limit:
                return None
            due = next((i for i, state in enumerate(self.states) if state == "unattempted"), None)
            if due is not None:
                self.request_spawn(due)
            available = [i for i, state in enumerate(self.states) if state in {"pending", "live"}]
            if not available:
                return None
            slot = min(available, key=lambda i: (sum(o.process == i for o in self.owners.values()), i))
            self.next_id += 1
            command = Command("create", self.next_id, session_id, session_generation,
                              owner_generation, 0, snapshot)
            try:
                command.validate()
            except Exception:
                _log.exception("invalid animation create")
                return None
            if not self.queues[slot].put(command):
                return None
            owner = Owner(command, slot, state=self.states[slot])
            self.owners[command.owner_id] = owner
            self.wake.set()
            return owner

    def submit(self, owner, command):
        try:
            command.validate()
            if command.owner_id != owner.command.owner_id or (
                    command.session_id, command.session_generation, command.owner_generation) != (
                    owner.command.session_id, owner.command.session_generation, owner.command.owner_generation):
                raise ValueError("command does not belong to owner")
            if command.kind == "sample" and command.tick <= owner.tick:
                raise ValueError("sample tick must increase")
        except Exception:
            _log.exception("invalid animation command")
            self.release(owner)
            return False
        with self.lock:
            accepted = (not self.closed and not owner.released and self.states[owner.process] != "dead"
                        and self.queues[owner.process].put(command))
            if accepted and command.kind == "sample":
                owner.tick = command.tick
        if not accepted:
            self.release(owner)
        self.wake.set()
        return bool(accepted)

    def _usage(self):
        rows = {id(value[0]): value[1] for value in self.row_slots.values()}
        return (sum(rows.values()) + len(self.running) * WORKER_POLICY.result_bytes_max
                + sum(self.conversions.values()) + sum(self.displayed.values()))

    @property
    def retained_bytes(self):
        with self.lock:
            return self._usage()

    def _admit(self, charge):
        if self._usage() + charge <= WORKER_POLICY.aggregate_bytes_max:
            return True
        candidates = sorted(self.row_slots.items(), key=lambda item: (
            self.owners.get(item[0][1]) is not None and self.owners[item[0][1]].visible,
            item[1][2], item[0][1], item[0][0]))
        for key, value in candidates:
            # Accepted rows and rows aliased by another slot cannot be evicted.
            if key[0] == "accepted" or any(
                    other != key and entry[0] is value[0] for other, entry in self.row_slots.items()):
                continue
            self.row_slots.pop(key)
            if key[0] == "mail":
                self.results.pop(key[1], None)
            if self._usage() + charge <= WORKER_POLICY.aggregate_bytes_max:
                return True
        return self._usage() + charge <= WORKER_POLICY.aggregate_bytes_max

    def dispatch(self, command):
        """Reserve the worst-case result before the controller sends a sample."""
        if command.kind != "sample":
            return True
        owner = self.owners.get(command.owner_id)
        if (owner is None or owner.released or command.owner_id in self.running
                or not self._admit(WORKER_POLICY.result_bytes_max)):
            return False
        self.running[command.owner_id] = command
        return True

    def receive(self, result):
        """Receive under the mailbox lock; forged sequences cannot release work."""
        command = result.command
        owner_id = command.owner_id
        owner = self.owners.get(owner_id)
        dispatched = self.running.get(owner_id)
        if dispatched != command:
            return
        self.running.pop(owner_id, None)
        if owner is None or owner.released:
            return
        self.outcome_ticks[owner_id] = command.tick
        self.row_slots.pop(("mail", owner_id), None)
        self.results.pop(owner_id, None)
        try:
            size = validate_result(result)
        except ValueError:
            _log.exception("animation result validation failed (owner=%d)", owner_id)
            result = Result(command, failure=("ValidationError",))
            size = 0
        if size and not self._admit(size):
            return
        self.publication_sequence += 1
        self.results[owner_id] = result
        if not result.failure:
            self.row_slots[("mail", owner_id)] = (result.rows, size, self.publication_sequence)

    def release(self, owner):
        with self.lock:
            owner_id = owner.command.owner_id
            self.results.pop(owner_id, None)
            self.begins.pop(owner_id, None)
            self.outcome_ticks.pop(owner_id, None)
            self.conversions.pop(owner_id, None)
            for key in list(self.row_slots):
                if key[1] == owner_id:
                    self.row_slots.pop(key)
            if owner.released:
                return
            owner.released = True
            if self.closed or self.states[owner.process] == "dead":
                self.owners.pop(owner_id, None)
            else:
                self.queues[owner.process].put(replace(owner.command, kind="release", snapshot=()))
        self.wake.set()

    def read(self, owner, *, geometry=None, config_revision=None, session=None, visible=True):
        with self.lock:
            owner_id = owner.command.owner_id
            state = self.states[owner.process]
            owner.state = state
            owner.visible = visible
            result = self.results.pop(owner_id, None)
            entry = self.row_slots.pop(("mail", owner_id), None)
            if result is None or owner.released:
                return state, None
            command = result.command
            received_tick = self.outcome_ticks.pop(owner_id, None)
            expected = owner.command
            if (received_tick != command.tick or command.kind != "sample" or type(command.tick) is not int
                    or command.tick <= owner.consumed_tick
                    or (command.owner_id, command.session_id, command.session_generation,
                        command.owner_generation) != (expected.owner_id, expected.session_id,
                        expected.session_generation, expected.owner_generation)
                    or (session is not None and session != (command.session_id, command.session_generation))
                    or (geometry is not None and result.geometry != geometry)
                    or (config_revision is not None and command.config_revision != config_revision)):
                return state, None
            # receive() establishes dispatched correspondence before creating the slot.
            if entry is None and not result.failure:
                return state, None
            owner.consumed_tick = command.tick
            if result.failure:
                return state, result
            cached = self.row_slots.get(("cache", owner_id))
            equal = cached is not None and cached[0] == result.rows
            self.row_slots[("accepted", owner_id)] = entry
            if not equal and not self._admit(entry[1]):
                self.row_slots.pop(("accepted", owner_id), None)
                return state, None
            if not equal:
                self.conversions[owner_id] = entry[1]
            return state, result

    def apply(self, owner, result, update):
        """Rich conversion runs outside the lock, inside the UI decoration step."""
        from hermes_cli.tui.drawbraille_renderer import rows_to_text
        owner_id = owner.command.owner_id
        with self.lock:
            entry = self.row_slots.get(("accepted", owner_id))
            if owner.released or entry is None or entry[0] is not result.rows:
                return False
            cached = self.row_slots.get(("cache", owner_id))
            equal = cached is not None and cached[0] == result.rows
        if equal:
            with self.lock:
                self.row_slots[("cache", owner_id)] = entry
                self.row_slots.pop(("accepted", owner_id), None)
                self.conversions.pop(owner_id, None)
            return False
        text = rows_to_text(result.rows)
        update(text)
        with self.lock:
            self.displayed[owner_id] = entry[1]
            self.conversions.pop(owner_id, None)
            self.row_slots[("cache", owner_id)] = entry
            self.row_slots.pop(("accepted", owner_id), None)
        return True

    def discard(self, owner):
        with self.lock:
            self.row_slots.pop(("accepted", owner.command.owner_id), None)
            self.conversions.pop(owner.command.owner_id, None)

    def replaced(self, owner_id):
        """Release the Static content charge only after replacement or unmount."""
        with self.lock:
            self.displayed.pop(owner_id, None)

    def close(self):
        """Request termination; the controller owns process joins, never the UI."""
        with self.lock:
            self.closed = True
            self.running.clear()
            self.results.clear()
            self.row_slots.clear()
            self.conversions.clear()
        self.wake.set()

    def _dead(self, slot):
        with self.lock:
            self.states[slot] = "dead"
            self.queues[slot].items.clear()
            for owner_id, owner in list(self.owners.items()):
                if owner.process == slot:
                    self.results.pop(owner_id, None)
                    self.running.pop(owner_id, None)
                    if owner.released:
                        self.owners.pop(owner_id)

    def _run(self):
        processes = self.processes
        busy = set()
        try:
            while True:
                with self.lock:
                    if self.closed:
                        return
                    due = [i for i, state in enumerate(self.states) if state == "pending" and i not in processes]
                for slot in due:
                    parent, child = self.context.Pipe()
                    try:
                        process = self.context.Process(target=_worker_main, args=(child, self.adapters), daemon=True)
                        process.start()
                        child.close()
                        processes[slot] = (process, parent)
                        with self.lock:
                            self.states[slot] = "live"
                    except Exception:
                        _log.exception("animation process spawn failed")
                        parent.close()
                        child.close()
                        self._dead(slot)
                for slot, (process, connection) in list(processes.items()):
                    try:
                        if connection.poll():
                            kind, payload = connection.recv()
                            if kind == "begin":
                                with self.lock:
                                    self.begins[payload.owner_id] = (payload.tick, time.monotonic())
                            else:
                                if kind == "result" and payload.failure:
                                    from agent.redact import redact_sensitive_text
                                    payload = replace(payload, failure=tuple(
                                        redact_sensitive_text(line, force=True) for line in payload.failure))
                                with self.lock:
                                    if (kind == "result" and payload.command.kind == "sample"
                                            and self.running.get(payload.command.owner_id) != payload.command):
                                        continue
                                    busy.discard(slot)
                                    if kind == "ack" and payload.kind == "release":
                                        self.running.pop(payload.owner_id, None)
                                        self.owners.pop(payload.owner_id, None)
                                    elif kind == "result":
                                        owner = self.owners.get(payload.command.owner_id)
                                        if owner is not None and not owner.released:
                                            self.receive(payload)
                                    if kind != "begin":
                                        self.begins.pop(payload.command.owner_id if kind == "result" else payload.owner_id, None)
                        from multiprocessing.connection import wait
                        if wait([process.sentinel], timeout=0):
                            self._dead(slot)
                            connection.close()
                            process.join()
                            del processes[slot]
                            busy.discard(slot)
                            continue
                        if slot not in busy:
                            with self.lock:
                                command = self.queues[slot].pop()
                                if command is not None and not self.dispatch(command):
                                    command = None
                            if command is not None:
                                connection.send(command.to_wire())
                                busy.add(slot)
                    except (EOFError, OSError):
                        _log.debug("animation process disconnected", exc_info=True)
                        self._dead(slot)
                        connection.close()
                        del processes[slot]
                        busy.discard(slot)
                with self.lock:
                    if self.closed and not processes:
                        return
                self.wake.wait(0.005)
                self.wake.clear()
        except Exception:
            _log.exception("animation controller failed")
            for slot in range(WORKER_POLICY.process_count):
                self._dead(slot)
        finally:
            for slot, (process, connection) in list(processes.items()):
                connection.close()
                if process.is_alive():
                    process.terminate()
                process.join()


def validate_result(result):
    """Validate the wire result before Rich construction or failure counting."""
    command = result.command
    command.validate()
    width, height = result.geometry
    if result.failure:
        if result.rows or not isinstance(result.failure, tuple) or not all(
                isinstance(value, str) for value in result.failure):
            raise ValueError("invalid animation failure payload")
        return 0
    if not isinstance(result.rows, tuple) or len(result.rows) > height:
        raise ValueError("invalid animation row geometry")
    count = size = 0
    for row in result.rows:
        if not isinstance(row, tuple):
            raise ValueError("invalid animation row")
        columns = 0
        for run in row:
            if not isinstance(run, tuple) or len(run) != 2:
                raise ValueError("invalid animation run")
            text, foreground = run
            if (not isinstance(text, str) or not text or not isinstance(foreground, str)
                    or re.fullmatch(r"#[0-9a-fA-F]{6}", foreground) is None
                    or any(char != " " and not "\u2800" <= char <= "\u28ff" for char in text)):
                raise ValueError("invalid animation text or foreground")
            columns += len(text)
            size += len(text.encode("utf-8")) + 16
            count += 1
        if columns > width:
            raise ValueError("animation row exceeds sample width")
    if size > WORKER_POLICY.result_bytes_max or count > WORKER_POLICY.result_runs_max:
        raise ValueError("animation result exceeds policy")
    return size
