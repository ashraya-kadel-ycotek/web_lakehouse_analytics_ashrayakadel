{#- Limit a query to the dates being built, or keep every date if none is given. -#}
{% macro is_selected_date(column) -%}
    {%- set source_dates = var('source_dates', none) -%}
    {%- if source_dates and flags.FULL_REFRESH -%}
        {{ exceptions.raise_compiler_error(
            "--full-refresh rebuilds whole tables, so with source_dates it would "
            ~ "delete every other date. Use one or the other."
        ) }}
    {%- endif -%}
    {%- if source_dates -%}
        {{ column }} in (
            {%- for source_date in source_dates -%}
            date '{{ modules.datetime.date.fromisoformat(source_date | string) }}'{{ ', ' if not loop.last }}
            {%- endfor -%}
        )
    {%- else -%}
        true
    {%- endif -%}
{%- endmacro %}
