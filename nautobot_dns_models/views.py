"""DNS Plugin Views."""
# pylint: disable=too-many-lines

from functools import partial
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.html import format_html
from nautobot.apps import views
from nautobot.apps.forms import ConfirmationForm, restrict_form_fields
from nautobot.apps.ui import (
    ButtonColorChoices,
    DataTablePanel,
    KeyValueTablePanel,
    ObjectDetailContent,
    ObjectFieldsPanel,
    ObjectsTablePanel,
    SectionChoices,
    StatsPanel,
)
from nautobot.apps.views import get_obj_from_context
from nautobot.core.ui import object_detail

# Not re-exported through `nautobot.apps`, but this is the helper core's own bulk edit view and job
# use to resolve a selection: pk_list, "select all" with its filters, saved views, and permissions.
from nautobot.core.views.utils import get_bulk_queryset_from_view
from nautobot.ipam.tables import PrefixTable
from rest_framework.decorators import action

from nautobot_dns_models.api.serializers import (
    AAAARecordSerializer,
    ARecordSerializer,
    CNAMERecordSerializer,
    DNSDelegationSerializer,
    DNSForwarderSerializer,
    DNSForwardingRuleSerializer,
    DNSRegistrarSerializer,
    DNSRegistrationSerializer,
    DNSViewSerializer,
    DNSZoneSerializer,
    MXRecordSerializer,
    NSRecordSerializer,
    PTRRecordSerializer,
    SRVRecordSerializer,
    TXTRecordSerializer,
)
from nautobot_dns_models.choices import DNSZoneTypeChoices, NameServerRelationshipChoices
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
    DNSZoneFilterSet,
    MXRecordFilterSet,
    NSRecordFilterSet,
    PTRRecordFilterSet,
    SRVRecordFilterSet,
    TXTRecordFilterSet,
)
from nautobot_dns_models.forms import (
    AAAARecordBulkEditForm,
    AAAARecordFilterForm,
    AAAARecordForm,
    AddToCatalogForm,
    ARecordBulkEditForm,
    ARecordFilterForm,
    ARecordForm,
    CatalogMemberAddForm,
    CNAMERecordBulkEditForm,
    CNAMERecordFilterForm,
    CNAMERecordForm,
    DNSDelegationBulkEditForm,
    DNSDelegationFilterForm,
    DNSDelegationForm,
    DNSForwarderBulkEditForm,
    DNSForwarderFilterForm,
    DNSForwarderForm,
    DNSForwardingRuleBulkEditForm,
    DNSForwardingRuleFilterForm,
    DNSForwardingRuleForm,
    DNSRegistrarBulkEditForm,
    DNSRegistrarFilterForm,
    DNSRegistrarForm,
    DNSRegistrationBulkEditForm,
    DNSRegistrationFilterForm,
    DNSRegistrationForm,
    DNSViewBulkEditForm,
    DNSViewFilterForm,
    DNSViewForm,
    DNSZoneBulkEditForm,
    DNSZoneFilterForm,
    DNSZoneForm,
    MXRecordBulkEditForm,
    MXRecordFilterForm,
    MXRecordForm,
    NSRecordBulkEditForm,
    NSRecordFilterForm,
    NSRecordForm,
    PTRRecordBulkEditForm,
    PTRRecordFilterForm,
    PTRRecordForm,
    SRVRecordBulkEditForm,
    SRVRecordFilterForm,
    SRVRecordForm,
    TXTRecordBulkEditForm,
    TXTRecordFilterForm,
    TXTRecordForm,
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
    DNSZone,
    MXRecord,
    NSRecord,
    PTRRecord,
    SRVRecord,
    TXTRecord,
)
from nautobot_dns_models.tables import (
    AAAARecordTable,
    ARecordTable,
    CatalogMemberZoneTable,
    CNAMERecordTable,
    DNSDelegationTable,
    DNSForwarderTable,
    DNSForwardingRuleTable,
    DNSRegistrarTable,
    DNSRegistrationTable,
    DNSViewTable,
    DNSZoneTable,
    MXRecordTable,
    NSRecordTable,
    PTRRecordTable,
    SRVRecordTable,
    TXTRecordTable,
)

OBJECT_PERMISSION_SAVE_ERROR = "Object save failed due to object-level permissions violation"


