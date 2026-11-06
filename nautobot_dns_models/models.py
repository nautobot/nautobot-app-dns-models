"""Models for Nautobot DNS Models."""
# pylint: disable=too-many-lines

import base64
import hashlib
import uuid

import ipaddress

from constance import config as constance_config
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, validate_email
from django.db import models, transaction
from django.db.models import ProtectedError, Q
from django.db.models.functions import Lower
from nautobot.apps.models import BaseManager, BaseModel, ChangeLoggedModel, PrimaryModel, extras_features
from nautobot.core.models.fields import ForeignKeyWithAutoRelatedName
from nautobot.extras.models import StatusField
from nautobot.ipam.choices import IPAddressVersionChoices
from netutils.ip import ipaddress_address

from nautobot_dns_models.choices import DNSZoneTypeChoices, NameServerRelationshipChoices
from nautobot_dns_models.querysets import (
    SYSTEM_MANAGED_DELETE_ERROR,
    SYSTEM_MANAGED_WRITE_ERROR,
    DNSRecordQuerySet,
    DNSZoneQuerySet,
)
from nautobot_dns_models.system_writes import system_write, system_write_in_progress
from nautobot_dns_models.utils import (
    ancestor_keys,
    compute_zone_parents,
    dns_name_key,
    is_subdomain,
    owner_fqdn,
    relative_owner_name,
)

# Reverse-DNS roots per RFC 1035 §3.5 and RFC 3596 §2.5
RESERVED_ROOTS = {"in-addr.arpa", "ip6.arpa", "arpa"}

# All DNS integer fields use the full unsigned 32-bit range (0..4294967295).
# RFC 8767 §4 defines TTL as a 32-bit unsigned integer (updating RFC 2181).
# RFC 1035 §3.3.13 defines SOA fields as 32-bit values, explicitly unsigned for SERIAL and MINIMUM;
# RFC 1982 §7 specifies SERIAL's uint32 range and arithmetic.
UINT32_MAX = 2**32 - 1

# Zone apex per RFC 1035 §5.1.
APEX_RECORD_NAME = "@"

# RFC 9432 §4 requires an NS RRset in a catalog zone so that it is a syntactically valid zone, and
# recommends a single RR naming "invalid.". Stored without the trailing dot the RFC writes: a name
# server is an absolute domain name here, and the dot is presentation syntax rather than data.
CATALOG_APEX_NS_SERVER = "invalid"

# RFC 1035 §3.3 defines a <character-string> as a length octet followed by up to 255 octets.
TXT_CHARACTER_STRING_MAX_OCTETS = 255
# RFC 1035 §3.3.14, §4.1.3: TXT RDATA, including each length octet, has a limit of 16-bit RDLENGTH.
TXT_RDATA_MAX_OCTETS = 2**16 - 1

# RFC 1035 §2.3.3 and RFC 4343 §2: domain name comparisons are case-insensitive.
DNS_ZONE_NAME_UNIQUE_ERROR_CODE = "dns_zone_name_not_unique"
MEMBER_LABEL_UNIQUE_ERROR_CODE = "member_label_not_unique"
DNS_DELEGATION_NAME_UNIQUE_ERROR_CODE = "dns_delegation_name_not_unique"
DNS_FORWARDING_RULE_NAME_UNIQUE_ERROR_CODE = "dns_forwarding_rule_name_not_unique"


def dns_wire_label_length(label):
    """Return the wire-format (IDNA/Punycode) length of a DNS label."""
    if label.isascii():
        return len(label)

    return len("xn--" + label.encode("punycode").decode("ascii"))


def _decode_txt_escapes(value, field="text"):
    r"""Decode a quoted <character-string> into wire octets: `\DDD` is one octet, `\X` is X (RFC 1035 §5.1)."""
    decoded = bytearray()
    index = 0
    while index < len(value):
        character = value[index]
        if character != "\\":
            decoded.extend(character.encode("utf-8"))
            index += 1
            continue

        escape = value[index + 1 : index + 4]
        if len(escape) == 3 and escape.isdigit():
            octet = int(escape)
            if octet > 255:
                raise ValidationError({field: rf"Invalid escape '\{escape}': decimal escapes must be 0-255."})
            decoded.append(octet)
            index += 4
            continue

        if index + 1 >= len(value):
            raise ValidationError({field: "Invalid trailing backslash in quoted character-string."})
        decoded.extend(value[index + 1].encode("utf-8"))
        index += 2

    return bytes(decoded)


def _parse_quoted_txt_character_strings(value, field="text"):
    """Parse whitespace-separated, double-quoted <character-string> values per RFC 1035 §5.1."""
    character_string_list = []
    index = 0
    length = len(value)
    while index < length:
        if value[index].isspace():
            index += 1
            continue
        if value[index] != '"':
            raise ValidationError(
                {field: "Expected a double-quoted character-string; mixing quoted and unquoted text is not supported."}
            )

        index += 1
        start = index
        while index < length:
            if value[index] == "\\":
                index += 2
                continue
            if value[index] == '"':
                break
            index += 1

        if index >= length:
            raise ValidationError({field: "Unterminated quoted character-string."})

        character_string_list.append(_decode_txt_escapes(value[start:index], field=field))
        index += 1

    if not character_string_list:
        raise ValidationError({field: "No character-strings found."})

    return character_string_list


def _chunk_utf8_octets(value, max_octets):
    """Split a string into UTF-8 encoded chunks of at most `max_octets` bytes, never splitting a character."""
    chunk_list = []
    current = []
    current_octets = 0
    for character in value:
        character_octets = len(character.encode("utf-8"))
        if current_octets + character_octets > max_octets:
            chunk_list.append("".join(current))
            current = []
            current_octets = 0
        current.append(character)
        current_octets += character_octets

    if current:
        chunk_list.append("".join(current))

    return [chunk.encode("utf-8") for chunk in chunk_list]


def split_txt_character_strings(value, field="text"):
    """Return `value` as TXT <character-string> values, each as wire-format `bytes` (RFC 1035 §3.3.14).

    A value starting with a double quote is parsed as presentation format (RFC 1035 §5.1);
    any other value is split into 255-octet chunks.
    """
    if value is None:
        return []

    if value.lstrip().startswith('"'):
        return _parse_quoted_txt_character_strings(value.strip(), field=field)

    if value == "":
        return [b""]

    return _chunk_utf8_octets(value, TXT_CHARACTER_STRING_MAX_OCTETS)


def txt_wire_rdata_length(character_string_list):
    """Return the wire-format TXT RDATA length: each <character-string> plus its length octet."""
    return sum(1 + len(character_string) for character_string in character_string_list)


def _find_unescaped_dot(value):
    """Return the position of the first unescaped dot, or None."""
    character_is_escaped = False
    for index, character in enumerate(value):
        if character_is_escaped:
            character_is_escaped = False
            continue

        if character == "\\":
            character_is_escaped = True
        elif character == ".":
            return index

    return None


def normalize_soa_rname(value):
    """Normalize a basic DNS-style SOA RNAME mailbox to email form."""
    if not value or "@" in value:
        return value

    value_without_root = value.removesuffix(".")
    separator = _find_unescaped_dot(value_without_root)
    if separator is None:
        return value_without_root

    local_part = value_without_root[:separator].replace(r"\.", ".")
    domain = value_without_root[separator + 1 :]
    if not local_part or not domain or "\\" in local_part or "\\" in domain or "" in domain.split("."):
        return value

    return f"{local_part}@{domain}"


def catalog_member_label():
    """Return a new opaque DNS label for a catalog zone member.

    RFC 9432 §4.1 lets a producer pick any unique label and treats it as the member's identity
    for consumer state. A fresh UUID encoded as unpadded lowercase base32 yields 26 DNS-safe
    characters (a-z, 2-7), well inside the 63-octet label limit.
    """
    return base64.b32encode(uuid.uuid4().bytes).decode("ascii").rstrip("=").lower()


def prior_checks_ptr_record_creation(record):
    """Check if there is a matching reverse zone for this A/AAAA record's PTR record before creating it.

    Called from clean() so the failure surfaces before any DB write.
    """
    ptrdname = ipaddress_address(record.ip_address.host, "reverse_pointer")
    if DNSZone.find_reverse_zone_for_ptrdname(ptrdname, dns_view=record.zone.dns_view) is None:
        raise ValidationError(
            {
                "ip_address": (
                    f"Cannot auto-create PTR record: no matching reverse zone found "
                    f"in view '{record.zone.dns_view}' for {record.ip_address}."
                )
            }
        )


