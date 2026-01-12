# Identity Automation v2

Modular identity automation system with YAML-based configuration.

## Project Structure

```
identity_automation/
├── config/
│   ├── config.example.yaml       # Template (copy to config.yaml)
│   └── config.yaml               # Your config (git-ignored)
├── users/
│   ├── john.doe.example.yaml     # Single user template
│   ├── batch.example.yaml        # Batch user template
│   └── *.yaml                    # Your user files (git-ignored)
├── identity_automation/
│   ├── main.py                   # CLI interface
│   ├── core/
│   │   ├── config_loader.py      # YAML config loading
│   │   ├── user_loader.py        # User file loading
│   │   ├── logging.py            # Structured logging
│   │   ├── models.py             # Data models (no DB)
│   │   └── workflow.py           # Onboard/offboard orchestration
│   └── adapters/
│       ├── azure_ad/
│       ├── zoom/
│       ├── miro/
│       ├── hubspot/
│       ├── zoho/
│       ├── ringcentral/
│       └── chatgpt/
├── tests/
└── pyproject.toml
```

## Quick Start

```bash
# Install
pip install -e ".[dev]"

# Setup config
cp config/config.example.yaml config/config.yaml
nano config/config.yaml  # Add your credentials

# Create a user file
cp users/john.doe.example.yaml users/mark.whitfield.yaml
nano users/mark.whitfield.yaml  # Edit user details

# Onboard the user
python -m identity_automation.main onboard users/mark.whitfield.yaml

# Offboard the user
python -m identity_automation.main offboard users/mark.whitfield.yaml
```

## Configuration

Edit `config/config.yaml` with your adapter credentials:

```yaml
settings:
  log_level: INFO
  dry_run: true  # Set to false for real changes

adapters:
  azure_ad:
    enabled: true
    tenant_id: "your-tenant-id"
    client_id: "your-client-id"
    client_secret: "your-secret"

  zoom:
    enabled: true
    scim_token: "your-zoom-token"

  miro:
    enabled: false  # Disabled
```

## User Files

Define users in YAML files in the `users/` folder:

### Single User

```yaml
# users/mark.whitfield.yaml
email: mark.whitfield@example.com
first_name: Mark
last_name: Whitfield
department: Engineering
job_title: Senior Developer

# Optional: specify which adapters to use
adapters:
  - azure_ad
  - zoom
  - miro
```

### Batch Users

```yaml
# users/new_hires.yaml
default_adapters:
  - azure_ad
  - zoom
  - hubspot

users:
  - email: alice@example.com
    first_name: Alice
    last_name: Johnson
    department: Marketing

  - email: bob@example.com
    first_name: Bob
    last_name: Smith
    department: Engineering
```

## CLI Commands

```bash
# Onboard single user
python -m identity_automation.main onboard users/mark.whitfield.yaml

# Onboard batch
python -m identity_automation.main onboard users/new_hires.yaml

# Offboard
python -m identity_automation.main offboard users/mark.whitfield.yaml

# Override adapters from command line
python -m identity_automation.main onboard users/mark.whitfield.yaml -a zoom -a miro

# Validate config
python -m identity_automation.main validate-config

# List adapters
python -m identity_automation.main list-adapters
```

## Dry Run Testing

Set `dry_run: true` in your config:

```yaml
# config/config.yaml
settings:
  dry_run: true   # No real changes made
  log_level: DEBUG
```

Then run normally - output shows what *would* happen:

```
Loading 1 user(s) from users/mark.whitfield.yaml
DRY RUN MODE - No changes will be made

==================================================
Onboarding: mark.whitfield@example.com
==================================================
Workflow: ONBOARD
User: mark.whitfield@example.com
Status: SUCCESS
Duration: 3ms
Succeeded: azure_ad, zoom, miro (skipped - dry run)
Failed: None
==================================================
```

## Features

- **User Files**: Define users in YAML, not command line args
- **Batch Processing**: Onboard/offboard multiple users at once
- **Modular Adapters**: Each service is a separate module
- **YAML Configuration**: Easy to read and edit
- **Comprehensive Logging**: Structured logging
- **No Database**: Stateless operation, no user data stored
- **Dry Run Mode**: Test without making real changes
