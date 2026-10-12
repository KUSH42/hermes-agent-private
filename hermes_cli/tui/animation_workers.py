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
    base_style: object = None


@dataclass(frozen=True, eq=False)
class PreparedFrame:
    """One immutable prepared-mode frame; identity, not value, names a frame."""
    rows: tuple
    strips: tuple
    geometry: tuple
    base_style: object
    rows_charge: int
    display_charge: int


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

    def __init__(self, command, adapters, publication="rows"):
        from hermes_cli.tui.anim_orchestrator import AnimOrchestrator
        from hermes_cli.tui.drawbraille_renderer import DrawbrailleRenderer
        self.adapters = adapters
        self.publication = publication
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
        from hermes_cli.tui.drawbraille_renderer import compact_palette_rows, resolve_frame_rows
        rows = resolve_frame_rows(
            frame, command.render_t, self.snapshot["gradient"],
            self.snapshot["hue_shift_speed"], command.alpha, command.fade_in_active,
            self.snapshot["color"], self.snapshot["color_b"], self.snapshot["multi_colors"],
        )
        if self.publication == "strips":
            rows = compact_palette_rows(rows)
        self.last_tick = command.tick
        return Result(command, rows)


def _worker_main(connection, adapters, publication="rows"):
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
                    engines[command.owner_id] = WorkerEngine(command, adapters, publication)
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
            except Exception as exc:  # il-ex-1-exempt: failure is returned with traceback locations for controller redaction before publication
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

    def __init__(self, *, adapters=None, context=None, publication="rows"):
        if publication not in ("rows", "strips"):
            raise ValueError("unknown animation publication mode")
        self.publication = publication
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
        # Prepared mode: (slot, owner_id) -> PreparedFrame; slots are mail, accepted, displayed.
        self.frames = {}
        self.mail_order = {}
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

    def create(self, snapshot, session_id="", session_generation=0, owner_generation=0, *,
               base_style=None):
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
            owner = Owner(command, slot, state=self.states[slot], base_style=base_style)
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
        if self.publication == "strips":
            # A frame that several slots hold counts once.
            frames = {id(frame): frame.rows_charge + frame.display_charge for frame in self.frames.values()}
            return sum(frames.values()) + sum(
                _frame_bytes_max(*cell_geometry(*Result(command).geometry))
                for command in self.running.values())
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

    def _admit_reservation(self, owner_id, charge):
        """Prepared mode: evict only unshared mail frames of other owners."""
        limit = WORKER_POLICY.aggregate_bytes_max
        if self._usage() + charge <= limit:
            return True
        candidates = sorted(
            (other for slot, other in self.frames if slot == "mail" and other != owner_id),
            key=lambda other: (self.owners.get(other) is not None and self.owners[other].visible,
                               self.mail_order[other], other))
        for other in candidates:
            frame = self.frames[("mail", other)]
            if any(key != ("mail", other) and held is frame for key, held in self.frames.items()):
                continue
            self.frames.pop(("mail", other))
            self.mail_order.pop(other, None)
            self.results.pop(other, None)
            if self._usage() + charge <= limit:
                return True
        return False

    def dispatch(self, command):
        """Reserve the worst-case result before the controller sends a sample."""
        if command.kind != "sample":
            return True
        owner = self.owners.get(command.owner_id)
        if owner is None or owner.released or command.owner_id in self.running:
            return False
        if self.publication == "strips":
            admitted = self._admit_reservation(
                command.owner_id, _frame_bytes_max(*cell_geometry(*Result(command).geometry)))
        else:
            admitted = self._admit(WORKER_POLICY.result_bytes_max)
        if not admitted:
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

    def receive_prepared(self, result):
        """Prepared-mode receipt: validation and the strip build hold no lock."""
        from hermes_cli.tui.drawbraille_renderer import build_palette_strips
        command = result.command
        owner_id = command.owner_id
        with self.lock:
            if self.running.get(owner_id) != command:
                return
            owner = self.owners.get(owner_id)
            if owner is None or owner.released:
                self.running.pop(owner_id)
                return
            base_style = owner.base_style
            reference = next((self.frames[(slot, owner_id)] for slot in ("mail", "accepted", "displayed")
                              if (slot, owner_id) in self.frames), None)
        # The command stays in running, so its reservation covers this work.
        frame = None
        try:
            rows_charge, display_charge = validate_palette_result(result)
            outcome = result
        except ValueError:
            _log.exception("animation result validation failed (owner=%d)", owner_id)
            outcome = Result(command, failure=("ValidationError",))
        if not outcome.failure:
            if (reference is not None and reference.geometry == result.geometry
                    and reference.base_style == base_style and reference.rows == result.rows):
                frame = reference
            else:
                try:
                    frame = PreparedFrame(result.rows, build_palette_strips(result.rows, base_style),
                                          result.geometry, base_style, rows_charge, display_charge)
                except Exception:
                    _log.exception("animation strip build failed (owner=%d)", owner_id)
                    outcome = Result(command, failure=("ValidationError",))
            if frame is not None:
                outcome = Result(command, frame.rows)
        with self.lock:
            held = self.running.get(owner_id) == command
            if held:
                self.running.pop(owner_id)
            if self.closed or owner.released or not held:
                return
            # The frame charge never exceeds the released reservation: no admission.
            self.outcome_ticks[owner_id] = command.tick
            self.publication_sequence += 1
            self.results[owner_id] = outcome
            self.frames.pop(("mail", owner_id), None)
            self.mail_order.pop(owner_id, None)
            if frame is not None:
                self.frames[("mail", owner_id)] = frame
                self.mail_order[owner_id] = self.publication_sequence

    def release(self, owner):
        with self.lock:
            owner_id = owner.command.owner_id
            self.results.pop(owner_id, None)
            self.frames.pop(("mail", owner_id), None)
            self.frames.pop(("accepted", owner_id), None)
            self.mail_order.pop(owner_id, None)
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

    def read(self, owner, *, geometry=None, config_revision=None, session=None, visible=True,
             base_style=None):
        with self.lock:
            owner_id = owner.command.owner_id
            state = self.states[owner.process]
            owner.state = state
            owner.visible = visible
            owner.base_style = base_style
            result = self.results.pop(owner_id, None)
            entry = self.row_slots.pop(("mail", owner_id), None)
            if self.publication == "strips":
                entry = self.frames.pop(("mail", owner_id), None)
                self.mail_order.pop(owner_id, None)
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
            if self.publication == "strips":
                # The frame is already charged: no conversion reservation.
                self.frames[("accepted", owner_id)] = entry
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

    def swap(self, owner, result):
        """Make the accepted frame the displayed frame; return it when it is new."""
        owner_id = owner.command.owner_id
        with self.lock:
            frame = self.frames.get(("accepted", owner_id))
            if owner.released or frame is None or frame.rows is not result.rows:
                return None
            self.frames.pop(("accepted", owner_id))
            previous = self.frames.get(("displayed", owner_id))
            self.frames[("displayed", owner_id)] = frame
            return None if frame is previous else frame

    def restyle(self, owner_id, old, new):
        """Replace a displayed frame in every slot of its owner; the charge is equal."""
        with self.lock:
            if self.frames.get(("displayed", owner_id)) is not old:
                return False
            for slot in ("displayed", "mail", "accepted"):
                if self.frames.get((slot, owner_id)) is old:
                    self.frames[(slot, owner_id)] = new
            return True

    def discard(self, owner):
        with self.lock:
            self.row_slots.pop(("accepted", owner.command.owner_id), None)
            self.conversions.pop(owner.command.owner_id, None)
            self.frames.pop(("accepted", owner.command.owner_id), None)

    def replaced(self, owner_id):
        """Release the Static content charge only after replacement or unmount."""
        with self.lock:
            self.displayed.pop(owner_id, None)
            self.frames.pop(("displayed", owner_id), None)

    def close(self):
        """Request termination; the controller owns process joins, never the UI."""
        with self.lock:
            self.closed = True
            self.running.clear()
            self.results.clear()
            self.row_slots.clear()
            self.conversions.clear()
            # A displayed frame stays charged until replaced().
            for key in [key for key in self.frames if key[0] != "displayed"]:
                self.frames.pop(key)
            self.mail_order.clear()
        self.wake.set()

    def _dead(self, slot):
        with self.lock:
            self.states[slot] = "dead"
            self.queues[slot].items.clear()
            for owner_id, owner in list(self.owners.items()):
                if owner.process == slot:
                    self.results.pop(owner_id, None)
                    self.running.pop(owner_id, None)
                    self.frames.pop(("mail", owner_id), None)
                    self.mail_order.pop(owner_id, None)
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
                        process = self.context.Process(target=_worker_main, args=(child, self.adapters, self.publication), daemon=True)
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
                                    elif kind == "result" and self.publication == "rows":
                                        owner = self.owners.get(payload.command.owner_id)
                                        if owner is not None and not owner.released:
                                            self.receive(payload)
                                    if kind != "begin":
                                        self.begins.pop(payload.command.owner_id if kind == "result" else payload.owner_id, None)
                                if (kind == "result" and self.publication == "strips"
                                        and payload.command.kind == "sample"):
                                    self.receive_prepared(payload)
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


