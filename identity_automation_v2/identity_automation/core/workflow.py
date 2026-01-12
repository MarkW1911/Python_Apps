"""Workflow orchestration for onboarding and offboarding.

Coordinates provisioning across all enabled adapters.
"""

from datetime import datetime
import secrets
import string
from typing import Any

from identity_automation.core.config_loader import get_config
from identity_automation.core.logging import get_logger, OperationLogger
from identity_automation.core.models import UserData, ProvisionResult, WorkflowResult
from identity_automation.adapters import get_adapter

logger = get_logger(__name__)


def generate_temp_password(length: int = 16) -> str:
    """Generate a secure temporary password."""
    chars = string.ascii_letters + string.digits + "!@#$%^&*"
    
    # Ensure at least one of each type
    password = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        secrets.choice("!@#$%^&*"),
    ]
    
    # Fill the rest
    password.extend(secrets.choice(chars) for _ in range(length - 4))
    
    # Shuffle
    secrets.SystemRandom().shuffle(password)
    
    return "".join(password)


async def clone_user_groups(
    source_email: str,
    target_email: str,
    dry_run: bool | None = None,
    execute: bool = True,
) -> dict[str, Any]:
    """Clone Azure AD groups from one user to another.
    
    Args:
        source_email: Email of user to copy groups FROM
        target_email: Email of user to copy groups TO
        dry_run: Override config dry_run setting
        execute: If False, only return preview without making changes
        
    Returns:
        Dict with clone results
    """
    config = get_config()
    
    # Use config dry_run if not explicitly set
    if dry_run is None:
        dry_run = config.settings.dry_run
    
    logger.info("Starting group clone",
               source=source_email,
               target=target_email,
               dry_run=dry_run,
               execute=execute)
    
    # Get Azure AD adapter
    adapter = get_adapter("azure_ad")
    
    if adapter is None:
        return {
            "success": False,
            "source_user": source_email,
            "target_user": target_email,
            "groups_found": 0,
            "groups_to_add": [],
            "groups_added": [],
            "groups_skipped": [],
            "groups_failed": [],
            "errors": ["Azure AD adapter not available - check config"],
        }
    
    # Call the adapter's clone_groups method
    result = await adapter.clone_groups(source_email, target_email, dry_run=dry_run, execute=execute)
    
    return result


async def onboard_user(
    user: UserData,
    adapters: list[str] | None = None,
    clone_groups_from: str | None = None,
) -> WorkflowResult:
    """Onboard a user to all enabled adapters.
    
    Args:
        user: User data for provisioning
        adapters: Optional list of specific adapters to use.
                 If None, uses all enabled adapters.
        clone_groups_from: Optional email to clone Azure AD groups from
    
    Returns:
        WorkflowResult with results from all adapters
    """
    config = get_config()
    op_logger = OperationLogger("onboard", user.email)
    op_logger.start()
    
    started_at = datetime.utcnow()
    results: list[ProvisionResult] = []
    temp_password: str | None = None
    clone_result: dict[str, Any] | None = None
    
    # Determine which adapters to use
    if adapters:
        adapter_names = adapters
    else:
        adapter_names = config.get_enabled_adapters()
    
    if not adapter_names:
        logger.warning("No adapters enabled", email=user.email)
        return WorkflowResult(
            operation="onboard",
            user_email=user.email,
            success=False,
            results=[],
            started_at=started_at,
        )
    
    # Process each adapter
    for adapter_name in adapter_names:
        # Check if dry run
        if config.settings.dry_run:
            op_logger.step_skipped(adapter_name, "Dry run mode enabled")
            results.append(ProvisionResult(
                adapter=adapter_name,
                success=True,
                message="Skipped (dry run)",
            ))
            continue
        
        try:
            adapter = get_adapter(adapter_name)
            if adapter is None:
                op_logger.step_skipped(adapter_name, "Adapter not available")
                continue
            
            result = await adapter.provision_user(user)
            result.adapter = adapter_name
            results.append(result)
            
            if result.success:
                op_logger.step_success(
                    adapter_name,
                    "User provisioned",
                    system_user_id=result.system_user_id,
                )
                
                # Capture temp password from Azure AD
                if adapter_name == "azure_ad" and result.external_data:
                    temp_password = result.external_data.get("temporary_password")
                
                # Clone groups if this is Azure AD and clone_groups_from is specified
                if adapter_name == "azure_ad" and clone_groups_from:
                    logger.info("Cloning groups after Azure AD provisioning",
                               source=clone_groups_from,
                               target=user.email)
                    clone_result = await clone_user_groups(
                        source_email=clone_groups_from,
                        target_email=user.email,
                        dry_run=False,  # Already past dry run check
                    )
                    if clone_result["success"]:
                        op_logger.step_success(
                            "azure_ad_groups",
                            f"Cloned {len(clone_result['groups_added'])} groups from {clone_groups_from}",
                        )
                    else:
                        op_logger.step_failure(
                            "azure_ad_groups",
                            "Group cloning failed",
                            error=", ".join(clone_result.get("errors", [])),
                        )
            else:
                op_logger.step_failure(
                    adapter_name,
                    "Provisioning failed",
                    error=result.error or "Unknown error",
                )
                
        except Exception as e:
            logger.exception("Adapter error", adapter=adapter_name, error=str(e))
            op_logger.step_failure(adapter_name, "Adapter exception", error=str(e))
            results.append(ProvisionResult(
                adapter=adapter_name,
                success=False,
                error=str(e),
            ))
    
    # Handle dry run group cloning
    if config.settings.dry_run and clone_groups_from and "azure_ad" in adapter_names:
        op_logger.step_skipped("azure_ad_groups", f"Would clone groups from {clone_groups_from} (dry run)")
    
    # Determine overall success
    success = all(r.success for r in results) if results else False
    
    workflow_result = WorkflowResult(
        operation="onboard",
        user_email=user.email,
        success=success,
        results=results,
        started_at=started_at,
        completed_at=datetime.utcnow(),
        temporary_password=temp_password,
    )
    
    # Attach clone result if present
    if clone_result:
        workflow_result.external_data = {"group_clone": clone_result}
    
    op_logger.complete(success)
    
    return workflow_result


