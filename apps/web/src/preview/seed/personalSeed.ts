import type {
  ActivityEvent,
  CollaborationEntry,
  CustomerContact,
  CustomerRequest,
  DataAsset,
  DataResponsibility,
  DataSource,
  DecisionRequest,
  Delivery,
  InboxItem,
  NotificationPreferences,
  NotificationRecord,
  OperationRecord,
  PersonalWorkType,
  PreviewUser,
  Project,
  QualityIssue,
  Task,
  TaskWorkflowMeta,
} from '../domain/types'

export const DEFAULT_NOTIFICATION_PREFS: NotificationPreferences = {
  taskAssigned: true,
  mentions: true,
  reviews: true,
  deadlines: true,
  operations: true,
  quality: true,
  deliveries: true,
}

export function buildPersonalSeedExtensions(params: {
  simulationNow: string
  internalUsers: PreviewUser[]
  customerContacts: CustomerContact[]
  projects: Project[]
  tasks: Task[]
  assets: DataAsset[]
  sources: DataSource[]
  requests: CustomerRequest[]
  deliveries: Delivery[]
  qualityIssues: QualityIssue[]
  operations: OperationRecord[]
  dataResponsibilities: DataResponsibility[]
}): {
  taskWorkflowMeta: TaskWorkflowMeta[]
  inboxItems: InboxItem[]
  decisionRequests: DecisionRequest[]
  notifications: NotificationRecord[]
  notificationPreferencesByUser: Record<string, NotificationPreferences>
  collaborationEntries: CollaborationEntry[]
  extraActivityEvents: ActivityEvent[]
} {
  const {
    simulationNow,
    internalUsers,
    customerContacts,
    projects,
    tasks,
    assets,
    sources,
    requests,
    deliveries,
    qualityIssues,
    operations,
    dataResponsibilities,
  } = params

  const baseMs = new Date(simulationNow).getTime()
  const dayIso = (offset: number, hour = 9) => {
    const dt = new Date(baseMs + offset * 86_400_000)
    dt.setUTCHours(hour, 0, 0, 0)
    return dt.toISOString().replace('.000Z', 'Z')
  }
  const ymd = (offset: number) => dayIso(offset).slice(0, 10)

  const projectMap = new Map(projects.map((p) => [p.id, p]))
  const userMap = new Map(internalUsers.map((u) => [u.id, u]))

  const inferWorkType = (t: Task, idx: number): PersonalWorkType => {
    const title = t.title
    if (title.includes('بازبینی') || title.includes('بررسی') || t.status === 'in_review') return 'review'
    if (title.includes('تأیید') || title.includes('پذیرش')) return 'approval'
    if (title.includes('اصلاح') || title.includes('پاک‌سازی')) return 'data_correction'
    if (title.includes('منبع') || title.includes('ارزیابی')) return 'source_evaluation'
    if (title.includes('گردآوری') || title.includes('استخراج') || title.includes('دریافت')) return 'acquisition'
    if (title.includes('پردازش') || title.includes('تلفیق') || title.includes('مدل')) return 'processing'
    if (title.includes('کیفیت') || title.includes('اعتبارسنجی')) return 'quality_investigation'
    if (title.includes('تحویل') || title.includes('بسته‌بندی') || title.includes('انتشار')) return 'delivery_preparation'
    if (idx % 17 === 0) return 'responsibility_follow_up'
    return 'task'
  }

  // Pick realistic anchor tasks for interactive FP-04 workflows
  const specialistTasks = tasks.filter((t) => t.assigneeIds.includes('usr-12') && t.status !== 'completed' && t.status !== 'cancelled')
  const readyTaskForStart = specialistTasks.find((t) => t.status === 'ready' || t.status === 'backlog') ?? tasks.find((t) => t.status === 'ready') ?? tasks[0]
  const inProgressTaskForBlock = specialistTasks.find((t) => t.status === 'in_progress' && t.id !== readyTaskForStart.id) ?? tasks.find((t) => t.status === 'in_progress') ?? tasks[1]
  const inReviewTask = tasks.find((t) => t.status === 'in_review') ?? tasks[2]
  const blockedTask = tasks.find((t) => t.status === 'blocked') ?? tasks[3]
  const qualityTask = tasks.find((t) => t.title.includes('کیفیت') && t.status !== 'completed') ?? tasks[4]
  const proj1 = projectMap.get(readyTaskForStart.projectId) ?? projects[0]
  const projReview = projectMap.get(inReviewTask.projectId) ?? projects[0]

  // Ensure key demonstration tasks have rich, deterministic due dates anchored to SIMULATION_NOW (2026-12-20)
  readyTaskForStart.dueAt = ymd(0) // Today
  if (!readyTaskForStart.assigneeIds.includes('usr-12')) readyTaskForStart.assigneeIds.push('usr-12')
  inProgressTaskForBlock.dueAt = ymd(2) // This week
  if (!inProgressTaskForBlock.assigneeIds.includes('usr-12')) inProgressTaskForBlock.assigneeIds.push('usr-12')
  inReviewTask.dueAt = ymd(1)
  if (!inReviewTask.assigneeIds.includes('usr-13')) inReviewTask.assigneeIds.push('usr-13')
  blockedTask.dueAt = ymd(-2) // Overdue & blocked!
  if (!blockedTask.assigneeIds.includes('usr-12')) blockedTask.assigneeIds.push('usr-12')
  qualityTask.dueAt = ymd(-1) // Overdue
  if (!qualityTask.assigneeIds.includes('usr-22')) qualityTask.assigneeIds.push('usr-22')

  // Build non-destructive workflow metadata for all 240 tasks
  const taskWorkflowMeta: TaskWorkflowMeta[] = tasks.map((t, idx) => {
    const isBlocked = t.id === blockedTask.id || t.status === 'blocked'
    const isQuality = t.id === qualityTask.id || t.title.includes('کیفیت')
    const isReview = t.id === inReviewTask.id || t.status === 'in_review'
    const workType = isQuality
      ? 'quality_investigation'
      : isReview
        ? 'review'
        : inferWorkType(t, idx)
    const reviewer =
      isReview || workType === 'review' || isQuality
        ? 'usr-22'
        : t.projectId === 'proj-01'
          ? 'usr-05'
          : 'usr-06'
    const sourceRef = workType === 'source_evaluation' || workType === 'acquisition'
      ? (sources[idx % sources.length]?.id ?? null)
      : null

    return {
      taskId: t.id,
      workType,
      description:
        t.id === readyTaskForStart.id
          ? 'آماده‌سازی نگاشت ستون‌های نهایی و کنترل سازگاری کلیدهای مرجع پیش از ورود به مرحله بازبینی کیفیت.'
          : t.id === inProgressTaskForBlock.id
            ? 'اجرای تبدیل ساختاریافته روی آخرین نسخه ورودی و مستندسازی تغییرات شما برای تیم کیفیت.'
            : t.id === inReviewTask.id
              ? 'بازبینی دقیق تکمیل فراداده، یکتایی کلیدها و انطباق خروجی با معیارهای پذیرش پروژه.'
              : t.id === blockedTask.id
                ? 'منتظر رفع ناهماهنگی ساختار در سرویس ورودی منبع پیش از ادامه یکپارچه‌سازی.'
                : `اجرای مرحله «${t.title}» در چارچوب برنامه کاری پروژه و ثبت مستندات مربوطه.`,
      reviewerUserId: reviewer,
      acceptanceCriteria:
        isQuality || isReview
          ? [
              'نبود رکورد تکراری در کلید اصلی دارایی',
              'تکمیل فیلدهای اجباری فراداده و منبع منشأ',
              'ثبت نتیجه بررسی در بخش گفت‌وگو و مستندات',
            ]
          : [
              'هم‌خوانی خروجی با نیازمندی‌های مصوب پروژه',
              'ثبت وضعیت و ارجاع به بازبین مجاز',
            ],
      isDateOnly: true,
      blockerState: isBlocked ? 'open' : 'none',
      blockerNote: isBlocked
        ? 'ساختار ستون‌های خروجی منبع نرخ هفتگی تغییر کرده و نیاز به هماهنگی با تیم گردآوری دارد.'
        : null,
      blockerReportedByUserId: isBlocked ? (t.assigneeIds[0] ?? 'usr-12') : null,
      blockerResponseNote: null,
      correctionNote: null,
      requiresEvidence: isQuality,
      evidenceNote: null,
      relatedSourceId: sourceRef,
    }
  })

  // Also ensure a few realistic upcoming / overdue / today tasks for E01/E02/E03/E04/E05/E06
  const activeProj1Tasks = tasks.filter((t) => t.projectId === proj1.id && t.status !== 'completed' && t.status !== 'cancelled')
  for (let i = 0; i < Math.min(4, activeProj1Tasks.length); i++) {
    const tk = activeProj1Tasks[i]
    if (tk.id === readyTaskForStart.id || tk.id === blockedTask.id) continue
    if (i === 0 && !tk.assigneeIds.includes('usr-05')) tk.assigneeIds.push('usr-05')
    if (i === 1 && !tk.assigneeIds.includes('usr-01')) tk.assigneeIds.push('usr-01')
    if (i === 2 && !tk.assigneeIds.includes('usr-03')) tk.assigneeIds.push('usr-03')
    if (i === 3 && !tk.assigneeIds.includes('usr-26')) tk.assigneeIds.push('usr-26')
    tk.dueAt = ymd(i - 1)
  }

  // Real linked entities
  const sharedAsset = assets.find((a) => a.id === 'asset-shared-01') ?? assets[0]
  const driftSource = sources.find((s) => s.id === 'src-drift-01') ?? sources[0]
  const unstewardedAsset = assets.find((a) => a.id === 'asset-15') ?? assets[1]
  const reqCustA = requests.find((r) => r.customerOrgId === 'cust-a') ?? requests[0]
  const reqCustB = requests.find((r) => r.customerOrgId === 'cust-b') ?? requests[1]
  const delRev2 = deliveries.find((d) => d.id === 'del-rev-2') ?? deliveries[0]
  const delB = deliveries.find((d) => d.id === 'del-b-01') ?? deliveries[1] ?? deliveries[0]
  const openIssue = qualityIssues.find((q) => q.status !== 'resolved') ?? qualityIssues[0]
  const failedOp = operations.find((o) => o.status === 'failed') ?? operations[0]
  const expiringResp = dataResponsibilities.find((r) => r.status === 'expiring') ?? dataResponsibilities[0]
  const cntCustA = customerContacts.find((c) => c.customerOrgId === 'cust-a')
  const cntCustB = customerContacts.find((c) => c.customerOrgId === 'cust-b')

  // Decisions & Approvals (typed for future FP-05, FP-12, FP-13, FP-14 integration)
  const decisionRequests: DecisionRequest[] = [
    {
      id: 'dec-review-01',
      kind: 'review',
      title: `بازبینی نهایی فعالیت: ${inReviewTask.title}`,
      contextSummary: 'نسخه جدید خروجی آماده بازبینی کیفیت و بررسی معیارهای پذیرش داخلی است.',
      requestedByUserId: inReviewTask.assigneeIds[0] ?? 'usr-13',
      assigneeUserIds: ['usr-22', 'usr-05'],
      entityKind: 'task',
      entityId: inReviewTask.id,
      projectId: projReview.id,
      workspaceId: projReview.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      evidenceSummary: 'گزارش یکتایی کلید اصلی و پوشش ۱۰۰٪ ستون‌های اجباری ثبت شده است.',
      dueAt: ymd(1),
      isDateOnly: true,
      status: 'pending',
      requiresExplanation: true,
      createdAt: dayIso(-1, 14),
      updatedAt: dayIso(-1, 14),
      history: [
        {
          id: 'dh-01',
          actorId: inReviewTask.assigneeIds[0] ?? 'usr-13',
          action: 'requested',
          note: 'برای بازبینی فنی و کنترل کیفیت ارسال شد.',
          createdAt: dayIso(-1, 14),
        },
      ],
    },
    {
      id: 'dec-approval-01',
      kind: 'approval',
      title: 'تأیید دامنه و اولویت‌بندی اصلاح منبع دارای تغییر ساختار',
      contextSummary: `تغییر ساختار در «${driftSource.name}» دو دارایی داده و یک محصول فعال را تحت‌تأثیر قرار داده است. تأیید مسیر اصلاح مورد نیاز است.`,
      requestedByUserId: 'usr-03',
      assigneeUserIds: ['usr-01', 'usr-02'],
      entityKind: 'source',
      entityId: driftSource.id,
      projectId: proj1.id,
      workspaceId: proj1.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      evidenceSummary: '۲ دارایی وابسته و ۱ محصول فعال با هشدار تغییر ساختار شناسایی شده‌اند.',
      dueAt: ymd(2),
      isDateOnly: true,
      status: 'pending',
      requiresExplanation: true,
      createdAt: dayIso(-2, 11),
      updatedAt: dayIso(-2, 11),
      history: [
        {
          id: 'dh-02',
          actorId: 'usr-03',
          action: 'requested',
          note: 'درخواست تأیید اولویت اصلاح در نشست راهبری داده.',
          createdAt: dayIso(-2, 11),
        },
      ],
    },
    {
      id: 'dec-resp-01',
      kind: 'responsibility_transfer',
      title: 'پذیرش انتقال مسئولیت سرپرستی دارایی داده',
      contextSummary: expiringResp
        ? 'مسئولیت فعلی رو به انقضا است و نیاز به تعیین جانشین قطعی دارد.'
        : 'درخواست پذیرش سرپرستی دارایی فاقد متولی فعال.',
      requestedByUserId: 'usr-08',
      assigneeUserIds: ['usr-20', 'usr-21'],
      entityKind: 'asset',
      entityId: unstewardedAsset.id,
      projectId: null,
      workspaceId: unstewardedAsset.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      evidenceSummary: 'دارایی فاقد متولی فعال در گزارش حاکمیت داده.',
      dueAt: ymd(4),
      isDateOnly: true,
      status: 'pending',
      requiresExplanation: false,
      createdAt: dayIso(-1, 10),
      updatedAt: dayIso(-1, 10),
      history: [
        {
          id: 'dh-03',
          actorId: 'usr-08',
          action: 'requested',
          note: 'پیشنهاد انتقال سرپرستی برای جلوگیری از وقفه در پایش فراداده.',
          createdAt: dayIso(-1, 10),
        },
      ],
    },
    {
      id: 'dec-quality-01',
      kind: 'quality_review',
      title: openIssue ? `تصمیم پذیرش کیفیت: ${openIssue.title}` : 'بررسی نتیجه اعتبارسنجی دارایی مرجع',
      contextSummary: 'وجود مقادیر گمشده بالاتر از آستانه مجاز در آخرین ارزیابی داخلی گزارش شده است.',
      requestedByUserId: 'usr-23',
      assigneeUserIds: ['usr-22', 'usr-20'],
      entityKind: 'asset',
      entityId: sharedAsset.id,
      projectId: proj1.id,
      workspaceId: proj1.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      evidenceSummary: 'گزارش ارزیابی کیفیت در پرونده دارایی پیوست شده است.',
      dueAt: ymd(0),
      isDateOnly: true,
      status: 'pending',
      requiresExplanation: true,
      createdAt: dayIso(-1, 16),
      updatedAt: dayIso(-1, 16),
      history: [
        {
          id: 'dh-04',
          actorId: 'usr-23',
          action: 'requested',
          note: 'لطفاً تأیید یا درخواست اصلاح همراه با توضیح ثبت شود.',
          createdAt: dayIso(-1, 16),
        },
      ],
    },
    {
      id: 'dec-del-a-01',
      kind: 'delivery_decision',
      title: `تصمیم پذیرش تحویل: ${delRev2.title}`,
      contextSummary: 'نسخه اصلاح‌شده تحویل در اختیار کارفرما قرار گرفته و منتظر ثبت نظر پذیرش یا اعلام مورد اصلاحی است.',
      requestedByUserId: 'usr-04',
      assigneeUserIds: cntCustA ? [cntCustA.id] : [],
      entityKind: 'delivery',
      entityId: delRev2.id,
      projectId: delRev2.projectId,
      workspaceId: null,
      customerOrgId: 'cust-a',
      audience: 'external',
      evidenceSummary: 'نسخه اصلاح‌شده شامل رفع موارد اعلام‌شده در بازبینی قبلی.',
      dueAt: ymd(3),
      isDateOnly: true,
      status: 'pending',
      requiresExplanation: true,
      createdAt: dayIso(-2, 13),
      updatedAt: dayIso(-2, 13),
      history: [
        {
          id: 'dh-05',
          actorId: 'usr-04',
          action: 'requested',
          note: 'نسخه اصلاح‌شده برای بررسی و پذیرش ارسال شد.',
          createdAt: dayIso(-2, 13),
        },
      ],
    },
    {
      id: 'dec-del-b-01',
      kind: 'clarification',
      title: `توضیح تکمیلی درخواست: ${reqCustB.title}`,
      contextSummary: 'لطفاً اولویت پوشش استانی برای فاز نخست تحویل تأیید شود.',
      requestedByUserId: 'usr-05',
      assigneeUserIds: cntCustB ? [cntCustB.id] : [],
      entityKind: 'request',
      entityId: reqCustB.id,
      projectId: reqCustB.linkedProjectId,
      workspaceId: null,
      customerOrgId: 'cust-b',
      audience: 'external',
      evidenceSummary: null,
      dueAt: ymd(5),
      isDateOnly: true,
      status: 'pending',
      requiresExplanation: false,
      createdAt: dayIso(-3, 12),
      updatedAt: dayIso(-3, 12),
      history: [
        {
          id: 'dh-06',
          actorId: 'usr-05',
          action: 'requested',
          note: 'پرسش شفاف‌سازی برای تیم کارفرما ارسال شد.',
          createdAt: dayIso(-3, 12),
        },
      ],
    },
  ]

  // Unified Inbox items (personal read/archive/snooze state is strictly independent of business completion!)
  const inboxItems: InboxItem[] = [
    {
      id: 'inb-01',
      kind: 'task_assigned',
      title: `فعالیت جدید واگذارشده: ${readyTaskForStart.title}`,
      summary: `در پروژه «${proj1.name}» با موعد امروز برای شروع اجرا آماده است.`,
      entityKind: 'task',
      entityId: readyTaskForStart.id,
      senderId: 'usr-05',
      recipientUserIds: ['usr-12'],
      projectId: proj1.id,
      workspaceId: proj1.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      actionRequired: true,
      status: 'open',
      createdAt: dayIso(0, 8),
      dueAt: ymd(0),
      decisionId: null,
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    },
    {
      id: 'inb-02',
      kind: 'operational_exception',
      title: `مسدودیت فعال: ${blockedTask.title}`,
      summary: 'تغییر ساختار سرویس ورودی نرخ هفتگی باعث توقف اجرای فعالیت شده است.',
      entityKind: 'task',
      entityId: blockedTask.id,
      senderId: 'usr-12',
      recipientUserIds: ['usr-05', 'usr-01', 'usr-03'],
      projectId: blockedTask.projectId,
      workspaceId: projectMap.get(blockedTask.projectId)?.workspaceId ?? 'ws-core',
      customerOrgId: null,
      audience: 'internal',
      actionRequired: true,
      status: 'open',
      createdAt: dayIso(-1, 15),
      dueAt: ymd(-2),
      decisionId: null,
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    },
    {
      id: 'inb-03',
      kind: 'review_request',
      title: `درخواست بازبینی: ${inReviewTask.title}`,
      summary: 'نسخه آماده بررسی در انتظار تصمیم بازبین کیفیت است.',
      entityKind: 'decision',
      entityId: 'dec-review-01',
      senderId: inReviewTask.assigneeIds[0] ?? 'usr-13',
      recipientUserIds: ['usr-22', 'usr-05'],
      projectId: projReview.id,
      workspaceId: projReview.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      actionRequired: true,
      status: 'open',
      createdAt: dayIso(-1, 14),
      dueAt: ymd(1),
      decisionId: 'dec-review-01',
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    },
    {
      id: 'inb-04',
      kind: 'approval_request',
      title: 'تأیید اولویت اصلاح منبع دارای تغییر ساختار',
      summary: `منبع «${driftSource.name}» نیازمند تصمیم مدیریتی درباره اولویت اصلاح است.`,
      entityKind: 'decision',
      entityId: 'dec-approval-01',
      senderId: 'usr-03',
      recipientUserIds: ['usr-01', 'usr-02'],
      projectId: proj1.id,
      workspaceId: proj1.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      actionRequired: true,
      status: 'open',
      createdAt: dayIso(-2, 11),
      dueAt: ymd(2),
      decisionId: 'dec-approval-01',
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    },
    {
      id: 'inb-05',
      kind: 'responsibility_transfer',
      title: 'انتقال سرپرستی دارایی فاقد متولی فعال',
      summary: `پیشنهاد واگذاری سرپرستی «${unstewardedAsset.name}» به تیم حاکمیت داده.`,
      entityKind: 'decision',
      entityId: 'dec-resp-01',
      senderId: 'usr-08',
      recipientUserIds: ['usr-20', 'usr-21'],
      projectId: null,
      workspaceId: unstewardedAsset.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      actionRequired: true,
      status: 'open',
      createdAt: dayIso(-1, 10),
      dueAt: ymd(4),
      decisionId: 'dec-resp-01',
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    },
    {
      id: 'inb-06',
      kind: 'mention',
      title: `اشاره به شما در گفت‌وگوی «${readyTaskForStart.title}»`,
      summary: 'پویا جعفری از شما خواست پیش از پایان روز نگاشت نهایی را تأیید کنید.',
      entityKind: 'task',
      entityId: readyTaskForStart.id,
      senderId: 'usr-05',
      recipientUserIds: ['usr-12', 'usr-22'],
      projectId: proj1.id,
      workspaceId: proj1.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      actionRequired: false,
      status: 'open',
      createdAt: dayIso(0, 7),
      dueAt: ymd(0),
      decisionId: null,
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    },
    {
      id: 'inb-07',
      kind: 'operational_exception',
      title: failedOp ? `خطای اجرای عملیات: ${failedOp.type}` : 'هشدار اجرای عملیات پردازش',
      summary: 'عملیات نیازمند بررسی فنی لاگ و تصمیم برای تلاش مجدد یا بازیابی است.',
      entityKind: 'operation',
      entityId: failedOp?.id ?? 'op-01',
      senderId: 'usr-25',
      recipientUserIds: ['usr-25', 'usr-26', 'usr-01'],
      projectId: failedOp?.projectId ?? proj1.id,
      workspaceId: proj1.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      actionRequired: true,
      status: 'open',
      createdAt: dayIso(-1, 6),
      dueAt: ymd(0),
      decisionId: null,
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    },
    {
      id: 'inb-08',
      kind: 'correction_request',
      title: 'بازبینی کیفیت و ثبت تصمیم اصلاحی',
      summary: `گزارش کیفیت دارایی «${sharedAsset.name}» نیازمند بررسی و تصمیم سرپرست کیفیت است.`,
      entityKind: 'decision',
      entityId: 'dec-quality-01',
      senderId: 'usr-23',
      recipientUserIds: ['usr-22', 'usr-20'],
      projectId: proj1.id,
      workspaceId: proj1.workspaceId,
      customerOrgId: null,
      audience: 'internal',
      actionRequired: true,
      status: 'open',
      createdAt: dayIso(-1, 16),
      dueAt: ymd(0),
      decisionId: 'dec-quality-01',
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    },
    {
      id: 'inb-09',
      kind: 'delivery_action',
      title: `نسخه اصلاح‌شده آماده پذیرش: ${delRev2.title}`,
      summary: 'تحویل جدید در پورتال کارفرما در دسترس قرار دارد.',
      entityKind: 'delivery',
      entityId: delRev2.id,
      senderId: 'usr-04',
      recipientUserIds: cntCustA ? [cntCustA.id] : [],
      projectId: delRev2.projectId,
      workspaceId: null,
      customerOrgId: 'cust-a',
      audience: 'external',
      actionRequired: true,
      status: 'open',
      createdAt: dayIso(-2, 13),
      dueAt: ymd(3),
      decisionId: 'dec-del-a-01',
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    },
    {
      id: 'inb-10',
      kind: 'question',
      title: `پرسش درباره اولویت پوشش درخواست: ${reqCustB.title}`,
      summary: 'تیم پروژه منتظر تأیید استان‌های اولویت‌دار فاز نخست است.',
      entityKind: 'request',
      entityId: reqCustB.id,
      senderId: 'usr-05',
      recipientUserIds: cntCustB ? [cntCustB.id] : [],
      projectId: reqCustB.linkedProjectId,
      workspaceId: null,
      customerOrgId: 'cust-b',
      audience: 'external',
      actionRequired: true,
      status: 'open',
      createdAt: dayIso(-3, 12),
      dueAt: ymd(5),
      decisionId: 'dec-del-b-01',
      readByUserIds: [],
      archivedByUserIds: [],
      resolvedByUserIds: [],
      snoozedUntilByUserId: {},
    },
  ]

  // Grouped, authorization-safe notifications
  const notifications: NotificationRecord[] = [
    {
      id: 'ntf-01',
      kind: 'task_assigned',
      groupKey: `task:${readyTaskForStart.id}`,
      title: 'فعالیت جدید به شما واگذار شد',
      summary: readyTaskForStart.title,
      entityKind: 'task',
      entityId: readyTaskForStart.id,
      targetRoute: `/my-work?inspect=${readyTaskForStart.id}`,
      recipientUserIds: ['usr-12'],
      customerOrgId: null,
      audience: 'internal',
      severity: 'info',
      createdAt: dayIso(0, 8),
      readByUserIds: [],
    },
    {
      id: 'ntf-02',
      kind: 'mention',
      groupKey: `mention:${readyTaskForStart.id}`,
      title: 'در یک گفت‌وگو به شما اشاره شد',
      summary: `پویا جعفری در «${readyTaskForStart.title}»`,
      entityKind: 'task',
      entityId: readyTaskForStart.id,
      targetRoute: `/my-work?inspect=${readyTaskForStart.id}`,
      recipientUserIds: ['usr-12', 'usr-22'],
      customerOrgId: null,
      audience: 'internal',
      severity: 'info',
      createdAt: dayIso(0, 7),
      readByUserIds: [],
    },
    {
      id: 'ntf-03',
      kind: 'review_requested',
      groupKey: `review:${inReviewTask.id}`,
      title: 'درخواست بازبینی جدید ثبت شد',
      summary: inReviewTask.title,
      entityKind: 'decision',
      entityId: 'dec-review-01',
      targetRoute: '/inbox?tab=decisions&item=dec-review-01',
      recipientUserIds: ['usr-22', 'usr-05'],
      customerOrgId: null,
      audience: 'internal',
      severity: 'warning',
      createdAt: dayIso(-1, 14),
      readByUserIds: [],
    },
    {
      id: 'ntf-04',
      kind: 'task_overdue',
      groupKey: `overdue:${blockedTask.id}`,
      title: 'فعالیت عقب‌افتاده و مسدود',
      summary: blockedTask.title,
      entityKind: 'task',
      entityId: blockedTask.id,
      targetRoute: `/my-work?inspect=${blockedTask.id}`,
      recipientUserIds: ['usr-12', 'usr-05', 'usr-01', 'usr-03'],
      customerOrgId: null,
      audience: 'internal',
      severity: 'critical',
      createdAt: dayIso(-1, 15),
      readByUserIds: [],
    },
    {
      id: 'ntf-05',
      kind: 'processing_failed',
      groupKey: `ops:${failedOp?.id ?? 'op-01'}`,
      title: 'خطای اجرای عملیات پردازش',
      summary: failedOp ? `عملیات ${failedOp.type} متوقف شد` : 'یک عملیات با خطا مواجه شد',
      entityKind: 'operation',
      entityId: failedOp?.id ?? 'op-01',
      targetRoute: '/my-work',
      recipientUserIds: ['usr-25', 'usr-26', 'usr-01'],
      customerOrgId: null,
      audience: 'internal',
      severity: 'critical',
      createdAt: dayIso(-1, 6),
      readByUserIds: [],
    },
    {
      id: 'ntf-06',
      kind: 'quality_issue_assigned',
      groupKey: `quality:${sharedAsset.id}`,
      title: 'بررسی کیفیت دارایی داده',
      summary: sharedAsset.name,
      entityKind: 'decision',
      entityId: 'dec-quality-01',
      targetRoute: '/inbox?tab=decisions&item=dec-quality-01',
      recipientUserIds: ['usr-22', 'usr-20'],
      customerOrgId: null,
      audience: 'internal',
      severity: 'warning',
      createdAt: dayIso(-1, 16),
      readByUserIds: [],
    },
    {
      id: 'ntf-07',
      kind: 'responsibility_transferred',
      groupKey: `resp:${unstewardedAsset.id}`,
      title: 'درخواست پذیرش سرپرستی داده',
      summary: unstewardedAsset.name,
      entityKind: 'decision',
      entityId: 'dec-resp-01',
      targetRoute: '/inbox?tab=decisions&item=dec-resp-01',
      recipientUserIds: ['usr-20', 'usr-21'],
      customerOrgId: null,
      audience: 'internal',
      severity: 'info',
      createdAt: dayIso(-1, 10),
      readByUserIds: [],
    },
    {
      id: 'ntf-08',
      kind: 'dataset_updated',
      groupKey: `source:${driftSource.id}`,
      title: 'تغییر ساختار در منبع داده',
      summary: driftSource.name,
      entityKind: 'source',
      entityId: driftSource.id,
      targetRoute: '/sources',
      recipientUserIds: ['usr-01', 'usr-02', 'usr-03', 'usr-08', 'usr-20'],
      customerOrgId: null,
      audience: 'internal',
      severity: 'warning',
      createdAt: dayIso(-2, 10),
      readByUserIds: [],
    },
    {
      id: 'ntf-09',
      kind: 'deadline_approaching',
      groupKey: `deadline:${inProgressTaskForBlock.id}`,
      title: 'نزدیک شدن به موعد تحویل',
      summary: inProgressTaskForBlock.title,
      entityKind: 'task',
      entityId: inProgressTaskForBlock.id,
      targetRoute: `/my-work?inspect=${inProgressTaskForBlock.id}`,
      recipientUserIds: ['usr-12', 'usr-05'],
      customerOrgId: null,
      audience: 'internal',
      severity: 'info',
      createdAt: dayIso(0, 6),
      readByUserIds: [],
    },
    {
      id: 'ntf-10',
      kind: 'delivery_available',
      groupKey: `del:${delRev2.id}`,
      title: 'تحویل جدید در دسترس است',
      summary: delRev2.title,
      entityKind: 'delivery',
      entityId: delRev2.id,
      targetRoute: '/overview',
      recipientUserIds: cntCustA ? [cntCustA.id] : [],
      customerOrgId: 'cust-a',
      audience: 'external',
      severity: 'info',
      createdAt: dayIso(-2, 13),
      readByUserIds: [],
    },
    {
      id: 'ntf-11',
      kind: 'delivery_available',
      groupKey: `del:${delB.id}`,
      title: 'به‌روزرسانی وضعیت تحویل',
      summary: delB.title,
      entityKind: 'delivery',
      entityId: delB.id,
      targetRoute: '/overview',
      recipientUserIds: cntCustB ? [cntCustB.id] : [],
      customerOrgId: 'cust-b',
      audience: 'external',
      severity: 'info',
      createdAt: dayIso(-3, 10),
      readByUserIds: [],
    },
  ]

  // Collaboration threads — strictly distinguishing internal notes from external shared communication!
  const collaborationEntries: CollaborationEntry[] = [
    {
      id: 'col-01',
      entityKind: 'task',
      entityId: readyTaskForStart.id,
      parentId: null,
      kind: 'comment',
      audience: 'internal',
      customerOrgId: null,
      authorId: 'usr-05',
      authorName: userMap.get('usr-05')?.displayName ?? 'پویا جعفری',
      body: 'مازیار خسروی عزیز، لطفاً پس از اتمام نگاشت ستون‌های نهایی برای بازبینی کیفیت به مهدی توکلی ارجاع دهید.',
      mentionedUserIds: ['usr-12', 'usr-22'],
      decisionId: null,
      editedAt: null,
      resolvedAt: null,
      resolvedByUserId: null,
      createdAt: dayIso(0, 7),
    },
    {
      id: 'col-02',
      entityKind: 'task',
      entityId: readyTaskForStart.id,
      parentId: 'col-01',
      kind: 'reply',
      audience: 'internal',
      customerOrgId: null,
      authorId: 'usr-12',
      authorName: userMap.get('usr-12')?.displayName ?? 'مازیار خسروی',
      body: 'بررسی شد، امروز شروع می‌کنم و پیش از ارسال به بازبینی کلیدهای مرجع را راستی‌آزمایی می‌کنم.',
      mentionedUserIds: [],
      decisionId: null,
      editedAt: null,
      resolvedAt: null,
      resolvedByUserId: null,
      createdAt: dayIso(0, 8),
    },
    {
      id: 'col-03',
      entityKind: 'task',
      entityId: blockedTask.id,
      parentId: null,
      kind: 'internal_note',
      audience: 'internal',
      customerOrgId: null,
      authorId: 'usr-12',
      authorName: userMap.get('usr-12')?.displayName ?? 'مازیار خسروی',
      body: 'یادداشت داخلی: تغییر نام دو فیلد کلیدی در سرویس نرخ هفتگی باعث خطای تطبیق شده است. نیاز به هماهنگی داخلی با الهام نوری.',
      mentionedUserIds: ['usr-08'],
      decisionId: null,
      editedAt: null,
      resolvedAt: null,
      resolvedByUserId: null,
      createdAt: dayIso(-1, 15),
    },
    {
      id: 'col-04',
      entityKind: 'task',
      entityId: inReviewTask.id,
      parentId: null,
      kind: 'decision_reference',
      audience: 'internal',
      customerOrgId: null,
      authorId: inReviewTask.assigneeIds[0] ?? 'usr-13',
      authorName: userMap.get(inReviewTask.assigneeIds[0] ?? 'usr-13')?.displayName ?? 'زهرا سلطانی',
      body: 'خروجی نسخه اخیر مطابق معیارهای پذیرش آماده بازبینی است.',
      mentionedUserIds: ['usr-22'],
      decisionId: 'dec-review-01',
      editedAt: null,
      resolvedAt: null,
      resolvedByUserId: null,
      createdAt: dayIso(-1, 14),
    },
    {
      id: 'col-05',
      entityKind: 'request',
      entityId: reqCustA.id,
      parentId: null,
      kind: 'internal_note',
      audience: 'internal',
      customerOrgId: null,
      authorId: 'usr-04',
      authorName: userMap.get('usr-04')?.displayName ?? 'نگار فرهادی',
      body: 'یادداشت داخلی: هزینه تکمیل جزئی برای این درخواست از محل اعتبار نگهداری داخلی پوشش داده می‌شود.',
      mentionedUserIds: [],
      decisionId: null,
      editedAt: null,
      resolvedAt: null,
      resolvedByUserId: null,
      createdAt: dayIso(-4, 11),
    },
    {
      id: 'col-06',
      entityKind: 'request',
      entityId: reqCustA.id,
      parentId: null,
      kind: 'comment',
      audience: 'external',
      customerOrgId: 'cust-a',
      authorId: 'usr-04',
      authorName: userMap.get('usr-04')?.displayName ?? 'نگار فرهادی',
      body: 'نسخه اصلاح‌شده تحویل در سامانه قرار گرفت و آماده ثبت نظر نهایی تیم شما است.',
      mentionedUserIds: [],
      decisionId: 'dec-del-a-01',
      editedAt: null,
      resolvedAt: null,
      resolvedByUserId: null,
      createdAt: dayIso(-2, 13),
    },
    {
      id: 'col-07',
      entityKind: 'request',
      entityId: reqCustB.id,
      parentId: null,
      kind: 'question',
      audience: 'external',
      customerOrgId: 'cust-b',
      authorId: 'usr-05',
      authorName: userMap.get('usr-05')?.displayName ?? 'پویا جعفری',
      body: 'لطفاً تأیید فرمایید اولویت فاز اول پوشش استان‌های صنعتی بزرگ باشد.',
      mentionedUserIds: [],
      decisionId: 'dec-del-b-01',
      editedAt: null,
      resolvedAt: null,
      resolvedByUserId: null,
      createdAt: dayIso(-3, 12),
    },
  ]

  const notificationPreferencesByUser: Record<string, NotificationPreferences> = {}
  for (const u of internalUsers) {
    notificationPreferencesByUser[u.id] = { ...DEFAULT_NOTIFICATION_PREFS }
  }
  for (const c of customerContacts) {
    notificationPreferencesByUser[c.id] = { ...DEFAULT_NOTIFICATION_PREFS }
  }

  const extraActivityEvents: ActivityEvent[] = [
    {
      id: 'act-fp4-01',
      actorId: 'usr-05',
      action: 'task.assigned',
      entityKind: 'task',
      entityId: readyTaskForStart.id,
      audience: 'internal',
      customerOrgId: null,
      summary: `فعالیت «${readyTaskForStart.title}» برای اجرا به مازیار خسروی واگذار شد.`,
      createdAt: dayIso(0, 8),
    },
    {
      id: 'act-fp4-02',
      actorId: 'usr-12',
      action: 'task.blocked',
      entityKind: 'task',
      entityId: blockedTask.id,
      audience: 'internal',
      customerOrgId: null,
      summary: `مسدودیت فنی روی «${blockedTask.title}» ثبت شد.`,
      createdAt: dayIso(-1, 15),
    },
    {
      id: 'act-fp4-03',
      actorId: 'usr-23',
      action: 'decision.requested',
      entityKind: 'decision',
      entityId: 'dec-quality-01',
      audience: 'internal',
      customerOrgId: null,
      summary: `درخواست تصمیم کیفیت برای دارایی «${sharedAsset.name}» ایجاد شد.`,
      createdAt: dayIso(-1, 16),
    },
  ]

  return {
    taskWorkflowMeta,
    inboxItems,
    decisionRequests,
    notifications,
    notificationPreferencesByUser,
    collaborationEntries,
    extraActivityEvents,
  }
}
