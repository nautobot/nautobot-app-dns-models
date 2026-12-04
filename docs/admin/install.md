# Installing the App in Nautobot

Here you will find detailed instructions on how to **install** and **configure** the App within your Nautobot environment.

## Prerequisites

- The app is compatible with Nautobot 3.1.0 and higher.
- Databases supported: PostgreSQL, MySQL

!!! note
    Please check the [dedicated page](compatibility_matrix.md) for a full compatibility matrix and the deprecation policy.

### Access Requirements

No access to other systems is required to use this app.

## Install Guide

!!! note
    Apps can be installed from the [Python Package Index](https://pypi.org/) or locally. See the [Nautobot documentation](https://docs.nautobot.com/projects/core/en/stable/user-guide/administration/installation/app-install/) for more details. The pip package name for this app is [`nautobot-dns-models`](https://pypi.org/project/nautobot-dns-models/).

The app is available as a Python package via PyPI and can be installed with `pip`:

```shell
pip install nautobot-dns-models
```

To ensure Nautobot DNS Models is automatically re-installed during future upgrades, create a file named `local_requirements.txt` (if not already existing) in the Nautobot root directory (alongside `requirements.txt`) and list the `nautobot-dns-models` package:

```shell
echo nautobot-dns-models >> local_requirements.txt
```

Once installed, the app needs to be enabled in your Nautobot configuration. The following block of code below shows the additional configuration required to be added to your `nautobot_config.py` file:

- Append `"nautobot_dns_models"` to the `PLUGINS` list.
- Append the `"nautobot_dns_models"` dictionary to the `PLUGINS_CONFIG` dictionary and override any defaults.

```python
# In your nautobot_config.py
PLUGINS = ["nautobot_dns_models"]

# PLUGINS_CONFIG = {
#   "nautobot_dns_models": {
#     ADD YOUR SETTINGS HERE
#   }
# }
```

Once the Nautobot configuration is updated, run the Post Upgrade command (`nautobot-server post_upgrade`) to run migrations and clear any cache:

```shell
nautobot-server post_upgrade
```

Then restart (if necessary) the Nautobot services which may include:

- Nautobot
- Nautobot Workers
- Nautobot Scheduler

```shell
sudo systemctl restart nautobot nautobot-worker nautobot-scheduler
```

## App Configuration

This option is configured via the Admin GUI.

`DNS_VALIDATION_LEVEL` (default: "Wire format")

This setting controls the DNS validation level applied to zones and records:

- **Disabled** - No DNS validation is performed
- **Wire format** - Enforces DNS label and name length rules as specified in [RFC 1035 §3.1](https://datatracker.ietf.org/doc/html/rfc1035#section-3.1):
    - Each label (the parts of the name separated by dots) must be no more than 63 bytes in wire format
    - Empty labels (e.g., consecutive dots or leading/trailing dots) are not allowed
    - The total length of the fully qualified DNS name (including all dots, in wire format) must not exceed 255 bytes

    It also enforces the TXT record content length rules from [RFC 1035 §3.3.14](https://datatracker.ietf.org/doc/html/rfc1035#section-3.3.14):

    - Each `<character-string>` within a TXT record must be no more than 255 bytes
    - The total TXT record data, including the length byte that prefixes each character-string, must not exceed 65535 bytes

    See the [TXT Record model](../models/txtrecord.md#txt-record-content) documentation for how long values are split into character-strings.

`CNAME_RESTRICTION_ENABLED` (default: "False")

- **Disabled** - No CNAME exclusivity checks are performed.
- **Enabled** - Enforces CNAME exclusivity within a zone per [RFC 1912 §2.4](https://datatracker.ietf.org/doc/html/rfc1912#section-2.4) semantics:
    - A CNAME cannot co-exist with any other record type that has the exact same `name` in the same `zone`.
    - Conversely, a non‑CNAME record cannot co-exist where a CNAME with the exact same `name` exists in the same `zone`.
    - A CNAME also cannot co-exist with a [DNS delegation](../models/dnsdelegation.md) of the same `name` in the same `zone`, in either order. This comparison ignores letter case.
    - Name comparison between records is exact. A zone‑qualified `name` such as `host.example.com` is distinct from the relative `host` under zone `example.com`. A trailing dot is ignored (e.g., `host.example.com.` is treated as `host.example.com`).

`DELEGATION_COMPLIANCE_ENABLED` (default: "False")

- **Disabled** - The DNS delegation [Data Compliance rules](../models/dnsdelegation.md#data-compliance) do not run, and no results are recorded.
- **Enabled** - The rules run when zones, delegations and records are saved, and when the job **Run Registered Data Compliance Rules** runs. Each checked object keeps one result per rule.

`PTR_IP_ADDRESS_MATCH_ENFORCED` (default: "False")

- **Disabled** - A PTR record may be linked to any IP Address.
- **Enabled** - A PTR record linked to an IP Address must have a fully qualified name (`name` + `zone`) equal to that IP Address's reverse pointer, as defined in [RFC 1035 §3.5](https://datatracker.ietf.org/doc/html/rfc1035#section-3.5) and [RFC 3596 §2.5](https://datatracker.ietf.org/doc/html/rfc3596#section-2.5). For example, a PTR record with name `1` in zone `0.0.10.in-addr.arpa` may only be linked to `10.0.0.1`.

PTR records without a linked IP Address are never checked.
