import type { Lang } from "./i18n";

export type RoleProfile = {
  label: Record<Lang, string>;
  kicker: Record<Lang, string>;
  intro: Record<Lang, string>;
  prompts: Record<Lang, string[]>;
};

const CUSTOMER: RoleProfile = {
  label: { en: "Customer", ar: "عميل" },
  kicker: { en: "Your orders, in one place", ar: "طلباتك في مكان واحد" },
  intro: {
    en: "Ask about your orders, delivery, returns or prices. Attach a receipt or warranty and ask about it. Your files stay private to you.",
    ar: "اسأل عن طلباتك أو التوصيل أو الإرجاع أو الأسعار. أرفق إيصالًا أو ضمانًا واسأل عنه. ملفاتك تبقى خاصة بك.",
  },
  prompts: {
    en: ["Where is my order?", "Show my recent orders", "What is the return policy?", "How much is the AeroBook 14 Laptop?"],
    ar: ["أين طلبي؟", "اعرض لي طلباتي الأخيرة", "ما هي سياسة الإرجاع؟", "كم سعر AeroBook 14؟"],
  },
};

export const ROLE_PROFILES: Record<string, RoleProfile> = {
  customer: CUSTOMER,
  sales: {
    label: { en: "Sales", ar: "المبيعات" },
    kicker: { en: "Pipeline and products", ar: "المبيعات والمنتجات" },
    intro: {
      en: "Look up customers, order history and what is selling. Prices and margins are shown for your role.",
      ar: "ابحث عن العملاء وسجل الطلبات والأكثر مبيعًا. تظهر الأسعار والهوامش حسب صلاحيات دورك.",
    },
    prompts: {
      en: ["Show me the top selling products", "Tell me about customer Ana Mostafa", "Price and margin for the Orbit S5 Smartphone", "Show open orders"],
      ar: ["اعرض أكثر المنتجات مبيعًا", "أخبرني عن العميلة Ana Mostafa", "السعر والهامش لهاتف Orbit S5", "اعرض الطلبات المفتوحة"],
    },
  },
  finance: {
    label: { en: "Finance", ar: "المالية" },
    kicker: { en: "Invoices and collections", ar: "الفواتير والتحصيل" },
    intro: {
      en: "Check balances, unpaid invoices and revenue. Every figure comes from the ledger, not from the model.",
      ar: "راجع الأرصدة والفواتير غير المدفوعة والإيرادات. كل رقم يأتي من السجلات وليس من النموذج.",
    },
    prompts: {
      en: ["Summarize unpaid invoices", "Outstanding balance for Ana Mostafa", "Revenue summary", "List overdue invoices"],
      ar: ["لخّص الفواتير غير المدفوعة", "الرصيد المستحق على Ana Mostafa", "ملخص الإيرادات", "اعرض الفواتير المتأخرة"],
    },
  },
  support: {
    label: { en: "Support", ar: "الدعم" },
    kicker: { en: "Tickets and order problems", ar: "التذاكر ومشكلات الطلبات" },
    intro: {
      en: "Open issues, order lookups and customer profiles, with the policy text that applies.",
      ar: "المشكلات المفتوحة وبحث الطلبات وملفات العملاء مع السياسة المطبقة.",
    },
    prompts: {
      en: ["Which tickets are open?", "Tell me about customer Omar", "What is the refund policy?", "Show open orders"],
      ar: ["ما هي التذاكر المفتوحة؟", "أخبرني عن العميل Omar", "ما هي سياسة الاسترداد؟", "اعرض الطلبات المفتوحة"],
    },
  },
  logistics: {
    label: { en: "Logistics", ar: "اللوجستيات" },
    kicker: { en: "Shipments and stock", ar: "الشحنات والمخزون" },
    intro: {
      en: "Follow shipments, delays and low stock levels across warehouses.",
      ar: "تابع الشحنات والتأخيرات ومستويات المخزون المنخفضة.",
    },
    prompts: {
      en: ["Which shipments are delayed?", "Show shipments in transit", "Which products are low on stock?", "Stock of SoundPod Wireless Earbuds"],
      ar: ["ما هي الشحنات المتأخرة؟", "اعرض الشحنات قيد النقل", "ما المنتجات منخفضة المخزون؟", "مخزون سماعات SoundPod"],
    },
  },
  admin: {
    label: { en: "Admin", ar: "المشرف" },
    kicker: { en: "Everything, with the audit trail", ar: "كل شيء مع سجل التدقيق" },
    intro: {
      en: "Full access across departments. Use the Admin page for users, knowledge and service health.",
      ar: "وصول كامل عبر الأقسام. استخدم صفحة الإدارة للمستخدمين والمعرفة وحالة الخدمة.",
    },
    prompts: {
      en: ["Revenue summary", "Which tickets are open?", "Which shipments are delayed?", "Show me the top selling products"],
      ar: ["ملخص الإيرادات", "ما هي التذاكر المفتوحة؟", "ما هي الشحنات المتأخرة؟", "اعرض أكثر المنتجات مبيعًا"],
    },
  },
};

export const roleProfile = (role: string): RoleProfile => ROLE_PROFILES[role] ?? CUSTOMER;
