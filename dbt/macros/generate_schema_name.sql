{#- Use the configured schema name as it is. By default dbt would name the Gold
    schema "silver_gold". -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name or target.schema }}
{%- endmacro %}
