import type {
  AssetVersion,
  DataAsset,
  DataSource,
  Delivery,
  Milestone,
  MilestoneExtendedMeta,
  Project,
  ProjectBaseline,
  ProjectDataLink,
  ProjectDeliverable,
  ProjectEventRecord,
  ProjectIssue,
  ProjectRisk,
  ProjectTemplate,
  ScopeChangeProposal,
  Task,
  TaskBlockerRecord,
  TaskDependency,
  TaskProjectMeta,
} from '../domain/types'

export interface PlanningSeedInput {
  simulationNow: string
  projects: Project[]
  milestones: Milestone[]
  tasks: Task[]
  taskProjectMeta: TaskProjectMeta[]
  assets: DataAsset[]
  assetVersions: AssetVersion[]
  sources: DataSource[]
  deliveries: Delivery[]
}

export interface PlanningSeedExtensions {
  taskDependencies: TaskDependency[]
  milestoneMeta: MilestoneExtendedMeta[]
  projectTemplates: ProjectTemplate[]
  projectRisks: ProjectRisk[]
  projectIssues: ProjectIssue[]
  taskBlockers: TaskBlockerRecord[]
  projectDataLinks: ProjectDataLink[]
  projectBaselines: ProjectBaseline[]
  projectDeliverables: ProjectDeliverable[]
  scopeChangeProposals: ScopeChangeProposal[]
  projectEvents: ProjectEventRecord[]
}

function isoOffset(baseIso: string, deltaDays: number): string {
  const d = new Date(baseIso)
  d.setUTCDate(d.getUTCDate() + deltaDays)
  return d.toISOString()
}

