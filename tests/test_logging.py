"""Connection chatter is DEBUG by default and INFO only when verbose logging is on."""

import logging

import protocol


def _make(verbose=None):
    kwargs = {} if verbose is None else {"verbose": lambda: verbose}
    return protocol.CompanionProtocol("TV", "1234", "UID", b"\x01" * 32, lambda name: None, **kwargs)


def test_quiet_by_default(caplog):
    with caplog.at_level(logging.DEBUG, logger=protocol.__name__):
        _make()._info("[%s] connected", "1.2.3.4")
    assert [r.levelno for r in caplog.records] == [logging.DEBUG]


def test_verbose_logs_at_info(caplog):
    with caplog.at_level(logging.DEBUG, logger=protocol.__name__):
        _make(verbose=True)._info("[%s] connected", "1.2.3.4")
    assert [r.levelno for r in caplog.records] == [logging.INFO]


def test_no_info_lines_when_quiet(caplog):
    p = _make()
    with caplog.at_level(logging.INFO, logger=protocol.__name__):
        p._note("encryption on")
        p.has_paired()
    assert caplog.records == []
