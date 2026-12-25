export const RESEARCH_STATUS_LABELS: Record<string, { fa: string; en: string }> = {
  newly_identified: { fa: 'تازه‌شناسایی‌شده', en: 'Newly identified' },
  under_investigation: { fa: 'در حال بررسی', en: 'Under investigation' },
  documented: { fa: 'مستندسازی‌شده', en: 'Documented' },
  assessed: { fa: 'ارزیابی‌شده', en: 'Assessed' },
  rejected_for_purpose: { fa: 'نامناسب برای هدف فعلی', en: 'Not suitable for purpose' },
}

export const LIFECYCLE_STATUS_LABELS: Record<string, { fa: string; en: string }> = {
  active: { fa: 'فعال', en: 'Active' },
  suspended: { fa: 'موقتی / معلق', en: 'Suspended' },
  retired: { fa: 'بازنشسته', en: 'Retired' },
  archived: { fa: 'بایگانی‌شده', en: 'Archived' },
}

export const ACCESSIBILITY_LABELS: Record<string, { fa: string; en: string }> = {
  unknown: { fa: 'بررسی‌نشده', en: 'Unverified' },
  observed_accessible: { fa: 'مشاهده‌شده در دسترس', en: 'Observed accessible' },
  observed_degraded: { fa: 'دسترس‌پذیری ناپایدار', en: 'Observed degraded' },
  observed_unavailable: { fa: 'خارج از دسترس', en: 'Observed unavailable' },
}

export const ACQUISITION_DERIVED_LABELS: Record<string, { fa: string; en: string }> = {
  never_acquired: { fa: 'بدون دریافت قبلی', en: 'Never acquired' },
  acquisition_planned: { fa: 'دریافت برنامه‌ریزی‌شده', en: 'Planned' },
  acquisition_in_progress: { fa: 'در حال دریافت', en: 'In progress' },
  previously_acquired: { fa: 'قبلاً دریافت‌شده', en: 'Previously acquired' },
  last_acquisition_failed: { fa: 'خطا در آخرین دریافت', en: 'Last run failed' },
}

export const ACCESS_METHOD_LABELS: Record<string, { fa: string; en: string }> = {
  direct_file: { fa: 'فایل مستقیم', en: 'Direct file' },
  bulk_archive: { fa: 'بسته آرشیوی یکجا', en: 'Bulk archive' },
  rest_api: { fa: 'رابط برنامه‌نویسی (REST API)', en: 'REST API' },
  other_api: { fa: 'سایر رابط‌های برنامه‌نویسی', en: 'Other API' },
  web_page: { fa: 'صفحه وب', en: 'Web page' },
  search_portal: { fa: 'پرتال جستجو', en: 'Search portal' },
  spatial_service: { fa: 'سرویس مکانی (WMS/WFS)', en: 'Spatial service' },
  database: { fa: 'پایگاه داده', en: 'Database' },
  public_repository: { fa: 'مخزن عمومی', en: 'Public repository' },
  manual_request: { fa: 'مکاتبه / درخواست دستی', en: 'Manual request' },
  subscription: { fa: 'اشتراکی', en: 'Subscription' },
  internal_system: { fa: 'سامانه داخلی', en: 'Internal system' },
  network_location: { fa: 'نشانی شبکه داخلی', en: 'Network location' },
  physical_transfer: { fa: 'انتقال فیزیکی', en: 'Physical transfer' },
  other: { fa: 'سایر روش‌ها', en: 'Other' },
}

export const AUTH_LABELS: Record<string, { fa: string; en: string }> = {
  none: { fa: 'بدون نیاز', en: 'None' },
  registration: { fa: 'ثبت‌نام ساده', en: 'Registration' },
  api_key_org: { fa: 'کلید API سازمانی', en: 'Org API key' },
  institutional_agreement: { fa: 'توافق‌نامه سازمانی', en: 'Institutional agreement' },
  internal_access: { fa: 'دسترسی داخلی', en: 'Internal access' },
  unknown: { fa: 'نامشخص', en: 'Unknown' },
}