export const BUILT_IN_PROJECT_TEMPLATES: ProjectTemplate[] = [
  {
    id: 'tpl-empty',
    name: 'پروژه خالی',
    englishName: 'Empty project',
    description: 'شروع بدون فاز یا بسته کاری پیش‌فرض؛ فعالیت‌ها مستقیماً و به دلخواه اضافه می‌شوند.',
    projectType: 'internal_asset',
    isCustom: false,
    scope: 'org',
    ownerUserId: null,
    phases: [],
    workPackages: [],
    taskDefs: [],
    milestones: [],
    requiredRoleLabels: ['مدیر پروژه'],
  },
  {
    id: 'tpl-dataset',
    name: 'توسعه مجموعه‌داده',
    englishName: 'Dataset development',
    description: 'ساختار پیشنهادی برای طراحی، گردآوری، پاک‌سازی، کنترل کیفیت و بسته‌بندی مجموعه‌داده.',
    projectType: 'internal_asset',
    isCustom: false,
    scope: 'org',
    ownerUserId: null,
    phases: [
      { key: 'p1', title: 'شناسایی و گردآوری', description: 'تعریف دامنه، کشف منابع و دریافت داده خام.' },
      { key: 'p2', title: 'پردازش و کنترل کیفیت', description: 'پاک‌سازی، نگاشت شِما و راستی‌آزمایی.' },
      { key: 'p3', title: 'بسته‌بندی و تحویل', description: 'مستندسازی و تحویل کنترل‌شده.' },
    ],
    workPackages: [
      { key: 'w1', phaseKey: 'p1', title: 'ارزیابی منابع', description: 'اعتبارسنجی منابع ورودی.' },
      { key: 'w2', phaseKey: 'p2', title: 'پاک‌سازی و تبدیل', description: 'استانداردسازی طرح داده.' },
    ],
    taskDefs: [
      { key: 't1', title: 'تدوین مشخصات دامنه و فیلدهای هدف', taskType: 'requirements_analysis', phaseKey: 'p1', workPackageKey: 'w1', offsetStartDays: 0, durationWorkingDays: 3, criteria: ['تأیید دامنه و فهرست فیلدها'] },
      { key: 't2', title: 'شناسایی و ارزیابی منابع اولیه', taskType: 'source_evaluation', phaseKey: 'p1', workPackageKey: 'w1', offsetStartDays: 3, durationWorkingDays: 4, criteria: ['ثبت امتیاز اعتماد منابع'] },
      { key: 't3', title: 'پاک‌سازی و نگاشت به شِمای استاندارد', taskType: 'cleaning_normalization', phaseKey: 'p2', workPackageKey: 'w2', offsetStartDays: 7, durationWorkingDays: 5, criteria: ['نبود رکورد تکراری بحرانی'] },
      { key: 't4', title: 'بازبینی کیفیت و مستندسازی نسخه', taskType: 'quality_review', phaseKey: 'p3', workPackageKey: null, offsetStartDays: 12, durationWorkingDays: 3, criteria: ['گذر از قواعد کیفیت اجباری'] },
    ],
    milestones: [
      { title: 'تأیید منابع ورودی', offsetDays: 7, expectedOutput: 'فهرست منابع معتبر' },
      { title: 'آمادگی نسخه نهایی مجموعه‌داده', offsetDays: 15, expectedOutput: 'نسخه ثبت‌شده و مستند' },
    ],
    requiredRoleLabels: ['مدیر پروژه', 'مهندس داده', 'سرپرست کیفیت'],
  },
  {
    id: 'tpl-acquisition',
    name: 'گردآوری و استانداردسازی',
    englishName: 'Acquisition & standardization',
    description: 'ساختار سبک دو‌فازی بدون بسته کاری برای دریافت و یکسان‌سازی داده از منابع بیرونی.',
    projectType: 'internal_asset',
    isCustom: false,
    scope: 'org',
    ownerUserId: null,
    phases: [
      { key: 'p1', title: 'دریافت داده', description: 'اتصال و گردآوری اولیه.' },
      { key: 'p2', title: 'یکسان‌سازی و ثبت', description: 'نرمال‌سازی و ورود به کاتالوگ.' },
    ],
    workPackages: [],
    taskDefs: [
      { key: 't1', title: 'دریافت نمونه اولیه از منبع هدف', taskType: 'data_acquisition', phaseKey: 'p1', workPackageKey: null, offsetStartDays: 0, durationWorkingDays: 3, criteria: ['ذخیره امن فایل خام'] },
      { key: 't2', title: 'یکسان‌سازی قالب و واحدها', taskType: 'schema_mapping', phaseKey: 'p2', workPackageKey: null, offsetStartDays: 3, durationWorkingDays: 4, criteria: ['انطباق با واژه‌نامه دامنه'] },
    ],
    milestones: [{ title: 'ثبت نسخه استاندارد', offsetDays: 7, expectedOutput: 'دارایی استانداردسازی‌شده' }],
    requiredRoleLabels: ['مهندس دریافت داده', 'متخصص استانداردسازی'],
  },
  {
    id: 'tpl-refresh',
    name: 'به‌روزرسانی دوره‌ای داده',
    englishName: 'Recurring data refresh',
    description: 'الگوی نگهداری پیوسته بدون تاریخ پایان مصنوعی برای سرویس‌ها و چرخه‌های تکرارشونده.',
    projectType: 'recurring_maintenance',
    isCustom: false,
    scope: 'org',
    ownerUserId: null,
    phases: [],
    workPackages: [],
    taskDefs: [
      { key: 't1', title: 'پایش تغییر ساختار منبع در چرخه جاری', taskType: 'source_evaluation', phaseKey: null, workPackageKey: null, offsetStartDays: 0, durationWorkingDays: 2, criteria: ['بررسی دریفت شِما'] },
      { key: 't2', title: 'اجرای به‌روزرسانی و کنترل تازگی', taskType: 'ingestion', phaseKey: null, workPackageKey: null, offsetStartDays: 2, durationWorkingDays: 2, criteria: ['تأیید تازگی داده‌های خروجی'] },
    ],
    milestones: [],
    requiredRoleLabels: ['نگهدارنده منبع', 'مهندس خط لوله'],
  },
  {
    id: 'tpl-quality',
    name: 'ارزیابی کیفیت داده',
    englishName: 'Data quality assessment',
    description: 'الگوی بررسی جامع، ثبت اشکالات کیفیت و پیگیری اقدامات اصلاحی.',
    projectType: 'quality_improvement',
    isCustom: false,
    scope: 'org',
    ownerUserId: null,
    phases: [
      { key: 'p1', title: 'ممیزی و ارزیابی', description: 'اجرای قواعد و پروفایل‌سازی.' },
      { key: 'p2', title: 'اصلاح و تأیید مجدد', description: 'رفع نواقص و ثبت شواهد.' },
    ],
    workPackages: [],
    taskDefs: [
      { key: 't1', title: 'تعریف قواعد ارزیابی کیفیت دامنه', taskType: 'quality_review', phaseKey: 'p1', workPackageKey: null, offsetStartDays: 0, durationWorkingDays: 2, criteria: ['ثبت مجموعه قواعد'] },
      { key: 't2', title: 'رفع نواقص با شدت بالا', taskType: 'remediation', phaseKey: 'p2', workPackageKey: null, offsetStartDays: 2, durationWorkingDays: 5, criteria: ['بستن اشکالات بحرانی'] },
    ],
    milestones: [{ title: 'تأیید کیفیت نسخه اصلاح‌شده', offsetDays: 7, expectedOutput: 'گزارش ارزیابی موفق' }],
    requiredRoleLabels: ['سرپرست کیفیت', 'متولی داده'],
  },
  {
    id: 'tpl-product',
    name: 'تولید محصول داده‌ای',
    englishName: 'Data product delivery',
    description: 'ساختار بسته‌بندی، مستندسازی، کنترل آمادگی تحویل و هماهنگی بازخورد.',
    projectType: 'data_product',
    isCustom: false,
    scope: 'org',
    ownerUserId: null,
    phases: [
      { key: 'p1', title: 'آماده‌سازی و بسته‌بندی', description: 'ساخت نسخه محصول و راهنما.' },
      { key: 'p2', title: 'بازبینی و تحویل', description: 'تأیید آمادگی و ثبت تحویل.' },
    ],
    workPackages: [],
    taskDefs: [
      { key: 't1', title: 'بسته‌بندی خروجی‌ها و قفل‌کردن نسخه', taskType: 'packaging', phaseKey: 'p1', workPackageKey: null, offsetStartDays: 0, durationWorkingDays: 3, criteria: ['ثبت شناسه نسخه پایدار'] },
      { key: 't2', title: 'نگارش راهنمای مصرف و محدودیت‌ها', taskType: 'documentation', phaseKey: 'p1', workPackageKey: null, offsetStartDays: 2, durationWorkingDays: 2, criteria: ['مستندسازی کامل فیلدها'] },
      { key: 't3', title: 'بازبینی آمادگی تحویل', taskType: 'internal_review', phaseKey: 'p2', workPackageKey: null, offsetStartDays: 4, durationWorkingDays: 2, criteria: ['بررسی معیارهای اجباری'] },
    ],
    milestones: [{ title: 'آمادگی تحویل محصول', offsetDays: 6, expectedOutput: 'بسته آماده تحویل' }],
    requiredRoleLabels: ['مدیر محصول داده', 'سرپرست کیفیت'],
  },
  {
    id: 'tpl-audio',
    name: 'توسعه پیکره صوتی',
    englishName: 'Audio corpus development',
    description: 'الگوی گردآوری گفتار، یکسان‌سازی نرخ نمونه‌برداری، برچسب‌گذاری و کنترل حریم خصوصی.',
    projectType: 'internal_asset',
    isCustom: false,
    scope: 'org',
    ownerUserId: null,
    phases: [
      { key: 'p1', title: 'گردآوری صوت', description: 'پروتکل ضبط و جمع‌آوری.' },
      { key: 'p2', title: 'برچسب‌گذاری و پالایش', description: 'قطعه‌بندی و رونوشت.' },
      { key: 'p3', title: 'ممیزی کیفیت و انتشار', description: 'توافق برچسب‌گذاران و حریم خصوصی.' },
    ],
    workPackages: [],
    taskDefs: [
      { key: 't1', title: 'تدوین پروتکل ضبط و راهنمای گویش‌ها', taskType: 'documentation', phaseKey: 'p1', workPackageKey: null, offsetStartDays: 0, durationWorkingDays: 3, criteria: ['تأیید پروتکل'] },
      { key: 't2', title: 'برچسب‌گذاری نمونه اولیه و بازبینی ۱۰٪', taskType: 'annotation_labeling', phaseKey: 'p2', workPackageKey: null, offsetStartDays: 4, durationWorkingDays: 7, criteria: ['انطباق با راهنمای کیفیت'] },
    ],
    milestones: [{ title: 'تأیید کیفیت نمونه صوتی', offsetDays: 11, expectedOutput: 'گزارش توافق برچسب‌گذاران' }],
    requiredRoleLabels: ['سرپرست پیکره', 'برچسب‌گذار صوت', 'بازبین کیفیت'],
  },
  {
    id: 'tpl-geospatial',
    name: 'توسعه داده‌های مکانی',
    englishName: 'Geospatial data development',
    description: 'الگوی دریافت لایه‌های مکانی، کنترل سیستم مختصات، اعتبارسنجی توپولوژی و انتشار.',
    projectType: 'internal_asset',
    isCustom: false,
    scope: 'org',
    ownerUserId: null,
    phases: [
      { key: 'p1', title: 'دریافت لایه‌های مکانی', description: 'گردآوری و بررسی CRS.' },
      { key: 'p2', title: 'اعتبارسنجی هندسی و خروجی', description: 'کنترل توپولوژی و بسته‌بندی.' },
    ],
    workPackages: [],
    taskDefs: [
      { key: 't1', title: 'کنترل سیستم مختصات و مرجع جغرافیایی', taskType: 'schema_mapping', phaseKey: 'p1', workPackageKey: null, offsetStartDays: 0, durationWorkingDays: 2, criteria: ['هم‌ترازی CRS'] },
      { key: 't2', title: 'پاک‌سازی خطاهای توپولوژی', taskType: 'cleaning_normalization', phaseKey: 'p2', workPackageKey: null, offsetStartDays: 2, durationWorkingDays: 5, criteria: ['نبود چندضلعی نامعتبر'] },
    ],
    milestones: [{ title: 'تأیید هندسه لایه‌ها', offsetDays: 7, expectedOutput: 'لایه معتبر GeoParquet' }],
    requiredRoleLabels: ['متخصص داده مکانی', 'مهندس داده'],
  },
  {
    id: 'tpl-research',
    name: 'پژوهش و امکان‌سنجی',
    englishName: 'Research & feasibility',
    description: 'ساختار منعطف بدون فاز ثابت برای ارزیابی اولیه، آزمایش و امکان‌سنجی فنی.',
    projectType: 'research',
    isCustom: false,
    scope: 'org',
    ownerUserId: null,
    phases: [],
    workPackages: [],
    taskDefs: [
      { key: 't1', title: 'بررسی منابع موجود و شکاف‌های کلیدی', taskType: 'source_discovery', phaseKey: null, workPackageKey: null, offsetStartDays: 0, durationWorkingDays: 4, criteria: ['گزارش امکان‌سنجی اولیه'] },
      { key: 't2', title: 'اجرای آزمایش نمونه و جمع‌بندی ریسک‌ها', taskType: 'decision_required', phaseKey: null, workPackageKey: null, offsetStartDays: 4, durationWorkingDays: 4, criteria: ['تصمیم ادامه یا توقف'] },
    ],
    milestones: [{ title: 'تصمیم امکان‌سنجی', offsetDays: 8, expectedOutput: 'صورتجلسه تصمیم' }],
    requiredRoleLabels: ['پژوهشگر داده', 'معمار داده'],
  },
]

