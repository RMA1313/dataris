# 07 — Target Information Architecture

Target navigation is **context-aware, permission-aware, and role-aware**. Not all items appear simultaneously to every user.

## Internal Organization Shell (Target for FP-02+)

- **خانه (Home):** نمای شخصی، کارتابل من، تقویم، ذخیره‌شده‌ها
- **کسب‌وکار (Business):** کارفرمایان، درخواست‌ها، فرصت‌ها، توافقات و تعهدات
- **پروژه‌ها (Projects):** همه پروژه‌ها، فعالیت‌ها، برنامه زمانی، نقاط عطف، تحویل‌ها
- **برنامه‌ریزی داده (Data Planning):** نیازمندی‌های اطلاعاتی، نقشه پوشش، شکاف‌های اطلاعاتی، برنامه تأمین
- **دارایی‌های داده (Data Assets):** کاتالوگ داده، اطلس منابع، ناشران، محصولات داده‌ای، مجموعه‌های منتخب
- **مهندسی داده (Data Engineering):** گردآوری، کارگاه داده، جریان‌های پردازش، زمان‌بندی‌ها، عملیات و اجراها
- **حاکمیت داده (Data Governance):** کیفیت داده، مغایرت‌ها، واژه‌نامه، عناصر داده، داده‌های مرجع، تبار داده، سیاست‌ها
- **گزارش‌ها (Reports):** نمای مدیریتی، عملکرد پروژه‌ها، سرمایه‌های داده‌ای، عملکرد تیم‌ها، گزارش‌های کارفرما
- **مدیریت (Administration):** سازمان و تیم‌ها، اعضا و دسترسی‌ها، فضاهای کاری، زیرساخت و ذخیره‌سازی، سلامت سامانه، ممیزی، تنظیمات

## Internal Project Context (Target)
نمای کلی · نیازمندی‌ها · فعالیت‌ها · برنامه زمانی · داده‌ها · منابع · کیفیت · تحویل‌ها · مکاتبات · اعضا · تنظیمات

## Customer Portal (Independent Experience — Target for FP-15)
خانه · درخواست‌ها · پروژه‌ها · کارتابل · مکاتبات · محصولات و تحویل‌ها · گزارش‌ها · تنظیمات سازمان *(only with authority)*

Customer navigation is **never** a disabled copy of the internal navigation.

## Current Implemented Shell (Preserved in FP-01)
3-tier shell in `apps/web/src/shared/layout/AppShell.tsx`: System (`Home`, `Workspaces`, `Administration`) → Workspace switcher → Project lifecycle (`Overview`, `Catalog`, `Acquisition`, `Processing`, `Quality`, `Products`, `Operations`, `Storage`).
Final navigation overhaul belongs to **FP-02**.
