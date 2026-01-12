"""CLI interface for identity automation.

Usage:
    identity-auto onboard --email user@example.com --first-name John --last-name Doe
    identity-auto offboard --email user@example.com
    identity-auto validate-config
"""

import asyncio
import sys
from pathlib import Path

import click

from identity_automation.core.config_loader import load_config, get_config
from identity_automation.core.logging import setup_logging, get_logger
from identity_automation.core.models import UserData
from identity_automation.core.workflow import onboard_user, offboard_user, clone_user_groups
from identity_automation.core.user_loader import load_user_file, get_adapters_for_user


@click.group()
@click.option("--config", "-c", type=click.Path(exists=True), help="Path to config file")
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option("--mock", is_flag=True, help="Use mock data (no real API calls)")
@click.pass_context
def cli(ctx: click.Context, config: str | None, verbose: bool, mock: bool) -> None:
    """Identity Automation CLI - Provision and deprovision users."""
    ctx.ensure_object(dict)
    
    ctx.obj["mock_mode"] = mock
    
    if mock:
        click.echo(click.style("🔶 MOCK MODE - Using fake data, no real API calls", fg="yellow"))
        # Still load config for structure, but won't use real credentials
        try:
            cfg = load_config(config_path=config)
        except Exception:
            # In mock mode, config errors are okay
            from identity_automation.core.config_loader import Config
            cfg = Config()
        ctx.obj["config"] = cfg
        ctx.obj["logger"] = None
        return
    
    # Normal mode - load configuration
    cfg = load_config(config_path=config)
    ctx.obj["config"] = cfg
    
    # Setup logging
    log_level = "DEBUG" if verbose else cfg.settings.log_level
    setup_logging(level=log_level, log_file=cfg.settings.log_file)
    
    ctx.obj["logger"] = get_logger(__name__)