export const MODALITY_LABELS: Record<string, { fa: string; en: string }> = {
  tabular: { fa: 'جدولی', en: 'Tabular' },
  time_series: { fa: 'سری زمانی', en: 'Time series' },
  document: { fa: 'اسنادی / متنی', en: 'Document' },
  geospatial: { fa: 'مکانی', en: 'Geospatial' },
  graph: { fa: 'گراف', en: 'Graph' },
  audio: { fa: 'صوتی', en: 'Audio' },
  images_and_video: { fa: 'تصویر و ویدیو', en: 'Images & video' },
  other: { fa: 'سایر', en: 'Other' },
}

export const SOURCE_TYPE_LABELS: Record<string, { fa: string; en: string }> = {
  data_portal: { fa: 'درگاه داده', en: 'Data portal' },
  api: { fa: 'سرویس API', en: 'API' },
  database: { fa: 'پایگاه داده', en: 'Database' },
  publication: { fa: 'انتشارات / گزارش', en: 'Publication' },
  registry: { fa: 'ثبت و رجیستری', en: 'Registry' },
  archive: { fa: 'آرشیو', en: 'Archive' },
  open_repo: { fa: 'مخزن باز', en: 'Open repository' },
  file_feed: { fa: 'مجموعه فایل / فید', en: 'File feed' },
  sensor_stream: { fa: 'جریان حسگر', en: 'Sensor stream' },
  external_partner: { fa: 'شریک بیرونی', en: 'External partner' },
  internal_source: { fa: 'منبع داخلی', en: 'Internal source' },
  survey: { fa: 'پیمایش / سرشماری', en: 'Survey' },
}

export const PUBLISHER_TYPE_LABELS: Record<string, { fa: string; en: string }> = {
  national_stat: { fa: 'مرکز آمار ملی', en: 'National statistical office' },
  international_org: { fa: 'سازمان بین‌المللی', en: 'International org' },
  ministry: { fa: 'وزارتخانه / دستگاه دولتی', en: 'Ministry / Gov' },
  research_institute: { fa: 'پژوهشکده / مؤسسه', en: 'Research institute' },
  commercial_vendor: { fa: 'تأمین‌کننده تجاری', en: 'Commercial vendor' },
  internal_unit: { fa: 'واحد داخلی', en: 'Internal unit' },
  community: { fa: 'پروژه جامعه‌محور', en: 'Community project' },
}

export const PUBLISHER_ROLE_LABELS: Record<string, { fa: string; en: string }> = {
  producer: { fa: 'تولیدکننده', en: 'Producer' },
  publisher: { fa: 'ناشر رسمی', en: 'Publisher' },
  distributor: { fa: 'توزیع‌کننده', en: 'Distributor' },
  maintainer: { fa: 'نگهدارنده', en: 'Maintainer' },
  republisher: { fa: 'بازنشرکننده', en: 'Republisher' },
}

export const PLATFORM_TYPE_LABELS: Record<string, { fa: string; en: string }> = {
  statistical_portal: { fa: 'پرتال آماری', en: 'Statistical portal' },
  open_data_portal: { fa: 'درگاه داده باز', en: 'Open data portal' },
  research_repository: { fa: 'مخزن پژوهشی', en: 'Research repository' },
  data_marketplace: { fa: 'بازارچه داده', en: 'Data marketplace' },
  api_platform: { fa: 'سکوی API', en: 'API platform' },
  gis_portal: { fa: 'سامانه مکانی (GIS)', en: 'GIS portal' },
  document_repository: { fa: 'مخزن اسناد', en: 'Document repository' },
  digital_archive: { fa: 'آرشیو دیجیتال', en: 'Digital archive' },
  institutional_website: { fa: 'وبگاه سازمانی', en: 'Institutional website' },
  internal_system: { fa: 'سکوی داخلی', en: 'Internal system' },
}