class ZoneFieldsPanel(ObjectFieldsPanel):
    """The zone's own fields, minus the membership fields that cannot apply to it."""

    def get_data(self, context):
        """Drop the Catalog Zone field on a catalog zone, and the Member Label field on a zone in no catalog."""
        data = super().get_data(context)
        zone = get_obj_from_context(context)
        if zone.is_catalog_zone:
            data.pop("catalog_zone", None)
        if not zone.catalog_zone_id:
            data.pop("member_label", None)

        return data


class ZoneRecordsTablePanel(ObjectsTablePanel):
    """A table of one record type on the zone detail page, shown according to the zone's type."""

    def __init__(self, **kwargs):
        """Instantiate a zone-records panel.

        Keyword Args:
            system_managed (bool): Show this panel on catalog zones only, without write controls.
                Defaults to False, which shows it on zones whose type lets users manage records.
            **kwargs: Passed to `ObjectsTablePanel`.
        """
        self.system_managed = kwargs.pop("system_managed", False)
        table_class = kwargs.get("table_class") or self.table_class
        kwargs.setdefault("table_title", table_class.Meta.model._meta.verbose_name_plural)
        kwargs.setdefault("table_filter", "zone")
        kwargs.setdefault("max_display_count", 5)

        if self.system_managed:
            kwargs.setdefault("add_button_route", None)
            kwargs.setdefault("exclude_columns", ["zone", "actions", "comment"])
        else:
            kwargs.setdefault("exclude_columns", ["zone"])

        super().__init__(**kwargs)

    def should_render(self, context):
        """Render a user-managed panel where users manage records, or a system panel on a catalog."""
        if not super().should_render(context):
            return False

        zone = get_obj_from_context(context)
        if self.system_managed:
            return zone.is_catalog_zone

        return not zone.is_catalog_zone


class CatalogMemberZonesPanel(ObjectsTablePanel):
    """The member zones of a catalog zone, omitted on other zones."""

    def get_extra_context(self, context):
        """Label the Add button for adding a member rather than creating a zone."""
        return {**super().get_extra_context(context), "body_content_table_verbose_name": "Member Zone"}

    def should_render(self, context):
        """Render only for catalog zones."""
        if not super().should_render(context):
            return False

        zone = get_obj_from_context(context)
        return zone.is_catalog_zone

    def _get_table_add_url(self, context):
        """Point Add at the catalog's add-member action, which adds an existing zone rather than creating one."""
        catalog_zone = get_obj_from_context(context)
        # Offer Add only when the field would list some zone the user may change.
        candidates = (
            DNSZone.objects.restrict(context["request"].user, "change")
            .filter(dns_view_id=catalog_zone.dns_view_id, catalog_zone__isnull=True)
            .exclude(type=DNSZoneTypeChoices.TYPE_CATALOG)
        )
        if not candidates.exists():
            return None

        return_url = context.get("return_url", catalog_zone.get_absolute_url())
        add_member_url = reverse("plugins:nautobot_dns_models:dnszone_add_member", kwargs={"pk": catalog_zone.pk})
        return f"{add_member_url}?{urlencode({'return_url': return_url})}"


class ZoneRegistrationPanel(ObjectsTablePanel):
    """The zone's registrar row, omitted on catalog zones, which are not registered names."""

    def should_render(self, context):
        """Render only for zones that are not catalogs."""
        if not super().should_render(context):
            return False

        zone = get_obj_from_context(context)
        return not zone.is_catalog_zone


class RecordStatsPanel(StatsPanel):
    """Record counts for a zone that holds user-managed records."""

    def should_render(self, context):
        """Render only where the zone permits users to manage records."""
        if not super().should_render(context):
            return False

        zone = get_obj_from_context(context)
        return not zone.is_catalog_zone


class AddRecordButton(object_detail.Button):
    """An Add Records menu entry, offered only on zones whose type lets users manage records."""

    def __init__(self, *, record_model, **kwargs):
        """Bind the record type this entry creates."""
        self.record_model = record_model
        kwargs.setdefault("label", record_model._meta.verbose_name)
        super().__init__(**kwargs)

    def should_render(self, context):
        """Render only where the zone's type lets users manage records."""
        if not super().should_render(context):
            return False

        zone = get_obj_from_context(context)
        return not zone.is_catalog_zone