@cli.command()
@click.argument("user_file", type=click.Path(exists=True))
@click.option("--adapters", "-a", multiple=True, help="Override adapters (can repeat)")
@click.option("--clone-groups-from", "-g", help="Clone Azure AD groups from this user's email")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
@click.pass_context
def onboard(
    ctx: click.Context,
    user_file: str,
    adapters: tuple[str, ...],
    clone_groups_from: str | None,
    yes: bool,
) -> None:
    """Onboard user(s) from a YAML file.
    
    \b
    Examples:
        identity-auto onboard users/john.doe.yaml
        identity-auto onboard users/new_hires.yaml
        identity-auto onboard users/john.doe.yaml --adapters zoom --adapters miro
        identity-auto onboard users/john.doe.yaml --clone-groups-from jane.smith@example.com
        identity-auto onboard users/john.doe.yaml --yes
    """
    logger = ctx.obj["logger"]
    config = ctx.obj["config"]
    
    # Load user file
    try:
        user_result = load_user_file(user_file)
    except (FileNotFoundError, ValueError) as e:
        click.echo(click.style(f"Error: {e}", fg="red"))
        sys.exit(1)
    
    click.echo(f"Loading {len(user_result)} user(s) from {user_file}")
    
    if config.settings.dry_run:
        click.echo(click.style("DRY RUN MODE - No changes will be made", fg="yellow"))
    
    # Build preview of all users
    preview_data = []
    for user_def in user_result.users:
        # Determine adapters
        if adapters:
            adapter_list = list(adapters)
        else:
            adapter_list = get_adapters_for_user(user_def, user_result.default_adapters)
        
        # Determine clone_groups_from (CLI option overrides YAML)
        groups_source = clone_groups_from or user_def.clone_groups_from
        
        preview_data.append({
            "user_def": user_def,
            "adapter_list": adapter_list,
            "groups_source": groups_source,
            "groups_preview": None,  # Will be populated if groups_source is set
            "existing_user": None,   # Will be populated if user exists in Azure AD
            "enable_account": False, # Will be set to True if user wants to re-enable
        })
    
    # Check for existing users and fetch groups preview
    click.echo("\nAnalyzing...")
    
    from identity_automation.adapters import get_adapter
    azure_adapter = get_adapter("azure_ad")
    
    for data in preview_data:
        # Check if user exists in Azure AD
        if azure_adapter and "azure_ad" in data["adapter_list"]:
            existing = asyncio.run(azure_adapter.get_user(data["user_def"].email))
            if existing:
                data["existing_user"] = existing
        
        # Get groups preview if clone_groups_from is set
        if data["groups_source"] and "azure_ad" in data["adapter_list"]:
            groups_preview = asyncio.run(clone_user_groups(
                data["groups_source"], 
                data["user_def"].email,
                execute=False
            ))
            data["groups_preview"] = groups_preview
    
    # Show preview
    click.echo(f"\n{'='*50}")
    click.echo("ONBOARDING PREVIEW")
    click.echo(f"{'='*50}")
    
    has_disabled_accounts = False
    
    for i, data in enumerate(preview_data, 1):
        user_def = data["user_def"]
        click.echo(f"\n[{i}] {user_def.email}")
        click.echo(f"    Name: {user_def.first_name} {user_def.last_name}")
        if user_def.department:
            click.echo(f"    Department: {user_def.department}")
        if user_def.job_title:
            click.echo(f"    Title: {user_def.job_title}")
        
        # Show existing user status
        if data["existing_user"]:
            existing = data["existing_user"]
            is_enabled = existing.get("accountEnabled", False)
            
            if is_enabled:
                click.echo(click.style(f"    ⚠ Azure AD: Account EXISTS (ENABLED)", fg="yellow"))
                click.echo(f"      Display Name: {existing.get('displayName', 'N/A')}")
            else:
                click.echo(click.style(f"    ⚠ Azure AD: Account EXISTS (DISABLED)", fg="red"))
                click.echo(f"      Display Name: {existing.get('displayName', 'N/A')}")
                has_disabled_accounts = True
        else:
            click.echo(click.style(f"    Azure AD: New account will be created", fg="green"))
        
        click.echo(f"    Adapters: {', '.join(data['adapter_list'])}")
        
        if data["groups_source"]:
            click.echo(click.style(f"    Clone groups from: {data['groups_source']}", fg="cyan"))
            
            # Show groups that will be cloned
            if data["groups_preview"]:
                preview = data["groups_preview"]
                if preview.get("errors"):
                    for error in preview["errors"]:
                        click.echo(click.style(f"      ⚠ {error}", fg="yellow"))
                else:
                    groups_to_add = preview.get("groups_to_add", [])
                    if groups_to_add:
                        click.echo(f"    Groups to add ({len(groups_to_add)}):")
                        for group in groups_to_add:
                            click.echo(f"      + {group}")
                    else:
                        click.echo("      (No new groups to add)")
    
    click.echo(f"\n{'='*50}")
    
    # Handle disabled accounts - ask if they should be re-enabled
    if has_disabled_accounts and not config.settings.dry_run:
        click.echo(click.style("\n⚠ Some accounts are DISABLED in Azure AD.", fg="yellow"))
        
        for data in preview_data:
            if data["existing_user"] and not data["existing_user"].get("accountEnabled", False):
                if yes or click.confirm(click.style(
                    f"Re-enable disabled account for {data['user_def'].email}?", 
                    fg="yellow"
                )):
                    data["enable_account"] = True
                    click.echo(f"  Will re-enable: {data['user_def'].email}")
                else:
                    click.echo(f"  Skipping re-enable for: {data['user_def'].email}")
        
        click.echo()
    
    # Confirmation prompt
    if not yes and not config.settings.dry_run:
        user_count = len(preview_data)
        if not click.confirm(click.style(f"Proceed with onboarding {user_count} user(s)?", fg="yellow")):
            click.echo("Cancelled.")
            sys.exit(0)
    
    # Process each user
    all_success = True
    results = []
    
    for data in preview_data:
        user_def = data["user_def"]
        adapter_list = data["adapter_list"]
        groups_source = data["groups_source"]
        
        click.echo(f"\n{'='*50}")
        click.echo(f"Onboarding: {user_def.email}")
        click.echo(f"{'='*50}")
        
        # Re-enable disabled account if requested
        if data["enable_account"] and azure_adapter:
            existing = data["existing_user"]
            click.echo(f"Re-enabling disabled account...")
            enable_result = asyncio.run(azure_adapter.enable_user(existing["id"]))
            if enable_result.success:
                click.echo(click.style("  ✓ Account re-enabled", fg="green"))
            else:
                click.echo(click.style(f"  ✗ Failed to re-enable: {enable_result.error}", fg="red"))
        click.echo(f"Onboarding: {user_def.email}")
        click.echo(f"{'='*50}")
        
        # Convert to UserData and run workflow
        user_data = user_def.to_user_data()
        result = asyncio.run(onboard_user(
            user_data, 
            adapters=adapter_list,
            clone_groups_from=groups_source,
        ))
        results.append(result)
        
        # Display result
        click.echo(result.summary())
        
        if result.temporary_password:
            click.echo(f"\nTemporary Password: {result.temporary_password}")
            click.echo("(User must change on first login)")
        
        # Display group clone results if present
        if result.external_data and "group_clone" in result.external_data:
            clone_info = result.external_data["group_clone"]
            click.echo(f"\nGroup Cloning:")
            click.echo(f"  Source: {clone_info['source_user']}")
            click.echo(f"  Groups found: {clone_info['groups_found']}")
            click.echo(f"  Groups added: {len(clone_info['groups_added'])}")
            if clone_info['groups_added']:
                for g in clone_info['groups_added']:
                    click.echo(f"    ✓ {g}")
            click.echo(f"  Groups skipped (already member): {len(clone_info['groups_skipped'])}")
            if clone_info['groups_failed']:
                click.echo(f"  Groups failed: {len(clone_info['groups_failed'])}")
                for g in clone_info['groups_failed']:
                    click.echo(click.style(f"    ✗ {g}", fg="red"))
        
        if not result.success:
            all_success = False
    
    # Summary for batch
    if len(results) > 1:
        click.echo(f"\n{'='*50}")
        click.echo("BATCH SUMMARY")
        click.echo(f"{'='*50}")
        succeeded = sum(1 for r in results if r.success)
        click.echo(f"Total: {len(results)}")
        click.echo(f"Succeeded: {succeeded}")
        click.echo(f"Failed: {len(results) - succeeded}")
    
    sys.exit(0 if all_success else 1)


