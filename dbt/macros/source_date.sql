{#- Limit a query to the date being built, or keep every date if none is given. -#}
{% macro is_selected_date(column) -%}
    {%- set source_date = var('source_date', none) -%}
    {%- if source_date and flags.FULL_REFRESH -%}
        {{ exceptions.raise_compiler_error(
            "--full-refresh rebuilds whole tables, so with source_date it would "
            ~ "delete every other date. Use one or the other."
        ) }}
    {%- endif -%}
    {%- if source_date -%}
        {{ column }} = date '{{ modules.datetime.date.fromisoformat(source_date | string) }}'
    {%- else -%}
        true
    {%- endif -%}
{%- endmacro %}