class AddRecordsDropdownButton(object_detail.DropdownButton):
    """The Add Records menu, hidden when the zone's type leaves it with nothing to offer."""

    def should_render(self, context):
        """Render only while at least one record type remains on offer."""
        if not super().should_render(context):
            return False

        # `DropdownButton` filters its children but still draws itself, even with none left.
        return any(child.should_render(context) for child in self.children)


class DNSViewUIViewSet(views.NautobotUIViewSet):
    """DNSView UI ViewSet."""

    form_class = DNSViewForm
    bulk_update_form_class = DNSViewBulkEditForm
    filterset_class = DNSViewFilterSet
    filterset_form_class = DNSViewFilterForm
    serializer_class = DNSViewSerializer
    lookup_field = "pk"
    queryset = DNSView.objects.all()
    table_class = DNSViewTable

    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
            ),
            ObjectsTablePanel(
                weight=100,
                section=SectionChoices.RIGHT_HALF,
                table_filter="dns_view",
                table_class=DNSZoneTable,
                table_title="Zones",
                include_columns=["name", "ttl", "filename", "soa_rname", "actions"],
            ),
            ObjectsTablePanel(
                weight=200,
                section=SectionChoices.RIGHT_HALF,
                table_filter="dns_views",
                related_field_name="nautobot_dns_models_dns_views",
                table_class=PrefixTable,
                table_title="Assigned Prefixes",
                include_columns=["prefix", "status", "location_count", "namespace"],
            ),
            ObjectsTablePanel(
                weight=300,
                section=SectionChoices.RIGHT_HALF,
                table_filter="dns_view",
                table_class=DNSForwardingRuleTable,
                table_title="Forwarding Rules",
                exclude_columns=["dns_view"],
                prefetch_related_fields=["forwarders"],
            ),
        ],
    )


class DNSRegistrarUIViewSet(views.NautobotUIViewSet):
    """DNSRegistrar UI ViewSet."""

    form_class = DNSRegistrarForm
    bulk_update_form_class = DNSRegistrarBulkEditForm
    filterset_class = DNSRegistrarFilterSet
    filterset_form_class = DNSRegistrarFilterForm
    serializer_class = DNSRegistrarSerializer
    lookup_field = "pk"
    queryset = DNSRegistrar.objects.all()
    table_class = DNSRegistrarTable

    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
            ),
            ObjectsTablePanel(
                weight=100,
                section=SectionChoices.RIGHT_HALF,
                table_filter="dns_registrar",
                table_class=DNSRegistrationTable,
                table_title="Registrations",
                include_columns=["dns_zone", "status", "expiration_date", "auto_renewal", "actions"],
            ),
        ],
    )


class DNSRegistrationUIViewSet(views.NautobotUIViewSet):
    """DNSRegistration UI ViewSet."""

    form_class = DNSRegistrationForm
    bulk_update_form_class = DNSRegistrationBulkEditForm
    filterset_class = DNSRegistrationFilterSet
    filterset_form_class = DNSRegistrationFilterForm
    serializer_class = DNSRegistrationSerializer
    lookup_field = "pk"
    queryset = DNSRegistration.objects.all()
    table_class = DNSRegistrationTable

    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
            ),
        ],
    )


