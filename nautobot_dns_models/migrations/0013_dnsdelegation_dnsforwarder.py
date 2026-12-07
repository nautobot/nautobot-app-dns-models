import uuid

import django.core.serializers.json
import django.core.validators
import django.db.models.deletion
import django.db.models.functions.text
import nautobot.core.models.fields
import nautobot.extras.models.mixins
from django.db import migrations, models

import nautobot_dns_models.models


class Migration(migrations.Migration):
    dependencies = [
        ("extras", "0142_remove_scheduledjob_approval_required"),
        ("nautobot_dns_models", "0012_dnszone_parent_catalog_ptr_ip_address"),
    ]

    operations = [
        migrations.CreateModel(
            name="DNSDelegation",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False, unique=True
                    ),
                ),
                ("created", models.DateTimeField(auto_now_add=True, null=True)),
                ("last_updated", models.DateTimeField(auto_now=True, null=True)),
                (
                    "_custom_field_data",
                    models.JSONField(blank=True, default=dict, encoder=django.core.serializers.json.DjangoJSONEncoder),
                ),
                ("name", models.CharField(max_length=200)),
                ("description", models.TextField(blank=True)),
                ("tags", nautobot.core.models.fields.TagsField(through="extras.TaggedItem", to="extras.Tag")),
                (
                    "zone",
                    nautobot.core.models.fields.ForeignKeyWithAutoRelatedName(
                        on_delete=django.db.models.deletion.PROTECT, to="nautobot_dns_models.dnszone"
                    ),
                ),
            ],
            options={
                "verbose_name": "DNS Delegation",
                "verbose_name_plural": "DNS Delegations",
                "ordering": ["zone__name", "name"],
                "constraints": [
                    models.UniqueConstraint(
                        django.db.models.functions.text.Lower("name"),
                        models.F("zone"),
                        name="nautobot_dns_models_dnsdelegation_name_ci_unique",
                        violation_error_code="dns_delegation_name_not_unique",
                        violation_error_message="A DNS delegation with this name (ignoring letter case) already exists in this zone.",
                    )
                ],
            },
            bases=(
                nautobot.extras.models.mixins.DataComplianceModelMixin,
                nautobot.extras.models.mixins.DynamicGroupMixin,
                nautobot.extras.models.mixins.NotesMixin,
                models.Model,
            ),
        ),
        migrations.CreateModel(
            name="DNSForwarder",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False, unique=True
                    ),
                ),
                ("created", models.DateTimeField(auto_now_add=True, null=True)),
                ("last_updated", models.DateTimeField(auto_now=True, null=True)),
                (
                    "_custom_field_data",
                    models.JSONField(blank=True, default=dict, encoder=django.core.serializers.json.DjangoJSONEncoder),
                ),
                ("name", models.CharField(max_length=200, unique=True)),
                ("address", models.GenericIPAddressField(blank=True, null=True)),
                (
                    "port",
                    models.PositiveIntegerField(
                        default=53,
                        validators=[
                            django.core.validators.MinValueValidator(1),
                            django.core.validators.MaxValueValidator(65535),
                        ],
                    ),
                ),
                ("description", models.TextField(blank=True)),
                (
                    "ip_address",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="dns_forwarders",
                        to="ipam.ipaddress",
                    ),
                ),
                ("tags", nautobot.core.models.fields.TagsField(through="extras.TaggedItem", to="extras.Tag")),
            ],
            options={
                "verbose_name": "DNS Forwarder",
                "verbose_name_plural": "DNS Forwarders",
                "ordering": ["name"],
            },
            bases=(
                nautobot.extras.models.mixins.DataComplianceModelMixin,
                nautobot.extras.models.mixins.DynamicGroupMixin,
                nautobot.extras.models.mixins.NotesMixin,
                models.Model,
            ),
        ),
        migrations.CreateModel(
            name="DNSForwardingRule",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False, unique=True
                    ),
                ),
                ("created", models.DateTimeField(auto_now_add=True, null=True)),
                ("last_updated", models.DateTimeField(auto_now=True, null=True)),
                (
                    "_custom_field_data",
                    models.JSONField(blank=True, default=dict, encoder=django.core.serializers.json.DjangoJSONEncoder),
                ),
                ("name", models.CharField(max_length=200)),
                ("description", models.TextField(blank=True)),
                (
                    "dns_view",
                    nautobot.core.models.fields.ForeignKeyWithAutoRelatedName(
                        default=nautobot_dns_models.models.get_default_view_pk,
                        on_delete=django.db.models.deletion.PROTECT,
                        to="nautobot_dns_models.dnsview",
                    ),
                ),
                ("tags", nautobot.core.models.fields.TagsField(through="extras.TaggedItem", to="extras.Tag")),
            ],
            options={
                "verbose_name": "DNS Forwarding Rule",
                "verbose_name_plural": "DNS Forwarding Rules",
                "ordering": ["dns_view__name", "name"],
            },
            bases=(
                nautobot.extras.models.mixins.DataComplianceModelMixin,
                nautobot.extras.models.mixins.DynamicGroupMixin,
                nautobot.extras.models.mixins.NotesMixin,
                models.Model,
            ),
        ),
        migrations.CreateModel(
            name="DNSForwardingRuleForwarderAssignment",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False, unique=True
                    ),
                ),
                ("created", models.DateTimeField(auto_now_add=True, null=True)),
                ("last_updated", models.DateTimeField(auto_now=True, null=True)),
                (
                    "forwarder",
                    nautobot.core.models.fields.ForeignKeyWithAutoRelatedName(
                        on_delete=django.db.models.deletion.CASCADE, to="nautobot_dns_models.dnsforwarder"
                    ),
                ),
                (
                    "forwarding_rule",
                    nautobot.core.models.fields.ForeignKeyWithAutoRelatedName(
                        on_delete=django.db.models.deletion.CASCADE, to="nautobot_dns_models.dnsforwardingrule"
                    ),
                ),
            ],
            options={
                "verbose_name": "DNS Forwarding Rule Forwarder Assignment",
                "verbose_name_plural": "DNS Forwarding Rule Forwarder Assignments",
                "unique_together": {("forwarding_rule", "forwarder")},
            },
        ),
        migrations.AddField(
            model_name="dnsforwardingrule",
            name="forwarders",
            field=models.ManyToManyField(
                blank=True,
                related_name="forwarding_rules",
                through="nautobot_dns_models.DNSForwardingRuleForwarderAssignment",
                through_fields=("forwarding_rule", "forwarder"),
                to="nautobot_dns_models.dnsforwarder",
            ),
        ),
        migrations.AddConstraint(
            model_name="dnsforwardingrule",
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower("name"),
                models.F("dns_view"),
                name="nautobot_dns_models_dnsforwardingrule_name_ci_unique",
                violation_error_code="dns_forwarding_rule_name_not_unique",
                violation_error_message="A DNS forwarding rule with this name (ignoring letter case) already exists in this view.",
            ),
        ),
    ]
