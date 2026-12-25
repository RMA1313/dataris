export const TASK_STATUS_ORDER = [
  'backlog',
  'ready',
  'in_progress',
  'in_review',
  'blocked',
  'completed',
  'cancelled',
] as const

export const KANBAN_COLUMNS = [
  'backlog',
  'ready',
  'in_progress',
  'in_review',
  'completed',
] as const

export const TASK_STATUS_LABELS: Record<string, { fa: string; en: string }> = {
  backlog: { fa: 'صف انتظار', en: 'Backlog' },
  ready: { fa: 'آماده شروع', en: 'Ready' },
  in_progress: { fa: 'در حال انجام', en: 'In progress' },
  blocked: { fa: 'مسدود', en: 'Blocked' },
  in_review: { fa: 'در انتظار بازبینی', en: 'In review' },
  completed: { fa: 'تکمیل‌شده', en: 'Completed' },
  cancelled: { fa: 'لغو‌شده', en: 'Cancelled' },
}

export const PRIORITY_LABELS: Record<string, { fa: string; en: string }> = {
  low: { fa: 'کم', en: 'Low' },
  medium: { fa: 'متوسط', en: 'Medium' },
  high: { fa: 'زیاد', en: 'High' },
  critical: { fa: 'بحرانی', en: 'Critical' },
}

export const PROJECT_TYPE_LABELS: Record<string, { fa: string; en: string }> = {
  internal_asset: { fa: 'توسعه دارایی داخلی', en: 'Internal asset' },
  customer: { fa: 'تحویل به کارفرما', en: 'Customer delivery' },
  rnd: { fa: 'پژوهش و توسعه', en: 'R&D' },
  maintenance: { fa: 'نگهداری و پایش', en: 'Maintenance' },
  acquisition: { fa: 'گردآوری داده', en: 'Acquisition' },
  quality_improvement: { fa: 'بهبود کیفیت', en: 'Quality improvement' },
  product_development: { fa: 'توسعه محصول داده', en: 'Product development' },
}

export const EXECUTION_STATUS_LABELS: Record<string, { fa: string; en: string }> = {
  planning: { fa: 'برنامه‌ریزی', en: 'Planning' },
  active: { fa: 'فعال', en: 'Active' },
  remediation: { fa: 'اصلاح کیفیت', en: 'Remediation' },
  paused: { fa: 'متوقف', en: 'Paused' },
  completed: { fa: 'تکمیل‌شده', en: 'Completed' },
}

export const SCHEDULE_STATUS_LABELS: Record<string, { fa: string; en: string }> = {
  on_track: { fa: 'طبق برنامه', en: 'On track' },
  at_risk: { fa: 'در معرض تأخیر', en: 'At risk' },
  delayed: { fa: 'عقب‌افتاده', en: 'Delayed' },
  completed: { fa: 'خاتمه‌یافته', en: 'Completed' },
  unavailable: { fa: 'بدون زمان‌بندی', en: 'Unscheduled' },
}

export const ACCEPTANCE_STATUS_LABELS: Record<string, { fa: string; en: string }> = {
  not_applicable: { fa: 'موضوعیت ندارد', en: 'N/A' },
  awaiting: { fa: 'منتظر پذیرش', en: 'Awaiting' },
  partial: { fa: 'پذیرش جزئی', en: 'Partial' },
  accepted: { fa: 'پذیرفته‌شده', en: 'Accepted' },
  rejected: { fa: 'نیازمند اصلاح', en: 'Rejected' },
}

export const DATA_TASK_TYPE_LABELS: Record<string, { fa: string; en: string }> = {
  requirements_analysis: { fa: 'تحلیل نیازمندی', en: 'Requirements analysis' },
  source_discovery: { fa: 'کشف منبع', en: 'Source discovery' },
  source_evaluation: { fa: 'ارزیابی منبع', en: 'Source evaluation' },
  data_acquisition: { fa: 'گردآوری داده', en: 'Data acquisition' },
  ingestion: { fa: 'دریافت و بارگذاری', en: 'Ingestion' },
  extraction_ocr_transcription: { fa: 'استخراج / OCR / پیاده‌سازی', en: 'Extraction / OCR' },
  cleaning_normalization: { fa: 'پاک‌سازی و نرمال‌سازی', en: 'Cleaning & normalization' },
  schema_mapping: { fa: 'نگاشت شِما', en: 'Schema mapping' },
  transformation: { fa: 'تبدیل داده', en: 'Transformation' },
  annotation_labeling: { fa: 'برچسب‌گذاری', en: 'Annotation & labeling' },
  entity_resolution: { fa: 'تطبیق موجودیت', en: 'Entity resolution' },
  quality_review: { fa: 'کنترل کیفیت', en: 'Quality review' },
  remediation: { fa: 'رفع نقص', en: 'Remediation' },
  documentation: { fa: 'مستندسازی', en: 'Documentation' },
  packaging: { fa: 'بسته‌بندی', en: 'Packaging' },
  internal_review: { fa: 'بازبینی داخلی', en: 'Internal review' },
  decision_required: { fa: 'نیازمند تصمیم', en: 'Decision required' },
  external_coordination: { fa: 'هماهنگی بیرونی', en: 'External coordination' },
}

export const RELATION_KIND_LABELS: Record<string, { fa: string; en: string }> = {
  input: { fa: 'ورودی', en: 'Input' },
  output: { fa: 'خروجی', en: 'Output' },
  reference: { fa: 'مرجع', en: 'Reference' },
  evidence: { fa: 'شاهد انجام', en: 'Evidence' },
  dependency: { fa: 'وابستگی', en: 'Dependency' },
}

export const ENTITY_KIND_LABELS: Record<string, { fa: string; en: string }> = {
  source: { fa: 'منبع داده', en: 'Source' },
  publisher: { fa: 'ناشر', en: 'Publisher' },
  asset: { fa: 'دارایی داده', en: 'Asset' },
  asset_version: { fa: 'نسخه دارایی', en: 'Asset version' },
  operation: { fa: 'عملیات', en: 'Operation' },
  quality_issue: { fa: 'اشکال کیفیت', en: 'Quality issue' },
  product: { fa: 'محصول داده', en: 'Product' },
  requirement: { fa: 'نیازمندی', en: 'Requirement' },
}

export function getLabel(
  map: Record<string, { fa: string; en: string }>,
  key: string,
  lang: string,
): string {
  const entry = map[key]
  if (!entry) return key
  return lang.startsWith('en') ? entry.en : entry.fa
}
