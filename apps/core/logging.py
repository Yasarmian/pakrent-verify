import logging
import threading

_local = threading.local()


def set_correlation_id(value):
    _local.correlation_id = value


def get_correlation_id():
    return getattr(_local, "correlation_id", "-")


class CorrelationIdFilter(logging.Filter):
    def filter(self, record):
        record.correlation_id = get_correlation_id()
        return True