@cli.command()
@click.argument("user_file", type=click.Path(exists=True))
@click.option("--adapters", "-a", multiple=True, help="Override adapters (can repeat)")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
@click.pass_context
def offboard(
    ctx: click.Context,
    user_file: str,
    adapters: tuple[str, ...],
    yes: bool,
) -> None:
    """Offboard user(s) from a YAML file.
    
    \b
    Examples:
        identity-auto offboard users/john.doe.yaml
        identity-auto offboard users/terminations.yaml
        identity-auto offboard users/john.doe.yaml --yes
    """
    logger = ctx.obj["logger"]
    config = ctx.obj["config"]
    
    # Load user file
    try:
        user_result = load_user_file(user_file)
    except (FileNotFoundError, ValueError) as e:
        click.echo(click.style(f"Error: {e}", fg="red"))
        sys.exit(1)
    
    click.echo(f"Loading {len(user_result)} user(s) from {user_file}")
    
    if config.settings.dry_run:
        click.echo(click.style("DRY RUN MODE - No changes will be made", fg="yellow"))
    
    # Build preview of all users
    preview_data = []
    for user_def in user_result.users:
        # Determine adapters
        if adapters:
            adapter_list = list(adapters)
        else:
            adapter_list = get_adapters_for_user(user_def, user_result.default_adapters)
        
        preview_data.append({
            "user_def": user_def,
            "adapter_list": adapter_list,
        })
    
    # Show preview
    click.echo(f"\n{'='*50}")
    click.echo(click.style("⚠️  OFFBOARDING PREVIEW", fg="red"))
    click.echo(f"{'='*50}")
    
    for i, data in enumerate(preview_data, 1):
        user_def = data["user_def"]
        click.echo(f"\n[{i}] {user_def.email}")
        click.echo(f"    Name: {user_def.first_name} {user_def.last_name}")
        click.echo(f"    Adapters to disable: {', '.join(data['adapter_list'])}")
    
    click.echo(f"\n{'='*50}")
    click.echo(click.style("This will DISABLE access for the above user(s).", fg="red"))
    
    # Confirmation prompt
    if not yes and not config.settings.dry_run:
        user_count = len(preview_data)
        if not click.confirm(click.style(f"Proceed with offboarding {user_count} user(s)?", fg="red")):
            click.echo("Cancelled.")
            sys.exit(0)
    
    # Process each user
    all_success = True
    results = []
    
    for data in preview_data:
        user_def = data["user_def"]
        adapter_list = data["adapter_list"]
        
        click.echo(f"\n{'='*50}")
        click.echo(f"Offboarding: {user_def.email}")
        click.echo(f"{'='*50}")
        
        result = asyncio.run(offboard_user(user_def.email, adapters=adapter_list))
        results.append(result)
        
        # Display result
        click.echo(result.summary())
        
        if not result.success:
            all_success = False
    
    # Summary for batch
    if len(results) > 1:
        click.echo(f"\n{'='*50}")
        click.echo("BATCH SUMMARY")
        click.echo(f"{'='*50}")
        succeeded = sum(1 for r in results if r.success)
        click.echo(f"Total: {len(results)}")
        click.echo(f"Succeeded: {succeeded}")
        click.echo(f"Failed: {len(results) - succeeded}")
    
    sys.exit(0 if all_success else 1)