def reverse_pointer_to_ip(fqdn):
    """Return the IP address encoded in a full reverse pointer name, otherwise None.

    Only fully specified names are parsed: 4 octets under `in-addr.arpa` (RFC 1035 §3.5)
    or 32 nibbles under `ip6.arpa` (RFC 3596 §2.5).
    """
    labels = fqdn.lower().removesuffix(".").split(".")
    try:
        if labels[-2:] == ["in-addr", "arpa"] and len(labels) == 6:
            return ipaddress.IPv4Address(".".join(reversed(labels[:4])))
        if labels[-2:] == ["ip6", "arpa"] and len(labels) == 34:
            nibbles = labels[:32]
            if not all(len(nibble) == 1 for nibble in nibbles):
                return None
            hex_value = "".join(reversed(nibbles))
            return ipaddress.IPv6Address(int(hex_value, 16))
    except ValueError:
        return None
    return None


def ptr_record_fqdn(record):
    """Return the fully qualified owner name of a PTR record (name + zone)."""
    return f"{record.name}.{record.zone.name}"


def create_auto_ptr_record(record):
    """Create a PTR record for the given A/AAAA record's IP address.

    Raises ValidationError if no matching reverse zone is found in the same DNS view.
    Skips creation silently if a PTR with the same owner name already exists in that reverse zone.
    """
    ptr_name = ipaddress_address(record.ip_address.host, "reverse_pointer")
    reverse_zone = DNSZone.find_reverse_zone_for_ptrdname(ptr_name, dns_view=record.zone.dns_view)
    if reverse_zone is None:
        raise ValidationError(
            {
                "ip_address": (
                    f"Cannot auto-create PTR record: no matching reverse zone found "
                    f"in view '{record.zone.dns_view}' for {record.ip_address}."
                )
            }
        )
    # RFC 1035 §3.5: PTR owner name is the reverse pointer, which is relative to the reverse zone.
    # As an example name is 20 and the whole fqdn `20.1.168.192.in-addr.arpa`
    relative_name = ptr_name.removesuffix(f".{reverse_zone.name}")
    # RFC 1035 §3.3.12: PTR RDATA (PTRDNAME) is the FQDN of the forward name.
    # Creating a PTR record for A record www in example.com, this should be `www.example.com`
    forward_fqdn = f"{record.name}.{record.zone.name}"
    existing = PTRRecord.objects.filter(name=relative_name, zone=reverse_zone).first()
    if existing is not None:
        # Link a pre-existing, unlinked PTR to this IP rather than creating a duplicate.
        if existing.ip_address_id is None:
            existing.ip_address = record.ip_address
            existing.validated_save()
        return

    PTRRecord(
        name=relative_name, ptrdname=forward_fqdn, zone=reverse_zone, ip_address=record.ip_address
    ).validated_save()


def delete_member_ptr_records(member_ptr_records):
    """Delete each record in `member_ptr_records`, keeping its primary key on the deleted instance.

    The bulk edit job defers change logging and serializes each deleted instance only when the batch
    ends. Django clears a deleted instance's primary key, and a tagged model without one cannot be
    serialized, so the whole batch would fail.
    """
    # TODO: once the minimum Nautobot version is 3.2.10 or later, which includes the core fix
    # (https://github.com/nautobot/nautobot/issues/9788), remove this function and have its
    # callers delete the queryset directly.
    for record in member_ptr_records:
        pk = record.pk
        record.delete()
        record.pk = pk


class DNSModel(PrimaryModel):
    """Abstract Model for Nautobot DNS Models."""

    #
    # name is effectively a NOOP here; it's overridden in both subclasses but
    # is here so that linters don't complain about it being used in clean().
    name = models.CharField(max_length=200)
    ttl = models.PositiveBigIntegerField(
        validators=[MaxValueValidator(UINT32_MAX)], default=3600, help_text="Time To Live."
    )
    enabled = models.BooleanField(
        default=True,
        help_text="Whether this object is eligible for publication by external integrations.",
    )

    class Meta:
        """Meta class."""

        abstract = True

    def __str__(self):
        """Stringify instance."""
        return self.name  # pylint: disable=no-member

    @staticmethod
    def _validate_dns_label(label, field="name"):
        """
        Validate a DNS label for wire-format length using punycode encoding.

        Only checks for non-empty and length.
        """
        if not label:
            raise ValidationError({field: "Empty labels are not allowed"})
        length = dns_wire_label_length(label)
        if length > 63:
            raise ValidationError(
                {field: f"Label '{label}' exceeds the maximum length of 63 bytes (octets) in wire format."}
            )
        return length

    def clean(self):
        """
        Validate DNS label length and format per RFC 1035 §3.1 using punycode for wire-format length.

        Ensures each label in the name is ≤ 63 bytes (octets) in wire format and not empty.
        """
        super().clean()

        validation_level = getattr(constance_config, "nautobot_dns_models__DNS_VALIDATION_LEVEL")
        if validation_level == "wire-format":
            # Allow apex (empty) names; otherwise validate each non-empty label.
            if self.name != "":
                label_list = self.name.split(".")
                for label in label_list:
                    self._validate_dns_label(label, field="name")


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "graphql",
    "relationships",
    "webhooks",
)
class DNSView(PrimaryModel):
    """Model for DNS Views."""

    name = models.CharField(max_length=200, help_text="Name of the View.", unique=True)
    description = models.TextField(help_text="Description of the View.", blank=True)
    prefixes = models.ManyToManyField(
        to="ipam.Prefix",
        related_name="dns_views",
        through="DNSViewPrefixAssignment",
        through_fields=("dns_view", "prefix"),
        blank=True,
        help_text="IP Prefixes that define the View.",
    )

    class Meta:
        """Meta attributes for DNSView."""

        verbose_name = "DNS View"
        verbose_name_plural = "DNS Views"

    def __str__(self):
        """Stringify instance."""
        return self.name


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "graphql",
    "relationships",
    "webhooks",
)
class DNSRegistrar(PrimaryModel):
    """Model for DNS Registrars."""

    name = models.CharField(max_length=200, help_text="Name of the Registrar.", unique=True)
    portal_url = models.URLField(
        max_length=500, blank=True, help_text="Registrar portal URL.", verbose_name="Portal URL"
    )
    account_number = models.CharField(max_length=100, blank=True, help_text="Registrar account number.")

    class Meta:
        """Meta attributes for DNSRegistrar."""

        verbose_name = "DNS Registrar"
        verbose_name_plural = "DNS Registrars"

    def __str__(self):
        """Stringify instance."""
        return self.name


def get_default_view():
    """Return the default DNSView instance, creating it if necessary."""
    default_view, _ = DNSView.objects.get_or_create(
        name="Default", defaults={"description": "Default DNS view. Created by Nautobot DNS Models app."}
    )
    return default_view


