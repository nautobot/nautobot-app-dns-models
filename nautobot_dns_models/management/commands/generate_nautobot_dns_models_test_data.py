"""Generate test data for the Nautobot DNS Models app.

Builds a small, coherent DNS estate for one organization, Example Corp, that uses every model in the app:

- Split-horizon DNS: `example.com` exists in an Internal view (scoped to the internal prefixes) and an External view,
  with different answers in each.
- External: `example.com` delegates `apps.example.com` to the platform team, with an in-domain name server and its
  glue, and a sibling-domain name server. `example.net` is a brand alias and `example.org` a lapsed legacy domain.
  All three are registered, across two registrars.
- Reverse zones for every prefix, with PTR records entered by hand, and auto-created by `apps.example.com`.
- One RFC 9432 catalog zone per view, listing the zones that view's secondary servers serve.
- Forwarding rules in the Internal view: internet names go to public resolvers, a partner domain to the partner's.

Names and addresses come from the ranges reserved for documentation (RFC 2606, RFC 3849, RFC 5737), except the
internal 10.10.0.0/16 network and the public resolvers. Safe to run repeatedly: existing objects are reused, not
duplicated or changed.
"""

import ipaddress
from datetime import date

from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS, transaction
from django.db.models import Q
from nautobot.extras.models import Status
from nautobot.ipam.choices import PrefixTypeChoices
from nautobot.ipam.models import IPAddress, Namespace, Prefix
from nautobot.tenancy.models import Tenant

from nautobot_dns_models.choices import DNSZoneTypeChoices
from nautobot_dns_models.models import (
    AAAARecord,
    ARecord,
    CNAMERecord,
    DNSDelegation,
    DNSForwarder,
    DNSForwardingRule,
    DNSRegistrar,
    DNSRegistration,
    DNSView,
    DNSZone,
    MXRecord,
    NSRecord,
    PTRRecord,
    SRVRecord,
    TXTRecord,
)

RECORD_MODELS = (NSRecord, ARecord, AAAARecord, CNAMERecord, MXRecord, TXTRecord, SRVRecord, PTRRecord)

TENANT = "Example Corp"
INTERNAL = "Internal"
EXTERNAL = "External"
# RFC 9432 catalog zones are not meant to be resolved, so the RFC's own examples name them under `.invalid`.
CATALOG = "catalog.invalid"
HOSTMASTER = "hostmaster@example.com"


def _record(model, name, defaults=None, address=None, **fields):
    """Describe a record: the fields it is looked up by, the fields set only on creation, and any IPAM address."""
    return {"model": model, "fields": {"name": name, **fields}, "defaults": defaults or {}, "address": address}


def a_record(name, address, **defaults):
    """Describe an A record; `address` is created in IPAM if needed."""
    return _record(ARecord, name, defaults, address=address)


def aaaa_record(name, address, **defaults):
    """Describe an AAAA record; `address` is created in IPAM if needed."""
    return _record(AAAARecord, name, defaults, address=address)


def ns_record(name, server):
    """Describe an NS record."""
    return _record(NSRecord, name, server=server)


def cname_record(name, alias):
    """Describe a CNAME record."""
    return _record(CNAMERecord, name, alias=alias)


def mx_record(name, preference, mail_server):
    """Describe an MX record."""
    return _record(MXRecord, name, {"preference": preference}, mail_server=mail_server)


def txt_record(name, text):
    """Describe a TXT record."""
    return _record(TXTRecord, name, text=text)


def srv_record(name, target, port, priority=10, weight=100):  # pylint: disable=too-many-arguments
    """Describe an SRV record."""
    return _record(SRVRecord, name, {"priority": priority, "weight": weight}, target=target, port=port)


def ptr_record(address, ptrdname):
    """Describe a PTR record for `address`; its owner name is worked out relative to the reverse zone."""
    return _record(PTRRecord, None, address=address, ptrdname=ptrdname)