@cli.command("validate-config")
@click.pass_context
def validate_config(ctx: click.Context) -> None:
    """Validate configuration and test adapter connections."""
    config = ctx.obj["config"]
    logger = ctx.obj["logger"]
    
    click.echo("Validating configuration...\n")
    
    # Show settings
    click.echo("Settings:")
    click.echo(f"  Log Level: {config.settings.log_level}")
    click.echo(f"  Dry Run: {config.settings.dry_run}")
    click.echo(f"  Log File: {config.settings.log_file or 'None'}")
    
    # Show enabled adapters
    enabled = config.get_enabled_adapters()
    click.echo(f"\nEnabled Adapters: {len(enabled)}")
    
    if not enabled:
        click.echo(click.style("  No adapters enabled!", fg="yellow"))
        return
    
    # Test each adapter
    click.echo("\nTesting adapter connections...")
    
    from identity_automation.adapters import get_adapter
    
    all_ok = True
    for name in enabled:
        adapter = get_adapter(name)
        if adapter is None:
            click.echo(f"  {name}: " + click.style("NOT FOUND", fg="red"))
            all_ok = False
            continue
        
        try:
            connected = asyncio.run(adapter.check_connection())
            if connected:
                click.echo(f"  {name}: " + click.style("OK", fg="green"))
            else:
                click.echo(f"  {name}: " + click.style("FAILED", fg="red"))
                all_ok = False
        except Exception as e:
            click.echo(f"  {name}: " + click.style(f"ERROR - {e}", fg="red"))
            all_ok = False
    
    click.echo()
    if all_ok:
        click.echo(click.style("Configuration is valid!", fg="green"))
        sys.exit(0)
    else:
        click.echo(click.style("Configuration has issues.", fg="red"))
        sys.exit(1)


@cli.command("list-adapters")
@click.pass_context
def list_adapters(ctx: click.Context) -> None:
    """List all available adapters and their status."""
    config = ctx.obj["config"]
    
    click.echo("Available Adapters:\n")
    
    adapters_info = [
        ("azure_ad", config.adapters.azure_ad.enabled, "Microsoft Entra ID / Azure AD"),
        ("zoom", config.adapters.zoom.enabled, "Zoom (SCIM)"),
        ("miro", config.adapters.miro.enabled, "Miro (SCIM)"),
        ("hubspot", config.adapters.hubspot.enabled, "HubSpot"),
        ("zoho", config.adapters.zoho.enabled, "Zoho Directory"),
        ("ringcentral", config.adapters.ringcentral.enabled, "RingCentral (SCIM)"),
        ("chatgpt", config.adapters.chatgpt.enabled, "ChatGPT / OpenAI"),
    ]
    
    for name, enabled, description in adapters_info:
        status = click.style("ENABLED", fg="green") if enabled else click.style("disabled", fg="yellow")
        click.echo(f"  {name:15} [{status}] - {description}")


