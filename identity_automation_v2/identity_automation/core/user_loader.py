"""User file loader.

Loads user definitions from YAML files for onboarding/offboarding.
Supports both single user and batch user files.
"""

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator

from identity_automation.core.models import UserData


class UserDefinition(BaseModel):
    """Single user definition from YAML file."""
    
    # Required
    email: str
    first_name: str
    last_name: str
    
    # Optional
    display_name: str | None = None
    department: str | None = None
    job_title: str | None = None
    manager_email: str | None = None
    employee_id: str | None = None
    location: str | None = None
    
    # Optional: Override adapters (if not set, uses config defaults)
    adapters: list[str] | None = None
    
    # Optional: Adapter-specific settings
    adapter_settings: dict[str, Any] = Field(default_factory=dict)
    
    # Optional: Clone Azure AD groups from another user
    clone_groups_from: str | None = None
    
    def to_user_data(self) -> UserData:
        """Convert to UserData for workflows."""
        return UserData(
            email=self.email,
            first_name=self.first_name,
            last_name=self.last_name,
            display_name=self.display_name,
            department=self.department,
            job_title=self.job_title,
            manager_email=self.manager_email,
            employee_id=self.employee_id,
            location=self.location,
            attributes=self.adapter_settings,
        )


class BatchUserFile(BaseModel):
    """Batch user file with multiple users."""
    
    # Optional: Default adapters for all users
    default_adapters: list[str] | None = None
    
    # List of users
    users: list[UserDefinition]
    
    @field_validator("users", mode="before")
    @classmethod
    def parse_users(cls, v: Any) -> list[dict]:
        """Ensure users is a list."""
        if not isinstance(v, list):
            raise ValueError("users must be a list")
        return v


class UserFileResult:
    """Result of loading a user file."""
    
    def __init__(
        self,
        users: list[UserDefinition],
        default_adapters: list[str] | None = None,
        is_batch: bool = False,
        source_file: Path | None = None,
    ):
        self.users = users
        self.default_adapters = default_adapters
        self.is_batch = is_batch
        self.source_file = source_file
    
    def __len__(self) -> int:
        return len(self.users)
    
    def __iter__(self):
        return iter(self.users)


def load_user_file(path: str | Path) -> UserFileResult:
    """Load user definition(s) from a YAML file.
    
    Args:
        path: Path to user YAML file
        
    Returns:
        UserFileResult with parsed user(s)
        
    Raises:
        FileNotFoundError: If file doesn't exist
        ValueError: If file is invalid
        
    Examples:
        # Single user file
        result = load_user_file("users/john.doe.yaml")
        user = result.users[0]
        
        # Batch file
        result = load_user_file("users/new_hires.yaml")
        for user in result.users:
            print(user.email)
    """
    path = Path(path)
    
    if not path.exists():
        raise FileNotFoundError(f"User file not found: {path}")
    
    try:
        with open(path, "r") as f:
            raw = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ValueError(f"Invalid YAML in user file: {e}")
    
    if not raw:
        raise ValueError("User file is empty")
    
    # Detect if batch file (has 'users' key) or single user
    if "users" in raw:
        # Batch file
        batch = BatchUserFile(**raw)
        return UserFileResult(
            users=batch.users,
            default_adapters=batch.default_adapters,
            is_batch=True,
            source_file=path,
        )
    else:
        # Single user file
        user = UserDefinition(**raw)
        return UserFileResult(
            users=[user],
            default_adapters=user.adapters,
            is_batch=False,
            source_file=path,
        )


def get_adapters_for_user(
    user: UserDefinition,
    file_defaults: list[str] | None = None,
) -> list[str] | None:
    """Determine which adapters to use for a user.
    
    Priority:
    1. User-specific adapters (user.adapters)
    2. File-level defaults (default_adapters in batch file)
    3. None (uses config defaults)
    
    Args:
        user: User definition
        file_defaults: Default adapters from batch file
        
    Returns:
        List of adapter names or None to use config defaults
    """
    if user.adapters:
        return user.adapters
    if file_defaults:
        return file_defaults
    return None