PREFIXES = {
    "192.0.2.0/24": "Example Corp public services (RFC 5737 documentation range).",
    "2001:db8:100::/48": "Example Corp public services (RFC 3849 documentation range).",
    "10.10.0.0/16": "Example Corp internal network.",
    "2001:db8:abcd::/48": "Example Corp internal network (RFC 3849 documentation range).",
}

VIEWS = {
    INTERNAL: {
        "description": "Answers for clients on the internal networks. Resolves internet names through forwarders.",
        "prefixes": ["10.10.0.0/16", "2001:db8:abcd::/48"],
    },
    EXTERNAL: {
        "description": "Public answers, for clients outside the internal networks. Authoritative only.",
        "prefixes": [],
    },
}

EXTERNAL_NAME_SERVERS = [ns_record("@", "ns1.example.com"), ns_record("@", "ns2.example.com")]
INTERNAL_NAME_SERVERS = [ns_record("@", "ns1.example.com")]

# Zones are created in this order: catalog zones before their members, and reverse zones before the forward zones
# whose records need them. `catalog` makes the zone a member of its view's catalog zone.
ZONES = [
    # External view
    {
        "name": CATALOG,
        "view": EXTERNAL,
        "type": DNSZoneTypeChoices.TYPE_CATALOG,
        "description": "Zones served by the external secondary name servers.",
    },
    {
        "name": "2.0.192.in-addr.arpa",
        "view": EXTERNAL,
        "catalog": True,
        "description": "Reverse zone for 192.0.2.0/24.",
        "records": [
            *EXTERNAL_NAME_SERVERS,
            ptr_record("192.0.2.10", "example.com"),
            ptr_record("192.0.2.25", "mail1.example.com"),
            ptr_record("192.0.2.26", "mail2.example.com"),
            ptr_record("192.0.2.53", "ns1.example.com"),
            ptr_record("192.0.2.54", "ns2.example.com"),
        ],
    },
    {
        "name": "0.0.1.0.8.b.d.0.1.0.0.2.ip6.arpa",
        "view": EXTERNAL,
        "catalog": True,
        "description": "Reverse zone for 2001:db8:100::/48.",
        "records": [
            *EXTERNAL_NAME_SERVERS,
            ptr_record("2001:db8:100::10", "example.com"),
            ptr_record("2001:db8:100::53", "ns1.example.com"),
        ],
    },
    {
        "name": "example.com",
        "view": EXTERNAL,
        "catalog": True,
        "description": "Public zone for example.com.",
        "records": [
            *EXTERNAL_NAME_SERVERS,
            a_record("ns1", "192.0.2.53"),
            a_record("ns2", "192.0.2.54"),
            aaaa_record("ns1", "2001:db8:100::53"),
            a_record("@", "192.0.2.10", _ttl=300, comment="Short TTL, so the site can fail over quickly."),
            aaaa_record("@", "2001:db8:100::10"),
            cname_record("www", "example.com"),
            mx_record("@", 10, "mail1.example.com"),
            mx_record("@", 20, "mail2.example.com"),
            a_record("mail1", "192.0.2.25"),
            a_record("mail2", "192.0.2.26"),
            txt_record("@", "v=spf1 mx -all"),
            txt_record("_dmarc", "v=DMARC1; p=reject; rua=mailto:dmarc-reports@example.com"),
            srv_record("_sip._tcp", "sip.example.com", 5060, weight=60),
            a_record("sip", "192.0.2.40"),
            # The zone cut for apps.example.com: an in-domain name server with its glue, and a sibling-domain one.
            ns_record("apps", "ns1.apps.example.com"),
            ns_record("apps", "ns1.example.com"),
            a_record("ns1.apps", "192.0.2.60"),
        ],
        "delegations": [("apps", "Delegated to the application platform team.")],
    },
    {
        "name": "apps.example.com",
        "view": EXTERNAL,
        "catalog": True,
        "auto_create_ptr": True,
        "description": "Application platform zone, delegated from example.com. PTR records are created automatically.",
        "records": [
            ns_record("@", "ns1.apps.example.com"),
            ns_record("@", "ns1.example.com"),
            a_record("ns1", "192.0.2.60"),
            a_record("api", "192.0.2.70"),
            aaaa_record("api", "2001:db8:100::70"),
        ],
    },
    {
        "name": "example.net",
        "view": EXTERNAL,
        "catalog": True,
        "description": "Brand alias for example.com. Sends no mail.",
        "records": [
            *EXTERNAL_NAME_SERVERS,
            a_record("@", "192.0.2.10"),
            cname_record("www", "example.com"),
            txt_record("@", "v=spf1 -all"),
        ],
    },
    {
        "name": "example.org",
        "view": EXTERNAL,
        "enabled": False,
        "description": "Legacy domain, left to lapse. Disabled, and in no catalog, so no name server serves it.",
        "records": [*EXTERNAL_NAME_SERVERS, a_record("@", "192.0.2.10")],
    },
    # Internal view
    {
        "name": CATALOG,
        "view": INTERNAL,
        "type": DNSZoneTypeChoices.TYPE_CATALOG,
        "description": "Zones served by the internal secondary name servers.",
    },
    {
        "name": "10.10.in-addr.arpa",
        "view": INTERNAL,
        "catalog": True,
        "description": "Reverse zone for 10.10.0.0/16.",
        "records": [
            *INTERNAL_NAME_SERVERS,
            ptr_record("10.10.0.10", "dc1.example.com"),
            ptr_record("10.10.0.53", "ns1.example.com"),
            ptr_record("10.10.1.10", "www.example.com"),
            ptr_record("10.10.1.20", "intranet.example.com"),
        ],
    },
    {
        "name": "d.c.b.a.8.b.d.0.1.0.0.2.ip6.arpa",
        "view": INTERNAL,
        "catalog": True,
        "description": "Reverse zone for 2001:db8:abcd::/48.",
        "records": [*INTERNAL_NAME_SERVERS, ptr_record("2001:db8:abcd:1::10", "www.example.com")],
    },
    {
        "name": "example.com",
        "view": INTERNAL,
        "catalog": True,
        "description": "Internal zone for example.com, the split-horizon counterpart of the public zone.",
        "records": [
            *INTERNAL_NAME_SERVERS,
            a_record("ns1", "10.10.0.53"),
            a_record("www", "10.10.1.10"),
            aaaa_record("www", "2001:db8:abcd:1::10"),
            a_record("intranet", "10.10.1.20"),
            cname_record("wiki", "intranet.example.com"),
            a_record("dc1", "10.10.0.10"),
            srv_record("_ldap._tcp", "dc1.example.com", 389, priority=0),
            srv_record("_kerberos._udp", "dc1.example.com", 88, priority=0),
            a_record(
                "legacy-app",
                "10.10.1.99",
                enabled=False,
                comment="Decommissioned; kept until the address is reclaimed.",
            ),
        ],
    },
]

