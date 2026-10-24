import io
import logging
from unittest.mock import patch

import pytest


def testcheck_via_pypi_detects_update():
    """check_via_pypi returns 1 when PyPI has newer version."""
    from hermes_cli.banner import check_via_pypi
    with patch("hermes_cli.banner.VERSION", "0.12.0"):
        with patch("hermes_cli.banner._fetch_pypi_latest", return_value="0.13.0"):
            result = check_via_pypi()
            assert result == 1


def testcheck_via_pypi_up_to_date():
    """check_via_pypi returns 0 when versions match."""
    from hermes_cli.banner import check_via_pypi
    with patch("hermes_cli.banner.VERSION", "0.13.0"):
        with patch("hermes_cli.banner._fetch_pypi_latest", return_value="0.13.0"):
            result = check_via_pypi()
            assert result == 0


def testcheck_via_pypi_network_failure():
    """check_via_pypi returns None on network error."""
    from hermes_cli.banner import check_via_pypi
    with patch("hermes_cli.banner._fetch_pypi_latest", return_value=None):
        result = check_via_pypi()
        assert result is None


def test_version_tuple_comparison():
    """Version comparison works with multi-segment versions."""
    from hermes_cli.banner import _version_tuple
    assert _version_tuple("0.13.0") > _version_tuple("0.12.0")
    assert _version_tuple("0.13.0") == _version_tuple("0.13.0")
    assert _version_tuple("1.0.0") > _version_tuple("0.99.99")


def test_fetch_pypi_latest_reads_release_version_with_bounded_network_wait():
    """Read release metadata without allowing the update check to wait forever."""
    from hermes_cli.banner import _fetch_pypi_latest

    with patch("urllib.request.urlopen", return_value=io.BytesIO(
        b'{"info": {"version": "1.2.3"}}'
    )) as fetch:
        assert _fetch_pypi_latest() == "1.2.3"

    request = fetch.call_args.args[0]
    assert request.full_url == "https://pypi.org/pypi/hermes-agent/json"
    assert fetch.call_args.kwargs["timeout"] == 5


@pytest.mark.parametrize("payload", [b"not-json", b"{}", b'{"info": {"version": 7}}'])
def test_invalid_pypi_metadata_cannot_claim_an_update(payload):
    """Keep malformed release metadata from producing a false update result."""
    from hermes_cli.banner import _fetch_pypi_latest

    with patch("urllib.request.urlopen", return_value=io.BytesIO(payload)):
        assert _fetch_pypi_latest() is None


def test_pypi_network_failure_keeps_traceback_for_diagnosis(caplog):
    """Keep update lookup failures optional while retaining the failure cause."""
    from hermes_cli.banner import _fetch_pypi_latest

    with caplog.at_level(logging.DEBUG, logger="hermes_cli.banner"), \
         patch("urllib.request.urlopen", side_effect=OSError("synthetic failure")):
        assert _fetch_pypi_latest() is None

    assert any(record.exc_info for record in caplog.records)
