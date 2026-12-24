# 17 — Acceptance Journeys (J01–J28) & Verification Plan

| ID | Journey | Actors | Key Pkg | Data Ready (FP-01) | Domain Logic (FP-01) | Full UI Target |
|---|---|---|---|---|---|---|
| J01 | ایجاد سازمان و دعوت اعضا | R01, R14 | FP-03 | Seeded | Workspace create | FP-03 |
| J02 | تعریف مأموریت داخلی توسعه داده | R03 | FP-09 | Seeded (`proj-07`) | Create project | FP-09 |
| J03 | کشف و ثبت منبع جدید | R07 | FP-06 | Seeded (45 sources) | Selector | FP-06 |
| J04 | دریافت داده و ایجاد دارایی خام | R08 | FP-10 | Seeded | Existing UI + mock | FP-10 |
| J05 | تبدیل و پاک‌سازی داده | R09 | FP-11 | Seeded | Existing UI + mock | FP-11 |
| J06 | ارزیابی کیفیت و اصلاح مغایرت | R12 | FP-12 | Seeded (Scenario E) | Command + existing UI | FP-12 |
| J07 | ساخت محصول بدون کارفرما | R03, R09 | FP-14 | Seeded (internal products) | Existing UI + mock | FP-14 |
| J08 | ثبت درخواست جدید کارفرما | R15, R04 | FP-13 | Seeded (25 requests) | `createRequest` command | FP-13 |
| J09 | پاسخ کامل با استفاده از موجودی | R06, R04 | FP-08, FP-13 | Seeded (Scenario A) | `evaluateCoverage` | FP-08 |
| J10 | پاسخ جزئی و برنامه رفع شکاف | R06, R05 | FP-08 | Seeded (Scenario B) | Gap links | FP-08 |
| J11 | ایجاد پروژه برای تأمین داده جدید | R05 | FP-05 | Seeded | Create project command | FP-05 |
| J12 | مدیریت پروژه چندتیمی | R05 | FP-05 | Seeded (6 teams) | Multi-team refs | FP-05 |
| J13 | تغییر دامنه درخواست | R04, R16 | FP-13 | Seeded (`changeRequests`) | Contract ready | FP-13 |
| J14 | توقف و رفع مانع پروژه | R05 | FP-05 | Seeded (`proj-08` paused) | Task status guard | FP-05 |
| J15 | تحویل مرحله‌ای | R05, R16 | FP-14, FP-15 | Seeded (`proj-10`) | Delivery links | FP-14 |
| J16 | رد خروجی و تحویل اصلاحی | R16, R12 | FP-14, FP-15 | Seeded (Scenario F) | `recordAcceptance` | FP-14 |
| J17 | به‌روزرسانی دارایی قدیمی | R03, R08 | FP-08, FP-10 | Seeded (Scenario D) | Freshness calc | FP-08 |
| J18 | تغییر ساختار منبع و تحلیل اثر | R07, R09 | FP-06, FP-12 | Seeded (Scenario G) | Lineage traversal | FP-12 |
| J19 | استفاده مشترک یک دارایی در چند پروژه | R09, R10 | FP-07 | Seeded (`asset-shared-01`) | Shared asset selector | FP-07 |
| J20 | ارائه یک محصول به چند مشتری | R04, R17 | FP-14 | Seeded (multi-customer) | Product projection | FP-14 |
| J21 | شکست عملیات و تلاش مجدد | R08, R09 | FP-10, FP-11 | Seeded (`failed_operation`) | Existing UI + mock | FP-11 |
| J22 | تشخیص و مدیریت داده تکراری | R11, R12 | FP-12 | Seeded | Integrity checks | FP-12 |
| J23 | خروج عضو و انتقال مسئولیت | R02, R14 | FP-03 | Seeded (inactive user) | Handover gap noted | FP-03 |
| J24 | بایگانی دارایی و حفظ سوابق | R11 | FP-07 | Seeded (archived asset) | Archive preserved | FP-07 |
| J25 | گزارش مدیریتی دوره‌ای | R01, R02 | FP-16 | Seeded | Measurement selectors | FP-16 |
| J26 | جداسازی کامل تجربه دو کارفرما | R15, R16 | FP-15 | Seeded (Scenario H) | Allowlist projection + test | FP-15 |
| J27 | مدیریت مجموعه‌داده چندرسانه‌ای | R09, R10 | FP-07 | Seeded (12 modalities) | Specialized metadata | FP-07 |
| J28 | ارائه مستمر و انتشار دوره‌ای محصول | R05, R17 | FP-14 | Seeded (`proj-06`) | Schedule + product | FP-14 |

## Automated Verification Suites (Executed in FP-01)
- `apps/web/src/preview/preview.test.ts` — Seed integrity, exact counts, 17 personas, 7 profiles, DAG acyclicity, chronological order, 8 connected scenarios, persona switching, customer isolation, direct-ID denial, command transitions, scenario overlays, reset, and persistence validation.
- Existing suites (`18/18` files, `67/67` tests including `runtime-mode.test.tsx`, `i18n.test.ts`, `http.test.ts`, `url.test.ts`, `WorkspacePages.test.tsx`, `AppShell.test.tsx`, `StatusPage.test.tsx`).
- Build-time checks: `typecheck`, `lint`, `build`, `dist/` mock-isolation grep, CSRF single-reader check, Persian spelling check (`دیتا ریس`), CSS custom-property check, anti-slop CSS check.
