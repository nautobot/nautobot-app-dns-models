"""Test DNSZone Filter."""
# pylint: disable=too-many-lines

from datetime import date
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from nautobot.apps.testing import FilterTestCases, TestCase
from nautobot.extras.models.statuses import Status
from nautobot.ipam.models import IPAddress, Namespace, Prefix
from nautobot.tenancy.models import Tenant, TenantGroup
from nautobot.users.models import ObjectPermission

from nautobot_dns_models.choices import DNSZoneTypeChoices
from nautobot_dns_models.filters import (
    AAAARecordFilterSet,
    ARecordFilterSet,
    CNAMERecordFilterSet,
    DNSDelegationFilterSet,
    DNSForwarderFilterSet,
    DNSForwardingRuleFilterSet,
    DNSRegistrarFilterSet,
    DNSRegistrationFilterSet,
    DNSViewFilterSet,
    DNSViewPrefixAssignmentFilterSet,
    DNSZoneFilterSet,
    MXRecordFilterSet,
    NSRecordFilterSet,
    PTRRecordFilterSet,
    SRVRecordFilterSet,
    TXTRecordFilterSet,
)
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
    DNSViewPrefixAssignment,
    DNSZone,
    MXRecord,
    NSRecord,
    PTRRecord,
    SRVRecord,
    TXTRecord,
)

User = get_user_model()


class DNSViewFilterTestCase(FilterTestCases.FilterTestCase):
    """DNSView Filter Test Case."""

    queryset = DNSView.objects.all()
    filterset = DNSViewFilterSet

    generic_filter_tests = [
        ["name"],
        ["description"],
        ["prefixes"],
    ]

    @classmethod
    def setUpTestData(cls):
        """Setup test data for DNSView Model."""
        namespace = Namespace.objects.get(name="Global")
        active_status = Status.objects.get(name="Active")
        cls.prefixes = (
            Prefix.objects.create(prefix="192.0.2.0/24", namespace=namespace, status=active_status),
            Prefix.objects.create(prefix="192.0.3.0/24", namespace=namespace, status=active_status),
            Prefix.objects.create(prefix="192.0.4.0/24", namespace=namespace, status=active_status),
            Prefix.objects.create(prefix="192.0.5.0/24", namespace=namespace, status=active_status),
            Prefix.objects.create(prefix="192.0.6.0/24", namespace=namespace, status=active_status),
        )

        dns_views = (
            DNSView.objects.create(name="Test One", description="Dns View 1"),
            DNSView.objects.create(name="Test Two", description="Dns View 2"),
            DNSView.objects.create(name="Test Three", description="Dns View 3"),
        )
        dns_views[0].prefixes.set([cls.prefixes[0]])
        dns_views[1].prefixes.set(cls.prefixes[2:4])

    def test_name(self):
        """Test using name search with name of DNSView."""
        params = {"name__ic": ["TEST T"]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_name_invalid(self):
        """Test using invalid name search for DNSView."""
        params = {"name": "wrong-name"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "Test One"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "Test"}, self.queryset).qs.count(), 3)
        self.assertEqual(self.filterset({"q": "Two"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "view"}, self.queryset).qs.count(), 0)


class DNSViewPrefixAssignmentFilterTestCase(FilterTestCases.FilterTestCase):
    """DNSViewPrefixAssignment Filter Test Case."""

    queryset = DNSViewPrefixAssignment.objects.all()
    filterset = DNSViewPrefixAssignmentFilterSet
    generic_filter_tests = [
        ["dns_view"],
        ["prefix"],
    ]

    @classmethod
    def setUpTestData(cls):
        """Setup test data for DNSViewPrefixAssignment Model."""
        namespace = Namespace.objects.get(name="Global")
        active_status = Status.objects.get(name="Active")
        cls.prefixes = (
            Prefix.objects.create(prefix="192.0.2.0/24", namespace=namespace, status=active_status),
            Prefix.objects.create(prefix="192.0.3.0/24", namespace=namespace, status=active_status),
            Prefix.objects.create(prefix="192.0.4.0/24", namespace=namespace, status=active_status),
        )

        cls.dns_views = (
            DNSView.objects.create(name="View 1", description="First DNS View"),
            DNSView.objects.create(name="View 2", description="Second DNS View"),
            DNSView.objects.create(name="View 3", description="Third DNS View"),
        )

        DNSViewPrefixAssignment.objects.create(dns_view=cls.dns_views[0], prefix=cls.prefixes[0])
        DNSViewPrefixAssignment.objects.create(dns_view=cls.dns_views[1], prefix=cls.prefixes[1])
        DNSViewPrefixAssignment.objects.create(dns_view=cls.dns_views[2], prefix=cls.prefixes[2])

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertQuerysetEqualAndNotEmpty(
            self.filterset({"q": "View 1"}, self.queryset).qs,
            DNSViewPrefixAssignment.objects.filter(dns_view__name__icontains="View 1"),
            ordered=False,
        )
        self.assertQuerysetEqualAndNotEmpty(
            self.filterset({"q": "View"}, self.queryset).qs,
            DNSViewPrefixAssignment.objects.filter(dns_view__name__icontains="View"),
            ordered=False,
        )
        self.assertEqual(self.filterset({"q": "Nikos"}, self.queryset).qs.count(), 0)