async def offboard_user(
    email: str,
    adapters: list[str] | None = None,
) -> WorkflowResult:
    """Offboard a user from all enabled adapters.
    
    Args:
        email: User email to offboard
        adapters: Optional list of specific adapters to use.
                 If None, uses all enabled adapters.
    
    Returns:
        WorkflowResult with results from all adapters
    """
    config = get_config()
    op_logger = OperationLogger("offboard", email)
    op_logger.start()
    
    started_at = datetime.utcnow()
    results: list[ProvisionResult] = []
    
    # Determine which adapters to use
    if adapters:
        adapter_names = adapters
    else:
        adapter_names = config.get_enabled_adapters()
    
    if not adapter_names:
        logger.warning("No adapters enabled", email=email)
        return WorkflowResult(
            operation="offboard",
            user_email=email,
            success=False,
            results=[],
            started_at=started_at,
        )
    
    # Process each adapter
    for adapter_name in adapter_names:
        # Check if dry run
        if config.settings.dry_run:
            op_logger.step_skipped(adapter_name, "Dry run mode enabled")
            results.append(ProvisionResult(
                adapter=adapter_name,
                success=True,
                message="Skipped (dry run)",
            ))
            continue
        
        try:
            adapter = get_adapter(adapter_name)
            if adapter is None:
                op_logger.step_skipped(adapter_name, "Adapter not available")
                continue
            
            # First, find the user
            user_data = await adapter.get_user(email)
            
            if user_data is None:
                op_logger.step_skipped(adapter_name, "User not found")
                results.append(ProvisionResult(
                    adapter=adapter_name,
                    success=True,
                    message="User not found (already removed)",
                ))
                continue
            
            # Get the system user ID
            system_user_id = user_data.get("id") or user_data.get("ZUID")
            
            if not system_user_id:
                op_logger.step_failure(
                    adapter_name,
                    "Could not determine user ID",
                    error="No ID in user data",
                )
                results.append(ProvisionResult(
                    adapter=adapter_name,
                    success=False,
                    error="Could not determine user ID",
                ))
                continue
            
            # Deprovision
            result = await adapter.deprovision_user(system_user_id)
            result.adapter = adapter_name
            results.append(result)
            
            if result.success:
                op_logger.step_success(adapter_name, "User deprovisioned")
            else:
                op_logger.step_failure(
                    adapter_name,
                    "Deprovisioning failed",
                    error=result.error or "Unknown error",
                )
                
        except Exception as e:
            logger.exception("Adapter error", adapter=adapter_name, error=str(e))
            op_logger.step_failure(adapter_name, "Adapter exception", error=str(e))
            results.append(ProvisionResult(
                adapter=adapter_name,
                success=False,
                error=str(e),
            ))
    
    # Determine overall success
    success = all(r.success for r in results) if results else False
    
    workflow_result = WorkflowResult(
        operation="offboard",
        user_email=email,
        success=success,
        results=results,
        started_at=started_at,
        completed_at=datetime.utcnow(),
    )
    
    op_logger.complete(success)
    
    return workflow_result
