"""Filtering for nautobot_dns_models."""

import uuid

import django_filters
from django.db.models import CharField, F, Q, Value
from django.db.models.functions import Coalesce, Concat
from nautobot.apps.filters import (
    NautobotFilterSet,
    RelatedMembershipBooleanFilter,
    SearchFilter,
    TenancyModelFilterSetMixin,
)
from nautobot.core.filters import MultiValueCharFilter, NaturalKeyOrPKMultipleChoiceFilter
from netaddr import IPAddress as NetIPAddress

from nautobot_dns_models import models
from nautobot_dns_models.choices import DNSZoneTypeChoices

EXPIRATION_DATE_INPUT_FORMATS = ("%Y-%m-%d",)


class DNSViewFilterSet(NautobotFilterSet):
    """Filter for DNSView."""

    q = SearchFilter(
        filter_predicates={
            "name": "icontains",
        }
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.DNSView
        fields = "__all__"


class DNSViewPrefixAssignmentFilterSet(NautobotFilterSet):
    """Filter for DNSViewPrefixAssignment."""

    q = SearchFilter(
        filter_predicates={
            "dns_view__name": "icontains",
        }
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.DNSViewPrefixAssignment
        fields = "__all__"


class DNSRegistrarFilterSet(NautobotFilterSet):
    """Filter for DNSRegistrar."""

    portal_url = MultiValueCharFilter(lookup_expr="icontains")
    account_number = MultiValueCharFilter(lookup_expr="icontains")

    q = SearchFilter(
        filter_predicates={
            "name": "icontains",
            "portal_url": "icontains",
            "account_number": "icontains",
        }
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.DNSRegistrar
        fields = "__all__"


class DNSRegistrationFilterSet(NautobotFilterSet):
    """Filter for DNSRegistration."""

    expiration_date__lte = django_filters.DateFilter(
        field_name="expiration_date",
        lookup_expr="lte",
        input_formats=EXPIRATION_DATE_INPUT_FORMATS,
    )
    expiration_date__gte = django_filters.DateFilter(
        field_name="expiration_date",
        lookup_expr="gte",
        input_formats=EXPIRATION_DATE_INPUT_FORMATS,
    )

    q = SearchFilter(
        filter_predicates={
            "dns_registrar__name": "icontains",
            "dns_zone__name": "icontains",
            "status__name": "icontains",
        }
    )

    dns_zone = NaturalKeyOrPKMultipleChoiceFilter(
        queryset=models.DNSZone.objects.all(),
        query_params={"type__n": DNSZoneTypeChoices.TYPE_CATALOG},
        to_field_name="name",
        label="Zone (name or ID)",
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.DNSRegistration
        fields = "__all__"


class DNSZoneFilterSet(TenancyModelFilterSetMixin, NautobotFilterSet):
    """Filter for DNSZone."""

    q = SearchFilter(
        filter_predicates={
            "name": "icontains",
            "filename": "icontains",
            "soa_mname": "icontains",
            "soa_rname": "icontains",
        }
    )
    parent = NaturalKeyOrPKMultipleChoiceFilter(
        queryset=models.DNSZone.objects.all(),
        to_field_name="name",
        label="Parent zone (name or ID)",
    )
    has_parent = RelatedMembershipBooleanFilter(field_name="parent", label="Has parent zone")
    has_children = RelatedMembershipBooleanFilter(field_name="children", label="Has child zones")
    catalog_zone = NaturalKeyOrPKMultipleChoiceFilter(
        queryset=models.DNSZone.objects.all(),
        query_params={"type": DNSZoneTypeChoices.TYPE_CATALOG},
        to_field_name="name",
        label="Catalog zone (name or ID)",
    )
    is_catalog_member = RelatedMembershipBooleanFilter(
        field_name="catalog_zone",
        label="Is a catalog member",
    )
    has_members = RelatedMembershipBooleanFilter(
        field_name="members",
        label="Has members",
    )
    can_change = django_filters.BooleanFilter(method="_can_change", label="User can change this zone")

    class Meta:
        """Meta attributes for filter."""

        model = models.DNSZone
        fields = "__all__"

    def _can_change(self, queryset, name, value):  # pylint: disable=unused-argument
        """Keep the zones the requesting user may change, or with `False` those they may not."""
        user = getattr(self.request, "user", None)
        if user is None:
            return queryset.none() if value else queryset

        changeable = queryset.restrict(user, "change")
        if value:
            return changeable

        return queryset.exclude(pk__in=changeable.values("pk"))


class DNSDelegationFilterSet(NautobotFilterSet):
    """Filter for DNSDelegation."""

    q = SearchFilter(
        filter_predicates={
            "name": "icontains",
            "zone__name": "icontains",
            "description": "icontains",
        }
    )
    zone = NaturalKeyOrPKMultipleChoiceFilter(
        queryset=models.DNSZone.objects.all(),
        to_field_name="name",
        label="Zone (name or ID)",
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.DNSDelegation
        fields = "__all__"


# pylint: disable=nb-no-model-found, nb-warn-dunder-filter-field
class DNSRecordFilterSet(NautobotFilterSet):
    """Base filter for all DNSRecord models, with support for effective TTL."""

    zone = NaturalKeyOrPKMultipleChoiceFilter(
        queryset=models.DNSZone.objects.all(),
        to_field_name="name",
        label="Zone (name or ID)",
    )

    ttl = django_filters.NumberFilter(method="filter_ttl", label="TTL")
    ttl__ne = django_filters.NumberFilter(method="filter_ttl_ne")
    ttl__gte = django_filters.NumberFilter(method="filter_ttl", lookup_expr="gte")
    ttl__lte = django_filters.NumberFilter(method="filter_ttl", lookup_expr="lte")
    ttl__gt = django_filters.NumberFilter(method="filter_ttl", lookup_expr="gt")
    ttl__lt = django_filters.NumberFilter(method="filter_ttl", lookup_expr="lt")

    def filter_ttl(self, queryset, name, value):
        """Filter by effective TTL (use record's TTL if set, otherwise zone's TTL)."""
        queryset = queryset.annotate(effective_ttl=Coalesce(F("_ttl"), F("zone__ttl")))
        lookup = name.split("__")[-1] if "__" in name else "exact"
        return queryset.filter(**{f"effective_ttl__{lookup}": value})

    def filter_ttl_ne(self, queryset, name, value):  # pylint: disable=unused-argument
        """Exclude effective TTL equal to value."""
        queryset = queryset.annotate(effective_ttl=Coalesce(F("_ttl"), F("zone__ttl")))
        return queryset.exclude(effective_ttl=value)


class NSRecordFilterSet(DNSRecordFilterSet):
    """Filter for NSRecord."""

    q = SearchFilter(
        filter_predicates={
            "name": "icontains",
            "zone__name": "icontains",
            "server": "icontains",
        }
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.NSRecord
        fields = "__all__"


def ip_address_preprocessor(value):
    """Validate IP address input."""
    try:
        NetIPAddress(value)
    except Exception as error:
        raise ValueError("Invalid IP address") from error
    return value


def search_address_record(queryset, name, value, extra_query=None):  # pylint: disable=unused-argument
    """Search A/AAAA/PTR records by name, zone, full FQDN, or IP address."""
    queryset = queryset.annotate(
        fqdn=Concat("name", Value("."), "zone__name", output_field=CharField()),
    )
    query = Q(name__icontains=value) | Q(zone__name__icontains=value) | Q(fqdn__icontains=value)
    if extra_query is not None:
        query |= extra_query

    try:
        uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        pass
    else:
        query |= Q(id=value)

    try:
        ip_value = ip_address_preprocessor(value)
    except ValueError:
        pass
    else:
        query |= Q(ip_address__host__net_host=ip_value)

    return queryset.filter(query).distinct()


def search_ptr_record(queryset, name, value):
    """Search PTR records by name, zone, full FQDN, PTRDNAME, or IP address."""
    return search_address_record(queryset, name, value, extra_query=Q(ptrdname__icontains=value))


class ARecordFilterSet(DNSRecordFilterSet):
    """Filter for ARecord."""

    q = django_filters.CharFilter(method=search_address_record, label="Search")

    class Meta:
        """Meta attributes for filter."""

        model = models.ARecord
        fields = "__all__"


class AAAARecordFilterSet(DNSRecordFilterSet):
    """Filter for AAAARecord."""

    q = django_filters.CharFilter(method=search_address_record, label="Search")

    class Meta:
        """Meta attributes for filter."""

        model = models.AAAARecord
        fields = "__all__"


class CNAMERecordFilterSet(DNSRecordFilterSet):
    """Filter for CNAMERecord."""

    q = SearchFilter(
        filter_predicates={
            "name": "icontains",
            "zone__name": "icontains",
            "alias": "icontains",
        }
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.CNAMERecord
        fields = "__all__"


class MXRecordFilterSet(DNSRecordFilterSet):
    """Filter for MXRecord."""

    q = SearchFilter(
        filter_predicates={
            "name": "icontains",
            "zone__name": "icontains",
            "mail_server": "icontains",
        }
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.MXRecord
        fields = "__all__"


class TXTRecordFilterSet(DNSRecordFilterSet):
    """Filter for TXTRecord."""

    q = SearchFilter(
        filter_predicates={
            "name": "icontains",
            "zone__name": "icontains",
            "text": "icontains",
        }
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.TXTRecord
        fields = "__all__"


class PTRRecordFilterSet(DNSRecordFilterSet):
    """Filter for PTRRecord."""

    q = django_filters.CharFilter(method=search_ptr_record, label="Search")

    class Meta:
        """Meta attributes for filter."""

        model = models.PTRRecord
        fields = "__all__"


class SRVRecordFilterSet(DNSRecordFilterSet):
    """Filter for SRVRecord."""

    q = SearchFilter(
        filter_predicates={
            "name": "icontains",
            "zone__name": "icontains",
            "target": "icontains",
        }
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.SRVRecord
        fields = "__all__"


def search_forwarder(queryset, name, value):  # pylint: disable=unused-argument
    """Search forwarders by name, description, literal address, or IPAM IP address."""
    query = Q(name__icontains=value) | Q(description__icontains=value) | Q(address__icontains=value)

    try:
        ip_value = ip_address_preprocessor(value)
    except ValueError:
        pass
    else:
        query |= Q(ip_address__host__net_host=ip_value)

    return queryset.filter(query)


class DNSForwarderFilterSet(NautobotFilterSet):
    """Filter for DNSForwarder."""

    q = django_filters.CharFilter(method=search_forwarder, label="Search")
    forwarding_rules = NaturalKeyOrPKMultipleChoiceFilter(
        queryset=models.DNSForwardingRule.objects.all(),
        to_field_name="name",
        label="Forwarding rule (name or ID)",
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.DNSForwarder
        fields = "__all__"


class DNSForwardingRuleFilterSet(NautobotFilterSet):
    """Filter for DNSForwardingRule."""

    q = SearchFilter(
        filter_predicates={
            "name": "icontains",
            "description": "icontains",
        }
    )
    dns_view = NaturalKeyOrPKMultipleChoiceFilter(
        queryset=models.DNSView.objects.all(),
        to_field_name="name",
        label="View (name or ID)",
    )
    forwarders = NaturalKeyOrPKMultipleChoiceFilter(
        queryset=models.DNSForwarder.objects.all(),
        to_field_name="name",
        label="Forwarder (name or ID)",
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.DNSForwardingRule
        fields = "__all__"


class DNSForwardingRuleForwarderAssignmentFilterSet(NautobotFilterSet):
    """Filter for DNSForwardingRuleForwarderAssignment."""

    q = SearchFilter(
        filter_predicates={
            "forwarding_rule__name": "icontains",
            "forwarder__name": "icontains",
        }
    )

    class Meta:
        """Meta attributes for filter."""

        model = models.DNSForwardingRuleForwarderAssignment
        fields = "__all__"
