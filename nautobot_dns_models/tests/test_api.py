"""Unit tests for nautobot_dns_models."""
# pylint: disable=too-many-lines

from datetime import date

from constance.test import override_config
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from nautobot.apps.testing import APITestCase, APIViewTestCases
from nautobot.extras.models import ObjectChange
from nautobot.extras.models.statuses import Status
from nautobot.ipam.models import IPAddress, Namespace, Prefix
from rest_framework import status

from nautobot_dns_models.choices import DNSZoneTypeChoices
from nautobot_dns_models.models import (
    AAAARecord,
    ARecord,
    CNAMERecord,
    DNSDelegation,
    DNSForwarder,
    DNSForwardingRule,
    DNSForwardingRuleForwarderAssignment,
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


def _create_zone(name, dns_view=None, **kwargs):
    zone_data = {
        "name": name,
        "filename": f"{name}.zone",
        "soa_mname": f"ns1.{name}",
        "soa_rname": f"admin@{name}",
    }
    if dns_view is not None:
        zone_data["dns_view"] = dns_view
    zone_data.update(kwargs)

    return DNSZone.objects.create(
        **zone_data,
    )


class DNSViewAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot DNSView API."""

    model = DNSView
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
    }
    brief_fields = [
        "name",
    ]

    @classmethod
    def setUpTestData(cls):
        DNSView.objects.create(name="View 1", description="First DNS View")
        DNSView.objects.create(name="View 2", description="Second DNS View")
        DNSView.objects.create(name="View 3", description="Third DNS View")

        cls.create_data = [
            {
                "name": "View 4",
                "description": "Fourth DNS View",
            },
            {
                "name": "View 5",
                "description": "Fifth DNS View",
            },
            {
                "name": "View 6",
                "description": "Sixth DNS View",
            },
        ]


class DNSViewPrefixAssignmentAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot DNSViewPrefixAssignment API."""

    model = DNSViewPrefixAssignment
    view_namespace = "plugins-api:nautobot_dns_models"

    brief_fields = [
        "dns_view",
        "prefix",
    ]

    @classmethod
    def setUpTestData(cls):
        namespace = Namespace.objects.get(name="Global")
        active_status = Status.objects.get(name="Active")
        prefixes = (
            Prefix.objects.create(prefix="192.0.2.0/24", namespace=namespace, status=active_status),
            Prefix.objects.create(prefix="192.0.2.0/25", namespace=namespace, status=active_status),
            Prefix.objects.create(prefix="192.0.3.0/24", namespace=namespace, status=active_status),
        )

        dns_views = (
            DNSView.objects.create(name="View 1", description="First DNS View"),
            DNSView.objects.create(name="View 2", description="Second DNS View"),
            DNSView.objects.create(name="View 3", description="Third DNS View"),
        )

        DNSViewPrefixAssignment.objects.create(dns_view=dns_views[0], prefix=prefixes[0])
        DNSViewPrefixAssignment.objects.create(dns_view=dns_views[0], prefix=prefixes[1])
        DNSViewPrefixAssignment.objects.create(dns_view=dns_views[2], prefix=prefixes[1])

        cls.create_data = [
            {
                "dns_view": dns_views[1].pk,
                "prefix": prefixes[0].pk,
            },
            {
                "dns_view": dns_views[1].pk,
                "prefix": prefixes[2].pk,
            },
        ]


class DNSRegistrarAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot DNSRegistrar API."""

    model = DNSRegistrar
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "account_number": "UPDATED-ACCOUNT",
    }
    brief_fields = [
        "name",
        "portal_url",
        "account_number",
    ]

    @classmethod
    def setUpTestData(cls):
        DNSRegistrar.objects.create(
            name="Registrar 1", portal_url="https://registrar1.example", account_number="ACC-001"
        )
        DNSRegistrar.objects.create(
            name="Registrar 2", portal_url="https://registrar2.example", account_number="ACC-002"
        )
        DNSRegistrar.objects.create(
            name="Registrar 3", portal_url="https://registrar3.example", account_number="ACC-003"
        )

        cls.create_data = [
            {
                "name": "Registrar 4",
                "portal_url": "https://registrar4.example",
                "account_number": "ACC-004",
            },
            {
                "name": "Registrar 5",
                "portal_url": "https://registrar5.example",
                "account_number": "ACC-005",
            },
            {
                "name": "Registrar 6",
                "portal_url": "https://registrar6.example",
                "account_number": "ACC-006",
            },
        ]

    def test_post_dnsregistrar_fails_invalid_url(self):
        """Attempting to create a registrar with invalid URL should fail."""
        self.add_permissions("nautobot_dns_models.add_dnsregistrar")

        url = reverse("plugins-api:nautobot_dns_models-api:dnsregistrar-list")
        data = {
            "name": "Bad URL Registrar",
            "portal_url": "not-a-valid-url",
            "account_number": "ACC-BAD-URL",
        }

        response = self.client.post(url, data=data, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)

    def test_post_dnsregistrar_fails_duplicate_name(self):
        """Attempting to create a registrar with a duplicate name should fail."""
        self.add_permissions("nautobot_dns_models.add_dnsregistrar")

        url = reverse("plugins-api:nautobot_dns_models-api:dnsregistrar-list")
        data = {
            "name": "Registrar 1",
            "portal_url": "https://duplicate-registrar.example",
            "account_number": "ACC-DUPLICATE",
        }

        response = self.client.post(url, data=data, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)


class DNSRegistrationAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot DNSRegistration API."""

    model = DNSRegistration
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "auto_renewal": True,
        "renewal_term_months": 24,
    }
    brief_fields = [
        "dns_registrar",
        "dns_zone",
        "status",
    ]

    @classmethod
    def setUpTestData(cls):
        registration_ct = ContentType.objects.get_for_model(DNSRegistration)
        cls.active_status = Status.objects.get(name="Active")
        cls.active_status.content_types.add(registration_ct)
        cls.pending_status, _ = Status.objects.get_or_create(name="Pending Registration", defaults={"color": "ff9800"})
        cls.pending_status.content_types.add(registration_ct)

        cls.dns_view = DNSView.objects.create(
            name="Registration API View", description="View for registration API tests"
        )
        cls.dns_registrars = (
            DNSRegistrar.objects.create(
                name="Reg API Registrar 1", portal_url="https://reg-api-1.example", account_number="R1"
            ),
            DNSRegistrar.objects.create(
                name="Reg API Registrar 2", portal_url="https://reg-api-2.example", account_number="R2"
            ),
            DNSRegistrar.objects.create(
                name="Reg API Registrar 3", portal_url="https://reg-api-3.example", account_number="R3"
            ),
        )
        cls.dns_zones = tuple(
            _create_zone(name=name, dns_view=cls.dns_view)
            for name in ("reg-api-one.example", "reg-api-two.example", "reg-api-three.example")
        )

        DNSRegistration.objects.create(
            dns_registrar=cls.dns_registrars[0],
            dns_zone=cls.dns_zones[0],
            status=cls.active_status,
            expiration_date=date(2026, 1, 15),
            auto_renewal=False,
            renewal_term_months=12,
        )
        DNSRegistration.objects.create(
            dns_registrar=cls.dns_registrars[1],
            dns_zone=cls.dns_zones[1],
            status=cls.pending_status,
            expiration_date=date(2026, 6, 1),
            auto_renewal=True,
            dnssec_enabled=True,
            renewal_term_months=24,
        )
        DNSRegistration.objects.create(
            dns_registrar=cls.dns_registrars[2],
            dns_zone=cls.dns_zones[2],
            status=cls.active_status,
            expiration_date=date(2027, 1, 10),
            auto_renewal=False,
            renewal_term_months=36,
        )

        cls.create_data = [
            {
                "dns_registrar": cls.dns_registrars[0].id,
                "dns_zone": cls.dns_zones[1].id,
                "status": cls.active_status.id,
                "expiration_date": date(2027, 2, 1),
                "auto_renewal": True,
                "renewal_term_months": 12,
            },
            {
                "dns_registrar": cls.dns_registrars[1].id,
                "dns_zone": cls.dns_zones[2].id,
                "status": cls.pending_status.id,
                "expiration_date": date(2027, 4, 1),
                "registry_locked": True,
                "transfer_locked": True,
                "renewal_term_months": 6,
            },
            {
                "dns_registrar": cls.dns_registrars[2].id,
                "dns_zone": cls.dns_zones[0].id,
                "status": cls.active_status.id,
                "expiration_date": date(2028, 1, 1),
                "privacy_enabled": True,
                "website_forwarding_enabled": False,
                "renewal_term_months": 18,
            },
        ]

    @staticmethod
    def _response_results(response):
        """Return list endpoint results regardless of pagination mode."""
        if isinstance(response.data, list):
            return response.data
        return response.data.get("results", [])

    def test_post_dnsregistration_fails_duplicate_registrar_zone(self):
        """Duplicate (dns_registrar, dns_zone) should be rejected."""
        self.add_permissions("nautobot_dns_models.add_dnsregistration")

        url = reverse("plugins-api:nautobot_dns_models-api:dnsregistration-list")
        data = {
            "dns_registrar": self.dns_registrars[0].id,
            "dns_zone": self.dns_zones[0].id,
            "status": self.active_status.id,
            "expiration_date": "2028-02-15",
        }

        response = self.client.post(url, data=data, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)

    def test_post_dnsregistration_fails_invalid_renewal_term_bounds(self):
        """Renewal term outside min/max bounds should be rejected."""
        self.add_permissions("nautobot_dns_models.add_dnsregistration")

        url = reverse("plugins-api:nautobot_dns_models-api:dnsregistration-list")
        for renewal_term in [0, 1201]:
            with self.subTest(renewal_term_months=renewal_term):
                data = {
                    "dns_registrar": self.dns_registrars[0].id,
                    "dns_zone": self.dns_zones[1].id,
                    "status": self.active_status.id,
                    "renewal_term_months": renewal_term,
                }
                response = self.client.post(url, data=data, format="json", **self.header)
                self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)

    def test_post_dnsregistration_fails_without_status(self):
        """Status is required when creating a registration."""
        self.add_permissions("nautobot_dns_models.add_dnsregistration")

        url = reverse("plugins-api:nautobot_dns_models-api:dnsregistration-list")
        data = {
            "dns_registrar": self.dns_registrars[1].id,
            "dns_zone": self.dns_zones[0].id,
            "auto_renewal": False,
        }

        response = self.client.post(url, data=data, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)

    def test_patch_dnsregistration_toggles_auto_renewal(self):
        """Partial update should allow toggling a boolean field."""
        self.add_permissions("nautobot_dns_models.change_dnsregistration")

        instance = DNSRegistration.objects.filter(auto_renewal=False).first()
        self.assertIsNotNone(instance)

        response = self.client.patch(
            self._get_detail_url(instance),
            data={"auto_renewal": True, "dnssec_enabled": True},
            format="json",
            **self.header,
        )
        self.assertHttpStatus(response, status.HTTP_200_OK)

        instance.refresh_from_db()
        self.assertTrue(instance.auto_renewal)
        self.assertTrue(instance.dnssec_enabled)

    def test_filter_dnsregistration_q(self):
        """Search filter should match registrar, zone, and status names."""
        self.add_permissions("nautobot_dns_models.view_dnsregistration")

        response = self.client.get(self._get_list_url(), data={"q": "Reg API Registrar 2"}, **self.header)
        self.assertHttpStatus(response, status.HTTP_200_OK)
        results = self._response_results(response)
        self.assertEqual(len(results), 1)

        response = self.client.get(self._get_list_url(), data={"q": "reg-api-three.example"}, **self.header)
        self.assertHttpStatus(response, status.HTTP_200_OK)
        results = self._response_results(response)
        self.assertEqual(len(results), 1)

        response = self.client.get(self._get_list_url(), data={"q": "Pending Registration"}, **self.header)
        self.assertHttpStatus(response, status.HTTP_200_OK)
        results = self._response_results(response)
        self.assertEqual(len(results), 1)

    def test_filter_dnsregistration_expiration_lte(self):
        """expiration_date__lte should include only registrations expiring on/before date."""
        self.add_permissions("nautobot_dns_models.view_dnsregistration")

        response = self.client.get(self._get_list_url(), data={"expiration_date__lte": "2026-06-01"}, **self.header)
        self.assertHttpStatus(response, status.HTTP_200_OK)
        results = self._response_results(response)
        self.assertEqual(len(results), 2)

    def test_filter_dnsregistration_expiration_gte(self):
        """expiration_date__gte should include only registrations expiring on/after date."""
        self.add_permissions("nautobot_dns_models.view_dnsregistration")

        response = self.client.get(self._get_list_url(), data={"expiration_date__gte": "2026-06-01"}, **self.header)
        self.assertHttpStatus(response, status.HTTP_200_OK)
        results = self._response_results(response)
        self.assertEqual(len(results), 2)


class DNSZoneAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot DNSZone API."""

    model = DNSZone
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
        "enabled": False,
    }
    brief_fields = [
        "filename",
        "soa_mname",
        "soa_rname",
    ]
    choices_fields = ["type"]

    @classmethod
    def setUpTestData(cls):
        dns_view = DNSView.objects.get(name="Default")
        _create_zone(name="test.com", dns_view=dns_view)
        _create_zone(name="test.org", dns_view=dns_view)
        _create_zone(name="test.net", dns_view=dns_view)

        cls.create_data = [
            {
                "name": "example.com",
                "dns_view": dns_view.id,
                "filename": "example.com.zone",
                "enabled": False,
                "soa_mname": "ns1.example.com",
                "soa_rname": "admin@example.com",
                "soa_refresh": 3600,
                "soa_retry": 600,
            },
            {
                "name": "example.org",
                "dns_view": dns_view.id,
                "filename": "example.org.zone",
                "soa_mname": "ns1.example.org",
                "soa_rname": "admin@example.org",
            },
            {
                "name": "example.net",
                "dns_view": dns_view.id,
                "filename": "example.net.zone",
                "soa_mname": "ns1.example.net",
                "soa_rname": "admin@example.net",
            },
        ]

    def test_post_dnszone_accepts_soa_rname_without_at_sign(self):
        self.add_permissions("nautobot_dns_models.add_dnszone")
        self.add_permissions("nautobot_dns_models.view_dnsview")

        url = reverse("plugins-api:nautobot_dns_models-api:dnszone-list")
        data = {
            "name": "catalog.example",
            "dns_view": DNSView.objects.get(name="Default").id,
            "filename": "catalog.example.zone",
            "soa_mname": "invalid.",
            "soa_rname": "invalid.",
        }

        response = self.client.post(url, data=data, format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        # Single-label placeholder is stored without a trailing dot
        self.assertEqual(response.data["soa_rname"], "invalid")

    def test_post_dnszone_without_dns_view_uses_default_view(self):
        """Creating a zone without dns_view should assign the Default view."""
        self.add_permissions("nautobot_dns_models.add_dnszone")
        self.add_permissions("nautobot_dns_models.view_dnsview")

        url = reverse("plugins-api:nautobot_dns_models-api:dnszone-list")
        data = {
            "name": "no-view.example",
            "filename": "no-view.example.zone",
            "soa_mname": "ns1.no-view.example",
            "soa_rname": "admin@no-view.example",
        }

        response = self.client.post(url, data=data, format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        self.assertEqual(DNSZone.objects.get(name="no-view.example").dns_view.name, "Default")

    def test_post_dnszone_fails_case_insensitive_duplicate_name(self):
        """Creating a zone whose name differs from an existing zone in the same view only by case should fail."""
        self.add_permissions("nautobot_dns_models.add_dnszone")
        self.add_permissions("nautobot_dns_models.view_dnsview")

        url = reverse("plugins-api:nautobot_dns_models-api:dnszone-list")
        data = {
            "name": "TEST.com",
            "dns_view": DNSView.objects.get(name="Default").id,
            "filename": "TEST.com.zone",
            "soa_mname": "ns1.test.com",
            "soa_rname": "admin@test.com",
        }

        response = self.client.post(url, data=data, format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.data)
        self.assertEqual(DNSZone.objects.filter(name__iexact="test.com").count(), 1)

    def test_patch_dnszone_fails_rename_to_case_variant_of_other_zone(self):
        """Renaming a zone to a case variant of another zone's name in the same view should fail."""
        self.add_permissions("nautobot_dns_models.change_dnszone")
        zone = DNSZone.objects.get(name="test.org")

        response = self.client.patch(
            self._get_detail_url(zone),
            data={"name": "TEST.com"},
            format="json",
            **self.header,
        )

        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("name", response.data)
        zone.refresh_from_db()
        self.assertEqual(zone.name, "test.org")

    def test_patch_dnszone_changes_case_of_own_name(self):
        """Changing only the letter case of a zone's own name should succeed."""
        self.add_permissions("nautobot_dns_models.change_dnszone")
        zone = DNSZone.objects.get(name="test.com")

        response = self.client.patch(
            self._get_detail_url(zone),
            data={"name": "TEST.com"},
            format="json",
            **self.header,
        )

        self.assertHttpStatus(response, status.HTTP_200_OK)
        zone.refresh_from_db()
        self.assertEqual(zone.name, "TEST.com")

    def test_update_enabled(self):
        """Partial update should allow toggling enabled on a DNSZone."""
        self.add_permissions("nautobot_dns_models.change_dnszone")

        dns_view = DNSView.objects.get(name="Default")
        zone = _create_zone(name="publish.example", dns_view=dns_view)
        self.assertTrue(zone.enabled)

        response = self.client.patch(
            self._get_detail_url(zone),
            data={"enabled": False},
            format="json",
            **self.header,
        )
        self.assertHttpStatus(response, status.HTTP_200_OK)

        zone.refresh_from_db()
        self.assertFalse(zone.enabled)

    def test_parent_is_derived_and_read_only(self):
        """The API reports the derived parent zone and ignores a parent supplied by the client."""
        self.add_permissions(
            "nautobot_dns_models.add_dnszone", "nautobot_dns_models.view_dnszone", "nautobot_dns_models.view_dnsview"
        )
        dns_view = DNSView.objects.get(name="Default")
        example = _create_zone(name="example.com", dns_view=dns_view)
        unrelated = _create_zone(name="unrelated.example", dns_view=dns_view)

        url = reverse("plugins-api:nautobot_dns_models-api:dnszone-list")
        data = {
            "name": "apps.example.com",
            "dns_view": dns_view.id,
            "filename": "apps.example.com.zone",
            "soa_mname": "ns1.example.com",
            "soa_rname": "admin@example.com",
            "parent": unrelated.id,
        }
        response = self.client.post(url, data=data, format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        self.assertEqual(response.data["parent"]["id"], example.id)
        self.assertEqual(DNSZone.objects.get(pk=response.data["id"]).parent, example)

    def test_list_orders_zones_by_view_name_then_zone_name(self):
        """The zone list, which the zone pickers read, is ordered by view name and then zone name."""
        self.add_permissions("nautobot_dns_models.view_dnszone")
        later_view = DNSView.objects.create(name="Zzz View")
        earlier_view = DNSView.objects.create(name="Aaa View")
        _create_zone(name="a.example", dns_view=later_view)
        _create_zone(name="z.example", dns_view=earlier_view)
        _create_zone(name="b.example", dns_view=earlier_view)

        url = reverse("plugins-api:nautobot_dns_models-api:dnszone-list")
        response = self.client.get(f"{url}?limit=0", **self.header)

        self.assertHttpStatus(response, status.HTTP_200_OK)
        names = [zone["name"] for zone in response.data["results"]]
        self.assertEqual(
            [name for name in names if name in ("a.example", "b.example", "z.example")],
            ["b.example", "z.example", "a.example"],
        )

    def test_create_zone_helper_uses_supplied_dns_view(self):
        """_create_zone should use the DNSView explicitly provided by the caller."""
        custom_view = DNSView.objects.create(name="Helper Supplied View")

        zone = _create_zone(name="helper-supplied.example", dns_view=custom_view)

        self.assertEqual(zone.dns_view, custom_view)

    def test_create_zone_helper_falls_back_to_default_dns_view(self):
        """_create_zone should allow DNSZone model default when dns_view isn't provided."""
        expected_default_view = DNSView.objects.get(name="Default")

        zone = _create_zone(name="helper-default.example")

        self.assertEqual(zone.dns_view, expected_default_view)


class DNSDelegationAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot DNSDelegation API."""

    model = DNSDelegation
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
    }

    @classmethod
    def setUpTestData(cls):
        zone = _create_zone(name="example.com")
        for name in ("apps", "mail", "lab"):
            DNSDelegation.objects.create(zone=zone, name=name)

        cls.create_data = [
            {"name": "dev", "zone": zone.pk},
            {"name": "test", "zone": zone.pk, "description": "Test subdomain"},
            {"name": "prod", "zone": zone.pk},
        ]

    def test_absolute_name_is_stored_relative_to_the_zone(self):
        """Regression test: the API validates a copy of the object, so normalizing only in `clean()` was lost."""
        self.add_permissions(
            "nautobot_dns_models.add_dnsdelegation",
            "nautobot_dns_models.view_dnsdelegation",
            "nautobot_dns_models.view_dnszone",
        )
        zone = DNSZone.objects.get(name="example.com")
        url = reverse("plugins-api:nautobot_dns_models-api:dnsdelegation-list")

        response = self.client.post(
            url, data={"name": "corp.Example.com.", "zone": zone.pk}, format="json", **self.header
        )

        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        self.assertEqual(response.data["name"], "corp")
        self.assertEqual(DNSDelegation.objects.get(pk=response.data["id"]).fqdn, "corp.example.com")


class NSRecordAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot NSRecord API."""

    model = NSRecord
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
        "enabled": False,
    }
    brief_fields = [
        "name",
        "server",
    ]

    @classmethod
    def setUpTestData(cls):
        cls.ns_zone = _create_zone(name="example.com")

        NSRecord.objects.create(name="ns1", server="ns1.example.com.", zone=cls.ns_zone)
        NSRecord.objects.create(name="ns2", server="ns2.example.com.", zone=cls.ns_zone)
        NSRecord.objects.create(name="ns3", server="ns3.example.com.", zone=cls.ns_zone)

        cls.create_data = [
            {
                "name": "ns4",
                "server": "ns4.example.com.",
                "zone": cls.ns_zone.id,
                "enabled": False,
            },
            {
                "name": "ns5",
                "server": "ns5.example.com.",
                "zone": cls.ns_zone.id,
            },
            {
                "name": "ns6",
                "server": "ns6.example.com.",
                "zone": cls.ns_zone.id,
            },
        ]

    def _post_ns_with_ttl(self, name, ttl):
        """POST an NS record with an explicit TTL value."""
        self.add_permissions("nautobot_dns_models.add_nsrecord")
        self.add_permissions("nautobot_dns_models.view_dnszone")
        url = reverse("plugins-api:nautobot_dns_models-api:nsrecord-list")
        return self.client.post(
            url,
            data={"name": name, "server": "ns1.example.com.", "zone": self.ns_zone.id, "ttl": ttl},
            format="json",
            **self.header,
        )

    def test_api_accepts_ttl_zero(self):
        """TTL of 0 is valid."""
        response = self._post_ns_with_ttl("ns-zero", 0)
        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        self.assertEqual(response.data["ttl"], 0)

    def test_api_accepts_uint32_max_ttl(self):
        """TTL at the uint32 maximum is accepted."""
        response = self._post_ns_with_ttl("ns-max", 4294967295)
        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        self.assertEqual(response.data["ttl"], 4294967295)

    def test_api_rejects_ttl_above_uint32_max(self):
        """TTL above the uint32 maximum is rejected."""
        response = self._post_ns_with_ttl("ns-overflow", 4294967296)
        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)

    # Testing the record `enabled` field here. If it works for NSRecord, it works for all other record types.
    def test_api_enabled_defaults_to_true_and_can_be_toggled(self):
        """A record created without `enabled` is enabled, and `enabled` can be patched afterwards."""
        self.add_permissions("nautobot_dns_models.add_nsrecord")
        self.add_permissions("nautobot_dns_models.change_nsrecord")
        self.add_permissions("nautobot_dns_models.view_dnszone")

        url = reverse("plugins-api:nautobot_dns_models-api:nsrecord-list")
        response = self.client.post(
            url,
            data={"name": "ns-enabled", "server": "ns1.example.com.", "zone": self.ns_zone.id},
            format="json",
            **self.header,
        )
        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        self.assertTrue(response.data["enabled"])

        record = NSRecord.objects.get(pk=response.data["id"])
        response = self.client.patch(
            self._get_detail_url(record),
            data={"enabled": False},
            format="json",
            **self.header,
        )
        self.assertHttpStatus(response, status.HTTP_200_OK)

        record.refresh_from_db()
        self.assertFalse(record.enabled)


class ARecordAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot ARecord API."""

    model = ARecord
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
        "enabled": False,
    }
    brief_fields = [
        "name",
        "ip_address",
    ]

    @classmethod
    def setUpTestData(cls):
        dns_zone = _create_zone(name="example.com")

        namespace = Namespace.objects.get(name="Global")
        active_status = Status.objects.get(name="Active")
        Prefix.objects.create(prefix="10.0.0.0/24", namespace=namespace, type="Pool", status=active_status)
        ip_addresses = (
            IPAddress.objects.create(address="10.0.0.1/32", namespace=namespace, status=active_status),
            IPAddress.objects.create(address="10.0.0.2/32", namespace=namespace, status=active_status),
        )

        # IPv6 Test Data
        cls.ipv6_zone = DNSZone.objects.create(name="example_ipv6.com")
        Prefix.objects.create(prefix="2001:db8::/64", namespace=namespace, type="Pool", status=active_status)
        cls.invalid_ipv6 = IPAddress.objects.create(
            address="2001:db8::1/128", namespace=namespace, status=active_status
        )

        ARecord.objects.create(name="example.com", ip_address=ip_addresses[0], zone=dns_zone)
        ARecord.objects.create(name="www.example.com", ip_address=ip_addresses[0], zone=dns_zone)
        ARecord.objects.create(name="site.example.com", ip_address=ip_addresses[0], zone=dns_zone)

        cls.create_data = [
            {
                "name": "example.com",
                "ip_address": ip_addresses[1].id,
                "zone": dns_zone.id,
            },
            {
                "name": "www.example.com",
                "ip_address": ip_addresses[1].id,
                "zone": dns_zone.id,
            },
            {
                "name": "site.example.com",
                "ip_address": ip_addresses[1].id,
                "zone": dns_zone.id,
            },
        ]

    def test_create_arecord_with_invalid_ipv6_fails(self):
        """Attempt to create an ARecord using an IPv6 address should fail."""
        self.add_permissions("nautobot_dns_models.add_arecord")

        url = reverse("plugins-api:nautobot_dns_models-api:arecord-list")
        data = {
            "name": "invalid.example.com",
            "ip_address": str(self.invalid_ipv6.id),
            "zone": str(self.ipv6_zone.id),
            "ttl": 3600,
        }

        response = self.client.post(url, data=data, format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)


class AAAARecordAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot AAAARecord API."""

    model = AAAARecord
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
        "enabled": False,
    }
    brief_fields = [
        "name",
        "ip_address",
    ]

    @classmethod
    def setUpTestData(cls):
        dns_zone = _create_zone(name="example.com")

        active_status = Status.objects.get(name="Active")
        namespace = Namespace.objects.get(name="Global")
        Prefix.objects.create(prefix="2001:db8:abcd:12::/64", namespace=namespace, type="Pool", status=active_status)
        ip_addresses = (
            IPAddress.objects.create(address="2001:db8:abcd:12::1/128", namespace=namespace, status=active_status),
            IPAddress.objects.create(address="2001:db8:abcd:12::2/128", namespace=namespace, status=active_status),
        )

        # IPv4 Test Data
        cls.zone = DNSZone.objects.create(name="example_ipv4.com")
        Prefix.objects.create(prefix="10.0.0.0/24", namespace=namespace, type="Pool", status=active_status)
        cls.invalid_ipv4 = IPAddress.objects.create(address="10.0.0.1/32", namespace=namespace, status=active_status)

        AAAARecord.objects.create(name="example.com", ip_address=ip_addresses[0], zone=dns_zone)
        AAAARecord.objects.create(name="www.example.com", ip_address=ip_addresses[0], zone=dns_zone)
        AAAARecord.objects.create(name="site.example.com", ip_address=ip_addresses[0], zone=dns_zone)

        cls.create_data = [
            {
                "name": "example.com",
                "ip_address": ip_addresses[1].id,
                "zone": dns_zone.id,
            },
            {
                "name": "www.example.com",
                "ip_address": ip_addresses[1].id,
                "zone": dns_zone.id,
            },
            {
                "name": "site.example.com",
                "ip_address": ip_addresses[1].id,
                "zone": dns_zone.id,
            },
        ]

    def test_create_aaaarecord_with_invalid_ipv4_fails(self):
        """Attempt to create an AAAARecord using an IPv4 address should fail."""
        self.add_permissions("nautobot_dns_models.add_aaaarecord")

        url = reverse("plugins-api:nautobot_dns_models-api:aaaarecord-list")
        data = {
            "name": "invalid.example.com",
            "ip_address": str(self.invalid_ipv4.id),
            "zone": str(self.zone.id),
            "ttl": 3600,
        }

        response = self.client.post(url, data=data, format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)


class CNAMERecordAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot CNAMERecord API."""

    model = CNAMERecord
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
        "enabled": False,
    }
    brief_fields = [
        "name",
        "alias",
    ]

    @classmethod
    def setUpTestData(cls):
        dns_zone = _create_zone(name="example.com")

        CNAMERecord.objects.create(name="www", alias="www.example.com", zone=dns_zone)
        CNAMERecord.objects.create(name="site", alias="site.example.com", zone=dns_zone)
        CNAMERecord.objects.create(name="blog", alias="blog.example.com", zone=dns_zone)

        cls.create_data = [
            {
                "name": "test01",
                "alias": "test01.example.com",
                "zone": dns_zone.id,
            },
            {
                "name": "test02",
                "alias": "test02.example.com",
                "zone": dns_zone.id,
            },
            {
                "name": "test03",
                "alias": "test03.example.com",
                "zone": dns_zone.id,
            },
        ]


class MXRecordAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot MXRecord API."""

    model = MXRecord
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
        "enabled": False,
    }
    brief_fields = [
        "name",
        "mail_server",
    ]

    @classmethod
    def setUpTestData(cls):
        dns_zone = _create_zone(name="example.com")

        MXRecord.objects.create(name="mail", mail_server="mail.example.com", zone=dns_zone)
        MXRecord.objects.create(name="mail2", mail_server="mail2.example.com", zone=dns_zone)
        MXRecord.objects.create(name="mail3", mail_server="mail3.example.com", zone=dns_zone)

        cls.create_data = [
            {
                "name": "mail4",
                "mail_server": "mail4.example.com",
                "zone": dns_zone.id,
            },
            {
                "name": "mail5",
                "mail_server": "mail5.example.com",
                "zone": dns_zone.id,
            },
            {
                "name": "mail6",
                "mail_server": "mail6.example.com",
                "zone": dns_zone.id,
            },
        ]


class TXTRecordAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot TXTRecord API."""

    model = TXTRecord
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
        "enabled": False,
    }
    brief_fields = [
        "name",
        "text",
    ]

    @classmethod
    def setUpTestData(cls):
        dns_zone = _create_zone(name="example.com")
        cls.dns_zone = dns_zone

        TXTRecord.objects.create(name="txt", text="spf-record-01", zone=dns_zone)
        TXTRecord.objects.create(name="txt2", text="spf-record-02", zone=dns_zone)
        TXTRecord.objects.create(name="txt3", text="spf-record-03", zone=dns_zone)

        cls.create_data = [
            {
                "name": "txt4",
                "text": "spf-record-04",
                "zone": dns_zone.id,
            },
            {
                "name": "txt5",
                "text": "spf-record-05",
                "zone": dns_zone.id,
            },
            {
                # A 2048-bit DKIM key: exercises the full API create path with a value that exceeds
                # the former 256-character limit (RFC 1035 §3.3.14).
                "name": "txt6",
                "text": "v=DKIM1; k=rsa; p=" + "A" * 582,
                "zone": dns_zone.id,
            },
        ]

    def _post_txt(self, name, text):
        """POST a TXT record with the given text content."""
        self.add_permissions("nautobot_dns_models.add_txtrecord")
        self.add_permissions("nautobot_dns_models.view_dnszone")
        url = reverse("plugins-api:nautobot_dns_models-api:txtrecord-list")
        return self.client.post(
            url,
            data={"name": name, "text": text, "zone": self.dns_zone.id},
            format="json",
            **self.header,
        )

    def test_api_accepts_explicit_quoted_multi_string(self):
        """Presentation-format character-strings are accepted through the API (RFC 1035 §5.1)."""
        response = self._post_txt("spf", '"v=spf1 include:_spf.example.com" "~all"')
        self.assertHttpStatus(response, status.HTTP_201_CREATED)

    def test_api_rejects_character_string_above_255_octets(self):
        """Per-character-string limit from RFC 1035 §3.3 is enforced through the API."""
        response = self._post_txt("too-long", '"' + "a" * 300 + '"')
        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)
        self.assertIn("text", response.data)

    def test_api_does_not_expose_the_uniqueness_digest(self):
        """`_text_hash` is an internal column and must stay out of the REST API."""
        self.add_permissions("nautobot_dns_models.view_txtrecord")
        url = reverse("plugins-api:nautobot_dns_models-api:txtrecord-list")
        response = self.client.get(url, **self.header)
        self.assertHttpStatus(response, status.HTTP_200_OK)
        self.assertNotIn("_text_hash", response.data["results"][0])


class PTRRecordAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot PTRRecord API."""

    model = PTRRecord
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
        "enabled": False,
    }
    brief_fields = [
        "name",
        "ptrdname",
    ]

    @classmethod
    def setUpTestData(cls):
        dns_zone = _create_zone(name="example.com")
        reverse_zone = _create_zone(name="0.0.10.in-addr.arpa")
        status_active = Status.objects.get(name="Active")
        namespace = Namespace.objects.get(name="Global")
        Prefix.objects.create(prefix="10.0.0.0/24", namespace=namespace, type="Pool", status=status_active)
        ip_address = IPAddress.objects.create(address="10.0.0.1/32", namespace=namespace, status=status_active)

        PTRRecord.objects.create(name="ptr-record-01", ptrdname="ptr-01", zone=dns_zone)
        PTRRecord.objects.create(name="ptr-record-02", ptrdname="ptr-02", zone=dns_zone)
        PTRRecord.objects.create(name="ptr-record-03", ptrdname="ptr-03", zone=dns_zone)

        cls.create_data = [
            {
                "name": "ptr-record-04",
                "ptrdname": "ptr-04",
                "zone": dns_zone.id,
            },
            {
                "name": "ptr-record-05",
                "ptrdname": "ptr-05",
                "zone": dns_zone.id,
                "ip_address": None,
            },
            {
                "name": "1",
                "ptrdname": "host1.example.com",
                "zone": reverse_zone.id,
                "ip_address": ip_address.id,
            },
        ]


class SRVRecordAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot SRVRecord API."""

    model = SRVRecord
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {
        "description": "Example bulk description",
        "enabled": False,
    }
    brief_fields = [
        "name",
        "target",
    ]

    @classmethod
    def setUpTestData(cls):
        zone = DNSZone.objects.create(name="example.com")
        SRVRecord.objects.create(
            name="_sip._tcp.example.com", priority=10, weight=5, port=5060, target="sip.example.com", zone=zone
        )
        SRVRecord.objects.create(
            name="_ldap._tcp.example.com", priority=20, weight=10, port=389, target="ldap.example.com", zone=zone
        )
        SRVRecord.objects.create(
            name="_xmpp._tcp.example.com", priority=30, weight=15, port=5222, target="xmpp.example.com", zone=zone
        )

        cls.create_data = [
            {
                "name": "_smtp._tcp.example.com",
                "priority": 40,
                "weight": 20,
                "port": 25,
                "target": "smtp.example.com",
                "zone": zone.id,
            },
            {
                "name": "_imap._tcp.example.com",
                "priority": 50,
                "weight": 25,
                "port": 143,
                "target": "imap.example.com",
                "zone": zone.id,
            },
            {
                "name": "_pop3._tcp.example.com",
                "priority": 60,
                "weight": 30,
                "port": 110,
                "target": "pop3.example.com",
                "zone": zone.id,
            },
        ]


class CNAMEExclusivityAPITestCase(APIViewTestCases.APIViewTestCase):
    """API tests for RFC 1912 §2.4 CNAME exclusivity."""

    model = CNAMERecord  # Not used directly but required by base
    view_namespace = "plugins-api:nautobot_dns_models"
    brief_fields = ["name", "alias"]

    @classmethod
    def setUpTestData(cls):
        cls.zone = _create_zone(name="example.com")
        active_status = Status.objects.get(name="Active")
        namespace = Namespace.objects.get(name="Global")
        Prefix.objects.create(prefix="10.22.0.0/24", namespace=namespace, type="Pool", status=active_status)
        cls.ip = IPAddress.objects.create(address="10.22.0.1/32", namespace=namespace, status=active_status)
        # Seed some CNAMEs for base APIViewTestCases
        CNAMERecord.objects.create(name="alpha", alias="alpha.example.com", zone=cls.zone)
        CNAMERecord.objects.create(name="beta", alias="beta.example.com", zone=cls.zone)
        CNAMERecord.objects.create(name="gamma", alias="gamma.example.com", zone=cls.zone)
        cls.create_data = [
            {"name": "delta", "alias": "delta.example.com", "zone": cls.zone.id},
            {"name": "epsilon", "alias": "epsilon.example.com", "zone": cls.zone.id},
            {"name": "zeta", "alias": "zeta.example.com", "zone": cls.zone.id},
        ]

    def test_post_cname_fails_when_arecord_exists(self):
        self.add_permissions("nautobot_dns_models.add_arecord")
        self.add_permissions("nautobot_dns_models.add_cnamerecord")

        # Pre-create A (ip_address field)
        ARecord.objects.create(name="conflict", ip_address=self.ip, zone=self.zone)

        url = reverse("plugins-api:nautobot_dns_models-api:cnamerecord-list")
        data = {"name": "conflict", "alias": "target.example.com", "zone": self.zone.id}
        response = self.client.post(url, data=data, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)

    def test_post_arecord_fails_when_cname_exists(self):
        self.add_permissions("nautobot_dns_models.add_arecord")
        self.add_permissions("nautobot_dns_models.add_cnamerecord")

        # Pre-create CNAME
        CNAMERecord.objects.create(name="conflict2", alias="target.example.com", zone=self.zone)

        url = reverse("plugins-api:nautobot_dns_models-api:arecord-list")
        data = {"name": "conflict2", "ip_address": self.ip.id, "zone": self.zone.id}
        response = self.client.post(url, data=data, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)

    def test_cname_zone_qualified_allowed(self):
        """A(name="host") does NOT block CNAME(name="host.zone")."""
        self.add_permissions("nautobot_dns_models.add_arecord")
        self.add_permissions("nautobot_dns_models.add_cnamerecord")
        self.add_permissions("nautobot_dns_models.view_dnszone")

        ARecord.objects.create(name="api", ip_address=self.ip, zone=self.zone)
        url = reverse("plugins-api:nautobot_dns_models-api:cnamerecord-list")
        data = {"name": f"api.{self.zone.name}", "alias": "x.example.com", "zone": self.zone.id}
        response = self.client.post(url, data=data, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_201_CREATED)

    def test_cname_trailing_dot_zone_qualified_allowed(self):
        """A(name="host") does NOT block CNAME(name="host.zone.") (dot dropped, zone suffix preserved)."""
        self.add_permissions("nautobot_dns_models.add_arecord")
        self.add_permissions("nautobot_dns_models.add_cnamerecord")
        self.add_permissions("nautobot_dns_models.view_dnszone")

        ARecord.objects.create(name="dotapi", ip_address=self.ip, zone=self.zone)
        url = reverse("plugins-api:nautobot_dns_models-api:cnamerecord-list")
        data = {"name": f"dotapi.{self.zone.name}.", "alias": "x.example.com", "zone": self.zone.id}
        response = self.client.post(url, data=data, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_201_CREATED)

    def test_arecord_zone_qualified_allowed(self):
        """CNAME(name="host") does NOT block A(name="host.zone")."""
        self.add_permissions("nautobot_dns_models.add_arecord")
        self.add_permissions("nautobot_dns_models.add_cnamerecord")
        self.add_permissions("nautobot_dns_models.view_dnszone")
        self.add_permissions("ipam.view_ipaddress")

        CNAMERecord.objects.create(name="reverseapi", alias="x.example.com", zone=self.zone)
        url = reverse("plugins-api:nautobot_dns_models-api:arecord-list")
        data = {"name": f"reverseapi.{self.zone.name}", "ip_address": self.ip.id, "zone": self.zone.id}
        response = self.client.post(url, data=data, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_201_CREATED)

    @override_config(nautobot_dns_models__CNAME_RESTRICTION_ENABLED=False)
    def test_opt_out_allows_coexistence(self):
        self.add_permissions("nautobot_dns_models.add_arecord")
        self.add_permissions("nautobot_dns_models.add_cnamerecord")
        self.add_permissions("nautobot_dns_models.view_dnszone")
        self.add_permissions("ipam.view_ipaddress")

        # Create A
        url_a = reverse("plugins-api:nautobot_dns_models-api:arecord-list")
        data_a = {"name": "opt", "ip_address": self.ip.id, "zone": self.zone.id}
        response = self.client.post(url_a, data=data_a, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_201_CREATED)

        # Create CNAME with same name
        url_c = reverse("plugins-api:nautobot_dns_models-api:cnamerecord-list")
        data_c = {"name": "opt", "alias": "opt.example.com", "zone": self.zone.id}
        response = self.client.post(url_c, data=data_c, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_201_CREATED)


class CatalogMembershipAPITestCase(APITestCase):
    """Tests adding zones to and removing them from a catalog zone through the zone endpoint."""

    @classmethod
    def setUpTestData(cls):
        cls.catalog_zone = _create_zone("catalog.example", type=DNSZoneTypeChoices.TYPE_CATALOG)
        cls.zone = _create_zone("member.example")

    def _zone_url(self, zone):
        return reverse("plugins-api:nautobot_dns_models-api:dnszone-detail", kwargs={"pk": zone.pk})

    def test_get_reports_the_catalog_zone_and_member_label(self):
        """The API returns a member zone's catalog zone and member label."""
        self.add_permissions("nautobot_dns_models.view_dnszone")
        self.zone.catalog_zone = self.catalog_zone
        self.zone.validated_save()

        response = self.client.get(self._zone_url(self.zone), **self.header)

        self.assertHttpStatus(response, status.HTTP_200_OK)
        self.assertEqual(response.data["catalog_zone"]["id"], self.catalog_zone.pk)
        self.assertEqual(response.data["member_label"], self.zone.member_label)

    def test_patch_adds_a_zone_to_a_catalog_and_removes_it(self):
        """Setting and clearing the catalog zone adds the zone to the catalog and removes it."""
        self.add_permissions("nautobot_dns_models.view_dnszone", "nautobot_dns_models.change_dnszone")

        response = self.client.patch(
            self._zone_url(self.zone), {"catalog_zone": str(self.catalog_zone.pk)}, format="json", **self.header
        )
        self.assertHttpStatus(response, status.HTTP_200_OK)
        self.assertTrue(PTRRecord.objects.filter(zone=self.catalog_zone, ptrdname="member.example").exists())

        response = self.client.patch(self._zone_url(self.zone), {"catalog_zone": None}, format="json", **self.header)
        self.assertHttpStatus(response, status.HTTP_200_OK)
        self.assertEqual(response.data["member_label"], "")
        self.assertFalse(PTRRecord.objects.filter(zone=self.catalog_zone).exists())

    def test_a_submitted_member_label_is_kept(self):
        """A member label submitted with the catalog zone is the one the zone is published under."""
        self.add_permissions("nautobot_dns_models.view_dnszone", "nautobot_dns_models.change_dnszone")

        response = self.client.patch(
            self._zone_url(self.zone),
            {"catalog_zone": str(self.catalog_zone.pk), "member_label": "chosen"},
            format="json",
            **self.header,
        )

        self.assertHttpStatus(response, status.HTTP_200_OK)
        self.assertEqual(response.data["member_label"], "chosen")
        self.assertTrue(PTRRecord.objects.filter(zone=self.catalog_zone, name="chosen.zones").exists())

    def test_patching_a_members_label_republishes_it(self):
        """A new label on a member moves its PTR record to the new label."""
        self.add_permissions("nautobot_dns_models.view_dnszone", "nautobot_dns_models.change_dnszone")
        self.zone.catalog_zone = self.catalog_zone
        self.zone.validated_save()

        response = self.client.patch(self._zone_url(self.zone), {"member_label": "reset"}, format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_200_OK)
        self.assertEqual(
            set(PTRRecord.objects.filter(zone=self.catalog_zone).values_list("name", flat=True)), {"reset.zones"}
        )

    def test_a_label_already_in_the_catalog_is_refused(self):
        """A label another member uses, in any letter case, is refused with a 400 on `member_label`."""
        self.add_permissions("nautobot_dns_models.view_dnszone", "nautobot_dns_models.change_dnszone")
        _create_zone("first.example", catalog_zone=self.catalog_zone, member_label="shared")

        response = self.client.patch(
            self._zone_url(self.zone),
            {"catalog_zone": str(self.catalog_zone.pk), "member_label": "SHARED"},
            format="json",
            **self.header,
        )

        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["member_label"], ["This label is already used by another member of the catalog zone."]
        )

    def test_patch_cannot_add_a_zone_to_a_catalog_zone_in_a_different_view(self):
        """Adding a zone to a catalog zone in a different view is refused with a 400."""
        self.add_permissions("nautobot_dns_models.view_dnszone", "nautobot_dns_models.change_dnszone")
        other_zone = _create_zone("other.example", dns_view=DNSView.objects.create(name="Other"))

        response = self.client.patch(
            self._zone_url(other_zone), {"catalog_zone": str(self.catalog_zone.pk)}, format="json", **self.header
        )

        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["catalog_zone"], ["The catalog zone must be in the same view as this zone."])

    def test_adding_a_zone_to_a_catalog_needs_no_change_permission_on_the_catalog_zone(self):
        """A user who can change the zone and view the catalog zone can add the zone to the catalog."""
        self.add_permissions("nautobot_dns_models.view_dnszone")
        self.add_permissions("nautobot_dns_models.change_dnszone", constraints={"pk": str(self.zone.pk)})

        response = self.client.patch(
            self._zone_url(self.zone), {"catalog_zone": str(self.catalog_zone.pk)}, format="json", **self.header
        )

        self.assertHttpStatus(response, status.HTTP_200_OK)
        self.assertTrue(PTRRecord.objects.filter(zone=self.catalog_zone, ptrdname="member.example").exists())

    def test_post_creates_a_member(self):
        """Creating a zone with a catalog zone adds it to the catalog and publishes its PTR record."""
        self.add_permissions("nautobot_dns_models.add_dnszone", "nautobot_dns_models.view_dnszone")

        response = self.client.post(
            reverse("plugins-api:nautobot_dns_models-api:dnszone-list"),
            {
                "name": "new.example",
                "filename": "new.example.zone",
                "soa_mname": "ns1.new.example",
                "soa_rname": "admin@new.example",
                "catalog_zone": str(self.catalog_zone.pk),
            },
            format="json",
            **self.header,
        )

        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        self.assertTrue(PTRRecord.objects.filter(zone=self.catalog_zone, ptrdname="new.example").exists())

    def test_csv_import_gives_each_member_its_own_label(self):
        """CSV import of several member zones gives each its own label and PTR record.

        Labels are assigned in `save()`, so an import path that skipped it would leave them blank.
        """
        self.add_permissions("nautobot_dns_models.add_dnszone", "nautobot_dns_models.view_dnszone")
        csv_data = "\n".join(
            [
                "name,filename,soa_mname,soa_rname,catalog_zone",
                f"first.example,first.zone,ns1.first.example,admin@first.example,{self.catalog_zone.pk}",
                f"second.example,second.zone,ns1.second.example,admin@second.example,{self.catalog_zone.pk}",
            ]
        )

        response = self.client.post(
            reverse("plugins-api:nautobot_dns_models-api:dnszone-list"),
            csv_data,
            content_type="text/csv",
            **self.header,
        )

        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        labels = set(DNSZone.objects.filter(catalog_zone=self.catalog_zone).values_list("member_label", flat=True))
        self.assertEqual(len(labels), 2)
        self.assertEqual(PTRRecord.objects.filter(zone=self.catalog_zone).count(), 2)

    def test_the_member_pickers_query_lists_only_zones_the_user_can_change(self):
        """The query the add-member zone picker sends returns only the zones the requesting user may change."""
        _create_zone("other.example")
        self.add_permissions("nautobot_dns_models.view_dnszone")
        self.add_permissions("nautobot_dns_models.change_dnszone", constraints={"pk": str(self.zone.pk)})

        response = self.client.get(
            reverse("plugins-api:nautobot_dns_models-api:dnszone-list"),
            {
                "dns_view": self.catalog_zone.dns_view_id,
                "is_catalog_member": "False",
                "type__n": DNSZoneTypeChoices.TYPE_CATALOG,
                "can_change": "True",
            },
            **self.header,
        )

        self.assertHttpStatus(response, status.HTTP_200_OK)
        self.assertEqual([result["id"] for result in response.data["results"]], [str(self.zone.pk)])


class DNSForwarderAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot DNSForwarder API."""

    model = DNSForwarder
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {"description": "Example bulk description"}

    @classmethod
    def setUpTestData(cls):
        active_status = Status.objects.get(name="Active")
        namespace = Namespace.objects.get(name="Global")
        Prefix.objects.create(prefix="192.0.2.0/24", namespace=namespace, type="Pool", status=active_status)
        ip_address = IPAddress.objects.create(address="192.0.2.53/32", namespace=namespace, status=active_status)
        DNSForwarder.objects.create(name="Corp resolver", ip_address=ip_address)
        DNSForwarder.objects.create(name="Quad9", address="9.9.9.9")
        DNSForwarder.objects.create(name="Cloudflare", address="1.1.1.1")

        cls.create_data = [
            {"name": "Google", "address": "8.8.8.8"},
            {"name": "Google IPv6", "address": "2001:4860:4860::8888", "port": 853},
            {"name": "Lab", "address": "192.0.2.10", "description": "Lab resolver"},
        ]

    def test_effective_address_comes_from_either_source(self):
        self.add_permissions("nautobot_dns_models.view_dnsforwarder")
        url = reverse("plugins-api:nautobot_dns_models-api:dnsforwarder-list")

        response = self.client.get(url, {"name": ["Corp resolver", "Quad9"]}, **self.header)

        self.assertHttpStatus(response, status.HTTP_200_OK)
        addresses = {result["name"]: result["effective_address"] for result in response.data["results"]}
        self.assertEqual(addresses, {"Corp resolver": "192.0.2.53", "Quad9": "9.9.9.9"})

    def test_rejects_both_address_sources(self):
        self.add_permissions("nautobot_dns_models.add_dnsforwarder", "ipam.view_ipaddress")
        url = reverse("plugins-api:nautobot_dns_models-api:dnsforwarder-list")
        data = {
            "name": "Both",
            "ip_address": DNSForwarder.objects.get(name="Corp resolver").ip_address.pk,
            "address": "192.0.2.99",
        }

        response = self.client.post(url, data=data, format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_400_BAD_REQUEST)

    def test_create_from_an_ipam_ip_address_with_a_null_address(self):
        """`address: null` alongside `ip_address` is accepted; DRF itself rejects `""` as blank."""
        self.add_permissions("nautobot_dns_models.add_dnsforwarder", "ipam.view_ipaddress")
        ip_address = IPAddress.objects.create(
            address="192.0.2.54/32",
            namespace=Namespace.objects.get(name="Global"),
            status=Status.objects.get(name="Active"),
        )
        url = reverse("plugins-api:nautobot_dns_models-api:dnsforwarder-list")
        data = {"name": "Second resolver", "ip_address": ip_address.pk, "address": None}

        response = self.client.post(url, data=data, format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        self.assertIsNone(DNSForwarder.objects.get(pk=response.data["id"]).address)


class DNSForwardingRuleAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot DNSForwardingRule API."""

    model = DNSForwardingRule
    view_namespace = "plugins-api:nautobot_dns_models"
    bulk_update_data = {"description": "Example bulk description"}

    @classmethod
    def setUpTestData(cls):
        dns_view = DNSView.objects.get(name="Default")
        for name in ("corp.example.com", "lab.example.com", "."):
            DNSForwardingRule.objects.create(name=name, dns_view=dns_view)

        cls.create_data = [
            {"name": "a.example.org", "dns_view": dns_view.pk},
            {"name": "b.example.org", "dns_view": dns_view.pk, "description": "B"},
            {"name": "c.example.org", "dns_view": dns_view.pk},
        ]

    def test_forwarders_are_read_only_on_the_rule(self):
        """Forwarders are assigned through the assignment endpoint; DRF makes a through-model M2M read-only."""
        self.add_permissions(
            "nautobot_dns_models.add_dnsforwardingrule",
            "nautobot_dns_models.view_dnsview",
            "nautobot_dns_models.view_dnsforwarder",
        )
        forwarder = DNSForwarder.objects.create(name="Quad9", address="9.9.9.9")
        url = reverse("plugins-api:nautobot_dns_models-api:dnsforwardingrule-list")
        data = {
            "name": "d.example.org",
            "dns_view": DNSView.objects.get(name="Default").pk,
            "forwarders": [forwarder.pk],
        }

        response = self.client.post(url, data=data, format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        self.assertFalse(DNSForwardingRule.objects.get(pk=response.data["id"]).forwarders.exists())


class DNSForwardingRuleForwarderAssignmentAPITestCase(APIViewTestCases.APIViewTestCase):
    """Test the Nautobot DNSForwardingRuleForwarderAssignment API."""

    model = DNSForwardingRuleForwarderAssignment
    view_namespace = "plugins-api:nautobot_dns_models"
    brief_fields = ["forwarder", "forwarding_rule"]

    @classmethod
    def setUpTestData(cls):
        forwarders = [
            DNSForwarder.objects.create(name=f"Resolver {index}", address=f"192.0.2.{index}") for index in range(1, 4)
        ]
        rules = [DNSForwardingRule.objects.create(name=f"zone{index}.example.com") for index in range(1, 4)]
        DNSForwardingRuleForwarderAssignment.objects.create(forwarding_rule=rules[0], forwarder=forwarders[0])
        DNSForwardingRuleForwarderAssignment.objects.create(forwarding_rule=rules[0], forwarder=forwarders[1])
        DNSForwardingRuleForwarderAssignment.objects.create(forwarding_rule=rules[2], forwarder=forwarders[1])

        cls.create_data = [
            {"forwarding_rule": rules[1].pk, "forwarder": forwarders[0].pk},
            {"forwarding_rule": rules[1].pk, "forwarder": forwarders[2].pk},
            {"forwarding_rule": rules[2].pk, "forwarder": forwarders[2].pk},
        ]

    def test_assignment_changes_are_change_logged(self):
        self.add_permissions(
            "nautobot_dns_models.add_dnsforwardingruleforwarderassignment",
            "nautobot_dns_models.view_dnsforwardingrule",
            "nautobot_dns_models.view_dnsforwarder",
        )
        url = reverse("plugins-api:nautobot_dns_models-api:dnsforwardingruleforwarderassignment-list")

        response = self.client.post(url, data=self.create_data[0], format="json", **self.header)

        self.assertHttpStatus(response, status.HTTP_201_CREATED)
        self.assertTrue(
            ObjectChange.objects.filter(
                changed_object_type=ContentType.objects.get_for_model(DNSForwardingRuleForwarderAssignment),
                changed_object_id=response.data["id"],
            ).exists()
        )