export function buildPlanningSeedExtensions(input: PlanningSeedInput): PlanningSeedExtensions {
  const { simulationNow, projects, milestones, tasks, taskProjectMeta, assets, assetVersions, sources, deliveries } = input
  const taskDependencies: TaskDependency[] = []
  const milestoneMeta: MilestoneExtendedMeta[] = []
  const projectRisks: ProjectRisk[] = []
  const projectIssues: ProjectIssue[] = []
  const taskBlockers: TaskBlockerRecord[] = []
  const projectDataLinks: ProjectDataLink[] = []
  const projectBaselines: ProjectBaseline[] = []
  const projectDeliverables: ProjectDeliverable[] = []
  const scopeChangeProposals: ScopeChangeProposal[] = []
  const projectEvents: ProjectEventRecord[] = []

  const tasksByProject = new Map<string, Task[]>()
  for (const t of tasks) {
    const arr = tasksByProject.get(t.projectId) ?? []
    arr.push(t)
    tasksByProject.set(t.projectId, arr)
  }
  const metaByTask = new Map(taskProjectMeta.map((m) => [m.taskId, m]))
  const firstVerByAsset = new Map<string, AssetVersion>()
  for (const v of assetVersions) {
    if (!firstVerByAsset.has(v.assetId)) firstVerByAsset.set(v.assetId, v)
  }

  // Deterministic acyclic dependencies (FS, SS, FF) across flagship projects
  const addDepChain = (
    projId: string,
    pairs: Array<{ from: number; to: number; type: 'FS' | 'SS' | 'FF'; lag: number; note: string }>,
  ) => {
    const pTasks = tasksByProject.get(projId) ?? []
    const proj = projects.find((p) => p.id === projId)
    if (!proj) return
    pairs.forEach((pair, idx) => {
      const pred = pTasks[pair.from]
      const succ = pTasks[pair.to]
      if (!pred || !succ || pred.id === succ.id) return
      taskDependencies.push({
        id: `dep-${projId}-${idx + 1}`,
        projectId: projId,
        predecessorTaskId: pred.id,
        successorTaskId: succ.id,
        type: pair.type,
        lagWorkingDays: pair.lag,
        note: pair.note,
        createdByUserId: proj.managerUserId,
        createdAt: isoOffset(simulationNow, -18 + idx),
      })
    })
  }

  // Scenario A: proj-01 (Industrial Centers) rich FS/SS/FF chain
  addDepChain('proj-01', [
    { from: 0, to: 1, type: 'FS', lag: 0, note: 'شناسایی درگاه‌ها پس از تعیین قلمرو' },
    { from: 1, to: 2, type: 'FS', lag: 1, note: 'گردآوری پس از تأیید درگاه‌های استانی' },
    { from: 2, to: 5, type: 'FS', lag: 0, note: 'یکسان‌سازی واحدها وابسته به دریافت گزارش استانی' },
    { from: 5, to: 6, type: 'FS', lag: 0, note: 'نگاشت شِما پس از یکسان‌سازی واحدها' },
    { from: 6, to: 8, type: 'FS', lag: 0, note: 'ارزیابی کیفیت نمونه پس از نگاشت' },
    { from: 6, to: 10, type: 'SS', lag: 2, note: 'تکمیل واژه‌نامه هم‌زمان با پیشرفت نگاشت' },
    { from: 8, to: 12, type: 'FS', lag: 1, note: 'بسته‌بندی نامزد تحویل پس از تأیید کیفیت' },
    { from: 10, to: 12, type: 'FF', lag: 0, note: 'واژه‌نامه باید هم‌زمان با بسته تحویل تکمیل شود' },
    { from: 12, to: 13, type: 'FS', lag: 0, note: 'بازبینی نهایی متولی داده' },
  ])

  // Scenario B: proj-02 (Power plants completed internal)
  addDepChain('proj-02', [
    { from: 0, to: 1, type: 'FS', lag: 0, note: 'ارزیابی کامل‌بودن پس از بازبینی دامنه' },
    { from: 1, to: 2, type: 'FS', lag: 0, note: 'استخراج فهرست نیروگاه‌ها' },
    { from: 2, to: 6, type: 'FS', lag: 0, note: 'نگاشت ستون‌های سوخت' },
    { from: 6, to: 8, type: 'FS', lag: 0, note: 'ارزیابی کیفیت جامع' },
    { from: 8, to: 12, type: 'FS', lag: 0, note: 'تولید بسته مرجع ۲.۱' },
  ])

  // Scenario C: proj-07 (Persian audio corpus)
  addDepChain('proj-07', [
    { from: 0, to: 2, type: 'FS', lag: 0, note: 'ضبط پس از تدوین پروتکل' },
    { from: 2, to: 4, type: 'SS', lag: 2, note: 'یکسان‌سازی نرخ نمونه‌برداری موازی با ضبط' },
    { from: 4, to: 7, type: 'FS', lag: 0, note: 'تعریف راهنمای برچسب‌گذاری' },
    { from: 7, to: 8, type: 'FS', lag: 1, note: 'بازبینی تصادفی ۱۰٪' },
  ])

  // Scenario D: proj-05 (Continuous maintenance)
  addDepChain('proj-05', [
    { from: 0, to: 1, type: 'FS', lag: 0, note: 'بررسی تغییر ساختار پیش از اجرای چرخه' },
    { from: 1, to: 2, type: 'FS', lag: 0, note: 'کنترل تازگی پس از دریافت' },
  ])

  // Milestone extended metadata
  for (const ms of milestones) {
    const proj = projects.find((p) => p.id === ms.projectId)
    const pTasks = tasksByProject.get(ms.projectId) ?? []
    const required = ms.projectId === 'proj-01' ? pTasks.slice(2, 5).map((t) => t.id) : pTasks.slice(0, 2).map((t) => t.id)
    milestoneMeta.push({
      milestoneId: ms.id,
      description: ms.projectId === 'proj-01'
        ? 'نقطه عطف کلیدی پوشش استان‌های صنعتی و آمادگی بسته ۱.۳'
        : `تحقق شرط‌های الزامی برای «${ms.title}»`,
      ownerUserId: proj?.managerUserId ?? 'usr-05',
      requiredTaskIds: required,
      expectedOutput: ms.projectId === 'proj-02' ? 'دارایی مرجع نیروگاه‌ها نسخه ۲.۱' : `خروجی تأییدشده برای ${ms.title}`,
      evidenceNote: ms.completedAt ? 'گزارش تأیید داخلی ثبت شده است.' : null,
      riskNote: ms.projectId === 'proj-01' ? 'در معرض تأخیر به‌علت فعالیت بالادستی گردآوری گزارش استانی.' : null,
      acceptanceNote: ms.projectId === 'proj-02'
        ? 'داخلی — نیازمند پذیرش کارفرمای خارجی نیست.'
        : 'تحقق نقطه عطف معادل پذیرش رسمی کارفرما نیست.',
      updatedAt: simulationNow,
    })
  }

  // Risks (separate from issues & blockers)
  const p1Tasks = tasksByProject.get('proj-01') ?? []
  const p5Tasks = tasksByProject.get('proj-05') ?? []
  const p7Tasks = tasksByProject.get('proj-07') ?? []
  projectRisks.push(
    {
      id: 'risk-01',
      projectId: 'proj-01',
      title: 'تأخیر در انتشار گزارش‌های استانی بهره‌برداران',
      description: 'احتمال تأخیر دو هفته در انتشار آمار رسمی سه‌ماهه برخی استان‌ها که روی نقطه عطف تحویل اثر می‌گذارد.',
      ownerUserId: 'usr-05',
      probability: 'high',
      impact: 'critical',
      affectedTaskIds: [p1Tasks[2]?.id, p1Tasks[5]?.id, p1Tasks[12]?.id].filter((x): x is string => Boolean(x)),
      affectedAssetIds: ['asset-shared-01'],
      affectedDeliverableId: 'deliv-01',
      mitigation: 'استفاده موازی از داده‌های پروانه بهره‌برداری سال گذشته با برچسب تازگی.',
      contingency: 'تحویل مرحله‌ای استان‌های تکمیل‌شده و ارسال الحاقیه برای موارد باقی‌مانده.',
      targetReviewDate: isoOffset(simulationNow, 5).slice(0, 10),
      status: 'open',
      convertedIssueId: null,
      history: [{ at: isoOffset(simulationNow, -7), actorId: 'usr-05', summary: 'ثبت ریسک کلیدی در بازبینی برنامه‌ریزی.' }],
      createdAt: isoOffset(simulationNow, -7),
      updatedAt: isoOffset(simulationNow, -2),
    },
    {
      id: 'risk-02',
      projectId: 'proj-01',
      title: 'تداخل تخصیص متخصص مهندسی داده با پروژه سپهر',
      description: 'مازیار خسروی در همین بازه هم روی یکسان‌سازی مراکز صنعتی و هم روی تحویل سپهر فعال است.',
      ownerUserId: 'usr-05',
      probability: 'medium',
      impact: 'high',
      affectedTaskIds: [p1Tasks[5]?.id, p1Tasks[6]?.id].filter((x): x is string => Boolean(x)),
      affectedAssetIds: [],
      affectedDeliverableId: 'deliv-01',
      mitigation: 'بررسی جابه‌جایی بخشی از وظایف نگاشت به همکار هم‌مهارت.',
      contingency: 'افزایش زمان‌بندی ۲ روزه با تأیید مدیر پروژه.',
      targetReviewDate: isoOffset(simulationNow, 3).slice(0, 10),
      status: 'monitoring',
      convertedIssueId: null,
      history: [{ at: isoOffset(simulationNow, -4), actorId: 'usr-05', summary: 'پایش بار کاری آغاز شد.' }],
      createdAt: isoOffset(simulationNow, -4),
      updatedAt: isoOffset(simulationNow, -1),
    },
    {
      id: 'risk-03',
      projectId: 'proj-07',
      title: 'نوسان کیفیت ضبط گویش‌های محلی شرقی',
      description: 'نویز محیطی در نمونه‌های میدانی ممکن است نیاز به ضبط یا پالایش مجدد ایجاد کند.',
      ownerUserId: 'usr-22',
      probability: 'medium',
      impact: 'medium',
      affectedTaskIds: [p7Tasks[2]?.id, p7Tasks[8]?.id].filter((x): x is string => Boolean(x)),
      affectedAssetIds: [],
      affectedDeliverableId: 'deliv-03',
      mitigation: 'اعمال غربالگری خودکار نسبت سیگنال به نویز پیش از برچسب‌گذاری.',
      contingency: 'افزودن یک نوبت ضبط استودیویی جایگزین.',
      targetReviewDate: isoOffset(simulationNow, 10).slice(0, 10),
      status: 'open',
      convertedIssueId: null,
      history: [{ at: isoOffset(simulationNow, -5), actorId: 'usr-22', summary: 'ریسک کیفیت ضبط ثبت شد.' }],
      createdAt: isoOffset(simulationNow, -5),
      updatedAt: isoOffset(simulationNow, -5),
    },
    {
      id: 'risk-04',
      projectId: 'proj-05',
      title: 'تغییر ساختار مکرر درگاه نرخ هفتگی کالاهای پایه',
      description: 'سرویس بیرونی بدون اطلاع‌رسانی قبلی نام ستون‌های کلیدی را تغییر داده است.',
      ownerUserId: 'usr-12',
      probability: 'high',
      impact: 'high',
      affectedTaskIds: [p5Tasks[0]?.id].filter((x): x is string => Boolean(x)),
      affectedAssetIds: ['asset-12'],
      affectedDeliverableId: 'deliv-04',
      mitigation: 'اعتبارسنجی قرارداد شِما قبل از ورود به خط لوله.',
      contingency: 'توقف کنترل‌شده چرخه و اعلام خطر به مصرف‌کنندگان داخلی.',
      targetReviewDate: isoOffset(simulationNow, 2).slice(0, 10),
      status: 'converted_to_issue',
      convertedIssueId: 'iss-02',
      history: [
        { at: isoOffset(simulationNow, -12), actorId: 'usr-12', summary: 'ثبت ریسک تغییر شِما.' },
        { at: isoOffset(simulationNow, -4), actorId: 'usr-12', summary: 'پس از وقوع خطای دریافت، به مسئله iss-02 تبدیل شد.' },
      ],
      createdAt: isoOffset(simulationNow, -12),
      updatedAt: isoOffset(simulationNow, -4),
    },
  )

  // Issues (existing problems)
  projectIssues.push(
    {
      id: 'iss-01',
      projectId: 'proj-01',
      title: 'مغایرت کد پستی شهرک‌های صنعتی شمال‌غرب',
      description: 'در فایل ورودی سه استان، ۱۷ رکورد دارای کد پستی نامعتبر یا تکراری هستند.',
      ownerUserId: 'usr-12',
      severity: 'high',
      relatedEntityKind: 'task',
      relatedEntityId: p1Tasks[9]?.id ?? 'proj-01',
      correctiveAction: 'تطبیق با جدول مرجع تقسیمات کشوری و اصلاح دستی موارد مبهم.',
      evidenceNote: 'گزارش اعتبارسنجی پیوست نشده است.',
      originRiskId: null,
      status: 'open',
      resolvedAt: null,
      history: [{ at: isoOffset(simulationNow, -3), actorId: 'usr-22', summary: 'در بازبینی نمونه اولیه شناسایی شد.' }],
      createdAt: isoOffset(simulationNow, -3),
      updatedAt: isoOffset(simulationNow, -1),
    },
    {
      id: 'iss-02',
      projectId: 'proj-05',
      title: 'در دسترس نبودن موقت منبع نرخ هفتگی کالاهای پایه',
      description: 'خطای دریفت شِما در آخرین اجرای چرخه هفتگی باعث توقف کنترل‌شده دریافت شده است.',
      ownerUserId: 'usr-12',
      severity: 'critical',
      relatedEntityKind: 'source',
      relatedEntityId: 'src-drift-01',
      correctiveAction: 'به‌روزرسانی نگاشت شِمای دریافت پس از تأیید ساختار جدید منبع.',
      evidenceNote: 'ارجاع به عملیات op-fail-01',
      originRiskId: 'risk-04',
      status: 'in_progress',
      resolvedAt: null,
      history: [{ at: isoOffset(simulationNow, -4), actorId: 'usr-12', summary: 'تبدیل‌شده از ریسک risk-04 پس از خطای اجرا.' }],
      createdAt: isoOffset(simulationNow, -4),
      updatedAt: isoOffset(simulationNow, -1),
    },
    {
      id: 'iss-03',
      projectId: 'proj-07',
      title: 'ناهماهنگی نگارشی میان دو گروه برچسب‌گذار گفتار',
      description: 'در ۱۰٪ نمونه بازبینی‌شده، نیم‌فاصله و علائم نگارشی یکسان ثبت نشده‌اند.',
      ownerUserId: 'usr-22',
      severity: 'medium',
      relatedEntityKind: 'task',
      relatedEntityId: p7Tasks[8]?.id ?? 'proj-07',
      correctiveAction: 'برگزاری جلسه هم‌ترازی و به‌روزرسانی راهنمای نگارش.',
      evidenceNote: null,
      originRiskId: null,
      status: 'open',
      resolvedAt: null,
      history: [{ at: isoOffset(simulationNow, -2), actorId: 'usr-22', summary: 'گزارش‌شده توسط تیم تضمین کیفیت.' }],
      createdAt: isoOffset(simulationNow, -2),
      updatedAt: isoOffset(simulationNow, -2),
    },
  )

  // Multiple concurrent blockers demo on proj-01 task[2] (2 active blockers!)
  if (p1Tasks[2]) {
    taskBlockers.push(
      {
        id: 'blk-01',
        taskId: p1Tasks[2].id,
        projectId: 'proj-01',
        cause: 'missing_input',
        title: 'نقص گزارش استانی نام بهره‌برداران (سه استان مرکزی)',
        note: 'فایل پیوست ایمیل رسمی هنوز ارسال نشده است.',
        relatedEntityKind: 'source',
        relatedEntityId: sources[0]?.id ?? null,
        reportedByUserId: 'usr-12',
        reportedAt: isoOffset(simulationNow, -5),
        resolvedAt: null,
        resolvedByUserId: null,
        resolutionNote: null,
      },
      {
        id: 'blk-02',
        taskId: p1Tasks[2].id,
        projectId: 'proj-01',
        cause: 'missing_access',
        title: 'در انتظار مجوز دسترسی به جدول مرجع ثبت شرکت‌ها',
        note: 'حساب سرویس دریافت هنوز دسترسی خواندن ندارد.',
        relatedEntityKind: 'asset',
        relatedEntityId: 'asset-shared-01',
        reportedByUserId: 'usr-05',
        reportedAt: isoOffset(simulationNow, -3),
        resolvedAt: null,
        resolvedByUserId: null,
        resolutionNote: null,
      },
    )
  }
  if (p5Tasks[0]) {
    taskBlockers.push({
      id: 'blk-03',
      taskId: p5Tasks[0].id,
      projectId: 'proj-05',
      cause: 'delayed_source',
      title: 'تغییر ساختار سرویس نرخ هفتگی کالاهای پایه',
      note: 'در انتظار تطبیق نگاشت جدید پیش از اجرای مجدد چرخه.',
      relatedEntityKind: 'source',
      relatedEntityId: 'src-drift-01',
      reportedByUserId: 'usr-12',
      reportedAt: isoOffset(simulationNow, -4),
      resolvedAt: null,
      resolvedByUserId: null,
      resolutionNote: null,
    })
  }

  // Project-level data links (Scenario E: asset-shared-01 shared across proj-01, proj-03, proj-10 without duplication)
  const sharedAsset = assets.find((a) => a.id === 'asset-shared-01') ?? assets[0]
  const sharedVer = sharedAsset ? firstVerByAsset.get(sharedAsset.id) : undefined
  const asset01 = assets.find((a) => a.id === 'asset-01')
  const asset01Ver = asset01 ? firstVerByAsset.get(asset01.id) : undefined
  const asset12 = assets.find((a) => a.id === 'asset-12')
  const asset12Ver = asset12 ? firstVerByAsset.get(asset12.id) : undefined

  if (sharedAsset) {
    for (const pid of ['proj-01', 'proj-03', 'proj-10']) {
      projectDataLinks.push({
        id: `pdl-shared-${pid}`,
        projectId: pid,
        entityKind: 'asset',
        entityId: sharedAsset.id,
        relationKind: 'reused_asset',
        pinnedVersionId: sharedVer?.id ?? null,
        pinnedVersionLabel: sharedVer?.versionLabel ?? null,
        linkedTaskIds: (tasksByProject.get(pid) ?? []).slice(0, 2).map((t) => t.id),
        note: 'ارجاع مجدد به دارایی مشترک سازمانی بدون کپی فایل یا افشای پروژه سایر کارفرمایان.',
        createdByUserId: 'usr-05',
        createdAt: isoOffset(simulationNow, -20),
      })
    }
  }
  if (asset01) {
    projectDataLinks.push({
      id: 'pdl-p2-output',
      projectId: 'proj-02',
      entityKind: 'asset',
      entityId: asset01.id,
      relationKind: 'generated_output',
      pinnedVersionId: asset01Ver?.id ?? null,
      pinnedVersionLabel: asset01Ver?.versionLabel ?? null,
      linkedTaskIds: (tasksByProject.get('proj-02') ?? []).slice(-2).map((t) => t.id),
      note: 'خروجی مرجع تولیدشده و قابل استفاده مجدد.',
      createdByUserId: 'usr-05',
      createdAt: isoOffset(simulationNow, -45),
    })
  }
  if (asset12) {
    projectDataLinks.push({
      id: 'pdl-p5-dep',
      projectId: 'proj-05',
      entityKind: 'asset',
      entityId: asset12.id,
      relationKind: 'processing_dependency',
      pinnedVersionId: asset12Ver?.id ?? null,
      pinnedVersionLabel: asset12Ver?.versionLabel ?? null,
      linkedTaskIds: p5Tasks.slice(0, 2).map((t) => t.id),
      note: 'وابسته به خط لوله نرخ هفتگی کالاهای پایه.',
      createdByUserId: 'usr-12',
      createdAt: isoOffset(simulationNow, -15),
    })
  }
  const srcDrift = sources.find((s) => s.id === 'src-drift-01') ?? sources[0]
  if (srcDrift) {
    projectDataLinks.push({
      id: 'pdl-p5-src',
      projectId: 'proj-05',
      entityKind: 'source',
      entityId: srcDrift.id,
      relationKind: 'external_source',
      pinnedVersionId: null,
      pinnedVersionLabel: null,
      linkedTaskIds: p5Tasks.slice(0, 1).map((t) => t.id),
      note: 'منبع بیرونی دارای تغییر ساختار موقت.',
      createdByUserId: 'usr-12',
      createdAt: isoOffset(simulationNow, -30),
    })
  }
  if (sources[1]) {
    projectDataLinks.push({
      id: 'pdl-p1-src',
      projectId: 'proj-01',
      entityKind: 'source',
      entityId: sources[1].id,
      relationKind: 'external_source',
      pinnedVersionId: null,
      pinnedVersionLabel: null,
      linkedTaskIds: p1Tasks.slice(1, 3).map((t) => t.id),
      note: 'درگاه استانی آمار مراکز صنعتی.',
      createdByUserId: 'usr-05',
      createdAt: isoOffset(simulationNow, -25),
    })
  }

  // Baselines (immutable approved snapshots)
  const buildBaseline = (
    id: string,
    projectId: string,
    version: number,
    label: string,
    weightMethod: ProjectBaseline['weightMethod'],
    approvedOffsetDays: number,
    skipLastScopeAddition: boolean,
  ): ProjectBaseline => {
    const pTasks = tasksByProject.get(projectId) ?? []
    const pMs = milestones.filter((m) => m.projectId === projectId)
    const snapshots: ProjectBaseline['taskSnapshots'] = {}
    let minStart: string | null = null
    let maxEnd: string | null = null
    pTasks.forEach((t, idx) => {
      if (skipLastScopeAddition && idx === pTasks.length - 1) return
      const m = metaByTask.get(t.id)
      const start = m?.plannedStartAt?.slice(0, 10) ?? null
      const end = m?.plannedEndAt?.slice(0, 10) ?? t.dueAt?.slice(0, 10) ?? null
      if (start && (!minStart || start < minStart)) minStart = start
      if (end && (!maxEnd || end > maxEnd)) maxEnd = end
      snapshots[t.id] = {
        taskId: t.id,
        title: t.title,
        plannedStartAt: start ? `${start}T00:00:00Z` : null,
        plannedEndAt: end ? `${end}T00:00:00Z` : null,
        dueAt: t.dueAt,
        durationWorkingDays: m?.durationWorkingDays ?? null,
        // Intentionally leave some weights null on proj-07 to demonstrate partial coverage truth
        weight: projectId === 'proj-07' && idx >= 14 ? null : t.weight,
        estimatedHours: m?.estimatedHours ?? null,
        mandatory: idx < 15,
        statusAtBaseline: idx < 3 ? 'in_progress' : 'backlog',
      }
    })
    return {
      id,
      projectId,
      version,
      label,
      status: 'approved',
      weightMethod,
      createdByUserId: 'usr-05',
      approvedByUserId: 'usr-01',
      approvedAt: isoOffset(simulationNow, approvedOffsetDays),
      createdAt: isoOffset(simulationNow, approvedOffsetDays - 1),
      replacementReason: null,
      baselineStartDate: minStart,
      baselineEndDate: maxEnd,
      taskSnapshots: snapshots,
      milestoneSnapshots: pMs.map((m) => ({ milestoneId: m.id, title: m.title, dueAt: m.dueAt })),
      deliverableIds: projectId === 'proj-01' ? ['deliv-01'] : projectId === 'proj-02' ? ['deliv-02'] : [],
      requirementCoverageAtBaseline: projectId === 'proj-01' ? 0.35 : projectId === 'proj-02' ? 0.8 : null,
    }
  }

  projectBaselines.push(
    buildBaseline('bsl-p1-v1', 'proj-01', 1, 'خط مبنای مصوب نسخه ۱', 'approved_task_weight', -20, true),
    buildBaseline('bsl-p2-v1', 'proj-02', 1, 'خط مبنای نهایی نیروگاه‌ها', 'approved_task_weight', -55, false),
    buildBaseline('bsl-p7-v1', 'proj-07', 1, 'خط مبنای اولیه پیکره صوتی', 'approved_effort', -18, false),
  )

  // Deliverables (distinguished from assets, products, deliveries, acceptances)
  const proj3Delivery = deliveries.find((d) => d.projectId === 'proj-03')
  projectDeliverables.push(
    {
      id: 'deliv-01',
      projectId: 'proj-01',
      title: 'بسته داده استاندارد کارخانه‌ها و بهره‌برداران استانی نسخه ۱.۳',
      description: 'خروجی اصلی پروژه مراکز صنعتی برای تحویل کنترل‌شده به کارفرما.',
      ownerUserId: 'usr-05',
      plannedDate: isoOffset(simulationNow, 14).slice(0, 10),
      recipientKind: 'customer',
      recipientLabel: 'پژوهشکده توسعه صنعتی آریا',
      relatedTaskIds: [p1Tasks[12]?.id, p1Tasks[13]?.id].filter((x): x is string => Boolean(x)),
      requiredAssetIds: ['asset-shared-01'],
      pinnedVersionId: sharedVer?.id ?? null,
      pinnedVersionLabel: sharedVer?.versionLabel ?? null,
      milestoneId: milestones.find((m) => m.projectId === 'proj-01')?.id ?? null,
      conditions: [
        { id: 'dc-1', kind: 'work_completed', label: 'تکمیل فعالیت‌های اجباری گردآوری و پاک‌سازی', status: 'unmet', mandatory: true, evidenceNote: 'فعالیت گردآوری استانی مسدود است.', linkedEntityId: p1Tasks[2]?.id ?? null },
        { id: 'dc-2', kind: 'input_available', label: 'در دسترس بودن داده بهره‌برداران سه استان مرکزی', status: 'unmet', mandatory: true, evidenceNote: null, linkedEntityId: null },
        { id: 'dc-3', kind: 'version_registered', label: 'ثبت نسخه قفل‌شده دارایی مشترک', status: 'met', mandatory: true, evidenceNote: sharedVer?.versionLabel ?? 'v1.0', linkedEntityId: sharedVer?.id ?? null },
        { id: 'dc-4', kind: 'quality_passed', label: 'قبولی قواعد کیفیت اجباری', status: 'unknown', mandatory: true, evidenceNote: 'ارزیابی نهایی هنوز اجرا نشده است.', linkedEntityId: null },
        { id: 'dc-5', kind: 'docs_available', label: 'راهنمای استفاده و محدودیت‌های شناخته‌شده', status: 'unmet', mandatory: false, evidenceNote: null, linkedEntityId: null },
      ],
      linkedDeliveryId: null,
      history: [{ at: isoOffset(simulationNow, -15), actorId: 'usr-05', summary: 'تعریف خروجی برنامه‌ریزی‌شده همراه با شرط‌های آمادگی.' }],
      createdAt: isoOffset(simulationNow, -15),
      updatedAt: isoOffset(simulationNow, -2),
    },
    {
      id: 'deliv-02',
      projectId: 'proj-02',
      title: 'دارایی مرجع نیروگاه‌ها نسخه ۲.۱ (مصرف داخلی)',
      description: 'خروجی تکمیل‌شده داخلی — آماده استفاده مجدد، فاقد پذیرش کارفرمای خارجی.',
      ownerUserId: 'usr-05',
      plannedDate: isoOffset(simulationNow, -35).slice(0, 10),
      recipientKind: 'internal',
      recipientLabel: 'کاتالوگ داخلی دیتا ریس',
      relatedTaskIds: (tasksByProject.get('proj-02') ?? []).slice(-2).map((t) => t.id),
      requiredAssetIds: asset01 ? [asset01.id] : [],
      pinnedVersionId: asset01Ver?.id ?? null,
      pinnedVersionLabel: asset01Ver?.versionLabel ?? null,
      milestoneId: milestones.find((m) => m.projectId === 'proj-02')?.id ?? null,
      conditions: [
        { id: 'dc-21', kind: 'work_completed', label: 'تکمیل تمام گام‌های تولید مرجع', status: 'met', mandatory: true, evidenceNote: 'انجام‌شده', linkedEntityId: null },
        { id: 'dc-22', kind: 'version_registered', label: 'ثبت نسخه ۲.۱ در کاتالوگ', status: 'met', mandatory: true, evidenceNote: asset01Ver?.versionLabel ?? 'v2.1', linkedEntityId: asset01Ver?.id ?? null },
        { id: 'dc-23', kind: 'quality_passed', label: 'گذر از کنترل کیفیت جامع', status: 'met', mandatory: true, evidenceNote: 'تأیید‌شده توسط تیم کیفیت', linkedEntityId: null },
        { id: 'dc-24', kind: 'review_completed', label: 'بازبینی مستقل داخلی', status: 'met', mandatory: true, evidenceNote: 'تأیید‌شده', linkedEntityId: null },
      ],
      linkedDeliveryId: null,
      history: [{ at: isoOffset(simulationNow, -36), actorId: 'usr-22', summary: 'تمام شرط‌های آمادگی داخلی تأیید شد.' }],
      createdAt: isoOffset(simulationNow, -55),
      updatedAt: isoOffset(simulationNow, -36),
    },
    {
      id: 'deliv-03',
      projectId: 'proj-07',
      title: 'نسخه آزمایشی پیکره صوتی ۵۰۰ ساعته',
      description: 'بسته نمونه با برچسب‌گذاری گفتار فارسی جهت بازبینی کیفیت.',
      ownerUserId: 'usr-22',
      plannedDate: isoOffset(simulationNow, 21).slice(0, 10),
      recipientKind: 'internal',
      recipientLabel: 'تیم پژوهش زبان و گفتار',
      relatedTaskIds: p7Tasks.slice(11, 13).map((t) => t.id),
      requiredAssetIds: [],
      pinnedVersionId: null,
      pinnedVersionLabel: null,
      milestoneId: milestones.find((m) => m.projectId === 'proj-07')?.id ?? null,
      conditions: [
        { id: 'dc-31', kind: 'work_completed', label: 'تکمیل ضبط و قطعه‌بندی', status: 'unmet', mandatory: true, evidenceNote: null, linkedEntityId: null },
        { id: 'dc-32', kind: 'quality_passed', label: 'توافق بالای معیار میان برچسب‌گذاران', status: 'unknown', mandatory: true, evidenceNote: null, linkedEntityId: null },
      ],
      linkedDeliveryId: null,
      history: [{ at: isoOffset(simulationNow, -10), actorId: 'usr-22', summary: 'تعریف خروجی میانی پیکره صوتی.' }],
      createdAt: isoOffset(simulationNow, -10),
      updatedAt: isoOffset(simulationNow, -4),
    },
    {
      id: 'deliv-04',
      projectId: 'proj-05',
      title: 'شاخص هفتگی قیمت کالاهای پایه (چرخه جاری)',
      description: 'خروجی چرخه نگهداری پیوسته؛ در معرض خطر تأخیر به‌علت دریفت منبع.',
      ownerUserId: 'usr-12',
      plannedDate: isoOffset(simulationNow, 2).slice(0, 10),
      recipientKind: 'internal',
      recipientLabel: 'سرویس تحلیلی بازار',
      relatedTaskIds: p5Tasks.slice(0, 2).map((t) => t.id),
      requiredAssetIds: asset12 ? [asset12.id] : [],
      pinnedVersionId: asset12Ver?.id ?? null,
      pinnedVersionLabel: asset12Ver?.versionLabel ?? null,
      milestoneId: null,
      conditions: [
        { id: 'dc-41', kind: 'input_available', label: 'دریافت موفق از منبع نرخ هفتگی', status: 'unmet', mandatory: true, evidenceNote: 'متوقف در اثر تغییر ساختار منبع', linkedEntityId: srcDrift?.id ?? null },
        { id: 'dc-42', kind: 'quality_passed', label: 'کنترل تازگی سری زمانی', status: 'unknown', mandatory: true, evidenceNote: null, linkedEntityId: null },
      ],
      linkedDeliveryId: proj3Delivery?.id ?? null,
      history: [{ at: isoOffset(simulationNow, -4), actorId: 'usr-12', summary: 'وضعیت به دلیل خطای دریافت در معرض خطر قرار گرفت.' }],
      createdAt: isoOffset(simulationNow, -30),
      updatedAt: isoOffset(simulationNow, -4),
    },
  )

  // Scope change proposal (separate from approved baseline!)
  scopeChangeProposals.push({
    id: 'scp-01',
    projectId: 'proj-01',
    title: 'اصلاح زمان‌بندی فاز بسته‌بندی و افزودن پایش تغییر ساختار',
    proposedChange: 'افزودن ۵ روز کاری به موعد تحویل بسته ۱.۳ و گنجاندن فعالیت پایش پورتال آمار صنعتی در خط مبنای جدید.',
    reason: 'تأخیر در دریافت گزارش‌های استانی بهره‌برداران و نیاز به پیشگیری از دریفت آتی.',
    affectedTaskIds: [p1Tasks[12]?.id, p1Tasks[19]?.id].filter((x): x is string => Boolean(x)),
    scheduleImpactDays: 5,
    effortImpactHours: 16,
    affectedDeliverableIds: ['deliv-01'],
    status: 'proposed',
    decisionRequestId: null,
    proposedByUserId: 'usr-05',
    decidedByUserId: null,
    decidedAt: null,
    decisionNote: null,
    createdAt: isoOffset(simulationNow, -2),
    updatedAt: isoOffset(simulationNow, -1),
  })

  // Readable project events
  projectEvents.push(
    {
      id: 'pev-01',
      projectId: 'proj-01',
      actorId: 'usr-01',
      action: 'baseline.approved',
      entityKind: 'baseline',
      entityId: 'bsl-p1-v1',
      summary: 'خط مبنای مصوب نسخه ۱ پروژه پایش مراکز صنعتی کشور تصویب شد.',
      previousValue: 'پیش‌نویس',
      newValue: 'تصویب‌شده (نسخه ۱)',
      reason: 'شروع رسمی برنامه اجرایی',
      decisionId: null,
      createdAt: isoOffset(simulationNow, -20),
    },
    {
      id: 'pev-02',
      projectId: 'proj-01',
      actorId: 'usr-12',
      action: 'blocker.added',
      entityKind: 'blocker',
      entityId: 'blk-01',
      summary: 'مانع «نقص گزارش استانی نام بهره‌برداران» روی فعالیت گردآوری ثبت شد.',
      previousValue: 'بدون مانع',
      newValue: 'مسدود (کمبود ورودی)',
      reason: 'دریافت‌نشدن پیوست رسمی سه استان مرکزی',
      decisionId: null,
      createdAt: isoOffset(simulationNow, -5),
    },
    {
      id: 'pev-03',
      projectId: 'proj-01',
      actorId: 'usr-05',
      action: 'scope_change.proposed',
      entityKind: 'scope_change',
      entityId: 'scp-01',
      summary: 'پیشنهاد تغییر دامنه و اصلاح ۵ روزه زمان‌بندی ثبت شد (در انتظار تصمیم).',
      previousValue: 'خط مبنای نسخه ۱',
      newValue: 'پیشنهاد باز',
      reason: 'تأخیر در گزارش‌های استانی',
      decisionId: null,
      createdAt: isoOffset(simulationNow, -2),
    },
    {
      id: 'pev-04',
      projectId: 'proj-05',
      actorId: 'usr-12',
      action: 'risk.converted_to_issue',
      entityKind: 'issue',
      entityId: 'iss-02',
      summary: 'ریسک تغییر ساختار درگاه نرخ هفتگی پس از وقوع خطای اجرا به مسئله تبدیل شد.',
      previousValue: 'ریسک باز',
      newValue: 'مسئله بحرانی در حال بررسی',
      reason: 'شکست اجرای دریافت op-fail-01',
      decisionId: null,
      createdAt: isoOffset(simulationNow, -4),
    },
  )

  return {
    taskDependencies,
    milestoneMeta,
    projectTemplates: BUILT_IN_PROJECT_TEMPLATES.map((t) => ({ ...t })),
    projectRisks,
    projectIssues,
    taskBlockers,
    projectDataLinks,
    projectBaselines,
    projectDeliverables,
    scopeChangeProposals,
    projectEvents,
  }
}