export const REUSE_STATUS_LABELS: Record<string, { fa: string; en: string }> = {
  unknown: { fa: 'نامشخص', en: 'Unknown' },
  unassessed: { fa: 'ارزیابی‌نشده', en: 'Unassessed' },
  allowed_internal: { fa: 'مجاز برای استفاده داخلی', en: 'Allowed internal' },
  restricted_project: { fa: 'محدود به پروژه مشخص', en: 'Project restricted' },
  requires_approval: { fa: 'نیازمند تأیید مجوز', en: 'Requires approval' },
}

export const GEO_LEVEL_LABELS: Record<string, { fa: string; en: string }> = {
  global: { fa: 'جهانی', en: 'Global' },
  multinational: { fa: 'چندکشوری', en: 'Multinational' },
  region: { fa: 'منطقه‌ای', en: 'Regional' },
  country: { fa: 'ملی / کشوری', en: 'Country' },
  admin_1: { fa: 'استانی', en: 'Province / Admin 1' },
  admin_2: { fa: 'شهرستانی', en: 'County / Admin 2' },
  city: { fa: 'شهری', en: 'City' },
  local: { fa: 'محلی / نقطه‌ای', en: 'Local / Site' },
  custom: { fa: 'دامنه سفارشی', en: 'Custom' },
  unknown: { fa: 'نامشخص', en: 'Unknown' },
  not_applicable: { fa: 'نامربوط', en: 'N/A' },
}

export const TEMPORAL_MATCH_LABELS: Record<string, { fa: string; en: string }> = {
  full: { fa: 'پوشش کامل', en: 'Full match' },
  overlap: { fa: 'هم‌پوشانی جزئی', en: 'Partial overlap' },
  unknown: { fa: 'بازه نامشخص', en: 'Coverage unknown' },
  no_match: { fa: 'خارج از بازه', en: 'Outside range' },
}

export const DUPLICATE_REASON_LABELS: Record<string, { fa: string; en: string }> = {
  same_locator: { fa: 'نشانی اینترنتی مشترک', en: 'Matching locator' },
  same_external_id: { fa: 'شناسه بیرونی مشترک', en: 'Matching external ID' },
  similar_title: { fa: 'عنوان بسیار مشابه', en: 'Similar title' },
  same_acronym_publisher: { fa: 'نام اختصاری و ناشر مشترک', en: 'Same acronym & publisher' },
}

export const ASSESSMENT_DIMENSION_LABELS: Record<string, { fa: string; en: string }> = {
  credibility: { fa: 'اعتبار و اصالت', en: 'Credibility' },
  content_suitability: { fa: 'تناسب محتوایی', en: 'Content suitability' },
  acquisition_usability: { fa: 'قابلیت دریافت و استفاده', en: 'Acquisition usability' },
  reliability: { fa: 'پایداری و تداوم', en: 'Reliability' },
}

export const CRITERION_OUTCOME_LABELS: Record<string, { fa: string; en: string }> = {
  meets: { fa: 'برآورده‌شده', en: 'Meets' },
  partially_meets: { fa: 'برآورده جزئی', en: 'Partially meets' },
  does_not_meet: { fa: 'برآورده‌نشده', en: 'Does not meet' },
  insufficient_evidence: { fa: 'شواهد ناکافی', en: 'Insufficient evidence' },
  not_applicable: { fa: 'نامربوط', en: 'N/A' },
}

export const ASSESSMENT_CONCLUSION_LABELS: Record<string, { fa: string; en: string }> = {
  suitable: { fa: 'مناسب برای این هدف', en: 'Suitable' },
  suitable_with_limits: { fa: 'مناسب با محدودیت', en: 'Suitable with limits' },
  needs_investigation: { fa: 'نیازمند بررسی بیشتر', en: 'Needs investigation' },
  unsuitable: { fa: 'نامناسب برای این هدف', en: 'Unsuitable' },
}

