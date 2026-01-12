"""Logging configuration using structlog.

Provides structured, configurable logging for all operations.
Supports automatic log rotation to manage disk space.
"""

import logging
from logging.handlers import RotatingFileHandler
import sys
from pathlib import Path
from typing import Any

import structlog


_logging_configured = False
_file_handler: RotatingFileHandler | None = None

# Log rotation settings
MAX_LOG_SIZE_MB = 10        # Rotate when file reaches 10 MB
BACKUP_COUNT = 5            # Keep 5 old log files


def setup_logging(
    level: str = "INFO",
    log_file: str | None = None,
    json_format: bool = False,
    max_size_mb: int = MAX_LOG_SIZE_MB,
    backup_count: int = BACKUP_COUNT,
) -> None:
    """Configure structured logging with optional file rotation.
    
    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR)
        log_file: Optional path to log file
        json_format: If True, output JSON logs (for production)
        max_size_mb: Max log file size in MB before rotation (default: 10)
        backup_count: Number of backup files to keep (default: 5)
    
    Disk Usage:
        With defaults (10 MB x 5 backups), max disk usage is ~60 MB
        Adjust max_size_mb and backup_count as needed
    """
    global _logging_configured, _file_handler
    
    if _logging_configured:
        return
    
    # Convert level string to logging constant
    log_level = getattr(logging, level.upper(), logging.INFO)
    
    # Suppress noisy loggers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("msal").setLevel(logging.WARNING)
    
    # Setup file handler if specified
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        
        _file_handler = RotatingFileHandler(
            log_file,
            maxBytes=max_size_mb * 1024 * 1024,
            backupCount=backup_count,
            encoding="utf-8",
        )
    
    # Custom processor to write to file
    def file_writer(logger: Any, method_name: str, event_dict: dict) -> dict:
        """Write formatted log line to file if configured."""
        if _file_handler:
            # Format log line for file
            timestamp = event_dict.get("timestamp", "")
            level_name = event_dict.get("level", "info")
            event = event_dict.get("event", "")
            
            # Build context string
            context_parts = []
            for key, value in event_dict.items():
                if key not in ("timestamp", "level", "event"):
                    context_parts.append(f"{key}={value}")
            context_str = " ".join(context_parts)
            
            log_line = f"{timestamp} [{level_name:8}] {event:30} {context_str}\n"
            _file_handler.stream.write(log_line)
            _file_handler.stream.flush()
        
        # Return event_dict unchanged for next processor
        return event_dict
    
    # Configure structlog processors
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]
    
    if json_format:
        processors = [
            *shared_processors,
            file_writer,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ]
    else:
        processors = [
            *shared_processors,
            file_writer,  # Write to file before console rendering
            structlog.dev.ConsoleRenderer(colors=True),
        ]
    
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(log_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    
    _logging_configured = True


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Get a logger instance.
    
    Args:
        name: Logger name (typically __name__)
        
    Returns:
        Bound logger instance
        
    Example:
        logger = get_logger(__name__)
        logger.info("User provisioned", email="user@example.com", adapter="zoom")
    """
    return structlog.get_logger(name)


def log_operation(
    operation: str,
    adapter: str,
    **kwargs: Any,
) -> structlog.contextvars.bound_contextvars:
    """Context manager to add operation context to all logs.
    
    Args:
        operation: Operation name (e.g., "onboard", "offboard")
        adapter: Adapter name (e.g., "azure_ad", "zoom")
        **kwargs: Additional context variables
        
    Example:
        with log_operation("onboard", "azure_ad", email="user@example.com"):
            logger.info("Starting provisioning")
            # All logs in this block include operation, adapter, email
    """
    return structlog.contextvars.bound_contextvars(
        operation=operation,
        adapter=adapter,
        **kwargs,
    )


class OperationLogger:
    """Logger for tracking multi-step operations."""
    
    def __init__(self, operation: str, user_email: str):
        self.operation = operation
        self.user_email = user_email
        self.logger = get_logger(__name__)
        self.steps: list[dict[str, Any]] = []
    
    def start(self) -> None:
        """Log operation start."""
        self.logger.info(
            "Operation started",
            operation=self.operation,
            email=self.user_email,
        )
    
    def step_success(self, adapter: str, message: str, **details: Any) -> None:
        """Log successful step."""
        self.steps.append({
            "adapter": adapter,
            "status": "success",
            "message": message,
            **details,
        })
        self.logger.info(
            message,
            operation=self.operation,
            adapter=adapter,
            email=self.user_email,
            status="success",
            **details,
        )
    
    def step_failure(self, adapter: str, message: str, error: str, **details: Any) -> None:
        """Log failed step."""
        self.steps.append({
            "adapter": adapter,
            "status": "failed",
            "message": message,
            "error": error,
            **details,
        })
        self.logger.error(
            message,
            operation=self.operation,
            adapter=adapter,
            email=self.user_email,
            status="failed",
            error=error,
            **details,
        )
    
    def step_skipped(self, adapter: str, reason: str) -> None:
        """Log skipped step."""
        self.steps.append({
            "adapter": adapter,
            "status": "skipped",
            "reason": reason,
        })
        self.logger.info(
            "Step skipped",
            operation=self.operation,
            adapter=adapter,
            email=self.user_email,
            status="skipped",
            reason=reason,
        )
    
    def complete(self, success: bool) -> None:
        """Log operation completion."""
        failed_count = sum(1 for s in self.steps if s["status"] == "failed")
        success_count = sum(1 for s in self.steps if s["status"] == "success")
        
        self.logger.info(
            "Operation completed",
            operation=self.operation,
            email=self.user_email,
            success=success,
            total_steps=len(self.steps),
            successful_steps=success_count,
            failed_steps=failed_count,
        )
