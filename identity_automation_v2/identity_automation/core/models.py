"""Data models for identity automation.

These are pure data classes - no database storage.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class UserData:
    """User data for provisioning operations.
    
    This is the standard user representation passed to all adapters.
    """
    email: str
    first_name: str
    last_name: str
    display_name: str | None = None
    department: str | None = None
    job_title: str | None = None
    manager_email: str | None = None
    employee_id: str | None = None
    location: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        """Set display_name if not provided."""
        if not self.display_name:
            self.display_name = f"{self.first_name} {self.last_name}"
    
    @property
    def full_name(self) -> str:
        """Get full name."""
        return f"{self.first_name} {self.last_name}"
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "email": self.email,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "display_name": self.display_name,
            "department": self.department,
            "job_title": self.job_title,
            "manager_email": self.manager_email,
            "employee_id": self.employee_id,
            "location": self.location,
            "attributes": self.attributes,
        }


@dataclass
class ProvisionResult:
    """Result of a single provisioning operation."""
    adapter: str
    success: bool
    message: str | None = None
    error: str | None = None
    system_user_id: str | None = None
    external_data: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.utcnow)
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "adapter": self.adapter,
            "success": self.success,
            "message": self.message,
            "error": self.error,
            "system_user_id": self.system_user_id,
            "timestamp": self.timestamp.isoformat(),
        }


@dataclass
class WorkflowResult:
    """Result of a complete workflow (onboard/offboard)."""
    operation: str  # "onboard" or "offboard"
    user_email: str
    success: bool
    results: list[ProvisionResult] = field(default_factory=list)
    started_at: datetime = field(default_factory=datetime.utcnow)
    completed_at: datetime | None = None
    temporary_password: str | None = None  # For onboarding
    external_data: dict[str, Any] = field(default_factory=dict)  # Additional data (e.g., group clone results)
    
    def __post_init__(self):
        """Set completed_at if not provided."""
        if self.completed_at is None:
            self.completed_at = datetime.utcnow()
    
    @property
    def successful_adapters(self) -> list[str]:
        """Get list of adapters that succeeded."""
        return [r.adapter for r in self.results if r.success]
    
    @property
    def failed_adapters(self) -> list[str]:
        """Get list of adapters that failed."""
        return [r.adapter for r in self.results if not r.success]
    
    @property
    def duration_ms(self) -> int:
        """Get duration in milliseconds."""
        if self.completed_at:
            delta = self.completed_at - self.started_at
            return int(delta.total_seconds() * 1000)
        return 0
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "operation": self.operation,
            "user_email": self.user_email,
            "success": self.success,
            "results": [r.to_dict() for r in self.results],
            "successful_adapters": self.successful_adapters,
            "failed_adapters": self.failed_adapters,
            "started_at": self.started_at.isoformat(),
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "duration_ms": self.duration_ms,
        }
    
    def summary(self) -> str:
        """Get human-readable summary."""
        status = "SUCCESS" if self.success else "PARTIAL FAILURE" if self.successful_adapters else "FAILED"
        lines = [
            f"Workflow: {self.operation.upper()}",
            f"User: {self.user_email}",
            f"Status: {status}",
            f"Duration: {self.duration_ms}ms",
            f"Succeeded: {', '.join(self.successful_adapters) or 'None'}",
            f"Failed: {', '.join(self.failed_adapters) or 'None'}",
        ]
        return "\n".join(lines)