class DNSZoneUIViewSet(views.NautobotUIViewSet):
    """DNSZone UI ViewSet."""

    form_class = DNSZoneForm
    bulk_update_form_class = DNSZoneBulkEditForm
    filterset_class = DNSZoneFilterSet
    filterset_form_class = DNSZoneFilterForm
    serializer_class = DNSZoneSerializer
    lookup_field = "pk"
    queryset = DNSZone.objects.select_related("dns_view", "parent__dns_view", "catalog_zone__dns_view")
    table_class = DNSZoneTable

    object_detail_content = ObjectDetailContent(
        panels=[
            # Left pane
            ZoneFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
            ),
            ZoneRegistrationPanel(
                weight=200,
                section=SectionChoices.LEFT_HALF,
                table_filter="dns_zone",
                table_class=DNSRegistrationTable,
                table_title="Registration",
                include_columns=["dns_registrar", "status", "expiration_date", "auto_renewal", "actions"],
                max_display_count=1,
            ),
            # Same weight: only one of these renders, so they occupy the same left-pane slot.
            ZoneRecordsTablePanel(
                weight=300,
                section=SectionChoices.LEFT_HALF,
                table_class=NSRecordTable,
            ),
            ZoneRecordsTablePanel(
                weight=300,
                section=SectionChoices.LEFT_HALF,
                table_class=NSRecordTable,
                system_managed=True,
            ),
            ZoneRecordsTablePanel(
                weight=400,
                section=SectionChoices.LEFT_HALF,
                table_class=TXTRecordTable,
                system_managed=True,
            ),
            ObjectsTablePanel(
                weight=350,
                section=SectionChoices.LEFT_HALF,
                table_filter="zone",
                table_class=DNSDelegationTable,
                table_title="Delegations",
                exclude_columns=["zone"],
                select_related_fields=["zone"],
                max_display_count=5,
            ),
            ObjectsTablePanel(
                weight=400,
                section=SectionChoices.LEFT_HALF,
                table_filter="parent",
                table_class=DNSZoneTable,
                table_title="Child Zones",
                include_columns=["name", "enabled", "description", "actions"],
                max_display_count=5,
            ),
            CatalogMemberZonesPanel(
                weight=100,
                section=SectionChoices.RIGHT_HALF,
                table_class=CatalogMemberZoneTable,
                table_filter="catalog_zone",
                table_title="Member Zones",
                order_by_fields=["name"],
                max_display_count=5,
                footer_content_template_path="nautobot_dns_models/panels/member_zones_footer.html",
            ),
            # Right pane
            RecordStatsPanel(
                weight=10,
                section=SectionChoices.RIGHT_HALF,
                label="Records Statistics",
                filter_name="zone",
                related_models=[
                    ARecord,
                    AAAARecord,
                    CNAMERecord,
                    MXRecord,
                    PTRRecord,
                    SRVRecord,
                    TXTRecord,
                ],
            ),
            ZoneRecordsTablePanel(
                weight=100,
                section=SectionChoices.RIGHT_HALF,
                table_class=ARecordTable,
            ),
            ZoneRecordsTablePanel(
                weight=200,
                section=SectionChoices.RIGHT_HALF,
                table_class=AAAARecordTable,
            ),
            ZoneRecordsTablePanel(
                weight=300,
                section=SectionChoices.RIGHT_HALF,
                table_class=CNAMERecordTable,
            ),
            ZoneRecordsTablePanel(
                weight=400,
                section=SectionChoices.RIGHT_HALF,
                table_class=MXRecordTable,
            ),
            ZoneRecordsTablePanel(
                weight=500,
                section=SectionChoices.RIGHT_HALF,
                table_class=PTRRecordTable,
            ),
            ZoneRecordsTablePanel(
                weight=600,
                section=SectionChoices.RIGHT_HALF,
                table_class=SRVRecordTable,
            ),
            ZoneRecordsTablePanel(
                weight=700,
                section=SectionChoices.RIGHT_HALF,
                table_class=TXTRecordTable,
            ),
        ],
        extra_buttons=[
            AddRecordsDropdownButton(
                weight=100,
                color=ButtonColorChoices.BLUE,
                label="Add Records",
                icon="mdi-plus-thick",
                required_permissions=["nautobot_dns_models.change_dnszone"],
                children=(
                    AddRecordButton(
                        weight=100,
                        record_model=ARecord,
                        link_name="plugins:nautobot_dns_models:zone_a_records_add",
                        required_permissions=["nautobot_dns_models.add_arecord"],
                    ),
                    AddRecordButton(
                        weight=200,
                        record_model=AAAARecord,
                        link_name="plugins:nautobot_dns_models:zone_aaaa_records_add",
                        required_permissions=["nautobot_dns_models.add_aaaarecord"],
                    ),
                    AddRecordButton(
                        weight=300,
                        record_model=CNAMERecord,
                        link_name="plugins:nautobot_dns_models:zone_cname_records_add",
                        required_permissions=["nautobot_dns_models.add_cnamerecord"],
                    ),
                    AddRecordButton(
                        weight=350,
                        record_model=DNSDelegation,
                        link_name="plugins:nautobot_dns_models:zone_dns_delegations_add",
                        label="Delegation",
                        required_permissions=["nautobot_dns_models.add_dnsdelegation"],
                    ),
                    AddRecordButton(
                        weight=400,
                        record_model=MXRecord,
                        link_name="plugins:nautobot_dns_models:zone_mx_records_add",
                        required_permissions=["nautobot_dns_models.add_mxrecord"],
                    ),
                    AddRecordButton(
                        weight=500,
                        record_model=NSRecord,
                        link_name="plugins:nautobot_dns_models:zone_ns_records_add",
                        required_permissions=["nautobot_dns_models.add_nsrecord"],
                    ),
                    AddRecordButton(
                        weight=600,
                        record_model=PTRRecord,
                        link_name="plugins:nautobot_dns_models:zone_ptr_records_add",
                        required_permissions=["nautobot_dns_models.add_ptrrecord"],
                    ),
                    AddRecordButton(
                        weight=700,
                        record_model=SRVRecord,
                        link_name="plugins:nautobot_dns_models:zone_srv_records_add",
                        required_permissions=["nautobot_dns_models.add_srvrecord"],
                    ),
                    AddRecordButton(
                        weight=800,
                        record_model=TXTRecord,
                        link_name="plugins:nautobot_dns_models:zone_txt_records_add",
                        required_permissions=["nautobot_dns_models.add_txtrecord"],
                    ),
                ),
            ),
        ],
    )

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="add-member",
        url_name="add_member",
        custom_view_base_action="view",
    )
    def add_member(self, request, *args, **kwargs):
        """Add an existing zone to this catalog zone."""
        catalog_zone = self.get_object()
        if not catalog_zone.is_catalog_zone:
            raise Http404

        return self._catalog_membership_form_response(
            request,
            title=f"Add Member to Catalog Zone {catalog_zone}",
            add_another=True,
            catalog_zone=catalog_zone,
        )

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="add-to-catalog",
        url_name="add_to_catalog",
        custom_view_base_action="change",
    )
    def add_to_catalog(self, request, *args, **kwargs):
        """Add this zone to a catalog zone."""
        zone = self.get_object()
        if zone.is_catalog_zone or zone.catalog_zone_id is not None:
            raise Http404

        return self._catalog_membership_form_response(
            request,
            title=f"Add Zone {zone} to a Catalog Zone",
            add_another=False,
            zone=zone,
        )

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="remove-from-catalog",
        url_name="remove_from_catalog",
        custom_view_base_action="change",
    )
    def remove_from_catalog(self, request, *args, **kwargs):
        """Remove this zone from its catalog zone, after confirmation."""
        zone = self.get_object()
        catalog_zone = zone.catalog_zone
        if catalog_zone is None:
            raise Http404

        return_url = self.get_return_url(request, catalog_zone)
        if request.method == "POST":
            form = ConfirmationForm(request.POST)
            if form.is_valid():
                zone.catalog_zone = None
                try:
                    self._save_membership(request, zone)
                    messages.success(
                        request,
                        format_html(
                            'Removed <a href="{}">{}</a> from catalog zone <a href="{}">{}</a>',
                            zone.get_absolute_url(),
                            zone,
                            catalog_zone.get_absolute_url(),
                            catalog_zone,
                        ),
                    )
                except ValidationError as error:
                    messages.error(request, " ".join(error.messages))
                except ObjectDoesNotExist:
                    messages.error(request, OBJECT_PERMISSION_SAVE_ERROR)

                return redirect(return_url)
        else:
            form = ConfirmationForm(initial=request.GET)

        return render(
            request,
            "nautobot_dns_models/dnszone_remove_from_catalog.html",
            {
                "catalog_zone": catalog_zone,
                "form": form,
                "return_url": return_url,
                "zone": zone,
            },
        )

    def get_form_class(self, **kwargs):
        """Bind the bulk edit form to the zones it will reach."""
        if self.action == "bulk_update":
            # Core builds the form from the posted zones, which under "select all" are only those on
            # the page that submitted, while the job it queues edits everything the filter matched.
            selection = get_bulk_queryset_from_view(user=self.request.user, action="change", **self.key_params)
            return partial(super().get_form_class(**kwargs), selection=selection)

        return super().get_form_class(**kwargs)

    def _catalog_membership_form_response(self, request, *, title, add_another, catalog_zone=None, zone=None):
        """Render or process the form pairing a zone with a catalog zone, given one of the two, and return to the given one."""
        data = request.POST if request.method == "POST" else None
        if catalog_zone is not None:
            given_zone, form_field_name, pick_action = catalog_zone, "zone", "change"
            form = CatalogMemberAddForm(data, catalog_zone=catalog_zone)
        else:
            given_zone, form_field_name, pick_action = zone, "catalog_zone", "view"
            form = AddToCatalogForm(data, zone=zone)

        return_url = self.get_return_url(request, given_zone)
        restrict_form_fields(form, request.user, pick_action)

        if request.method == "POST":
            if form.is_valid():
                if catalog_zone is None:
                    catalog_zone = form.cleaned_data["catalog_zone"]
                else:
                    zone = form.cleaned_data["zone"]
                zone.catalog_zone = catalog_zone
                zone.member_label = form.cleaned_data["member_label"]
                try:
                    self._save_membership(request, zone)
                    messages.success(
                        request,
                        format_html(
                            'Added <a href="{}">{}</a> to catalog zone <a href="{}">{}</a>',
                            zone.get_absolute_url(),
                            zone,
                            catalog_zone.get_absolute_url(),
                            catalog_zone,
                        ),
                    )
                    if add_another and "_addanother" in request.POST:
                        return redirect(request.get_full_path())

                    return redirect(return_url)
                except ValidationError as error:
                    if "member_label" in getattr(error, "error_dict", {}):
                        form.add_error("member_label", error.error_dict.pop("member_label"))

                    if error.messages:
                        form.add_error(form_field_name, error.messages)
                except ObjectDoesNotExist:
                    form.add_error(None, OBJECT_PERMISSION_SAVE_ERROR)

        return render(
            request,
            "nautobot_dns_models/dnszone_catalog_membership.html",
            {
                "add_another": add_another,
                "form": form,
                "return_url": return_url,
                "title": title,
            },
        )

    @staticmethod
    def _save_membership(request, zone):
        """Save `zone`'s catalog membership, refusing a result outside the user's object-level permissions.

        Raises `ObjectDoesNotExist`, with the save rolled back, if the saved zone falls outside them.
        """
        with transaction.atomic():
            zone.validated_save()
            DNSZone.objects.restrict(request.user, "change").get(pk=zone.pk)


