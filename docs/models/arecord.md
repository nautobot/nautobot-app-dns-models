# A Record Model

The A Record model is used to represent IPv4 address records in DNS. It maps a hostname to an IPv4 address.

- `name` (string): FQDN of the record, without TLD.
- `zone` (DNSZoneModel): The DNS zone this record belongs to.
- `ttl` (integer): Time to live for the record.
- `description` (string): Description of the record.
- `comment` (string): Comment for the record.
- `enabled` (boolean, default `True`): Indicates whether the record is eligible for publication by external integrations. This app does not publish records or enforce this setting.
- `ip_address` (IPAddress): IPv4 address for the record (A records must use IPv4).

When the parent `DNSZone` has `auto_create_ptr` enabled, creating an A record automatically creates a matching PTR record in the most-specific reverse zone within the same DNS view. The PTR record is linked to the A record's IP Address. See [DNS Zone](dnszone.md) for details.

+++ 2.0.0
    `address` field in A Record is now `ip_address`

An A record in a parent zone at the name of a delegation's name server is that delegation's glue. See [DNS Delegation](dnsdelegation.md#name-servers-and-glue).
