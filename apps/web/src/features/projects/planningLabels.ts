export interface LabelPair {
  fa: string
  en: string
}

export function pLabel(map: Record<string, LabelPair>, key: string, lang: string): string {
  const entry = map[key]
  if (!entry) return key
  return lang.startsWith('en') ? entry.en : entry.fa
}

export const LIFECYCLE_LABELS: Record<string, LabelPair> = {
  draft: { fa: 'پیش‌نویس', en: 'Draft' },
  planning: { fa: 'در حال برنامه‌ریزی', en: 'Planning' },
  active: { fa: 'فعال', en: 'Active' },
  paused: { fa: 'متوقف', en: 'Paused' },
  completed: { fa: 'تکمیل‌شده', en: 'Completed' },
  cancelled: { fa: 'لغوشده', en: 'Cancelled' },
  archived: { fa: 'بایگانی‌شده', en: 'Archived' },
}

export const DEP_TYPE_LABELS: Record<string, LabelPair> = {
  FS: { fa: 'پایان به شروع (FS)', en: 'Finish-to-Start (FS)' },
  SS: { fa: 'شروع به شروع (SS)', en: 'Start-to-Start (SS)' },
  FF: { fa: 'پایان به پایان (FF)', en: 'Finish-to-Finish (FF)' },
}

export const RISK_PROB_LABELS: Record<string, LabelPair> = {
  low: { fa: 'کم', en: 'Low' },
  medium: { fa: 'متوسط', en: 'Medium' },
  high: { fa: 'زیاد', en: 'High' },
}

export const RISK_IMPACT_LABELS: Record<string, LabelPair> = {
  low: { fa: 'کم', en: 'Low' },
  medium: { fa: 'متوسط', en: 'Medium' },
  high: { fa: 'زیاد', en: 'High' },
  critical: { fa: 'بحرانی', en: 'Critical' },
}

export const RISK_STATUS_LABELS: Record<string, LabelPair> = {
  open: { fa: 'باز', en: 'Open' },
  monitoring: { fa: 'در حال پایش', en: 'Monitoring' },
  mitigated: { fa: 'کاهش‌یافته', en: 'Mitigated' },
  converted_to_issue: { fa: 'تبدیل‌شده به مسئله', en: 'Converted to issue' },
  closed: { fa: 'بسته', en: 'Closed' },
}

export const ISSUE_STATUS_LABELS: Record<string, LabelPair> = {
  open: { fa: 'باز', en: 'Open' },
  in_progress: { fa: 'در حال پیگیری', en: 'In progress' },
  resolved: { fa: 'برطرف‌شده', en: 'Resolved' },
  reopened: { fa: 'بازگشایی‌شده', en: 'Reopened' },
}

export const BLOCKER_CAUSE_LABELS: Record<string, LabelPair> = {
  missing_input: { fa: 'کمبود داده ورودی', en: 'Missing input' },
  delayed_source: { fa: 'تأخیر یا تغییر منبع', en: 'Delayed/drifted source' },
  missing_access: { fa: 'نبود مجوز دسترسی', en: 'Missing access' },
  upstream_activity: { fa: 'فعالیت بالادستی', en: 'Upstream activity' },
  external_response: { fa: 'انتظار پاسخ بیرونی', en: 'External response' },
  quality_issue: { fa: 'اشکال کیفیت', en: 'Quality issue' },
  processing_failure: { fa: 'خطای پردازش', en: 'Processing failure' },
  resource_shortage: { fa: 'کمبود ظرفیت', en: 'Resource shortage' },
  other: { fa: 'سایر', en: 'Other' },
}

export const DATA_RELATION_LABELS: Record<string, LabelPair> = {
  input_asset: { fa: 'دارایی ورودی', en: 'Input asset' },
  pinned_version: { fa: 'نسخه قفل‌شده', en: 'Pinned version' },
  reference_data: { fa: 'داده مرجع', en: 'Reference data' },
  external_source: { fa: 'منبع بیرونی', en: 'External source' },
  generated_output: { fa: 'خروجی تولیدشده', en: 'Generated output' },
  processing_dependency: { fa: 'وابستگی پردازشی', en: 'Processing dependency' },
  quality_evidence: { fa: 'شواهد کیفیت', en: 'Quality evidence' },
  deliverable_input: { fa: 'ورودی تحویل', en: 'Deliverable input' },
  reused_asset: { fa: 'استفاده مجدد سازمانی', en: 'Reused asset' },
}

export const DELIVERABLE_READINESS_LABELS: Record<string, LabelPair> = {
  ready: { fa: 'آماده تحویل', en: 'Ready' },
  not_ready: { fa: 'غیرآماده', en: 'Not ready' },
  partial_unknown: { fa: 'ناقص / نامشخص', en: 'Partial / unknown' },
}

export const CONDITION_STATE_LABELS: Record<string, LabelPair> = {
  met: { fa: 'برآورده‌شده', en: 'Met' },
  unmet: { fa: 'برآورده‌نشده', en: 'Unmet' },
  unknown: { fa: 'نامشخص', en: 'Unknown' },
  not_applicable: { fa: 'نامرتبط', en: 'N/A' },
}

export const WEIGHT_METHOD_LABELS: Record<string, LabelPair> = {
  approved_task_weight: { fa: 'وزن مصوب فعالیت', en: 'Approved task weight' },
  approved_effort: { fa: 'تلاش برآوردی مصوب', en: 'Approved effort' },
  equal_weight: { fa: 'وزن مساوی صریح', en: 'Explicit equal weight' },
}

export const SCHEDULE_STATE_LABELS: Record<string, LabelPair> = {
  behind_schedule: { fa: 'عقب از خط مبنا', en: 'Behind baseline' },
  overdue: { fa: 'دارای تأخیر (گذشته از موعد)', en: 'Overdue' },
  ahead: { fa: 'جلوتر از خط مبنا', en: 'Ahead of baseline' },
  on_track: { fa: 'مطابق برنامه', en: 'On track' },
  unscheduled: { fa: 'زمان‌بندی‌نشده', en: 'Unscheduled' },
  unable_to_forecast: { fa: 'غیرقابل پیش‌بینی', en: 'Unable to forecast' },
  continuous: { fa: 'نگهداری پیوسته', en: 'Continuous maintenance' },
}

export const SCOPE_CHANGE_LABELS: Record<string, LabelPair> = {
  proposed: { fa: 'پیشنهاد باز', en: 'Proposed' },
  approved: { fa: 'تصویب‌شده', en: 'Approved' },
  rejected: { fa: 'ردشده', en: 'Rejected' },
  withdrawn: { fa: 'پس‌گرفته‌شده', en: 'Withdrawn' },
}

export const ACCEPTANCE_DIM_LABELS: Record<string, LabelPair> = {
  accepted: { fa: 'پذیرفته‌شده', en: 'Accepted' },
  partial: { fa: 'پذیرش جزئی', en: 'Partial' },
  rejected: { fa: 'ردشده', en: 'Rejected' },
  awaiting: { fa: 'در انتظار پذیرش', en: 'Awaiting acceptance' },
  not_applicable: { fa: 'نامرتبط (داخلی)', en: 'N/A (internal)' },
}
