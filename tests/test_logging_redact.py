import logging

from oppfilter.logging_setup import RedactFilter


def test_redacts_secrets():
    record = logging.LogRecord(
        "x",
        logging.INFO,
        __file__,
        1,
        "token 123456:ABCDEFGHIJKLMNOPQRSTUV and sk-ant-abc123 and " + ("ab" * 32),
        (),
        None,
    )
    RedactFilter().filter(record)
    msg = record.getMessage()
    assert "ABCDEFGHIJKLMNOPQRSTUV" not in msg
    assert "sk-ant-abc123" not in msg
    assert "[hex]" in msg