export const COMPARISON_CONCLUSION_LABELS: Record<string, { fa: string; en: string }> = {
  single_preferred: { fa: 'انتخاب یک منبع ترجیحی', en: 'Single preferred' },
  complementary_set: { fa: 'ترکیب مکمل چند منبع', en: 'Complementary set' },
  preferred_with_fallback: { fa: 'منبع اصلی همراه با پشتیبان', en: 'Preferred with fallback' },
  investigate_further: { fa: 'نیاز به بررسی بیشتر', en: 'Investigate further' },
  deferred: { fa: 'تعویق تصمیم', en: 'Deferred' },
  reject_for_purpose: { fa: 'رد برای هدف فعلی', en: 'Reject for purpose' },
}

export const VARIABLE_STATE_LABELS: Record<string, { fa: string; en: string }> = {
  confirmed_equivalent: { fa: 'هم‌ارز تأییدشده', en: 'Confirmed equivalent' },
  potentially_related: { fa: 'احتمالاً مرتبط', en: 'Potentially related' },
  present: { fa: 'موجود', en: 'Present' },
  missing_verified: { fa: 'ناموجود در فهرست اعلام‌شده', en: 'Missing (verified)' },
  unknown: { fa: 'نامشخص (اعلام‌نشده)', en: 'Unknown' },
}

export const DUPLICATE_OUTCOME_LABELS: Record<string, { fa: string; en: string }> = {
  confirmed_duplicate: { fa: 'تکراری تأییدشده (غیرتخریبی)', en: 'Confirmed duplicate' },
  potential_duplicate: { fa: 'احتمال تکراری', en: 'Potential duplicate' },
  related_distinct: { fa: 'مرتبط اما متمایز', en: 'Related distinct' },
  different_edition: { fa: 'ویرایش متفاوت', en: 'Different edition' },
  different_geo: { fa: 'پوشش جغرافیایی متفاوت', en: 'Different geo' },
  different_temporal: { fa: 'بازه زمانی متفاوت', en: 'Different temporal' },
  republished: { fa: 'بازنشر از منبع دیگر', en: 'Republished' },
  complementary: { fa: 'مکمل یکدیگر', en: 'Complementary' },
  not_related: { fa: 'نامرتبط', en: 'Not related' },
  insufficient_evidence: { fa: 'شواهد ناکافی', en: 'Insufficient evidence' },
}

export const RELATIONSHIP_TYPE_LABELS: Record<string, { fa: string; en: string }> = {
  original_of: { fa: 'منبع اصلیِ', en: 'Original of' },
  republishes: { fa: 'بازنشرکنندهِ', en: 'Republishes' },
  derived_from: { fa: 'برگرفته از', en: 'Derived from' },
  alternative_to: { fa: 'جایگزین برای', en: 'Alternative to' },
  complementary_to: { fa: 'مکمل برای', en: 'Complementary to' },
  overlaps_with: { fa: 'هم‌پوشانی با', en: 'Overlaps with' },
  duplicate_of: { fa: 'تکراریِ (ارجاع کانونیک)', en: 'Duplicate of' },
  supersedes: { fa: 'جایگزین زمانیِ', en: 'Supersedes' },
  predecessor_of: { fa: 'پیشینیِ', en: 'Predecessor of' },
  alternate_access_of: { fa: 'روش دسترسی جایگزین برای', en: 'Alternate access of' },
}

export const PUBLICATION_PATTERN_LABELS: Record<string, { fa: string; en: string }> = {
  daily: { fa: 'روزانه', en: 'Daily' },
  weekly: { fa: 'هفتگی', en: 'Weekly' },
  monthly: { fa: 'ماهانه', en: 'Monthly' },
  quarterly: { fa: 'فصلی', en: 'Quarterly' },
  annual: { fa: 'سالانه', en: 'Annual' },
  irregular: { fa: 'نامنظم', en: 'Irregular' },
  event_driven: { fa: 'رویدادمحور', en: 'Event-driven' },
  unknown: { fa: 'نامشخص', en: 'Unknown' },
  discontinued: { fa: 'متوقف‌شده', en: 'Discontinued' },
}

