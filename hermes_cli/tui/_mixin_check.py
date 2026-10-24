"""assert_mixin_order — enforce mixin relative ordering after class creation.

Usage (place immediately after the class statement, at module level):

    from hermes_cli.tui._mixin_check import assert_mixin_order

    class ToolPanel(_ToolPanelKindMixin, _ToolPanelActionsMixin,
                    _ToolPanelCompletionMixin, Widget):
        ...

    assert_mixin_order(
        ToolPanel,
        "_ToolPanelKindMixin",
        "_ToolPanelActionsMixin",
        "_ToolPanelCompletionMixin",
    )
"""
from __future__ import annotations


def assert_mixin_order(cls: type, *expected_names: str) -> None:
    """Assert that *expected_names* appear in this relative order in *cls.__mro__*.

    Args:
        cls: The concrete class whose MRO to inspect.
        *expected_names: Mixin class names that must appear in this relative
            order in cls.__mro__. Names absent from the MRO are silently
            skipped (tolerates optional mixins). At least two present names
            are required for a meaningful ordering check.

    Raises:
        TypeError: if the relative order of any found mixin pair does not
            match the declared order. Uses TypeError (not AssertionError) so
            python -O cannot silence it.
    """
    mro_names = [c.__name__ for c in cls.__mro__]
    positions = {name: mro_names.index(name) for name in expected_names if name in mro_names}
    ordered_found = sorted(positions, key=lambda n: positions[n])
    expected_found = [n for n in expected_names if n in positions]
    if len(expected_found) < 2:
        raise TypeError(
            f"assert_mixin_order: only {expected_found} present in "
            f"{cls.__name__}.__mro__ — need >=2 of {list(expected_names)!r}"
        )
    if ordered_found != expected_found:
        raise TypeError(
            f"{cls.__name__} mixin MRO out of order. "
            f"Expected order: {list(expected_names)}; "
            f"found: {ordered_found} at MRO positions {positions}."
        )
