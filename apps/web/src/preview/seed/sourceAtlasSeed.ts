import type {
  CollaborationEntry,
  DataAsset,
  DataSource,
  PrimaryModality,
  Project,
  Publisher,
  PublisherExtendedMeta,
  PublishingPlatform,
  SourceAccessMethod,
  SourceAccessMethodType,
  SourceCollection,
  SourceEventRecord,
  SourceExtendedMeta,
  SourceSavedView,
  Team,
} from '../domain/types'

export interface SourceAtlasSeedExtensions {
  publisherMeta: PublisherExtendedMeta[]
  publishingPlatforms: PublishingPlatform[]
  sourceMeta: SourceExtendedMeta[]
  sourceAccessMethods: SourceAccessMethod[]
  sourceCollections: SourceCollection[]
  sourceSavedViews: SourceSavedView[]
  sourceEvents: SourceEventRecord[]
  extraCollaborationEntries: CollaborationEntry[]
}

const REFERENCE_PROFILES: Record<
  string,
  {
    originalTitle: string
    acronym: string
    alternateTitles: string[]
    subjects: string[]
    keywords: string[]
    modalities: PrimaryModality[]
    geoAreas: Array<{ label: string; level: 'global' | 'multinational' | 'region' | 'country' | 'admin_1' }>
    granularity: string
    description?: string
    offerings?: Array<{ title: string; code: string; description: string; modality: PrimaryModality }>
    indicators?: string[]
    variables?: string[]
    observationUnit?: string
    classificationSystems?: string[]
  }
