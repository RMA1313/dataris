import type {
  AcceptanceRecord,
  AcquisitionRun,
  ActivityEvent,
  AssetLifecycleStage,
  AssetVersion,
  ConversationMessage,
  CustomerContact,
  CustomerOrganization,
  CustomerRequest,
  DataAsset,
  DataFile,
  DataGap,
  DataProduct,
  DataSource,
  Delivery,
  ExperienceProfileId,
  FreshnessStatus,
  InformationElement,
  InternalNote,
  LineageEdge,
  Milestone,
  ModalityMetadata,
  OperationRecord,
  PersonaId,
  PipelineSummary,
  PreviewUser,
  PrimaryModality,
  ProductStatus,
  ProductVersion,
  Project,
  Publication,
  Publisher,
  QualityEvaluation,
  QualityIssue,
  QualityRule,
  QualityRuleSet,
  QualityStatus,
  RequestOperationalStatus,
  Requirement,
  ScheduleRecord,
  SimulationWorld,
  SourceStatus,
  SourceType,
  StorageLocation,
  SupplyResolution,
  Task,
  TaskStatus,
  Team,
  Workspace,
} from '../domain/types'
import { buildOrganizationSeedExtensions } from './organizationSeed'
import { buildPersonalSeedExtensions } from './personalSeed'
import { buildProjectSeedExtensions } from './projectSeed'
import { buildPlanningSeedExtensions } from './planningSeed'
import { buildSourceAtlasSeedExtensions } from './sourceAtlasSeed'
import { buildSourceIntelSeedExtensions } from './sourceIntelSeed'

export const SIMULATION_NOW = '2026-12-20T09:00:00Z'

const ORG_ID = 'org-dataris-01'

function makeChecksum(seed: string): string {
  let h1 = 0x811c9dc5
  let h2 = 0x01000193
  for (let i = 0; i < seed.length; i++) {
    const ch = seed.charCodeAt(i)
    h1 = Math.imul(h1 ^ ch, 0x01000193) >>> 0
    h2 = Math.imul(h2 ^ (ch + i), 0x85ebca6b) >>> 0
  }
  return `${h1.toString(16).padStart(8, '0')}${h2.toString(16).padStart(8, '0')}`.repeat(4)
}

function isoDate(daysOffsetFromNow: number, hour = 9): string {
  const base = new Date(SIMULATION_NOW).getTime()
  const dt = new Date(base + daysOffsetFromNow * 24 * 60 * 60 * 1000)
  dt.setUTCHours(hour, 0, 0, 0)
  return dt.toISOString().replace('.000Z', 'Z')
}