def get_default_view_pk():
    """Return the default DNSView ID, creating it if necessary."""
    return get_default_view().pk


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "graphql",
    "relationships",
    "webhooks",
)
class DNSZone(DNSModel):
    """Model for DNS SOA Records. An SOA Record defines a DNS Zone."""

    name = models.CharField(max_length=200, help_text="FQDN of the Zone, w/ TLD. e.g example.com")
    type = models.CharField(
        max_length=50,
        choices=DNSZoneTypeChoices,
        default=DNSZoneTypeChoices.TYPE_PRIMARY,
        help_text="Type of the zone. Cannot be changed after creation.",
    )
    dns_view = ForeignKeyWithAutoRelatedName(
        DNSView,
        on_delete=models.PROTECT,
        help_text="The DNS View this Zone belongs to.",
        verbose_name="View",
        default=get_default_view_pk,
    )
    parent = models.ForeignKey(
        to="self",
        on_delete=models.SET_NULL,
        related_name="children",
        blank=True,
        null=True,
        editable=False,
        help_text=("Closest enclosing zone (ancestor) in the same DNS View. Set automatically (RFC 9499)."),
        verbose_name="Parent Zone",
    )
    catalog_zone = models.ForeignKey(
        to="self",
        on_delete=models.PROTECT,
        related_name="members",
        blank=True,
        null=True,
        limit_choices_to={"type": DNSZoneTypeChoices.TYPE_CATALOG},
        help_text="The catalog zone this zone is a member of.",
        verbose_name="Catalog Zone",
    )
    member_label = models.CharField(
        max_length=63,
        blank=True,
        default="",
        help_text="DNS label identifying this zone within its catalog zone.",
        verbose_name="Member Label",
    )
    ttl = models.PositiveBigIntegerField(
        validators=[MaxValueValidator(UINT32_MAX)],
        default=3600,
        help_text="Time To Live.",
        verbose_name="TTL",
    )
    filename = models.CharField(max_length=200, help_text="Filename of the Zone File.")
    description = models.TextField(help_text="Description of the Zone.", blank=True)
    soa_mname = models.CharField(
        max_length=200,
        help_text="FQDN of the Authoritative Name Server for Zone.",
        null=False,
        verbose_name="SOA MNAME",
    )
    soa_rname = models.CharField(
        max_length=254,
        help_text="Mailbox of the person responsible for the zone or a single-label placeholder.",
        verbose_name="SOA RNAME",
    )
    soa_refresh = models.PositiveBigIntegerField(
        validators=[MaxValueValidator(UINT32_MAX)],
        default=86400,
        help_text="Number of seconds after which secondary name servers should query the master for the SOA record, to detect zone changes.",
        verbose_name="SOA Refresh",
    )
    soa_retry = models.PositiveBigIntegerField(
        validators=[MaxValueValidator(UINT32_MAX)],
        default=7200,
        help_text="Number of seconds after which secondary name servers should retry to request the serial number from the master if the master does not respond.",
        verbose_name="SOA Retry",
    )
    soa_expire = models.PositiveBigIntegerField(
        validators=[MaxValueValidator(UINT32_MAX)],
        default=3600000,
        help_text="Number of seconds after which secondary name servers should stop answering request for this zone if the master does not respond. This value must be bigger than the sum of Refresh and Retry.",
        verbose_name="SOA Expire",
    )
    soa_serial = models.PositiveBigIntegerField(
        validators=[MaxValueValidator(UINT32_MAX)],
        default=0,
        help_text="Serial number of the zone. This value must be incremented each time the zone is changed, and secondary DNS servers must be able to retrieve this value to check if the zone has been updated.",
        verbose_name="SOA Serial",
    )
    soa_minimum = models.PositiveBigIntegerField(
        validators=[MaxValueValidator(UINT32_MAX)],
        default=3600,
        help_text="Minimum TTL for records in this zone.",
        verbose_name="SOA Minimum",
    )

    tenant = models.ForeignKey(
        to="tenancy.Tenant",
        on_delete=models.PROTECT,
        related_name="dns_zones",
        blank=True,
        null=True,
    )
    auto_create_ptr = models.BooleanField(
        default=False,
        help_text="Automatically create PTR records when A/AAAA records are created in this zone.",
        verbose_name="Auto-create PTR Records",
    )

    objects = BaseManager.from_queryset(DNSZoneQuerySet)()

    # The case-insensitive UniqueConstraint has no `fields`, so Nautobot cannot derive the natural key from it.
    natural_key_field_names = ["name", "dns_view"]

    class Meta:
        """Meta attributes for DNSZone."""

        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                "dns_view",
                name="nautobot_dns_models_dnszone_name_ci_unique",
                violation_error_code=DNS_ZONE_NAME_UNIQUE_ERROR_CODE,
                violation_error_message="A DNS zone with this name (ignoring letter case) already exists in this view.",
            ),
            models.CheckConstraint(
                condition=~Q(type=DNSZoneTypeChoices.TYPE_CATALOG) | Q(auto_create_ptr=False),
                name="nautobot_dns_models_dnszone_catalog_zone_no_auto_create_ptr",
                violation_error_message="Catalog zones cannot enable automatic PTR creation.",
                violation_error_code="catalog_zone_auto_create_ptr",
            ),
            # RFC 9432 says nothing about nested catalog zones, and most consumers do not support them.
            models.CheckConstraint(
                condition=Q(catalog_zone__isnull=True) | ~Q(type=DNSZoneTypeChoices.TYPE_CATALOG),
                name="nautobot_dns_models_dnszone_catalog_zone_not_nested",
                violation_error_message="A catalog zone cannot be a member of another catalog zone.",
            ),
            models.CheckConstraint(
                condition=(Q(catalog_zone__isnull=True) & Q(member_label=""))
                | (Q(catalog_zone__isnull=False) & ~Q(member_label="")),
                name="nautobot_dns_models_dnszone_member_label_only_in_a_catalog",
                violation_error_message="A zone has a member label exactly when it is in a catalog zone.",
            ),
            # RFC 4343 §3 compares labels without regard to case, so labels differing only in case would
            # publish two PTR records at one owner name, where RFC 9432 §4.1 allows only one. Zones outside
            # a catalog all have a blank label, but a NULL `catalog_zone` keeps them apart.
            models.UniqueConstraint(
                "catalog_zone",
                Lower("member_label"),
                name="nautobot_dns_models_dnszone_member_label_ci_unique",
                violation_error_code=MEMBER_LABEL_UNIQUE_ERROR_CODE,
                violation_error_message="This label is already used by another member of the catalog zone.",
            ),
        ]
        verbose_name = "DNS Zone"
        verbose_name_plural = "DNS Zones"

    def __str__(self):
        """Stringify instance."""
        return f"{self.name} ({self.dns_view})"

    def validate_constraints(self, exclude=None):
        """Report a name or member label already in use as an error on `name` or `member_label`."""
        try:
            super().validate_constraints(exclude=exclude)
        except ValidationError as error:
            fields_by_code = {
                DNS_ZONE_NAME_UNIQUE_ERROR_CODE: "name",
                MEMBER_LABEL_UNIQUE_ERROR_CODE: "member_label",
            }
            errors = error.update_error_dict({})
            for non_field_error in errors.pop(NON_FIELD_ERRORS, []):
                field = fields_by_code.get(non_field_error.code, NON_FIELD_ERRORS)
                errors.setdefault(field, []).append(non_field_error)
            raise ValidationError(errors) from error

    def clean(self):
        """Normalize the SOA RNAME, keep type immutable, bar catalog PTR, and validate catalog membership."""
        super().clean()

        invalid_rname_message = (
            "SOA RNAME must be a valid email address, a basic DNS-style mailbox with a fully qualified domain, "
            "or a single-label placeholder."
        )
        normalized_soa_rname = normalize_soa_rname(self.soa_rname)
        if "@" in normalized_soa_rname:
            try:
                validate_email(normalized_soa_rname)
            except ValidationError as exc:
                raise ValidationError({"soa_rname": invalid_rname_message}) from exc
        else:
            if not normalized_soa_rname or "." in normalized_soa_rname or "\\" in normalized_soa_rname:
                raise ValidationError({"soa_rname": invalid_rname_message})
            self._validate_dns_label(normalized_soa_rname, field="soa_rname")

        self.soa_rname = normalized_soa_rname

        stored_zone = self._stored_zone()
        if stored_zone is not None:
            self._validate_type_unchanged(stored_zone.type)

        if self.is_catalog_zone and self.auto_create_ptr:
            raise ValidationError({"auto_create_ptr": "Catalog zones cannot enable automatic PTR creation."})

        # Before the constraints are validated, which hold the label to the catalog.
        self._enforce_membership_rules(stored_zone)

    def delete(self, *args, **kwargs):
        """Withdraw the member PTR record and clear system-managed records, then delete the zone."""
        with transaction.atomic():
            # Nothing protects the records in the purge, but if the zone delete fails (e.g. due to
            # PROTECT from a member zone), the records are restored.
            DNSZone.objects.filter(pk=self.pk).prepare_for_delete()
            return super().delete(*args, **kwargs)

    def save(self, *args, **kwargs):
        """Normalize the RNAME, write the records the zone's type and catalog membership require, and set parents.

        Adding a zone to a catalog, removing it, moving it to another catalog, and renaming a member
        publish the member PTR under a new label and withdraw the old one, which a consumer sees as a
        removal and an addition (RFC 9432 §5.4). If those records cannot be written, the zone is not
        saved either.

        The name, view and catalog left out of `update_fields` take their stored values, so that the member
        label and PTR record follow what is stored.

        A new, renamed or moved zone can change the parent of other zones, so the whole view is recomputed. If the
        zone moved to another view, its former view is recomputed too. A save that keeps the name and DNS View
        changes no parent, so it skips the recompute and keeps the stored parent.
        """
        self.soa_rname = normalize_soa_rname(self.soa_rname)
        update_fields = kwargs.get("update_fields")

        with transaction.atomic():
            stored_zone = self._stored_zone(lock=True)
            if stored_zone is not None:
                self._validate_type_unchanged(stored_zone.type)
                if update_fields is not None:
                    self._keep_unwritten_fields(stored_zone, update_fields)

            self._enforce_membership_rules(stored_zone, lock=True)
            if update_fields is not None and stored_zone is not None and self.member_label != stored_zone.member_label:
                kwargs["update_fields"] = {*update_fields, "member_label"}

            placement_changed = stored_zone is None or (stored_zone.name, stored_zone.dns_view_id) != (
                self.name,
                self.dns_view_id,
            )
            if not placement_changed:
                self.refresh_from_db(fields=["parent"])

            super().save(*args, **kwargs)
            self._reconcile_required_catalog_records()
            self._sync_member_ptr_record(stored_zone)

            if placement_changed:
                rebuild_zone_hierarchy(dns_view=self.dns_view_id)
                if stored_zone is not None and stored_zone.dns_view_id != self.dns_view_id:
                    rebuild_zone_hierarchy(dns_view=stored_zone.dns_view_id)

        if placement_changed:
            self.refresh_from_db(fields=["parent"])

    @property
    def ptr_record_name(self):
        """Return the owner name this zone is published at in its catalog zone, or None outside a catalog."""
        # Relative to the catalog apex (RFC 9432 §4.1).
        return f"{self.member_label}.zones" if self.catalog_zone_id else None

    @property
    def is_catalog_zone(self):
        """Return whether this zone is an RFC 9432 catalog zone."""
        return self.type == DNSZoneTypeChoices.TYPE_CATALOG

    @classmethod
    def get_enclosing_zone(cls, name, dns_view_id, exclude_pk=None):
        """Return the most specific zone in the DNS View whose name is above `name`, otherwise None.

        Names compare case-insensitively, as zone name uniqueness does. `exclude_pk` leaves out one zone, such as a
        zone being renamed whose old name is still in the database.
        """
        keys = list(ancestor_keys(dns_name_key(name)))
        if not keys:
            return None
        zones = (
            cls.objects.annotate(name_lower=Lower("name"))
            .filter(name_lower__in=keys, dns_view_id=dns_view_id)
            .exclude(pk=exclude_pk)
        )
        return max(zones, key=lambda zone: len(zone.name), default=None)

    @classmethod
    def find_reverse_zone_for_ptrdname(cls, ptrdname, dns_view=None):
        """Return the most-specific reverse DNSZone whose name matches a tail of `ptrdname`, otherwise None."""
        labels = ptrdname.split(".")
        for i in range(1, len(labels)):
            zone_name = ".".join(labels[i:])
            # We shouldn't match those cause are reserved to IANA
            if zone_name in RESERVED_ROOTS:
                break

            zones = cls.objects.filter(name=zone_name).exclude(type=DNSZoneTypeChoices.TYPE_CATALOG)
            if dns_view is not None:
                zones = zones.filter(dns_view=dns_view)
            zone = zones.first()
            if zone:
                return zone
        return None

    def withdraw_member_ptr_record(self):
        """Withdraw the PTR record naming this member zone in its catalog zone."""
        with system_write():
            delete_member_ptr_records(PTRRecord.objects.filter(name=self.ptr_record_name, zone_id=self.catalog_zone_id))

    def _stored_zone(self, *, lock=False):
        """Return this zone as stored, or None for a new zone.

        Keyword Args:
            lock (bool): Hold the row until the transaction ends. Defaults to False.
        """
        if not self.present_in_database:
            return None

        zones = DNSZone.objects.filter(pk=self.pk)
        if lock:
            # Locked so that concurrent saves touching this row wait for each other and re-read what the
            # first committed. It closes two races:
            # - A catalog zone and its members must share a view. A save moving a catalog zone to another
            #   view checks that it has no members, and a save adding a member locks the catalog's row to
            #   read its view. Without this lock, the member's save could pass its check before the
            #   catalog's save looks for members, and the new member would be left in the old view.
            # - Two saves of the same member could both read its stored catalog and label, and each
            #   publish its own PTR record, leaving the first one's behind: in another catalog, or under
            #   a name or label the zone no longer has.
            zones = zones.select_for_update()

        return zones.first()

    def _validate_type_unchanged(self, stored_type):
        """Refuse a type that differs from the one already stored."""
        if stored_type != self.type:
            raise ValidationError({"type": "Zone type cannot be changed after creation."})

    def _keep_unwritten_fields(self, stored_zone, update_fields):
        """Reset the name, view and catalog to their stored values when `update_fields` leaves them out.

        Django doesn't write a field left out of `update_fields`, but the rest of `save()` reads these three
        from the instance to assign the member label, check the membership and publish the member PTR record.
        Without the reset, a save like this:

            # zone.name is "zone.example"

            zone.name = "renamed.example"
            zone.save(update_fields=["description"])

        ...would keep the stored name but give the zone a new label and a PTR record for "renamed.example".
        Likewise, a catalog change left out of `update_fields` would move the zone's PTR record to the new
        catalog while the zone stays a member of the old one.
        """
        for attribute_name, names in (
            ("name", {"name"}),
            ("dns_view_id", {"dns_view", "dns_view_id"}),
            ("catalog_zone_id", {"catalog_zone", "catalog_zone_id"}),
        ):
            if names.isdisjoint(update_fields):
                setattr(self, attribute_name, getattr(stored_zone, attribute_name))

    def _enforce_membership_rules(self, stored_zone, *, lock=False):
        """Assign the member label, then refuse a label or catalog membership this zone cannot have.

        `save()` runs this as well as `clean()`, since code using the ORM can save without cleaning, and
        the member PTR record `save()` publishes must match what is stored.

        Args:
            stored_zone (DNSZone): This zone as stored, or None for a new zone.

        Keyword Args:
            lock (bool): Lock the catalog zone's row while reading it. Defaults to False.
        """
        self._assign_member_label(stored_zone)
        self._validate_member_label()
        self._validate_membership(stored_zone, lock=lock)

    def _assign_member_label(self, stored_zone):
        """Set the member label this save requires, refusing a supplied label it cannot keep."""
        stored_label = stored_zone.member_label if stored_zone else ""
        if not self.catalog_zone_id:
            if self.member_label not in ("", stored_label):
                raise ValidationError({"member_label": "Only a zone in a catalog zone can have a member label."})
            self.member_label = ""
            return

        catalog_changed = stored_zone is None or stored_zone.catalog_zone_id != self.catalog_zone_id
        name_changed = stored_zone is not None and stored_zone.name != self.name
        # Consumers identify the member by its label (RFC 9432 §4.1), so joining, moving or renaming
        # gives it a new one unless one is supplied. A supplied label is kept, so that `save()` keeps
        # the label an earlier `clean()` generated, and so that an imported catalog keeps its labels.
        # A new label on an unchanged membership resets the member's consumer state (§5.6).
        if catalog_changed or name_changed:
            if not self.member_label or self.member_label == stored_label:
                self.member_label = catalog_member_label()
        elif not self.member_label:
            self.member_label = catalog_member_label()

    def _validate_member_label(self):
        """Require the label to be exactly one DNS label, since it names a single node in the catalog."""
        if "." in self.member_label:
            raise ValidationError({"member_label": "The member label must be a single DNS label, without dots."})

        if dns_wire_label_length(self.member_label) > 63:
            raise ValidationError(
                {"member_label": "The member label exceeds the maximum length of 63 bytes (octets) in wire format."}
            )

    def _validate_membership(self, stored_zone, *, lock=False):
        """Refuse a catalog membership RFC 9432 or this app cannot represent.

        Args:
            stored_zone (DNSZone): This zone as stored, or None for a new zone.

        Keyword Args:
            lock (bool): Lock the catalog zone's row while reading its type and view. Defaults to False.
        """
        stored_catalog_zone_id = stored_zone.catalog_zone_id if stored_zone else None
        moving = stored_zone is not None and stored_zone.dns_view_id != self.dns_view_id

        # Catalog Zone checks
        if self.is_catalog_zone:
            if self.catalog_zone_id:
                raise ValidationError({"catalog_zone": "A catalog zone cannot be a member of another catalog zone."})
            # Queried, not read from `members`, which answers from any prefetch.
            if moving and DNSZone.objects.filter(catalog_zone_id=self.pk).exists():
                raise ValidationError({"dns_view": "A catalog zone with members cannot be moved to another view."})
            return

        # Member Zone checks
        if self.catalog_zone_id and (self.catalog_zone_id != stored_catalog_zone_id or moving):
            catalogs = DNSZone.objects.filter(pk=self.catalog_zone_id)
            if lock:
                catalogs = catalogs.select_for_update()
            catalog = catalogs.values("type", "dns_view_id").first()

            if catalog is None:
                raise ValidationError({"catalog_zone": "The catalog zone no longer exists."})
            if catalog["type"] != DNSZoneTypeChoices.TYPE_CATALOG:
                raise ValidationError({"catalog_zone": "Zones can only be members of a catalog zone."})
            if catalog["dns_view_id"] != self.dns_view_id:
                raise ValidationError({"catalog_zone": "The catalog zone must be in the same view as this zone."})

    def _reconcile_required_catalog_records(self):
        """Create this catalog zone's apex NS and `version` TXT records, if missing, as RFC 9432 requires.

        Idempotent, so saving the zone again adds no second copy of either record.
        """
        if not self.is_catalog_zone:
            return

        with system_write():
            self._reconcile_apex_ns_record()
            self._reconcile_version_record()

    def _reconcile_apex_ns_record(self):
        """Create the single `invalid.` apex NS RR RFC 9432 §4 recommends, if the apex has no NS records."""
        if not NSRecord.objects.filter(name=APEX_RECORD_NAME, zone=self).exists():
            NSRecord(name=APEX_RECORD_NAME, server=CATALOG_APEX_NS_SERVER, zone=self).validated_save()

    def _reconcile_version_record(self):
        """Create the schema version TXT RFC 9432 §4.2.1 requires, if the zone has none."""
        if not TXTRecord.objects.filter(name="version", zone=self).exists():
            # "2" is the only version the RFC defines.
            TXTRecord(name="version", text="2", zone=self).validated_save()

    def _sync_member_ptr_record(self, stored_zone):
        """Withdraw the PTR this zone was published under if its catalog or label changed, then publish the current one."""
        if stored_zone is not None and stored_zone.catalog_zone_id:
            if (stored_zone.catalog_zone_id, stored_zone.member_label) != (self.catalog_zone_id, self.member_label):
                stored_zone.withdraw_member_ptr_record()

        if self.catalog_zone_id:
            self._publish_member_ptr_record()

    def _publish_member_ptr_record(self):
        """Publish the PTR record naming this member zone in its catalog zone, if not already published."""
        owner_name = self.ptr_record_name

        with system_write():
            if not PTRRecord.objects.filter(name=owner_name, zone_id=self.catalog_zone_id).exists():
                PTRRecord(name=owner_name, ptrdname=self.name, zone_id=self.catalog_zone_id).validated_save()


