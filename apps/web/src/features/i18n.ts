import { useCallback } from "react";

import { useI18n } from "../lib/i18n";

const EN = {
  "d.title": "My desk", "d.titleStaff": "Work queues", "d.loading": "Loading…", "d.failed": "Could not load this page.", "d.retry": "Retry", "d.saved": "Saved.", "d.actionFailed": "That did not work.",
  "d.tab.orders": "Orders", "d.tab.addresses": "Addresses", "d.tab.prefs": "Preferences", "d.tab.compare": "Compare", "d.tab.quotes": "Quotes", "d.tab.tickets": "Tickets", "d.tab.shipments": "Shipments", "d.tab.finance": "Finance",
  "d.wait": "Needs approval", "d.confirmNow": "Confirm", "d.cancel": "Cancel", "d.approverNeeded": "A teammate with approval rights must approve this. See Approvals.", "d.confirmed": "Done.", "d.declined": "Cancelled.",
  "o.empty": "No orders yet.", "o.placed": "Placed {date}", "o.track": "Track", "o.hide": "Hide", "o.step.placed": "Placed", "o.step.processing": "Processing", "o.step.shipped": "Shipped", "o.step.in_transit": "In transit", "o.step.out_for_delivery": "Out for delivery", "o.step.delivered": "Delivered",
  "o.cancelled": "This order was cancelled.", "o.lost": "The carrier lost this parcel. We are on it.", "o.returned": "This parcel was returned to us.", "o.eta": "Expected {date}", "o.updates": "Updates",
  "o.return": "Return or exchange", "o.daysLeft": "{n} days left in the return window", "o.notEligible": "Not eligible", "o.reason": "Why?", "o.condition": "Condition", "o.unopened": "Unopened", "o.opened": "Opened", "o.defective": "Defective",
  "o.kind": "Request", "o.kindReturn": "Return", "o.kindExchange": "Exchange", "o.replacement": "Replacement product", "o.pick": "Choose a product", "o.send": "Send request", "o.cases": "Your requests",
  "a.title": "Saved addresses", "a.empty": "No saved addresses.", "a.add": "Add address", "a.label": "Label", "a.recipient": "Recipient", "a.line1": "Street and number", "a.line2": "Apartment, floor", "a.city": "City", "a.governorate": "Governorate", "a.postal": "Postal code", "a.phone": "Phone", "a.default": "Default", "a.makeDefault": "Make default", "a.delete": "Delete", "a.save": "Save address",
  "p.title": "Preferences", "p.language": "Language", "p.currency": "Currency", "p.channel": "Contact me by", "p.window": "Delivery window", "p.notify": "Order updates", "p.marketing": "Offers and news", "p.save": "Save preferences",
  "p.email": "Email", "p.sms": "SMS", "p.whatsapp": "WhatsApp", "p.any": "Any time", "p.morning": "Morning", "p.afternoon": "Afternoon", "p.evening": "Evening",
  "c.title": "Compare products", "c.hint": "Pick 2 to 4 products.", "c.add": "Add product", "c.remove": "Remove {name}", "c.go": "Compare", "c.price": "Price", "c.stock": "Availability", "c.lowest": "Lowest price", "c.mixed": "These products are in different categories.", "c.gap": "Price gap: {amount}",
  "c.in_stock": "In stock", "c.low_stock": "Low stock", "c.out_of_stock": "Out of stock",
  "q.title": "Quote pipeline", "q.draft": "Draft", "q.sent": "Sent", "q.accepted": "Accepted", "q.declined": "Declined", "q.expired": "Expired", "q.win": "Win rate", "q.open": "Open value", "q.new": "New quote", "q.customer": "Customer name or email", "q.items": "Items (SKU x quantity, comma separated)", "q.discount": "Discount %", "q.notes": "Notes", "q.create": "Create draft", "q.send": "Send", "q.accept": "Won", "q.decline": "Lost", "q.validUntil": "Valid until {date}", "q.none": "Nothing here",
  "t.title": "Ticket queue", "t.breached": "Breached", "t.response_overdue": "Response overdue", "t.at_risk": "At risk", "t.on_track": "On track", "t.with_finance": "With finance", "t.due": "Due {date}", "t.take": "Take it", "t.respond": "Mark responded", "t.resolve": "Resolve", "t.priority": "Priority", "t.empty": "No open tickets.", "t.target": "Targets: P1 {a}, P2 {b}, P3 {c}, P4 {d}",
  "s.title": "Shipment exceptions", "s.empty": "No exceptions.", "s.late": "{n} days late", "s.unhandled": "{n} not yet handled", "s.critical": "Critical", "s.high": "High", "s.watch": "Watch", "s.resolution": "Action", "s.note": "What was done", "s.apply": "Record", "s.handled": "Handled: {what}",
  "s.reship": "Re-ship", "s.hold_at_hub": "Hold at hub", "s.contact_customer": "Contacted customer", "s.claim_carrier": "Carrier claim",
  "f.title": "Finance queue", "f.refunds": "Refunds waiting", "f.invoices": "Open invoices", "f.approve": "Approve", "f.reject": "Reject", "f.noRefunds": "No refunds waiting.", "f.overdue": "{n} days overdue", "f.dueSoon": "Not yet due", "f.waiting": "waiting {n} h", "f.outstanding": "Outstanding",
} as const;
export type FKey = keyof typeof EN;

