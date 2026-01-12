"""Mock data for testing CLI without real Azure AD credentials.

This module provides fake users and groups for testing the CLI flow.
Enable with: identity-auto --mock <command>
"""

from typing import Any


# =============================================================================
# Mock Users
# =============================================================================

MOCK_USERS: dict[str, dict[str, Any]] = {
    "jane.smith@example.com": {
        "id": "jane-guid-1234-5678-abcd",
        "displayName": "Jane Smith",
        "givenName": "Jane",
        "surname": "Smith",
        "mail": "jane.smith@example.com",
        "userPrincipalName": "jane.smith@example.com",
        "department": "Engineering",
        "jobTitle": "Senior Engineer",
        "accountEnabled": True,
    },
    "john.doe@example.com": {
        "id": "john-guid-5678-abcd-1234",
        "displayName": "John Doe",
        "givenName": "John",
        "surname": "Doe",
        "mail": "john.doe@example.com",
        "userPrincipalName": "john.doe@example.com",
        "department": "Engineering",
        "jobTitle": "Software Engineer",
        "accountEnabled": True,
    },
    "alice.wong@example.com": {
        "id": "alice-guid-abcd-1234-5678",
        "displayName": "Alice Wong",
        "givenName": "Alice",
        "surname": "Wong",
        "mail": "alice.wong@example.com",
        "userPrincipalName": "alice.wong@example.com",
        "department": "Marketing",
        "jobTitle": "Marketing Manager",
        "accountEnabled": True,
    },
    "bob.johnson@example.com": {
        "id": "bob-guid-efgh-9012-3456",
        "displayName": "Bob Johnson",
        "givenName": "Bob",
        "surname": "Johnson",
        "mail": "bob.johnson@example.com",
        "userPrincipalName": "bob.johnson@example.com",
        "department": "Sales",
        "jobTitle": "Sales Representative",
        "accountEnabled": True,
    },
}


# =============================================================================
# Mock Groups
# =============================================================================

MOCK_GROUPS: dict[str, dict[str, Any]] = {
    "group-engineering-001": {
        "id": "group-engineering-001",
        "displayName": "Engineering Team",
        "description": "All engineering department members",
        "groupTypes": [],
        "mailEnabled": False,
        "securityEnabled": True,
    },
    "group-all-employees-002": {
        "id": "group-all-employees-002",
        "displayName": "All Employees",
        "description": "Company-wide distribution group",
        "groupTypes": ["Unified"],
        "mailEnabled": True,
        "securityEnabled": False,
    },
    "group-project-alpha-003": {
        "id": "group-project-alpha-003",
        "displayName": "Project Alpha",
        "description": "Project Alpha team members",
        "groupTypes": [],
        "mailEnabled": False,
        "securityEnabled": True,
    },
    "group-office365-004": {
        "id": "group-office365-004",
        "displayName": "Office 365 Users",
        "description": "Users with Office 365 licenses",
        "groupTypes": [],
        "mailEnabled": False,
        "securityEnabled": True,
    },
    "group-vpn-access-005": {
        "id": "group-vpn-access-005",
        "displayName": "VPN Access",
        "description": "Users with VPN access",
        "groupTypes": [],
        "mailEnabled": False,
        "securityEnabled": True,
    },
    "group-marketing-006": {
        "id": "group-marketing-006",
        "displayName": "Marketing Team",
        "description": "Marketing department members",
        "groupTypes": [],
        "mailEnabled": True,
        "securityEnabled": True,
    },
    "group-sales-007": {
        "id": "group-sales-007",
        "displayName": "Sales Team",
        "description": "Sales department members",
        "groupTypes": [],
        "mailEnabled": True,
        "securityEnabled": True,
    },
    "group-managers-008": {
        "id": "group-managers-008",
        "displayName": "Managers",
        "description": "All people managers",
        "groupTypes": [],
        "mailEnabled": False,
        "securityEnabled": True,
    },
}


# =============================================================================
# User -> Group Memberships
# =============================================================================

