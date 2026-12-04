-- Each sales line's discount entries add up to its discount_amount, and has_campaign_discount
-- is true exactly when one of the entries has a campaign.
with entries as (
    select
        d.sales_line_key,
        sum(d.discount_amount) as discount_amount,
        bool_or(c.is_campaign) as has_campaign_discount
    from {{ ref('fact_sales_discount') }} d
    join {{ ref('dim_campaign') }} c on c.campaign_key = d.campaign_key
    group by d.sales_line_key
)

select s.sales_line_key, s.discount_amount, e.discount_amount as entries_amount,
       s.has_campaign_discount, e.has_campaign_discount as entries_campaign
from {{ ref('fact_sales') }} s
left join entries e on e.sales_line_key = s.sales_line_key
where s.discount_amount <> coalesce(e.discount_amount, 0)
   or s.has_campaign_discount <> coalesce(e.has_campaign_discount, false)
