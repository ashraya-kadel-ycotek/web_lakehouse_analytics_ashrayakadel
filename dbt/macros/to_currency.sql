{#- Google stores money as whole millionths. Convert exactly, once, in Silver. -#}
{% macro to_currency(column) -%}
    cast({{ column }} * 0.000001::decimal(18, 6) as decimal(18, 6))
{%- endmacro %}
