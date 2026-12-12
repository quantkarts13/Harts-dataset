"""Structured application logging configuration."""

from __future__ import annotations

import logging
import os


def configure_logging() -> logging.Logger:
    level = os.getenv("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    return logging.getLogger("hr_orchestrator")


logger = configure_logging()

