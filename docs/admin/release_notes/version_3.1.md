# v3.1 Release Notes

This document describes all new features and changes in the release. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/) and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Release Overview

- Added support for Catalog Zones based on RFC 9432.
- Added support for DNS delegations and forwarding features.
- Changed PTR records to be linked to IP addresses. 

<!-- towncrier release notes start -->

## [v3.1.0 (2026-12-07)](https://github.com/nautobot/nautobot-app-dns-models/releases/tag/v3.1.0)

### Added

- [#69](https://github.com/nautobot/nautobot-app-dns-models/issues/69) - Added an optional `ip_address` field to `PTRRecord`, linking each PTR record to at most one IP Address and each IP Address to many PTR records.
- [#69](https://github.com/nautobot/nautobot-app-dns-models/issues/69) - Added the `PTR_IP_ADDRESS_MATCH_ENFORCED` setting (default `False`) to require a linked PTR record's name to match the IP Address's reverse pointer.
- [#69](https://github.com/nautobot/nautobot-app-dns-models/issues/69) - Added the `link_ptr_records_to_ip_addresses` management command to preview and link existing PTR records to IP Addresses.
- [#212](https://github.com/nautobot/nautobot-app-dns-models/issues/212) - Added RFC 9432 catalog zone support.
- [#289](https://github.com/nautobot/nautobot-app-dns-models/issues/289) - Added a derived parent zone to DNS zones, so zones are organized by their place in the DNS name hierarchy within each DNS view.
- [#290](https://github.com/nautobot/nautobot-app-dns-models/issues/290) - Added DNS delegations, which mark a zone cut in a parent zone and report missing glue, mismatched child zone data and records hidden below the cut under Data Compliance when the `DELEGATION_COMPLIANCE_ENABLED` setting is enabled.
- [#291](https://github.com/nautobot/nautobot-app-dns-models/issues/291) - Added DNS forwarders and DNS forwarding rules, so each DNS view can record which upstream name servers resolve queries for a domain.

### Changed

- [#69](https://github.com/nautobot/nautobot-app-dns-models/issues/69) - Changed auto-created PTR records to be linked to the IP Address of the A/AAAA record that created them.

### Fixed

- [#287](https://github.com/nautobot/nautobot-app-dns-models/issues/287) - Fixed the PTR records panel on the IP Address detail page showing no PTR records. The panel now shows PTR records linked through `ip_address`, instead of matching `ptrdname` against the IP Address's reverse pointer. Run `link_ptr_records_to_ip_addresses` to link existing PTR records.
- [#287](https://github.com/nautobot/nautobot-app-dns-models/issues/287) - Fixed the "add PTR record" link on the IP Address detail page pre-filling `name` and `ptrdname` with each other's values.

### Documentation

- [#310](https://github.com/nautobot/nautobot-app-dns-models/issues/310) - Added the `Check DNS Zone Name Collisions` job from version 2.3.1 to the upgrade guide.

### Housekeeping

- [#240](https://github.com/nautobot/nautobot-app-dns-models/issues/240) - Added example data covering every DNS Models object type to `invoke generate-test-data`.
- [#304](https://github.com/nautobot/nautobot-app-dns-models/issues/304) - Updating CODEOWNERS
- [#314](https://github.com/nautobot/nautobot-app-dns-models/issues/314) - Merged the unreleased migrations into two migrations.
