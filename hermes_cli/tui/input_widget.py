"""Compatibility shim: input_widget was split into hermes_cli.tui.input package.

Consumers should import from hermes_cli.tui.input directly.
"""
from hermes_cli.tui.input import HermesInput

__all__ = ["HermesInput"]
