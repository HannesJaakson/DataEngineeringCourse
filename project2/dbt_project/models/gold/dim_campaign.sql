-- One row per campaign code seen in the discounts (SCD Type 1), plus 'NONE' for discounts without a campaign.
select
    {{ surrogate_key(['campaign_code']) }} as campaign_key,
    campaign_code,
    true as is_campaign,
    min(batch_date) as first_seen_on,
    max(batch_date) as last_seen_on
from {{ ref('silver_pos_discount') }}
where campaign_code is not null
group by campaign_code

union all

select {{ surrogate_key(["'NONE'"]) }}, 'NONE', false, null, null