def rebuild_zone_hierarchy(dns_view=None):
    """Recompute the parent of every zone, or of every zone in `dns_view`, and return how many changed.

    `DNSZone.save()` and zone deletion call this for the affected view. Run it directly to repair parents after
    writes that bypass them, such as `QuerySet.update()` or `bulk_create()`.
    """
    zones = DNSZone.objects.only("pk", "name", "dns_view_id", "parent_id")
    if dns_view is not None:
        zones = zones.filter(dns_view=dns_view)
    zone_list = list(zones)
    parents = compute_zone_parents((zone.pk, zone.name, zone.dns_view_id) for zone in zone_list)

    changed = [zone for zone in zone_list if zone.parent_id != parents[zone.pk]]
    for zone in changed:
        zone.parent_id = parents[zone.pk]
    DNSZone.objects.bulk_update(changed, ["parent"], batch_size=1000)
    return len(changed)


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "graphql",
    "relationships",
    "statuses",
    "webhooks",
)
class DNSRegistration(PrimaryModel):
    """Model representing the registration of a DNS zone with a registrar."""

    dns_registrar = ForeignKeyWithAutoRelatedName(
        DNSRegistrar,
        on_delete=models.PROTECT,
        help_text="Registrar used for this zone registration.",
        verbose_name="Registrar",
    )
    dns_zone = ForeignKeyWithAutoRelatedName(
        DNSZone,
        on_delete=models.PROTECT,
        help_text="Zone that is registered.",
        verbose_name="Zone",
    )
    status = StatusField(
        null=False,
        on_delete=models.PROTECT,
        help_text="Status of the DNS registration.",
        to="extras.status",
    )
    expiration_date = models.DateField(null=True, blank=True, help_text="Domain expiration date.")
    auto_renewal = models.BooleanField(default=False, help_text="Whether auto renewal is enabled.")
    registry_locked = models.BooleanField(default=False, help_text="Whether registry lock is enabled.")
    transfer_locked = models.BooleanField(default=False, help_text="Whether transfer lock is enabled.")
    privacy_enabled = models.BooleanField(default=False, help_text="Whether privacy protection is enabled.")
    website_forwarding_enabled = models.BooleanField(default=False, help_text="Whether website forwarding is enabled.")
    renewal_term_months = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(1200)],
        help_text="Renewal term in months.",
    )
    dnssec_enabled = models.BooleanField(
        default=False, help_text="Whether DNSSEC is enabled.", verbose_name="DNSSEC Enabled"
    )

    class Meta:
        """Meta attributes for DNSRegistration."""

        unique_together = [["dns_registrar", "dns_zone"]]
        verbose_name = "DNS Registration"
        verbose_name_plural = "DNS Registrations"

    def __str__(self):
        """Stringify instance."""
        return f"{self.dns_zone} @ {self.dns_registrar}"

    def clean(self):
        """Ensure registration is not against a catalog zone."""
        super().clean()

        if self.dns_zone_id and self.dns_zone.is_catalog_zone:
            raise ValidationError({"dns_zone": "Catalog zones cannot be registered."})