> = {
  'src-01': {
    originalTitle: 'Global Power Plant Database (Reference)',
    acronym: 'GPPD',
    alternateTitles: ['بانک نیروگاه‌ها', 'Power Plants Atlas'],
    subjects: ['انرژی', 'زیرساخت'],
    keywords: ['نیروگاه', 'ظرفیت تولید', 'برق', 'سوخت', 'power plant', 'generation'],
    modalities: ['tabular', 'geospatial'],
    geoAreas: [
      { label: 'ایران', level: 'country' },
      { label: 'خاورمیانه و شمال آفریقا', level: 'region' },
    ],
    granularity: 'سطح واحد نیروگاهی (مختصات نقطه‌ای)',
    offerings: [
      { title: 'فهرست نیروگاه‌های حرارتی', code: 'THM', description: 'ظرفیت اسمی و سوخت اصلی واحدهای حرارتی', modality: 'tabular' },
      { title: 'لایه مکانی نیروگاه‌های تجدیدپذیر', code: 'REN', description: 'مختصات خورشیدی و بادی با دقت نقطه‌ای', modality: 'geospatial' },
    ],
    indicators: ['ظرفیت اسمی (مگاوات)', 'نوع سوخت اصلی', 'سال بهره‌برداری'],
    variables: ['capacity_mw', 'primary_fuel', 'commissioning_year', 'latitude', 'longitude'],
    observationUnit: 'واحد نیروگاهی',
    classificationSystems: ['ISIC Rev.4'],
  },
  'src-02': {
    originalTitle: 'National Business Registry Reference',
    acronym: 'NBR',
    alternateTitles: ['ثبت شرکت‌ها', 'شناسه ملی بنگاه‌ها'],
    subjects: ['اقتصاد', 'بنگاه‌ها'],
    keywords: ['شرکت', 'شناسه ملی', 'ثبت بنگاه', 'registry', 'corporate'],
    modalities: ['tabular', 'graph'],
    geoAreas: [{ label: 'ایران', level: 'country' }],
    granularity: 'سطح شخص حقوقی',
    indicators: ['تعداد شرکت‌های فعال', 'سرمایه ثبتی', 'وضعیت حقوقی'],
    variables: ['national_id', 'legal_name', 'registration_date', 'status'],
    observationUnit: 'شخص حقوقی',
    classificationSystems: ['ISIC Rev.4'],
  },
  'src-03': {
    originalTitle: 'FAOSTAT Crop & Agricultural Production',
    acronym: 'FAOSTAT',
    alternateTitles: ['آمار کشاورزی فائو', 'تولیدات زراعی'],
    subjects: ['کشاورزی', 'اقتصاد'],
    keywords: ['گندم', 'کشاورزی', 'تولید', 'سطح زیر کشت', 'wheat', 'crops'],
    modalities: ['tabular', 'time_series'],
    geoAreas: [
      { label: 'جهان', level: 'global' },
      { label: 'ایران', level: 'country' },
      { label: 'ترکیه', level: 'country' },
    ],
    granularity: 'کشوری (سالانه)',
    indicators: ['میزان تولید (تن)', 'سطح زیر کشت (هکتار)', 'عملکرد در هکتار'],
    variables: ['area_harvested', 'production_tonnes', 'yield_hg_ha', 'item_code'],
    observationUnit: 'کشور-محصول-سال',
    classificationSystems: ['CPC v2.1', 'AGROVOC'],
  },
  'src-04': {
    originalTitle: 'UN Comtrade International Merchandise Trade',
    acronym: 'COMTRADE',
    alternateTitles: ['تجارت جهانی کالا', 'آمار گمرکی بین‌المللی'],
    subjects: ['تجارت', 'اقتصاد'],
    keywords: ['صادرات', 'واردات', 'HS code', 'گمرک', 'trade'],
    modalities: ['tabular', 'time_series'],
    geoAreas: [{ label: 'جهان', level: 'global' }],
    granularity: 'کشور-شریک تجاری-کد تعرفه',
    indicators: ['ارزش تجارت (دلار)', 'وزن خالص (کیلوگرم)'],
    variables: ['hs_code', 'reporter_iso', 'partner_iso', 'trade_value_usd', 'net_weight_kg'],
    observationUnit: 'جریان تجاری سالانه/ماهانه',
    classificationSystems: ['HS 2022', 'UNSD M49'],
  },
  'src-05': {
    originalTitle: 'Industrial Commodity Price Series',
    acronym: 'ICP',
    alternateTitles: ['قیمت کالاهای پایه', 'نرخ فلزات صنعتی'],
    subjects: ['بازار', 'صنعت و معدن'],
    keywords: ['قیمت', 'فولاد', 'مس', 'کالاهای پایه', 'commodity'],
    modalities: ['time_series', 'tabular'],
    geoAreas: [
      { label: 'ایران', level: 'country' },
      { label: 'بازارهای بین‌المللی', level: 'multinational' },
    ],
    granularity: 'هفتگی / روزانه به تفکیک کالا',
    indicators: ['قیمت پایانی', 'حجم معامله'],
    variables: ['commodity_code', 'price_unit', 'currency_code', 'observation_date'],
    observationUnit: 'کالا-بازار-دوره',
  },
  'src-06': {
    originalTitle: 'World Bank Open Data Indicators',
    acronym: 'WBOD',
    alternateTitles: ['داده‌های باز بانک جهانی', 'شاخص‌های توسعه'],
    subjects: ['اقتصاد', 'جمعیت و جامعه'],
    keywords: ['GDP', 'تولید ناخالص', 'شاخص کلان', 'world bank'],
    modalities: ['tabular', 'time_series'],
    geoAreas: [{ label: 'جهان', level: 'global' }],
    granularity: 'کشوری (سالانه)',
    indicators: ['GDP', 'جمعیت کل', 'نرخ تورم'],
    variables: ['indicator_code', 'country_code', 'year', 'value'],
    observationUnit: 'کشور-شاخص-سال',
    classificationSystems: ['ISO 3166', 'UNSD M49'],
  },
  'src-07': {
    originalTitle: 'OpenStreetMap Regional Extracts & Boundaries',
    acronym: 'OSM',
    alternateTitles: ['نقشه‌های باز', 'مرزهای اداری'],
    subjects: ['مکانی', 'حمل‌ونقل'],
    keywords: ['نقشه', 'مرز اداری', 'جاده', 'geojson', 'openstreetmap'],
    modalities: ['geospatial'],
    geoAreas: [
      { label: 'ایران', level: 'country' },
      { label: 'آسیای غربی', level: 'region' },
    ],
    granularity: 'هندسه برداری (نقطه/خط/پلیگون)',
    variables: ['osm_id', 'boundary', 'admin_level', 'highway', 'geometry'],
    observationUnit: 'عارضه مکانی',
  },
  'src-08': {
    originalTitle: 'PeeringDB Internet Infrastructure Registry',
    acronym: 'PEERINGDB',
    alternateTitles: ['مراکز داده و نقاط تبادل اینترنت', 'زیرساخت شبکه'],
    subjects: ['مخابرات', 'زیرساخت'],
    keywords: ['دیتاسنتر', 'IXP', 'ASN', 'زیرساخت اینترنت', 'peering'],
    modalities: ['tabular', 'graph'],
    geoAreas: [{ label: 'جهان', level: 'global' }],
    granularity: 'تسهیلات دیتاسنتر و شبکه',
    variables: ['asn', 'fac_id', 'ix_id', 'city', 'country'],
    observationUnit: 'مرکز داده / شبکه مستقل',
  },
  'src-09': {
    originalTitle: 'Persian Broadcast Audio Archive (Synthetic Ref)',
    acronym: 'PBAA',
    alternateTitles: ['آرشیو صوتی فارسی', 'پیکره گفتار'],
    subjects: ['صوت و زبان', 'پژوهش و زبان'],
    keywords: ['صوت', 'گفتار', 'فارسی', 'audio', 'speech'],
    modalities: ['audio', 'document'],
    geoAreas: [{ label: 'ایران', level: 'country' }],
    granularity: 'قطعه صوتی با فراداده موضوعی',
    observationUnit: 'فایل صوتی / برنامه',
  },
  'src-10': {
    originalTitle: 'Eurostat Energy & Industry Series (Reference)',
    acronym: 'EUROSTAT',
    alternateTitles: ['آمار انرژی یورواستات'],
    subjects: ['انرژی', 'صنعت و معدن'],
    keywords: ['انرژی', 'اروپا', 'مصرف برق', 'eurostat'],
    modalities: ['tabular', 'time_series'],
    geoAreas: [{ label: 'اتحادیه اروپا', level: 'region' }],
    granularity: 'کشوری و NUTS-2',
    classificationSystems: ['NACE Rev.2', 'NUTS'],
  },
  'src-11': {
    originalTitle: 'CONAB Brazilian Grain & Supply Bulletins (Ref)',
    acronym: 'CONAB',
    alternateTitles: ['گزارش غلات برزیل'],
    subjects: ['کشاورزی', 'تجارت'],
    keywords: ['سویا', 'ذرت', 'غلات', 'برزیل', 'conab'],
    modalities: ['tabular', 'document'],
    geoAreas: [
      { label: 'برزیل', level: 'country' },
      { label: 'آمریکای جنوبی', level: 'region' },
    ],
    granularity: 'ایالتی (فصلی/ماهانه)',
  },
  'src-12': {
    originalTitle: 'OpenCellID Cell Tower Observations (Ref)',
    acronym: 'OPENCELLID',
    alternateTitles: ['دکل‌های مخابراتی', 'پوشش سلولی'],
    subjects: ['مخابرات', 'مکانی'],
    keywords: ['دکل', 'سلولی', 'مخابرات', 'cell tower', 'mcc', 'mnc'],
    modalities: ['geospatial', 'tabular'],
    geoAreas: [{ label: 'جهان', level: 'global' }],
    granularity: 'مختصات سلول مخابراتی',
  },
  'src-13': {
    originalTitle: 'AGROVOC Multilingual Agricultural Thesaurus',
    acronym: 'AGROVOC',
    alternateTitles: ['اصطلاح‌نامه کشاورزی'],
    subjects: ['کشاورزی', 'پژوهش و زبان'],
    keywords: ['اصطلاح‌نامه', 'طبقه‌بندی', 'agrovoc', 'rdf'],
    modalities: ['graph', 'semi_structured'],
    geoAreas: [{ label: 'جهان', level: 'global' }],
    granularity: 'مفهوم واژگانی',
  },
  'src-14': {
    originalTitle: 'UNSD Standard Country & Area Codes (M49)',
    acronym: 'UNSD-M49',
    alternateTitles: ['طبقه‌بندی استاندارد مناطق و کشورها'],
    subjects: ['اقتصاد', 'جمعیت و جامعه'],
    keywords: ['M49', 'کد کشور', 'طبقه‌بندی', 'unsd'],
    modalities: ['tabular', 'semi_structured'],
    geoAreas: [{ label: 'جهان', level: 'global' }],
    granularity: 'کشوری و منطقه‌ای',
    classificationSystems: ['UNSD M49', 'ISO 3166'],
  },
}

const SECTOR_SUBJECT_MAP: Record<string, string[]> = {
  'صنعت و معدن': ['صنعت و معدن', 'بنگاه‌ها'],
  'انرژی': ['انرژی', 'زیرساخت'],
  'محیط زیست': ['محیط زیست', 'اقلیم'],
  'اقتصاد': ['اقتصاد', 'تجارت'],
  'حمل‌ونقل': ['حمل‌ونقل', 'لجستیک'],
  'پژوهش و زبان': ['پژوهش و زبان', 'اسناد'],
  'بازار': ['بازار', 'اقتصاد'],
  'مکانی': ['مکانی', 'زیرساخت'],
}

