"""
Logging filters (SRS §5.4 REQ-SEC-008).

MaskPIIFilter:  Replace phone numbers in log messages with +XX***XXXX.
RequestIDFormatter: Inject the per-request ID into every log record so it
    appears alongside structured log lines.
"""
from __future__ import annotations

import logging
import re
import threading

_request_id_local = threading.local()
_PHONE_RE = re.compile(r"\+\d{1,3}(\d+)(\d{4})")


class MaskPIIFilter(logging.Filter):
    """Replace phone numbers in log messages with a masked form."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = _mask_phone(str(record.msg))
        if record.args:
            if isinstance(record.args, dict):
                record.args = {k: _mask_phone(str(v)) for k, v in record.args.items()}
            elif isinstance(record.args, (list, tuple)):
                record.args = type(record.args)(_mask_phone(str(a)) for a in record.args)
        return True


def _mask_phone(text: str) -> str:
    return _PHONE_RE.sub(lambda m: f"+XX{'*' * len(m.group(1))}{m.group(2)}", text)


class RequestIDFormatter(logging.Formatter):
    """Inject the current request ID into every log record."""

    def format(self, record: logging.LogRecord) -> str:
        # Import here to avoid circular import at module load.
        from apps.core.middleware import get_request_id
        record.request_id = get_request_id() or "-"
        return super().format(record)
