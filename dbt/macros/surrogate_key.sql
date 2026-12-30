{#- Turn the natural key into a 64-bit integer made from its MD5 hash, so the same
    values always give the same key. A smaller table than with text keys. -#}
{% macro surrogate_key(columns) -%}
    (md5_number(concat_ws('|', {{ columns | join(', ') }})) % 9223372036854775807)::bigint
{%- endmacro %}