USER_GROUP_MEMBERSHIPS: dict[str, list[str]] = {
    # Jane is in lots of groups (senior employee)
    "jane.smith@example.com": [
        "group-engineering-001",
        "group-all-employees-002",
        "group-project-alpha-003",
        "group-office365-004",
        "group-vpn-access-005",
        "group-managers-008",
    ],
    # John is in fewer groups (newer employee)
    "john.doe@example.com": [
        "group-all-employees-002",
        "group-office365-004",
    ],
    # Alice is in marketing
    "alice.wong@example.com": [
        "group-all-employees-002",
        "group-marketing-006",
        "group-office365-004",
        "group-managers-008",
    ],
    # Bob is in sales
    "bob.johnson@example.com": [
        "group-all-employees-002",
        "group-sales-007",
        "group-office365-004",
    ],
}


# =============================================================================
# Helper Functions
# =============================================================================

def get_mock_user(email: str) -> dict[str, Any] | None:
    """Get a mock user by email."""
    return MOCK_USERS.get(email)


def get_mock_user_groups(email: str) -> list[dict[str, Any]]:
    """Get mock groups for a user."""
    group_ids = USER_GROUP_MEMBERSHIPS.get(email, [])
    return [MOCK_GROUPS[gid] for gid in group_ids if gid in MOCK_GROUPS]


def mock_clone_groups(source_email: str, target_email: str, dry_run: bool = False) -> dict[str, Any]:
    """Simulate cloning groups from source to target user."""
    result = {
        "success": False,
        "source_user": source_email,
        "target_user": target_email,
        "groups_found": 0,
        "groups_added": [],
        "groups_skipped": [],
        "groups_failed": [],
        "errors": [],
    }
    
    # Check source user exists
    if source_email not in MOCK_USERS:
        result["errors"].append(f"Source user not found: {source_email}")
        return result
    
    # Check target user exists
    if target_email not in MOCK_USERS:
        result["errors"].append(f"Target user not found: {target_email}")
        return result
    
    # Get source groups
    source_group_ids = USER_GROUP_MEMBERSHIPS.get(source_email, [])
    result["groups_found"] = len(source_group_ids)
    
    if not source_group_ids:
        result["errors"].append(f"No groups found for source user: {source_email}")
        return result
    
    # Get target's existing groups
    target_group_ids = set(USER_GROUP_MEMBERSHIPS.get(target_email, []))
    
    # Process each group
    for group_id in source_group_ids:
        group = MOCK_GROUPS.get(group_id, {})
        group_name = group.get("displayName", group_id)
        
        if group_id in target_group_ids:
            result["groups_skipped"].append(group_name)
        else:
            result["groups_added"].append(group_name)
            # In mock mode, we don't actually modify USER_GROUP_MEMBERSHIPS
            # unless dry_run is False and we want to simulate state changes
    
    result["success"] = True
    return result


def list_mock_users() -> list[str]:
    """List all available mock users."""
    return list(MOCK_USERS.keys())


def print_mock_data_summary():
    """Print a summary of available mock data."""
    print("=" * 60)
    print("Available Mock Data")
    print("=" * 60)
    
    print("\nUsers:")
    for email, user in MOCK_USERS.items():
        groups = USER_GROUP_MEMBERSHIPS.get(email, [])
        print(f"  {email}")
        print(f"    Name: {user['displayName']}")
        print(f"    Department: {user['department']}")
        print(f"    Groups: {len(groups)}")
    
    print("\nGroups:")
    for group_id, group in MOCK_GROUPS.items():
        print(f"  {group['displayName']}")
        print(f"    Type: {'Security' if group['securityEnabled'] else ''} {'Mail' if group['mailEnabled'] else ''}")
    
    print("\nExample commands:")
    print("  identity-auto --mock list-groups jane.smith@example.com")
    print("  identity-auto --mock list-groups john.doe@example.com")
    print("  identity-auto --mock clone-groups jane.smith@example.com john.doe@example.com")


if __name__ == "__main__":
    print_mock_data_summary()
