# Quote and Discount Guide (Sales)

## Drafting a quote
- Use the draft_quote tool with the customer name or email, the items (SKU and quantity) and the discount percentage.
- A draft quote is not an order. It reserves no stock and is valid for 14 days.
- The quote shows line prices in EGP, the subtotal, the discount amount and the final total. Check stock flags before promising a delivery date.

## Quote rules
1. Quote in EGP at list price. Do not convert currency.
2. The discount must not exceed the segment cap. Anything above is refused by the tool.
3. For a bigger discount, use request_discount_approval with the quote and a written reason. Never promise it before the decision.
4. Add delivery fees from the Shipping And Delivery document when the customer asks for a total with delivery.

## Discount caps the system enforces
- standard segment: up to 10%.
- premium segment: up to 15%.
- business segment: up to 20%.

## Example
Two Orbit S5 phones at 17,499 EGP is 34,998 EGP. A 10% discount (3,499.80 EGP) gives 31,498.20 EGP, which is inside the premium and business caps and the standard cap.

## Working the pipeline
- sales_pipeline shows orders per stage, open issues and orders stuck in processing for more than 7 days. Chase stale orders first.
- top_customers ranks customers by order count.

## Boundaries
- Sales sees customer contact data, segments and order status. Sales does not see invoice balances, payments or product cost.