@extras_features("graphql")
class DNSViewPrefixAssignment(BaseModel):
    """Through model for DNSView and Prefix many-to-many relationship."""

    dns_view = ForeignKeyWithAutoRelatedName(
        DNSView,
        on_delete=models.CASCADE,
    )
    prefix = ForeignKeyWithAutoRelatedName(to="ipam.Prefix", on_delete=models.CASCADE)

    class Meta:
        """Meta attributes for DNSViewPrefixAssignment."""

        unique_together = [["dns_view", "prefix"]]
        verbose_name = "DNS View Prefix Assignment"
        verbose_name_plural = "DNS View Prefix Assignments"

    def __str__(self):
        """Stringify instance."""
        return f"{self.dns_view}: {self.prefix}"


class DNSRecord(DNSModel):
    """Primary Dns Record model for plugin."""

    name = models.CharField(max_length=200, help_text="FQDN of the Record, w/o TLD.")
    zone = ForeignKeyWithAutoRelatedName(DNSZone, on_delete=models.PROTECT)
    _ttl = models.PositiveBigIntegerField(
        validators=[MaxValueValidator(UINT32_MAX)],
        help_text="Time To Live (if no value is given, the Zone TTL will be used).",
        blank=True,
        null=True,
        verbose_name="TTL",
    )
    description = models.TextField(help_text="Description of the Record.", blank=True)
    comment = models.CharField(max_length=200, help_text="Comment for the Record.", blank=True)

    objects = BaseManager.from_queryset(DNSRecordQuerySet)()

    def clean(self):
        """
        Extend base validation to check total DNS name wire format length per RFC 1035 §3.1 using punycode for wire-format length.

        In addition to label checks, ensures the full DNS name (record + zone) does not exceed 255 bytes (octets) in wire format.
        """
        # Normalize trailing-dot only when the record name is zone-qualified (e.g., "host.example.com.")
        if (
            isinstance(self.name, str)
            and self.name.endswith(".")
            and getattr(self, "zone", None)
            and getattr(self.zone, "name", None)
            and self.name.endswith(f"{self.zone.name}.")
        ):
            self.name = self.name[:-1]

        super().clean()

        if not hasattr(self, "zone"):
            raise ValidationError({"zone": "Zone is required"})

        self._validate_total_wire_length_if_enabled()
        self._enforce_cname_exclusivity_if_enabled()
        self._refuse_catalog_zone_write()

    def delete(self, *args, **kwargs):
        """Refuse to delete a system-managed record."""
        if not system_write_in_progress() and self.zone.is_catalog_zone:
            raise ProtectedError(SYSTEM_MANAGED_DELETE_ERROR, [self])
        return super().delete(*args, **kwargs)

    def save(self, *args, **kwargs):
        """Refuse to write a system-managed record, for callers that bypass `clean()`."""
        self._refuse_catalog_zone_write()
        super().save(*args, **kwargs)

    def _validate_total_wire_length_if_enabled(self) -> None:
        """Validate full DNS name (record + zone) total wire-format length if wire-format validation is enabled."""
        validation_level = getattr(constance_config, "nautobot_dns_models__DNS_VALIDATION_LEVEL")
        if validation_level != "wire-format":
            return

        # An apex record contributes no labels of its own; the name is the zone's.
        record_label_list = [] if self.name in ("", APEX_RECORD_NAME) else self.name.split(".")
        zone_label_list = self.zone.name.split(".")

        wire_length = 0
        for label in record_label_list:
            wire_length += 1 + dns_wire_label_length(label)
        for label in zone_label_list:
            wire_length += 1 + dns_wire_label_length(label)
        wire_length += 1  # Final zero-length root label

        if wire_length > 255:
            raise ValidationError({"name": "Total length of DNS name cannot exceed 255 bytes (octets) in wire format."})

    def _enforce_cname_exclusivity_if_enabled(self) -> None:
        """Enforce mutual exclusivity between CNAME and other record types for exact (name, zone) matches."""
        enforce = getattr(constance_config, "nautobot_dns_models__CNAME_RESTRICTION_ENABLED", True)
        if not enforce or getattr(self, "name", None) is None or getattr(self, "zone_id", None) is None:
            return

        if isinstance(self, CNAMERecord):
            conflicting_models = (NSRecord, ARecord, AAAARecord, MXRecord, TXTRecord, PTRRecord, SRVRecord)
            for model in conflicting_models:
                if model.objects.filter(name=self.name, zone_id=self.zone_id).exists():
                    raise ValidationError(
                        {"name": "CNAME cannot co-exist with other records of the same name in this zone."}
                    )
            # Delegation names are unique ignoring letter case, so they are compared the same way here.
            if DNSDelegation.objects.filter(name__iexact=self.name, zone_id=self.zone_id).exists():
                raise ValidationError(
                    {"name": "CNAME cannot co-exist with a delegation of the same name in this zone."}
                )
        else:
            if CNAMERecord.objects.filter(name=self.name, zone_id=self.zone_id).exists():
                raise ValidationError({"name": "Record cannot co-exist with a CNAME of the same name in this zone."})

    def _refuse_catalog_zone_write(self) -> None:
        """Refuse a user write of a record in a catalog zone, or of one moving into or out of a catalog zone."""
        if system_write_in_progress() or self.zone_id is None:
            return

        if self.zone.is_catalog_zone:  # pylint: disable=no-member
            raise ValidationError({"zone": SYSTEM_MANAGED_WRITE_ERROR})
        if self.present_in_database:
            type(self).objects.filter(pk=self.pk).refuse_catalog_zone_writes()

    class Meta:
        """Meta attributes for DnsRecord."""

        abstract = True

    @property
    def ttl(self):
        """Return the TTL value for the record."""
        if self._ttl is None:
            return self.zone.ttl  # pylint: disable=no-member
        return self._ttl

    @ttl.setter
    def ttl(self, value):
        """Set the TTL value for the record."""
        self._ttl = value


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "relationships",
    "webhooks",
)
class NSRecord(DNSRecord):
    """NS Record model."""

    server = models.CharField(max_length=200, help_text="FQDN of an authoritative Name Server.")

    class Meta:
        """Meta attributes for NSRecord."""

        unique_together = [["name", "server", "zone"]]
        verbose_name = "NS Record"
        verbose_name_plural = "NS Records"


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "relationships",
    "webhooks",
)
class ARecord(DNSRecord):
    """A Record model."""

    ip_address = models.ForeignKey(
        to="ipam.IPAddress",
        on_delete=models.CASCADE,
        limit_choices_to={"ip_version": IPAddressVersionChoices.VERSION_4},
        help_text="IP address for the record.",
        verbose_name="IP Address",
    )

    class Meta:
        """Meta attributes for ARecord."""

        unique_together = [["name", "ip_address", "zone"]]
        verbose_name = "A Record"
        verbose_name_plural = "A Records"

    def clean(self):
        """Validate that the referenced IP address is IPv4.

        Guard against dereferencing the relation when it's unset to avoid
        RelatedObjectDoesNotExist during form/model validation.
        """
        super().clean()
        if self.ip_address_id is None:
            return
        if self.ip_address.ip_version != IPAddressVersionChoices.VERSION_4:
            raise ValidationError({"ip_address": "ARecord must reference an IPv4 address."})
        if self._state.adding and self.zone.auto_create_ptr:  # pylint: disable=no-member
            prior_checks_ptr_record_creation(self)

    def save(self, *args, **kwargs):
        """Validate, save, and auto-create a PTR if the forward zone has auto_create_ptr enabled."""
        is_new = self._state.adding
        self.clean()
        super().save(*args, **kwargs)
        if is_new and self.zone.auto_create_ptr:  # pylint: disable=no-member
            create_auto_ptr_record(self)


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "relationships",
    "webhooks",
)
class AAAARecord(DNSRecord):
    """AAAA Record model."""

    ip_address = models.ForeignKey(
        to="ipam.IPAddress",
        on_delete=models.CASCADE,
        limit_choices_to={"ip_version": IPAddressVersionChoices.VERSION_6},
        help_text="IP address for the record.",
        verbose_name="IP Address",
    )

    class Meta:
        """Meta attributes for AAAARecord."""

        unique_together = [["name", "ip_address", "zone"]]
        verbose_name = "AAAA Record"
        verbose_name_plural = "AAAA Records"

    def clean(self):
        """Validate that the referenced IP address is IPv6.

        Guard against dereferencing the relation when it's unset to avoid
        RelatedObjectDoesNotExist during form/model validation.
        """
        super().clean()
        if self.ip_address_id is None:
            return
        if self.ip_address.ip_version != IPAddressVersionChoices.VERSION_6:
            raise ValidationError({"ip_address": "AAAARecord must reference an IPv6 address."})
        if self._state.adding and self.zone.auto_create_ptr:  # pylint: disable=no-member
            prior_checks_ptr_record_creation(self)

    def save(self, *args, **kwargs):
        """Validate, save, and auto-create a PTR if the forward zone has auto_create_ptr enabled."""
        is_new = self._state.adding
        self.clean()
        super().save(*args, **kwargs)
        if is_new and self.zone.auto_create_ptr:  # pylint: disable=no-member
            create_auto_ptr_record(self)


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "relationships",
    "webhooks",
)
class CNAMERecord(DNSRecord):
    """CNAME Record model."""

    alias = models.CharField(max_length=200, help_text="FQDN of the Alias.")

    class Meta:
        """Meta attributes for CNAMERecord."""

        unique_together = [["name", "alias", "zone"]]
        verbose_name = "CNAME Record"
        verbose_name_plural = "CNAME Records"


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "relationships",
    "webhooks",
)
class MXRecord(DNSRecord):
    """MX Record model."""

    preference = models.IntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(65535)],
        default=10,
        help_text="Preference for the MX Record.",
    )
    mail_server = models.CharField(max_length=200, help_text="FQDN of the Mail server.")

    class Meta:
        """Meta attributes for MXRecord."""

        unique_together = [["name", "mail_server", "zone"]]
        verbose_name = "MX Record"
        verbose_name_plural = "MX Records"


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "relationships",
    "webhooks",
)
class TXTRecord(DNSRecord):
    """TXT Record model."""

    text = models.TextField(help_text="Text for the TXT Record.")
    # SHA-256 hash of `text` for the unique constraint: MySQL cannot index a TEXT column without a prefix (error 1170).
    # The leading underscore keeps it out of the REST API, as with `_ttl`.
    _text_hash = models.CharField(
        max_length=64, editable=False, help_text="SHA-256 digest of `text`, used to enforce uniqueness."
    )

    # Declared explicitly, or Nautobot would derive the natural key from `unique_together` and use `_text_hash`.
    natural_key_field_names = ["name", "text", "zone"]

    class Meta:
        """Meta attributes for TXTRecord."""

        unique_together = [["name", "zone", "_text_hash"]]
        verbose_name = "TXT Record"
        verbose_name_plural = "TXT Records"

    @staticmethod
    def hash_text(value):
        """Return the SHA-256 digest used to enforce `text` uniqueness."""
        return hashlib.sha256((value or "").encode("utf-8")).hexdigest()

    @property
    def character_strings(self):
        """Return `text` as the list of <character-string> values it represents on the wire, each as `bytes`."""
        return split_txt_character_strings(self.text)

    def clean(self):
        """Refresh the uniqueness digest and validate `text` per RFC 1035 §3.3.14 if wire-format validation is enabled.

        The digest is set here, not only in `save()`, because `full_clean()` runs `clean()` before `validate_unique()`.
        """
        super().clean()

        self._text_hash = self.hash_text(self.text)

        validation_level = getattr(constance_config, "nautobot_dns_models__DNS_VALIDATION_LEVEL")
        if validation_level != "wire-format":
            return

        # Raises a ValidationError on `text` for malformed presentation format, e.g. an unterminated quote.
        character_string_list = split_txt_character_strings(self.text)
        for position, character_string in enumerate(character_string_list, start=1):
            octets = len(character_string)
            if octets > TXT_CHARACTER_STRING_MAX_OCTETS:
                raise ValidationError(
                    {
                        "text": (
                            f"Character-string {position} is {octets} bytes (octets) but the maximum is {TXT_CHARACTER_STRING_MAX_OCTETS}. "
                            'Split the value into multiple double-quoted character-strings, e.g. "part one" "part two".'
                        )
                    }
                )

        wire_length = txt_wire_rdata_length(character_string_list)
        if wire_length > TXT_RDATA_MAX_OCTETS:
            raise ValidationError(
                {
                    "text": (
                        f"Total TXT record data is {wire_length} bytes (octets) in wire format; the maximum is {TXT_RDATA_MAX_OCTETS}."
                    )
                }
            )

    def unique_error_message(self, model_class, unique_check):
        """Report a uniqueness violation in terms of `text` rather than the internal `_text_hash`."""
        if set(unique_check) == {"name", "zone", "_text_hash"}:
            return ValidationError(
                message="TXT Record with this Name, Zone and Text already exists.",
                code="unique_together",
            )
        return super().unique_error_message(model_class, unique_check)

    def save(self, *args, **kwargs):
        """Refresh the uniqueness digest before saving, for callers that bypass `clean()`."""
        self._text_hash = self.hash_text(self.text)
        # A caller updating only `text` would otherwise leave the digest behind in the database.
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "text" in update_fields:
            kwargs["update_fields"] = list(update_fields) + ["_text_hash"]
        super().save(*args, **kwargs)


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "relationships",
    "webhooks",
)
class PTRRecord(DNSRecord):
    """PTR Record model."""

    ptrdname = models.CharField(
        max_length=200, help_text="A domain name that points to some location in the domain name space."
    )
    ip_address = models.ForeignKey(
        to="ipam.IPAddress",
        on_delete=models.SET_NULL,
        related_name="ptr_records",
        blank=True,
        null=True,
        help_text="IP address this PTR record resolves.",
        verbose_name="IP Address",
    )

    class Meta:
        """Meta attributes for PTRRecord."""

        unique_together = [["name", "ptrdname", "zone"]]
        verbose_name = "PTR Record"
        verbose_name_plural = "PTR Records"

    def __str__(self):
        """String representation of PTRRecord."""
        return self.ptrdname

    def clean(self):
        """Validate that the linked IP address matches the record's reverse pointer name, if enforcement is enabled."""
        super().clean()
        self._enforce_ip_address_match_if_enabled()

    def _enforce_ip_address_match_if_enabled(self) -> None:
        """Ensure name + zone equals the reverse pointer of the linked IP address."""
        enforce = getattr(constance_config, "nautobot_dns_models__PTR_IP_ADDRESS_MATCH_ENFORCED", True)
        if not enforce or self.ip_address_id is None:
            return

        expected = ipaddress_address(self.ip_address.host, "reverse_pointer")
        actual = ptr_record_fqdn(self)
        if actual.lower().removesuffix(".") != expected:
            raise ValidationError(
                {
                    "ip_address": (
                        f"PTR record name '{actual}' does not match the reverse pointer '{expected}' "
                        f"of IP address {self.ip_address}."
                    )
                }
            )


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "relationships",
    "webhooks",
)
class SRVRecord(DNSRecord):
    """SRV Record model."""

    priority = models.IntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(65535)],
        default=0,
        help_text="Priority of the SRV record.",
    )
    weight = models.IntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(65535)],
        default=0,
        help_text="Weight of the SRV record.",
    )
    port = models.IntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(65535)],
        help_text="Port number of the service.",
    )
    target = models.CharField(
        max_length=200,
        help_text="FQDN of the target host providing the service.",
    )

    class Meta:
        """Meta attributes for SRVRecord."""

        unique_together = [["name", "target", "port", "zone"]]
        verbose_name = "SRV Record"
        verbose_name_plural = "SRV Records"


