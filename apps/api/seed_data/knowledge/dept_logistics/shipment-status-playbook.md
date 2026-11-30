# Shipment status playbook

## Dispatch
Dispatch (create_shipment) only processing orders with enough stock. It assigns a tracking number, deducts stock and marks the order shipped. Choose SwiftShip for standard and express, CityRun for same-day.

## Statuses
- in_transit: scanned and moving. out_for_delivery: on the vehicle for today.
- delayed: needs a reason and a new ETA. The customer sees the new date, and any open issue gets a note.
- exception: needs a reason (wrong address, damaged parcel, refused, customs). Support contacts the customer.
- delivered: final for delivery. The order becomes delivered and the return window starts.
- returned: only after delivered. The order becomes returned. Inspect within 2 business days.

## Rules
- A delivered shipment cannot go back to in_transit. A returned shipment is final.
- The new ETA cannot be in the past.
- Update the status the same day the carrier scans. Customers and support read the same record.