class DNSRegistrarFilterTestCase(FilterTestCases.FilterTestCase):
    """DNSRegistrar Filter Test Case."""

    queryset = DNSRegistrar.objects.all()
    filterset = DNSRegistrarFilterSet

    generic_filter_tests = [
        ["name"],
        ["portal_url"],
        ["account_number"],
    ]

    @classmethod
    def setUpTestData(cls):
        DNSRegistrar.objects.create(
            name="Registrar One", portal_url="https://registrar-one.example", account_number="ACC-1"
        )
        DNSRegistrar.objects.create(
            name="Registrar Two", portal_url="https://registrar-two.example", account_number="ACC-2"
        )
        DNSRegistrar.objects.create(
            name="Registrar Three", portal_url="https://registrar-three.example", account_number="ACC-3"
        )

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "Registrar One"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "registrar"}, self.queryset).qs.count(), 3)
        self.assertEqual(self.filterset({"q": "ACC-2"}, self.queryset).qs.count(), 1)

    def test_portal_url_icontains(self):
        """Portal URL filter should match partial values case-insensitively."""
        self.assertEqual(self.filterset({"portal_url": "REGISTRAR-TWO"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"portal_url": "registrar"}, self.queryset).qs.count(), 3)

    def test_account_number_icontains(self):
        """Account number filter should support partial case-insensitive matching."""
        self.assertEqual(self.filterset({"account_number": "acc-1"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"account_number": "ACC"}, self.queryset).qs.count(), 3)