const AR: Record<FKey, string> = {
  "d.title": "مكتبي", "d.titleStaff": "قوائم العمل", "d.loading": "جارٍ التحميل…", "d.failed": "تعذر تحميل الصفحة.", "d.retry": "إعادة المحاولة", "d.saved": "تم الحفظ.", "d.actionFailed": "لم تنجح العملية.",
  "d.tab.orders": "الطلبات", "d.tab.addresses": "العناوين", "d.tab.prefs": "التفضيلات", "d.tab.compare": "مقارنة", "d.tab.quotes": "عروض الأسعار", "d.tab.tickets": "التذاكر", "d.tab.shipments": "الشحنات", "d.tab.finance": "المالية",
  "d.wait": "بانتظار الموافقة", "d.confirmNow": "تأكيد", "d.cancel": "إلغاء", "d.approverNeeded": "يجب أن يوافق زميل لديه صلاحية. راجع صفحة الموافقات.", "d.confirmed": "تم.", "d.declined": "تم الإلغاء.",
  "o.empty": "لا توجد طلبات بعد.", "o.placed": "تم الطلب في {date}", "o.track": "تتبع", "o.hide": "إخفاء", "o.step.placed": "تم الطلب", "o.step.processing": "قيد المعالجة", "o.step.shipped": "تم الشحن", "o.step.in_transit": "في الطريق", "o.step.out_for_delivery": "خرج للتسليم", "o.step.delivered": "تم التسليم",
  "o.cancelled": "تم إلغاء هذا الطلب.", "o.lost": "فقد شركة الشحن هذا الطرد ونحن نتابع.", "o.returned": "تم إرجاع الطرد إلينا.", "o.eta": "الوصول المتوقع {date}", "o.updates": "التحديثات",
  "o.return": "إرجاع أو استبدال", "o.daysLeft": "متبقي {n} يوم في مدة الإرجاع", "o.notEligible": "غير مؤهل", "o.reason": "السبب", "o.condition": "الحالة", "o.unopened": "غير مفتوح", "o.opened": "مفتوح", "o.defective": "معيب",
  "o.kind": "نوع الطلب", "o.kindReturn": "إرجاع", "o.kindExchange": "استبدال", "o.replacement": "المنتج البديل", "o.pick": "اختر منتجًا", "o.send": "إرسال الطلب", "o.cases": "طلباتك",
  "a.title": "العناوين المحفوظة", "a.empty": "لا توجد عناوين محفوظة.", "a.add": "إضافة عنوان", "a.label": "التسمية", "a.recipient": "المستلم", "a.line1": "الشارع والرقم", "a.line2": "الشقة، الدور", "a.city": "المدينة", "a.governorate": "المحافظة", "a.postal": "الرمز البريدي", "a.phone": "الهاتف", "a.default": "الافتراضي", "a.makeDefault": "اجعله افتراضيًا", "a.delete": "حذف", "a.save": "حفظ العنوان",
  "p.title": "التفضيلات", "p.language": "اللغة", "p.currency": "العملة", "p.channel": "تواصل معي عبر", "p.window": "وقت التسليم", "p.notify": "تحديثات الطلب", "p.marketing": "العروض والأخبار", "p.save": "حفظ التفضيلات",
  "p.email": "البريد", "p.sms": "رسالة نصية", "p.whatsapp": "واتساب", "p.any": "أي وقت", "p.morning": "صباحًا", "p.afternoon": "بعد الظهر", "p.evening": "مساءً",
  "c.title": "مقارنة المنتجات", "c.hint": "اختر من 2 إلى 4 منتجات.", "c.add": "إضافة منتج", "c.remove": "إزالة {name}", "c.go": "قارن", "c.price": "السعر", "c.stock": "التوفر", "c.lowest": "أقل سعر", "c.mixed": "هذه المنتجات من فئات مختلفة.", "c.gap": "فرق السعر: {amount}",
  "c.in_stock": "متوفر", "c.low_stock": "كمية قليلة", "c.out_of_stock": "غير متوفر",
  "q.title": "مسار عروض الأسعار", "q.draft": "مسودة", "q.sent": "مرسل", "q.accepted": "مقبول", "q.declined": "مرفوض", "q.expired": "منتهي", "q.win": "نسبة الفوز", "q.open": "القيمة المفتوحة", "q.new": "عرض سعر جديد", "q.customer": "اسم العميل أو بريده", "q.items": "الأصناف (SKU x الكمية، مفصولة بفواصل)", "q.discount": "الخصم %", "q.notes": "ملاحظات", "q.create": "إنشاء مسودة", "q.send": "إرسال", "q.accept": "تم الفوز", "q.decline": "خسارة", "q.validUntil": "صالح حتى {date}", "q.none": "لا شيء هنا",
  "t.title": "قائمة التذاكر", "t.breached": "تجاوز الهدف", "t.response_overdue": "الرد متأخر", "t.at_risk": "مهدد", "t.on_track": "ضمن الهدف", "t.with_finance": "لدى المالية", "t.due": "الموعد {date}", "t.take": "استلام", "t.respond": "تم الرد", "t.resolve": "حل", "t.priority": "الأولوية", "t.empty": "لا توجد تذاكر مفتوحة.", "t.target": "الأهداف: P1 {a}، P2 {b}، P3 {c}، P4 {d}",
  "s.title": "استثناءات الشحن", "s.empty": "لا توجد استثناءات.", "s.late": "متأخرة {n} يوم", "s.unhandled": "{n} لم تُعالج بعد", "s.critical": "حرج", "s.high": "مرتفع", "s.watch": "مراقبة", "s.resolution": "الإجراء", "s.note": "ما تم تنفيذه", "s.apply": "تسجيل", "s.handled": "تمت المعالجة: {what}",
  "s.reship": "إعادة الشحن", "s.hold_at_hub": "احتجاز في المركز", "s.contact_customer": "تم الاتصال بالعميل", "s.claim_carrier": "مطالبة لشركة الشحن",
  "f.title": "قائمة المالية", "f.refunds": "استردادات بالانتظار", "f.invoices": "فواتير مفتوحة", "f.approve": "موافقة", "f.reject": "رفض", "f.noRefunds": "لا توجد استردادات بالانتظار.", "f.overdue": "متأخرة {n} يوم", "f.dueSoon": "لم يحن موعدها", "f.waiting": "بالانتظار {n} ساعة", "f.outstanding": "المتبقي",
};

export function useFt() {
  const { lang } = useI18n();
  const ft = useCallback((key: FKey, vars?: Record<string, string | number>) => {
    let text: string = (lang === "ar" ? AR : EN)[key];
    for (const [k, v] of Object.entries(vars ?? {})) text = text.replace(`{${k}}`, String(v));
    return text;
  }, [lang]);
  return { ft, lang };
}