def validate_result_envelope(result):
    """Own the envelope, failure-payload, and geometry checks of both wire forms."""
    result.command.validate()
    if result.failure:
        if result.rows or not isinstance(result.failure, tuple) or not all(
                isinstance(value, str) for value in result.failure):
            raise ValueError("invalid animation failure payload")
        return True
    return False


def validate_result(result):
    """Validate the wire result before Rich construction or failure counting."""
    if validate_result_envelope(result):
        return 0
    width, height = result.geometry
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
                    or _FOREGROUND.fullmatch(foreground) is None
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


_FOREGROUND = re.compile(r"#[0-9a-fA-F]{6}")
_PALETTE_TEXT = re.compile("[ \u2800-\u28ff]+")


def cell_geometry(width, height):
    """Return the cell geometry (cw, ch) of a sampled pixel geometry."""
    return (width + 1) // 2, (height + 3) // 4


def rows_bytes_max(cw, ch):
    return 19 * cw * ch + 16 * ch


def display_bytes_max(cw, ch):
    return 19 * cw * ch


def display_runs_max(cw, ch):
    return cw * ch


def _frame_bytes_max(cw, ch):
    """The largest charge of one frame; the dispatch reservation of prepared mode."""
    return rows_bytes_max(cw, ch) + display_bytes_max(cw, ch)