class GlueRecordsTablePanel(ObjectsTablePanel):
    """A table of a delegation's glue records, shown only when there are some."""

    def should_render(self, context):
        """Render only when the delegation has glue records of this panel's type that the user may view."""
        if not super().should_render(context):
            return False
        glue_records = getattr(get_obj_from_context(context), self.table_attribute)
        return glue_records.restrict(context["request"].user, "view").exists()


class DNSDelegationUIViewSet(views.NautobotUIViewSet):
    """DNSDelegation UI ViewSet."""

    form_class = DNSDelegationForm
    bulk_update_form_class = DNSDelegationBulkEditForm
    filterset_class = DNSDelegationFilterSet
    filterset_form_class = DNSDelegationFilterForm
    serializer_class = DNSDelegationSerializer
    lookup_field = "pk"
    queryset = DNSDelegation.objects.select_related("zone")
    table_class = DNSDelegationTable

    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
            ),
            KeyValueTablePanel(
                weight=200,
                section=SectionChoices.LEFT_HALF,
                label="Delegated Domain",
                context_data_key="delegated_domain",
            ),
            DataTablePanel(
                weight=100,
                section=SectionChoices.RIGHT_HALF,
                label="Name Servers",
                context_data_key="name_servers",
                columns=["server", "relationship", "addresses"],
                column_headers=["Name Server", "Relationship", "Addresses"],
            ),
            ObjectsTablePanel(
                weight=200,
                section=SectionChoices.RIGHT_HALF,
                table_attribute="ns_records",
                related_field_name="zone",
                table_class=NSRecordTable,
                table_title="NS Records",
                exclude_columns=["zone"],
                add_button_route=None,
                enable_related_link=False,
            ),
            GlueRecordsTablePanel(
                weight=300,
                section=SectionChoices.RIGHT_HALF,
                table_attribute="glue_a_records",
                related_field_name="zone",
                table_class=ARecordTable,
                table_title="Glue A Records",
                exclude_columns=["zone"],
                add_button_route=None,
                enable_related_link=False,
            ),
            GlueRecordsTablePanel(
                weight=400,
                section=SectionChoices.RIGHT_HALF,
                table_attribute="glue_aaaa_records",
                related_field_name="zone",
                table_class=AAAARecordTable,
                table_title="Glue AAAA Records",
                exclude_columns=["zone"],
                add_button_route=None,
                enable_related_link=False,
            ),
        ],
    )

    def get_extra_context(self, request, instance=None):
        """Add the delegated domain and a per-name-server summary for the detail view."""
        context = super().get_extra_context(request, instance)
        if self.action == "retrieve" and instance is not None:
            user = request.user
            context["delegated_domain"] = {
                "FQDN": instance.fqdn,
                "Child zone": instance.get_child_zone(user=user),
            }
            context["name_servers"] = [
                self._name_server_row(instance, ns_record.server, user)
                for ns_record in instance.ns_records.restrict(user, "view").order_by("server")
            ]
        return context

    @staticmethod
    def _name_server_row(delegation, server, user):
        """Summarize one name server; an in-domain server without glue shows "No glue"."""
        relationship = delegation.classify_name_server(server)
        addresses = ", ".join(
            str(record.ip_address.host) for record in delegation.get_name_server_addresses(server, user=user)
        )
        if not addresses and relationship == NameServerRelationshipChoices.IN_DOMAIN:
            addresses = "No glue"
        return {
            "server": server,
            "relationship": NameServerRelationshipChoices.as_dict()[relationship],
            "addresses": addresses or "—",
        }