def get_address_records(zone, fqdn, user=None):
    """Return the A and AAAA records in `zone` whose owner name is `fqdn`, or an empty list if it is outside the zone.

    With `user`, only records that user may view are returned.
    """
    fqdn_key = dns_name_key(fqdn)
    zone_key = dns_name_key(zone.name)
    if fqdn_key != zone_key and not is_subdomain(fqdn_key, zone_key):
        return []
    owner = relative_owner_name(fqdn_key, zone_key)
    owner_filter = Q(name__in=["@", ""]) if owner == "@" else Q(name__iexact=owner)
    records = []
    for model in (ARecord, AAAARecord):
        queryset = model.objects.filter(owner_filter, zone=zone).select_related("ip_address")
        records.extend(queryset.restrict(user, "view") if user is not None else queryset)
    return records


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "graphql",
    "relationships",
    "webhooks",
)
class DNSDelegation(PrimaryModel):
    """A zone cut: the owner name in a parent zone where authority passes to other name servers (RFC 1034 §4.2.1).

    The delegation holds no name server data. Its NS records and glue are the NS, A and AAAA records in the parent
    zone, so NS records outside a delegation keep their meaning.
    """

    zone = ForeignKeyWithAutoRelatedName(
        DNSZone,
        on_delete=models.PROTECT,
        help_text="Parent zone that contains the zone cut.",
    )
    name = models.CharField(
        max_length=200,
        help_text="Owner name of the zone cut, relative to the zone. e.g. apps",
    )
    description = models.TextField(help_text="Description of the delegation.", blank=True)

    # The case-insensitive UniqueConstraint has no `fields`, so Nautobot cannot derive the natural key from it.
    natural_key_field_names = ["zone", "name"]

    class Meta:
        """Meta attributes for DNSDelegation."""

        ordering = ["zone__name", "name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                "zone",
                name="nautobot_dns_models_dnsdelegation_name_ci_unique",
                violation_error_code=DNS_DELEGATION_NAME_UNIQUE_ERROR_CODE,
                violation_error_message="A DNS delegation with this name (ignoring letter case) already exists in this zone.",
            ),
        ]
        verbose_name = "DNS Delegation"
        verbose_name_plural = "DNS Delegations"

    def __str__(self):
        """Stringify instance."""
        return self.fqdn

    def validate_constraints(self, exclude=None):
        """Report a name that collides with another delegation in the same zone as an error on `name`."""
        try:
            super().validate_constraints(exclude=exclude)
        except ValidationError as error:
            errors = error.update_error_dict({})
            for non_field_error in errors.pop(NON_FIELD_ERRORS, []):
                field = "name" if non_field_error.code == DNS_DELEGATION_NAME_UNIQUE_ERROR_CODE else NON_FIELD_ERRORS
                errors.setdefault(field, []).append(non_field_error)
            raise ValidationError(errors) from error

    def _normalize_name(self):
        """Store an absolute name entered as `apps.example.com.` relative to the zone, as `apps`."""
        zone = getattr(self, "zone", None)
        if zone is not None and self.name.lower().endswith(f".{zone.name.lower().rstrip('.')}."):
            self.name = self.name[: -(len(zone.name.rstrip(".")) + 2)]

    def clean(self):
        """Validate the zone and owner name: not a catalog zone, below the apex, well formed, and not a CNAME's name."""
        super().clean()

        self._normalize_name()
        zone = getattr(self, "zone", None)

        if zone is not None and zone.is_catalog_zone:  # pylint: disable=no-member
            raise ValidationError({"zone": "Catalog zones cannot contain delegations."})

        if self.name in ("", "@"):
            raise ValidationError({"name": "A delegation must be below the zone apex, e.g. `apps`."})

        if getattr(constance_config, "nautobot_dns_models__DNS_VALIDATION_LEVEL") == "wire-format":
            for label in self.name.split("."):
                DNSModel._validate_dns_label(label, field="name")  # pylint: disable=protected-access

        if (
            zone is not None
            and getattr(constance_config, "nautobot_dns_models__CNAME_RESTRICTION_ENABLED", True)
            and CNAMERecord.objects.filter(name__iexact=self.name, zone=zone).exists()
        ):
            raise ValidationError({"name": "A delegation cannot co-exist with a CNAME of the same name in this zone."})

    def save(self, *args, **kwargs):
        """Normalize the owner name, also for writes that validate a copy of the object, such as the REST API."""
        self._normalize_name()
        super().save(*args, **kwargs)

    @property
    def fqdn(self):
        """The fully qualified name of the delegated domain, e.g. `apps.example.com`."""
        return owner_fqdn(self.name, self.zone.name)

    @property
    def ns_records(self):
        """Return a lazy queryset of the NS records in the parent zone at this delegation's owner name."""
        return NSRecord.objects.filter(zone_id=self.zone_id, name__iexact=self.name)

    def get_child_zone(self, user=None):
        """Return the zone in the same DNS View whose name is the delegated domain, otherwise None.

        With `user`, a child zone that user may not view is treated as absent.
        """
        fqdn = self.fqdn
        zones = DNSZone.objects.filter(
            Q(name__iexact=fqdn) | Q(name__iexact=f"{fqdn}."), dns_view_id=self.zone.dns_view_id
        )
        if user is not None:
            zones = zones.restrict(user, "view")
        return zones.first()

    def classify_name_server(self, server):
        """Return where `server` sits relative to this zone cut, as a `NameServerRelationshipChoices` value."""
        server_key = dns_name_key(server)
        cut_key = dns_name_key(self.fqdn)
        zone_key = dns_name_key(self.zone.name)
        if server_key == cut_key or is_subdomain(server_key, cut_key):
            return NameServerRelationshipChoices.IN_DOMAIN
        if server_key == zone_key or is_subdomain(server_key, zone_key):
            return NameServerRelationshipChoices.SIBLING_DOMAIN
        return NameServerRelationshipChoices.UNRELATED

    def _glue_owner_filter(self):
        """Return a filter matching the parent-zone owner names of this delegation's in-domain and sibling domain servers."""
        zone_key = dns_name_key(self.zone.name)
        query = Q(pk=None)
        for server in self.ns_records.values_list("server", flat=True):
            if self.classify_name_server(server) == NameServerRelationshipChoices.UNRELATED:
                continue
            owner = relative_owner_name(dns_name_key(server), zone_key)
            query |= Q(name__in=["@", ""]) if owner == "@" else Q(name__iexact=owner)
        return query

    @property
    def glue_a_records(self):
        """Return the parent zone's A records at this delegation's name server names.

        Building the queryset reads the delegation's NS records once.
        """
        return ARecord.objects.filter(self._glue_owner_filter(), zone_id=self.zone_id)

    @property
    def glue_aaaa_records(self):
        """Return the parent zone's AAAA records at this delegation's name server names.

        Building the queryset reads the delegation's NS records once.
        """
        return AAAARecord.objects.filter(self._glue_owner_filter(), zone_id=self.zone_id)

    def get_name_server_addresses(self, server, user=None):
        """Return the address records known for `server`, limited to those `user` may view if given.

        In-domain and sibling domain name servers resolve through the parent zone's own records. An unrelated name
        server resolves through whichever zone in the same DNS View contains it, if any.
        """
        if self.classify_name_server(server) != NameServerRelationshipChoices.UNRELATED:
            # The glue: the A and AAAA records in the parent zone at the name server's name.
            return get_address_records(self.zone, server, user=user)
        server_key = dns_name_key(server)
        zone = DNSZone.objects.filter(
            Q(name__iexact=server_key) | Q(name__iexact=f"{server_key}."), dns_view_id=self.zone.dns_view_id
        ).first() or DNSZone.get_enclosing_zone(server_key, self.zone.dns_view_id)
        return get_address_records(zone, server, user=user) if zone else []


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "relationships",
    "webhooks",
)
class DNSForwarder(PrimaryModel):
    """A name server that resolves queries forwarded to it (RFC 9499 §6).

    The address is either an IPAM IP Address or a literal address, for resolvers that are not tracked in IPAM.
    """

    name = models.CharField(max_length=200, unique=True, help_text="Name of the forwarder.")
    ip_address = models.ForeignKey(
        to="ipam.IPAddress",
        on_delete=models.PROTECT,
        related_name="dns_forwarders",
        blank=True,
        null=True,
        help_text="IPAM IP Address of the forwarder. Leave empty to enter a literal address instead.",
        verbose_name="IP Address",
    )
    address = models.GenericIPAddressField(
        blank=True,
        null=True,
        help_text="Literal IP address of the forwarder, for addresses not tracked in IPAM.",
    )
    port = models.PositiveIntegerField(
        default=53,
        validators=[MinValueValidator(1), MaxValueValidator(65535)],
        help_text="Port the forwarder listens on.",
    )
    description = models.TextField(help_text="Description of the forwarder.", blank=True)

    natural_key_field_names = ["name"]

    class Meta:
        """Meta attributes for DNSForwarder."""

        ordering = ["name"]
        verbose_name = "DNS Forwarder"
        verbose_name_plural = "DNS Forwarders"

    def __str__(self):
        """Stringify instance."""
        return self.name

    def clean(self):
        """Require exactly one address source.

        Forwarders are unique only by name: the same address and port may appear more than once, for example the
        same private IP in two IPAM namespaces.
        """
        super().clean()

        if bool(self.ip_address_id) == bool(self.address):
            raise ValidationError({"address": "Set exactly one of IP Address (from IPAM) or Address (literal)."})

    def save(self, *args, **kwargs):
        """Store an empty literal address as NULL; forms and the REST API submit `""` for an empty field."""
        self.address = self.address or None
        super().save(*args, **kwargs)

    @property
    def effective_address(self):
        """The forwarder's IP address as a string, from IPAM or from the literal address."""
        if self.ip_address_id is not None:
            return str(self.ip_address.host)
        return self.address