@cli.command("clone-groups")
@click.argument("source_email")
@click.argument("target_email")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
@click.pass_context
def clone_groups(ctx: click.Context, source_email: str, target_email: str, yes: bool) -> None:
    """Clone Azure AD group memberships from one user to another.
    
    \b
    Arguments:
        SOURCE_EMAIL  User to copy groups FROM
        TARGET_EMAIL  User to copy groups TO
    
    \b
    Options:
        -y, --yes     Skip confirmation prompt
    
    \b
    Examples:
        identity-auto clone-groups jane.smith@example.com john.doe@example.com
        identity-auto clone-groups jane.smith@example.com john.doe@example.com --yes
        identity-auto --mock clone-groups jane.smith@example.com john.doe@example.com
    
    This copies all Azure AD group memberships from source to target.
    Groups that target is already a member of will be skipped.
    """
    config = ctx.obj["config"]
    mock_mode = ctx.obj.get("mock_mode", False)
    
    click.echo(f"Cloning Azure AD groups")
    click.echo(f"  From: {source_email}")
    click.echo(f"  To:   {target_email}")
    
    if not mock_mode and config.settings.dry_run:
        click.echo(click.style("\nDRY RUN MODE - No changes will be made", fg="yellow"))
    
    click.echo()
    
    if mock_mode:
        # Use mock data
        from identity_automation.mock_data import mock_clone_groups, list_mock_users
        result = mock_clone_groups(source_email, target_email)
        
        # Show available users if error
        if result["errors"] and "not found" in result["errors"][0]:
            click.echo("\nAvailable mock users:")
            for email in list_mock_users():
                click.echo(f"  - {email}")
    else:
        # Step 1: Get preview of changes
        click.echo("Analyzing group memberships...")
        preview = asyncio.run(clone_user_groups(source_email, target_email, execute=False))
        
        # Check for errors
        if preview["errors"]:
            for error in preview["errors"]:
                click.echo(click.style(f"Error: {error}", fg="red"))
            sys.exit(1)
        
        # Display preview
        click.echo(f"\nGroups found on source: {preview['groups_found']}")
        
        if preview["groups_to_add"]:
            click.echo(click.style(f"\nGroups to ADD ({len(preview['groups_to_add'])}):", fg="cyan"))
            for group in preview["groups_to_add"]:
                click.echo(f"  + {group}")
        
        if preview["groups_skipped"]:
            click.echo(f"\nGroups to SKIP - already a member ({len(preview['groups_skipped'])}):")
            for group in preview["groups_skipped"]:
                click.echo(f"  ~ {group}")
        
        # Check if there's anything to do
        if not preview["groups_to_add"]:
            click.echo(click.style("\nNo groups to add - target user already has all source groups.", fg="yellow"))
            sys.exit(0)
        
        # Confirmation prompt
        if not yes and not config.settings.dry_run:
            click.echo()
            if not click.confirm(click.style(f"Add {len(preview['groups_to_add'])} group(s) to {target_email}?", fg="yellow")):
                click.echo("Cancelled.")
                sys.exit(0)
        
        # Step 2: Execute the changes
        if config.settings.dry_run:
            result = preview
            result["groups_added"] = result["groups_to_add"]
        else:
            click.echo("\nApplying changes...")
            result = asyncio.run(clone_user_groups(source_email, target_email, execute=True))
    
    # Display final results
    if result.get("errors"):
        for error in result["errors"]:
            click.echo(click.style(f"Error: {error}", fg="red"))
        sys.exit(1)
    
    click.echo()
    
    if result.get("groups_added"):
        click.echo(click.style(f"Groups added ({len(result['groups_added'])}):", fg="green"))
        for group in result["groups_added"]:
            click.echo(f"  ✓ {group}")
    
    if result.get("groups_skipped") and not mock_mode:
        # Only show skipped in final results for mock mode (already shown in preview for real mode)
        pass
    elif result.get("groups_skipped"):
        click.echo(f"\nGroups skipped - already a member ({len(result['groups_skipped'])}):")
        for group in result["groups_skipped"]:
            click.echo(f"  ~ {group}")
    
    if result.get("groups_failed"):
        click.echo(click.style(f"\nGroups failed ({len(result['groups_failed'])}):", fg="red"))
        for group in result["groups_failed"]:
            click.echo(f"  ✗ {group}")
    
    click.echo()
    if result.get("success", False):
        click.echo(click.style("Group cloning completed successfully!", fg="green"))
        sys.exit(0)
    else:
        click.echo(click.style("Group cloning completed with errors.", fg="yellow"))
        sys.exit(1)


