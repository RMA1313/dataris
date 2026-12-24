import type { ScenarioKey, SimulationState } from '../domain/types'

export interface ScenarioDefinition {
  key: ScenarioKey
  labelFa: string
  labelEn: string
  descriptionFa: string
  descriptionEn: string
  category: 'base' | 'empty' | 'scope' | 'focus' | 'state'
  targetPersonaUserId?: string
  latencyMs?: number
  forceHttpStatus?: number
  forceErrorMessage?: string
  partialMode?: boolean
}

export const SCENARIO_CATALOG: ScenarioDefinition[] = [
  {
    key: 'default',
    labelFa: 'سازمان فعال پیش‌فرض',
    labelEn: 'Default populated organization',
    descriptionFa: 'محیط کامل با ۱۲ پروژه، ۸۰ دارایی داده، ۴۵ منبع، ۲۵ درخواست و ۲۴۰ فعالیت مرتبط.',
    descriptionEn: 'Full fictional organization with 12 projects, 80 assets, 45 sources, 25 requests, and 240 tasks.',
    category: 'base',
  },
  {
    key: 'new_organization',
    labelFa: 'سازمان تازه‌تأسیس (خالی)',
    labelEn: 'New empty organization',
    descriptionFa: 'بدون پروژه، دارایی یا درخواست برای بررسی حالت اولیه.',
    descriptionEn: 'Zero projects, zero assets, zero requests.',
    category: 'empty',
  },
  {
    key: 'empty_inventory',
    labelFa: 'موجودی داده خالی',
    labelEn: 'Empty data inventory',
    descriptionFa: 'پروژه‌ها وجود دارند اما هنوز دارایی داده‌ای ثبت نشده است.',
    descriptionEn: 'Projects exist, but zero data assets are registered.',
    category: 'empty',
  },
  {
    key: 'empty_project',
    labelFa: 'پروژه بدون فعالیت',
    labelEn: 'Empty project',
    descriptionFa: 'پروژه انتخاب‌شده بدون فعالیت و بدون دارایی مرتبط است.',
    descriptionEn: 'Focused project has zero tasks and zero linked assets.',
    category: 'empty',
  },
  {
    key: 'limited_access',
    labelFa: 'کاربر با دسترسی محدود',
    labelEn: 'Limited project access',
    descriptionFa: 'مشاهده محیط از دید متخصص عضو تنها یک پروژه.',
    descriptionEn: 'Switches to a specialist scoped to a single project.',
    category: 'scope',
    targetPersonaUserId: 'usr-19',
  },
  {
    key: 'read_only',
    labelFa: 'کاربر فقط‌خواندنی',
    labelEn: 'Read-only viewer',
    descriptionFa: 'تمام عملیات تغییر وضعیت با خطای عدم مجوز متوقف می‌شوند.',
    descriptionEn: 'Switches to viewer-only persona; mutations blocked with 403.',
    category: 'scope',
    targetPersonaUserId: 'usr-27',
  },
  {
    key: 'customer_a',
    labelFa: 'کارفرمای الف (جداسازی داده)',
    labelEn: 'Customer A portal',
    descriptionFa: 'نمای محدودشده کارفرمای الف؛ بدون دسترسی به اطلاعات داخلی یا سایر کارفرمایان.',
    descriptionEn: 'Scoped external view for Customer A with strict isolation.',
    category: 'scope',
    targetPersonaUserId: 'cnt-01',
  },
  {
    key: 'customer_b',
    labelFa: 'کارفرمای ب (جداسازی داده)',
    labelEn: 'Customer B portal',
    descriptionFa: 'نمای محدودشده کارفرمای ب با دارایی پایه مشترک و خروجی مستقل.',
    descriptionEn: 'Scoped external view for Customer B sharing one base asset.',
    category: 'scope',
    targetPersonaUserId: 'cnt-03',
  },
  {
    key: 'partial_coverage',
    labelFa: 'پوشش جزئی درخواست (سناریو B)',
    labelEn: 'Partial reuse & gap',
    descriptionFa: 'تمرکز بر درخواست مراکز صنعتی با تطبیق جزئی و شکاف داده.',
    descriptionEn: 'Highlights partial reuse request and gap resolution tasks.',
    category: 'focus',
  },
  {
    key: 'complete_reuse',
    labelFa: 'پاسخ کامل از موجودی (سناریو A)',
    labelEn: 'Complete reuse',
    descriptionFa: 'تمرکز بر درخواست نیروگاه‌ها با پاسخ کامل از دارایی موجود بدون ایجاد پروژه جدید.',
    descriptionEn: 'Highlights complete reuse from existing Power Plants asset.',
    category: 'focus',
  },
  {
    key: 'delayed_project',
    labelFa: 'پروژه دارای تأخیر زمانی',
    labelEn: 'Delayed project',
    descriptionFa: 'پروژه‌ای با درصد اجرای بالا اما عقب‌افتاده از برنامه زمان‌بندی.',
    descriptionEn: 'Highlights delayed project separated from execution progress.',
    category: 'focus',
  },
  {
    key: 'failed_operation',
    labelFa: 'عملیات ناموفق',
    labelEn: 'Failed operation',
    descriptionFa: 'نمایش رکورد عملیات ناموفق بدون پیشرفت جعلی.',
    descriptionEn: 'Surfaces failed operation record with unknown progress.',
    category: 'state',
  },
  {
    key: 'stale_dataset',
    labelFa: 'موجودی منقضی (سناریو D)',
    labelEn: 'Stale dataset',
    descriptionFa: 'دارایی با ساختار منطبق اما نیازمند به‌روزرسانی دوره‌ای.',
    descriptionEn: 'Highlights stale commodity price asset requiring refresh.',
    category: 'focus',
  },
  {
    key: 'quality_rejection',
    labelFa: 'رد کیفیت و اصلاح (سناریو E)',
    labelEn: 'Quality rejection & rework',
    descriptionFa: 'نسخه ردشده در ارزیابی کیفیت و چرخه اصلاح تا نسخه تأییدشده.',
    descriptionEn: 'Highlights rejected asset version and remediation cycle.',
    category: 'focus',
  },
  {
    key: 'incomplete_metadata',
    labelFa: 'فراداده ناقص',
    labelEn: 'Incomplete metadata',
    descriptionFa: 'دارایی‌هایی با نواقص ثبت حاکمیت یا فراداده تخصصی.',
    descriptionEn: 'Highlights assets with incomplete governance metadata.',
    category: 'focus',
  },
  {
    key: 'delivery_awaiting',
    labelFa: 'تحویل در انتظار تأیید',
    labelEn: 'Delivery awaiting acceptance',
    descriptionFa: 'محصول تحویل‌شده که منتظر تصمیم نهایی کارفرما است.',
    descriptionEn: 'Highlights delivery awaiting customer acceptance.',
    category: 'focus',
  },
  {
    key: 'partial_acceptance',
    labelFa: 'پذیرش جزئی و بازبینی (سناریو F)',
    labelEn: 'Partial acceptance & revision',
    descriptionFa: 'تحویل اول پذیرش جزئی شده و نسخه اصلاحی در انتظار بررسی است.',
    descriptionEn: 'Highlights partial acceptance feedback and revised delivery.',
    category: 'focus',
  },
  {
    key: 'unavailable_capability',
    labelFa: 'قابلیت در دسترس نیست (۵۰۱/۵۰۳)',
    labelEn: 'Unavailable capability',
    descriptionFa: 'نمایش وضعیت‌های غیرفعال با کد ۵۰۱ و ۵۰۳ بدون شبیه‌سازی جعلی موفقیت.',
    descriptionEn: 'Surfaces gated 501/503 responses honestly.',
    category: 'state',
  },
  {
    key: 'loading_state',
    labelFa: 'شبیه‌سازی بارگذاری',
    labelEn: 'Loading latency',
    descriptionFa: 'تأخیر کوتاه قطعی برای بررسی وضعیت‌های بارگذاری رابط کاربری.',
    descriptionEn: 'Adds deterministic brief delay on read requests.',
    category: 'state',
    latencyMs: 650,
  },
  {
    key: 'recoverable_error',
    labelFa: 'خطای موقت قابل بازیابی (۵۰۳)',
    labelEn: 'Recoverable error (503)',
    descriptionFa: 'برگرداندن خطای موقت ۵۰۳ برای آزمایش مسیر بازیابی و تلاش مجدد.',
    descriptionEn: 'Returns transient 503 on non-control API reads.',
    category: 'state',
    forceHttpStatus: 503,
    forceErrorMessage: 'Transient preview simulation outage. Retry or switch scenario.',
  },
  {
    key: 'permission_denied',
    labelFa: 'عدم دسترسی (۴۰۳)',
    labelEn: 'Permission denied (403)',
    descriptionFa: 'شبیه‌سازی پاسخ ۴۰۳ روی خواندن داده‌های پروژه برای بررسی پیام شفاف.',
    descriptionEn: 'Returns 403 error envelope on project data reads.',
    category: 'state',
    forceHttpStatus: 403,
    forceErrorMessage: 'Access denied in current preview scenario.',
  },
  {
    key: 'partial_response',
    labelFa: 'پاسخ جزئی و شواهد ناقص',
    labelEn: 'Partial degraded response',
    descriptionFa: 'برگرداندن شواهد ناقص با برچسب واضح unavailable بدون حدس عدد.',
    descriptionEn: 'Returns partial evidence envelope with unavailable markers.',
    category: 'state',
    partialMode: true,
  },
]

export function getScenarioDefinition(key: ScenarioKey): ScenarioDefinition {
  return SCENARIO_CATALOG.find((s) => s.key === key) ?? SCENARIO_CATALOG[0]
}

export function applyScenarioOverlay(state: SimulationState, key: ScenarioKey): SimulationState {
  const def = getScenarioDefinition(key)
  const nextPersona = def.targetPersonaUserId ?? state.activePersonaUserId
  return {
    ...state,
    activeScenario: key,
    activePersonaUserId: nextPersona,
  }
}