export const OBSERVATION_TYPE_LABELS: Record<string, { fa: string; en: string }> = {
  accessibility: { fa: 'دسترس‌پذیری فنی', en: 'Accessibility' },
  publication: { fa: 'انتشار نسخه', en: 'Publication' },
  schema_check: { fa: 'بررسی ساختار', en: 'Schema check' },
  freshness: { fa: 'تازگی برای هدف', en: 'Freshness' },
}

export const OBSERVATION_RESULT_LABELS: Record<string, { fa: string; en: string }> = {
  observed_accessible: { fa: 'در دسترس مشاهده شد', en: 'Observed accessible' },
  observed_degraded: { fa: 'ناپایدار / کند', en: 'Observed degraded' },
  observed_inaccessible: { fa: 'خارج از دسترس', en: 'Observed inaccessible' },
  observation_outdated: { fa: 'مشاهده قدیمی', en: 'Outdated observation' },
  new_release_detected: { fa: 'نسخه جدید شناسایی شد', en: 'New release detected' },
  schema_change_detected: { fa: 'تغییر ساختاری شناسایی شد', en: 'Schema change detected' },
  unchanged: { fa: 'بدون تغییر', en: 'Unchanged' },
  fresh_for_purpose: { fa: 'به‌روز برای هدف', en: 'Fresh for purpose' },
  stale_for_purpose: { fa: 'قدیمی برای هدف', en: 'Stale for purpose' },
  not_applicable: { fa: 'نامربوط', en: 'N/A' },
}

export const FINDING_KIND_LABELS: Record<string, { fa: string; en: string }> = {
  new_publication: { fa: 'انتشار جدید', en: 'New publication' },
  publication_overdue: { fa: 'انتشار عقب‌افتاده', en: 'Overdue publication' },
  inaccessible_method: { fa: 'روش دسترسی مختل', en: 'Inaccessible method' },
  recent_failures: { fa: 'خطاهای اخیر', en: 'Recent failures' },
  schema_change: { fa: 'تغییر ساختاری', en: 'Schema change' },
  assessment_due: { fa: 'سررسید بازبینی ارزیابی', en: 'Assessment due' },
  missing_owner: { fa: 'بدون مسئول', en: 'Missing owner' },
  stale_review: { fa: 'بازبینی قدیمی', en: 'Stale review' },
  newly_identified: { fa: 'تازه شناسایی‌شده', en: 'Newly identified' },
}

export const PLAN_STATE_LABELS: Record<string, { fa: string; en: string }> = {
  draft: { fa: 'پیش‌نویس', en: 'Draft' },
  needs_investigation: { fa: 'نیازمند امکان‌سنجی', en: 'Needs investigation' },
  ready_for_review: { fa: 'آماده بررسی', en: 'Ready for review' },
  approved: { fa: 'تصویب‌شده', en: 'Approved' },
  scheduled_intent: { fa: 'ارجاع‌شده به برنامه کاری', en: 'Scheduled intent' },
  deferred: { fa: 'به تعویق افتاده', en: 'Deferred' },
  cancelled: { fa: 'لغوشده', en: 'Cancelled' },
  handed_off: { fa: 'تحویل‌شده به اجرا', en: 'Handed off' },
}

export const PRIORITY_LABELS: Record<string, { fa: string; en: string }> = {
  critical: { fa: 'بحرانی', en: 'Critical' },
  high: { fa: 'بالا', en: 'High' },
  medium: { fa: 'متوسط', en: 'Medium' },
  low: { fa: 'پایین', en: 'Low' },
}

export function atlasLabel(
  dict: Record<string, { fa: string; en: string }>,
  key: string | null | undefined,
  lang: string,
): string {
  if (!key) return lang.startsWith('en') ? 'Unknown' : 'نامشخص'
  const entry = dict[key]
  if (!entry) return key
  return lang.startsWith('en') ? entry.en : entry.fa
}
