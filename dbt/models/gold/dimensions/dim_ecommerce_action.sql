-- Google's fixed list of ecommerce actions.
select action_type::smallint as action_type, action_name
from (
    values
        (0, 'Unknown'),
        (1, 'List click'),
        (2, 'Detail view'),
        (3, 'Add to cart'),
        (4, 'Remove from cart'),
        (5, 'Checkout'),
        (6, 'Purchase'),
        (7, 'Refund'),
        (8, 'Checkout option')
) as actions(action_type, action_name)