class NSRecordUIViewSet(views.NautobotUIViewSet):
    """NSRecord UI ViewSet."""

    form_class = NSRecordForm
    bulk_update_form_class = NSRecordBulkEditForm
    filterset_class = NSRecordFilterSet
    filterset_form_class = NSRecordFilterForm
    serializer_class = NSRecordSerializer
    lookup_field = "pk"
    queryset = NSRecord.objects.all()
    table_class = NSRecordTable
    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
                additional_fields=["ttl"],
                key_transforms={"ttl": "TTL"},
            )
        ],
    )


class ARecordUIViewSet(views.NautobotUIViewSet):
    """ARecord UI ViewSet."""

    form_class = ARecordForm
    bulk_update_form_class = ARecordBulkEditForm
    filterset_class = ARecordFilterSet
    filterset_form_class = ARecordFilterForm
    serializer_class = ARecordSerializer
    lookup_field = "pk"
    queryset = ARecord.objects.all()
    table_class = ARecordTable
    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
                additional_fields=["ttl"],
                key_transforms={"ttl": "TTL"},
            )
        ]
    )


class AAAARecordUIViewSet(views.NautobotUIViewSet):
    """AAAARecord UI ViewSet."""

    form_class = AAAARecordForm
    bulk_update_form_class = AAAARecordBulkEditForm
    filterset_class = AAAARecordFilterSet
    filterset_form_class = AAAARecordFilterForm
    serializer_class = AAAARecordSerializer
    lookup_field = "pk"
    queryset = AAAARecord.objects.all()
    table_class = AAAARecordTable
    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
                additional_fields=["ttl"],
                key_transforms={"ttl": "TTL"},
            )
        ]
    )


