import django.db.models.deletion
import django.db.models.functions.text
from django.db import migrations, models

from nautobot_dns_models.utils import compute_zone_parents


def populate_zone_parents(apps, schema_editor):
    """Set the parent of every existing zone to its most specific enclosing zone in the same DNS view."""
    DNSZone = apps.get_model("nautobot_dns_models", "DNSZone")
    zones = list(DNSZone.objects.only("pk", "name", "dns_view_id", "parent_id"))
    parents = compute_zone_parents((zone.pk, zone.name, zone.dns_view_id) for zone in zones)

    changed = [zone for zone in zones if zone.parent_id != parents[zone.pk]]
    for zone in changed:
        zone.parent_id = parents[zone.pk]
    DNSZone.objects.bulk_update(changed, ["parent"], batch_size=1000)


class Migration(migrations.Migration):
    dependencies = [
        ("ipam", "0055_rename_ipaddress_ip_version_host_mask_length_ipam_ipaddr_ip_vers_d82ba5_idx_and_more"),
        ("nautobot_dns_models", "0011_portal_url_txt_text_hash_zone_name_ci_unique"),
    ]

    operations = [
        migrations.AddField(
            model_name="dnszone",
            name="parent",
            field=models.ForeignKey(
                blank=True,
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="children",
                to="nautobot_dns_models.dnszone",
            ),
        ),
        migrations.AddField(
            model_name="dnszone",
            name="type",
            field=models.CharField(default="primary", max_length=50),
        ),
        migrations.AddField(
            model_name="dnszone",
            name="catalog_zone",
            field=models.ForeignKey(
                blank=True,
                limit_choices_to={"type": "catalog"},
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="members",
                to="nautobot_dns_models.dnszone",
            ),
        ),
        migrations.AddField(
            model_name="dnszone",
            name="member_label",
            field=models.CharField(blank=True, default="", max_length=63),
        ),
        migrations.AddConstraint(
            model_name="dnszone",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("type", "catalog"), _negated=True), ("auto_create_ptr", False), _connector="OR"
                ),
                name="nautobot_dns_models_dnszone_catalog_zone_no_auto_create_ptr",
                violation_error_code="catalog_zone_auto_create_ptr",
                violation_error_message="Catalog zones cannot enable automatic PTR creation.",
            ),
        ),
        migrations.AddConstraint(
            model_name="dnszone",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("catalog_zone__isnull", True), models.Q(("type", "catalog"), _negated=True), _connector="OR"
                ),
                name="nautobot_dns_models_dnszone_catalog_zone_not_nested",
                violation_error_message="A catalog zone cannot be a member of another catalog zone.",
            ),
        ),
        migrations.AddConstraint(
            model_name="dnszone",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("catalog_zone__isnull", True), ("member_label", "")),
                    models.Q(("catalog_zone__isnull", False), models.Q(("member_label", ""), _negated=True)),
                    _connector="OR",
                ),
                name="nautobot_dns_models_dnszone_member_label_only_in_a_catalog",
                violation_error_message="A zone has a member label exactly when it is in a catalog zone.",
            ),
        ),
        migrations.AddConstraint(
            model_name="dnszone",
            constraint=models.UniqueConstraint(
                models.F("catalog_zone"),
                django.db.models.functions.text.Lower("member_label"),
                name="nautobot_dns_models_dnszone_member_label_ci_unique",
                violation_error_code="member_label_not_unique",
                violation_error_message="This label is already used by another member of the catalog zone.",
            ),
        ),
        migrations.AddField(
            model_name="ptrrecord",
            name="ip_address",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="ptr_records",
                to="ipam.ipaddress",
            ),
        ),
        # Runs last: it sets parent_id rows, and later ALTERs on dnszone in the same transaction
        # would fail on PostgreSQL with "pending trigger events".
        # Reversing needs no data change: reversing the AddField above drops the column.
        migrations.RunPython(populate_zone_parents, migrations.RunPython.noop),
    ]
