import pytest


@pytest.fixture(autouse=True)
def _fresh_prompt_toolkit_session():
    """Give each CLI test its own prompt_toolkit AppSession.

    prompt_toolkit creates its Output on the first print and binds it to the
    sys.stdout of that moment. Under capsys that stream is closed when the test
    ends, so a later test in the same worker that prints through the real
    print_formatted_text fails with "I/O operation on closed file".
    """
    from prompt_toolkit.application import create_app_session

    with create_app_session():
        yield