class CNAMERecordUIViewSet(views.NautobotUIViewSet):
    """CNAMERecord UI ViewSet."""

    form_class = CNAMERecordForm
    bulk_update_form_class = CNAMERecordBulkEditForm
    filterset_class = CNAMERecordFilterSet
    filterset_form_class = CNAMERecordFilterForm
    serializer_class = CNAMERecordSerializer
    lookup_field = "pk"
    queryset = CNAMERecord.objects.all()
    table_class = CNAMERecordTable
    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
                additional_fields=["ttl"],
                key_transforms={"ttl": "TTL"},
            )
        ]
    )


class MXRecordUIViewSet(views.NautobotUIViewSet):
    """MXRecord UI ViewSet."""

    form_class = MXRecordForm
    bulk_update_form_class = MXRecordBulkEditForm
    filterset_class = MXRecordFilterSet
    filterset_form_class = MXRecordFilterForm
    serializer_class = MXRecordSerializer
    lookup_field = "pk"
    queryset = MXRecord.objects.all()
    table_class = MXRecordTable
    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
                additional_fields=["ttl"],
                key_transforms={"ttl": "TTL"},
            )
        ]
    )


class TXTRecordUIViewSet(views.NautobotUIViewSet):
    """TXTRecord UI ViewSet."""

    form_class = TXTRecordForm
    bulk_update_form_class = TXTRecordBulkEditForm
    filterset_class = TXTRecordFilterSet
    filterset_form_class = TXTRecordFilterForm
    serializer_class = TXTRecordSerializer
    lookup_field = "pk"
    queryset = TXTRecord.objects.all()
    table_class = TXTRecordTable
    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
                additional_fields=["ttl"],
                key_transforms={"ttl": "TTL"},
            )
        ]
    )