@cli.command("list-groups")
@click.argument("user_email")
@click.pass_context
def list_groups(ctx: click.Context, user_email: str) -> None:
    """List all Azure AD groups a user belongs to.
    
    \b
    Arguments:
        USER_EMAIL  Email of the user to list groups for
    
    \b
    Examples:
        identity-auto list-groups jane.smith@example.com
        identity-auto --mock list-groups jane.smith@example.com
    """
    mock_mode = ctx.obj.get("mock_mode", False)
    
    click.echo(f"Fetching Azure AD groups for: {user_email}\n")
    
    if mock_mode:
        # Use mock data
        from identity_automation.mock_data import get_mock_user, get_mock_user_groups, list_mock_users
        
        user = get_mock_user(user_email)
        if not user:
            click.echo(click.style(f"User not found: {user_email}", fg="red"))
            click.echo("\nAvailable mock users:")
            for email in list_mock_users():
                click.echo(f"  - {email}")
            sys.exit(1)
        
        groups = get_mock_user_groups(user_email)
    else:
        # Use real Azure AD
        from identity_automation.adapters import get_adapter
        
        adapter = get_adapter("azure_ad")
        if adapter is None:
            click.echo(click.style("Error: Azure AD adapter not available - check config", fg="red"))
            sys.exit(1)
        
        groups = asyncio.run(adapter.get_user_groups(user_email))
    
    if not groups:
        click.echo("No groups found (or user not found)")
        sys.exit(0)
    
    click.echo(f"Found {len(groups)} group(s):\n")
    
    for group in groups:
        group_type = []
        if group.get("securityEnabled"):
            group_type.append("Security")
        if group.get("mailEnabled"):
            group_type.append("Mail")
        if "Unified" in group.get("groupTypes", []):
            group_type.append("Microsoft 365")
        
        type_str = f"[{', '.join(group_type)}]" if group_type else ""
        
        click.echo(f"  {group['displayName']} {type_str}")
        if group.get("description"):
            click.echo(f"    {group['description'][:60]}...")
        click.echo(f"    ID: {group['id']}")
        click.echo()


@cli.command("mock-users")
def mock_users() -> None:
    """List all available mock users for testing.
    
    \b
    Examples:
        identity-auto mock-users
    
    Use these emails with --mock flag:
        identity-auto --mock list-groups jane.smith@example.com
    """
    from identity_automation.mock_data import MOCK_USERS, USER_GROUP_MEMBERSHIPS
    
    click.echo("Available Mock Users for Testing")
    click.echo("=" * 50)
    click.echo()
    
    for email, user in MOCK_USERS.items():
        group_count = len(USER_GROUP_MEMBERSHIPS.get(email, []))
        click.echo(f"  {email}")
        click.echo(f"    Name: {user['displayName']}")
        click.echo(f"    Department: {user['department']}")
        click.echo(f"    Title: {user['jobTitle']}")
        click.echo(f"    Groups: {group_count}")
        click.echo()
    
    click.echo("Usage:")
    click.echo("  identity-auto --mock list-groups <email>")
    click.echo("  identity-auto --mock clone-groups <source> <target>")


if __name__ == "__main__":
    cli()
