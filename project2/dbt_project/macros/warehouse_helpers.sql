{#- Stable surrogate key: md5 of the business key columns, so keys survive full rebuilds. -#}
{% macro surrogate_key(columns) -%}
    md5(concat_ws('|', {%- for column in columns %} cast({{ column }} as text){{ "," if not loop.last }}{% endfor %}))
{%- endmacro %}


{#- yyyymmdd integer key for dim_date. -#}
{% macro date_key(column) -%}
    cast(to_char({{ column }}, 'YYYYMMDD') as integer)
{%- endmacro %}


{#-
  Filter for incremental facts. The first build and --full-refresh load every day;
  later runs load only the day given in var batch_date.
-#}
{% macro batch_date_filter(column) -%}
    {%- if is_incremental() -%}
        {%- if var('batch_date') is none -%}
            {{ exceptions.raise_compiler_error(
                "Incremental run of " ~ this ~ " needs --vars '{batch_date: YYYY-MM-DD}'. Use --full-refresh to rebuild all days."
            ) }}
        {%- endif -%}
        {{ column }} = cast('{{ var("batch_date") }}' as date)
    {%- else -%}
        true
    {%- endif -%}
{%- endmacro %}
