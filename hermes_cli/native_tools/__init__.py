"""Native-tool interfaces. Consumer migration remains separately controlled."""

from .descriptors import Descriptor, Job, parse_version
from .execution import ExecutionError, ExecutionResult, HostExecutor
from .registry import Context, Registry, Request, Result

__all__ = [
    "Context", "Descriptor", "ExecutionError", "ExecutionResult", "HostExecutor",
    "Job", "Registry", "Request", "Result", "parse_version",
]