@extras_features(
    "custom_fields",
    "custom_links",
    "custom_validators",
    "export_templates",
    "graphql",
    "relationships",
    "webhooks",
)
class DNSForwardingRule(PrimaryModel):
    """Queries for a domain, in a DNS View, are resolved by sending them to the rule's forwarders."""

    name = models.CharField(
        max_length=200,
        help_text="Domain whose queries are forwarded, e.g. corp.example.com. Use `.` to forward all queries.",
    )
    dns_view = ForeignKeyWithAutoRelatedName(
        DNSView,
        on_delete=models.PROTECT,
        help_text="The DNS View this forwarding rule belongs to.",
        verbose_name="View",
        default=get_default_view_pk,
    )
    forwarders = models.ManyToManyField(
        to=DNSForwarder,
        related_name="forwarding_rules",
        through="DNSForwardingRuleForwarderAssignment",
        through_fields=("forwarding_rule", "forwarder"),
        blank=True,
        help_text="Forwarders that resolve the queries.",
    )
    description = models.TextField(help_text="Description of the forwarding rule.", blank=True)

    # The case-insensitive UniqueConstraint has no `fields`, so Nautobot cannot derive the natural key from it.
    natural_key_field_names = ["name", "dns_view"]

    class Meta:
        """Meta attributes for DNSForwardingRule."""

        ordering = ["dns_view__name", "name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                "dns_view",
                name="nautobot_dns_models_dnsforwardingrule_name_ci_unique",
                violation_error_code=DNS_FORWARDING_RULE_NAME_UNIQUE_ERROR_CODE,
                violation_error_message="A DNS forwarding rule with this name (ignoring letter case) already exists in this view.",
            ),
        ]
        verbose_name = "DNS Forwarding Rule"
        verbose_name_plural = "DNS Forwarding Rules"

    def __str__(self):
        """Stringify instance."""
        return f"{self.name} ({self.dns_view})"

    def validate_constraints(self, exclude=None):
        """Report a name that collides with another forwarding rule in the same view as an error on `name`."""
        try:
            super().validate_constraints(exclude=exclude)
        except ValidationError as error:
            errors = error.update_error_dict({})
            for non_field_error in errors.pop(NON_FIELD_ERRORS, []):
                field = (
                    "name" if non_field_error.code == DNS_FORWARDING_RULE_NAME_UNIQUE_ERROR_CODE else NON_FIELD_ERRORS
                )
                errors.setdefault(field, []).append(non_field_error)
            raise ValidationError(errors) from error

    def clean(self):
        """Validate the domain's labels per RFC 1035 §3.1; the root domain `.` is allowed."""
        super().clean()
        if self.name == ".":
            return
        if getattr(constance_config, "nautobot_dns_models__DNS_VALIDATION_LEVEL") == "wire-format":
            for label in self.name.split("."):
                DNSModel._validate_dns_label(label, field="name")  # pylint: disable=protected-access


@extras_features("graphql")
class DNSForwardingRuleForwarderAssignment(ChangeLoggedModel, BaseModel):
    """Through model for the DNSForwardingRule and DNSForwarder many-to-many relationship.

    Change-logged, so assignments made through its REST API endpoint appear in the change log.
    """

    forwarding_rule = ForeignKeyWithAutoRelatedName(DNSForwardingRule, on_delete=models.CASCADE)
    forwarder = ForeignKeyWithAutoRelatedName(DNSForwarder, on_delete=models.CASCADE)

    class Meta:
        """Meta attributes for DNSForwardingRuleForwarderAssignment."""

        unique_together = [["forwarding_rule", "forwarder"]]
        verbose_name = "DNS Forwarding Rule Forwarder Assignment"
        verbose_name_plural = "DNS Forwarding Rule Forwarder Assignments"

    def __str__(self):
        """Stringify instance."""
        return f"{self.forwarding_rule}: {self.forwarder}"