def displayable(cw, ch):
    """One displayed frame and one more frame or reservation must fit together."""
    return 2 * _frame_bytes_max(cw, ch) <= WORKER_POLICY.aggregate_bytes_max


def palette_charges(palette_rows):
    """Return (rows_charge, display_charge, runs) without expanding the rows."""
    counts = {}
    text_bytes = nonempty = runs = 0
    for row in palette_rows:
        if not row:
            continue
        text, foregrounds = row
        text_bytes += len(text.encode("utf-8"))
        nonempty += 1
        # Keyed by identity: the charge counts each distinct object once.
        entry = counts.get(id(foregrounds))
        if entry is None:
            entry = counts[id(foregrounds)] = (len(foregrounds), 1 + sum(
                foregrounds[index] != foregrounds[index - 1] for index in range(1, len(foregrounds))))
        runs += entry[1]
    entries = sum(entry[0] for entry in counts.values())
    return text_bytes + 16 * nonempty + 16 * entries, text_bytes + 16 * runs, runs


def validate_palette_result(result):
    """Validate palette rows before Rich construction; return the two charges."""
    if validate_result_envelope(result):
        return 0, 0
    cw, ch = cell_geometry(*result.geometry)
    rows = result.rows
    if not isinstance(rows, tuple) or len(rows) > ch:
        raise ValueError("invalid animation row geometry")
    checked = set()
    for row in rows:
        if row == ():
            continue
        if not isinstance(row, tuple) or len(row) != 2:
            raise ValueError("invalid animation palette row")
        text, foregrounds = row
        if not isinstance(text, str) or _PALETTE_TEXT.fullmatch(text) is None:
            raise ValueError("invalid animation text")
        if len(text) > cw:
            raise ValueError("animation row exceeds sample width")
        if not isinstance(foregrounds, tuple) or len(foregrounds) not in (1, len(text)):
            raise ValueError("invalid animation foreground count")
        # The entry format of each distinct object is checked once.
        if id(foregrounds) not in checked:
            checked.add(id(foregrounds))
            for foreground in foregrounds:
                if not isinstance(foreground, str) or _FOREGROUND.fullmatch(foreground) is None:
                    raise ValueError("invalid animation foreground")
    rows_charge, display_charge, _ = palette_charges(rows)
    return rows_charge, display_charge
