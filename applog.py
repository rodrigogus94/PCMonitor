"""Log em arquivo (%APPDATA%/PCMonitor/pcmonitor.log). O app roda sem console (pythonw), então sem isto
os erros internos somem em silêncio."""
import logging
import logging.handlers
import os
import sys
import threading

LOGGER_NAME = "pcmonitor"


def log_path():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    folder = os.path.join(base, "PCMonitor")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "pcmonitor.log")


def setup():
    """Configura o log com rotação (2 x 512 KB) e registra exceções não tratadas. Devolve o logger."""
    logger = logging.getLogger(LOGGER_NAME)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    try:
        handler = logging.handlers.RotatingFileHandler(log_path(), maxBytes=512 * 1024, backupCount=1,
                                                       encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s: %(message)s"))
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())

    def _hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logger.critical("Exceção não tratada", exc_info=(exc_type, exc, tb))

    sys.excepthook = _hook
    threading.excepthook = lambda a: logger.critical(
        "Exceção não tratada na thread %s", getattr(a.thread, "name", "?"), exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    logger.info("PC Monitor iniciado (Python %s)", sys.version.split()[0])
    return logger