REGISTRARS = {
    "Example Registrar Inc.": {"portal_url": "https://portal.registrar.example", "account_number": "ACCT-000123"},
    "NetNames LLC": {"portal_url": "https://netnames.example", "account_number": "ACCT-000456"},
}

# (zone, registrar, fields). The AutoRenewDomains job renews example.com and example.net when they expire, and can
# mark example.org Expired, since it does not auto-renew and has already expired.
REGISTRATIONS = [
    (
        "example.com",
        "Example Registrar Inc.",
        {
            "expiration_date": date(2027, 8, 15),
            "auto_renewal": True,
            "renewal_term_months": 12,
            "registry_locked": True,
            "transfer_locked": True,
            "dnssec_enabled": True,
        },
    ),
    (
        "example.net",
        "NetNames LLC",
        {
            "expiration_date": date(2027, 3, 1),
            "auto_renewal": True,
            "renewal_term_months": 24,
            "transfer_locked": True,
            "privacy_enabled": True,
        },
    ),
    (
        "example.org",
        "Example Registrar Inc.",
        {"expiration_date": date(2025, 11, 30), "auto_renewal": False, "privacy_enabled": True},
    ),
]

# Public resolvers are not tracked in IPAM, so they use a literal address; the partner's resolver is.
FORWARDERS = {
    "Quad9": {"address": "9.9.9.9", "description": "Quad9 public resolver."},
    "Cloudflare": {"address": "1.1.1.1", "description": "Cloudflare public resolver."},
    "Partner resolver": {
        "ip_address": "10.10.255.53",
        "description": "Partner's resolver, reached over the site-to-site VPN at a NAT address.",
    },
}

# (domain, view, forwarders, description)
FORWARDING_RULES = [
    (".", INTERNAL, ["Quad9", "Cloudflare"], "Resolve internet names through public resolvers."),
    ("partner.example", INTERNAL, ["Partner resolver"], "Resolve the partner's domain through their resolver."),
]


class Command(BaseCommand):
    """Populate the database with an example DNS estate as a baseline for testing (automated or manual)."""

    help = __doc__

    def add_arguments(self, parser):
        """Add command line arguments."""
        parser.add_argument(
            "--database",
            default=DEFAULT_DB_ALIAS,
            help='The database to generate the test data in. Only the "default" database is supported.',
        )
        parser.add_argument(
            "--flush",
            action="store_true",
            help="Delete the example data, including every IP address in the example prefixes, before generating it.",
        )

    def _report(self, label, created):
        """Echo whether an object was created or already present, and tally it."""
        state = self.style.SUCCESS("created") if created else "exists "
        self.stdout.write(f"  [{state}] {label}")
        self._results.append(created)

    def _get_or_create(self, model, label, lookup, defaults=None):
        """Return the object matching `lookup`, creating and validating it with `defaults` if it does not exist."""
        obj = model.objects.filter(**lookup).first()
        created = obj is None
        if created:
            obj = model(**lookup, **(defaults or {}))
            obj.validated_save()
        self._report(label, created)
        return obj

    def _prefix(self, prefix_str):
        """Return the example Prefix `prefix_str`, creating it if needed."""
        network, length = prefix_str.split("/")
        prefix = Prefix.objects.filter(network=network, prefix_length=int(length), namespace=self._namespace).first()
        created = prefix is None
        if created:
            prefix = Prefix(
                prefix=prefix_str,
                namespace=self._namespace,
                status=self._status,
                type=PrefixTypeChoices.TYPE_NETWORK,
                tenant=self._tenant,
                description=PREFIXES[prefix_str],
            )
            prefix.validated_save()
        self._report(f"Prefix {prefix_str}", created)
        return prefix

    def _ip_address(self, host, dns_name):
        """Return the IP Address `host`, creating it with `dns_name` if needed."""
        ip_address = IPAddress.objects.filter(host=host, parent__namespace=self._namespace).first()
        created = ip_address is None
        if created:
            mask = 32 if ipaddress.ip_address(host).version == 4 else 128
            ip_address = IPAddress(
                address=f"{host}/{mask}",
                namespace=self._namespace,
                status=self._status,
                tenant=self._tenant,
                dns_name=dns_name,
            )
            ip_address.validated_save()
        self._report(f"IP Address {host}", created)
        return ip_address

    def _zone(self, spec):
        """Return the zone described by `spec`, creating it if needed."""
        view = self._views[spec["view"]]
        is_catalog = spec.get("type") == DNSZoneTypeChoices.TYPE_CATALOG
        defaults = {
            "type": spec.get("type", DNSZoneTypeChoices.TYPE_PRIMARY),
            "description": spec["description"],
            "filename": f"{spec['view'].lower()}/{spec['name']}.zone",
            "soa_serial": 2026120101,
            "enabled": spec.get("enabled", True),
            "auto_create_ptr": spec.get("auto_create_ptr", False),
        }
        if is_catalog:
            # RFC 9432 §4.1 gives the TTL of a catalog zone's records no meaning; its own example uses 0.
            defaults.update({"ttl": 0, "soa_mname": "invalid", "soa_rname": "invalid"})
        else:
            defaults.update({"tenant": self._tenant, "soa_mname": "ns1.example.com.", "soa_rname": HOSTMASTER})
        if spec.get("catalog"):
            defaults["catalog_zone"] = self._catalogs[spec["view"]]
        zone = self._get_or_create(
            DNSZone, f"DNS Zone {spec['name']} ({spec['view']})", {"name": spec["name"], "dns_view": view}, defaults
        )
        if is_catalog:
            self._catalogs[spec["view"]] = zone
        return zone

    def _dns_record(self, zone, spec):
        """Create the record described by `spec` in `zone`, if it does not exist."""
        model, fields = spec["model"], dict(spec["fields"])
        if model is PTRRecord:
            reverse_pointer = ipaddress.ip_address(spec["address"]).reverse_pointer
            fields["name"] = reverse_pointer.removesuffix(f".{zone.name}")
            label = f"PTR {spec['address']} -> {fields['ptrdname']}"
        elif spec["address"]:
            fqdn = zone.name if fields["name"] == "@" else f"{fields['name']}.{zone.name}"
            fields["ip_address"] = self._ip_address(spec["address"], fqdn)
            label = f"{model._meta.verbose_name} {fields['name']} -> {spec['address']}"
            if zone.auto_create_ptr:
                label += " (PTR created automatically)"
        else:
            value = ", ".join(f"{key}={value}" for key, value in fields.items() if key != "name")
            label = f"{model._meta.verbose_name} {fields['name']}: {value}"
        self._get_or_create(model, label, {**fields, "zone": zone}, spec["defaults"])

    def _generate_registrations(self):
        """Create the registrars, and the registrations of the External view's zones."""
        self.stdout.write("\nRegistrars and registrations:")
        # A Status can only be assigned to a model whose content type it lists, and "Active" does not list
        # DNSRegistration out of the box.
        registration_content_type = ContentType.objects.get_for_model(DNSRegistration)
        content_type_added = not self._status.content_types.filter(pk=registration_content_type.pk).exists()
        self._status.content_types.add(registration_content_type)
        self._report('Status "Active" allowed on DNS Registration', content_type_added)
        registrars = {
            name: self._get_or_create(DNSRegistrar, f"DNS Registrar {name}", {"name": name}, fields)
            for name, fields in REGISTRARS.items()
        }
        for zone_name, registrar_name, fields in REGISTRATIONS:
            self._get_or_create(
                DNSRegistration,
                f"DNS Registration {zone_name} @ {registrar_name}",
                {
                    "dns_zone": DNSZone.objects.get(name=zone_name, dns_view=self._views[EXTERNAL]),
                    "dns_registrar": registrars[registrar_name],
                },
                {"status": self._status, **fields},
            )

    def _generate_forwarding(self):
        """Create the forwarders, and the forwarding rules that use them."""
        self.stdout.write("\nForwarders and forwarding rules:")
        forwarders = {}
        for name, fields in FORWARDERS.items():
            fields = dict(fields)
            if "ip_address" in fields:
                fields["ip_address"] = self._ip_address(fields["ip_address"], "partner-dns.example.com")
            forwarders[name] = self._get_or_create(DNSForwarder, f"DNS Forwarder {name}", {"name": name}, fields)
        for domain, view_name, forwarder_names, description in FORWARDING_RULES:
            rule = self._get_or_create(
                DNSForwardingRule,
                f"DNS Forwarding Rule {domain} ({view_name}) -> {', '.join(forwarder_names)}",
                {"name": domain, "dns_view": self._views[view_name]},
                {"description": description},
            )
            rule.forwarders.add(*(forwarders[name] for name in forwarder_names))

    def _generate_static_data(self):
        """Generate static data required for test cases."""
        self._results = []  # pylint: disable=attribute-defined-outside-init
        self._status = Status.objects.get(name="Active")  # pylint: disable=attribute-defined-outside-init
        self._namespace = Namespace.objects.get(name="Global")  # pylint: disable=attribute-defined-outside-init
        self._catalogs = {}  # pylint: disable=attribute-defined-outside-init

        self.stdout.write("Tenancy and IPAM:")
        self._tenant = self._get_or_create(  # pylint: disable=attribute-defined-outside-init
            Tenant, f"Tenant {TENANT}", {"name": TENANT}
        )
        prefixes = {prefix_str: self._prefix(prefix_str) for prefix_str in PREFIXES}

        self.stdout.write("\nDNS views:")
        self._views = {}  # pylint: disable=attribute-defined-outside-init
        for name, spec in VIEWS.items():
            view = self._get_or_create(
                DNSView, f"DNS View {name}", {"name": name}, {"description": spec["description"]}
            )
            view.prefixes.add(*(prefixes[prefix_str] for prefix_str in spec["prefixes"]))
            self._views[name] = view

        for spec in ZONES:
            self.stdout.write(f"\nZone {spec['name']} ({spec['view']}):")
            zone = self._zone(spec)
            for record_spec in spec.get("records", []):
                self._dns_record(zone, record_spec)
            for name, description in spec.get("delegations", []):
                self._get_or_create(
                    DNSDelegation,
                    f"DNS Delegation {name}.{zone.name}",
                    {"zone": zone, "name": name},
                    {"description": description},
                )

        self._generate_registrations()
        self._generate_forwarding()

        created_count = sum(self._results)
        self.stdout.write(
            f"\n{created_count} object(s) created, {len(self._results) - created_count} already existed "
            f"({len(self._results)} total). Automatically created PTR records are not counted."
        )

    @staticmethod
    def _flush_static_data():
        """Delete the objects created by `_generate_static_data`, each before the objects it protects."""
        views = DNSView.objects.filter(name__in=VIEWS)
        zones = DNSZone.objects.filter(dns_view__in=views)

        DNSForwardingRule.objects.filter(dns_view__in=views).delete()
        DNSForwarder.objects.filter(name__in=FORWARDERS).delete()
        DNSDelegation.objects.filter(zone__in=zones).delete()
        DNSRegistration.objects.filter(dns_zone__in=zones).delete()
        DNSRegistrar.objects.filter(name__in=REGISTRARS).delete()
        # The records of catalog zones are system-managed, and are deleted with their zone.
        for model in RECORD_MODELS:
            model.objects.filter(zone__in=zones, zone__type=DNSZoneTypeChoices.TYPE_PRIMARY).delete()
        # A catalog zone that still has members cannot be deleted.
        zones.filter(catalog_zone__isnull=False).delete()
        zones.delete()
        views.delete()

        prefix_filter = Q(pk__in=[])
        for prefix_str in PREFIXES:
            network, length = prefix_str.split("/")
            prefix_filter |= Q(network=network, prefix_length=int(length), namespace__name="Global")
        prefixes = Prefix.objects.filter(prefix_filter)
        IPAddress.objects.filter(parent__in=prefixes).delete()
        prefixes.delete()
        Tenant.objects.filter(name=TENANT).delete()

    def handle(self, *args, **options):
        """Entry point to the management command."""
        database = options["database"]
        if database != DEFAULT_DB_ALIAS:
            # Model saves (zone hierarchy, catalog records, automatic PTR records) write through the default database.
            raise CommandError(f'Only the "{DEFAULT_DB_ALIAS}" database is supported; got "{database}".')

        with transaction.atomic():
            if options["flush"]:
                self.stdout.write("Flushing existing Nautobot DNS Models test data...")
                self._flush_static_data()
            self._generate_static_data()

        self.stdout.write(self.style.SUCCESS(f"Database {database} populated with app data successfully!"))
