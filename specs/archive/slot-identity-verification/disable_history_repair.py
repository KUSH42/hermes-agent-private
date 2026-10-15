"""Temporarily disable exception-result repair in memory to check the regression test."""
import inspect


def pytest_configure(config):
    import agent.conversation_loop as loop
    source = inspect.getsource(loop.run_conversation)
    original = 'if tc["id"] not in answered_ids:'
    assert source.count(original) == 1
    source = source.replace(original, 'if False:')
    exec(compile(source, loop.__file__, 'exec'), loop.__dict__)