export function buildSourceAtlasSeedExtensions(params: {
  publishers: Publisher[]
  sources: DataSource[]
  assets: DataAsset[]
  projects: Project[]
  teams: Team[]
  simulationNow: string
}): SourceAtlasSeedExtensions {
  const { publishers, sources, assets, projects, simulationNow } = params

  const pubDetails: Record<string, Partial<PublisherExtendedMeta>> = {
    'pub-01': {
      originalName: 'Industrial Statistics & Information Center',
      shortName: 'مرکز آمار صنعتی',
      acronyms: ['ISIC-IR', 'SCI'],
      alternateNames: ['مرکز اطلاعات صنعت', 'دبیرخانه آمار بنگاه‌ها'],
      publisherType: 'national_stat',
      establishmentCountry: 'ایران',
      operatingScope: 'ملی و استانی',
      subjectAreas: ['صنعت و معدن', 'اقتصاد'],
      publicContact: 'info@industry-stats.example.invalid',
      responsibleUserId: 'usr-08',
    },
    'pub-02': {
      originalName: 'National Energy & Power Portal',
      shortName: 'پورتال انرژی',
      acronyms: ['NEPP', 'GPPD'],
      alternateNames: ['سامانه نیروگاه‌ها', 'مرجع تولید برق'],
      publisherType: 'ministry',
      establishmentCountry: 'ایران',
      operatingScope: 'ملی و منطقه‌ای',
      subjectAreas: ['انرژی', 'زیرساخت'],
      publicContact: 'data@energy-portal.example.invalid',
      responsibleUserId: 'usr-08',
    },
    'pub-03': {
      originalName: 'Meteorological & Climate Monitoring Org',
      shortName: 'سازمان هواشناسی',
      acronyms: ['IRMO'],
      alternateNames: ['پایش اقلیم و هوا'],
      publisherType: 'national_stat',
      establishmentCountry: 'ایران',
      operatingScope: 'ملی',
      subjectAreas: ['محیط زیست', 'کشاورزی'],
      responsibleUserId: 'usr-09',
    },
    'pub-04': {
      originalName: 'Corporate Registration & Trade Authority',
      shortName: 'ثبت شرکت‌ها',
      acronyms: ['CRTA', 'NBR'],
      alternateNames: ['اداره ثبت بنگاه‌ها'],
      publisherType: 'ministry',
      establishmentCountry: 'ایران',
      operatingScope: 'ملی',
      subjectAreas: ['اقتصاد', 'تجارت'],
      responsibleUserId: 'usr-08',
    },
    'pub-05': {
      originalName: 'Transport & Road Statistics Office',
      shortName: 'آمار حمل‌ونقل',
      acronyms: ['TRSO'],
      alternateNames: ['دفتر آمار راهداری'],
      publisherType: 'ministry',
      establishmentCountry: 'ایران',
      operatingScope: 'ملی و کریدوری',
      subjectAreas: ['حمل‌ونقل', 'لجستیک'],
      responsibleUserId: 'usr-10',
    },
    'pub-06': {
      originalName: 'Persian Media & Document Archive',
      shortName: 'آرشیو مستندات فارسی',
      acronyms: ['PMDA', 'PBAA'],
      alternateNames: ['پیکره رسانه‌ای فارسی'],
      publisherType: 'research_institute',
      establishmentCountry: 'ایران',
      operatingScope: 'ملی / بین‌المللی',
      subjectAreas: ['پژوهش و زبان', 'صوت و زبان', 'اسناد'],
      responsibleUserId: 'usr-09',
    },
    'pub-07': {
      originalName: 'International Commodities & Trade Observatory',
      shortName: 'رصدخانه کالا و تجارت',
      acronyms: ['FAOSTAT', 'COMTRADE', 'WBOD'],
      alternateNames: ['مرجع قیمت کالاهای پایه'],
      publisherType: 'international_org',
      establishmentCountry: 'بین‌المللی',
      operatingScope: 'جهانی',
      subjectAreas: ['بازار', 'تجارت', 'کشاورزی', 'اقتصاد'],
      responsibleUserId: 'usr-08',
    },
    'pub-08': {
      originalName: 'Open Geospatial & Infrastructure Repository',
      shortName: 'مخزن مکانی باز',
      acronyms: ['OSM', 'PEERINGDB'],
      alternateNames: ['لایه‌های جغرافیایی و شبکه'],
      publisherType: 'community',
      establishmentCountry: 'بین‌المللی',
      operatingScope: 'جهانی',
      subjectAreas: ['مکانی', 'مخابرات', 'زیرساخت'],
      responsibleUserId: 'usr-10',
    },
  }

  const publisherMeta: PublisherExtendedMeta[] = publishers.map((pub) => {
    const d = pubDetails[pub.id] ?? {}
    return {
      publisherId: pub.id,
      originalName: d.originalName ?? pub.name,
      shortName: d.shortName ?? pub.name,
      acronyms: d.acronyms ?? [],
      alternateNames: d.alternateNames ?? [],
      publisherType: d.publisherType ?? 'national_stat',
      establishmentCountry: d.establishmentCountry ?? 'ایران',
      operatingScope: d.operatingScope ?? 'ملی',
      description: `ناشر و مرجع اطلاعاتی فعال در حوزه ${pub.sector}.`,
      subjectAreas: d.subjectAreas ?? SECTOR_SUBJECT_MAP[pub.sector] ?? [pub.sector],
      publicContact: d.publicContact ?? null,
      relatedOrganizationRef: null,
      responsibleUserId: d.responsibleUserId ?? 'usr-08',
      researchNotes: pub.id === 'pub-07' ? 'مرجع چندبخش با دسترسی عمومی و اشتراکی (داده شبیه‌سازی‌شده).' : '',
      evidenceRefs: [`مستند معرفی ${pub.name}`],
      lifecycleStatus: 'active',
      archivedAt: null,
      createdAt: '2025-02-01T08:00:00Z',
      updatedAt: simulationNow,
    }
  })

  // Multiple platforms per publisher & multi-publisher platforms
  const publishingPlatforms: PublishingPlatform[] = [
    {
      id: 'plat-01',
      name: 'درگاه ملی آمار و داده‌های صنعتی',
      originalName: 'National Industrial Data Portal',
      platformType: 'statistical_portal',
      primaryUrl: 'https://stats-portal.example.invalid',
      publisherIds: ['pub-01', 'pub-04'],
      maintainerLabel: 'تیم فناوری اطلاعات مرکز آمار صنعتی',
      description: 'پورتال انتشار جداول آماری صنعتی و ثبت بنگاه‌ها (نمونه شبیه‌سازی‌شده).',
      languages: ['fa', 'en'],
      subjectAreas: ['صنعت و معدن', 'اقتصاد'],
      accessCharacteristics: 'جستجوی تحت وب و دانلود فایل‌های دوره‌ای',
      supportedAccessMethods: ['web_page', 'direct_file', 'bulk_archive'],
      notes: 'در فصول اوج انتشار ممکن است با تأخیر به‌روزرسانی همراه باشد.',
      lastVerifiedAt: '2026-12-05T09:00:00Z',
      archivedAt: null,
      createdAt: '2025-03-01T08:00:00Z',
      updatedAt: simulationNow,
    },
    {
      id: 'plat-02',
      name: 'پلتفرم API و داده‌های باز انرژی',
      originalName: 'Energy Open API Hub',
      platformType: 'api_platform',
      primaryUrl: 'https://api.energy-portal.example.invalid',
      publisherIds: ['pub-02'],
      maintainerLabel: 'دفتر هوشمندسازی انرژی',
      description: 'ارائه سرویس‌های ساختاریافته ظرفیت تولید و نیروگاه‌ها.',
      languages: ['fa', 'en'],
      subjectAreas: ['انرژی', 'زیرساخت'],
      accessCharacteristics: 'REST API نیازمند کلید سازمانی برای نرخ درخواست بالاتر',
      supportedAccessMethods: ['rest_api', 'bulk_archive'],
      notes: 'داده شبیه‌سازی‌شده جهت نمایش معماری پلتفرم.',
      lastVerifiedAt: '2026-12-12T09:00:00Z',
      archivedAt: null,
      createdAt: '2025-04-10T08:00:00Z',
      updatedAt: simulationNow,
    },
    {
      id: 'plat-03',
      name: 'سامانه گزارش‌ها و فایل‌های آرشیوی انرژی',
      originalName: 'Energy Reports Archive',
      platformType: 'document_repository',
      primaryUrl: 'https://reports.energy-portal.example.invalid',
      publisherIds: ['pub-02'],
      maintainerLabel: 'روابط عمومی و آرشیو انرژی',
      description: 'مخزن سالنامه‌ها و بولتن‌های PDF بخش برق و انرژی (پلتفرم دوم ناشر pub-02).',
      languages: ['fa'],
      subjectAreas: ['انرژی'],
      accessCharacteristics: 'دانلود عمومی فایل‌های PDF',
      supportedAccessMethods: ['direct_file'],
      notes: '',
      lastVerifiedAt: '2026-11-28T09:00:00Z',
      archivedAt: null,
      createdAt: '2025-05-01T08:00:00Z',
      updatedAt: simulationNow,
    },
    {
      id: 'plat-04',
      name: 'رصدخانه جهانی آمار باز (مرجع)',
      originalName: 'Global Open Data Observatory (Ref)',
      platformType: 'open_data_portal',
      primaryUrl: 'https://open-data.example.invalid',
      publisherIds: ['pub-07', 'pub-03'],
      maintainerLabel: 'کنسرسیوم داده‌های عمومی',
      description: 'بستر چندناشری برای سری‌های کشاورزی، تجارت، اقلیم و اقتصاد کلان.',
      languages: ['en', 'fa'],
      subjectAreas: ['کشاورزی', 'تجارت', 'اقتصاد', 'محیط زیست'],
      accessCharacteristics: 'REST API، دانلود فله‌ای و واسط جستجو',
      supportedAccessMethods: ['rest_api', 'bulk_archive', 'search_portal'],
      notes: 'پلتفرم مرجع چندناشری (FAOSTAT / COMTRADE / World Bank).',
      lastVerifiedAt: '2026-12-10T09:00:00Z',
      archivedAt: null,
      createdAt: '2025-02-20T08:00:00Z',
      updatedAt: simulationNow,
    },
    {
      id: 'plat-05',
      name: 'پورتال مکانی و زیرساخت باز',
      originalName: 'Open GIS & Infra Hub',
      platformType: 'gis_portal',
      primaryUrl: 'https://gis-hub.example.invalid',
      publisherIds: ['pub-08', 'pub-05'],
      maintainerLabel: 'جامعه کاربری داده‌های مکانی',
      description: 'بستر انتشار لایه‌های جغرافیایی، مرزها و گره‌های زیرساخت شبکه.',
      languages: ['en'],
      subjectAreas: ['مکانی', 'حمل‌ونقل', 'مخابرات'],
      accessCharacteristics: 'سرویس مکانی، مخزن عمومی و آرشیو دوره‌ای',
      supportedAccessMethods: ['spatial_service', 'bulk_archive', 'public_repository'],
      notes: '',
      lastVerifiedAt: '2026-12-02T09:00:00Z',
      archivedAt: null,
      createdAt: '2025-06-15T08:00:00Z',
      updatedAt: simulationNow,
    },
    {
      id: 'plat-06',
      name: 'آرشیو دیجیتال و چندرسانه‌ای فارسی',
      originalName: 'Persian Digital Media Archive',
      platformType: 'digital_archive',
      primaryUrl: 'https://archive.corpus.example.invalid',
      publisherIds: ['pub-06'],
      maintainerLabel: 'مرکز آرشیو و نگهداری رسانه',
      description: 'نگهداری مجموعه‌های صوتی، تصویری و اسناد تاریخی فارسی.',
      languages: ['fa'],
      subjectAreas: ['پژوهش و زبان', 'صوت و زبان', 'اسناد'],
      accessCharacteristics: 'نیازمند درخواست رسمی یا دسترسی سازمانی',
      supportedAccessMethods: ['manual_request', 'internal_system'],
      notes: '',
      lastVerifiedAt: '2026-11-18T09:00:00Z',
      archivedAt: null,
      createdAt: '2025-07-01T08:00:00Z',
      updatedAt: simulationNow,
    },
  ]

  const pubMap = new Map(publishers.map((p) => [p.id, p]))
  const assetsBySource = new Map<string, string[]>()
  for (const a of assets) {
    for (const sid of a.sourceIds) {
      const list = assetsBySource.get(sid) ?? []
      list.push(a.id)
      assetsBySource.set(sid, list)
    }
  }

  const sourceMeta: SourceExtendedMeta[] = []
  const sourceAccessMethods: SourceAccessMethod[] = []

  sources.forEach((src, idx) => {
    const num = idx + 1
    const pub = pubMap.get(src.publisherId)
    const ref = REFERENCE_PROFILES[src.id]
    const isDrift = src.id === 'src-drift-01'
    const isTitleOnly = src.id === 'src-41'
    const isUnknownPub = src.id === 'src-42'
    const isManualOnly = src.id === 'src-19'
    const isAuthReq = src.id === 'src-08'
    const isGapSource = src.id === 'src-05'
    const isIncompleteTemp = src.id === 'src-14'
    const isRestricted = src.id === 'src-23' || src.id === 'src-34'

    // Platform mapping: multiple sources on shared platforms; some sources intentionally have NO platform
    let platformIds: string[] = []
    if (isTitleOnly || isUnknownPub || src.id === 'src-43' || src.id === 'src-44') {
      platformIds = []
    } else if (src.publisherId === 'pub-02') {
      platformIds = num % 2 === 0 ? ['plat-02', 'plat-03'] : ['plat-02']
    } else if (src.publisherId === 'pub-01' || src.publisherId === 'pub-04') {
      platformIds = ['plat-01']
    } else if (src.publisherId === 'pub-07' || src.publisherId === 'pub-03') {
      platformIds = ['plat-04']
    } else if (src.publisherId === 'pub-08' || src.publisherId === 'pub-05') {
      platformIds = ['plat-05']
    } else if (src.publisherId === 'pub-06') {
      platformIds = ['plat-06']
    }

    const modalities: PrimaryModality[] = ref?.modalities
      ? ref.modalities
      : src.type === 'multimedia'
        ? ['audio', 'video']
        : src.type === 'report' || src.type === 'document_repository'
          ? ['document']
          : src.publisherId === 'pub-08'
            ? ['geospatial']
            : src.type === 'api_service'
              ? ['tabular', 'semi_structured']
              : src.type === 'periodic_file'
                ? ['time_series', 'tabular']
                : ['tabular']

    const researchStatus = isTitleOnly || isUnknownPub
      ? 'newly_identified'
      : num >= 36 && num <= 44
        ? 'under_investigation'
        : isDrift
          ? 'assessed'
          : num % 4 === 0
            ? 'documented'
            : num % 3 === 0
              ? 'assessed'
              : 'documented'

    const lifecycleStatus = src.status === 'discontinued' ? 'retired' : 'active'
    const technicalAccessibility = isDrift
      ? 'observed_degraded'
      : src.status === 'fetch_error'
        ? 'observed_unavailable'
        : src.status === 'identified' || isTitleOnly || isUnknownPub
          ? 'unknown'
          : 'observed_accessible'

    // Build access methods per source
    if (isTitleOnly) {
      // Scenario 1: Newly discovered title-only source with no public URL yet
    } else if (isManualOnly) {
      sourceAccessMethods.push({
        id: `am-${src.id}-1`,
        sourceId: src.id,
        displayName: 'درخواست مکاتبه‌ای رسمی از واحد آمار',
        methodType: 'manual_request',
        publicLocator: null,
        docsUrl: null,
        format: 'XLSX / PDF',
        mediaType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        compression: null,
        sizeNote: 'حدود ۱۲۰ مگابایت در هر نوبت',
        filtersNote: 'درخواست بر اساس بازه سالانه',
        paginationNote: null,
        rateLimitNote: null,
        availabilityPattern: 'تحویل در طول ۱۰ روز کاری پس از تأیید نامه',
        authRequirement: 'institutional_agreement',
        notes: 'این منبع دارای پیوند عمومی دانلود نیست و فقط با درخواست دستی ارائه می‌شود.',
        isPreferred: true,
        isSensitiveInternalLocation: false,
        lastVerifiedAt: '2026-11-12T09:00:00Z',
        verificationEvidence: 'سابقه مکاتبه داخلی شماره ۱۴۰۵/۸۱۲ (شبیه‌سازی‌شده)',
      })
    } else {
      const primaryType: SourceAccessMethodType =
        src.type === 'api_service'
          ? 'rest_api'
          : src.type === 'database'
            ? 'database'
            : src.type === 'periodic_file'
              ? 'direct_file'
              : src.publisherId === 'pub-08'
                ? 'spatial_service'
                : 'web_page'

      sourceAccessMethods.push({
        id: `am-${src.id}-1`,
        sourceId: src.id,
        displayName:
          primaryType === 'rest_api'
            ? 'سرویس REST API رسمی'
            : primaryType === 'spatial_service'
              ? 'سرویس لایه‌های مکانی'
              : primaryType === 'direct_file'
                ? 'فایل دانلود دوره‌ای (CSV / XLSX)'
                : 'صفحه انتشار عمومی منبع',
        methodType: primaryType,
        publicLocator: src.endpointUrl,
        docsUrl: `https://docs.example.invalid/${src.id}`,
        format:
          primaryType === 'spatial_service'
            ? 'GeoJSON / GeoPackage'
            : modalities.includes('audio')
              ? 'WAV / FLAC'
              : modalities.includes('document')
                ? 'PDF'
                : 'CSV / JSON',
        mediaType: null,
        compression: src.id === 'src-01' ? 'gzip' : null,
        sizeNote: src.id === 'src-01' ? '۴۸ مگابایت فشرده' : null,
        filtersNote: primaryType === 'rest_api' ? 'فیلتر بر اساس سال، منطقه و نوع' : null,
        paginationNote: primaryType === 'rest_api' ? 'حداکثر ۵۰۰ ردیف در هر صفحه' : null,
        rateLimitNote: isAuthReq ? '۶۰ درخواست در دقیقه با کلید سازمانی' : null,
        availabilityPattern: src.updateCadence,
        authRequirement: isAuthReq ? 'api_key_org' : num % 7 === 0 ? 'registration' : 'none',
        notes: isAuthReq ? 'کلید دسترسی در خزانه زیرساخت نگهداری می‌شود؛ هرگز در اطلس ذخیره نمی‌شود.' : '',
        isPreferred: true,
        isSensitiveInternalLocation: isRestricted,
        lastVerifiedAt: src.lastFetchedAt ? '2026-12-10T09:00:00Z' : null,
        verificationEvidence: src.lastFetchedAt ? 'بررسی شبیه‌سازی‌شده تیم گردآوری' : null,
      })

      // Add multiple distributions for showcase sources (Scenario 5)
      if (src.id === 'src-01' || src.id === 'src-03' || src.id === 'src-04' || src.id === 'src-05') {
        sourceAccessMethods.push({
          id: `am-${src.id}-2`,
          sourceId: src.id,
          displayName: 'آرشیو فله‌ای دوره‌ای (CSV ZIP)',
          methodType: 'bulk_archive',
          publicLocator: `https://archive.example.invalid/${src.id}/bulk-latest.zip`,
          docsUrl: null,
          format: 'CSV',
          mediaType: 'text/csv',
          compression: 'zip',
          sizeNote: '۳۲۰ مگابایت',
          filtersNote: 'کامل (بدون فیلتر)',
          paginationNote: null,
          rateLimitNote: null,
          availabilityPattern: 'ماهانه',
          authRequirement: 'none',
          notes: 'مناسب برای دریافت اولیه کل تاریخچه.',
          isPreferred: false,
          isSensitiveInternalLocation: false,
          lastVerifiedAt: '2026-12-01T09:00:00Z',
          verificationEvidence: null,
        })
        sourceAccessMethods.push({
          id: `am-${src.id}-3`,
          sourceId: src.id,
          displayName: 'درگاه جستجوی تعاملی تحت وب',
          methodType: 'search_portal',
          publicLocator: `https://portal.example.invalid/${src.id}/explorer`,
          docsUrl: null,
          format: 'HTML',
          mediaType: 'text/html',
          compression: null,
          sizeNote: null,
          filtersNote: 'جستجو بر اساس شناسه، سال و موضوع',
          paginationNote: null,
          rateLimitNote: null,
          availabilityPattern: 'دائمی',
          authRequirement: 'none',
          notes: 'مناسب برای بررسی دستی نمونه داده‌ها.',
          isPreferred: false,
          isSensitiveInternalLocation: false,
          lastVerifiedAt: null,
          verificationEvidence: null,
        })
      }
    }

    const temporalIntervals = isTitleOnly
      ? []
      : isIncompleteTemp
        ? [
            {
              id: `ti-${src.id}-1`,
              label: 'دوره ناقص شناسایی‌شده',
              startRaw: '1401',
              endRaw: null,
              startNorm: '2022-03-21',
              endNorm: null,
              precision: 'year' as const,
              isOpenEnded: true,
              calendar: 'jalali' as const,
              notes: 'تاریخ پایان و پوشش سال‌های قبل هنوز تأیید نشده است.',
            },
          ]
        : [
            {
              id: `ti-${src.id}-1`,
              label: src.id === 'src-01' ? 'داده تاریخی نیروگاه‌ها' : 'پوشش اصلی اعلام‌شده',
              startRaw: num % 2 === 0 ? '2016' : '1395',
              endRaw: isDrift ? '2026-12' : '2026',
              startNorm: '2016-03-20',
              endNorm: isDrift ? '2026-12-20' : '2026-12-31',
              precision: (isDrift ? 'month' : 'year') as 'year' | 'month',
              isOpenEnded: !isDrift,
              calendar: (num % 2 === 0 ? 'gregorian' : 'jalali') as 'jalali' | 'gregorian',
              notes: 'دقت سالانه در منبع اصلی حفظ شده و به تاریخ مصنوعی ۱ ژانویه تبدیل نمی‌شود.',
            },
          ]

    const declaredStructure: SourceExtendedMeta['declaredStructure'] = isTitleOnly
      ? null
      : modalities.includes('geospatial') && src.id !== 'src-01'
        ? {
            modalityKind: 'geospatial',
            fields: [],
            spatialRepresentation: 'Vector (Polygon / Line / Point)',
            crs: 'EPSG:4326 (WGS 84)',
            geometryType: 'MultiPolygon / Point',
            spatialResolution: 'مقیاس منطقه‌ای / شهری',
          }
        : modalities.includes('audio')
          ? {
              modalityKind: 'audio_video',
              fields: [],
              mediaLanguages: ['fa'],
              mediaDurationNote: 'بازه ۲ تا ۴۵ دقیقه در هر فایل',
              samplingNote: '۱۶ تا ۴۴.۱ کیلوهرتز (اعلام‌شده توسط منبع)',
            }
          : modalities.includes('document') && !modalities.includes('tabular')
            ? {
                modalityKind: 'document',
                fields: [],
                documentCategories: ['گزارش رسمی', 'سالنامه آماری'],
                documentTypes: ['PDF متنی', 'PDF اسکن‌شده'],
                fileFormats: ['PDF'],
                extractionNotes: 'برخی نسخه‌های قدیمی نیازمند OCR فارسی هستند.',
              }
            : {
                modalityKind: 'tabular',
                fields: [
                  {
                    id: `fld-${src.id}-1`,
                    collectionName: src.id === 'src-01' ? 'power_plants' : 'main_records',
                    originalName: src.id === 'src-01' ? 'plant_id' : 'record_id',
                    persianLabel: 'شناسه رکورد',
                    description: 'شناسه یکتای اعلام‌شده در منبع اصلی.',
                    dataType: 'string',
                    unit: null,
                    classificationSystem: null,
                    syntheticExample: src.id === 'src-01' ? 'IR-PWR-0104' : 'REC-00248',
                    nullable: false,
                    relatedVariable: ref?.variables?.[0] ?? null,
                    origin: 'source_declared',
                  },
                  {
                    id: `fld-${src.id}-2`,
                    collectionName: src.id === 'src-01' ? 'power_plants' : 'main_records',
                    originalName: src.id === 'src-01' ? 'capacity_mw' : isDrift ? 'unit_price_v2' : 'metric_value',
                    persianLabel: src.id === 'src-01' ? 'ظرفیت اسمی' : isDrift ? 'قیمت واحد (تغییر نام یافته)' : 'مقدار شاخص',
                    description: isDrift ? 'قبلاً با نام unit_price منتشر می‌شد.' : 'مقدار اصلی اندازه‌گیری‌شده در منبع.',
                    dataType: 'decimal',
                    unit: src.id === 'src-01' ? 'MW' : 'unit',
                    classificationSystem: ref?.classificationSystems?.[0] ?? null,
                    syntheticExample: src.id === 'src-01' ? '450.0' : '1284.5',
                    nullable: true,
                    relatedVariable: ref?.variables?.[1] ?? null,
                    origin: 'source_declared',
                  },
                  {
                    id: `fld-${src.id}-3`,
                    collectionName: src.id === 'src-01' ? 'power_plants' : 'main_records',
                    originalName: 'reference_period',
                    persianLabel: 'دوره مرجع داده',
                    description: 'زمانی که مشاهده داده مربوط به آن است (متفاوت از تاریخ انتشار).',
                    dataType: 'period',
                    unit: null,
                    classificationSystem: null,
                    syntheticExample: '1404',
                    nullable: false,
                    relatedVariable: 'reference_period',
                    origin: 'source_declared',
                  },
                ],
              }

    sourceMeta.push({
      sourceId: src.id,
      code: isDrift ? 'SRC-DRIFT' : `SRC-${String(num).padStart(3, '0')}`,
      originalTitle: ref?.originalTitle ?? (isTitleOnly ? null : `Source Reference ${num}`),
      alternateTitles: ref?.alternateTitles ?? [],
      acronym: ref?.acronym ?? null,
      externalIds: ref ? [`REF:${ref.acronym}`] : [],
      originalLanguage: num % 3 === 0 ? 'en' : 'fa',
      availableLanguages: num % 3 === 0 ? ['en'] : ['fa', 'en'],
      platformIds,
      publisherRoles: isUnknownPub
        ? []
        : isDrift
          ? [
              { publisherId: src.publisherId, role: 'producer' },
              { publisherId: 'pub-07', role: 'distributor', note: 'بازنشر هفتگی از طریق سرویس واسط' },
            ]
          : [{ publisherId: src.publisherId, role: 'publisher' }, { publisherId: src.publisherId, role: 'producer' }],
      publisherUnknown: isUnknownPub,
      subjects: ref?.subjects ?? SECTOR_SUBJECT_MAP[pub?.sector ?? ''] ?? ['اقتصاد'],
      keywords: ref?.keywords ?? [pub?.sector ?? 'داده', src.type],
      modalities,
      entityTypes: ref?.observationUnit ? [ref.observationUnit] : ['رکورد مرجع'],
      indicators: ref?.indicators ?? [],
      variables: ref?.variables ?? [],
      measures: ref?.indicators?.slice(0, 2) ?? [],
      dimensions: ['زمان', 'منطقه جغرافیایی'],
      observationUnit: ref?.observationUnit ?? null,
      classificationSystems: ref?.classificationSystems ?? [],
      methodologySummary: isTitleOnly
        ? null
        : 'روش‌شناسی بر اساس مستندات عمومی اعلام‌شده توسط ناشر ثبت شده است (داده شبیه‌سازی‌شده).',
      knownLimitations: isDrift
        ? 'تغییر ساختار اخیر در فیلد قیمت واحد و حذف ستون کد ارز نیازمند بازنگری است.'
        : isGapSource
          ? 'در بازه ۲۰۲۰ تا ۲۰۲۱ به دلیل تغییر دستورالعمل گزارش‌دهی، خلأ تاریخی وجود دارد.'
          : isManualOnly
            ? 'دسترسی خودکار وجود ندارد؛ هر نوبت نیازمند مکاتبه اداری است.'
            : null,
      referenceDocuments: isTitleOnly
        ? []
        : [{ title: 'راهنمای روش‌شناسی و فراداده منبع', url: `https://docs.example.invalid/${src.id}/guide`, note: 'مرجع مصنوعی جهت پیش‌نمایش' }],
      geoScope: {
        level: ref?.geoAreas?.[0]?.level ?? 'country',
        areas: isTitleOnly
          ? []
          : ref?.geoAreas ?? (num % 5 === 0 ? [{ label: 'ایران', level: 'country' }, { label: 'آسیای میانه', level: 'region' }] : [{ label: 'ایران', level: 'country' }]),
        granularityLabel: ref?.granularity ?? (isTitleOnly ? 'نامشخص' : 'کشوری / استانی'),
        platformLocationNote: num % 4 === 0 ? 'سرور اصلی خارج از کشور (متمایز از پوشش جغرافیایی داده)' : null,
        note: null,
      },
      temporalCoverage: {
        intervals: temporalIntervals,
        knownGaps: isGapSource
          ? [{ label: 'وقفه ۱۴۰۰–۱۳۹۹ (۲۰۲۰–۲۰۲۱)', startNorm: '2020-01-01', endNorm: '2021-12-31', reason: 'توقف موقت انتشار در دوره بازنگری شاخص' }]
          : [],
        frequency: isTitleOnly ? 'نامشخص' : src.updateCadence,
        publicationDelayNote: isTitleOnly ? null : 'حدود ۲ تا ۶ هفته پس از پایان دوره مشاهده',
        observationDateNote: isTitleOnly ? null : 'داده مربوط به دوره مرجع (سال/ماه مشاهده) است.',
        publicationDateNote: isTitleOnly ? null : 'تاریخ انتشار آخرین نوبت: ۱۴۰۵/۰۹/۱۵ (شبیه‌سازی‌شده).',
        retrievalDateNote: src.lastFetchedAt ? `آخرین بازیابی شبیه‌سازی‌شده: ${src.lastFetchedAt.slice(0, 10)}` : 'هنوز بازیابی نشده است.',
        calendar: num % 2 === 0 ? 'gregorian' : 'jalali',
        status: isTitleOnly ? 'unknown' : isIncompleteTemp || isGapSource ? 'partial' : 'known',
      },
      offerings: (ref?.offerings ?? []).map((o, oi) => ({
        id: `off-${src.id}-${oi + 1}`,
        title: o.title,
        code: o.code,
        description: o.description,
        modality: o.modality,
        temporalNote: 'مطابق پوشش اصلی منبع',
      })),
      declaredStructure,
      reusePolicy: {
        originCategory: isRestricted
          ? 'internal_record'
          : isAuthReq
            ? 'institutional_portal'
            : src.acquisitionCostNote.includes('اشتراک')
              ? 'commercial_subscription'
              : 'public_open',
        agreementRef: isAuthReq ? 'AGR-1404-019' : null,
        reuseStatus: isTitleOnly
          ? 'unassessed'
          : isRestricted
            ? 'restricted_project'
            : src.acquisitionCostNote.includes('اشتراک')
              ? 'requires_approval'
              : 'allowed_internal',
        canShareInternally: isTitleOnly ? null : true,
        canRedistributePublicly: isTitleOnly ? null : isRestricted ? false : src.acquisitionCostNote.includes('اشتراک') ? false : null,
        ownershipNote: 'مالکیت و مجوز بازنشر مستقل از دسترسی فنی است.',
        licenseRef: src.acquisitionCostNote.includes('اشتراک') ? 'توافق‌نامه اشتراک سازمانی' : null,
        exceptions: null,
        internalRestrictions: isRestricted ? 'محدود به تیم‌های داخلی مجاز؛ نمایش برای کارفرما ممنوع.' : null,
      },
      researchStatus,
      lifecycleStatus,
      technicalAccessibility,
      accessibilityEvidenceNote: isDrift
        ? 'خطای تطبیق ساختار در بررسی شبیه‌سازی‌شده ۱۴۰۵/۰۹/۲۵.'
        : src.lastFetchedAt
          ? 'شاهد شبیه‌سازی‌شده در آخرین نوبت گردآوری.'
          : 'هنوز شاهد دسترسی فنی ثبت نشده است.',
      internalRestricted: isRestricted,
      qualityConcernNote: isDrift
        ? 'تغییر نام فیلد قیمت واحد و حذف کد ارز — نیازمند بررسی تیم مهندسی و کیفیت.'
        : null,
      provisionalTitleFromHost: false,
      researcherUserId: num % 3 === 0 ? 'usr-09' : num % 2 === 0 ? 'usr-08' : 'usr-10',
      maintainerUserId: 'usr-08',
      evaluatorUserId: 'usr-12',
      acquisitionSpecialistUserId: 'usr-11',
      responsibleTeamId: 'team-acq',
      evidenceRefs: isTitleOnly ? [] : [`یادداشت پژوهش اولیه ${src.id}`],
      createdByUserId: 'usr-08',
      updatedByUserId: 'usr-08',
      lastVerifiedByUserId: src.lastFetchedAt ? 'usr-09' : null,
      lastVerifiedAt: src.lastFetchedAt ? '2026-12-10T09:00:00Z' : null,
      updatedAt: simulationNow,
      archivedAt: null,
    })
  })

  // Ensure exact scenario 1 (title-only) and scenario 2 (URL, unknown publisher) have clean canonical names
  const s41 = sources.find((s) => s.id === 'src-41')
  if (s41) {
    s41.name = 'گزارش تازه شناسایی‌شده ظرفیت انبارهای سردخانه‌ای'
    s41.description = ''
    s41.endpointUrl = ''
    s41.lastFetchedAt = null
    const m41 = sourceMeta.find((m) => m.sourceId === 'src-41')
    if (m41) m41.subjects = ['کشاورزی']
  }
  const s42 = sources.find((s) => s.id === 'src-42')
  if (s42) {
    s42.name = 'اطلاعات اولیه بنادر تجاری (ناشر نامشخص)'
    s42.endpointUrl = 'https://ports-ref.example.invalid/data'
    s42.lastFetchedAt = null
  }

  // Ensure multiple assets reference src-01 and multiple sources contribute to asset-01
  const src01Assets = assetsBySource.get('src-01') ?? []
  if (src01Assets.length < 2 && assets.length >= 3) {
    for (const extra of assets.slice(0, 3)) {
      if (!extra.sourceIds.includes('src-01')) extra.sourceIds.push('src-01')
    }
  }
  if (assets[0] && !assets[0].sourceIds.includes('src-03')) {
    assets[0].sourceIds.push('src-03')
  }
  // Ensure src-01 is linked across multiple projects
  for (const p of projects.slice(0, 3)) {
    if (!p.sourceIds.includes('src-01')) p.sourceIds.push('src-01')
  }

  const sourceCollections: SourceCollection[] = [
    {
      id: 'col-energy',
      name: 'منابع انرژی ایران',
      description: 'مجموعه منابع مرجع نیروگاه‌ها، تولید برق و مصرف انرژی صنعتی.',
      scope: 'org',
      ownerUserId: 'usr-08',
      sourceIds: ['src-01', 'src-10', 'src-02'].filter((id) => sources.some((s) => s.id === id)),
      isBookmarked: true,
      archivedAt: null,
      createdAt: '2026-08-12T08:00:00Z',
      updatedAt: simulationNow,
    },
    {
      id: 'col-trade',
      name: 'منابع تجارت جهانی',
      description: 'داده‌های گمرکی، کشاورزی بین‌المللی و قیمت کالاهای پایه.',
      scope: 'org',
      ownerUserId: 'usr-08',
      sourceIds: ['src-03', 'src-04', 'src-05', 'src-06', 'src-11', 'src-14'].filter((id) => sources.some((s) => s.id === id)),
      isBookmarked: false,
      archivedAt: null,
      createdAt: '2026-09-04T08:00:00Z',
      updatedAt: simulationNow,
    },
    {
      id: 'col-geo',
      name: 'منابع داده‌های مکانی',
      description: 'لایه‌های جغرافیایی، مرزهای اداری و زیرساخت‌های مکانی.',
      scope: 'org',
      ownerUserId: 'usr-10',
      sourceIds: ['src-01', 'src-07', 'src-08', 'src-12'].filter((id) => sources.some((s) => s.id === id)),
      isBookmarked: false,
      archivedAt: null,
      createdAt: '2026-09-20T08:00:00Z',
      updatedAt: simulationNow,
    },
    {
      id: 'col-review',
      name: 'منابع نیازمند بررسی',
      description: 'منابع تازه شناسایی‌شده، با تغییر ساختار یا دارای خلأ پوششی.',
      scope: 'personal',
      ownerUserId: 'usr-08',
      sourceIds: ['src-drift-01', 'src-05', 'src-14', 'src-41', 'src-42'].filter((id) => sources.some((s) => s.id === id)),
      isBookmarked: true,
      archivedAt: null,
      createdAt: '2026-11-15T08:00:00Z',
      updatedAt: simulationNow,
    },
    {
      id: 'col-audio',
      name: 'منابع صوتی فارسی',
      description: 'پیکره‌های گفتاری و آرشیوهای صوتی مناسب پژوهش زبان فارسی.',
      scope: 'org',
      ownerUserId: 'usr-09',
      sourceIds: ['src-09'].filter((id) => sources.some((s) => s.id === id)),
      isBookmarked: false,
      archivedAt: null,
      createdAt: '2026-10-10T08:00:00Z',
      updatedAt: simulationNow,
    },
  ]

  const sourceSavedViews: SourceSavedView[] = [
    {
      id: 'sv-energy-api',
      name: 'منابع API و انرژی',
      ownerUserId: 'usr-08',
      scope: 'org',
      params: { subject: 'انرژی', access: 'rest_api' },
      viewMode: 'editorial',
      createdAt: '2026-11-01T08:00:00Z',
    },
    {
      id: 'sv-needs-review',
      name: 'نیازمند بررسی و تازه‌ثبت‌شده',
      ownerUserId: 'usr-08',
      scope: 'personal',
      params: { research: 'under_investigation' },
      viewMode: 'table',
      createdAt: '2026-11-22T08:00:00Z',
    },
  ]

  const sourceEvents: SourceEventRecord[] = [
    {
      id: 'sev-01',
      sourceId: 'src-01',
      publisherId: 'pub-02',
      actorId: 'usr-08',
      action: 'source.verified',
      summary: 'اطلاعات پوشش نیروگاه‌ها و روش دسترسی REST API بازبینی شد.',
      createdAt: '2026-12-10T09:00:00Z',
    },
    {
      id: 'sev-02',
      sourceId: 'src-drift-01',
      publisherId: 'pub-07',
      actorId: 'usr-12',
      action: 'source.schema_drift_noted',
      summary: 'تغییر نام فیلد قیمت واحد و حذف ستون کد ارز ثبت شد.',
      previousValue: 'unit_price',
      newValue: 'unit_price_v2',
      createdAt: '2026-12-16T11:30:00Z',
    },
    {
      id: 'sev-03',
      sourceId: 'src-41',
      publisherId: 'pub-01',
      actorId: 'usr-09',
      action: 'source.quick_captured',
      summary: 'منبع جدید به‌صورت ثبت سریع (فقط عنوان) جهت بررسی بعدی افزوده شد.',
      createdAt: '2026-12-18T14:15:00Z',
    },
    {
      id: 'sev-04',
      sourceId: 'src-05',
      publisherId: 'pub-07',
      actorId: 'usr-08',
      action: 'source.gap_documented',
      summary: 'خلأ تاریخی ۱۴۰۰–۱۳۹۹ (۲۰۲۰–۲۰۲۱) در پوشش زمانی ثبت شد.',
      createdAt: '2026-11-29T10:00:00Z',
    },
  ]

  const extraCollaborationEntries: CollaborationEntry[] = [
    {
      id: 'col-src-01-1',
      entityKind: 'source',
      entityId: 'src-01',
      parentId: null,
      kind: 'comment',
      audience: 'internal',
      customerOrgId: null,
      authorId: 'usr-08',
      authorName: 'سارا رحیمی',
      body: 'یادداشت پژوهشی داخلی: نسخه آرشیو فله‌ای برای بارگذاری اولیه کامل‌تر از API است و فیلد ظرفیت اسمی با دارایی مرجع انرژی سازگار است.',
      mentionedUserIds: ['usr-12'],
      decisionId: null,
      editedAt: null,
      resolvedAt: null,
      resolvedByUserId: null,
      createdAt: '2026-12-11T10:20:00Z',
    },
    {
      id: 'col-src-drift-1',
      entityKind: 'source',
      entityId: 'src-drift-01',
      parentId: null,
      kind: 'question',
      audience: 'internal',
      customerOrgId: null,
      authorId: 'usr-12',
      authorName: 'مازیار خسروی',
      body: 'آیا تغییر نام unit_price به unit_price_v2 در گزارش‌های ناشر هم اعلام شده است؟ لطفاً قبل از برنامه‌ریزی دریافت جدید بررسی شود.',
      mentionedUserIds: ['usr-05'],
      decisionId: null,
      editedAt: null,
      resolvedAt: null,
      resolvedByUserId: null,
      createdAt: '2026-12-16T12:00:00Z',
    },
  ]

  return {
    publisherMeta,
    publishingPlatforms,
    sourceMeta,
    sourceAccessMethods,
    sourceCollections,
    sourceSavedViews,
    sourceEvents,
    extraCollaborationEntries,
  }
}
