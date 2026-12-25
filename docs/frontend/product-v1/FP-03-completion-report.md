# گزارش تکمیل FP-03 — سازمان، فضاهای کاری، اعضا، تیم‌ها، مسئولیت‌ها و ظرفیت

**تاریخ:** 2026-12-24  
**بسته کاری:** FP-03 (توسعه فرانت‌اند در `apps/web` + مستندات `docs/frontend/product-v1/`)  
**وضعیت:** کامل در محدوده فرانت‌اند و Preview Mode (توقف پیش از FP-04)

## ۱. خلاصه اجرا

تمام ۱۲ زیرتسک FP-03 (`FP-03.01` تا `FP-03.12`) بدون تغییر بک‌اند، قرارداد رسمی OpenAPI، پایگاه‌داده، احراز هویت، CSRF، وابستگی‌ها یا صفحه خانه تأییدشده (`StatusPage.tsx`) پیاده‌سازی و راستی‌آزمایی شدند:

- **دامنه و موتور شبیه‌سازی (`src/preview/` + `mock-api-org.ts`):**
  - تعریف قراردادهای `organizationTypes.ts` و بازصادرات روی `SimulationWorld` (`types.ts`) با ۱۳ مجموعه داده جدید: `orgProfile`، `orgUnits` (۷ واحد)، `workspaceMeta`، `teamMeta`، `personProfiles`، `skills` (۳۰ تخصص در ۵ دسته)، `personSkills`، `dataResponsibilities` (۷ نوع مسئولیت)، `roleDefinitions` (۹ نقش)، `roleAssignments`، `invitations` (`pending`/`expired`/`accepted`)، `unavailableBlocks`، و `capacityAllocations` (شامل موارد لغوشده و برآورد نامشخص).
  - اتصال قطعی `buildOrganizationSeedExtensions` به `createSeedWorld()` با حفظ دقیق شمارش پایه FP-01 (`1/30/6/5/12/80/45/25/240/18` و ۲ فضای کاری داخلی).
  - گسترش `validateSimulationWorld` در `integrity.ts` برای یکتایی شناسه‌ها، نبود چرخه در سلسله‌مراتب واحدها و خطوط گزارش‌دهی، و ارجاعات تخصص/مسئولیت/نقش.
  - پیاده‌سازی کامل ۱۰ گروه منبع API شبیه‌سازی‌شده تحت `/api/v1/_preview/org/*` و `PATCH / archive / restore` فضاهای کاری در `mock-api.ts`.
- **ناوبری و پوسته:**
  - افزودن مقصد `organization` به `NAV_DESTINATIONS` (`registry.ts`) فقط برای کاربران داخلی با کلید میانبر `G O`، breadcrumb، و ثبت تمام ۱۰ مسیر lazy در `router.tsx`.
  - پیاده‌سازی `OrganizationLayout.tsx` با نمایش `PermissionDeniedState` برای مخاطب خارجی (`E07`) و `UnavailableState` صادقانه در Connected Mode.
  - گیت کامل آدرس‌های `/_preview/org/*` پشت `IS_PREVIEW_BUILD = typeof __DATARIS_PREVIEW_MODE__ !== 'undefined' && __DATARIS_PREVIEW_MODE__ === true` جهت حذف کامل در `apps/web/dist`.
- **صفحات و قابلیت‌های UI (`src/features/organization/`):**
  - `OrganizationOverviewPage` (`/organization`): نمای تحریریه‌ای، مشخصات سازمان، تقویم کاری و تعطیلات، شاخص‌ها، استثناهای زنده، رویدادهای اخیر، ویرایش سازمان و دعوت عضو.
  - تقویت حداقلی `WorkspacePages.tsx` فقط در Preview Mode: نمایش مالک و پروژه‌های فعال، نمایش وابستگی‌ها، هشدار بایگانی با پروژه فعال و امکان بازیابی فضای کاری بایگانی‌شده.
  - `PeopleDirectoryPage` (`/organization/people`): جستجوی چندواژه‌ای فارسی، فیلترهای پایدار در URL، مرتب‌سازی، انتقال گروهی بین تیم‌ها، `InspectorPanel` و تب مجزای مخاطبان بیرونی.
  - `PersonProfilePage` (`/organization/people/:personId`): تب‌های نمای کلی، وظایف، پروژه‌ها، تخصص‌ها، مسئولیت‌ها، دسترسی و تاریخچه + انتقال، جادوگر خروج ۴مرحله‌ای و فعال‌سازی مجدد بدون بازگرداندن خودکار نقش‌ها.
  - `TeamsPage` و `TeamDetailPage` (`/organization/teams`, `/organization/teams/:teamId`): شبکه غیرجدولی ترکیب تیم، فیلتر واحد/فراواحدی، ایجاد تیم، مدیریت اعضا (با محافظت از سرپرست)، پروژه‌ها، تخصص‌ها و بایگانی.
  - `OrgStructurePage` (`/organization/structure`): نمودار تعاملی SVG با باز/بسته کردن گره‌ها، بزرگ‌نمایی/جابه‌جایی/بازنشانی، جستجو، `InspectorPanel` و نمای درختی دسترس‌پذیر (`role="tree"`).
  - `SkillsMatrixPage` (`/organization/skills`): کاتالوگ دسته‌بندی‌شده و ماتریس سطح تسلط ترتیبی (بدون نمره عددی) با فیلتر تیم و ظرفیت آزاد.
  - `AccessManagementPage` (`/organization/access`): ماتریس مجوزهای نقش، مقایسه دوتایی نقش‌ها، توضیح دسترسی مؤثر (`direct`/`team_inherited`/`workspace_inherited`)، لغو نقش (با محافظت از آخرین مدیر سازمان) و مدیریت دعوت‌ها.
  - `CapacityPage` (`/organization/capacity`): خط زمان با ستون چسبان، افق ۷/۱۴/۲۸ روزه، نمایش روزهای غیرکاری و خط امروز، تراشه‌های اضافه‌بار/مرخصی/برآورد نامشخص و دیالوگ ایجاد/ویرایش تخصیص.
  - `ResponsibilitiesPage` (`/organization/responsibilities`): ۷ نوع مسئولیت با تب‌های همه/بدون متولی/رو به انقضا/غیرفعال و دیالوگ‌های واگذاری و انتقال.
