"""Sets up the log. Every entry is one line of JSON, as in the blog backend."""

import json
import logging


class JsonFormatter(logging.Formatter):
    """Turns a log entry into one line of JSON."""

    def format(self, record: logging.LogRecord) -> str:
        """Build the line for one log entry.

        Args:
            record: The log entry.

        Returns:
            The entry as JSON.
        """
        entry = {
            "time": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["error"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def set_up_logging() -> None:
    """Send the gateway's own log entries to the console as JSON."""
    # StreamHandler writes to stderr. With --stdio, stdout belongs to the AI app.
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("app")
    logger.setLevel(logging.INFO)
    logger.handlers = [handler]
