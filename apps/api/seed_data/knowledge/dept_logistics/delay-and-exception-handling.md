# Delay and exception handling

## When a parcel is late
1. Run delayed_shipments each morning. Shipments 2 or more business days past ETA need a carrier investigation.
2. Contact the carrier, then update the shipment: delayed, with the reason and the new ETA.
3. After 5 days late tell support so they can offer a re-ship or refund. After 10 business days without a scan declare the parcel lost.

## Exceptions
- Wrong or incomplete address: hold the parcel, add a note to the issue, support contacts the customer, then update to in_transit with the corrected delivery.
- Damaged in transit: mark exception, photograph on return, support arranges a re-ship at no cost.
- Customer absent: two delivery attempts, then exception and return to the warehouse.

## Communication
Support owns the conversation with the customer. Logistics writes a clear internal note with the cause and the next date; support turns it into a customer message.
