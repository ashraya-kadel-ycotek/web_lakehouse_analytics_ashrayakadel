{#- The last part of the address of a real product page, such as
    "blm+sweatshirt.axd". NULL for every other page. Google sends no product view
    for these pages, only for the quick view pop-up. -#}
{% macro product_page_name(page_path) -%}
    nullif(lower(regexp_extract({{ page_path }}, '^[^?#]*?([^/?#;]+[.]axd)', 1, 'i')), '')
{%- endmacro %}