class DNSRegistrationFilterTestCase(FilterTestCases.FilterTestCase):
    """DNSRegistration Filter Test Case."""

    queryset = DNSRegistration.objects.all()
    filterset = DNSRegistrationFilterSet

    generic_filter_tests = [
        ["dns_registrar"],
        ["dns_zone"],
        ["expiration_date"],
        ["renewal_term_months"],
    ]

    @classmethod
    def setUpTestData(cls):
        registration_content_type = ContentType.objects.get_for_model(DNSRegistration)
        cls.active_status = Status.objects.get(name="Active")
        cls.active_status.content_types.add(registration_content_type)
        cls.pending_status, _ = Status.objects.get_or_create(
            name="Pending Registration Filter", defaults={"color": "ff9800"}
        )
        cls.pending_status.content_types.add(registration_content_type)

        cls.view = DNSView.objects.create(name="Registration Filter View")
        cls.registrars = (
            DNSRegistrar.objects.create(
                name="Filter Registrar One", portal_url="https://filter-1.example", account_number="F-001"
            ),
            DNSRegistrar.objects.create(
                name="Filter Registrar Two", portal_url="https://filter-2.example", account_number="F-002"
            ),
            DNSRegistrar.objects.create(
                name="Filter Registrar Three", portal_url="https://filter-3.example", account_number="F-003"
            ),
        )
        cls.zones = (
            DNSZone.objects.create(name="registration-filter-one.example", dns_view=cls.view),
            DNSZone.objects.create(name="registration-filter-two.example", dns_view=cls.view),
            DNSZone.objects.create(name="registration-filter-three.example", dns_view=cls.view),
        )

        DNSRegistration.objects.create(
            dns_registrar=cls.registrars[0],
            dns_zone=cls.zones[0],
            status=cls.active_status,
            expiration_date=date(2026, 1, 1),
            auto_renewal=False,
            renewal_term_months=12,
        )
        DNSRegistration.objects.create(
            dns_registrar=cls.registrars[1],
            dns_zone=cls.zones[1],
            status=cls.pending_status,
            expiration_date=date(2026, 6, 1),
            auto_renewal=True,
            registry_locked=True,
            transfer_locked=True,
            renewal_term_months=24,
        )
        DNSRegistration.objects.create(
            dns_registrar=cls.registrars[2],
            dns_zone=cls.zones[2],
            status=cls.active_status,
            expiration_date=date(2027, 1, 1),
            auto_renewal=True,
            privacy_enabled=True,
            website_forwarding_enabled=True,
            dnssec_enabled=True,
            renewal_term_months=36,
        )

    def test_status_filter(self):
        """Status filter should match registrations by specific status."""
        params = {"status": [self.pending_status.id]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_auto_renewal_filter(self):
        """auto_renewal filter should partition true/false values."""
        self.assertEqual(self.filterset({"auto_renewal": "true"}, self.queryset).qs.count(), 2)
        self.assertEqual(self.filterset({"auto_renewal": "false"}, self.queryset).qs.count(), 1)

    def test_registry_locked_filter(self):
        """registry_locked filter should match only locked registrations."""
        self.assertEqual(self.filterset({"registry_locked": "true"}, self.queryset).qs.count(), 1)

    def test_transfer_locked_filter(self):
        """transfer_locked filter should match only transfer-locked registrations."""
        self.assertEqual(self.filterset({"transfer_locked": "true"}, self.queryset).qs.count(), 1)

    def test_privacy_enabled_filter(self):
        """privacy_enabled filter should match only privacy-enabled registrations."""
        self.assertEqual(self.filterset({"privacy_enabled": "true"}, self.queryset).qs.count(), 1)

    def test_website_forwarding_enabled_filter(self):
        """website_forwarding_enabled filter should match only forwarding-enabled registrations."""
        self.assertEqual(self.filterset({"website_forwarding_enabled": "true"}, self.queryset).qs.count(), 1)

    def test_dnssec_enabled_filter(self):
        """dnssec_enabled filter should match only DNSSEC-enabled registrations."""
        self.assertEqual(self.filterset({"dnssec_enabled": "true"}, self.queryset).qs.count(), 1)

    def test_expiration_date_lte(self):
        """expiration_date__lte should include records with earlier or equal expiration date."""
        params = {"expiration_date__lte": "2026-06-01"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_expiration_date_gte(self):
        """expiration_date__gte should include records with later or equal expiration date."""
        params = {"expiration_date__gte": "2026-06-01"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_search(self):
        """q search should match registrar name, zone name, and status name."""
        self.assertEqual(self.filterset({"q": "Filter Registrar One"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "registration-filter-two.example"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "Pending Registration Filter"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "does-not-exist"}, self.queryset).qs.count(), 0)


class DNSZoneFilterTestCase(FilterTestCases.FilterTestCase, FilterTestCases.TenancyFilterTestCaseMixin):
    """DNSZone Filter Test Case."""

    # Ordered because `DNSZone` has no default ordering, and core's generic boolean filter test
    # compares a result of more than one zone as an ordered list.
    queryset = DNSZone.objects.order_by("name")
    filterset = DNSZoneFilterSet
    tenancy_related_name = "dns_zones"

    generic_filter_tests = (
        ("id",),
        ("created",),
        ("last_updated",),
        ("name",),
        ("ttl",),
        ("filename",),
        ("description",),
        ("soa_expire",),
        ("soa_mname",),
        ("soa_rname",),
        ("soa_refresh",),
        ("soa_retry",),
        ("soa_serial",),
        ("soa_minimum",),
    )

    @classmethod
    def setUpTestData(cls):
        """Setup test data for DNSZone Model."""
        super().setUpTestData()

        cls.tenant_group1 = TenantGroup.objects.create(name="Test Tenant Group 1")
        cls.tenant_group2 = TenantGroup.objects.create(name="Test Tenant Group 2")
        cls.tenant1 = Tenant.objects.create(name="Test DNS Zone Tenant 1", tenant_group=cls.tenant_group1)
        cls.tenant2 = Tenant.objects.create(name="Test DNS Zone Tenant 2", tenant_group=cls.tenant_group2)

        DNSZone.objects.create(
            name="Test One",
            filename="zone1.conf",
            tenant=cls.tenant1,
            ttl=6400,
            description="Test zone one",
            soa_mname="ns1.example.com",
            soa_rname="admin.example.com",
            soa_refresh=7200,
            soa_expire=1209600,
            soa_minimum=9600,
        )
        DNSZone.objects.create(
            name="Test Two",
            filename="zone2.conf",
            tenant=cls.tenant2,
            soa_mname="ns2.example.com",
            description="Test zone two",
            ttl=7200,
            soa_serial=15,
            soa_refresh=74000,
            soa_retry=8900,
        )
        DNSZone.objects.create(
            name="Test Three",
            filename="zone3.conf",
            tenant=cls.tenant1,
            description="Test zone three",
            enabled=False,
            soa_rname="admin.admin.com",
            soa_serial=2024020101,
            soa_retry=9600,
            soa_expire=1209200,
            soa_minimum=7200,
        )
        cls.parent_zone = DNSZone.objects.create(name="example.com", filename="example.conf")
        cls.child_zone = DNSZone.objects.create(name="apps.example.com", filename="apps.conf")
        # Named so it stays out of the "Test"/"zone" search assertions below.
        cls.catalog_zone = DNSZone.objects.create(
            name="Catalog One",
            filename="catalog1.conf",
            type=DNSZoneTypeChoices.TYPE_CATALOG,
            tenant=cls.tenant2,
            description="Catalog one",
            soa_mname="ns1.catalog.example",
            soa_rname="admin.catalog.example",
        )
        # Core's generic boolean filter tests need `is_catalog_member` and `has_members` to match
        # some zones and not others.
        cls.member_zone = DNSZone.objects.get(name="Test One")
        cls.member_zone.catalog_zone = cls.catalog_zone
        cls.member_zone.validated_save()

    def test_single_name(self):
        """Test using Q search with name of DNSZone."""
        params = {"name": "Test One"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_name(self):
        """Test case-insensitive substring filter on name of DNSZone."""
        self.assertEqual(self.filterset({"name__ic": "TEST T"}, self.queryset).qs.count(), 2)
        self.assertEqual(self.filterset({"name__ic": "Test"}, self.queryset).qs.count(), 3)

    def test_name_invalid(self):
        """Test using invalid Q search for DNSZone."""
        params = {"name": "wrong-name"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_zone_type(self):
        """The type filter returns only zones of the given type.

        `type` is not covered by `generic_filter_tests` because those require at least three
        distinct values and only two zone types exist.
        """
        for zone_type in (DNSZoneTypeChoices.TYPE_CATALOG, DNSZoneTypeChoices.TYPE_PRIMARY):
            with self.subTest(type=zone_type):
                self.assertQuerySetEqualAndNotEmpty(
                    self.filterset({"type": [zone_type]}, self.queryset).qs, self.queryset.filter(type=zone_type)
                )

    def test_catalog_zone(self):
        """The catalog zone filter accepts the catalog zone's name or ID."""
        for value in (self.catalog_zone.name, str(self.catalog_zone.pk)):
            with self.subTest(value=value):
                self.assertQuerySetEqual(
                    self.filterset({"catalog_zone": [value]}, self.queryset).qs, [self.member_zone]
                )

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "Test One"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "Test"}, self.queryset).qs.count(), 3)
        self.assertEqual(self.filterset({"q": "zone1"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "zone"}, self.queryset).qs.count(), 3)

    def test_enabled_filter(self):
        """enabled filter should match only zones with the given enabled value."""
        self.assertEqual(self.filterset({"enabled": "true"}, self.queryset).qs.count(), 5)
        self.assertEqual(self.filterset({"enabled": "false"}, self.queryset).qs.count(), 1)

    def test_hierarchy_filters(self):
        """parent, has_parent and has_children should follow the derived zone hierarchy."""
        for value in ("example.com", self.parent_zone.pk):
            with self.subTest(parent=value):
                self.assertQuerySetEqual(self.filterset({"parent": [value]}, self.queryset).qs, [self.child_zone])
        self.assertQuerySetEqual(self.filterset({"has_parent": True}, self.queryset).qs, [self.child_zone])
        self.assertQuerySetEqual(self.filterset({"has_children": True}, self.queryset).qs, [self.parent_zone])

    def test_can_change(self):
        """The can_change filter splits the zones by whether the requesting user may change them."""
        user = User.objects.create_user(username="zone-filter-user")
        permission = ObjectPermission.objects.create(
            name="change the catalog", actions=["change"], constraints={"pk": str(self.catalog_zone.pk)}
        )
        permission.object_types.set([ContentType.objects.get_for_model(DNSZone)])
        permission.users.add(user)
        request = SimpleNamespace(user=user)

        self.assertQuerySetEqual(
            self.filterset({"can_change": True}, self.queryset, request=request).qs, [self.catalog_zone]
        )
        self.assertQuerySetEqualAndNotEmpty(
            self.filterset({"can_change": False}, self.queryset, request=request).qs,
            self.queryset.exclude(pk=self.catalog_zone.pk),
        )

    def test_can_change_without_a_user(self):
        """Without a requesting user, can_change matches no zone, and its negation every zone."""
        self.assertFalse(self.filterset({"can_change": True}, self.queryset).qs.exists())
        self.assertQuerySetEqualAndNotEmpty(self.filterset({"can_change": False}, self.queryset).qs, self.queryset)


class DNSDelegationFilterTestCase(FilterTestCases.FilterTestCase):
    """DNSDelegation Filter Test Case."""

    queryset = DNSDelegation.objects.all()
    filterset = DNSDelegationFilterSet

    generic_filter_tests = (
        ("id",),
        ("created",),
        ("last_updated",),
        ("name",),
        ("description",),
        ("zone", "zone__id"),
        ("zone", "zone__name"),
    )

    @classmethod
    def setUpTestData(cls):
        """Setup test data for DNSDelegation Model."""
        example = DNSZone.objects.create(name="example.com")
        DNSDelegation.objects.create(zone=example, name="apps", description="Applications")
        DNSDelegation.objects.create(zone=example, name="mail", description="Mail")
        DNSDelegation.objects.create(zone=DNSZone.objects.create(name="example.net"), name="lab", description="Lab")
        DNSDelegation.objects.create(zone=DNSZone.objects.create(name="example.org"), name="dev", description="Dev")

    def test_search(self):
        self.assertQuerySetEqual(
            self.filterset({"q": "example.net"}, self.queryset).qs, DNSDelegation.objects.filter(name="lab")
        )
        self.assertEqual(self.filterset({"q": "example.com"}, self.queryset).qs.count(), 2)


class NSRecordFilterTestCase(TestCase):
    """NSRecord Filter Test Case."""

    queryset = NSRecord.objects.all()
    filterset = NSRecordFilterSet

    @classmethod
    def setUpTestData(cls):
        """Setup test data for NSRecord Model."""
        cls.zone = DNSZone.objects.create(name="example.com")
        NSRecord.objects.create(name="ns-01", server="ns1.example.com", zone=cls.zone)
        NSRecord.objects.create(name="ns-02", server="ns2.example.com", zone=cls.zone)
        NSRecord.objects.create(name="ns-02", server="ns3.example.com", zone=cls.zone, ttl=7200)

    def test_single_name(self):
        """Test using Q search with name of NSRecord."""
        params = {"name": "ns-01"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_name(self):
        """Test using Q search with name of NSRecord."""
        params = {"name__ic": "ns"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 3)

    def test_name_invalid(self):
        """Test using invalid Q search for NSRecord."""
        params = {"name": "wrong-name"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_server(self):
        """Test using Q search with server of NSRecord."""
        params = {"server": "ns1.example.com"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_server_ic(self):
        """Test case-insensitive substring filter on server of NSRecord."""
        self.assertEqual(self.filterset({"server__ic": "NS2.EXAMPLE"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"server__ic": "example.com"}, self.queryset).qs.count(), 3)
        self.assertEqual(self.filterset({"server__ic": "ns4"}, self.queryset).qs.count(), 0)

    def test_server_invalid(self):
        """Test using invalid Q search for server of NSRecord."""
        params = {"server": "wrong-server"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_zone(self):
        params = {"zone": [self.zone]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 3)

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "ns-01"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "ns-"}, self.queryset).qs.count(), 3)
        self.assertEqual(self.filterset({"q": "ns1"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "example.com"}, self.queryset).qs.count(), 3)

    # Testing the `enabled` filterset here. If it works in NSRecord, it should work in all other record types.
    def test_enabled_filter(self):
        """enabled filter should match only records with the given enabled value."""
        record = NSRecord.objects.get(name="ns-01")
        record.enabled = False
        record.validated_save()

        self.assertEqual(self.filterset({"enabled": "false"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"enabled": "true"}, self.queryset).qs.count(), 2)

    # Testing TTL filterset here. If it works in NSRecord, it should work in all other record types.
    def test_ttl_equals(self):
        """Test filter with TTL equal to value."""
        params = {"ttl": 7200}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_ttl_greater(self):
        """Test filter with TTL greater than value."""
        params = {"ttl__gt": 7000}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_ttl_greater_or_equal(self):
        """Test filter with TTL greater than or equal to value."""
        params = {"ttl__gte": 3600}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 3)

    def test_ttl_less(self):
        """Test filter with TTL less than value."""
        params = {"ttl__lt": 4000}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_ttl_less_or_equal(self):
        """Test filter with TTL less than or equal to value."""
        params = {"ttl__lte": 3600}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_ttl_not_equal(self):
        """Test filter with TTL not equal to value."""
        params = {"ttl__ne": 3600}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)


class ARecordFilterTestCase(TestCase):
    """ARecord Filter Test Case."""

    queryset = ARecord.objects.all()
    filterset = ARecordFilterSet

    @classmethod
    def setUpTestData(cls):
        """Setup test data for ARecord Model."""
        cls.zone = DNSZone.objects.create(name="example.com")
        cls.zone2 = DNSZone.objects.create(name="example2.com")
        status = Status.objects.get(name="Active")
        namespace = Namespace.objects.get(name="Global")
        Prefix.objects.create(prefix="10.0.0.0/24", namespace=namespace, type="Pool", status=status)
        cls.ip_addresses = (
            IPAddress.objects.create(address="10.0.0.1/32", namespace=namespace, status=status),
            IPAddress.objects.create(address="10.0.0.2/32", namespace=namespace, status=status),
            IPAddress.objects.create(address="10.0.0.3/32", namespace=namespace, status=status),
        )

        ARecord.objects.create(name="a-record-01", ip_address=cls.ip_addresses[0], zone=cls.zone)
        ARecord.objects.create(name="a-record-02", ip_address=cls.ip_addresses[1], zone=cls.zone)
        ARecord.objects.create(name="a-record-03", ip_address=cls.ip_addresses[2], zone=cls.zone)

    def test_single_name(self):
        """Test filter with name of ARecord."""
        params = {"name": "a-record-01"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_name(self):
        """Test filter with name of ARecord."""
        params = {"name__ic": "a-record"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 3)

    def test_name_invalid(self):
        """Test using invalid search for ARecord."""
        params = {"name": "wrong-name"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_ipaddress(self):
        """Test search with IP address of ARecord."""
        params = {"ip_address": [self.ip_addresses[0]]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_ipaddress_multiple(self):
        """Test search with multiple IP addresses of ARecord."""
        params = {"ip_address": [self.ip_addresses[0], self.ip_addresses[1]]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_zone(self):
        params = {"zone": [self.zone]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 3)

    def test_zone_invalid(self):
        params = {"zone": [self.zone2]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "a-record-01"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "a-record"}, self.queryset).qs.count(), 3)
        self.assertEqual(self.filterset({"q": self.ip_addresses[0].host}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "example.com"}, self.queryset).qs.count(), 3)
        # Full FQDN (record name + zone name) should match the single record.
        self.assertEqual(self.filterset({"q": "a-record-01.example.com"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "a-record-01.example2.com"}, self.queryset).qs.count(), 0)


class AAAARecordFilterTestCase(TestCase):
    """AAAARecord Filter Test Case."""

    queryset = AAAARecord.objects.all()
    filterset = AAAARecordFilterSet

    @classmethod
    def setUpTestData(cls):
        """Setup test data for ARecord Model."""
        cls.zone = DNSZone.objects.create(name="example.com")
        status = Status.objects.get(name="Active")
        namespace = Namespace.objects.get(name="Global")
        Prefix.objects.create(prefix="2001:db8:abcd:12::/64", namespace=namespace, type="Pool", status=status)
        cls.ip_addresses = (
            IPAddress.objects.create(address="2001:db8:abcd:12::1/128", namespace=namespace, status=status),
            IPAddress.objects.create(address="2001:db8:abcd:12::2/128", namespace=namespace, status=status),
            IPAddress.objects.create(address="2001:db8:abcd:12::3/128", namespace=namespace, status=status),
        )

        AAAARecord.objects.create(name="aaaa-record-01", ip_address=cls.ip_addresses[0], zone=cls.zone)
        AAAARecord.objects.create(name="aaaa-record-02", ip_address=cls.ip_addresses[1], zone=cls.zone)
        AAAARecord.objects.create(name="aaaa-record-03", ip_address=cls.ip_addresses[2], zone=cls.zone)

    def test_single_name(self):
        """Test filter with name of AAAARecord."""
        params = {"name": "aaaa-record-01"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_name(self):
        """Test case-insensitive substring filter on name of AAAARecord."""
        self.assertEqual(self.filterset({"name__ic": "AAAA-RECORD-02"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"name__ic": "aaaa-record"}, self.queryset).qs.count(), 3)

    def test_name_invalid(self):
        """Test using invalid search for AAAARecord."""
        params = {"name": "wrong-name"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_ip_address(self):
        """Test search with IP address of AAAARecord."""
        params = {"ip_address": [self.ip_addresses[0]]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_ip_address_multiple(self):
        """Test search with multiple IP addresses of AAAARecord."""
        params = {"ip_address": [self.ip_addresses[0], self.ip_addresses[1]]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_zone(self):
        params = {"zone": [self.zone]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 3)

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "aaaa-record-01"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "aaaa-record"}, self.queryset).qs.count(), 3)
        self.assertEqual(self.filterset({"q": self.ip_addresses[0].host}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "example.com"}, self.queryset).qs.count(), 3)
        # Full FQDN (record name + zone name) should match the single record.
        self.assertEqual(self.filterset({"q": "aaaa-record-01.example.com"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "aaaa-record-01.nonexistent.com"}, self.queryset).qs.count(), 0)


class CNAMERecordFilterTestCase(TestCase):
    """CNAMERecord Filter Test Case."""

    queryset = CNAMERecord.objects.all()
    filterset = CNAMERecordFilterSet

    @classmethod
    def setUpTestData(cls):
        cls.zone = DNSZone.objects.create(name="example.com")
        CNAMERecord.objects.create(name="cname-record-01", alias="site.example.com", zone=cls.zone)
        CNAMERecord.objects.create(name="cname-record-02", alias="blog.example.com", zone=cls.zone)

    def test_single_name(self):
        """Test filter with name of CNAMERecord."""
        params = {"name": "cname-record-01"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_name(self):
        """Test case-insensitive substring filter on name of CNAMERecord."""
        self.assertEqual(self.filterset({"name__ic": "CNAME-RECORD-01"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"name__ic": "cname-record"}, self.queryset).qs.count(), 2)

    def test_name_invalid(self):
        """Test using invalid search for CNAMERecord."""
        params = {"name": "wrong-name"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_alias(self):
        """Test search with alias of CNAMERecord."""
        params = {"alias": "site.example.com"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_alias_ic(self):
        """Test case-insensitive substring filter on alias of CNAMERecord."""
        self.assertEqual(self.filterset({"alias__ic": "BLOG."}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"alias__ic": "example.com"}, self.queryset).qs.count(), 2)

    def test_alias_invalid(self):
        params = {"alias": "wrong-alias"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_zone(self):
        params = {"zone": [self.zone]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "cname-record-01"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "cname-record"}, self.queryset).qs.count(), 2)
        self.assertEqual(self.filterset({"q": "site"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "example.com"}, self.queryset).qs.count(), 2)


class MXRecordFilterTestCase(TestCase):
    """MXRecord Filter Test Case."""

    queryset = MXRecord.objects.all()
    filterset = MXRecordFilterSet

    @classmethod
    def setUpTestData(cls):
        cls.zone = DNSZone.objects.create(name="example.com")
        MXRecord.objects.create(name="mx-record-01", mail_server="mail.example.com", zone=cls.zone)
        MXRecord.objects.create(name="mx-record-02", mail_server="mail-02.example.com", zone=cls.zone)

    def test_single_name(self):
        """Test filter with name of MXRecord."""
        params = {"name": "mx-record-01"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_name(self):
        """Test case-insensitive substring filter on name of MXRecord."""
        self.assertEqual(self.filterset({"name__ic": "MX-RECORD-01"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"name__ic": "mx-record"}, self.queryset).qs.count(), 2)

    def test_name_invalid(self):
        """Test using invalid search for MXRecord."""
        params = {"name": "wrong-name"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_mail_server(self):
        """Test search with mail server of MXRecord."""
        params = {"mail_server": "mail.example.com"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_mail_server_ic(self):
        """Test case-insensitive substring filter on mail server of MXRecord."""
        self.assertEqual(self.filterset({"mail_server__ic": "MAIL-02"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"mail_server__ic": "example.com"}, self.queryset).qs.count(), 2)

    def test_mail_server_invalid(self):
        params = {"mail_server": "wrong-mail-server"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_zone(self):
        params = {"zone": [self.zone]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "mx-record-01"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "mx-record"}, self.queryset).qs.count(), 2)
        self.assertEqual(self.filterset({"q": "mail-02"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "example.com"}, self.queryset).qs.count(), 2)


class TXTRecordFilterTestCase(TestCase):
    """TXTRecord Filter Test Case."""

    queryset = TXTRecord.objects.all()
    filterset = TXTRecordFilterSet

    @classmethod
    def setUpTestData(cls):
        cls.zone = DNSZone.objects.create(name="example.com")
        TXTRecord.objects.create(name="txt-record-01", text="spf-record", zone=cls.zone)
        TXTRecord.objects.create(name="txt-record-02", text="dkim-record", zone=cls.zone)

    def test_single_name(self):
        """Test filter with name of TXTRecord."""
        params = {"name": "txt-record-01"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_name(self):
        """Test case-insensitive substring filter on name of TXTRecord."""
        self.assertEqual(self.filterset({"name__ic": "TXT-RECORD-02"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"name__ic": "txt-record"}, self.queryset).qs.count(), 2)

    def test_name_invalid(self):
        """Test using invalid search for TXTRecord."""
        params = {"name": "wrong-name"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_text(self):
        """Test search with text of TXTRecord."""
        params = {"text": "spf-record"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_text_ic(self):
        """Test case-insensitive substring filter on text of TXTRecord."""
        self.assertEqual(self.filterset({"text__ic": "SPF"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"text__ic": "record"}, self.queryset).qs.count(), 2)

    def test_text_invalid(self):
        params = {"text": "wrong-text"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_text_search_matches_long_value(self):
        """`text` is a TextField now; substring search must still work past the former 256-char limit."""
        TXTRecord.objects.create(name="txt-record-03", text="v=DKIM1; k=rsa; p=" + "A" * 582, zone=self.zone)
        self.assertEqual(self.filterset({"q": "v=DKIM1"}, self.queryset).qs.count(), 1)

    def test_uniqueness_digest_is_not_a_filter(self):
        """The internal `_text_hash` column must not be exposed as a filter."""
        self.assertNotIn("_text_hash", self.filterset().filters)

    def test_zone(self):
        params = {"zone": [self.zone]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "txt-record-01"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "txt-record"}, self.queryset).qs.count(), 2)
        self.assertEqual(self.filterset({"q": "spf-record"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "example.com"}, self.queryset).qs.count(), 2)


class PTRRecordFilterTestCase(TestCase):
    """PTRRecord Filter Test Case."""

    queryset = PTRRecord.objects.all()
    filterset = PTRRecordFilterSet

    @classmethod
    def setUpTestData(cls):
        cls.zone = DNSZone.objects.create(name="example.com")
        status = Status.objects.get(name="Active")
        namespace = Namespace.objects.get(name="Global")
        Prefix.objects.create(prefix="10.0.0.0/24", namespace=namespace, type="Pool", status=status)
        cls.ip_addresses = (
            IPAddress.objects.create(address="10.0.0.1/32", namespace=namespace, status=status),
            IPAddress.objects.create(address="10.0.0.2/32", namespace=namespace, status=status),
            IPAddress.objects.create(address="10.0.0.3/32", namespace=namespace, status=status),
        )
        PTRRecord.objects.create(
            name="ptr-record-01", ptrdname="ptr-record-01", zone=cls.zone, ip_address=cls.ip_addresses[0]
        )
        PTRRecord.objects.create(
            name="ptr-record-02", ptrdname="ptr-record-02", zone=cls.zone, ip_address=cls.ip_addresses[1]
        )

    def test_single_name(self):
        """Test filter with name of PTRRecord."""
        params = {"name": "ptr-record-01"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_name(self):
        """Test case-insensitive substring filter on name of PTRRecord."""
        self.assertEqual(self.filterset({"name__ic": "PTR-RECORD-01"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"name__ic": "ptr-record"}, self.queryset).qs.count(), 2)

    def test_name_invalid(self):
        """Test using invalid search for PTRRecord."""
        params = {"name": "wrong-name"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_ptrdname(self):
        """Test search with ptrdname of PTRRecord."""
        params = {"ptrdname": "ptr-record-01"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_ptrdname_ic(self):
        """Test case-insensitive substring filter on ptrdname of PTRRecord."""
        self.assertEqual(self.filterset({"ptrdname__ic": "PTR-RECORD-02"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"ptrdname__ic": "ptr-record"}, self.queryset).qs.count(), 2)

    def test_ptrdname_invalid(self):
        params = {"ptrdname": "wrong-ptrdname"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_zone(self):
        params = {"zone": [self.zone]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_ipaddress(self):
        """Test filter with IP address of PTRRecord."""
        params = {"ip_address": [self.ip_addresses[0]]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_ipaddress_multiple(self):
        """Test filter with multiple IP addresses of PTRRecord."""
        params = {"ip_address": [self.ip_addresses[0], self.ip_addresses[1]]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_ipaddress_unlinked(self):
        """Test filter with an IP address that has no PTRRecord."""
        params = {"ip_address": [self.ip_addresses[2]]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "ptr-record-01"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "ptr-record"}, self.queryset).qs.count(), 2)
        self.assertEqual(self.filterset({"q": "example.com"}, self.queryset).qs.count(), 2)
        self.assertEqual(self.filterset({"q": self.ip_addresses[0].host}, self.queryset).qs.count(), 1)
        # Full FQDN (record name + zone name) should match the single record.
        self.assertEqual(self.filterset({"q": "ptr-record-01.example.com"}, self.queryset).qs.count(), 1)


class SRVRecordFilterTestCase(TestCase):
    """SRVRecord Filter Test Case."""

    queryset = SRVRecord.objects.all()
    filterset = SRVRecordFilterSet

    @classmethod
    def setUpTestData(cls):
        """Setup test data for SRVRecord Model."""
        cls.zone = DNSZone.objects.create(name="example.com")
        SRVRecord.objects.create(
            name="_sip._tcp",
            priority=10,
            weight=5,
            port=5060,
            target="sip.example.com",
            zone=cls.zone,
        )
        SRVRecord.objects.create(
            name="_sip._tcp",
            priority=20,
            weight=10,
            port=5060,
            target="sip2.example.com",
            zone=cls.zone,
        )
        SRVRecord.objects.create(
            name="_xmpp._tcp",
            priority=30,
            weight=15,
            port=5222,
            target="xmpp.example.com",
            zone=cls.zone,
        )

    def test_single_name(self):
        """Test filter with name of SRVRecord."""
        params = {"name": "_sip._tcp"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_name_multiple(self):
        """Test filter with multiple name values of SRVRecord."""
        self.assertEqual(self.filterset({"name": ["_xmpp._tcp"]}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"name": ["_sip._tcp", "_xmpp._tcp"]}, self.queryset).qs.count(), 3)

    def test_name_invalid(self):
        """Test using invalid search for SRVRecord."""
        params = {"name": "wrong-name"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_port(self):
        """Test filter with port of SRVRecord."""
        params = {"port": 5060}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_port_invalid(self):
        """Test using invalid port for SRVRecord."""
        params = {"port": 99999}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_target(self):
        """Test filter with target of SRVRecord."""
        params = {"target": "sip.example.com"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_target_multiple(self):
        """Test filter with multiple target values of SRVRecord."""
        params = {"target": ["sip.example.com", "xmpp.example.com"]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 2)

    def test_target_invalid(self):
        """Test using invalid target for SRVRecord."""
        params = {"target": "wrong-target"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 0)

    def test_priority(self):
        """Test filter with priority of SRVRecord."""
        params = {"priority": 10}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_weight(self):
        """Test filter with weight of SRVRecord."""
        params = {"weight": 5}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_target_exact(self):
        """Test filter with exact target match of SRVRecord."""
        params = {"target": "sip.example.com"}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 1)

    def test_zone(self):
        params = {"zone": [self.zone]}
        self.assertEqual(self.filterset(params, self.queryset).qs.count(), 3)

    def test_search(self):
        """Test filtering by Q search value."""
        self.assertEqual(self.filterset({"q": "_sip._tcp"}, self.queryset).qs.count(), 2)
        self.assertEqual(self.filterset({"q": "sip2"}, self.queryset).qs.count(), 1)
        self.assertEqual(self.filterset({"q": "example.com"}, self.queryset).qs.count(), 3)


class DNSForwarderFilterTestCase(FilterTestCases.FilterTestCase):
    """DNSForwarder Filter Test Case."""

    queryset = DNSForwarder.objects.all()
    filterset = DNSForwarderFilterSet

    generic_filter_tests = (
        ("id",),
        ("name",),
        ("description",),
        ("port",),
        ("ip_address", "ip_address__id"),
        ("forwarding_rules", "forwarding_rules__id"),
        ("forwarding_rules", "forwarding_rules__name"),
    )

    @classmethod
    def setUpTestData(cls):
        status = Status.objects.get(name="Active")
        namespace = Namespace.objects.get(name="Global")
        Prefix.objects.create(prefix="192.0.2.0/24", namespace=namespace, type="Pool", status=status)
        forwarders = []
        for index, port in ((1, 53), (2, 853), (3, 5353)):
            ip_address = IPAddress.objects.create(address=f"192.0.2.{index}/32", namespace=namespace, status=status)
            forwarders.append(
                DNSForwarder.objects.create(
                    name=f"Resolver {index}", ip_address=ip_address, port=port, description=f"Desc {index}"
                )
            )
        DNSForwarder.objects.create(name="Quad9", address="9.9.9.9", description="Public")
        for index, forwarder in enumerate(forwarders, start=1):
            DNSForwardingRule.objects.create(name=f"zone{index}.example.com").forwarders.add(forwarder)

    def test_search(self):
        self.assertQuerySetEqual(
            self.filterset({"q": "9.9.9"}, self.queryset).qs, [DNSForwarder.objects.get(name="Quad9")]
        )
        self.assertEqual(self.filterset({"q": "Resolver"}, self.queryset).qs.count(), 3)

    def test_search_matches_the_ipam_address(self):
        self.assertQuerySetEqual(
            self.filterset({"q": "192.0.2.2"}, self.queryset).qs, [DNSForwarder.objects.get(name="Resolver 2")]
        )


class DNSForwardingRuleFilterTestCase(FilterTestCases.FilterTestCase):
    """DNSForwardingRule Filter Test Case."""

    queryset = DNSForwardingRule.objects.all()
    filterset = DNSForwardingRuleFilterSet

    generic_filter_tests = (
        ("id",),
        ("name",),
        ("description",),
        ("dns_view", "dns_view__id"),
        ("dns_view", "dns_view__name"),
        ("forwarders", "forwarders__id"),
        ("forwarders", "forwarders__name"),
    )

    @classmethod
    def setUpTestData(cls):
        views = [DNSView.objects.create(name=f"View {index}") for index in range(1, 4)]
        forwarders = [
            DNSForwarder.objects.create(name=f"Resolver {index}", address=f"192.0.2.{index}") for index in range(1, 4)
        ]
        for index, (dns_view, forwarder) in enumerate(zip(views, forwarders), start=1):
            rule = DNSForwardingRule.objects.create(
                name=f"zone{index}.example.com", dns_view=dns_view, description=f"Desc {index}"
            )
            rule.forwarders.add(forwarder)
        DNSForwardingRule.objects.create(name=".", dns_view=views[0])

    def test_search(self):
        self.assertEqual(self.filterset({"q": "zone"}, self.queryset).qs.count(), 3)
