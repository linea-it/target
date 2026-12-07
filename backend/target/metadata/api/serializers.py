from rest_framework import serializers

from target.metadata.catalog_admin import can_manage_table
from target.metadata.models import Column
from target.metadata.models import MaterializationJob
from target.metadata.models import Schema
from target.metadata.models import Settings
from target.metadata.models import Table


# https://mui.com/x/react-data-grid/column-definition/#column-types
def python_type_to_mui_column_type(pythontype):
    if pythontype in ["int", "float"]:
        return "number"
    if pythontype == "bool":
        return "boolean"

    # TODO: Handle other types like datetime, etc.

    # Default to string for all other types
    return "string"


class ColumnSerializer(serializers.ModelSerializer[Column]):
    # Represents the column type in a format suitable for MUI DataGrid
    mui_column_type = serializers.SerializerMethodField()

    class Meta:
        model = Column
        fields = [
            "id",
            "table",
            "name",
            "title",
            "description",
            "unit",
            "ucd",
            "datatype",
            "pythontype",
            "mui_column_type",
            "order",
            "created_at",
            "updated_at",
        ]

    # Convert the Python type to a MUI DataGrid column type
    def get_mui_column_type(self, obj):
        return python_type_to_mui_column_type(obj.pythontype)


class ResumedColumnSerializer(serializers.ModelSerializer[Column]):
    # Represents the column type in a format suitable for MUI DataGrid
    muicolumntype = serializers.SerializerMethodField()

    class Meta:
        model = Column
        fields = [
            "id",
            "name",
            "title",
            "description",
            "unit",
            "ucd",
            "datatype",
            "pythontype",
            "muicolumntype",
            "order",
        ]

    # Convert the Python type to a MUI DataGrid column type
    def get_muicolumntype(self, obj):
        return python_type_to_mui_column_type(obj.pythontype)


class TableSerializer(serializers.ModelSerializer[Table]):
    class Meta:
        model = Table
        fields = [
            "id",
            "schema",
            "name",
            "order",
            "title",
            "description",
            "order",
            "nrows",
            "size",
            "catalog_type",
            "related_table",
            "created_at",
            "is_completed",
            "updated_at",
        ]


class SchemaSerializer(serializers.ModelSerializer[Schema]):
    class Meta:
        model = Schema
        fields = ["id", "owner", "name", "order", "created_at", "updated_at"]


class SettingsSerializer(serializers.ModelSerializer[Settings]):
    class Meta:
        model = Settings
        fields = [
            "id",
            "table",
            "default_image",
            "default_fov",
            "default_marker_size",
            "neighbor_clusters",
            "photoz",
        ]
        read_only_fields = ["id"]

    def _validate_hips(self, value):
        if value is None:
            return {}
        if not isinstance(value, dict):
            msg = "Must be an object."
            raise serializers.ValidationError(msg)
        return value

    def validate_neighbor_clusters(self, value):
        return self._validate_hips(value)

    def validate_photoz(self, value):
        return self._validate_hips(value)


class NestedTableSerializer(serializers.ModelSerializer[Table]):
    qs_columns = Table.objects.prefetch_related("columns")
    columns = ResumedColumnSerializer(qs_columns, many=True, read_only=True)
    ucds = serializers.SerializerMethodField()

    qs_settings = Table.objects.prefetch_related("settings")
    settings = SettingsSerializer(qs_settings, many=False, read_only=True)

    owner = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField()
    is_public = serializers.SerializerMethodField()
    can_manage = serializers.SerializerMethodField()
    schema = serializers.SerializerMethodField()
    table = serializers.SerializerMethodField()
    property_id = serializers.SerializerMethodField()
    property_ra = serializers.SerializerMethodField()
    property_dec = serializers.SerializerMethodField()

    related_table_name = serializers.SerializerMethodField()
    related_property_id = serializers.SerializerMethodField()

    class Meta:
        model = Table
        fields = [
            "id",
            "owner",
            "is_owner",
            "is_public",
            "can_manage",
            "schema",
            "table",
            "order",
            "title",
            "description",
            "order",
            "nrows",
            "size",
            "catalog_type",
            "source_kind",
            "file_path",
            "related_table",
            "related_table_name",
            "related_property_id",
            "source_table",
            "created_at",
            "updated_at",
            "is_completed",
            "property_id",
            "property_ra",
            "property_dec",
            "columns",
            "ucds",
            "settings",
        ]

    def get_owner(self, obj):
        if obj.schema.is_public:
            return "Public"
        return obj.schema.owner.username

    def get_is_owner(self, obj):
        current_user = self.context["request"].user
        return obj.schema.owner.pk == current_user.pk

    def get_is_public(self, obj):
        return obj.schema.is_public

    def get_can_manage(self, obj):
        # Settings page gate. The same rule is enforced server-side on the
        # write endpoints too — this alone is not a security boundary,
        # just what decides what the frontend shows.
        current_user = self.context["request"].user
        return can_manage_table(current_user, obj)

    def get_schema(self, obj):
        return obj.schema.name

    def get_table(self, obj):
        return obj.name

    def get_property_id(self, obj):
        col = obj.columns.filter(ucd="meta.id;meta.main").first()
        if col:
            return col.name
        return None

    def get_property_ra(self, obj):
        col = obj.columns.filter(ucd="pos.eq.ra;meta.main").first()
        if col:
            return col.name
        return None

    def get_property_dec(self, obj):
        col = obj.columns.filter(ucd="pos.eq.dec;meta.main").first()
        if col:
            return col.name
        return None

    def get_related_table_name(self, obj):
        if obj.related_table:
            return f"{obj.related_table.schema.name}.{obj.related_table.name}"
        return None

    def get_related_property_id(self, obj):
        if obj.related_table:
            col = obj.related_table.columns.filter(ucd="meta.id.cross").first()
            if col:
                return col.name
        return None

    def get_ucds(self, obj):
        columns = obj.columns.filter(ucd__isnull=False)
        return {c.ucd: c.name for c in columns if c.ucd and c.name}


class MaterializationJobSerializer(serializers.ModelSerializer[MaterializationJob]):
    class Meta:
        model = MaterializationJob
        fields = [
            "id",
            "source_table",
            "filter_model",
            "result_table_name",
            "related_result_table_name",
            "status",
            "error",
            "result_table",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields
