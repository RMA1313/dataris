import type {
  AssetVersion,
  DataAsset,
  DataProduct,
  DataSource,
  DataTaskType,
  Project,
  ProjectExtendedMeta,
  ProjectPhase,
  QualityIssue,
  Task,
  TaskEntityReference,
  TaskProjectMeta,
  TaskWorkflowMeta,
  WorkPackage,
} from '../domain/types'

export interface ProjectSeedInput {
  simulationNow: string
  projects: Project[]
  tasks: Task[]
  taskWorkflowMeta: TaskWorkflowMeta[]
  assets: DataAsset[]
  assetVersions: AssetVersion[]
  sources: DataSource[]
  products: DataProduct[]
  qualityIssues: QualityIssue[]
}

export interface ProjectSeedExtensions {
  projectMeta: ProjectExtendedMeta[]
  projectPhases: ProjectPhase[]
  workPackages: WorkPackage[]
  taskProjectMeta: TaskProjectMeta[]
  taskEntityReferences: TaskEntityReference[]
}

const PROJECT_META_CONFIG: Record<
  string,
  { code: string; purpose: string; priority: ProjectExtendedMeta['priority']; domains: string[]; output: string }
> = {
  'proj-01': {
    code: 'IND',
    purpose: 'ایجاد مرجع یکپارچه مراکز صنعتی، شهرک‌ها و بهره‌برداران برای تصمیم‌گیری صنعتی و پاسخ به درخواست کارفرمای ب.',
    priority: 'high',
    domains: ['صنعت و معدن', 'جغرافیا', 'ثبت شرکت‌ها'],
    output: 'بسته داده استاندارد کارخانه‌ها و بهره‌برداران استانی',
  },
  'proj-02': {
    code: 'PWR',
    purpose: 'تکمیل دارایی مرجع نیروگاه‌های حرارتی، آبی و تجدیدپذیر کشور با ظرفیت و موقعیت تأییدشده.',
    priority: 'high',
    domains: ['انرژی', 'جغرافیا'],
    output: 'دارایی مرجع نیروگاه‌ها نسخه ۲.۱',
  },
  'proj-03': {
    code: 'SEP',
    purpose: 'تأمین بسته تحویلی ترکیبی نیروگاه و بار شبکه برای پایش انرژی سپهر.',
    priority: 'critical',
    domains: ['انرژی', 'سری زمانی'],
    output: 'محصول تحویلی انرژی سپهر',
  },
  'proj-04': {
    code: 'CMP',
    purpose: 'نگهداری و به‌روزرسانی گراف روابط مالکیت و شناسه ملی بنگاه‌های اقتصادی.',
    priority: 'medium',
    domains: ['اقتصاد', 'گراف'],
    output: 'پایگاه پایه شرکت‌ها و گراف مالکیت',
  },
  'proj-05': {
    code: 'CMD',
    purpose: 'پایش پیوسته و استانداردسازی سری زمانی قیمت کالاهای پایه و فلزات.',
    priority: 'high',
    domains: ['بازار', 'سری زمانی'],
    output: 'سری زمانی قیمت هفتگی کالاهای پایه',
  },
  'proj-06': {
    code: 'TRN',
    purpose: 'تهیه لایه‌های مکانی شبکه حمل‌ونقل جاده‌ای و ریلی با کنترل توپولوژی.',
    priority: 'medium',
    domains: ['حمل‌ونقل', 'جغرافیا'],
    output: 'اطلس برداری مسیرها و پایانه‌های بار',
  },
  'proj-07': {
    code: 'AUD',
    purpose: 'توسعه پیکره صوتی و برچسب‌گذاری گفتار فارسی با پوشش گویش‌های منطقه‌ای.',
    priority: 'high',
    domains: ['زبان و گفتار', 'صوت'],
    output: 'پیکره صوتی برچسب‌خورده فارسی',
  },
  'proj-08': {
    code: 'CLM',
    purpose: 'بازسازی و رفع نواقص کیفیت شاخص‌های اقلیمی ایستگاه‌های ارتفاع بالا.',
    priority: 'critical',
    domains: ['محیط زیست', 'سری زمانی'],
    output: 'نسخه اصلاح‌شده شاخص‌های اقلیمی البرز',
  },
  'proj-09': {
    code: 'LAW',
    purpose: 'گردآوری و استخراج ساختاریافته اسناد حقوقی و بخشنامه‌های اقتصادی.',
    priority: 'medium',
    domains: ['اسناد رسمی', 'متن'],
    output: 'پیکره متنی قوانین و مقررات اقتصادی',
  },
  'proj-10': {
    code: 'SCG',
    purpose: 'ساخت محصول تحلیلی گراف زنجیره تأمین میان کارخانه‌ها و تأمین‌کنندگان.',
    priority: 'medium',
    domains: ['صنعت و معدن', 'گراف'],
    output: 'محصول گراف زنجیره تأمین',
  },
  'proj-11': {
    code: 'TRF',
    purpose: 'گردآوری نمونه‌های تصویری و ویدئویی جهت ارزیابی الگوریتم‌های شمارش خودرو.',
    priority: 'low',
    domains: ['حمل‌ونقل', 'تصویر و ویدئو'],
    output: 'مجموعه برچسب‌خورده تصاویر ترافیک شهری',
  },
  'proj-12': {
    code: 'STR',
    purpose: 'طراحی خط لوله دریافت جریان رویدادهای زنده و اسناد نیمه‌ساختاریافته بازار.',
    priority: 'low',
    domains: ['بازار', 'جریان زنده'],
    output: 'پایشگر رویدادهای وب و جریان زنده',
  },
}

const RICH_TASK_TITLES: Record<string, string[]> = {
  'proj-01': [
    'تعیین قلمرو و فیلدهای اجباری مراکز صنعتی کارفرمای ب',
    'شناسایی درگاه‌های استانی پروانه‌های بهره‌برداری صنعتی',
    'گردآوری نام بهره‌برداران از گزارش‌های استانی (شکاف درخواست req-06)',
    'پالایش کدهای آیسیک و تطبیق رده‌های تولیدی',
    'حذف رکوردهای تکراری کارخانه‌های دارای چند پروانه',
    'یکسان‌سازی واحد ظرفیت تولید و مصرف انرژی',
    'نگاشت جدول استانی به طرح استاندارد دارایی صنعتی',
    'تعریف قواعد کنترل صحت شناسه ملی بهره‌بردار',
    'ارزیابی کیفیت نمونه آزمایشی سه استان مرکزی',
    'اصلاح مغایرت کد پستی شهرک‌های صنعتی شمال‌غرب',
    'تکمیل واژه‌نامه دامنه و شناسنامه فیلدهای جدید',
    'ثبت شواهد نسب‌شناسی منابع استانی متصل',
    'تهیه بسته نامزد تحویل مراکز صنعتی نسخه ۱.۳',
    'بازبینی نهایی متولی داده پیش از تحویل به کارفرما',
    'تهیه خلاصه پوشش استانی برای جلسه پذیرش',
    'جمع‌بندی پرسش‌های باز درباره کارگاه‌های غیرفعال',
    'نگارش راهنمای استفاده و محدودیت‌های شناخته‌شده',
    'آرشیو امن نسخه مبنای تحویل‌داده‌شده',
    'تنظیم هشدار تغییر ساختار پورتال آمار صنعتی',
    'گزارش نهایی چرخه به‌روزرسانی مراکز صنعتی',
  ],
  'proj-02': [
    'بازبینی دامنه نیروگاه‌های حرارتی، آبی و تجدیدپذیر',
    'ارزیابی کامل‌بودن پورتال ملی انرژی و جداول فصلی',
    'استخراج فهرست نیروگاه‌ها و مشخصات واحدهای تولیدی',
    'تطبیق نام بهره‌برداران با پایگاه ثبت شرکت‌ها',
    'پاک‌سازی مختصات جغرافیایی خارج از محدوده مرزی',
    'یکسان‌سازی واحد ظرفیت اسمی به مگاوات',
    'نگاشت ستون‌های سوخت مصرفی به فرهنگ‌داده مرجع',
    'تنظیم قواعد کنترل پیوستگی سال‌های بهره‌برداری',
    'اجرای ارزیابی کیفیت جامع روی نسخه نامزد ۲.۰',
    'رفع مغایرت ظرفیت سه نیروگاه سیکل ترکیبی',
    'تدوین مستندات فنی و جدول تغییرات نسخه',
    'ثبت زنجیره نسب‌شناسی فایل‌های خام تا دارایی نهایی',
    'تولید بسته مرجع نهایی نیروگاه‌ها نسخه ۲.۱',
    'بازبینی مستقل تیم تضمین کیفیت روی خروجی مرجع',
    'تأیید نهایی متولی دارایی برای انتشار داخلی',
    'انتقال مستندات به کاتالوگ سازمانی',
    'تحویل راهنمای کوئری به تیم محصول انرژی',
    'آرشیو ماندگار فایل‌های پشتیبان تأییدشده',
    'تعریف برنامه نگهداری فصلی منابع نیروگاهی',
    'بستن رسمی پروژه و ثبت درس‌آموخته‌ها',
  ],
  'proj-07': [
    'تدوین پروتکل ضبط و پوشش گویش‌های محلی فارسی',
    'ارزیابی کیفیت آرشیوهای صوتی آزاد و دانشگاهی',
    'جمع‌آوری نمونه صوتی گفتار محاوره‌ای و رسمی',
    'حذف فایل‌های دارای نویز شدید یا قطع صدا',
    'یکسان‌سازی نرخ نمونه‌برداری به ۱۶ کیلوهرتز',
    'تقسیم‌بندی قطعات صوتی بلند به بازه‌های ۶ تا ۱۲ ثانیه',
    'نگاشت متاداده گوینده، سن و گویش به شِمای پیکره',
    'تعریف راهنمای برچسب‌گذاری و علائم نگارشی گفتار',
    'اجرای بازبینی تصادفی ۱۰٪ روی برچسب‌های اولیه',
    'اصلاح خطاهای تبدیل گفتار به نوشتار در گویش جنوبی',
    'تکمیل شناسنامه حریم خصوصی و حذف اطلاعات شخصی',
    'ثبت نسب‌شناسی قطعات صوتی تا بسته‌های آموزشی',
    'بسته‌بندی نسخه آزمایشی پیکره صوتی ۵۰۰ ساعته',
    'بازبینی مستقل هماهنگی میان برچسب‌گذاران',
    'تهیه گزارش توزیع گویش‌ها و زمان کل ضبط',
    'ارزیابی شکاف پوشش در لهجه‌های شرقی کشور',
    'تدوین راهنمای استفاده پژوهشی و شرایط مجوز',
    'آرشیو نسخه مبنای فایل‌های FLAC تأییدشده',
    'طراحی جریان کنترل کیفیت خودکار برای ضبط‌های بعدی',
    'جمع‌بندی نتایج آزمایشی و برنامه‌ریزی فاز دوم',
  ],
}

const DEFAULT_TASK_TYPES: DataTaskType[] = [
  'requirements_analysis',
  'source_discovery',
  'data_acquisition',
  'entity_resolution',
  'cleaning_normalization',
  'transformation',
  'schema_mapping',
  'quality_review',
  'quality_review',
  'remediation',
  'documentation',
  'documentation',
  'packaging',
  'internal_review',
  'external_coordination',
  'external_coordination',
  'documentation',
  'packaging',
  'source_evaluation',
  'decision_required',
]

function isoOffset(baseIso: string, deltaDays: number): string {
  const d = new Date(baseIso)
  d.setUTCDate(d.getUTCDate() + deltaDays)
  return d.toISOString()
}

export function buildProjectSeedExtensions(input: ProjectSeedInput): ProjectSeedExtensions {
  const { simulationNow, projects, tasks, taskWorkflowMeta, assets, assetVersions, sources, products, qualityIssues } = input
  const projectMeta: ProjectExtendedMeta[] = []
  const projectPhases: ProjectPhase[] = []
  const workPackages: WorkPackage[] = []
  const taskProjectMeta: TaskProjectMeta[] = []
  const taskEntityReferences: TaskEntityReference[] = []

  const workflowByTask = new Map(taskWorkflowMeta.map((m) => [m.taskId, m]))
  const tasksByProject = new Map<string, Task[]>()
  for (const t of tasks) {
    const arr = tasksByProject.get(t.projectId) ?? []
    arr.push(t)
    tasksByProject.set(t.projectId, arr)
  }
  const firstVersionByAsset = new Map<string, AssetVersion>()
  for (const v of assetVersions) {
    if (!firstVersionByAsset.has(v.assetId)) firstVersionByAsset.set(v.assetId, v)
  }
  const sourceById = new Map(sources.map((s) => [s.id, s]))
  let refSeq = 1

  for (const proj of projects) {
    const cfg = PROJECT_META_CONFIG[proj.id] ?? {
      code: proj.id.toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 4) || 'PRJ',
      purpose: proj.description,
      priority: 'medium' as const,
      domains: ['داده سازمانی'],
      output: 'خروجی استاندارد پروژه',
    }

    // Realistic structural variation per project (mandatory FP-05B correction 3.2)
    const structureMap: Record<
      string,
      {
        phases: number
        wps: number
        lifecycle: ProjectExtendedMeta['lifecycleStatus']
        isContinuous: boolean
        cadenceLabel: string | null
        templateId: string | null
      }
    > = {
      'proj-01': { phases: 3, wps: 4, lifecycle: 'active', isContinuous: false, cadenceLabel: null, templateId: 'tpl-dataset' },
      'proj-02': { phases: 2, wps: 0, lifecycle: 'completed', isContinuous: false, cadenceLabel: null, templateId: 'tpl-acquisition' },
      'proj-03': { phases: 2, wps: 2, lifecycle: 'active', isContinuous: false, cadenceLabel: null, templateId: 'tpl-product' },
      'proj-04': { phases: 0, wps: 0, lifecycle: 'active', isContinuous: true, cadenceLabel: 'ماهانه', templateId: 'tpl-refresh' },
      'proj-05': { phases: 1, wps: 0, lifecycle: 'active', isContinuous: true, cadenceLabel: 'هفتگی', templateId: 'tpl-refresh' },
      'proj-06': { phases: 0, wps: 0, lifecycle: 'active', isContinuous: false, cadenceLabel: null, templateId: 'tpl-empty' },
      'proj-07': { phases: 3, wps: 3, lifecycle: 'active', isContinuous: false, cadenceLabel: null, templateId: 'tpl-audio' },
      'proj-08': { phases: 2, wps: 0, lifecycle: 'active', isContinuous: false, cadenceLabel: null, templateId: 'tpl-quality' },
      'proj-09': { phases: 1, wps: 0, lifecycle: 'paused', isContinuous: false, cadenceLabel: null, templateId: 'tpl-acquisition' },
      'proj-10': { phases: 2, wps: 2, lifecycle: 'active', isContinuous: false, cadenceLabel: null, templateId: 'tpl-product' },
      'proj-11': { phases: 0, wps: 0, lifecycle: 'planning', isContinuous: false, cadenceLabel: null, templateId: 'tpl-research' },
      'proj-12': { phases: 0, wps: 0, lifecycle: 'draft', isContinuous: false, cadenceLabel: null, templateId: 'tpl-empty' },
    }
    const struct = structureMap[proj.id] ?? {
      phases: 0,
      wps: 0,
      lifecycle: 'active' as const,
      isContinuous: false,
      cadenceLabel: null,
      templateId: null,
    }
    if (struct.isContinuous) {
      proj.targetEndAt = null
    }

    projectMeta.push({
      projectId: proj.id,
      code: cfg.code,
      purpose: cfg.purpose,
      priority: cfg.priority,
      startDate: proj.createdAt,
      dataDomains: cfg.domains,
      status: 'active',
      lifecycleStatus: struct.lifecycle,
      templateId: struct.templateId,
      isContinuous: struct.isContinuous,
      cadenceLabel: struct.cadenceLabel,
      defaultWeightMethod: proj.id === 'proj-07' ? 'approved_effort' : 'approved_task_weight',
      archivedAt: null,
      updatedAt: simulationNow,
      primaryOutputSummary: cfg.output,
      requiresReviewerForCompletion: proj.type === 'customer' || proj.id === 'proj-07',
    })

    const phaseDefs = [
      { title: '۱. شناسایی و گردآوری', description: 'تعریف دامنه، کشف منابع معتبر و دریافت داده‌های خام.' },
      { title: '۲. پردازش و کنترل کیفیت', description: 'پاک‌سازی، نگاشت شِما، ارزیابی کیفیت و رفع مغایرت‌ها.' },
      { title: '۳. بسته‌بندی و تحویل', description: 'مستندسازی، بازبینی نهایی، تحویل و آرشیو امن.' },
    ]
    const createdPhaseIds: string[] = []
    for (let i = 0; i < struct.phases; i++) {
      const pid = `ph-${proj.id}-${i + 1}`
      createdPhaseIds.push(pid)
      projectPhases.push({
        id: pid,
        projectId: proj.id,
        title: phaseDefs[i].title,
        description: phaseDefs[i].description,
        sortOrder: i,
        archivedAt: null,
        createdAt: proj.createdAt,
      })
    }

    const wpDefs = [
      { phaseIdx: 0, title: 'نیازمندی‌ها و ارزیابی منابع', description: 'تعیین معیارهای پوشش و راستی‌آزمایی منابع اولیه.' },
      { phaseIdx: 1, title: 'پاک‌سازی و یکپارچه‌سازی', description: 'تبدیل، رفع تکراری‌ها و استانداردسازی طرح داده.' },
      { phaseIdx: 1, title: 'ارزیابی و تضمین کیفیت', description: 'اجرای قواعد کیفیت و اصلاح نواقص گزارش‌شده.' },
      { phaseIdx: 2, title: 'تحویل، پذیرش و نگهداری', description: 'بسته‌بندی محصول، بازبینی مستقل و مستندسازی.' },
    ]
    const createdWpIds: string[] = []
    for (let i = 0; i < struct.wps; i++) {
      const wpid = `wp-${proj.id}-${i + 1}`
      createdWpIds.push(wpid)
      const phaseId = createdPhaseIds[Math.min(wpDefs[i].phaseIdx, Math.max(0, createdPhaseIds.length - 1))] ?? null
      workPackages.push({
        id: wpid,
        projectId: proj.id,
        phaseId,
        title: wpDefs[i].title,
        description: wpDefs[i].description,
        sortOrder: i,
        archivedAt: null,
        createdAt: proj.createdAt,
      })
    }

    const projTasks = tasksByProject.get(proj.id) ?? []
    const richTitles = RICH_TASK_TITLES[proj.id]
    const projAssets = assets.filter((a) => proj.assetIds.includes(a.id) || a.projectIds.includes(proj.id))
    const fallbackAsset = projAssets[0] ?? assets[0]
    const fallbackSource = (proj.sourceIds.length ? sourceById.get(proj.sourceIds[0]) : undefined) ?? sources[0]
    const projAssetIdSet = new Set(projAssets.map((a) => a.id))
    const projProduct =
      products.find((pr) => pr.workspaceId === proj.workspaceId && pr.assetIds.some((aid) => projAssetIdSet.has(aid))) ??
      products.find((pr) => pr.workspaceId === proj.workspaceId) ??
      null
    const projIssue = qualityIssues.find((q) => projAssetIdSet.has(q.assetId) && q.status === 'open') ?? null

    projTasks.forEach((task, idx) => {
      // Enrich authentic Persian task titles for flagship demo projects
      if (richTitles?.[idx] && task.id !== 'tsk-003') {
        task.title = richTitles[idx]
      }
      const code = `${cfg.code}-${String(idx + 1).padStart(3, '0')}`
      const phaseId =
        createdPhaseIds.length === 0
          ? null
          : createdPhaseIds[Math.min(Math.floor((idx / Math.max(projTasks.length, 1)) * createdPhaseIds.length), createdPhaseIds.length - 1)]
      const workPackageId =
        createdWpIds.length === 0
          ? null
          : createdWpIds[Math.min(Math.floor((idx / Math.max(projTasks.length, 1)) * createdWpIds.length), createdWpIds.length - 1)]

      // Keep subtasks authentic only on hierarchical projects
      let parentTaskId: string | null = null
      if (createdWpIds.length >= 2) {
        if (idx === 3 || idx === 4) {
          parentTaskId = projTasks[2]?.id ?? null
        } else if (idx === 9) {
          parentTaskId = projTasks[8]?.id ?? null
        }
      }

      const taskType: DataTaskType =
        proj.id === 'proj-07' && idx === 7
          ? 'annotation_labeling'
          : DEFAULT_TASK_TYPES[idx % DEFAULT_TASK_TYPES.length]

      const wf = workflowByTask.get(task.id)
      const isExecutionDriven = proj.id === 'proj-01' && idx === 8
      const linkedQualityIssueId = proj.id === 'proj-08' && idx === 17 && projIssue ? projIssue.id : null

      // Scenario C (proj-07): keep several effort values unknown (null) to avoid fabricated %
      // Scenario A (proj-01): realistic mix with known durations for CPM
      const estimatedHours =
        proj.id === 'proj-07' && idx % 3 === 0
          ? null
          : proj.id === 'proj-11'
            ? null
            : idx % 5 === 0
              ? null
              : 4 + ((idx * 3) % 24)

      const isEarlyUnscheduled = (proj.id === 'proj-11' && idx >= 6) || (proj.id === 'proj-12' && idx >= 4) || (idx >= 17 && proj.id === 'proj-01')
      const baseStartOffset = proj.id === 'proj-02' ? -55 + idx * 2 : -22 + idx * 3
      const durationWorkingDays = isEarlyUnscheduled ? null : Math.max(2, 2 + (idx % 4))
      const plannedStartAt = isEarlyUnscheduled ? null : isoOffset(simulationNow, baseStartOffset)
      const plannedEndAt =
        isEarlyUnscheduled || durationWorkingDays === null
          ? null
          : isoOffset(simulationNow, baseStartOffset + durationWorkingDays + Math.floor(durationWorkingDays / 5) * 2)
      if (proj.id === 'proj-01' && idx === 2) {
        // Delayed upstream task in Scenario A
        task.dueAt = isoOffset(simulationNow, -4)
      } else if (proj.id === 'proj-02') {
        task.status = 'completed'
        task.completedAt = task.completedAt ?? isoOffset(simulationNow, -40 + idx)
      } else if (plannedEndAt && !task.dueAt && !struct.isContinuous) {
        task.dueAt = plannedEndAt
      }

      const previousStatusBeforeBlock = task.status === 'blocked' ? 'in_progress' : null

      const criteria = [
        {
          id: `crt-${task.id}-1`,
          label: idx === 7 ? 'انطباق کامل با راهنمای کیفیت دامنه' : 'ثبت شواهد انجام و بازبینی ورودی',
          done: task.status === 'completed' || task.status === 'in_review',
          mandatory: true,
        },
        ...(idx % 3 === 0
          ? [
              {
                id: `crt-${task.id}-2`,
                label: 'به‌روزرسانی فراداده و یادداشت فنی',
                done: task.status === 'completed',
                mandatory: false,
              },
            ]
          : []),
      ]

      taskProjectMeta.push({
        taskId: task.id,
        code,
        phaseId,
        workPackageId,
        parentTaskId,
        sortOrder: idx * 10,
        taskType,
        collaboratorIds:
          task.assigneeIds.length > 0 && proj.memberUserIds.length > 2
            ? [proj.memberUserIds[(idx + 2) % proj.memberUserIds.length]].filter((u) => !task.assigneeIds.includes(u))
            : [],
        teamId: proj.teamIds[idx % proj.teamIds.length] ?? proj.leadTeamId,
        plannedStartAt,
        plannedEndAt,
        durationWorkingDays,
        actualStartAt:
          task.status === 'in_progress' || task.status === 'in_review' || task.status === 'completed' || task.status === 'blocked'
            ? isoOffset(simulationNow, baseStartOffset + 1)
            : null,
        estimatedHours,
        weightApproved: !(proj.id === 'proj-07' && idx >= 14),
        isBaselineScopeAddition: proj.id === 'proj-01' && idx === 19,
        previousStatusBeforeBlock,
        criteria,
        cancellationReason: task.status === 'cancelled' ? 'تغییر اولویت دامنه در بازبینی میان‌دوره‌ای پروژه.' : null,
        isExecutionDriven,
        linkedQualityIssueId,
        updatedAt: simulationNow,
        archivedAt: null,
      })

      if (wf && task.status === 'in_review' && wf.acceptanceCriteria.length === 0) {
        wf.acceptanceCriteria = criteria.map((c) => c.label)
      }

      // Add meaningful typed data references (input, output, reference, evidence, dependency)
      if (idx === 2 && fallbackSource) {
        taskEntityReferences.push({
          id: `tref-${String(refSeq++).padStart(4, '0')}`,
          taskId: task.id,
          entityKind: 'source',
          entityId: fallbackSource.id,
          relationKind: 'input',
          label: fallbackSource.name,
          note: 'منبع اصلی دریافت اطلاعات این گام',
          createdByUserId: proj.managerUserId,
          createdAt: task.createdAt,
        })
      }
      if ((idx === 2 || idx === 6 || idx === 8 || idx === 12 || idx === 13) && fallbackAsset) {
        const pinnedVer = firstVersionByAsset.get(fallbackAsset.id)
        taskEntityReferences.push({
          id: `tref-${String(refSeq++).padStart(4, '0')}`,
          taskId: task.id,
          entityKind: pinnedVer ? 'asset_version' : 'asset',
          entityId: pinnedVer ? pinnedVer.id : fallbackAsset.id,
          relationKind: idx === 12 ? 'output' : idx === 13 ? 'evidence' : 'reference',
          label: fallbackAsset.name,
          pinnedVersionLabel: pinnedVer ? pinnedVer.versionLabel : null,
          note: pinnedVer ? 'نسخه قفل‌شده برای تضمین تکرارپذیری بازبینی' : 'دارایی مرتبط در کاتالوگ',
          createdByUserId: proj.managerUserId,
          createdAt: task.createdAt,
        })
      }
      if (idx === 12 && projProduct) {
        taskEntityReferences.push({
          id: `tref-${String(refSeq++).padStart(4, '0')}`,
          taskId: task.id,
          entityKind: 'product',
          entityId: projProduct.id,
          relationKind: 'output',
          label: projProduct.name,
          note: 'محصول نهایی هدف بسته‌بندی',
          createdByUserId: proj.managerUserId,
          createdAt: task.createdAt,
        })
      }
      if (linkedQualityIssueId && projIssue) {
        taskEntityReferences.push({
          id: `tref-${String(refSeq++).padStart(4, '0')}`,
          taskId: task.id,
          entityKind: 'quality_issue',
          entityId: projIssue.id,
          relationKind: 'dependency',
          label: projIssue.title,
          note: 'رفع این اشکال کیفیت پیش‌نیاز بستن فعالیت است',
          createdByUserId: proj.managerUserId,
          createdAt: task.createdAt,
        })
      }
    })
  }

  return {
    projectMeta,
    projectPhases,
    workPackages,
    taskProjectMeta,
    taskEntityReferences,
  }
}
