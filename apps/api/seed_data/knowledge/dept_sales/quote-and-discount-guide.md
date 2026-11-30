# Quote and Discount Guide (Sales)

## Drafting a quote
- Use the draft_quote tool with the customer name or email, the items (SKU and quantity) and the discount percentage.
- A draft quote is not an order. It reserves no stock and is valid for 14 days.
- The quote shows line prices, the subtotal, the discount amount and the final total. Check stock flags before promising a delivery date.

## Discount caps the system enforces
- standard segment: up to 10%.
- premium segment: up to 15%.
- business segment: up to 20%.
- Anything above the segment cap is refused by the tool. For a bigger discount, use request_discount_approval with the quote and a written reason. An approver (finance or admin) decides within 24 hours; never promise the discount before the decision.

## Working the pipeline
- sales_pipeline shows orders per stage, open issues and orders stuck in processing for more than 7 days. Chase stale orders first.
- top_customers ranks customers by order count. Use it for follow-up and upsell calls; payment balances stay with Finance.

## Boundaries
- Sales sees customer contact data, segments and order status. Sales does not see invoice balances, payments or product cost; refer those to Finance.