- **بومی‌سازی و استایل:** تکمیل کلیدهای دو‌زبانه EN/FA در `i18n.ts` و افزودن استایل‌های RTL/LTR و روشن/تیره در `styles.css`.

## ۲. نتایج راستی‌آزمایی خودکار

| بررسی | نتیجه | جزئیات |
|---|---|---|
| `npm run typecheck --workspace=apps/web` | **PASS** | `tsc -b` بدون خطا (کد خروج 0) |
| `npm run lint --workspace=apps/web` | **PASS** | ESLint بدون خطا |
| `npm run test --workspace=apps/web` | **PASS** | **22/22** فایل تست، **97/97** تست موفق (شامل ۱۱ تست `runtime-mode.test.tsx`، ۶ تست `organization.test.ts` و ۶ تست `fp03.test.tsx`) |
| `npm run build --workspace=apps/web` | **PASS** | `dist/assets/index-XC7eA5wt.js`: **815.56 kB** (gzip `244.53 kB`)؛ `dist/assets/index-DQxHz91N.css`: **105.45 kB** (gzip `18.53 kB`) |
| مقایسه حجم با FP-02 (`786.42 kB` JS / `83.65 kB` CSS) | **ثبت شد** | JS: `+29.14 kB` (`+8.51 kB` gzip) عمدتاً ناشی از کلیدهای دو‌زبانه و ثبت مسیرها؛ CSS: `+21.80 kB` (`+3.33 kB` gzip). صفحات FP-03 به‌صورت lazy جدا شده‌اند |
| ممیزی نشت Preview در `apps/web/dist` | **PASS (0 مورد)** | صفر تطابق برای `src/preview\|PreviewControlPopover\|CustomerPreviewView\|_preview/\|سازمان داده‌پژوهی\|پژوهشکده توسعه صنعتی آریا\|src-drift-01\|asset-shared-01\|یادداشت داخلی` |
| ممیزی خواننده CSRF (`dataris_csrf`) | **PASS** | تنها یک خواننده در `apps/web/src/shared/api/http.ts:24` |
| ممیزی املای `داتاریس` | **PASS** | 0 مورد در کد محصول (فقط assert منفی در `preview.test.ts:102`) |
| ممیزی `<main>` تودرتو | **PASS** | 0 مورد تودرتو |
| ممیزی import زمان اجرا از `mock-api` | **PASS** | 0 مورد در کد منبع زمان اجرا |

## ۳. موارد تاییدنشده (صادقانه)

| مورد | وضعیت | دلیل |
|---|---|---|
| بازبینی بصری ۲۳ نما در مرورگر واقعی (دسکتاپ/موبایل، روشن/تیره، RTL/LTR، کنتراست، تعاملات کشیدن/بزرگ‌نمایی SVG) | **NOT VERIFIED** | نبود مرورگر/Chromium/Playwright در محیط اجرا |
| تست End-to-End با بک‌اند واقعی دیتا ریس و قرارداد زنده `/api/v1/org/*` | **NOT VERIFIED** | نبود بک‌اند زنده و API رسمی ساختار سازمانی در `openapi.json` |

## ۴. محدودیت‌های باقی‌مانده

- تمام سرویس‌های `/api/v1/_preview/org/*` پیشنهادی و فقط در Preview Mode فعال هستند؛ در Connected Mode وضعیت صادقانه «فعلاً مخصوص پیش‌نمایش» نمایش داده می‌شود.
- هشدار غیربلاک‌کننده Vite 8 درباره پسوند importهای `src/preview/` هنگام `configLoader: 'native'` باقی مانده و خارج از دامنه FP-03 دست‌نخورده نگه داشته شد.
- فایل `BACKLOG.csv` ریشه (۳۵ آیتم `DTR-*`) و قراردادهای رسمی بک‌اند بدون تغییر باقی ماندند.
