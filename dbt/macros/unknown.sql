{#- Turn missing values and Google's placeholders into "Unknown". (direct) and
    (none) are kept: they mean direct traffic, which is known. -#}
{% macro unknown(column) -%}
    case
        when {{ column }} is null or trim({{ column }}) in (
            '', '(not set)', '(not provided)', 'not available in demo dataset'
        )
            -- Website template text that was never filled in: ${escCatTitle}
            or contains({{ column }}, '${') then 'Unknown'
        else {{ column }}
    end
{%- endmacro %}
