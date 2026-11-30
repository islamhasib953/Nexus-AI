# Stock and reorder procedure

## Reorder points
Fast movers (Accessories, Audio, Phones): reorder at 15 units or fewer. Slow movers (everything else): reorder at 5 units or fewer. stock_check shows the stock and the point for one SKU. low_stock lists all products under a threshold.

## Requests
- Reorder: request_reorder with SKU, quantity and reason. An admin or finance approves it. When goods arrive, book them with receive_reorder (partial deliveries are allowed up to the ordered quantity).
- Adjustment: request_stock_adjustment with a positive or negative number and a reason (count correction, damage, found stock). An admin approves. Stock can never go below zero. Adjustments up to 1000 units either way.
- Every request, approval and stock change is audited with the person who made it.

## Weekly report
Every week send the list of products below their reorder point to sales and finance.

## Dispatch and stock
Dispatching an order deducts stock. If stock is short, the dispatch is refused: request a reorder or an adjustment first.