export function createSeedWorld(): SimulationWorld {
  const workspaces: Workspace[] = [
    {
      id: 'ws-core',
      organizationId: ORG_ID,
      name: 'فضای کاری داده‌های مرجع',
      description: 'مجموعه دارایی‌های پایه، پروژه‌های ملی و محصولات آماده تحویل سازمان.',
      status: 'active',
      createdAt: '2025-01-10T08:00:00Z',
    },
    {
      id: 'ws-rnd',
      organizationId: ORG_ID,
      name: 'فضای کاری پژوهش و محصولات هوشمند',
      description: 'توسعه پیکره‌های صوتی، متنی، چندرسانه‌ای و مدل‌های ارزیابی داخلی.',
      status: 'active',
      createdAt: '2025-03-14T08:00:00Z',
    },
  ]

  const teams: Team[] = [
    {
      id: 'team-gov',
      organizationId: ORG_ID,
      name: 'تیم حاکمیت و راهبری داده',
      description: 'نظارت بر فراداده، واژه‌نامه کسب‌وکار و سیاست‌های استفاده مجدد.',
      leadUserId: 'usr-01',
    },
    {
      id: 'team-acq',
      organizationId: ORG_ID,
      name: 'تیم پژوهش منابع و گردآوری',
      description: 'شناسایی منابع معتبر، پایش تغییرات و گردآوری ساختاریافته داده‌ها.',
      leadUserId: 'usr-08',
    },
    {
      id: 'team-eng',
      organizationId: ORG_ID,
      name: 'تیم مهندسی داده',
      description: 'طراحی خطوط پردازش، پاک‌سازی، یکپارچه‌سازی و نسخه‌بندی دارایی‌ها.',
      leadUserId: 'usr-12',
    },
    {
      id: 'team-qa',
      organizationId: ORG_ID,
      name: 'تیم کیفیت و کنترل داده',
      description: 'تدوین قواعد ارزیابی، ثبت نواقص و بازرسی آماده تحویل بودن داده‌ها.',
      leadUserId: 'usr-22',
    },
    {
      id: 'team-prod',
      organizationId: ORG_ID,
      name: 'تیم محصول و ارتباط با کارفرما',
      description: 'دریافت درخواست‌ها، تحلیل پوشش، بسته‌بندی محصولات و هماهنگی پذیرش.',
      leadUserId: 'usr-04',
    },
    {
      id: 'team-infra',
      organizationId: ORG_ID,
      name: 'تیم زیرساخت و عملیات',
      description: 'نگهداری ذخیره‌سازی، پایش عملیات، امنیت دسترسی و پایداری سامانه.',
      leadUserId: 'usr-25',
    },
  ]

  const fullPerms = [
    'project:create',
    'project:update',
    'project:archive',
    'project:associate',
    'project:members',
    'workspace:members',
    'storage:manage',
  ]
  const managerPerms = [
    'project:create',
    'project:update',
    'project:associate',
    'project:members',
  ]
  const specialistPerms = ['project:update', 'project:associate']

  const userSpecs: Array<{
    id: string
    name: string
    slug: string
    title: string
    teamIds: string[]
    personas: PersonaId[]
    profile: ExperienceProfileId
    roles: string[]
    ws: string[]
    perms: string[]
    readOnly?: boolean
    active?: boolean
  }> = [
    { id: 'usr-01', name: 'آرش کاظمی', slug: 'a.kazemi', title: 'مدیرعامل', teamIds: ['team-gov'], personas: ['R01'], profile: 'E01', roles: ['executive', 'org_admin'], ws: ['ws-core', 'ws-rnd'], perms: fullPerms },
    { id: 'usr-02', name: 'سارا محمدی', slug: 's.mohammadi', title: 'مدیر عملیات', teamIds: ['team-gov', 'team-prod'], personas: ['R02', 'R05'], profile: 'E01', roles: ['operations_manager', 'org_admin'], ws: ['ws-core', 'ws-rnd'], perms: fullPerms },
    { id: 'usr-03', name: 'بهرام رحیمی', slug: 'b.rahimi', title: 'مدیر توسعه داده', teamIds: ['team-eng', 'team-acq'], personas: ['R03'], profile: 'E02', roles: ['data_dev_manager'], ws: ['ws-core', 'ws-rnd'], perms: managerPerms },
    { id: 'usr-04', name: 'نگار فرهادی', slug: 'n.farhadi', title: 'مدیر ارتباط با کارفرما', teamIds: ['team-prod'], personas: ['R04'], profile: 'E01', roles: ['crm_manager'], ws: ['ws-core'], perms: managerPerms },
    { id: 'usr-05', name: 'پویا جعفری', slug: 'p.jafari', title: 'مدیر پروژه ارشد', teamIds: ['team-prod'], personas: ['R05'], profile: 'E03', roles: ['project_manager'], ws: ['ws-core', 'ws-rnd'], perms: managerPerms },
    { id: 'usr-06', name: 'مهسا تهرانی', slug: 'm.tehrani', title: 'مدیر پروژه و تحلیل‌گر نیازمندی', teamIds: ['team-prod'], personas: ['R05', 'R06'], profile: 'E03', roles: ['project_manager', 'analyst'], ws: ['ws-core', 'ws-rnd'], perms: managerPerms },
    { id: 'usr-07', name: 'کیوان صابری', slug: 'k.saberi', title: 'تحلیل‌گر نیازمندی داده', teamIds: ['team-prod'], personas: ['R06'], profile: 'E03', roles: ['requirements_analyst'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-08', name: 'الهام نوری', slug: 'e.noori', title: 'سرپرست پژوهش منابع', teamIds: ['team-acq'], personas: ['R07'], profile: 'E02', roles: ['source_researcher'], ws: ['ws-core', 'ws-rnd'], perms: managerPerms },
    { id: 'usr-09', name: 'رضا احمدیان', slug: 'r.ahmadian', title: 'پژوهشگر منابع اقتصادی', teamIds: ['team-acq'], personas: ['R07'], profile: 'E02', roles: ['source_researcher'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-10', name: 'فاطمه کریمی', slug: 'f.karimi', title: 'کارشناس ارشد گردآوری داده', teamIds: ['team-acq'], personas: ['R08'], profile: 'E04', roles: ['acquisition_specialist'], ws: ['ws-core', 'ws-rnd'], perms: specialistPerms },
    { id: 'usr-11', name: 'حسین رضایی', slug: 'h.rezaei', title: 'کارشناس گردآوری چندرسانه‌ای', teamIds: ['team-acq'], personas: ['R08'], profile: 'E04', roles: ['acquisition_specialist'], ws: ['ws-rnd'], perms: specialistPerms },
    { id: 'usr-12', name: 'مازیار خسروی', slug: 'm.khosravi', title: 'سرپرست مهندسی داده', teamIds: ['team-eng'], personas: ['R09'], profile: 'E04', roles: ['data_engineer'], ws: ['ws-core', 'ws-rnd'], perms: managerPerms },
    { id: 'usr-13', name: 'زهرا سلطانی', slug: 'z.soltani', title: 'مهندس داده', teamIds: ['team-eng'], personas: ['R09'], profile: 'E04', roles: ['data_engineer'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-14', name: 'سعید پارسا', slug: 's.parsa', title: 'مهندس داده جغرافیایی', teamIds: ['team-eng'], personas: ['R09'], profile: 'E04', roles: ['data_engineer'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-15', name: 'شیما اکبری', slug: 'sh.akbari', title: 'مهندس داده صوت و متن', teamIds: ['team-eng'], personas: ['R09'], profile: 'E04', roles: ['data_engineer'], ws: ['ws-rnd'], perms: specialistPerms },
    { id: 'usr-16', name: 'نوید باقری', slug: 'n.bagheri', title: 'مهندس خطوط پردازش', teamIds: ['team-eng'], personas: ['R09'], profile: 'E04', roles: ['data_engineer'], ws: ['ws-core', 'ws-rnd'], perms: specialistPerms },
    { id: 'usr-17', name: 'مینا شریفی', slug: 'm.sharifi', title: 'تحلیل‌گر ارشد داده', teamIds: ['team-eng'], personas: ['R10'], profile: 'E04', roles: ['data_analyst'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-18', name: 'امیرحسین مرادی', slug: 'a.moradi', title: 'تحلیل‌گر داده بازار', teamIds: ['team-prod'], personas: ['R10'], profile: 'E04', roles: ['data_analyst'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-19', name: 'لیلا حسینی', slug: 'l.hosseini', title: 'متخصص داده (محدود به پروژه نیروگاه‌ها)', teamIds: ['team-eng'], personas: ['R10'], profile: 'E04', roles: ['project_specialist'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-20', name: 'فرهاد نادری', slug: 'f.naderi', title: 'متولی ارشد داده', teamIds: ['team-gov'], personas: ['R11'], profile: 'E05', roles: ['data_steward'], ws: ['ws-core', 'ws-rnd'], perms: managerPerms },
    { id: 'usr-21', name: 'پریسا علوی', slug: 'p.alavi', title: 'متولی داده و واژه‌نامه', teamIds: ['team-gov'], personas: ['R11'], profile: 'E05', roles: ['data_steward'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-22', name: 'مهدی توکلی', slug: 'm.tavakoli', title: 'سرپرست کیفیت داده', teamIds: ['team-qa'], personas: ['R12'], profile: 'E05', roles: ['quality_lead'], ws: ['ws-core', 'ws-rnd'], perms: managerPerms },
    { id: 'usr-23', name: 'گلناز قاسمی', slug: 'g.ghasemi', title: 'کارشناس کیفیت داده', teamIds: ['team-qa'], personas: ['R12'], profile: 'E05', roles: ['quality_specialist'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-24', name: 'علیرضا داودی', slug: 'a.davoodi', title: 'کارشناس کنترل پذیرش', teamIds: ['team-qa'], personas: ['R12'], profile: 'E05', roles: ['quality_specialist'], ws: ['ws-rnd'], perms: specialistPerms },
    { id: 'usr-25', name: 'کامران افشار', slug: 'k.afshar', title: 'مدیر زیرساخت', teamIds: ['team-infra'], personas: ['R13'], profile: 'E06', roles: ['infra_manager'], ws: ['ws-core', 'ws-rnd'], perms: fullPerms },
    { id: 'usr-26', name: 'شهاب مرادمند', slug: 'sh.moradmand', title: 'مدیر سامانه', teamIds: ['team-infra'], personas: ['R14'], profile: 'E06', roles: ['platform_admin'], ws: ['ws-core', 'ws-rnd'], perms: fullPerms },
    { id: 'usr-27', name: 'هانیه یوسفی', slug: 'h.yousefi', title: 'بازبین فقط‌خواندنی', teamIds: ['team-gov'], personas: ['R10'], profile: 'E04', roles: ['viewer'], ws: ['ws-core', 'ws-rnd'], perms: [], readOnly: true },
    { id: 'usr-28', name: 'دانیال محمودی', slug: 'd.mahmoudi', title: 'کارشناس گردآوری وب', teamIds: ['team-acq'], personas: ['R08'], profile: 'E04', roles: ['acquisition_specialist'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-29', name: 'سمیه رستمی', slug: 's.rostami', title: 'تحلیل‌گر داده مکانی', teamIds: ['team-eng'], personas: ['R10', 'R07'], profile: 'E04', roles: ['data_analyst', 'source_researcher'], ws: ['ws-core'], perms: specialistPerms },
    { id: 'usr-30', name: 'بابک صادقی', slug: 'b.sadeghi', title: 'مهندس داده پیشین (غیرفعال)', teamIds: ['team-eng'], personas: ['R09'], profile: 'E04', roles: ['former_member'], ws: [], perms: [], readOnly: true, active: false },
  ]

  const internalUsers: PreviewUser[] = userSpecs.map((u) => ({
    id: u.id,
    displayName: u.name,
    email: `${u.slug}@dataris.example.invalid`,
    title: u.title,
    audience: 'internal',
    organizationId: ORG_ID,
    customerOrgId: null,
    teamIds: u.teamIds,
    personas: u.personas,
    experienceProfile: u.profile,
    roles: u.roles,
    workspaceIds: u.ws,
    projectIds: [],
    permissions: u.perms,
    readOnly: Boolean(u.readOnly),
    active: u.active !== false,
  }))

  const customerOrganizations: CustomerOrganization[] = [
    { id: 'cust-a', name: 'شرکت پایش انرژی سپهر', sector: 'انرژی و زیرساخت', contactIds: ['cnt-01', 'cnt-02'], createdAt: '2025-04-02T08:00:00Z' },
    { id: 'cust-b', name: 'پژوهشکده توسعه صنعتی آریا', sector: 'صنعت و معدن', contactIds: ['cnt-03', 'cnt-04'], createdAt: '2025-05-12T08:00:00Z' },
    { id: 'cust-c', name: 'گروه تحلیل بازار افق', sector: 'اقتصاد و بازار', contactIds: ['cnt-05', 'cnt-06'], createdAt: '2025-06-20T08:00:00Z' },
    { id: 'cust-d', name: 'مؤسسه حمل‌ونقل هوشمند راه', sector: 'حمل‌ونقل', contactIds: ['cnt-07', 'cnt-08'], createdAt: '2025-08-05T08:00:00Z' },
    { id: 'cust-e', name: 'مرکز مطالعات زیست‌محیطی البرز', sector: 'محیط زیست و اقلیم', contactIds: ['cnt-09', 'cnt-10'], createdAt: '2025-09-18T08:00:00Z' },
  ]

  const customerContacts: CustomerContact[] = [
    { id: 'cnt-01', customerOrgId: 'cust-a', displayName: 'شهرام کمالی', email: 'sh.kamali@sepehr-energy.example.invalid', title: 'مدیر سازمان کارفرما', persona: 'R15', canManageOrg: true, canApproveDelivery: true },
    { id: 'cnt-02', customerOrgId: 'cust-a', displayName: 'ندا رضوانی', email: 'n.rezvani@sepehr-energy.example.invalid', title: 'نماینده کارفرما', persona: 'R16', canManageOrg: false, canApproveDelivery: true },
    { id: 'cnt-03', customerOrgId: 'cust-b', displayName: 'فریدون بهرامی', email: 'f.bahrami@arya-ind.example.invalid', title: 'مدیر پژوهش و سفارش داده', persona: 'R15', canManageOrg: true, canApproveDelivery: true },
    { id: 'cnt-04', customerOrgId: 'cust-b', displayName: 'شیرین مومنی', email: 'sh.momeni@arya-ind.example.invalid', title: 'مصرف‌کننده داده', persona: 'R17', canManageOrg: false, canApproveDelivery: false },
    { id: 'cnt-05', customerOrgId: 'cust-c', displayName: 'حمیدرضا امینی', email: 'h.amini@ofogh-mkt.example.invalid', title: 'نماینده کارفرما', persona: 'R16', canManageOrg: false, canApproveDelivery: true },
    { id: 'cnt-06', customerOrgId: 'cust-c', displayName: 'آزاده نوروزی', email: 'a.norouzi@ofogh-mkt.example.invalid', title: 'مصرف‌کننده داده', persona: 'R17', canManageOrg: false, canApproveDelivery: false },
    { id: 'cnt-07', customerOrgId: 'cust-d', displayName: 'مسعود شفیعی', email: 'm.shafiei@rah-smart.example.invalid', title: 'مدیر سازمان کارفرما', persona: 'R15', canManageOrg: true, canApproveDelivery: true },
    { id: 'cnt-08', customerOrgId: 'cust-d', displayName: 'طناز خلیلی', email: 't.khalili@rah-smart.example.invalid', title: 'مصرف‌کننده داده', persona: 'R17', canManageOrg: false, canApproveDelivery: false },
    { id: 'cnt-09', customerOrgId: 'cust-e', displayName: 'کوروش زندی', email: 'k.zandi@alborz-env.example.invalid', title: 'نماینده کارفرما', persona: 'R16', canManageOrg: false, canApproveDelivery: true },
    { id: 'cnt-10', customerOrgId: 'cust-e', displayName: 'مرجان فلاح', email: 'm.fallah@alborz-env.example.invalid', title: 'مصرف‌کننده داده', persona: 'R17', canManageOrg: false, canApproveDelivery: false },
  ]

  const storageLocations: StorageLocation[] = [
    { id: 'stg-preserved', type: 'local_filesystem', role: 'preserved_data', enabled: true, active: true, readOnly: false },
    { id: 'stg-processed', type: 's3_compatible', role: 'processed_data', enabled: true, active: true, readOnly: false },
    { id: 'stg-archive', type: 'object_archive', role: 'publication', enabled: true, active: true, readOnly: true },
  ]

  const publishers: Publisher[] = [
    { id: 'pub-01', name: 'مرکز آمار و اطلاعات صنعتی', sector: 'صنعت و معدن', website: 'https://industry-stats.example.invalid' },
    { id: 'pub-02', name: 'پورتال ملی انرژی و نیروگاه‌ها', sector: 'انرژی', website: 'https://energy-portal.example.invalid' },
    { id: 'pub-03', name: 'سازمان هواشناسی و پایش اقلیم', sector: 'محیط زیست', website: 'https://climate.example.invalid' },
    { id: 'pub-04', name: 'سامانه ثبت شرکت‌ها و بنگاه‌ها', sector: 'اقتصاد', website: 'https://registry.example.invalid' },
    { id: 'pub-05', name: 'دفتر آمار حمل‌ونقل و راهداری', sector: 'حمل‌ونقل', website: 'https://transit.example.invalid' },
    { id: 'pub-06', name: 'آرشیو رسانه‌ها و مستندات فارسی', sector: 'پژوهش و زبان', website: 'https://corpus.example.invalid' },
    { id: 'pub-07', name: 'رصدخانه قیمت کالاهای پایه', sector: 'بازار', website: 'https://commodities.example.invalid' },
    { id: 'pub-08', name: 'مخزن نقشه‌ها و لایه‌های جغرافیایی', sector: 'مکانی', website: 'https://geo.example.invalid' },
  ]

  const projects: Project[] = [
    {
      id: 'proj-01', workspaceId: 'ws-core', name: 'پایش مراکز صنعتی کشور',
      description: 'تلفیق اطلاعات کارخانه‌ها، شهرک‌های صنعتی و بهره‌برداران برای کارفرمای ب.',
      type: 'customer', phase: 'processing', executionStatus: 'active', scheduleStatus: 'on_track', acceptanceStatus: 'awaiting',
      customerOrgId: 'cust-b', leadTeamId: 'team-eng', teamIds: ['team-eng', 'team-acq', 'team-prod'],
      managerUserId: 'usr-05', memberUserIds: ['usr-05', 'usr-07', 'usr-10', 'usr-12', 'usr-13', 'usr-22'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: ['عدم تطابق شناسه ملی در برخی گزارش‌های استانی'], blockerNotes: [],
      internalCostEstimate: 420, createdAt: isoDate(-110), targetEndAt: isoDate(35),
    },
    {
      id: 'proj-02', workspaceId: 'ws-core', name: 'بانک جامع نیروگاه‌ها و ظرفیت انرژی',
      description: 'پروژه داخلی تکمیل‌شده برای تولید دارایی مرجع نیروگاه‌ها و خطوط انتقال.',
      type: 'internal_asset', phase: 'closed', executionStatus: 'completed', scheduleStatus: 'completed', acceptanceStatus: 'not_applicable',
      customerOrgId: null, leadTeamId: 'team-eng', teamIds: ['team-eng', 'team-acq', 'team-qa'],
      managerUserId: 'usr-05', memberUserIds: ['usr-05', 'usr-10', 'usr-12', 'usr-19', 'usr-22'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: [], blockerNotes: [],
      internalCostEstimate: 310, createdAt: isoDate(-220), targetEndAt: isoDate(-40),
    },
    {
      id: 'proj-03', workspaceId: 'ws-core', name: 'بسته اطلاعات انرژی کارفرمای سپهر',
      description: 'تأمین داده‌های ترکیبی نیروگاه‌ها و بار شبکه برای پایش انرژی سپهر.',
      type: 'customer', phase: 'delivery', executionStatus: 'active', scheduleStatus: 'on_track', acceptanceStatus: 'partial',
      customerOrgId: 'cust-a', leadTeamId: 'team-prod', teamIds: ['team-prod', 'team-eng', 'team-qa'],
      managerUserId: 'usr-06', memberUserIds: ['usr-04', 'usr-06', 'usr-12', 'usr-13', 'usr-23'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: [], blockerNotes: [],
      internalCostEstimate: 280, createdAt: isoDate(-90), targetEndAt: isoDate(20),
    },
    {
      id: 'proj-04', workspaceId: 'ws-core', name: 'تلفیق فهرست شرکت‌ها و روابط مالکیت',
      description: 'توسعه دارایی داخلی پایه شرکت‌های فعال و گراف مالکیت بنگاه‌ها.',
      type: 'internal_asset', phase: 'maintenance', executionStatus: 'active', scheduleStatus: 'on_track', acceptanceStatus: 'not_applicable',
      customerOrgId: null, leadTeamId: 'team-eng', teamIds: ['team-eng', 'team-gov'],
      managerUserId: 'usr-03', memberUserIds: ['usr-03', 'usr-12', 'usr-16', 'usr-20'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: [], blockerNotes: [],
      internalCostEstimate: 540, createdAt: isoDate(-180), targetEndAt: isoDate(90),
    },
    {
      id: 'proj-05', workspaceId: 'ws-core', name: 'پایش سری زمانی قیمت کالاهای پایه',
      description: 'نگهداری و به‌روزرسانی دوره‌ای شاخص قیمت فولاد، مس و فرآورده‌های پتروشیمی.',
      type: 'maintenance', phase: 'maintenance', executionStatus: 'active', scheduleStatus: 'at_risk', acceptanceStatus: 'awaiting',
      customerOrgId: 'cust-c', leadTeamId: 'team-acq', teamIds: ['team-acq', 'team-eng'],
      managerUserId: 'usr-05', memberUserIds: ['usr-05', 'usr-08', 'usr-09', 'usr-18'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: ['تأخیر در انتشار فایل ماهانه رصدخانه کالا'], blockerNotes: ['تغییر ساختار جدول منبع قیمت هفتگی'],
      internalCostEstimate: 195, createdAt: isoDate(-150), targetEndAt: isoDate(15),
    },
    {
      id: 'proj-06', workspaceId: 'ws-core', name: 'اطلس جغرافیایی شبکه‌های حمل‌ونقل',
      description: 'گردآوری لایه‌های مکانی جاده‌ها، راه‌آهن و پایانه‌های بار برای کارفرمای راه.',
      type: 'customer', phase: 'quality_control', executionStatus: 'active', scheduleStatus: 'on_track', acceptanceStatus: 'awaiting',
      customerOrgId: 'cust-d', leadTeamId: 'team-eng', teamIds: ['team-eng', 'team-qa'],
      managerUserId: 'usr-06', memberUserIds: ['usr-06', 'usr-14', 'usr-22', 'usr-29'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: [], blockerNotes: [],
      internalCostEstimate: 390, createdAt: isoDate(-125), targetEndAt: isoDate(25),
    },
    {
      id: 'proj-07', workspaceId: 'ws-rnd', name: 'پیکره صوتی فارسی',
      description: 'توسعه داخلی پیکره صوتی و برچسب‌گذاری گفتار فارسی بدون کارفرمای بیرونی.',
      type: 'rnd', phase: 'quality_control', executionStatus: 'active', scheduleStatus: 'on_track', acceptanceStatus: 'not_applicable',
      customerOrgId: null, leadTeamId: 'team-acq', teamIds: ['team-acq', 'team-eng', 'team-qa'],
      managerUserId: 'usr-03', memberUserIds: ['usr-03', 'usr-11', 'usr-15', 'usr-24'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: ['نیاز به تنوع بیشتر گویش‌های محلی'], blockerNotes: [],
      internalCostEstimate: 610, createdAt: isoDate(-140), targetEndAt: isoDate(60),
    },
    {
      id: 'proj-08', workspaceId: 'ws-core', name: 'بازسازی کیفیت شاخص‌های اقلیمی البرز',
      description: 'پروژه بهبود کیفیت با درصد پیشرفت اجرایی بالا اما عقب‌افتاده از برنامه زمان‌بندی.',
      type: 'quality_improvement', phase: 'quality_control', executionStatus: 'remediation', scheduleStatus: 'delayed', acceptanceStatus: 'rejected',
      customerOrgId: 'cust-e', leadTeamId: 'team-qa', teamIds: ['team-qa', 'team-eng'],
      managerUserId: 'usr-02', memberUserIds: ['usr-02', 'usr-13', 'usr-22', 'usr-23'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: ['نقص مقادیر ایستگاه‌های ارتفاع بالا'], blockerNotes: ['بازبینی نهایی نسخه اصلاح‌شده به تأخیر افتاده است'],
      internalCostEstimate: 260, createdAt: isoDate(-160), targetEndAt: isoDate(-12),
    },
    {
      id: 'proj-09', workspaceId: 'ws-rnd', name: 'پیکره اسناد حقوقی و مقرراتی',
      description: 'گردآوری و استخراج متن اسناد رسمی و بخشنامه‌های اقتصادی.',
      type: 'acquisition', phase: 'acquisition', executionStatus: 'active', scheduleStatus: 'on_track', acceptanceStatus: 'not_applicable',
      customerOrgId: null, leadTeamId: 'team-acq', teamIds: ['team-acq', 'team-gov'],
      managerUserId: 'usr-08', memberUserIds: ['usr-08', 'usr-10', 'usr-20', 'usr-28'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: [], blockerNotes: [],
      internalCostEstimate: 240, createdAt: isoDate(-85), targetEndAt: isoDate(45),
    },
    {
      id: 'proj-10', workspaceId: 'ws-rnd', name: 'توسعه محصول گراف زنجیره تأمین',
      description: 'ساخت محصول تحلیلی روابط شرکت‌ها، تأمین‌کنندگان و مراکز تولیدی.',
      type: 'product_development', phase: 'analysis', executionStatus: 'active', scheduleStatus: 'on_track', acceptanceStatus: 'awaiting',
      customerOrgId: 'cust-b', leadTeamId: 'team-eng', teamIds: ['team-eng', 'team-prod'],
      managerUserId: 'usr-06', memberUserIds: ['usr-06', 'usr-12', 'usr-16', 'usr-17'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: [], blockerNotes: [],
      internalCostEstimate: 375, createdAt: isoDate(-70), targetEndAt: isoDate(55),
    },
    {
      id: 'proj-11', workspaceId: 'ws-rnd', name: 'پایش تصویری و ویدئویی ترافیک شهری',
      description: 'گردآوری نمونه‌های تصویری و ویدئویی جهت ارزیابی الگوریتم‌های شمارش خودرو.',
      type: 'rnd', phase: 'processing', executionStatus: 'paused', scheduleStatus: 'at_risk', acceptanceStatus: 'awaiting',
      customerOrgId: 'cust-d', leadTeamId: 'team-acq', teamIds: ['team-acq', 'team-eng'],
      managerUserId: 'usr-05', memberUserIds: ['usr-05', 'usr-11', 'usr-15'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: ['محدودیت مجوز دسترسی به دوربین‌های معابر'], blockerNotes: ['منتظر تأیید سیاست حریم خصوصی'],
      internalCostEstimate: 480, createdAt: isoDate(-95), targetEndAt: isoDate(70),
    },
    {
      id: 'proj-12', workspaceId: 'ws-rnd', name: 'پایش زنده رویدادهای شبکه و وب',
      description: 'جمع‌آوری جریان رویدادهای لحظه‌ای و اسناد نیمه‌ساختاریافته پایش بازار.',
      type: 'acquisition', phase: 'discovery', executionStatus: 'planning', scheduleStatus: 'unavailable', acceptanceStatus: 'not_applicable',
      customerOrgId: null, leadTeamId: 'team-infra', teamIds: ['team-infra', 'team-eng'],
      managerUserId: 'usr-25', memberUserIds: ['usr-16', 'usr-25', 'usr-26', 'usr-28'],
      assetIds: [], sourceIds: [], requirementIds: [], milestoneIds: [],
      riskNotes: [], blockerNotes: [],
      internalCostEstimate: 215, createdAt: isoDate(-30), targetEndAt: null,
    },
  ]

  // Assign scoped projectIds to internal users
  for (const user of internalUsers) {
    if (user.id === 'usr-19') {
      // Single-project limited specialist (for limited_access scenario!)
      user.projectIds = ['proj-02']
    } else if (user.id === 'usr-30') {
      user.projectIds = []
    } else {
      user.projectIds = projects
        .filter((p) => p.managerUserId === user.id || p.memberUserIds.includes(user.id))
        .map((p) => p.id)
    }
  }

  // 45 Data Sources across all 10 SourceTypes
  const sourceTypes: SourceType[] = [
    'website', 'data_portal', 'periodic_file', 'report', 'api_service',
    'database', 'document_repository', 'multimedia', 'external_vendor', 'internal_collection',
  ]
  const sourceStatuses: SourceStatus[] = [
    'active', 'active', 'active', 'needs_review', 'identified', 'discontinued', 'fetch_error',
  ]
  const sources: DataSource[] = []
  for (let i = 1; i <= 45; i++) {
    const isDrift = i === 45
    const id = isDrift ? 'src-drift-01' : `src-${String(i).padStart(2, '0')}`
    const pubId = publishers[(i - 1) % publishers.length].id
    const type = isDrift ? 'api_service' : sourceTypes[(i - 1) % sourceTypes.length]
    const status: SourceStatus = isDrift
      ? 'schema_changed'
      : i >= 41
        ? 'identified'
        : sourceStatuses[(i - 1) % sourceStatuses.length]
    sources.push({
      id,
      publisherId: pubId,
      name: isDrift
        ? 'سرویس نرخ هفتگی کالاهای پایه (تغییر ساختار)'
        : i === 1
          ? 'پورتال اطلاعات نیروگاه‌های حرارتی و تجدیدپذیر'
          : i === 2
            ? 'پایگاه ثبت بنگاه‌ها و شناسه ملی شرکت‌ها'
            : i === 5
              ? 'فایل دوره‌ای قیمت کالاهای صنعتی'
              : `منبع داده ${publishers[(i - 1) % publishers.length].name} — بخش ${i}`,
      description: isDrift
        ? 'تغییر نام فیلد قیمت واحد و حذف ستون کد ارز در پاسخ سرویس.'
        : `منبع رسمی برای تأمین داده‌های حوزه ${publishers[(i - 1) % publishers.length].sector}.`,
      type,
      status,
      accessMethod:
        type === 'api_service' ? 'api'
          : type === 'database' ? 'database'
            : type === 'website' ? 'crawl'
              : type === 'external_vendor' ? 'vendor'
                : type === 'periodic_file' ? 'url'
                  : 'manual',
      endpointUrl: `https://source-${i}.example.invalid/feed`,
      reliabilityScoreNote: i % 5 === 0 ? 'نیازمند بررسی تطبیق دوره‌ای' : 'پایدار با سابقه انتشار منظم',
      updateCadence: i % 3 === 0 ? 'ماهانه' : i % 2 === 0 ? 'هفتگی' : 'فصلی',
      acquisitionCostNote: i % 4 === 0 ? 'دارای هزینه اشتراک سازمانی' : 'دسترسی عمومی / بدون هزینه مستقیم',
      outputAssetIds: [],
      createdAt: isoDate(-210 + i * 2),
      lastFetchedAt: status === 'identified' ? null : isoDate(-2 - (i % 15)),
      schemaChangedAt: isDrift ? isoDate(-4) : null,
    })
  }

  // Exact 80 Assets: 27 tabular, 15 document, 12 geospatial, 8 audio, 4 image, 2 video, 5 time_series, 4 graph, 1 streaming, 1 semi_structured, 1 web
  const modalityPlan: PrimaryModality[] = [
    ...Array<PrimaryModality>(27).fill('tabular'),
    ...Array<PrimaryModality>(15).fill('document'),
    ...Array<PrimaryModality>(12).fill('geospatial'),
    ...Array<PrimaryModality>(8).fill('audio'),
    ...Array<PrimaryModality>(4).fill('image'),
    ...Array<PrimaryModality>(2).fill('video'),
    ...Array<PrimaryModality>(5).fill('time_series'),
    ...Array<PrimaryModality>(4).fill('graph'),
    'streaming',
    'semi_structured',
    'web',
  ]

  const tabularTitles = [
    'بانک نیروگاه‌ها و ظرفیت تولید برق کشور',
    'پایگاه پایه شرکت‌ها و بنگاه‌های اقتصادی',
    'فهرست شهرک‌های صنعتی و کارخانه‌های فعال',
    'آمار مصرف انرژی بخش صنعت به تفکیک استان',
    'شاخص قیمت کالاهای پایه و فلزات صنعتی',
    'موجودی پایه مشترک انرژی و صنایع مادر',
    'جدول کدهای آیسیک و طبقه‌بندی فعالیت‌ها',
    'دفترچه ظرفیت تولید پالایشگاه‌ها و پتروشیمی',
    'گزارش واردات و صادرات گمرکی فصلی',
    'آمار اشتغال و نیروی کار کارگاه‌های بزرگ',
    'فهرست پروانه‌های بهره‌برداری معدنی',
    'خلاصه شاخص‌های کلان اقتصادی استانی',
    'ماتریس حمل بار جاده‌ای میان استان‌ها',
    'جدول ایستگاه‌های هواشناسی و داده‌های پایه',
    'گزارش مصرف گاز طبیعی در نیروگاه‌ها',
    'آمار تولید سیمان و مصالح ساختمانی',
    'شاخص بهره‌وری واحدهای صنعتی منتخب',
    'دفترچه تعرفه‌های تجاری و گمرکی',
    'فهرست بنادر و ظرفیت تخلیه و بارگیری',
    'بانک مراکز توزیع و انبارهای استراتژیک',
    'گزارش تلفات شبکه انتقال و توزیع برق',
    'آمار فروش فصلی محصولات فولادی',
    'جدول شاخص قیمت تولیدکننده بخش معدن',
    'فهرست تأمین‌کنندگان تجهیزات انرژی',
    'داده تجمیعی تردد در محورهای اصلی کشور',
    'آمار ثبت سفارش و تخصیص ارز صنعتی',
    'جدول تلفیقی شاخص‌های کیفیت هوای کلان‌شهرها',
  ]

  function buildModalityMeta(modality: PrimaryModality, idx: number): ModalityMetadata {
    switch (modality) {
      case 'tabular':
        return {
          kind: 'tabular',
          rowCount: 12000 + idx * 1850,
          columnCount: 8 + (idx % 12),
          columns: ['record_id', 'province_code', 'entity_name', 'period', 'value_num', 'unit', 'updated_at'],
          nullRatio: Number((0.01 + (idx % 7) * 0.015).toFixed(3)),
          candidateKeys: ['record_id', 'period'],
        }
      case 'document':
        return {
          kind: 'document',
          documentCount: 45 + idx * 12,
          pageCount: 380 + idx * 85,
          languages: ['fa', ...(idx % 3 === 0 ? ['en'] : [])],
          textExtractionState: idx % 4 === 0 ? 'partial' : idx % 5 === 0 ? 'pending' : 'extracted',
          formats: ['pdf', 'docx'],
        }
      case 'geospatial':
        return {
          kind: 'geospatial',
          geometryType: (['point', 'line', 'polygon', 'mixed'] as const)[idx % 4],
          crs: 'EPSG:4326',
          bbox: [44.0, 25.0, 63.3, 39.8],
          featureCount: 800 + idx * 240,
          spatialResolution: '10m',
          geographicCoverage: 'سراسر ایران',
        }
      case 'audio':
        return {
          kind: 'audio',
          durationSeconds: 36000 + idx * 7200,
          clipCount: 1200 + idx * 350,
          languages: ['fa'],
          sampleRateHz: idx % 2 === 0 ? 16000 : 48000,
          channels: 1,
          codec: 'flac',
          annotationAvailability: idx % 3 === 0 ? 'partial' : 'full',
        }
      case 'image':
        return {
          kind: 'image',
          dimensions: '1920x1080',
          imageCount: 4200 + idx * 600,
          formats: ['png', 'jpg'],
          annotationCoverage: idx % 2 === 0 ? 'full' : 'partial',
        }
      case 'video':
        return {
          kind: 'video',
          durationSeconds: 18000 + idx * 3600,
          clipCount: 140 + idx * 25,
          resolution: '1920x1080',
          frameRate: 30,
          codec: 'h264',
          annotationCoverage: 'partial',
        }
      case 'time_series':
        return {
          kind: 'time_series',
          timeRange: { from: '2021-01-01T00:00:00Z', to: idx === 0 ? '2025-11-01T00:00:00Z' : '2026-12-15T00:00:00Z' },
          samplingInterval: idx % 2 === 0 ? '1d' : '1h',
          measurementUnits: ['MW', 'IRR', 'C'],
          missingIntervals: idx % 3,
        }
      case 'graph':
        return {
          kind: 'graph',
          nodeCount: 14500 + idx * 3200,
          edgeCount: 52000 + idx * 9400,
          nodeTypes: ['company', 'facility', 'person', 'location'],
          relationshipTypes: ['OWNS', 'SUPPLIES', 'OPERATES_IN'],
        }
      case 'streaming':
        return {
          kind: 'streaming',
          eventRatePerMin: 2400,
          schemaFormat: 'avro',
          retentionWindow: '30d',
          partitionKey: 'region_code',
        }
      case 'semi_structured':
        return {
          kind: 'semi_structured',
          documentCount: 18500,
          rootFormat: 'json',
          nestingDepth: 4,
          schemaStability: 'evolving',
        }
      case 'web':
        return {
          kind: 'web',
          pageCount: 6400,
          crawlScope: 'پورتال‌های رسمی صنعت و انرژی (.example.invalid)',
          languages: ['fa', 'en'],
          captureWindow: { from: isoDate(-60), to: isoDate(-3) },
          contentHashSummary: makeChecksum('web-capture-summary').slice(0, 16),
        }
    }
  }

  const assets: DataAsset[] = []
  const assetVersions: AssetVersion[] = []
  const dataFiles: DataFile[] = []

  const modalityCounters: Record<string, number> = {}

  for (let i = 0; i < 80; i++) {
    const modality = modalityPlan[i]
    const mIdx = (modalityCounters[modality] ?? 0)
    modalityCounters[modality] = mIdx + 1

    let id = `asset-${String(i + 1).padStart(2, '0')}`
    // Reserve deterministic scenario IDs
    if (i === 0) id = 'asset-01' // Power Plants (Scenario A)
    else if (i === 1) id = 'asset-02' // Companies DB (Scenario B)
    else if (i === 4) id = 'asset-05' // Stale commodity prices (Scenario D)
    else if (i === 5) id = 'asset-shared-01' // Shared base asset for Customer A & B (Scenario H)

    const name =
      modality === 'tabular'
        ? tabularTitles[mIdx]
        : modality === 'document'
          ? `مجموعه اسناد و گزارش‌های رسمی — بخش ${mIdx + 1}`
          : modality === 'geospatial'
            ? `لایه جغرافیایی زیرساخت و حمل‌ونقل — شماره ${mIdx + 1}`
            : modality === 'audio'
              ? `پیکره صوتی فارسی — دسته ${mIdx + 1}`
              : modality === 'image'
                ? `مجموعه تصاویر پایش صنعتی و ترافیکی — دسته ${mIdx + 1}`
                : modality === 'video'
                  ? `آرشیو ویدئویی تردد معابر — بخش ${mIdx + 1}`
                  : modality === 'time_series'
                    ? `سری زمانی شاخص‌های کلان و مصرف — شماره ${mIdx + 1}`
                    : modality === 'graph'
                      ? `گراف روابط شرکت‌ها و زنجیره تأمین — بخش ${mIdx + 1}`
                      : modality === 'streaming'
                        ? 'جریان زنده رویدادهای شبکه و پایش'
                        : modality === 'semi_structured'
                          ? 'مخزن JSON پیام‌ها و گزارش‌های نیمه‌ساختاریافته'
                          : 'آرشیو صفحات وب گردآوری‌شده پورتال‌های رسمی'

    const isStale = id === 'asset-05' || i === 18 || i === 44
    const isRejectedThenRemediated = i === 10 // Scenario E asset
    const isDriftAsset = i === 11 || i === 12 // Scenario G downstream assets

    const linkedProjectId =
      id === 'asset-01' ? 'proj-02'
        : id === 'asset-02' ? 'proj-04'
          : id === 'asset-shared-01' ? 'proj-03'
            : modality === 'audio' ? 'proj-07'
              : modality === 'geospatial' ? 'proj-06'
                : modality === 'image' || modality === 'video' ? 'proj-11'
                  : modality === 'graph' ? 'proj-10'
                    : modality === 'document' ? 'proj-09'
                      : modality === 'streaming' || modality === 'semi_structured' || modality === 'web' ? 'proj-12'
                        : projects[i % projects.length].id

    const linkedSourceIds = isDriftAsset
      ? ['src-drift-01']
      : [sources[i % 40].id]

    const verId = isRejectedThenRemediated ? 'ver-q-fixed' : `ver-${id}-v1`
    const producedAt = isStale ? isoDate(-210) : isoDate(-25 + (i % 18))

    const version: AssetVersion = {
      id: verId,
      assetId: id,
      versionLabel: isRejectedThenRemediated ? '1.2.0' : '1.0.0',
      producedAt,
      producedByOperationId: null,
      fileIds: [`file-${id}-1`],
      rowOrItemCount: 1000 + i * 250,
      checksumSha256: makeChecksum(verId),
      status: 'active',
    }
    assetVersions.push(version)

    if (isRejectedThenRemediated) {
      assetVersions.push({
        id: 'ver-q-rej',
        assetId: id,
        versionLabel: '1.1.0',
        producedAt: isoDate(-42),
        producedByOperationId: null,
        fileIds: [`file-${id}-rej`],
        rowOrItemCount: 980,
        checksumSha256: makeChecksum('ver-q-rej'),
        status: 'rejected',
      })
    }

    dataFiles.push({
      id: `file-${id}-1`,
      assetId: id,
      versionId: verId,
      filename: `${id}.${modality === 'tabular' ? 'parquet' : modality === 'audio' ? 'flac' : modality === 'document' ? 'pdf' : 'json'}`,
      format: modality === 'tabular' ? 'parquet' : modality === 'audio' ? 'flac' : modality === 'document' ? 'pdf' : 'json',
      mediaType: modality === 'audio' ? 'audio/flac' : modality === 'document' ? 'application/pdf' : 'application/octet-stream',
      byteSize: 204800 + i * 65536,
      storagePath: `/preserved/${linkedProjectId}/${id}/${verId}`,
      storageLocationId: i % 2 === 0 ? 'stg-preserved' : 'stg-processed',
      checksumSha256: makeChecksum(`file-${id}-1`),
      createdAt: producedAt,
    })

    const lifecycleStage: AssetLifecycleStage =
      id === 'asset-01' || id === 'asset-shared-01' || isRejectedThenRemediated
        ? 'approved'
        : isDriftAsset
          ? 'pending_review'
          : i % 7 === 0
            ? 'processing'
            : i % 5 === 0
              ? 'validated'
              : 'approved'

    const freshnessStatus: FreshnessStatus = isStale
      ? 'stale'
      : i % 11 === 0
        ? 'aging'
        : 'fresh'

    const qualityStatus: QualityStatus =
      isDriftAsset ? 'warning'
        : i % 13 === 0 ? 'unassessed'
          : 'passed'

    const asset: DataAsset = {
      id,
      workspaceId: linkedProjectId === 'proj-07' || linkedProjectId === 'proj-09' || linkedProjectId === 'proj-10' || linkedProjectId === 'proj-11' || linkedProjectId === 'proj-12' ? 'ws-rnd' : 'ws-core',
      name,
      description: `دارایی داده ${modality} برای استفاده در پروژه‌های تحلیلی و محصولات سازمانی.`,
      modality,
      modalityMetadata: buildModalityMeta(modality, mIdx),
      aiUsage:
        modality === 'audio' || modality === 'image' || modality === 'video' || mIdx === 2
          ? {
              taskType: modality === 'audio' ? 'asr' : modality === 'image' ? 'classification' : modality === 'document' ? 'ocr' : 'forecasting',
              annotationSchema: 'dataris-schema-v1',
              splits: { train: 0.7, validation: 0.15, evaluation: 0.15 },
              labelDistribution: 'متوازن در دسته‌های اصلی',
              provenanceSummary: 'برچسب‌گذاری‌شده توسط تیم داخلی و بازبینی‌شده توسط تیم کیفیت.',
            }
          : null,
      lifecycleStage,
      reuseStatus: i % 9 === 0 ? 'restricted' : 'reusable',
      reuseExceptionNote: null,
      classification: id === 'asset-shared-01' ? 'customer_facing' : i % 10 === 0 ? 'restricted' : 'internal',
      freshnessStatus,
      expectedCadenceDays: isStale ? 30 : modality === 'tabular' || modality === 'time_series' ? 30 : 90,
      qualityStatus,
      metadataComplete: i % 8 !== 0,
      ownerTeamId: teams[i % teams.length].id,
      stewardUserId: i % 2 === 0 ? 'usr-20' : 'usr-21',
      projectIds: [linkedProjectId],
      sourceIds: linkedSourceIds,
      derivedFromAssetIds: id === 'asset-shared-01' ? ['asset-01'] : [],
      supersededByAssetId: null,
      latestVersionId: verId,
      logicalSizeBytes: 5 * 1024 * 1024 + i * 2 * 1024 * 1024,
      sampleRecordCount: 20,
      internalCostEstimate: 25 + (i % 9) * 15,
      createdAt: isoDate(-150 + i),
      updatedAt: producedAt,
    }
    assets.push(asset)

    const proj = projects.find((p) => p.id === linkedProjectId)
    if (proj && !proj.assetIds.includes(id)) proj.assetIds.push(id)
    for (const sId of linkedSourceIds) {
      const src = sources.find((s) => s.id === sId)
      if (src && !src.outputAssetIds.includes(id)) src.outputAssetIds.push(id)
      if (proj && !proj.sourceIds.includes(sId)) proj.sourceIds.push(sId)
    }
  }

  // Ensure shared asset links to both Customer A (proj-03) and Customer B (proj-01)
  const sharedAsset = assets.find((a) => a.id === 'asset-shared-01')!
  sharedAsset.projectIds = ['proj-03', 'proj-01']
  const proj01 = projects.find((p) => p.id === 'proj-01')!
  if (!proj01.assetIds.includes('asset-shared-01')) proj01.assetIds.push('asset-shared-01')

  // Quality Rules & Evaluations (incl. Scenario E rejection -> remediation -> pass)
  const qualityRules: QualityRule[] = [
    { id: 'qr-01', name: 'عدم تهی بودن کلید اصلی', description: 'فیلد شناسه رکورد نباید مقدار تهی داشته باشد.', ruleType: 'not_null', severity: 'error', columnName: 'record_id', enabled: true, archivedAt: null },
    { id: 'qr-02', name: 'یکتایی شناسه رکورد در بازه زمانی', description: 'ترکیب شناسه و دوره زمانی باید یکتا باشد.', ruleType: 'uniqueness', severity: 'error', columnName: 'record_id', enabled: true, archivedAt: null },
    { id: 'qr-03', name: 'پایش تازگی داده', description: 'فاصله زمانی تولید آخرین نسخه نباید بیش از حد مجاز باشد.', ruleType: 'freshness', severity: 'warning', columnName: 'updated_at', enabled: true, archivedAt: null },
  ]
  const qualityRuleSets: QualityRuleSet[] = [
    { id: 'qrs-base', name: 'مجموعه قواعد پایه سازمانی', description: 'کنترل‌های حداقلی پیش از پذیرش و تحویل محصول.', ruleIds: ['qr-01', 'qr-02', 'qr-03'], enabled: true, archivedAt: null },
  ]

  const qualityEvaluations: QualityEvaluation[] = [
    {
      id: 'qev-rej-01',
      assetId: 'asset-11',
      assetVersionId: 'ver-q-rej',
      ruleSetId: 'qrs-base',
      status: 'failed',
      passedChecks: 1,
      failedChecks: 2,
      summary: 'وجود مقادیر تهی در شناسه رکورد و رکوردهای تکراری در نسخه ۱.۱.۰.',
      evaluatedAt: isoDate(-40),
    },
    {
      id: 'qev-pass-01',
      assetId: 'asset-11',
      assetVersionId: 'ver-q-fixed',
      ruleSetId: 'qrs-base',
      status: 'passed',
      passedChecks: 3,
      failedChecks: 0,
      summary: 'تمامی نواقص در نسخه ۱.۲.۰ برطرف و کنترل‌ها پاس شدند.',
      evaluatedAt: isoDate(-15),
    },
  ]

  // Add evaluations for representative assets so delivery readiness works accurately
  for (const aId of ['asset-01', 'asset-02', 'asset-shared-01', 'asset-03', 'asset-04', 'asset-07', 'asset-08']) {
    const asset = assets.find((a) => a.id === aId)
    if (!asset) continue
    qualityEvaluations.push({
      id: `qev-${aId}`,
      assetId: asset.id,
      assetVersionId: asset.latestVersionId,
      ruleSetId: 'qrs-base',
      status: 'passed',
      passedChecks: 3,
      failedChecks: 0,
      summary: 'ارزیابی دوره‌ای پایه بدون خطای بحرانی تکمیل شد.',
      evaluatedAt: isoDate(-5),
    })
  }

  // 25 Customer/Internal Requests with exact SupplyResolution breakdown:
  // 5 complete_reuse, 6 partial_reuse, 5 new_acquisition, 3 transform_existing, 2 refresh_stale, 2 needs_clarification, 2 currently_infeasible
  const resolutionPlan: SupplyResolution[] = [
    'complete_reuse', 'complete_reuse', 'complete_reuse', 'complete_reuse', 'complete_reuse',
    'partial_reuse', 'partial_reuse', 'partial_reuse', 'partial_reuse', 'partial_reuse', 'partial_reuse',
    'new_acquisition', 'new_acquisition', 'new_acquisition', 'new_acquisition', 'new_acquisition',
    'transform_existing', 'transform_existing', 'transform_existing',
    'refresh_stale', 'refresh_stale',
    'needs_clarification', 'needs_clarification',
    'currently_infeasible', 'currently_infeasible',
  ]
  const requestTitles: string[] = [
    'تحویل بانک جامع نیروگاه‌ها و ظرفیت انرژی',
    'دریافت آمار مصرف انرژی بخش صنعت',
    'دسترسی به کدهای آیسیک و طبقه‌بندی فعالیت‌ها',
    'دریافت فهرست شهرک‌های صنعتی کشور',
    'گزارش تلفات شبکه انتقال برق',
    'درخواست مراکز صنعتی همراه با اطلاعات بهره‌بردار',
    'بانک شرکت‌ها همراه با سوابق صادراتی سه‌ساله',
    'لایه جغرافیایی جاده‌ها به انضمام محدودیت تردد',
    'گزارش مصرف سوخت نیروگاه‌ها با تفکیک ماهانه',
    'داده تردد محورهای اصلی همراه با نوع ناوگان',
    'شاخص‌های اقلیمی ایستگاه‌های کوهستانی',
    'گردآوری فهرست مجوزهای جدید زیست‌محیطی',
    'ایجاد پیکره متنی بخشنامه‌های حوزه معدن',
    'پایش ویدئویی تقاطع‌های پرتردد شهری',
    'ثبت داده‌های لحظه‌ای مصرف برق در ساعات اوج',
    'جمع‌آوری نظرات عمومی درباره تعرفه انرژی',
    'تبدیل گراف شرکت‌ها به ساختار جدولی روابط مالکیت',
    'یکپارچه‌سازی اسناد PDF گمرکی به فرمت ساختاریافته',
    'تجمیع سری زمانی قیمت‌ها در بازه فصلی',
    'به‌روزرسانی سری زمانی قیمت کالاهای پایه',
    'تازه‌سازی فهرست تأمین‌کنندگان تجهیزات صنعتی',
    'درخواست اطلاعات تکمیلی الگوی مصرف خانگی',
    'درخواست تحلیل ریسک زنجیره تأمین منطقه جنوب',
    'دسترسی به سوابق محرمانه تراکنش‌های بانکی خرد',
    'تصاویر ماهواره‌ای روزانه با وضوح زیر نیم‌متر',
  ]

  const requests: CustomerRequest[] = []
  const requirements: Requirement[] = []
  const informationElements: InformationElement[] = []
  const dataGaps: DataGap[] = []

  for (let i = 0; i < 25; i++) {
    const reqId = `req-${String(i + 1).padStart(2, '0')}`
    const resolution = resolutionPlan[i]
    const customerOrgId = i === 0 ? 'cust-a' : i === 5 ? 'cust-b' : i === 19 ? 'cust-c' : customerOrganizations[i % customerOrganizations.length].id
    const operationalStatus: RequestOperationalStatus =
      resolution === 'complete_reuse' && i === 0 ? 'delivered'
        : resolution === 'complete_reuse' ? 'responded'
          : resolution === 'needs_clarification' ? 'clarifying'
            : resolution === 'currently_infeasible' ? 'closed'
              : resolution === 'partial_reuse' ? 'in_execution'
                : 'in_analysis'

    const linkedAssetIds =
      i === 0 ? ['asset-01']
        : i === 5 ? ['asset-02']
          : i === 19 ? ['asset-05']
            : resolution === 'complete_reuse' || resolution === 'partial_reuse' || resolution === 'transform_existing'
              ? [assets[i % 10].id]
              : []

    const linkedProjectId =
      i === 0 ? null // Scenario A: no new acquisition project needed!
        : i === 5 ? 'proj-01'
          : i === 19 ? 'proj-05'
            : projects[i % projects.length].id

    const requirementId = `rqt-${String(i + 1).padStart(2, '0')}`
    const el1Id = `el-${i + 1}-1`
    const el2Id = `el-${i + 1}-2`

    requirements.push({
      id: requirementId,
      title: `نیازمندی داده: ${requestTitles[i]}`,
      description: 'مشخصات فنی، بازه زمانی و سطح پوشش مورد انتظار از دارایی‌های مرتبط.',
      ownerKind: 'request',
      ownerId: reqId,
      projectId: linkedProjectId,
      elementIds: [el1Id, el2Id],
      createdAt: isoDate(-60 + i),
    })

    if (linkedProjectId) {
      const proj = projects.find((p) => p.id === linkedProjectId)
      if (proj && !proj.requirementIds.includes(requirementId)) proj.requirementIds.push(requirementId)
    }

    const el1State =
      resolution === 'complete_reuse' || resolution === 'partial_reuse' || resolution === 'refresh_stale' || resolution === 'transform_existing'
        ? 'full'
        : resolution === 'needs_clarification' ? 'unreviewed'
          : 'missing'
    const el2State =
      resolution === 'complete_reuse' ? 'full'
        : resolution === 'partial_reuse' ? 'missing'
          : resolution === 'needs_clarification' ? 'unreviewed'
            : resolution === 'transform_existing' ? 'partial'
              : 'missing'

    const gapId = i === 5 || resolution === 'partial_reuse' ? `gap-${String(i + 1).padStart(2, '0')}` : null

    informationElements.push(
      {
        id: el1Id,
        requirementId,
        name: i === 5 ? 'اطلاعات پایه مراکز صنعتی' : 'شناسه و اطلاعات پایه موجودیت',
        expectedType: 'string / tabular',
        coverageState: el1State,
        matchedAssetVersionId: linkedAssetIds[0] ? assets.find((a) => a.id === linkedAssetIds[0])?.latestVersionId ?? null : null,
        evidenceSummary: el1State === 'full' ? 'پوشش کامل در موجودی فعلی تأیید شد.' : null,
        gapId: null,
      },
      {
        id: el2Id,
        requirementId,
        name: i === 5 ? 'جزئیات بهره‌بردار و وضعیت فعالیت' : 'فیلدهای تکمیلی و دوره‌ای',
        expectedType: 'structured',
        coverageState: el2State,
        matchedAssetVersionId: el2State === 'full' && linkedAssetIds[0] ? assets.find((a) => a.id === linkedAssetIds[0])?.latestVersionId ?? null : null,
        evidenceSummary: el2State === 'full' ? 'موجود در دارایی مرجع تأییدشده.' : null,
        gapId,
      },
    )

    if (gapId) {
      dataGaps.push({
        id: gapId,
        requirementId,
        elementId: el2Id,
        description: i === 5 ? 'نام بهره‌بردار و تاریخ تمدید پروانه در بانک پایه موجود نیست.' : 'نقص در فیلدهای تکمیلی مورد نیاز کارفرما.',
        resolutionPlan: 'ایجاد فعالیت هدفمند گردآوری برای تکمیل صرفاً فیلدهای ناموجود.',
        linkedTaskIds: i === 5 ? ['tsk-003', 'tsk-004'] : [],
        status: 'in_progress',
      })
    }

    requests.push({
      id: reqId,
      customerOrgId,
      title: requestTitles[i],
      description: `درخواست رسمی برای تأمین داده مرتبط با «${requestTitles[i]}» جهت بهره‌برداری تحلیلی.`,
      supplyResolution: resolution,
      operationalStatus,
      linkedProjectId,
      linkedAssetIds,
      linkedProductIds: i === 0 ? ['prd-01'] : [],
      requirementIds: [requirementId],
      internalNotes: `یادداشت داخلی محرمانه: ارزیابی تیم تحلیل برای درخواست ${reqId} (برآورد هزینه داخلی: ${(i + 1) * 18} میلیون تومان).`,
      submittedAt: isoDate(-58 + i),
      updatedAt: isoDate(-20 + (i % 15)),
    })
  }

  // 240 Realistic Persian Tasks (20 per project, acyclic DAG, all 7 statuses)
  const taskVerbs = [
    'بررسی و تطبیق طرح اولیه نیازمندی‌ها',
    'شناسایی و ارزیابی منبع رسمی استانی',
    'گردآوری نسخه خام اطلاعات پایه',
    'اعتبارسنجی کدهای ملی و شناسه‌های مرجع',
    'پاک‌سازی مقادیر تکراری و ناهنجار',
    'یکپارچه‌سازی واحدهای اندازه‌گیری',
    'تهیه نقشه نگاشت فیلدها به استاندارد داخلی',
    'تنظیم و فعال‌سازی قواعد کنترل کیفیت',
    'اجرای ارزیابی اولیه کیفیت داده',
    'رفع نواقص اعلام‌شده در گزارش کیفیت',
    'به‌روزرسانی فراداده و واژه‌نامه دامنه',
    'ثبت شواهد نسب‌شناسی و تاریخچه تغییرات',
    'بسته‌بندی نسخه نامزد محصول داده',
    'بازبینی نهایی متولی داده پیش از تحویل',
    'ارسال نسخه پیش‌نمایش برای نماینده کارفرما',
    'پیگیری و تحلیل بازخورد کارفرما',
    'آماده‌سازی اسناد راهنمای مصرف داده',
    'آرشیو امن نسخه تأییدشده در مخزن دائمی',
    'تنظیم پایش دوره‌ای تغییر ساختار منبع',
    'جمع‌بندی درس‌آموخته‌ها و بستن چرخه اجرا',
  ]

  const statusCycle: TaskStatus[] = [
    'completed', 'completed', 'completed', 'completed', 'completed',
    'completed', 'completed', 'in_review', 'in_progress', 'in_progress',
    'in_progress', 'ready', 'ready', 'backlog', 'backlog',
    'blocked', 'completed', 'in_progress', 'ready', 'cancelled',
  ]

  const tasks: Task[] = []
  const milestones: Milestone[] = []

  projects.forEach((proj, pIdx) => {
    const ms1Id = `ms-${proj.id}-1`
    const ms2Id = `ms-${proj.id}-2`
    milestones.push(
      { id: ms1Id, projectId: proj.id, title: 'تکمیل گردآوری و پاک‌سازی پایه', dueAt: isoDate(-15 + pIdx * 3), completedAt: pIdx < 4 ? isoDate(-20) : null },
      { id: ms2Id, projectId: proj.id, title: 'تأیید کیفیت و تحویل نسخه نهایی', dueAt: isoDate(20 + pIdx * 4), completedAt: proj.executionStatus === 'completed' ? isoDate(-42) : null },
    )
    proj.milestoneIds = [ms1Id, ms2Id]

    for (let t = 0; t < 20; t++) {
      const globalIdx = pIdx * 20 + t + 1
      const id = `tsk-${String(globalIdx).padStart(3, '0')}`
      const status: TaskStatus =
        proj.executionStatus === 'completed'
          ? 'completed'
          : proj.id === 'proj-08' && t < 16
            ? 'completed'
            : proj.id === 'proj-08' && t >= 16 && t < 19
              ? 'in_progress'
              : statusCycle[(t + pIdx) % statusCycle.length]

      const isOverdue = proj.id === 'proj-08' && status !== 'completed' && status !== 'cancelled'
      const dueAt = isOverdue ? isoDate(-8 + t - 16) : isoDate(-20 + t * 3)
      const prevTaskId = t > 0 && t % 4 !== 0 ? `tsk-${String(globalIdx - 1).padStart(3, '0')}` : null
      const assignees = t === 13 ? [] : [proj.memberUserIds[t % proj.memberUserIds.length] ?? 'usr-05']
      if (t % 7 === 0 && proj.memberUserIds.length > 1) {
        const second = proj.memberUserIds[(t + 1) % proj.memberUserIds.length]
        if (!assignees.includes(second)) assignees.push(second)
      }

      tasks.push({
        id,
        projectId: proj.id,
        title:
          id === 'tsk-003'
            ? 'گردآوری نام بهره‌برداران از گزارش‌های استانی (شکاف درخواست req-06)'
            : id === 'tsk-004'
              ? 'تطبیق شناسه بهره‌برداران با بانک شرکت‌ها (شکاف درخواست req-06)'
              : `${taskVerbs[t]} — ${proj.name.split(' ').slice(0, 2).join(' ')}`,
        status,
        weight: t % 5 === 0 ? 3 : 1,
        priority: t % 6 === 0 ? 'high' : t % 3 === 0 ? 'medium' : 'low',
        assigneeIds: assignees,
        dependsOnTaskIds: prevTaskId ? [prevTaskId] : [],
        assetIds: proj.assetIds.slice(0, 1),
        requirementIds: proj.requirementIds.slice(0, 1),
        dueAt,
        createdAt: isoDate(-100 + t),
        completedAt: status === 'completed' ? isoDate(-40 + t) : null,
        isInternalOnly: t === 18,
      })
    }
  })

  // Scenario E Quality Issue linked to remediation task
  const qualityIssues: QualityIssue[] = [
    {
      id: 'qi-01',
      evaluationId: 'qev-rej-01',
      assetId: 'asset-11',
      assetVersionId: 'ver-q-rej',
      title: 'نقص مقادیر کلیدی و رکوردهای تکراری در نسخه ۱.۱.۰',
      severity: 'high',
      ownerUserId: 'usr-22',
      remediationTaskId: 'tsk-010',
      resolvedByVersionId: 'ver-q-fixed',
      status: 'resolved',
      createdAt: isoDate(-39),
    },
  ]

  // 18 Data Products & Versions
  const products: DataProduct[] = []
  const productVersions: ProductVersion[] = []
  const publications: Publication[] = []
  const productStatuses: ProductStatus[] = ['published', 'published', 'preparing', 'continuous', 'needs_remediation', 'discontinued']

  for (let i = 0; i < 18; i++) {
    const id = `prd-${String(i + 1).padStart(2, '0')}`
    const verId = `pver-${String(i + 1).padStart(2, '0')}-1`
    const isCustomerAProd = i === 0 || i === 1 // Complete reuse (A) + shared base product A (H)
    const isCustomerBProd = i === 2 // Shared base product B (H)
    const isDriftProd = i === 3 // Downstream product impacted by src-drift-01 (G)
    const internalOnly = i >= 12
    const linkedAssets =
      i === 0 ? ['asset-01']
        : i === 1 ? ['asset-shared-01', 'asset-01']
          : i === 2 ? ['asset-shared-01', 'asset-02']
            : i === 3 ? ['asset-12', 'asset-13']
              : [assets[i % 20].id]

    const authorizedCustomerOrgIds = internalOnly
      ? []
      : isCustomerAProd
        ? ['cust-a']
        : isCustomerBProd
          ? ['cust-b']
          : [customerOrganizations[i % customerOrganizations.length].id]

    const status: ProductStatus = isDriftProd ? 'needs_remediation' : productStatuses[i % productStatuses.length]

    products.push({
      id,
      workspaceId: internalOnly ? 'ws-rnd' : 'ws-core',
      name:
        i === 0 ? 'محصول داده مرجع نیروگاه‌های کشور (تحویل مستقیم)'
          : i === 1 ? 'بسته پایش انرژی سپهر'
            : i === 2 ? 'بسته تحلیلی صنایع و بنگاه‌های آریا'
              : i === 3 ? 'شاخص هفتگی قیمت کالاهای صنعتی'
                : i === 12 ? 'پیکره صوتی فارسی نسخه پژوهشی داخلی'
                  : `محصول داده ${linkedAssets[0]} — بسته شماره ${i + 1}`,
      description: 'محصول داده‌ای بسته‌بندی‌شده با مستندات، تاریخچه نسخه‌ها و شواهد کنترل کیفیت.',
      status,
      assetIds: linkedAssets,
      latestVersionId: verId,
      formats: i % 2 === 0 ? ['parquet', 'csv', 'datapackage-v2'] : ['bagit', 'json'],
      continuous: status === 'continuous',
      authorizedCustomerOrgIds,
      internalOnly,
      createdAt: isoDate(-80 + i * 2),
    })

    productVersions.push({
      id: verId,
      productId: id,
      versionLabel: i === 1 ? '2.0.0' : '1.0.0',
      assetVersionIds: linkedAssets.map((aId) => assets.find((a) => a.id === aId)?.latestVersionId ?? ''),
      summary: 'انتشار رسمی همراه با شواهد کنترل کیفیت و فراداده استاندارد.',
      createdAt: isoDate(-30 + i),
    })

    if (status === 'published' || status === 'continuous') {
      publications.push({
        id: `pubrec-${String(i + 1).padStart(2, '0')}`,
        productId: id,
        productVersionId: verId,
        customerOrgId: authorizedCustomerOrgIds[0] ?? null,
        channel: i % 3 === 0 ? 'local_package' : 'portal',
        publishedAt: isoDate(-25 + i),
        status: 'published',
      })
    }
  }

  // Deliveries & Acceptances (incl. Scenarios A, F, H)
  const deliveries: Delivery[] = [
    {
      id: 'del-a-01',
      projectId: null, // Scenario A: delivered via reuse without new acquisition project
      customerOrgId: 'cust-a',
      productVersionId: 'pver-01-1',
      title: 'تحویل مستقیم بانک نیروگاه‌ها (پاسخ کامل از موجودی)',
      status: 'accepted',
      deliveredAt: isoDate(-18),
      supersedesDeliveryId: null,
      feedbackNote: 'کاملاً مطابق با نیاز تحلیل ظرفیت تولید.',
      reworkTaskId: null,
    },
    {
      id: 'del-rev-1',
      projectId: 'proj-03',
      customerOrgId: 'cust-a',
      productVersionId: 'pver-02-1',
      title: 'تحویل مرحله اول بسته پایش انرژی سپهر',
      status: 'partial_accepted',
      deliveredAt: isoDate(-16),
      supersedesDeliveryId: null,
      feedbackNote: 'شاخص‌های نیروگاه‌ها تأیید شد؛ ستون ضریب بهره‌برداری نیازمند بازبینی است.',
      reworkTaskId: 'tsk-049',
    },
    {
      id: 'del-rev-2',
      projectId: 'proj-03',
      customerOrgId: 'cust-a',
      productVersionId: 'pver-02-1',
      title: 'تحویل نسخه اصلاح‌شده بسته پایش انرژی سپهر',
      status: 'delivered',
      deliveredAt: isoDate(-3),
      supersedesDeliveryId: 'del-rev-1',
      feedbackNote: null,
      reworkTaskId: null,
    },
    {
      id: 'del-b-01',
      projectId: 'proj-01',
      customerOrgId: 'cust-b',
      productVersionId: 'pver-03-1',
      title: 'تحویل نسخه اولیه بسته تحلیلی صنایع و بنگاه‌های آریا',
      status: 'delivered',
      deliveredAt: isoDate(-5),
      supersedesDeliveryId: null,
      feedbackNote: null,
      reworkTaskId: null,
    },
  ]

  const acceptances: AcceptanceRecord[] = [
    {
      id: 'acc-a-01',
      deliveryId: 'del-a-01',
      customerOrgId: 'cust-a',
      decision: 'accepted',
      note: 'پذیرش نهایی انجام شد.',
      decidedByContactId: 'cnt-01',
      decidedAt: isoDate(-14),
    },
    {
      id: 'acc-rev-1',
      deliveryId: 'del-rev-1',
      customerOrgId: 'cust-a',
      decision: 'partial',
      note: 'پذیرش جزئی با درخواست اصلاح ستون ضریب بهره‌برداری.',
      decidedByContactId: 'cnt-02',
      decidedAt: isoDate(-12),
    },
  ]

  // Acquisition Runs, Pipelines, Lineage Edges (incl. Scenario G schema drift chain)
  const acquisitionRuns: AcquisitionRun[] = [
    {
      id: 'acq-drift-01',
      sourceId: 'src-drift-01',
      projectId: 'proj-05',
      outputAssetId: 'asset-12',
      outputVersionId: assets.find((a) => a.id === 'asset-12')!.latestVersionId,
      status: 'failed',
      startedAt: isoDate(-4, 7),
      completedAt: isoDate(-4, 8),
      errorMessage: 'تغییر ساختار پاسخ منبع: فیلد unit_price یافت نشد.',
    },
    {
      id: 'acq-02',
      sourceId: 'src-01',
      projectId: 'proj-02',
      outputAssetId: 'asset-01',
      outputVersionId: assets.find((a) => a.id === 'asset-01')!.latestVersionId,
      status: 'succeeded',
      startedAt: isoDate(-60, 6),
      completedAt: isoDate(-60, 7),
      errorMessage: null,
    },
  ]

  const pipelines: PipelineSummary[] = [
    {
      id: 'pipe-drift-01',
      projectId: 'proj-05',
      name: 'خط پردازش نرخ هفتگی کالاهای پایه',
      description: 'تبدیل و یکسان‌سازی نرخ‌های دریافتی از منبع سرویس کالا.',
      revision: 3,
      sourceAssetIds: ['asset-12'],
      outputAssetIds: ['asset-12', 'asset-13'],
      status: 'impacted_by_drift',
    },
    {
      id: 'pipe-02',
      projectId: 'proj-02',
      name: 'خط استانداردسازی اطلاعات نیروگاه‌ها',
      description: 'کنترل کیفیت و تولید نسخه مرجع نیروگاه‌ها.',
      revision: 2,
      sourceAssetIds: ['asset-01'],
      outputAssetIds: ['asset-01'],
      status: 'active',
    },
  ]

  const lineageEdges: LineageEdge[] = [
    { id: 'lin-01', fromKind: 'source', fromId: 'src-drift-01', toKind: 'acquisition_run', toId: 'acq-drift-01', label: 'دریافت هفتگی' },
    { id: 'lin-02', fromKind: 'acquisition_run', fromId: 'acq-drift-01', toKind: 'pipeline', toId: 'pipe-drift-01', label: 'تغذیه خط پردازش' },
    { id: 'lin-03', fromKind: 'pipeline', fromId: 'pipe-drift-01', toKind: 'asset_version', toId: assets.find((a) => a.id === 'asset-12')!.latestVersionId, label: 'خروجی جدول پایه' },
    { id: 'lin-04', fromKind: 'pipeline', fromId: 'pipe-drift-01', toKind: 'asset_version', toId: assets.find((a) => a.id === 'asset-13')!.latestVersionId, label: 'خروجی جدول تحلیلی' },
    { id: 'lin-05', fromKind: 'asset_version', fromId: assets.find((a) => a.id === 'asset-12')!.latestVersionId, toKind: 'product', toId: 'prd-04', label: 'تغذیه محصول شاخص هفتگی' },
    { id: 'lin-06', fromKind: 'asset_version', fromId: assets.find((a) => a.id === 'asset-01')!.latestVersionId, toKind: 'product', toId: 'prd-01', label: 'پاسخ کامل درخواست req-01' },
    { id: 'lin-07', fromKind: 'asset_version', fromId: assets.find((a) => a.id === 'asset-shared-01')!.latestVersionId, toKind: 'product', toId: 'prd-02', label: 'تأمین بخش مشترک سپهر' },
    { id: 'lin-08', fromKind: 'asset_version', fromId: assets.find((a) => a.id === 'asset-shared-01')!.latestVersionId, toKind: 'product', toId: 'prd-03', label: 'تأمین بخش مشترک آریا' },
  ]

  const operations: OperationRecord[] = [
    {
      id: 'op-fail-01',
      projectId: 'proj-05',
      type: 'acquisition',
      status: 'failed',
      assetId: 'asset-12',
      createdAt: isoDate(-4, 7),
      updatedAt: isoDate(-4, 8),
      failureMessage: 'تغییر ساختار فیلدهای منبع باعث توقف کنترل‌شده دریافت شد.',
    },
    {
      id: 'op-ok-01',
      projectId: 'proj-02',
      type: 'gold',
      status: 'succeeded',
      assetId: 'asset-01',
      createdAt: isoDate(-55, 10),
      updatedAt: isoDate(-55, 11),
      failureMessage: null,
    },
  ]

  const schedules: ScheduleRecord[] = [
    { id: 'sch-01', projectId: 'proj-05', name: 'به‌روزرسانی هفتگی کالاهای پایه', cronExpression: '0 6 * * 1', enabled: true, lastRunAt: isoDate(-4) },
    { id: 'sch-02', projectId: 'proj-04', name: 'پایش ماهانه ثبت شرکت‌ها', cronExpression: '0 4 1 * *', enabled: true, lastRunAt: isoDate(-19) },
  ]

  const messages: ConversationMessage[] = [
    {
      id: 'msg-a-01',
      contextKind: 'delivery',
      contextId: 'del-rev-1',
      customerOrgId: 'cust-a',
      audience: 'external',
      authorName: 'ندا رضوانی',
      body: 'لطفاً ستون ضریب بهره‌برداری نیروگاه‌های حرارتی بازبینی و دوباره ارسال شود.',
      createdAt: isoDate(-12),
    },
    {
      id: 'msg-a-02',
      contextKind: 'delivery',
      contextId: 'del-rev-2',
      customerOrgId: 'cust-a',
      audience: 'external',
      authorName: 'مهسا تهرانی',
      body: 'نسخه اصلاح‌شده با تصحیح ستون ضریب بهره‌برداری بارگذاری شد و آماده بررسی است.',
      createdAt: isoDate(-3),
    },
    {
      id: 'msg-b-01',
      contextKind: 'request',
      contextId: 'req-06',
      customerOrgId: 'cust-b',
      audience: 'external',
      authorName: 'فریدون بهرامی',
      body: 'اولویت ما در مرحله اول پوشش استان‌های صنعتی بزرگ همراه با نام بهره‌بردار است.',
      createdAt: isoDate(-10),
    },
  ]

  const internalNotes: InternalNote[] = [
    {
      id: 'inote-01',
      contextKind: 'request',
      contextId: 'req-06',
      authorUserId: 'usr-05',
      body: 'یادداشت داخلی: هزینه تکمیل شکاف بهره‌بردار در بودجه داخلی پروژه پایش مراکز صنعتی دیده شده است.',
      createdAt: isoDate(-9),
    },
    {
      id: 'inote-02',
      contextKind: 'asset',
      contextId: 'asset-shared-01',
      authorUserId: 'usr-04',
      body: 'یادداشت محرمانه تجاری: این دارایی پایه هم برای شرکت پایش انرژی سپهر و هم برای پژوهشکده توسعه صنعتی آریا به صورت مجزا بسته‌بندی می‌شود.',
      createdAt: isoDate(-15),
    },
  ]

  const activityEvents: ActivityEvent[] = [
    {
      id: 'act-01',
      actorId: 'usr-05',
      action: 'delivery.revised',
      entityKind: 'delivery',
      entityId: 'del-rev-2',
      audience: 'external',
      customerOrgId: 'cust-a',
      summary: 'نسخه اصلاح‌شده تحویل برای شرکت پایش انرژی سپهر ارسال شد.',
      createdAt: isoDate(-3),
    },
    {
      id: 'act-02',
      actorId: 'usr-22',
      action: 'quality.passed',
      entityKind: 'asset',
      entityId: 'asset-11',
      audience: 'internal',
      customerOrgId: null,
      summary: 'نسخه ۱.۲.۰ دارایی پس از رفع نواقص، ارزیابی کیفیت را با موفقیت گذراند.',
      createdAt: isoDate(-15),
    },
    {
      id: 'act-03',
      actorId: 'usr-08',
      action: 'source.schema_changed',
      entityKind: 'source',
      entityId: 'src-drift-01',
      audience: 'internal',
      customerOrgId: null,
      summary: 'تغییر ساختار در سرویس نرخ هفتگی کالاهای پایه شناسایی و به خط پردازش متصل شد.',
      createdAt: isoDate(-4),
    },
  ]

  const orgExt = buildOrganizationSeedExtensions({
    orgId: ORG_ID,
    simulationNow: SIMULATION_NOW,
    workspaces,
    teams,
    internalUsers,
    projects,
    assets,
    sources,
    products,
    pipelines,
  })

  const personalExt = buildPersonalSeedExtensions({
    simulationNow: SIMULATION_NOW,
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
    dataResponsibilities: orgExt.dataResponsibilities,
  })

  const projectExt = buildProjectSeedExtensions({
    simulationNow: SIMULATION_NOW,
    projects,
    tasks,
    taskWorkflowMeta: personalExt.taskWorkflowMeta,
    assets,
    assetVersions,
    sources,
    products,
    qualityIssues,
  })

  const planningExt = buildPlanningSeedExtensions({
    simulationNow: SIMULATION_NOW,
    projects,
    milestones,
    tasks,
    taskProjectMeta: projectExt.taskProjectMeta,
    assets,
    assetVersions,
    sources,
    deliveries,
  })

  const sourceAtlasExt = buildSourceAtlasSeedExtensions({
    publishers,
    sources,
    assets,
    projects,
    teams,
    simulationNow: SIMULATION_NOW,
  })

  const sourceIntelExt = buildSourceIntelSeedExtensions({
    sources,
    sourceMeta: sourceAtlasExt.sourceMeta,
    sourceAccessMethods: sourceAtlasExt.sourceAccessMethods,
    assets,
    projects,
    simulationNow: SIMULATION_NOW,
  })

  return {
    schemaVersion: 1,
    simulationNow: SIMULATION_NOW,
    organization: {
      id: ORG_ID,
      name: 'سازمان داده‌پژوهی دیتا ریس',
      englishName: 'Dataris Data Research',
      createdAt: '2025-01-01T08:00:00Z',
    },
    workspaces,
    teams,
    internalUsers,
    customerOrganizations,
    customerContacts,
    projects,
    milestones,
    tasks,
    publishers,
    sources,
    acquisitionRuns,
    storageLocations,
    assets,
    assetVersions,
    dataFiles,
    requests,
    requirements,
    informationElements,
    dataGaps,
    qualityRules,
    qualityRuleSets,
    qualityEvaluations,
    qualityIssues,
    products,
    productVersions,
    publications,
    deliveries,
    acceptances,
    lineageEdges,
    pipelines,
    operations,
    schedules,
    messages,
    internalNotes,
    activityEvents: [...activityEvents, ...orgExt.extraActivityEvents, ...personalExt.extraActivityEvents],
    orgProfile: orgExt.orgProfile,
    orgUnits: orgExt.orgUnits,
    workspaceMeta: orgExt.workspaceMeta,
    teamMeta: orgExt.teamMeta,
    personProfiles: orgExt.personProfiles,
    skills: orgExt.skills,
    personSkills: orgExt.personSkills,
    dataResponsibilities: orgExt.dataResponsibilities,
    roleDefinitions: orgExt.roleDefinitions,
    roleAssignments: orgExt.roleAssignments,
    invitations: orgExt.invitations,
    unavailableBlocks: orgExt.unavailableBlocks,
    capacityAllocations: orgExt.capacityAllocations,
    taskWorkflowMeta: personalExt.taskWorkflowMeta,
    inboxItems: personalExt.inboxItems,
    decisionRequests: personalExt.decisionRequests,
    notifications: personalExt.notifications,
    notificationPreferencesByUser: personalExt.notificationPreferencesByUser,
    collaborationEntries: [...personalExt.collaborationEntries, ...sourceAtlasExt.extraCollaborationEntries],
    projectMeta: projectExt.projectMeta,
    projectPhases: projectExt.projectPhases,
    workPackages: projectExt.workPackages,
    taskProjectMeta: projectExt.taskProjectMeta,
    taskEntityReferences: projectExt.taskEntityReferences,
    taskDependencies: planningExt.taskDependencies,
    milestoneMeta: planningExt.milestoneMeta,
    projectTemplates: planningExt.projectTemplates,
    projectRisks: planningExt.projectRisks,
    projectIssues: planningExt.projectIssues,
    taskBlockers: planningExt.taskBlockers,
    projectDataLinks: planningExt.projectDataLinks,
    projectBaselines: planningExt.projectBaselines,
    projectDeliverables: planningExt.projectDeliverables,
    scopeChangeProposals: planningExt.scopeChangeProposals,
    projectEvents: planningExt.projectEvents,
    publisherMeta: sourceAtlasExt.publisherMeta,
    publishingPlatforms: sourceAtlasExt.publishingPlatforms,
    sourceMeta: sourceAtlasExt.sourceMeta,
    sourceAccessMethods: sourceAtlasExt.sourceAccessMethods,
    sourceCollections: sourceAtlasExt.sourceCollections,
    sourceSavedViews: sourceAtlasExt.sourceSavedViews,
    sourceEvents: sourceAtlasExt.sourceEvents,
    sourceAssessments: sourceIntelExt.sourceAssessments,
    sourceComparisons: sourceIntelExt.sourceComparisons,
    sourceDuplicateReviews: sourceIntelExt.sourceDuplicateReviews,
    sourceRelationships: sourceIntelExt.sourceRelationships,
    sourceMonitoringExpectations: sourceIntelExt.sourceMonitoringExpectations,
    sourceMonitoringObservations: sourceIntelExt.sourceMonitoringObservations,
    sourceMonitoringFindings: sourceIntelExt.sourceMonitoringFindings,
    sourcePublications: sourceIntelExt.sourcePublications,
    sourceAcquisitionPlans: sourceIntelExt.sourceAcquisitionPlans,
    sourceQueueStates: sourceIntelExt.sourceQueueStates,
  }
}
