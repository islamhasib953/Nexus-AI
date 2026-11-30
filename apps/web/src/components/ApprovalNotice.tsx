import { ApprovalRequired } from "../api/client";
import { useI18n } from "../lib/i18n";

// Shown by admin screens when a REST action answered 202: nothing changed yet, it waits for a decision on the Approvals page.
export default function ApprovalNotice({ info }: { info: ApprovalRequired }) {
  const { t } = useI18n();
  const mode = info.mode === "confirm_staff" ? "ap.noticeConfirmStaff" : info.mode === "staff_approval" ? "ap.noticeStaff" : "ap.noticeConfirm";
  return (
    <p className="notice notice--pending" role="status" data-approval={info.approval_id}>
      <b>{t("ap.pendingTitle")}</b> <span dir="auto">{info.summary || info.action || ""}</span> {t(mode)}
    </p>
  );
}