class PTRRecordUIViewSet(views.NautobotUIViewSet):
    """PTRRecord UI ViewSet."""

    form_class = PTRRecordForm
    bulk_update_form_class = PTRRecordBulkEditForm
    filterset_class = PTRRecordFilterSet
    filterset_form_class = PTRRecordFilterForm
    serializer_class = PTRRecordSerializer
    lookup_field = "pk"
    queryset = PTRRecord.objects.all()
    table_class = PTRRecordTable
    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
                additional_fields=["ttl"],
                key_transforms={"ttl": "TTL"},
            )
        ]
    )


class SRVRecordUIViewSet(views.NautobotUIViewSet):
    """SRVRecord UI ViewSet."""

    form_class = SRVRecordForm
    bulk_update_form_class = SRVRecordBulkEditForm
    filterset_class = SRVRecordFilterSet
    filterset_form_class = SRVRecordFilterForm
    serializer_class = SRVRecordSerializer
    lookup_field = "pk"
    queryset = SRVRecord.objects.all()
    table_class = SRVRecordTable
    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
                additional_fields=["ttl"],
                key_transforms={"ttl": "TTL"},
            )
        ]
    )


class DNSForwarderUIViewSet(views.NautobotUIViewSet):
    """DNSForwarder UI ViewSet."""

    form_class = DNSForwarderForm
    bulk_update_form_class = DNSForwarderBulkEditForm
    filterset_class = DNSForwarderFilterSet
    filterset_form_class = DNSForwarderFilterForm
    serializer_class = DNSForwarderSerializer
    lookup_field = "pk"
    queryset = DNSForwarder.objects.select_related("ip_address")
    table_class = DNSForwarderTable

    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
            ),
            ObjectsTablePanel(
                weight=100,
                section=SectionChoices.RIGHT_HALF,
                table_filter="forwarders",
                table_class=DNSForwardingRuleTable,
                table_title="Forwarding Rules",
                exclude_columns=["forwarders"],
                select_related_fields=["dns_view"],
            ),
        ],
    )


class DNSForwardingRuleUIViewSet(views.NautobotUIViewSet):
    """DNSForwardingRule UI ViewSet."""

    form_class = DNSForwardingRuleForm
    bulk_update_form_class = DNSForwardingRuleBulkEditForm
    filterset_class = DNSForwardingRuleFilterSet
    filterset_form_class = DNSForwardingRuleFilterForm
    serializer_class = DNSForwardingRuleSerializer
    lookup_field = "pk"
    queryset = DNSForwardingRule.objects.select_related("dns_view").prefetch_related("forwarders")
    table_class = DNSForwardingRuleTable

    object_detail_content = ObjectDetailContent(
        panels=[
            ObjectFieldsPanel(
                weight=100,
                section=SectionChoices.LEFT_HALF,
                fields="__all__",
                exclude_fields=["forwarders"],
            ),
            ObjectsTablePanel(
                weight=100,
                section=SectionChoices.RIGHT_HALF,
                table_filter="forwarding_rules",
                table_class=DNSForwarderTable,
                table_title="Forwarders",
                exclude_columns=["pk"],
                select_related_fields=["ip_address"],
            ),
        ],
    )
