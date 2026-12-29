-- The unknown macro must catch website template text it has never seen, and leave
-- real values alone.
-- The Gold test step only selects tests that read a Gold model.
-- depends_on: {{ ref('dim_product') }}
with examples (text_value, expected) as (
    values
        ('${escCatTitle}', 'Unknown'),
        ('${productitem.product.origCatName}', 'Unknown'),
        ('${a.new.placeholder}', 'Unknown'),
        ('Home/${category}/', 'Unknown'),
        ('(not set)', 'Unknown'),
        (null, 'Unknown'),
        ('(direct)', '(direct)'),
        ('$5 Gift Card', '$5 Gift Card'),
        ('Home/Apparel/', 'Home/Apparel/')
)

select *
from examples
where {{ unknown('text_value') }} <> expected
