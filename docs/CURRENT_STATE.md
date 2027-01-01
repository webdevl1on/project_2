# Поточний стан project_2

## Виправлення дати початку штатки (2027-01-01)

- «Виправити реквізити версії» в `/admin/staff` переносить разом із версією дату її початкових посад і джерел чинності. Якщо дата стає ранішою, переноситься й дата створення підрозділів цих посад та їхніх батьків, коли вони створені пізніше. Призначення людей і пізніше додані посади зберігають свої дати.
- Раніше форма змінювала лише саму версію, і призначення відхилялися як «за період чинності посади». Повторне збереження форми з тією самою датою виправляє такі версії.
- Зміна потребує особистого входу адміністратора й записується в `OrgAudit`. Після неї автоматичне відкликання імпорту недоступне, бо дані вже змінено.

## Розширена штатка: ШПК, ВОС, тариф (2027-01-01)

- `Position` має необов’язкові `shpk`, `vos`, `tariff`; міграції `0012_position_details` і `0013_position_tariff_text` (тариф — текст, наприклад `5/2`). Перелік реквізитів — `POSITION_FIELDS` у [position_validator.py](../app/validators/position_validator.py).
- Поля проходять через обидва імпорти Excel, точкове виправлення, копіювання версії та відкликання квитанції. Є в таблиці посад (колонки, фільтри, сортування), у `/admin/staff`, перегляді імпорту та аварійному Excel. Preview попереджає про незаповнені значення й нерозпізнані колонки.
- Імпорт зберігає регістр `unit_short` і абревіатури в назвах посад (`БпЛА`, `ОС`); звичайні слова, як і раніше, малими літерами.
- Перевірено на SQLite та PostgreSQL 17, включно з оновленнями 0011 → 0012 → 0013 з наявною посадою і відновленням копії. На робочій базі не запускалося. У конструктор документів ці поля ще не додано.

## Виправлення формування Excel (2026-12-29)

- Причина `EMERGENCY_GENERATION_FAILED` на робочому сервері не підтверджена логами; відтворено найімовірнішу: керівні символи (`\x0b`, `\x0c`, інші C0) у старих або імпортованих текстах, які `openpyxl` відмовляється записувати. Повні копії це не зачіпає. Тепер `emergency.excel_text` замінює `\x0b`/`\x0c` на перенос рядка, а інші такі символи прибирає лише в Excel; дані БД не змінюються.
- Після оновлення сервер показав `EMERGENCY_FAILED_FileNotFoundError`. Імовірні причини на Windows: зник раніше скопійований файл накопичувального архіву (перевірка `tree.check` перед новою версією) або шлях довший за 260 символів. Тепер `file_archive` відновлює зниклий файл з незмінного джерела за тим самим шляхом, а запис без джерела вилучає з маніфесту (`restored_files`/`lost_files` у події `emergency`); змінений файл, як і раніше, зупиняє експорт. Нові шляхи документів обмежено `PATH_LIMIT=240` (вкорочуються назва документа й ПІБ теки), наявні шляхи не змінюються. До коду `EMERGENCY_FAILED_*` додається етап (`_PREPARE`, `_BOOKS`, `_PUBLISH`, `_VERIFY`).
- Після наступного оновлення Excel сформувався, але ротація старих версій упала (`EMERGENCY_RETENTION_FAILED`). Причина на сервері не підтверджена; імовірно сторонній або зайнятий файл у теці старої версії (Excel-замок `~$…`, `desktop.ini`, антивірус). `retention._remove_version` тепер пропускає таку версію без часткового видалення, решта ротується; код у журналі й панелі — `EMERGENCY_RETENTION_EXTRA_FILES` / `_LOCKED` / `_UNSAFE_PATH`, подія має `skipped`.
- Журнал і панель тепер отримують конкретний код без даних: `EMERGENCY_<код>` для відомих помилок або `EMERGENCY_FAILED_<клас винятку>` (`emergency.failure_code`).
- Перевірено: `tests/postgresql/test_security16.py` і `test_backups.py` на PostgreSQL 16 з локально послабленою перевіркою версії 17 (зміну не збережено) — 23 passed, 2 браузерні тести не запустилися через заблокований CDN Bootstrap; повний SQLite-набір — 1454 passed, 134 skipped. На PostgreSQL 17 і Windows не перевірено.

## Ротація повних резервних копій (2026-12-29)

- Замість заборони автоматичного видалення додано `app/services/backups/retention.py`: щогодинні 48 год, щоденні 7 днів, остання щоденна копія тижня (ISO-тиждень за Києвом) 26 тижнів, далі видалення. Запуск — у worker після успішного create; захист найновішої перевіреної копії, активних завдань і випадку «немає свіжої перевіреної копії». Версії Excel: усі 7 днів, далі остання версія тижня без обмеження строку. Зовнішня репліка й накопичувальні документи не змінюються.
- Master зі свіжою MFA змінює режим у `/admin/backups` («Зберігання повних копій»); Admin бачить лише підсумок і прогноз видалення. Деталі — [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md#розклад-перезапуск-і-місце).
- Перевірено в Linux: `python -m pytest tests/` на SQLite — 1454 passed, 132 skipped (разом із Document Generator 1.0); нові `tests/test_backup_retention.py` і HTTP-тест у `tests/test_backup_http.py`; JS-тести пройшли. Не перевірено: PostgreSQL-тести (`tests/postgresql/test_backups.py` оновлено під нову поведінку), видалення під реальними NTFS ACL на Windows, стилізований вигляд панелі (вміст і JS перевірено в Chromium без CDN-стилів).

## Рапорти — етап 3

Admin має [макети та чинних Т.в.о.](DOCUMENTS.md#рапорти--макети-та-адресати) на `/admin/reports`, довідник з попереднім виглядом на `/admin/reports/officials`. Сервіс підтримує версії макета, штатного й поточного адресата та історію замін. Налаштування діють лише в рапортах. У створених DOCX очищено автора, останнього редактора й примітку, дати створення та зміни відповідають часу генерації. Для розгортання потрібна [міграція 0014_reports](POSTGRESQL_SETUP.md#рапорти--0014_reports).

[Тести](../tests/test_report_storage.py) охоплюють права, CSRF, конфлікти редакцій, вакансії, втрату чинності, відкат заміни та змішані джерела. [Браузерний сценарій](../tests/browser/reports.cjs) перевіряє обидві сторінки у трьох темах на ширинах 390 та 1440 px. [Тест PostgreSQL](../tests/postgresql/test_reports.py) перевіряє перехід з 0013, повторний запуск, узгодженість ORM та унікальність Т.в.о.

Перевірено в Linux на базі `68379ed`. У загальному запуску `python -m pytest tests/ -q` пройшли 1592 тести. Усі 143 пропущені пройшли окремо, з них 139 на PostgreSQL 17 в ізольованій `project2_ci` та 4 з PowerShell. Пройшли 66 JS-тестів і сценарії Chromium `reports` та `document_designer`.

Екран редагування блоків і заповнення рапорту заплановано на етап 4. Робочу БД не мігрували. Вигляд і пагінацію в Microsoft Word на цьому етапі не перевіряли.

## Рапорти — етап 2

[Ядро блоків](DOCUMENTS.md#рапорти--макет-версії-1) будує перегляд, шаблон і заповнений DOCX для одного чи кількох рапортів. За відсутності обов’язкових даних повертає всі місця для виправлення. Блок погодження лише зберігає місце в макеті.

[Синтетичні тести](../tests/test_report_blocks.py) перевіряють обмеження, джерела підпису, XML стилів, збіг перегляду з файлом і повторне відкриття. У LibreOffice перевірено [приклад](../scripts/report_example.py) із двох рапортів і окремо перенесення всього підпису на наступну сторінку. Для показу LibreOffice використав Liberation Serif замість заданого в DOCX Times New Roman. Вигляд і пагінацію в Microsoft Word не перевірено.

## Рапорти — етап 1

[Поля анкети](DOCUMENTS.md#рапорти--поля-анкети) доступні в чинному конструкторі. Скорочене звання заповнюють вручну. Перегляд і експорт підтримують разові виправлення через API. Чинний маршрут вимагає Admin через [require_admin](../app/security/admin.py). Правила доступу не змінено.

На синтетичних даних SQLite перевірено [читання й ACL](../tests/test_document_fields.py), [виправлення та повторне використання шаблону](../tests/test_document_designer.py) і [HTTP](../tests/test_document_designer_http.py). У [Chromium](../tests/browser/document_designer.cjs) перевірено повну й неповну дати народження при зміні особи. Не перевірено на PostgreSQL та в Microsoft Word.

## Document Generator 1.3

[Адресат і підписант](DOCUMENTS.md#document-generator-13--адресат-і-підписант) підтримують штатні призначення, вибрані вручну посади кандидатів на ТВО, пошук, ручні значення й відокремлення підпису від адресата. Без кадрових записів про ТВО. Довідник частини відкладено.

## Document Generator 1.2

[Конструктор DOCX](DOCUMENTS.md#document-generator-12) підтримує спільних учасників кількох рапортів, власні параметри п’яти типів та одну форму для всіх потрібних значень. Опис зберігається у Word. Вибір джерела «Особовий склад» чи «Довідник адресатів» фіксує намір автора шаблону. Дані вводяться вручну або підставляються з прикладів. Довідник, пошук військовослужбовців і автоматичне визначення командирів не реалізовані.

## Document Generator 1.1

Для Admin у розділі «Адміністрування → Шаблони Word» доступний [конструктор полів](DOCUMENTS.md#document-generator-11). Він підтримує пошук за контекстом, незалежні налаштування кожного місця, учасників, відмінки, формати ПІБ та дат, перегляд і повторне відкриття шаблону. Дані для перевірки вводяться вручну або беруться із синтетичних прикладів. Підключення даних анкет і централізованого сховища шаблонів залишається окремим завданням.

Покриття — [перетворення та DOCX](../tests/test_document_designer.py), [HTTP і доступ](../tests/test_document_designer_http.py), [браузерний сценарій](../tests/browser/document_designer.cjs). Вигляд сторінок у Microsoft Word не перевірявся.

## Document Generator 1.0

[Ядро DOCX](../app/services/document_generator/) знаходить текстові Content Controls, перевіряє реєстр і перетворення, застосовує ручні значення та повертає новий документ або помилки за входженнями. [Контракт і приклад](DOCUMENTS.md#document-generator-10). Обробники конкретних рапортів, історичні дані, генерація таблиць, зображень, умовних блоків і вебінтерфейс залишаються поза цією версією.

[Ізольовані тести](../tests/test_document_generator.py) перевіряють структуру DOCX, повтори, форматування, пріоритет значень, помилки й незмінність шаблону. Відкриття в Microsoft Word і пагінацію не перевіряли.

## Перебіг резервування в панелі (2026-11-26)

`/admin/backups` відкриває «Огляд». Таблиця знімків має власну прокрутку у вкладці «Резервні копії». Історія завдань та журнал операцій також відкриваються окремими вкладками. Підтвердження постановки Excel у чергу показується в блоці «Аварійний архів».

`/admin/backups` показує активні й п’ять останніх завдань, пояснення помилок та підтвердження MFA біля відповідної кнопки. Панель автоматично читає стан кожні 3 секунди під час роботи й кожні 30 секунд у простої. Після MFA запуск підтверджує користувач повторним натисканням. Картки повної копії, Excel та USB і таблиця копій показують час за Києвом. Позначка застарілості USB з’являється, коли відома скопійована версія і на сервері вже є новіша.

У Linux пройшли 1421 тести на SQLite й 66 тестів Node. Окремий прогін на ізольованій PostgreSQL 17.11 у `project2_ci` покрив усі 128 пропущених SQLite перевірок. У ньому Chromium перевірив автоматичне оновлення з реальним worker, позначку застарілої USB-копії та проходження MFA з окремим натисканням після підтвердження. USB-носій у цьому сценарії імітувався.

Мітку USB панель отримує з кешу виявлення носіїв за зв’язком із завданням. Записи worker не містять самої мітки, тому після від’єднання вона може стати невідомою. На реальній Windows ще потрібно перевірити панель зі штатним `Project2-Backup` та фізичним BitLocker-USB. [Щоденна робота в панелі](BACKUP_AND_RESTORE.md#щоденна-робота-в-панелі)

## Аварійний Excel на Windows: створення папок (2026-11-26)

Перший експорт на робочому сервері падав (`EMERGENCY_GENERATION_FAILED`, внутрішньо `PermissionError 13`): `safe_files.windows_parents` викликав `mkdir` і для кореня диска `F:\`, а Windows відповідає на це ERROR_ACCESS_DENIED, а не «вже існує». Виправлено: корінь диска не створюється; `PermissionError` для вже наявної папки ігнорується, для відсутньої — як і раніше, помилка. Та сама функція використовується для копіювання на USB і зовнішню репліку. Тест `tests/test_safe_files_windows.py` емулює семантику Windows (без виправлення 2 з 3 падають). На робочому Windows-сервері — після оновлення.

Другий збій там само: перейменування `.partial` у кінцеве ім'я (`SetFileInformationByHandle`, FileRenameInfo) відхилялося, бо власні дескриптори батьківських папок були відкриті з `FILE_SHARE_READ`, а Windows під час rename відкриває цільову папку на запис. Тепер папки відкриваються з `FILE_SHARE_READ|FILE_SHARE_WRITE`, але, як і раніше, без `FILE_SHARE_DELETE`: підміна/перейменування самих папок під час запису заблоковані. Оновлено перевірку в `test_security16.py` і додано тест у `test_safe_files_windows.py`.

## Копіювання аварійного архіву на USB: icacls (2026-11-26)

На робочому сервері копіювання на BitLocker-USB зупинялося після створення `Project_2` (`STORAGE_NTFS_ACL_REQUIRED`): `secure_usb_root` передавав `icacls /grant:r` голі SID (`S-1-…`), які icacls трактує як імена облікових записів (помилка 1332), тож закриті права не ставились. Тепер SID передаються як `*S-1-…`. Наступний збій на USB: перейменування `.partial` повним шляхом `\\?\Volume{GUID}\…` Windows відхиляє з ERROR_INVALID_NAME (123). `safe_files.windows_rename` спершу пробує повний шлях (працює для `F:\`), а при 123 перейменовує відносно дескриптора батьківської папки (`RootDirectory` + ім'я файлу); інші помилки не повторюються. Тест у `tests/test_safe_files_windows.py`. Якщо на USB лишилася порожня `Project_2` від невдалих спроб, її треба видалити вручну: модуль свідомо не приймає наявну папку з відкритими правами.

## Відновлення з копії схеми public (2026-11-25)

На робочому сервері перший drill упав: копія знімається `pg_dump --schema=public`, тому містить `CREATE SCHEMA public`, а свіжа ціль відновлення вже має `public` → `pg_restore` відхиляв увесь дамп (`RESTORE_FAILED_TARGET_QUARANTINED` / `BACKUP_DRILL_FAILED`). CI цього не ловив, бо тести працюють у випадковій схемі `project2_test_<uuid>`. Виправлення: `restore.restore_list` — перед відновленням `pg_restore --list`, і якщо схема вже існує в цілі, з TOC прибираються лише записи `SCHEMA - <schema>` та `COMMENT - SCHEMA <schema>`; далі звичайний `pg_restore --single-transaction --use-list`. Формат копій не змінено, наявні копії придатні. Перевірено: `tests/test_restore_list.py`; ручне відтворення на PostgreSQL 16 (без фільтра — та сама помилка, з фільтром — таблиця з EXCLUDE btree_gist відновлена); тести резервування 49 passed. На PostgreSQL 17 робочого сервера — після оновлення.

## Мережа після перезавантаження (2026-11-25)

На реальному сервері після перезавантаження Windows `auto` не прочитав інтерфейси (мережа ще не готова) і хвилину пускав лише loopback. Тепер `NetworkPolicy` повторює спробу кожні 10 с, доки не отримає приватні підмережі (збій або порожній результат), пише одне попередження і рядок «Мережеві інтерфейси прочитано: …», далі — звичний інтервал 60 с. Тест: `test_boot_time_discovery_failure_retries_every_10_seconds`. Того ж дня на сервері: диск конвертовано в GPT/UEFI, увімкнено fTPM, BitLocker на C: і F: (автоматичне розблокування F:), PostgreSQL і файлові сховища перенесено на F:.

## Security 1.8 — сертифікати пристроїв і HSTS (2026-11-19)

На реальних ПК (зі слів користувача): mTLS увімкнено на `foxlys`, `Test-Project2Lan.ps1` — mTLS, HSTS і HTTP 200 (TLS 1.2). Після рев'ю додано: банер строку CRL для Master/Admin, щоденну перевірку CRL у журналі й тихий облік обірваних зʼєднань замість traceback `WinError 10054` (`app/security/listener_loop.py`, `components/device_crl_notice.html`, `tests/test_listener_loop.py`). Перевірено в Linux: нові тести 22 passed, LAN/mTLS/Device CA 112 passed, повний SQLite-набір без нових падінь, реальний `app.serve` із новим циклом. На Windows придушення traceback ще не перевірене.

Для LAN обов’язковий окремий Device CA. Uvicorn перевіряє клієнтський сертифікат і CRL під час TLS-рукостискання, зокрема для з’єднань із серверного ПК. До HTTPS-відповідей застосунку додається HSTS на рік. CLI `python -m app.security.device_ca` створює CA, видає зашифровані PFX, відкликає сертифікати та поновлює CRL. Схему БД й політику персонального входу збережено. [Порядок переходу на Windows](PRODUCTION_START.md#сертифікати-пристроїв-mtls)

У Linux пройдено справжні TLS-рукостискання на локальному порту для TLS 1.2 та 1.3. Чинний пристрій відкрив форму входу. Відсутній, сторонній, прострочений, відкликаний сертифікат і сертифікат для іншого призначення відхилялися до HTTP. Після відкликання одного пристрою інший увійшов. Перевірено HSTS на static, перенаправленнях, відмовах і необробленій помилці 500.

Ізольований запуск `python -m pytest tests/ -q --tb=short` на SQLite — 1385 пройшли, 128 PostgreSQL-тестів пропущено. Окремо `tests/postgresql/` на PostgreSQL 17.11 у `project2_ci` — усі 128 пройшли. Серед перевірок — 94 тести CA, mTLS, LAN та скриптів. Окремим запуском п’яти CLI-команд із прихованим введенням у терміналі перевірено цикл видачі й відкликання. Перевірка формату PFX підтвердила AES-256-CBC та MAC SHA-256.

На цільових Windows-ПК потрібно перевірити імпорт PFX у `CurrentUser\My`, фактичну політику експорту ключа, вибір сертифіката в Chrome/Edge/Firefox, збереження NTFS ACL при поновленні CRL та перезапуск завдання. У Linux парсер PowerShell 7.6.10 перевірив усі десять скриптів і спільний модуль. Розпізнавання сертифіката перевірено через .NET.

До впровадження 1.8 користувач підтвердив на реальних ПК роботу Security 1.7 (2026-11-19). LAN-доступ `https://foxlys.local:8443` працює; клієнт зі встановленим `project2-ca.cer` входить без попереджень (ланцюжок із Name Constraints прийнято Windows). Другий клієнт без CA також увійшов — імовірно через обхід попередження браузера; це й стало причиною 1.8.

## Security 1.7 — LAN (2026-11-18)

У `codex/security17-lan` від `feature/security` (`5ba9ba6`) реалізовано прямий HTTPS uvicorn, перевірку TCP peer/Host/транспорту перед усіма маршрутами й статикою, приватні CIDR та оновлення інтерфейсів у режимі `auto`. Для Windows є скрипти видачі й поновлення TLS, довіри до CA, Firewall, планувальника, резервного запису `hosts` і діагностики. Порядок запуску та переходу з `localhost` наведено в [PRODUCTION_START.md](PRODUCTION_START.md#етап-lan).

Після рев'ю (злито в `feature/security`): CA отримує критичне Name Constraints (лише `foxlys.local`, `localhost`, `CN=foxlys.local`; IP виключено), запасний `-NoNameConstraints`; правило Firewall обмежене `LocalSubnet`. Рев'ю-перевірка: повний набір SQLite 1352 passed / 130 skipped (PowerShell-тести пропущено — у середовищі рев'ю немає PowerShell), реальний `python -m app.serve` по HTTPS з LAN-адреси (200/303/400/403, відмова недовіреному CA і TLS 1.1), кодування Name Constraints — Python-порт + OpenSSL.

Перевірки виконано в Linux на синтетичних даних.

- `python -m pytest tests/ -q --tb=short` з ізольованою SQLite — 1354 пройшли, 128 PostgreSQL-тестів пропущено. Окремий запуск `python -m pytest tests/postgresql/ -q --tb=short` у `project2_ci` на PostgreSQL 17.11 — усі 128 пройшли. У кожному запуску було два попередження про застарілі інтерфейси тестового клієнта.
- Тести LAN перевірили мережевий фільтр із керованими адресами та часом, конфігурацію WebAuthn, завантаження тестової TLS-пари в uvicorn без відкриття сокета й ротацію журналу. Парсер PowerShell 7.6.9 перевірив усі сім скриптів і спільний модуль. Оновлення запису `hosts` перевірено на тестових даних у кількох кодуваннях.

На реальному Windows-ПК досі потрібно перевірити видачу/перевипуск через Windows PKI, ACL приватних ключів, довіру браузерів, mDNS, фактичні префікси NetTCPIP, профіль Firewall, автозапуск після перезавантаження та вхід із клієнтських ПК. Середовище перевірки не містить цих Windows-служб або фізичної LAN `foxlys`.

## Підготовка до робочого запуску (2026-11-17)

- Виправлено несумісність із PyOTP 2.12: `provisioning_uri` у `app/services/mfa.py` викликається з `name=`; на чистій установці налаштування TOTP падало з `TypeError`. Бібліотеки безпеки/БД у `requirements.txt` закріплено точними версіями.
- Додано [PRODUCTION_START.md](PRODUCTION_START.md) — покроковий перший запуск production з нуля на сервер-ПК (лише localhost) і `scripts/generate_production_secrets.py` (друкує ключі, нічого не записує).
- Фактично перевірено в Linux-контейнері (PostgreSQL 16): повний набір на SQLite, JS 64 passed; сценарій PRODUCTION_START на окремій тестовій БД `project2_prod` — `alembic upgrade head` (0011), schema check, `seed_postgresql` (46 new, 0 conflicts), bootstrap, `mfa_keys --initialize`, вхід → перехід до `/auth/mfa`, HTTP із не-localhost Host → 403.
- Не перевірено тут: 22 PostgreSQL-тести резервування/drill/Chromium (потрібні PostgreSQL 17, CREATEDB для drill, Chromium за очікуваним шляхом). Їх треба повторити на Windows-ПК.
- У планах після LAN — фундамент майбутньої веб-версії (UUID записів, класи чутливості полів, `PROJECT2_EDITION`).

## Security 1.6 — резервування, аварійний архів та аудит

`feature/security`, початковий чистий HEAD **a5a4a2e**. `origin/testing=00cf012` перевірено без зміни testing. Реалізація, Windows runbook і межі — [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md); повний перелік файлів та фактичні запуски — [SECURITY16_REPORT.md](SECURITY16_REPORT.md). Історичні звіти нижче описують попередні етапи.

- Повний самодостатній backup щогодини та окремий daily full; після кожного — AES/manifest/file verify і справжній ізольований PG17 drill того самого ID. Статуси цілісності/відновлення різні. Один міжпроцесний цикл, стійкі слоти/черга, один retry, повідомлення після другої помилки; пропущений 18:00 наздоганяється після power return. Постійні копії автоматично не видаляються.
- Master/Admin зі свіжою MFA запускають резервування/перевірку; ключі й основне відновлення — Master-only серверна процедура. Excel/USB — погоджена системна worker-операція Master/Admin з перевіркою ролі/MFA/захищеного носія, без видачі файлів чи предметного JSON через API та без звичайних предметних grants Master. Ролі, MFA 5 хв, CSRF/Origin та сесії 15 хв / 8 год збережено.
- Три потокові книги Excel щодня о 18:00 Europe/Kyiv: персональні дані, події/служба, три логічні аудити. Збережено історії, PID/ПІБ/ID, неповні дати й стани; немає паролів/MFA/session/token/key матеріалу, макросів чи зворотного імпорту. Ліміти рядків/тексту розділяють записи на частини. Версії готові атомарно; індекс не завантажує всі історичні файлові маніфести у вебпроцес.
- Документи накопичуються за ID+SHA-256, без перезапису/видалення/дублювання незмінного. ПІБ/дата/однофамільці/типові номери враховані. Наявного портретного FK немає: явний приватний photo_index або «Нерозподілені фото», без вгадування.
- Серверний worker опитує дозволені локальні USB; HTTP приймає лише свіжий підписаний ID. BitLocker/NTFS/DACL/вільне місце/ідентичність перевіряються перед копіюванням; no-follow handles/exclusive temp/no-replace публікація не перезаписує попередні файли. Windows-перевірки мають mocks; реальні пристрої/Task Scheduler/Win32 потребують ручних випробувань.
- `/admin/audit`: три вкладки, спільні таблиці, дата/місяць/автор/операція/текст, multisort, пагінація та TXT. ACL передує пошуку/кількостям/експорту. Аудит наявних модулів повторно використано, нові прогалини ORM і успішні/невдалі входи записуються атомарно. Невідомий автор — NULL.
- Є адитивна **0011_security_operations_audit**, без backfill та зміни предметної схеми/правил. Застосовано тільки до випадкових CI-схем; робочі БД/ключі/старі копії не змінювалися. Щотижнева статистика з ручним оновленням не видаляє файлів.

RPO ≤1 година / RTO ≤4 години залишаються цілями. Синтетичний Linux/PG17 benchmark перевіряє технічне відновлення, але не гарантує час аварійного повернення всього Windows-сервера. Остаточні результати та неперевірені сценарії — у звіті Security 1.6.


## Security 1.4 — UI повторного MFA та форми доступу

`feature/security`, початковий HEAD **5181944**, початкове дерево чисте. Реалізовано лише повторне підтвердження без втрати чернетки, зрозумілий вибір шаблону/підрозділу та формат дат/часу.

- Серверний строк свіжого MFA — ті самі 5 хвилин. Реальний криптографічний Passkey перевірено на вході, до межі 5 хв та після неї; передчасної відмови для свіжого фактора не відтворено. На самій межі потрібна нова перевірка. Сесія, її абсолютний строк, CSRF та ACL не послаблені.
- `/admin/access` замість технічного MFA-коду відкриває Bootstrap modal з чинною формою пароля та чинним MFA flow у same-origin iframe. Reauth mode змінює лише подання наявних HTML-сторінок. Після успіху origin/source-перевірене повідомлення повертає до того самого DOM, без replay критичного POST; потрібне повторне натискання користувача. Закриття/скасування не очищує матрицю, причину, дати чи вибір. Немає збереження паролів, кодів або чернеток у browser storage.
- Шаблони вибираються за назвою; підрозділи — за повним шляхом із пошуком, тільки з вже дозволених matrix.rows. Значення POST залишаються реальними ID. Однакові назви в різних гілках розрізняються шляхом, недоступні/context-only вибори не додаються. Правила призначення, активності й успадкування шаблону не змінено.
- Усі starts_at/ends_at форм ACL використовують спільний ProfileDates для ДД.ММ.РРРР і текстовий 24-годинний ГГ:ХХ замість локалізованого datetime-local. Named hidden ISO лишається чинним контрактом; перетворення місцевого часу браузера в UTC збережено. Неправильна/часткова дата блокує форму, порожня необов’язкова пара дозволена. Інші предметні дати/БД не змінено.

Фактично виконано на синтетичних облікових записах та ізольованій SQLite:

| Перевірка | Результат |
| --- | --- |
| `.venv/bin/python -m pytest tests/test_mfa.py tests/test_access_control.py tests/test_access_http.py tests/test_access_mfa_ui.py tests/test_ui_design.py tests/test_application_security.py -q --tb=short` | **264 passed**, 73,25 с; реальні WebAuthn-підписи, межі часу з керованим clock, reauth/expiry, embedded-сесії, ACL/CSRF та спільні шаблони. |
| `node --test tests/js/*.test.cjs` | **64 passed**, без skipped: повні шляхи/ID/відбір доступних рядків, календар/24-годинний час, MFA UI hook і незмінений fallback інших сторінок. |
| Chromium: `access_forms`, `access_control`, `security_mfa` через `tests/browser/column_visibility.cjs` | **14 PASS**, усі suite exit 0: 4 нові + 7 ACL + 3 MFA. Реальний CTAP2 virtual authenticator, Passkey login та reauth в iframe, скасування/чернетки/no replay, ID/UTC POST, однакові назви, невалідна/порожня дата. Англомовний browser / Europe/Kyiv показує ДД.ММ.РРРР та 24-годинний час; 390/768/1280 px без overflow/pageerror. |
| Python AST / усі Jinja / змінені JS syntax / diff check / Alembic heads | Успішно; head лишився **0010_organization_hierarchy**. |

Повний `tests/`, PostgreSQL suite, Firefox/Safari та реальні Windows Hello/Android/апаратні ключі цього UI-етапу не запускалися. Залишаються два попередні deprecation warnings Starlette/httpx та AnyIO. Окремої проблеми дострокового спливу MFA у сервісі не виявлено; у відтвореному сценарії відмова виникає після чинного строку. Відомих незавершених частин погодженого UI-виправлення немає.

Не змінено ORM/схему, ролі, ACL-матрицю, MFA/CSRF/session policy, кадрову логіку або Security 1.5. Python — лише контекст двох наявних HTML-відповідей у routers/mfa.py. Не додано залежностей, нових production HTTP-маршрутів чи міграцій. Робочі дані/reset/production migrations не використовувалися. Git-обсяг — лише файли цього виправлення, повідомлення коміту `fix(security): improve MFA reauth and access forms`; push/merge заборонені та не виконуються.



<details><summary>Файли UI-виправлення Security 1.4 (23)</summary>

```text
app/routers/mfa.py
app/static/css/access.css
app/static/js/access_choices.js
app/static/js/access_matrix.js
app/static/js/access_reauth.js
app/static/js/profile_datetimes.js
app/static/js/security_mfa.js
app/static/js/security_session.js
app/templates/account_security.html
app/templates/admin/access.html
app/templates/components/access_reauth.html
app/templates/mfa.html
docs/ACCESS_CONTROL.md
docs/ARCHITECTURE.md
docs/CURRENT_STATE.md
docs/DATE_SYSTEM.md
docs/SECURITY.md
tests/browser/access_forms.cjs
tests/browser/column_visibility.cjs
tests/browser/serve_column_visibility.py
tests/js/access_forms.test.cjs
tests/js/security_session.test.cjs
tests/test_access_mfa_ui.py
```

</details>

## Виправлення чотирьох зауважень ручного тестування

`feature/security`, початковий HEAD **138acaa**, початкове дерево чисте. Реалізовано лише погоджені зміни:

- Семантичні рівні 1–7, нові Загін/Батарея/Розрахунок/Екіпаж, явний рівень other, заборона рівних/зворотних основних зв’язків і перевірка всіх історичних/майбутніх меж та дочірнього дерева. Будь-який тип може бути самостійним, проміжні рівні можна пропускати. UI фільтрує типи за серверним реєстром; HTTP/сервіс/Excel перевіряють повторно. Оперативні зв’язки не обмежуються основними рівнями. Загін/Батарея підтримують незалежні штатки; Розрахунок/Екіпаж — ні.
- `/admin/staff`: назви версій без технічної структури/коду, серверний format_calendar_date, ДД.ММ.РРРР та «відкрита». Усі точні поля сторінки використовують ProfileDates із чинними ISO named inputs.
- Пояснення незалежної структури, реквізитів версії та наслідків закриття; закриття позначене як критичне з чинним підтвердженням. Попередня підказка про залежні призначення та точне повідомлення StaffService лише для виходу призначень за змінюваний період, без зміни інших правил/помилок.
- Компактний верхній вибір, дві робочі колонки й повноширинний блок посад з адаптивною сіткою. Збережено всі маршрути, preview/підтвердження імпорту, revision, кадрові перевірки, чернетки при помилках та три чинні теми.

Адитивна **0010_organization_hierarchy** після 0009: nullable OrgUnit.hierarchy_level для legacy other, розширені CHECK, PostgreSQL input/deferred guards і оновлені власники штаток. Старі ревізії/SQL не змінено. При наявній неправильній ієрархії відомих типів міграція відмовляє з ID й відкочує DDL: підпорядкування потрібно явно виправити старим інтерфейсом перед upgrade. Старі other не перекласифіковуються; рівень визначається окремим авторизованим рішенням з OrgAudit, без фіктивного автора чи переписування назв. Для нових ланок Excel потрібні явні child_N_kind/child_N_level або попереднє створення в дереві. Деталі — [ORGANIZATION.md](ORGANIZATION.md), [STAFF_HISTORY.md](STAFF_HISTORY.md), [POSTGRESQL_SETUP.md](POSTGRESQL_SETUP.md).

Фактичні перевірки, синтетичні дані:

| Перевірка | Результат |
| --- | --- |
| Повний `PROJECT2_TEST_DATABASE_URL=<власний project2_ci> PROJECT2_TEST_PG_TOOLS=<client tools 17> .venv/bin/python -m pytest tests/ -q --tb=short` | **1367 passed**, 308,17 с, без skipped; включно з PostgreSQL, ACL/MFA/backup-restore регресією. |
| Після завершальних уточнень та двох доданих сценаріїв: організація/Excel/HTTP/штатні форми/історія/UI + PostgreSQL organization suite | **179 passed**, 47,84 с; це повтор релевантної підмножини, не додаткові 179 унікальних тестів. Включає безпечну відмову upgrade на старій неправильній ієрархії й некоректні/суперечливі Excel metadata. |
| `node --test tests/js/*.test.cjs` | **61 passed**, без skipped. |
| Chromium: staff_review, organization, organization_staff, staff, history_forms, assignment_history, access_control, security | **44 PASS**, усі suite завершилися exit 0. Нові 3 staff_review та додатковий сценарій explicit other; решта — регресія. |
| Адаптивність | Реальні форми /admin/staff, **390/768/1280/1920 px**, light/dark/military, дві/одна колонка, без горизонтального overflow/pageerror; скриншоти переглянуті. |
| AST / усі Jinja / змінені JS syntax / Alembic heads / diff check | Успішно; єдиний head **0010_organization_hierarchy**. |

Повний Chromium suite всього застосунку цього етапу не запускався: виконано перелічені вісім релевантних suite. Залишилися два попередні deprecation warnings Starlette/httpx та AnyIO. Firefox/Safari та реальні мобільні пристрої не перевірялися. Невирішених відомих дефектів у чотирьох погоджених зауваженнях немає; ручне опрацювання старих неправильних зв’язків/невідомих рівнів є передумовою застосування правил, а не автоматичною зміною даних.

Робочі БД, дані та ключі не змінювалися. Міграції виконувалися лише в ізольованому disposable PostgreSQL 17.11 / project2_ci, випадкові схеми; власний контейнер після тестів зупинено. Reset, робочі міграції, commit/push/merge не виконувалися.



<details><summary>Змінені та створені файли цього виправлення (37)</summary>

```text
app/database/postgresql.py
app/models/organization.py
app/models/organization_staff.py
app/routers/admin.py
app/routers/organization.py
app/services/organization.py
app/services/organization_excel.py
app/services/organization_import.py
app/services/staff_service.py
app/static/css/staff_admin.css
app/static/js/organization.js
app/static/js/staff_admin.js
app/templates/admin/organization.html
app/templates/admin/organization_staff.html
app/templates/admin/staff.html
app/templates/components/staff_import.html
docs/ACCESS_CONTROL.md
docs/ARCHITECTURE.md
docs/CURRENT_STATE.md
docs/ORGANIZATION.md
docs/POSTGRESQL_SETUP.md
docs/STAFF_HISTORY.md
migrations/sql/organization_hierarchy.sql
migrations/versions/0010_organization_hierarchy.py
tests/browser/assignment_history.cjs
tests/browser/column_visibility.cjs
tests/browser/history_forms.cjs
tests/browser/organization.cjs
tests/browser/staff.cjs
tests/browser/staff_review.cjs
tests/postgresql/test_organization_hierarchy.py
tests/postgresql/test_organization_tree.py
tests/test_admin_organization.py
tests/test_admin_staff.py
tests/test_organization.py
tests/test_organization_hierarchy.py
tests/test_organization_import.py
```

</details>

## Поточне оновлення: єдина дизайн-система

`feature/security`, початковий HEAD **cea24ab**, початкове дерево чисте. [UI_DESIGN_SYSTEM.md](UI_DESIGN_SYSTEM.md) описує компоненти, охоплення, теми, підключення нової сторінки та обмеження. Основні референси — `01_sidebar_open_closed.webp` і `02_three_themes_open_closed.webp`; прикладні дані й нереалізовані функції з макетів не додавалися.

- **39 повних шаблонів** переведено на спільний Jinja layout, включно з двома legacy-шаблонами без активних обробників. Усі активні HTML-сторінки, вкладки й AJAX-фрагменти отримують спільні tokens/Bootstrap-компоненти. Технічні `/docs` і `/redoc` залишилися за своїми адресами з чинним захистом.
- **Light / Dark / Military**, раннє застосування без очікування DOM, меню користувача, localStorage `project2:ui-theme`, синхронізація вкладок, безпечний fallback і замінюваний storage adapter. Нових налаштувань у БД/API немає.
- Верхня панель, Bootstrap Offcanvas із backdrop/Escape/focus та дозволеними реальними переходами. Меню закрите за замовчуванням, накладається поверх вмісту й не змінює геометрію таблиць. Немає фіктивного глобального пошуку чи сповіщень.
- Компактний огляд анкети, порядок/приховування/reset дозволених блоків (`project2:profile-layout:v1`), спільний список/перегляд оригінальних вузлів документів, медичних та додаткових записів; мобільне розгортання. Вкладка подій повної Admin-анкети повторно використовує чинний PersonEvents modal.
- Табличні controllers, localStorage-контракти, presets/filters/resize/drag/copy/Undo/Redo/user fills, validators, Person Picker, файли, MFA/CSRF/сесії й серверні ACL повторно використані. Предметні моделі, сервіси, правила доступу, міграції та сховище не змінювалися. Python-зміни обмежені HTML-відповідями `/docs`/`/redoc` та навігаційним boolean на основі чинного ACL evaluator.

Фактичні перевірки на синтетичних даних:

| Перевірка | Результат |
| --- | --- |
| До змін: `.venv/bin/python -m pytest tests/ -q` | **1217 passed, 116 skipped**; PostgreSQL ще без URL. |
| Повний `PROJECT2_TEST_DATABASE_URL=<власний project2_ci> .venv/bin/python -m pytest tests/ -q --tb=short` | **1338 passed**, 359,18 с, без skipped; включно зі 116 PostgreSQL-тестами та реальним backup/restore drill. |
| Після фінальних змін шаблонів: UI, application security та ACL HTTP | **211 passed**; повтор підмножини повного набору. |
| `node --test tests/js/*.test.cjs` | **61 passed**, без skipped. |
| Chromium, нові `ui_design` та `ui_api` | **11 PASS**: три теми, контраст семантичних пар, 390/768/1280/1920 px, геометрія/focus меню, перезапуск браузера, анкета/чернетки/записи, вхід/MFA, справжні Swagger/ReDoc widgets зі збереженням пошуку. |
| Повний `PYTHON=.venv/bin/python CHROMIUM_PATH=/usr/bin/chromium node tests/browser/column_visibility.cjs` | **214 PASS**, exit 0; включає нові UI suite, таблиці/історію/події/анкету/документи/медицину, керування акаунтами, ACL, TOTP і криптографічно перевірений Passkey через Chromium CTAP2 virtual authenticator. |
| Окремі Chromium suite | Перевірено workspace, документи, workflow документів, додаткові записи, дати, штатні операції та security; це повторні перевірки, не додаткові унікальні Python-тести. |
| Після останніх косметичних правок | **7 passed**: UI/template/табличні контракти; повтор `ui_api` — **2 PASS**. |
| Python AST / Jinja / Node syntax / Alembic heads / diff check | Успішно: 293 Python-файли, 79 шаблонів, єдиний head **0009_access_control**. |

Залишилися два попередні deprecation warnings Starlette/httpx та AnyIO. Старі числа нижче стосуються попередніх етапів.

Заборонені ACL-категорії не передаються у HTML/JSON/storage й не з’являються в налаштуваннях огляду. Чинний сервер не має окремого реєстру дозволених назв прихованих полів: locked macro підготовлено, але заблоковані назви/картки без таких метаданих не вигадувалися. Нативні file/calendar/prompt/confirm/WebAuthn-діалоги оформлює браузер/ОС. Firefox/Safari, реальні сенсорні пристрої, системний high-contrast і production-обсяги не перевірені. Серверне збереження теми та майбутні модулі з ілюстрацій не реалізовувалися.

Робота лише в `feature/security`, **85 створених/змінених файлів**; повний перелік — [UI_DESIGN_SYSTEM.md](UI_DESIGN_SYSTEM.md#змінені-файли). Власний disposable PostgreSQL-контейнер після перевірок зупинено. Робочі БД, ключі, архіви та дані не змінювалися; reset, робочі міграції, commit/push/merge не виконувалися. Alembic head залишається **0009_access_control**.

## Поточне оновлення: Security 1.5

`feature/security`, початковий HEAD **ea7f6da**, початкове дерево чисте. Перевірено актуальний `origin/testing=00cf012`; `testing` не змінено. Додано [узгоджене зашифроване резервування та ізольоване відновлення](BACKUP_AND_RESTORE.md), повторно використано персональні сесії/MFA/CSRF/ролі, DocumentStorage, Settings/schema checker і maintenance lease. Нових залежностей, ORM-таблиць чи Alembic-ревізій немає: **0009_access_control**.

- Кожна точка містить PostgreSQL snapshot, документи/фото й захищений маніфест; критичні MFA/signing/RP-параметри — в окремій капсулі під іншим ключем. Короткий shared/exclusive write gate та pin незмінних файлів узгоджують БД зі сховищем, потім звичайні записи продовжуються. Читання не блокується.
- Системний worker із durable signed queue, щоденна full та самодостатні точки кожні 30 хвилин, окрема перевірена зовнішня репліка, opt-in retention зі збереженням двох перевірених новіших копій, quota, підписаний операційний журнал та failure alerts. Task Scheduler/systemd — явне ручне налаштування.
- `/admin/backups`: Master/Admin бачать стан без секретів, Master зі свіжою MFA запускає create/verify. User не має доступу. HTTP restore/download немає.
- CLI restore має одноразовий підписаний preview/plan, окрему порожню `project2_restore_<hex>`, schema/count/file/MFA checks, staged files, інвалідацію скопійованих sessions/flows і quarantine при помилці. Offline-процедура перевіряє локального OS administrator та справжні пароль+MFA відновленого Master. Регулярний реальний CI drill потребує окремого Master permit ≤30 днів.

Фактично виконані перевірки цього етапу, синтетичні дані й ізольовані БД:

| Перевірка | Результат |
| --- | --- |
| До змін: `.venv/bin/python -m pytest tests/ -q` | **1202 passed, 102 skipped**; PostgreSQL ще без URL. |
| Фінальний `PROJECT2_TEST_DATABASE_URL=<власний ізольований project2_ci> .venv/bin/python -m pytest tests/ -q --tb=short` | **1333 passed**, 303,06 с, без skipped; повний набір включає PostgreSQL 17 / 116 PG-тестів. |
| Після останніх уточнень recovery/publish та заборони публічних шляхів: `tests/test_backups.py tests/test_backup_http.py tests/postgresql/test_backups.py` | **25 passed**; це повтор підмножини повного набору, не додаткові унікальні тести. |
| `node --test tests/js/*.test.cjs` | **57 passed**. |
| Chromium: `tests/browser/backups_live.cjs`, викликається PG pytest | **3 PASS**: реальні queue/worker/create/verify, секрети/архіви не розкриваються, вузький екран без pageerror. |
| `COLUMN_STAGE=security_mfa ... node tests/browser/column_visibility.cjs` | **3 PASS**: enrollment/TOTP, backup login/сесії, справжня WebAuthn-криптоперевірка з Chromium CTAP2 virtual authenticator та UV. |
| Python AST / Jinja / Node syntax / CLI help / Alembic heads / diff check | Успішно; 292 Python-файли, 72 шаблони, єдиний head 0009. |
| systemd units | `systemd-analyze verify` на копіях із підставленим фактичним deployment-шляхом — exit 0. Оригінальний `/opt/project_2/...` placeholder тут відсутній; сервіс/таймер не встановлювалися й не запускалися. |

Під час PG-тестів реально відновлювали dump, захищені документи/фото, User/ACL/MFA й перевіряли source-незмінність, one-use/concurrent plans, перевищення квоти, неправильні ключі/маніфест, невдалий postcheck, retention-захист старої копії, зовнішній marker, offline Master+MFA та підписаний регулярний drill. Використано лише власний disposable PostgreSQL **17.11** / project2_ci, випадкові схеми та нові random recovery DB; робочі dev/prod не використовувалися.

Останній повторний замір: **5 001 особа + 24 MiB файлів**, архів **26 327 110 байтів**, backup **0,56 с**, gate **0,0045 с**, restore **0,84 с**; Linux, локальний теплий Docker/диск, без мережевого перенесення й часу оператора. Це не production SLA: RPO ≤1 година / RTO ≤4 години ще не підтверджені тривалим спостереженням/великим або Windows/WAN випробуванням. PowerShell/Task Scheduler, реальний зовнішній том і робочий cutover не виконувалися. Залишаються два попередні deprecation warnings Starlette/httpx та AnyIO. Повний браузерний suite цього етапу не запускався; виконано наведені два релевантні Chromium suite.

Автоматичного production restore, WAL/PITR, S3 API, WORM, hot failover та ротації операційного журналу немає. Потрібні ручні приватні каталоги/ключі/escrow, конфігурація, планувальник, failure monitoring та дозвіл isolated drills. Власний тестовий PostgreSQL-контейнер після перевірок зупинено. Робочі БД/ключі/старі backup не змінювалися; reset, міграції робочої БД, commit/push/merge не виконувалися. Повний перелік 42 створених/змінених файлів, процедури й межі — [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md).

## Поточне оновлення: Security 1.4

Гілка `feature/security`, база організаційного етапу — `2faf17f`. Додані Master/Admin/User, scoped ALLOW/DENY, зв’язок User–Person, шаблони й кілька scoped-призначень, затверджені політики керівних позицій, фіксовані тимчасові набори, обмежене делегування, дедупліковані завдання перевірки й append-only аудит. `/admin/access` — серверна матриця з деревом, позиціями, категоріями, read/edit/спеціальними діями, поясненнями та керуванням джерелами.

Master не одержує предметних даних автоматично. Admin має захищені предметні права та керує звичайними User. Міграція Editor/Viewer→User не надає автоматичних grants і зберігає паролі, MFA, сесії й історію. Порожня не затверджена політика посади не дає базових прав. Після переведення незалежні ручні права не відкликаються; адмінперевірка не блокує вже затверджених базових прав.

ACL застосовано до HTTP і сервісних операцій з ідентифікованим автором, scoped-списків/пошуку, таблиць/facets/sort, анкети, історії, подій, документів і файлів. Заборонені категорії не передаються до HTML/JSON. Чинні MFA, CSRF, сесії 15 хв / 8 год та кадрові правила повторно використані. Міграція **0009_access_control** адитивна після 0008; startup лише перевіряє схему. Робочі БД не мігрувалися, reset/commit/push/merge не виконувалися.

Деталі, маршрути, ручне застосування міграції та межі — [ACCESS_CONTROL.md](ACCESS_CONTROL.md). Перед змінами: **1161 passed / 98 PostgreSQL skipped**, два попередні deprecation warnings. Фактично виконано:

| Перевірка | Результат |
| --- | --- |
| `.venv/bin/python -m pytest tests/ -q` | **1202 passed, 102 skipped**; PostgreSQL виконано окремо. |
| Повний `tests/postgresql/` з PROJECT2_TEST_DATABASE_URL тільки на project2_ci | **102 passed**, PostgreSQL 17; випадкова схема на тест, upgrade 0008→0009, старі акаунти/MFA/сесії, guard-и, реальна конкуренція й rollback. |
| `node --test tests/js/*.test.cjs` | **57 passed**. |
| Повний `PYTHON=.venv/bin/python CHROMIUM_PATH=/usr/bin/chromium node tests/browser/column_visibility.cjs` | **203 PASS**, exit 0; 7 нових ACL-сценаріїв, регресія штатки/історії/подій/анкети/документів/медицини, реальна MFA та CTAP2 virtual authenticator. |
| Після останніх перевірок захисту джерел Master/вимкнених User: `test_access_control.py`, `test_access_http.py`, `test_account_management.py` | **72 passed**; це повтор частини повного набору, не додаткові унікальні тести. |
| Python AST, усі Jinja, Node syntax, `alembic heads`, `git diff --check` | Успішно; єдиний head 0009_access_control. |

Два попередні deprecation warnings Starlette/httpx та AnyIO залишилися. Нових залежностей немає. Тестовий PostgreSQL-контейнер зупинений. Старі числа нижче стосуються відповідних попередніх етапів. Повний перелік файлів — [ACCESS_CONTROL.md](ACCESS_CONTROL.md#змінені-файли).


Поточна політика безпеки — **Security 1.1–1.3: обов’язкова MFA, Master/Admin та сесії 15 хв / 8 год**. Старі open-access/dev-admin режими скасовані; історичні описи нижче не є інструкціями їх увімкнення. Деталі й запуск — [SECURITY.md](SECURITY.md).

## Організаційна структура та незалежні штатки — етап 1 (2026-11-08)

Реалізовано в `feature/security`, HEAD бази `0254a62`; актуальний `origin/testing` (`00cf012`) уже є предком бази. Гілка `testing` не змінювалася, merge/commit/push не виконувалися. Карта й інструкції — [ORGANIZATION.md](ORGANIZATION.md).

- Незалежне датоване дерево довільної глибини, порожні підрозділи, історія назв/основного батька, окремі оперативні зв’язки; цикли, дублікати, життя підрозділів і незмінні ID перевіряються сервісами та PostgreSQL guards. Розформування й анулювання розділені, фізичного видалення немає.
- `/admin/organization`: дерево, історія, створення, додавання батька пізніше, окрема зміна підпорядкування, sibling-only Drag & Drop/стрілки. Чинна MFA Master/Admin, CSRF/Origin, окремі service actions для майбутнього ACL; ACL 1.4 не додавався.
- `/admin/organization/staff`: явне зіставлення старих структур/посад та керівного managed_unit_id, Excel-шаблон і scoped-імпорт з parent/довільними child_N, preview, часткове підтвердження, збережені конфлікти/помилки, ручні рішення, контрольоване виправлення/заміна, відкликання квитанції й черга фактичного перепризначення.
- Незалежні версії лише роті або вище. Зміна взводу створює повний вакантний ротний знімок із новими Position ID, не переписуючи батальйонну версію. Явний OrgCoverage для unit/version/date усуває подвійний показ старої батальйонної та нової ротної позиції; поточні/історичні призначення залишаються PersonAssignment.
- Погоджено з користувачем: перед офіційною заміною явно завершити призначення заміненої області й окремо призначити людей у новій версії. Імпорт не завершує та не переносить людей. Помилкова заміна — інша операція: явне анулювання з аудитом і чергою, без фіктивних переведень.
- Старі NULL не зіставляються за unit_short. Невідомий власник чинної legacy-структури блокує незалежний імпорт до ручного зіставлення; після запровадження покриття нові непов’язані посади через старий імпортер не створюються. Призначення, накази й люди збережені.
- Підготовлено адитивну `0008_organization` після `0007_mfa_sessions`: вісім таблиць, nullable FK, періоди/анулювання Position, анулювання порожньої імпортованої StaffVersion, активні UNIQUE/EXCLUDE, guards і schema checker. Перевірено upgrade 0007→0008 двічі зі збереженням старих записів; фальшивого минулого аудиту немає. Міграції виконувалися лише в ізольованих схемах project2_ci.

Перед початком: **1060 Python passed, 71 PostgreSQL skipped** на синтетичних SQLite. Фактично виконані фінальні перевірки:

| Команда / середовище | Результат |
| --- | --- |
| `.venv/bin/python -m pytest tests/ -q`, тимчасові SQLite, без PG URL | **1161 passed, 98 skipped** (PostgreSQL запущено окремо). |
| Із явно налаштованим `PROJECT2_TEST_DATABASE_URL` тільки на project2_ci: `.venv/bin/python -m pytest -q tests/postgresql/` | **98 passed**, PostgreSQL 17, випадкова схема на тест; upgrade/check, guards, HTTP/auth, паралельні підключення й rollback. |
| `node --test tests/js/*.test.cjs` | **57 passed**. |
| `PYTHON=.venv/bin/python CHROMIUM_PATH=/usr/bin/chromium node tests/browser/column_visibility.cjs` | **196 PASS**, весь runner, без помилок сторінок. Нові organization / organization_staff включені. |
| Повторний `COLUMN_STAGE=organization_staff` після останніх уточнень | **4 сценарії PASS** (повтор, не додаткові унікальні сценарії). |
| `git diff --check`, Python compile нових модулів, `node --check` обох нових JS | Успішно. |

Два попередні deprecation warnings Starlette/httpx та AnyIO залишилися. Нових залежностей не додано. Тестовий PostgreSQL-контейнер зупинено після перевірок; робочі development/production не використовувалися. Повний перелік **53 змінених/нових файлів** — [ORGANIZATION.md](ORGANIZATION.md#змінені-файли-цього-етапу).

Обмеження на момент завершення етапу організаційної структури (ACL реалізовано вище у Security 1.4): imported-шляхи без явного виду створюються як `other` (потрібні company/battalion слід створити заздалегідь). Великі реальні штатки й повний browser CRUD на PostgreSQL вручну не перевірялися. Спільний schema-scoped advisory lock серіалізує кадрові записи задля цілісності джерел. Робочих БД, користувачів, production та реальних даних цей етап не змінював; reset не запускався.

## PostgreSQL: поточний стан переходу (2026-11-01)

Реалізовано PostgreSQL 17 / psycopg 3 як цільову БД, явні PROJECT2_ENV/DATABASE_URL без SQLite fallback, три окремі назви БД та файлові каталоги. `0001_postgresql` створює 48 предметних таблиць, partial UNIQUE, три EXCLUDE, 32 тригери й функції Unicode/address/date. Startup лише перевіряє схему; наступні PostgreSQL-зміни — через Alembic. SQLite-міграції/reset збережені лише для legacy, reset відмовляє у production/PostgreSQL.

Repository отримує Session; write unit блокує конкретні рядки PostgreSQL і перевіряє revision, без глобального блокування звичайних операцій. Deadlock/serialization/lock timeout — контрольована відмова без retry. Правила дат, історії, документів і кадрового обліку не змінені.

`python -m app.services.seed_postgresql --dry-run`: read-only preview; apply — атомарне додавання довідників звань/подій і явно заданих names/geography/TCC/staff джерел. Відмінності наявних записів викликають конфлікт, без overwrite. Нові версії вакантні; людей і медичних файлів CLI не імпортує. Звичайний `seed_test_people` лишається legacy SQLite-інструментом.

Перевірено фактично:

- **731 passed** у повному legacy/config Python-наборі на ізольованих SQLite; PostgreSQL-тести у цьому запуску пропущено й запущено окремо.
- **41 passed** у PostgreSQL/config-наборі: 34 actual PostgreSQL + 7 configuration tests. Усі в project2_ci, випадкова схема на тест. CRUD предметних модулів, raw SQL guards, repeat Alembic/check, усі джерела засівання, read-only dry-run, ручні зміни й rollback.
- Реальні паралельні сесії: усі вісім погоджених сценаріїв; HTTP-конкуренція призначень дає 303/409. Реальний deadlock повертає один успіх і одну контрольовану відмову; SQLSTATE 40001 окремо перевірений через контрольовану помилку БД.
- **43 Node tests**, **132 Chromium scenarios** з legacy synthetic fixture; додатково **5 Chromium smoke сторінок на реальному PostgreSQL** (/persons, /person-positions, /staff/history, /admin, /admin/staff), без pageerror. Повний браузерний CRUD на PostgreSQL не проганявся: його покривають PG service/HTTP-тести та окрема браузерна регресія SQLite.
- На окремій порожній PostgreSQL: upgrade/current/history/check, seed dry-run, apply (43 довідникові записи), repeat (0 нових); людей 0. Реальні pg_dump/pg_restore на третій ізольований сервер, schema checker і контрольні COUNT (21 звання, 8 типів документів, людей 0).
- Пошук synthetic географії: 100 000 записів; це не вимір повного вихідного пакета. Два deprecation-попередження Starlette/httpx залишаються.

Security 1.1 закрив загальні прогалини входу старих кадрових/staff маршрутів; усі предметні сторінки/API потребують персональної сесії. Повні ACL/2FA ще не завершені. Нові ролі та зміни кадрових правил не додавалися. Див. [SECURITY.md](SECURITY.md).

Повні інструкції Windows, безпечні конфігурації, карта SQLite-залежностей, backup/restore та перелік незахищених маршрутів — [POSTGRESQL_SETUP.md](POSTGRESQL_SETUP.md). Перелік файлів і статуси етапів — [POSTGRESQL_REPORT.md](POSTGRESQL_REPORT.md). Нижче збережено опис предметних функцій і історичні результати попередніх завдань.

Опис гілки `testing` за актуальним кодом. Результати виконаних перевірок компонента колонок наведені окремо нижче; решта опису не означає успішне наскрізне тестування всього застосунку. Карта компонентів і зв'язків — у [ARCHITECTURE.md](ARCHITECTURE.md).

## Що реалізовано

| Напрям | Наявна реалізація |
| --- | --- |
| Вебзастосунок | FastAPI `app.main:app`, Jinja2, HTML-форми та Bootstrap; активні роутери перелічені в `app/main.py`. |
| Люди | Список із сортуванням за одним ключем і спільним менеджером колонок/пресетів/ширин/виділення/копіювання/оформлення, створення та базове редагування, коротка й повна картки. Список показує активні ПІБ і звання; нова форма створення має явну стать, відмінки та початкове звання з атомарним записом. |
| Базові дані | Необов'язковий унікальний ІПН; дата народження з окремими nullable днем, місяцем і роком. Спільні політики полів, календарна перевірка, введення та форматування з `_` у списку й картці. |
| Дати в таблиці посад | Спільне меню шести предметних дат (народження, наказ про звання, дві паспортні й дві службові): multiple-select компонентів, діапазони, possible match, тільки неповні; шість пріоритетів компонентів в обох напрямках, окреме збереження пріоритету. Фільтр інтегровано з URL, каскадом, приховуванням і undo/redo. |
| Системний час | `HistoryModel` і автоматичні DateTime не змінені. У короткій історії ПІБ показуються фактичні `created_at`, `updated_at` з точним часом UTC та `is_active`; звичайні форми не приймають системні часові позначки. |
| ПІБ | Обов'язкові прізвище та ім'я, необов'язкове по батькові та латинські варіанти; додавання запису історії, редагування, вибір активного й видалення неактивного з підтвердженням. |
| Звання | Довідник відмінкових форм, історія з реквізитами наказу й неповною датою наказу, додавання, редагування, активація, видалення неактивного. Нове звання автоматично активне лише за відсутності поточного. |
| Штатні посади | Excel-завантаження довідника; таблиця посад, зайнятість, каскадні фільтри з кількома значеннями, пошук у меню, сортування, лічильники, збереження фільтрів у URL. |
| Колонки посад | Каталог 55 інформаційних полів у шести предметних/системних групах, дві службові колонки; нові поля типово приховані. Спільний Checkbox Tree, Drag & Drop та resize інформаційних колонок. «№» завжди перша, видима й нерухома. Поточна видимість, порядок і ширини зберігаються в `localStorage`; приховування колонки фактично знімає її URL-фільтр. |
| Пресети | Створення двома кнопками через одне Modal, підтвердження перезапису, негайне застосування, редактор через шестерню, окремі стрілки колонок, перейменування й підтверджене видалення. Пресети містять тільки видимі колонки та їхній порядок. |
| Історія таблиці | П’ять станів разом із поточним: колонки, їхній порядок, фільтри й каскадний порядок. Undo/redo відновлює серверну вибірку; сортування та ширини не є кроками історії. Підтримано reload і звичайні браузерні Back/Forward. |
| Призначення | PersonAssignment — єдине джерело історії/поточного стану; точні непересічні періоди, підтвердження перепризначення, відмова зайнятій цілі, виправлення й явне завершення без видалення. |
| Вигляд таблиці людей | Клієнтське приховування окремих колонок; збереження налаштувань між завантаженнями сторінки не реалізовано. |
| Початкові дані | PostgreSQL Alembic + окремий безпечний seed довідників; SQLite init/reset лише для legacy. Production/dev/CI мають різні БД та сховища. |
| Тестові військовослужбовці | Окрема команда `python -m app.services.seed_test_people`: аркуш `persons`, перевірка даних, існуючий довідник звань, пропуск повторних РНОКПП, атомарне збереження кожної людини разом із ПІБ та званням. |
| Тести | Наявні pytest-тести валідаторів, дат, створення людини, зміни ПІБ і посад; окремий тест рендерингу сторінки посад. |

Базове редагування людини змінює поточний ПІБ **без** додавання історії; окрема дія «додати нове ім'я» створює історичний запис. Призначення зберігають фактичні періоди PersonAssignment, незалежно від системного часу внесення. PersonPosition залишився лише Python-alias без фізичної таблиці.

## ПІБ, стать, нова форма та адміністрування

Реалізовано nullable Person.sex для старих записів і обов'язковий вибір статі для нових. /persons/new поетапно відкриває ПІБ, шість додаткових відмінків кожної частини, РНОКПП, неповну дату народження та Rank. Усі пов'язані записи зберігаються одним commit через існуючі сервіси; помилка залишає чернетку, успіх дає два переходи. Базова валідація ПІБ тепер зберігає регістр, підтримує короткі слова, апострофи/дефіси та 1–100 символів; РНОКПП й правила дат незмінні.

Глобальний NameDictionary і персональний PersonNameCases незалежні. Resolver використовує актуальні персональні значення, потім перевірений словник тієї самої статі, потім NULL із повідомленням. Словники за замовчуванням порожні; невідомі форми/стать не вгадуються. Ручні поля захищено від автозаміни, змінений binding позначається stale. Форми конкретного PersonName редагуються з історії ПІБ.

/admin містить захищені словники, редактор одного запису та Excel preview/confirm з додаванням або явним оновленням. За замовчуванням операції вимкнені без PROJECT2_ADMIN_TOKEN; налаштований доступ використовує HTTPS, підписану HttpOnly/SameSite cookie й CSRF. Для локальної розробки додано PROJECT2_DEV_ADMIN_OPEN=1: пряме loopback-з'єднання з Host localhost/127.0.0.1/::1 відкриває всі адміністративні функції без токена, входу та CSRF. LAN/зовнішні клієнти, forwarded-заголовки й cross-site запити не отримують цього винятку. Без перемикача чинний захист незмінний. Повної системи користувачів/ролей поки немає. Імпорт має перевірку всього файлу, лічильники, revision, квитанцію повтору та один commit/rollback; персональні форми не змінює.

Excel-формат оновлено до шести аркушів за категорією/статтю; колонку sex прибрано, системні заголовки — рядок 1, українські підписи — рядок 2, дані — з рядка 3. Генератор, файл шаблону й підказка /admin узгоджені. Перевірки адаптації: 420 Python passed та 10 браузерних сценаріїв ПІБ/адміністрування, включно з Excel preview/confirm, оновленням і дублікатами; дані ізольовані, два наявні deprecation-попередження. Бізнес-правила, моделі, preview/транзакції та авторизація незмінні.

Точний формат, запуск і обмеження — [NAME_CASES.md](NAME_CASES.md). Порожній файл: [templates/name_dictionaries_empty.xlsx](templates/name_dictionaries_empty.xlsx). Міграція зі збереженням записів — явна `python -m app.database.migrate_name_cases --database PATH`: backup API, integrity/FK/перевірка тригерів, адитивні зміни під BEGIN IMMEDIATE, rollback та ідемпотентність. Робоча БД не змінювалася. Новому seed persons потрібна колонка sex; reference_data.xlsx оновлено для повного reset: синтетичні люди зі статтю й географією, два рядки заголовків. SERVICE_BASES окремо готує «за контрактом» / «за мобілізацією» без зміни історії служби.

Точність PersonEvent, системний UTC, неповні предметні дати, кадрова історія, 54 поля штатної таблиці, пресети/фільтри/копіювання/Undo не змінені. Стать і відмінки на цьому етапі не додавалися як нові колонки /person-positions. Для дуже старих доштатних схем ця міграція непридатна; повна авторизація та персональний Audit Log залишаються окремими завданнями.

Перевірки етапу ПІБ: **399 Python passed**, **31 Node passed**, **82 Chromium-сценарії пройшли** (72 наявні + 10 нових); після уточнення підсвічування повторно пройшли 10 сценаріїв ПІБ. Два наявні deprecation-попередження Starlette/httpx та AnyIO збережені, pageerror немає. Нові tests/test_name_cases.py, tests/test_name_case_migration.py, tests/js/name_cases.test.cjs, tests/browser/name_cases.cjs охоплюють словники/стать, пріоритет персональних форм, stale/autofill, ручні зміни, пов'язане створення/rollback, режими/помилки/повтори Excel, збереження даних при міграції, захист адміністративних дій та чернетки форм. Старі фікстури явним чином доповнено статтю, каталог 54 полів залишено без нової колонки sex.

Python запускався з ізольованого /tmp/project2-staff-tests із app-symlink і PYTHONPATH=/workspace/project_2: `/workspace/project_2/.venv/bin/python -m pytest /workspace/project_2/tests/ -q`. Нові SQLite-файли/backup створюються лише у tmp_path; браузерний сервер використовує SQLite у пам'яті та випадковий тестовий admin-токен. Команди Node/Chromium — попередні; окремий новий браузерний етап: `COLUMN_STAGE=name_cases`.

Перевірка локального dev-admin: **417 Python passed**, два наявні deprecation-попередження. У tests/test_name_cases.py додано 18 перевірок: повний локальний цикл редактора/Excel без токена та CSRF, IPv4/IPv6 loopback, відхилення LAN/зовнішнього Host/forwarded/cross-site, відновлення захисту без перемикача та збереження авторизації/CSRF для нелокальних клієнтів навіть з увімкненим перемикачем. Робочу БД не використовували; JavaScript/шаблони й сервіси не змінені.

## Архітектурний аудит та рефакторинг

Перевірено всі п’ять активних роутерів, сервіси осіб, штатної історії, таблиць, подій, тестове засівання та діагностичні модулі. Карта проблем до змін: предметні ORM-запити в роутерах; невикористаний PersonRepository; власні SessionLocal в подіях; commit без однакового rollback-захисту осіб/ПІБ/звань; спільний вибір історії через залежність picker від сервісу таблиці; взаємна залежність staff_service/staff_import через локальний імпорт валідатора; імпорт templates із сусіднього роутера; зламане невикористане CommonPersonFunc.update_person і діагностики із запитами під час імпорту.

Виконані етапи:

1. Підключено PersonRepository до створення/редагування й читання осіб, ПІБ/звань і засівання. `person_read.py` готує дані сторінок; сервісні записи мають service_transaction і можливість commit=False.
2. StaffRepository містить доступ до структури/версій/посад/призначень, staff_read.py — сценарії читання. Створення структури перенесено з роутера до StaffService. Чинний write_unit із BEGIN IMMEDIATE/revision/rollback збережено. Спільну валідацію реквізитів винесено до position_validator; шаблони налаштовує app/templating.py.
3. PositionTableRepository містить joins/фільтри/сортування таблиці; SQL більше не будується в роутерах і кадрових/табличних сервісах. history_selection спільний для таблиці та picker. Форматування значень і підготовка варіантів фільтрів залишилися у сервісі читання.
4. EventRepository містить SQL подій; PersonEventService отримує зовнішнє db=, не commit/rollback/close його. Окремі виклики через session_factory сумісні. Невикористаний зламаний update_person видалено після перевірки всіх згадок, фабрику паспорта залишено; діагностики запускаються лише явно через main.

Моделі, схема/SQLite-тригери, точні дати подій і штатних періодів, неповні предметні дати, системний UTC, кадрові правила й URL-контракти не змінені. Jinja2/JavaScript/CSS не редагувалися. Сесійний життєвий цикл і правила складання транзакцій — [ARCHITECTURE.md](ARCHITECTURE.md#єдині-правила-транзакцій).

Обмеження: ORM-колекції картки залишаються lazy; єдиний активний ПІБ/звання не закріплено новими обмеженнями БД; помилки старих person-роутерів не уніфіковано. Сервісний контракт списку конфліктів збережено; у новому редакторі подій межі періодів уже включні, а одна попередня відкрита подія може завершуватися атомарно. Прямі ORM-запити в окремих CLI-довідниках app/seeds залишено в межах їхнього чинного транзакційного сценарію. Для вже flush-нутих сторонніх змін не покладатися на pending-guard: спільний запис вимагає явного зовнішнього власника й commit=False/db=.

Перевірки на ізольованих SQLite (тимчасові файли та БД у пам’яті), без запису до робочої БД:

| Перевірка | До змін | Після змін |
| --- | --- | --- |
| Python, явний каталог tests/ | 342 passed | 363 passed |
| Node, tests/js/*.test.cjs | 25 passed | 25 passed |
| Повний Chromium, tests/browser/column_visibility.cjs | 72 сценарії | 72 сценарії |

Додано 21 регресію в tests/test_service_transactions.py: rollback Person+ПІБ і перемикання активності, історія звань/ПІБ та видалення, єдиний commit спільної операції Person+Name+Rank+Event, зовнішній rollback, створення/зміна/читання/видалення подій, конфлікти, підтипи, точні дати, відмова БД й безпечний імпорт діагностик. Етапи: 121 Python (особи), 44 Python + 5 Chromium (штат/форми), 126 Python + 72 Chromium (таблиці), 133 Python (події), потім повні набори. Два попередні deprecation-попередження Starlette/httpx та AnyIO лишаються; помилок JavaScript у браузерних перевірках немає.

Фактичний повний Python-запуск: у `/tmp/project2-staff-tests` з app-symlink і `PYTHONPATH=/workspace/project_2` виконано `/workspace/project_2/.venv/bin/python -m pytest /workspace/project_2/tests/ -q`. Це ізолює відносну project2_test.db; нові транзакційні тести також створюють власну tmp_path SQLite. З кореня: `node --test tests/js/*.test.cjs` та `PYTHON=.venv/bin/python CHROMIUM_PATH=/usr/bin/chromium node tests/browser/column_visibility.cjs`. Статично звірено незмінність HTTP-сигнатур і write_unit, відсутність commit/rollback/close у репозиторіях та циклів runtime-імпортів (TYPE_CHECKING-посилання ORM виключено).

## Версії штатів та історія: поточний етап

Реалізовано StaffStructure → StaffVersion → Position → PersonAssignment; поточний стан — вибірка на дату, без дублюючої таблиці. На /person-positions є вибір версії/дати, новий трирядковий пошук людей і модальне підтвердження переведення; зайнята іншою людиною посада не звільняється автоматично. /staff/history дозволяє внесення заднім числом, виправлення запису й реквізитів конкретної посади, явне атомарне закриття версії та її призначень.

Імпорт кнопкою «Завантажити штатну структуру»: тільки positions з чинними заголовками; попередня перевірка, окреме підтвердження, одна транзакція, захист повтору. Нові версії вакантні, старі не закриваються й не перезаписуються автоматично. Поля дат подій лишаються точними Date; ORM і SQLite відхиляють неповні дати, історичні події доступні навіть без відомих посад. Мінімально виправлено наявні помилки створення/редагування/читання подій, потрібні для backdated сценаріїв.

Повні правила, схема, джерела даних, межі SQLite, формат імпорту й ручні команди пересоздання/засівання — [STAFF_HISTORY.md](STAFF_HISTORY.md). **Наявна БД не пересоздавалася.** Новому коду потрібна нова схема; create_all не мігрує стару. Засівання довідників тепер не створює штат без явно вказаних назви/дат.

Перевірки поточного етапу: **341 Python passed**, **25 Node passed**, **67 сценаріїв Chromium пройшли**, без pageerror; два наявні deprecation-попередження Python-бібліотек. Усі SQLite — тимчасові/в пам’яті. На актуальному reference_data.xlsx два засівання дали однакові 1 синтетичну версію, 10 посад, 15 людей, 0 призначень. Сумісність колонок/фільтрів/пресетів/копіювання/Undo перевірена браузером; Undo вигляду не скасовує кадрових операцій.

### Збереження чернеток форм /staff/history

Виправлено втрату введених даних після помилки. Звичайний POST переходив на окрему сторінку помилки; тепер JavaScript надсилає форми через fetch, а сервер для них повертає JSON з причиною/полями. При неправильних датах, конфлікті історії, stale revision, повторному номері та збої мережі військовослужбовець/посада/дати й інші чернетки лишаються в тих самих відкритих формах. Є швидкі клієнтські перевірки, підсвічування/фокус і повідомлення біля форми; серверна валідація незмінна. Після успіху сторінка оновлюється серверними даними й повідомленням. Охоплено також редагування версій/посад, закриття версії та створення структури.

Перевірено на ізольованій SQLite: **342 Python passed**, **25 Node passed**, **10 Chromium-сценаріїв пройшли** (history_forms + staff), без pageerror. Моделі, схема БД і бізнес-правила не змінені; повний браузерний набір повторно не запускався. Причина, контракт і обмеження описані в [STAFF_HISTORY.md](STAFF_HISTORY.md#помилки-форм-історії).

## Часткова реалізація та плани

- **Події:** моделі, довідники, валідатори та сервісні методи існують; вебмаршрутів немає, календарного UI немає. Сервіс створення/редагування та незалежного читання історичних подій перевірений, але це ще не завершений календарний модуль.
- **Паспорти та історія служби:** доступні для читання в таблиці посад за погодженим правилом вибору записів, моделі підтримують неповні дати й спільну ORM-перевірку; фабрика паспорта приймає компоненти або стару точну дату. Повного CRUD через підключені роутери немає.
- **Повна картка:** вкладки «Документи», «Сім'я», «Освіта», «Особисті розпорядження» реалізовані; «Події» лишається незавершеною; «Посада» читає поточне призначення/історію та веде на /staff/history. Штатними призначеннями керує окрема сторінка `/person-positions`.
- **Пошук:** `search_person.html` не підключено; це не реалізована сторінка `/search`.
- **Зберігання налаштувань:** пресети та історія реалізовані локально в браузері й ізольовані за ID таблиці. API, персональне серверне збереження, авторизація та синхронізація між пристроями не реалізовані; є async-інтерфейс `PresetStorage` для майбутньої заміни. На робочих сторінках компонент поки підключено лише до таблиці посад.
- **Заплановано в [IDEAS.md](../IDEAS.md), але не реалізовано як завершені модулі:** табличний редактор і вставлення діапазонів Excel, користувацьке багаторівневе сортування, повний журнал змін із користувачем та відновленням, PostgreSQL, предметні рапорти Word, авторизація/ролі й резервне копіювання.

`IDEAS.md` частково відстає від коду: неповні дати, модуль дат і призначення на посади вже мають реалізацію та тести. Ядро DOCX описане вище. Наявність залежності PySide6 не підтверджує реалізацію desktop-застосунку.

## Відомі проблеми за кодом

Наведені невідповідності залишено поза функціональними змінами архітектурного рефакторингу. Попередній дефект redirect створення усунуто новим екраном успіху; наведені нижче сторонні проблеми залишилися поза змінами цієї функції.

| Ділянка | Проблема та наслідок |
| --- | --- |
| `app/templates/person_detail.html` | Посилання «Видалити» веде на `/persons`; видалення людини не виконується, відповідного маршруту немає. |
| `app/templates/person_full_info.html` | Некоректну стару модальну форму ІПН та діагностичний TESTING/ORM-блок прибрано під час оновлення анкети. |
| Роутери ПІБ, звань і повної картки | Обробка ValueError непослідовна: додавання/редагування звання повертає 400, але відхилене видалення історії може повертати 303 без пояснення, а частина інших помилок не перетворена на HTTP-відповідь. Форми /staff/history окремо обробляють 409 зі збереженням чернеток. |
| `service_person_create.py` + `persons.py` | Базова форма не редагує латинські поля, але POST передає їх як `None`, а `update_person` записує їх у поточний ПІБ. Отже, таке редагування може очистити латинські варіанти. |
| `PersonName` / `PersonRank` і сервіси історії | Правило одного активного запису підтримується логікою з вибором `.first()`, без відповідного унікального обмеження БД. У `/person-positions` неоднозначність тепер дає порожні поля й попередження без дублювання рядків; сторонні JOIN-вибірки ще можуть дублювати їх. |

Старий шаблон `search_person.html` також звертається до вже відсутніх `person.pib`, `rank`, `position`, `phone`, `status`; підключеного маршруту він не має. `app/routers/person_service.py` не оголошує router і більше не імпортується app/main.py.

## Робочі команди та межі перевірок

Нижче наведено загальні команди проєкту. Результати фактичних перевірок засівання людей і компонента колонок наведено в окремих підрозділах; це не перевірка всіх сторінок і сервісів.

З кореня репозиторію, у вибраному Python-середовищі:

```sh
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
python -m pytest tests/
```

`requirements.txt` містить зафіксовані версії та має UTF-16-кодування. У коді використано синтаксис об'єднань типів і `datetime.UTC`; потрібен Python 3.11 або новіший з урахуванням сумісності залежностей. Точної версії інтерпретатора окремим файлом не закріплено.

Запуск сервера сам не викликає `init_db` чи seed. Для **нової порожньої** БД створення таблиць виконує `python -m app.database.init_db`; довідники завантажує `app.seeds.seed_structure.seed_all_structure(db)` з переданою сесією. Для наявної БД зі старої гілки `create_all` не оновить старі таблиці до поточних моделей. Автоматичних міграцій немає; збереження та перенесення існуючих даних потребує окремого завдання. Не використовувати reset як міграцію.

| Перевірка | Файли та охоплення |
| --- | --- |
| Базові дані й історія ПІБ | `tests/test_create_person.py`: створення з/без ІПН і дати, додавання історії, часткове редагування запису. |
| Неповні дати | `tests/test_birth_date.py`: календарні межі, форматування, створення й оновлення часткових компонентів. |
| Посади | `tests/test_person_positions.py`: фільтри, порожні значення, сортування, URL-параметри, рендеринг, перенесення та звільнення. |
| Валідатори | `tests/test_person_validator.py`, `tests/test_event_validator.py`: окремі правила полів; це не наскрізна перевірка модулів паспортів або подій. |
| Колонки | `tests/test_table_columns.py`: метадані, системна колонка, заголовки/комірки, опис URL-фільтрів. `tests/js/`: стан, сховище, пресети, фільтри та історія. `tests/browser/column_visibility.cjs`: базові, поетапні й наскрізні сценарії. |

`tests/test_service_transactions.py` перевіряє CRUD/активацію історії ПІБ і звань, події, атомарність та сторінки осіб. Redirect створення тепер перевіряється з переходом на наявний екран успіху. `test_validate_names_preserves_original_case` містить assert збереження регістру; нові набори відмінків/міграції описані вище.

Для тестів слід явно вказувати каталог `tests/`: кореневий `test_seed_positions.py` при імпорті записує довідник у **робочу** БД. Фікстура `db` видаляє та створює таблиці `project2_test.db` перед кожним відповідним тестом. Під час перевірки Checkbox Tree Python-тести виконано з тимчасового робочого каталогу, щоб ізолювати файли SQLite; браузерний сервер використовував БД у пам'яті.

### Централізований каталог полів

Реалізовано 55 інформаційних колонок: штатна посада (11), звання (10), особисті дані (10), служба (6), документи (6), системні дані (12). Із «№» та формою призначення — 57; попередні 12 видимі типово. Перелік кожного поля, моделі, атрибута, типу, nullable, фільтрації та сортування — у [TABLE_FIELDS.md](TABLE_FIELDS.md).

`app/table_fields.py` містить повторно використовувані визначення, `app/table_columns.py` — вибір груп/ключів і перевизначення для конкретної таблиці. Додавання поля з каталогу не потребує ручної предметної гілки в HTML. Одержання значень/форматування на сервері; дозволені SQLAlchemy-джерела явно визначені, довільні клієнтські ключі не перетворюються на SQL.

Для ПІБ, звання, паспорта й служби погоджено: єдиний запис → він незалежно від активності; кілька → єдиний активний; немає → `-`; неоднозначність → `-` і попередження. Звання й наказ беруться з одного PersonRank. Базова вибірка та список людей для призначення не дублюють рядки через історію. Правила зберігання/редагування історії не змінювалися.

41 скалярне поле та шість дат мають каскадні фільтри. Всі 55 полів мають типізоване однорівневе сортування. Вісім точних системних DateTime сортуються без втрати часу, фільтрацію для них відкладено. Порожні значення показуються як `-`, відомі частини дат — спільним форматтером з `_`. Нові фільтри використовують той самий URL-контракт і filter_order; приховування реально очищає відповідний фільтр, undo відновлює його. Старі пресети збережено без зміни формату чи перезапису.

Перевірки на поточному коді: **309 Python-тестів**, **23 Node-тести**, **51 сценарій Chromium** — усі пройшли. Python-запуск виконано з окремого тимчасового каталогу з посиланням на app та PYTHONPATH репозиторію; стара фікстура db працювала лише з тимчасовим файлом. Нові тести каталогу й браузерний сервер використовують SQLite в пам’яті зі штучними даними. Робочі SQLite-файли не пересоздавалися. Є два наявні deprecation-попередження сторонніх бібліотек Starlette/httpx та AnyIO.

`tests/test_table_field_catalog.py` охоплює повноту атрибутів моделей, унікальність/незалежність конфігурацій, одиничні неактивні та всі неоднозначні випадки чотирьох історій, відповідність звання/наказу, вакансії, ПІБ з пропущеними частинами, дати, фільтри/сортування, захист allowlist і HTML-попередження. Лічильник SQL підтвердив: один запит для результату/варіантів без активних фільтрів, три за двох активних фільтрів, незалежно від кількості людей; окремо один запит для форм призначення. `tests/browser/catalog.cjs` додає п’ять сценаріїв меню/даних/фільтрів/дат/старих пресетів; попередні 46 сценаріїв також пройшли, включно з Drag & Drop, resize, історією, сортуванням і справжніми POST-призначеннями. Помилок JavaScript не виявлено.

Обмеження: події й підподії залишено поза етапом за уточненням користувача; не додано відсутніх у моделях реквізитів наказів/підстав. Немає фільтрації системного часу, нового CRUD документів/служби чи показу повної історії в одному рядку. Не змінено схему БД або ORM-моделі. Навантажувального тесту великих баз немає; вибірка й варіанти без нової пагінації, неповні дати — SQLite adapter, браузерні перевірки — Chromium. Команди повних перевірок наведені нижче у розділі дат; окремий браузерний етап запускається через `COLUMN_STAGE=catalog`.

### Універсальні предметні дати та системний час

Народження, дати паспорта, наказу про звання та історії служби підтримують незалежно невідомі частини. Для останніх п'яти дат додано 15 nullable Integer; старі Date залишаються проєкціями повних значень. Компоненти є джерелом даних, пропущені частини — NULL, форматування — один `_` для кожної невідомої складової. `PartialDateMixin` перевіряє й синхронізує значення при ORM insert/update. Уточнення дати наказу змінює існуючий запис звання; новий запис лише через уточнення не створюється.

Схему SQLAlchemy змінено за погодженням для поточного етапу розробки без Alembic та перенесення старих тестових даних. **Існуючі файли SQLite не змінювалися й не пересоздавалися.** Для роботи оновленого застосунку потрібна нова БД поточної схеми або ручне пересоздання вибраної тестової. `create_all` не оновлює старі колонки; seed-команди перевіряють схему перед записом. Точні команди, перевірка захисту файлів і наслідки `--recreate` — у [DATE_SYSTEM.md](DATE_SYSTEM.md#створення-та-повторне-засівання).

Спільний компонент введення використовується у формі людини та модальних формах додавання/редагування звання. Є клієнтська календарна перевірка та серверні 400 для некоректних дат; підтримано старий точний POST `rank_order_date`. ПІБ, дати та системні часові позначки не додаються до пресетів: вони зберігають лише видимість/порядок колонок. Повних вебформ паспортів та історії служби не додано.

Таблиця посад має 56 колонок, типово видимі 12. Шість предметних дат (повний перелік у [TABLE_FIELDS.md](TABLE_FIELDS.md)) використовують ті самі меню, possible-match фільтри, шість пріоритетів і сортування невідомих частин після відомих. Дата наказу типово прихована, її можна ввімкнути Checkbox Tree. Кожна дата має власні URL-фільтр і пріоритет. Приховування очищає лише її фільтр; undo/redo й браузерні Back/Forward відновлюють узгоджені колонки та серверну вибірку. Відсутній вибраний запис людини/звання/паспорта/служби не вважається наявним записом із невідомою датою. Старий ключ `/persons?sort_by=birth_year` продовжує використовувати спільне сортування повної дати.

Для possible match перевіряється існування сумісної календарної дати. `29.02._` не відповідає лише невисокосному року. `_._._` може відповідати умовам, якщо поле дозволяє неповноту. Пріоритет місяць/день/рік — календарне сортування, не пошук найближчого дня народження.

`PersonEvent` лишається точним SQL Date: початок обов'язковий, кінець/наказ необов'язкові, задані неповні значення не приймаються. `HistoryModel` і UTC-default/onupdate DateTime не змінено; SQLite повертає naive значення, відображення явно позначає UTC. Звичайні форми не приймають системні часові позначки. Audit Log не реалізовано.

Перевірки виконуються на нових тимчасових SQLite/Excel зі штучними даними, Python-набір — з тимчасового робочого каталогу для ізоляції старої фікстури `db`, браузерний сервер — SQLite в пам'яті. Поточні команди:

```sh
python -m pytest tests/ -q
node --test tests/js/*.test.cjs
PYTHON=.venv/bin/python CHROMIUM_PATH=/usr/bin/chromium node tests/browser/column_visibility.cjs
```

До розширення каталогу полів (попередній етап): Python — **272 passed**, JavaScript: **23 passed**, Chromium: **46 сценаріїв пройшли**. У тестовому середовищі залишаються два попередження про застарілі інтерфейси Starlette/httpx і AnyIO, без падінь. `tests/test_partial_date_models.py` перевіряє всі 8 комбінацій відомих компонентів для кожної з 5 нових дат, точні проєкції, очистку, rollback помилкового запису, сортування, legacy-ввід і реальні HTTP-форми. `tests/test_database_commands.py` перевіряє захист існуючих/не-SQLite файлів, відмову старій схемі без змін, rollback довідників та повторне окреме засівання людей. Три нові сценарії `tests/browser/domain_dates.cjs` перевіряють реальне редагування/уточнення дати звання, дві одночасні дати з незалежними пріоритетами та приховування/undo/redo/Back. Пройшли також попередні 43 сценарії колонок, пресетів, Drag & Drop/resize, каскаду, призначень, історії й дат; помилок JavaScript не виявлено.

Окремо на актуальному кореневому Excel в новій тимчасовій SQLite двічі виконано повні CLI-послідовності: 7 типів, 15 підтипів подій, 21 звання, 10 посад, 15 людей, 15 ПІБ і 15 записів звання після обох запусків. Людей створено 15, повторно 0; повторно пропущено 15, помилок немає. Відсутні в Excel дати наказу не заповнювалися; всі їхні компоненти в нових рядках NULL.

Обмеження: автоматичних міграцій/перенесення старих БД немає, перед запуском коду оператор вручну готує поточну схему. Прямі SQL/bulk-записи обходять ORM-перевірку дат. SQL-адаптер зараз SQLite; навантажувального тесту великих баз не виконано. Перевіряється Chromium. На тому етапі дефект redirect створення не виправлявся; нова форма ПІБ тепер усуває його. Інші сторонні проблеми перелічені вище.

### Засівання тестових військовослужбовців

Запускати вручну з кореня репозиторію у Python-середовищі з установленими залежностями, проти **вже підготовленої** БД з поточною схемою та довідником `Rank`:

```sh
python -m app.services.seed_test_people
```

За замовчуванням використовуються кореневий `reference_data.xlsx` та `data/database/project2.db`. Для іншого файлу або ізольованої БД:

```sh
python -m app.services.seed_test_people --excel /path/reference_data.xlsx --database /path/test.sqlite3
```

Команда сама не створює файл БД, таблиці чи звання та не входить до загального засівання довідників. Основна БД під час розробки цього імпортера не засівалася.

Правила вхідних даних:

- Аркуш `persons`, заголовки першого рядка: `surname`, `name`, `patronymic`, `tax_number`, `birth_day`, `birth_month`, `birth_year`, `rank`, `sex`. Рядок 2 — українські підписи, дані починаються з третього; повністю порожні рядки пропускаються, зайві колонки дозволені.
- ПІБ перевіряється спільним валідатором: прізвище та ім'я обов'язкові; непорожні частини мають 1–100 символів, підтримують літери Unicode, апострофи, дефіси та внутрішні пробіли. Регістр зберігається.
- Неповні дати дозволені згідно з моделлю; невідомі компоненти залишаються `NULL`. Неможливі календарні дати відхиляються, відсутні компоненти не доповнюються вигаданими значеннями.
- РНОКПП зберігається рядком із 10 цифр. В Excel рекомендований текстовий тип для збереження початкових нулів. Числові клітинки підтримуються; початкові нулі відновлюються лише за явного формату `0000000000`. Короткий номер у форматі `General` відхиляється. Формули, помилки Excel, дробові й логічні значення не приймаються.
- Хоча модель дозволяє `tax_number = NULL`, **ця команда вимагає РНОКПП**: ПІБ і дата не гарантують унікальності. Без нього рядок пропускається з поясненням. Жодного штучного ідентифікатора не створюється.
- Звання — існуючий `Rank.code` або називний відмінок без урахування регістру та зайвих пробілів. Невідомі чи неоднозначні значення відхиляються; нові звання автоматично не додаються.
- Кожен рядок перевіряється, наявні люди з тим самим РНОКПП не змінюються. Нові записи зберігаються транзакцією на рядок. Після помилки одного рядка інші продовжують оброблятися; успішні рядки залишаються збереженими. Повторний запуск безпечний.

Вивід містить кількість знайдених, створених, пропущених рядків, окремо кількість наявних людей та помилок. Пропущені = наявні + помилкові. Повідомлення містять номер рядка й причину без персональних значень. Код завершення: `0` — без помилок, `1` — помилки окремих рядків, `2` — проблема файлу, структури Excel або доступу/схеми БД.

Перевірено на оновленому Excel з коміту `45cbc8a`, лише в тимчасовій SQLite з поточними моделями та канонічним довідником звань:

| Запуск | Рядків Excel | Створено | Пропущено | Помилок |
| --- | --- | --- | --- | --- |
| Перший | 15 | 15 | 0 | 0 |
| Повторний | 15 | 0 | 15 | 0 |

Після обох CLI-запусків у БД залишилося по 15 записів `Person`, `PersonName`, `PersonRank`; для кожного звірено ПІБ, РНОКПП, всі компоненти дати та звання. Тимчасову БД видалено після перевірки. Автоматичні тести імпортера разом із регресійними `test_create_person.py` і `test_birth_date.py` запускаються командою:

```sh
python -m pytest tests/test_seed_test_people.py tests/test_create_person.py tests/test_birth_date.py -q
```

Результат: **56 passed**. Тести виконано з тимчасового робочого каталогу та `PYTHONPATH` репозиторію, щоб також ізолювати БД наявних регресійних фікстур. Охоплення: ідемпотентність, збереження наявних даних, початкові нулі, неповні/помилкові дати, некоректні рядки й Excel, невідомі/неоднозначні звання, відкат усіх записів людини після збою пов'язаного запису та коди завершення CLI. Повний набір тестів застосунку в цьому завданні не запускався.

### Перевірка колонок, пресетів та історії

На ізольованих даних пройшли:

- **23 Python-тести**: `tests/test_person_positions.py` і `tests/test_table_columns.py` (метадані, HTML, URL-контракт і чинні фільтри/сортування/призначення).
- **19 Node-тестів**: стан/міграція v1, UUID включно з HTTP fallback, пресети без штучного обмеження кількості, перевірки назв/конфліктів/застарілих ключів, ширини, адаптер фільтрів і п’ять станів історії.
- **35 сценаріїв Chromium**: 10 базових, 8 пресетів, 5 Drag & Drop/ширин, 3 URL-фільтрів, 6 історії, 3 наскрізні. Перевірено справжні POST-призначення після перестановки DOM і застосування пресету, збереження однорівневого сортування, повернення вилученого фільтра через undo, reload, звичайні Back/Forward, незалежність двох таблиць та відсутність `pageerror`.

Команди з кореня репозиторію:

```sh
python -m pytest tests/test_person_positions.py tests/test_table_columns.py -q
node --test tests/js/*.test.cjs
PYTHON=.venv/bin/python CHROMIUM_PATH=/usr/bin/chromium node tests/browser/column_visibility.cjs
```

Python-перевірки цього завдання виконано з тимчасового робочого каталогу, щоб не змінювати наявні файли SQLite; наведений звичайний pytest-запуск використовує тестову БД. Браузерний сервер підставляє SQLite в пам'яті й генерує тестові дані. Нових Python-залежностей чи frontend-фреймворків не додано, ORM-моделі та схема БД не змінювалися.

Браузерному runner потрібні Playwright для Node, Chromium, `curl` та залежності Python-проєкту. `CHROMIUM_PATH` можна пропустити, якщо браузер встановлений Playwright. Для окремого етапу можна задати `COLUMN_STAGE=presets`, `layout`, `filters`, `history`, `integration`, `dates`, `domain_dates`, `catalog` або `copy`. Runner використовує справжні Bootstrap CSS/JS із чинного CDN; TLS-перевірку не вимикає. Тестовий маршрут із двома таблицями реєструється лише в окремому тестовому процесі.

Обмеження: перевірено Chromium; інші браузери та повний pytest-набір у цьому завданні не запускалися. Drag & Drop призначений для перетягування заголовків, resize підтримує pointer-події й стрілки клавіатури на межі. При недоступному `localStorage` показується помилка збереження; збереження пресетів і стану після перезавантаження тоді не гарантується. Історія змінює лише вигляд і фільтри, а не дані про призначення; ширини й поточне сортування при undo/redo зберігаються.

### Копіювання та приховування з меню заголовка

Реалізовано спільний `TableSelection` у `app/static/js/table_selection.js`. Виділення: одна комірка, прямокутник мишею, Shift для розширення від опорної комірки, Ctrl/Meta для додавання окремих комірок і діапазонів. Escape очищає виділення. Ctrl/Meta+A та Ctrl/Meta+C не перехоплюються — це стандартні комбінації браузера. Клавіші редагування у формах, select, textarea та contenteditable не перехоплюються. Колонка форми призначення й заголовки не копіюються; номер рядка копіюється.

Лише кнопка «Копіювати» експортує поточне виділення. У меню заголовка додано «Виділити колонку» для вибору всіх її завантажених видимих комірок. Вертикальний drag по тексту прізвищ перевірено окремо; під час перетягування вимикається нативне текстове виділення, попередній текстовий діапазон очищається. Поруч розташований перемикач Excel/Word, типово Excel; формат зберігається окремо для кожного table-id. Excel — text/plain TSV; Word — справжня HTML-таблиця та одночасний text/plain. Табуляції/перенесення/лапки коректно екрануються для TSV, HTML екранується. Копіюються повні відображувані значення (включно з неповними датами й `-`), без кнопок, форм та іконок, лише у видимому DOM-порядку. Для Ctrl-діапазонів правило — спільний прямокутник із порожніми невибраними комірками всередині; приховані колонки пропускаються.

Clipboard API доповнено legacy copy-event/execCommand fallback. За доступності лише тексту в режимі Word показується «HTML для Word недоступний. Скопійовано лише текст TSV»; за повної відмови показується помилка. Обмеження залежать від браузера, HTTPS/localhost та дозволів; фактичне вставлення в настільні Word/Excel тут не перевірялося.

У меню заголовків (також дат і системних DateTime) додано «Приховати колонку». Дія проходить через чинний commitLayout/TableTimeline: Checkbox Tree оновлюється, лише власний активний фільтр реально знімається з URL, Undo повертає колонку й фільтр, Redo повторює приховування. Системна нумерація недоступна для приховування; остання інформаційна колонка захищена. Виділення очищається після зміни layout, зберігається під час resize. Пресети та формати зберігання layout/історії незмінні.

На попередньому етапі копіювання перевірено: повний Python-набір **310 passed**, Node **25 passed**, Chromium **60 сценаріїв пройшли**. Python — ізольований робочий каталог з app-symlink і PYTHONPATH, браузер — SQLite в пам’яті. Окрім попередніх 51 браузерного сценарію пройшли дев’ять нових у `tests/browser/copy.cjs`, включно з фактичним читанням text/html/text/plain з буфера Chromium і legacy HTML fallback. Помилок JavaScript немає; два попередні deprecation-попередження Python-бібліотек залишаються. Додано Node-тести TSV/HTML і Python-перевірку панелі та меню всіх колонок.

Команди — ті самі, що для колонок вище; окремий браузерний етап: `COLUMN_STAGE=copy`. Для іншої таблиці потрібні чинна конфігурація/макрос, keyed-комірки та підключення table_selection.js перед column_visibility.js; незалежність перевірена на двох тестових таблицях. Схема/моделі SQLite та кадрові сервіси не змінювалися. Повну систему тем не додано — лише семантичні CSS-змінні виділення.


Уточнення копіювання: перехоплення Ctrl+A/C видалене; зміна формату Excel/Word, fallback і збереження формату незмінні. Браузерні регресії перевіряють defaultPrevented=false для обох комбінацій, незмінність вибору комірок і відсутність виклику експортера, а також вертикальний діапазон та вибір усієї колонки кнопкою меню. Причину нативного виділення на знімку локального браузера не встановлено; на поточному коді вертикальний жест відтворено успішно. Зміни не застосовуються до /persons. Релевантні регресії після уточнення: 41 Python-тест, 25 Node-тестів, 11 Chromium-сценаріїв копіювання та 5 сценаріїв layout — пройшли. Повний Python/Chromium-набір повторно не запускався.

`reset.py` замінено безпечним керованим CLI зі staging/backup; `reset_test_db.py` залишається окремим руйнівним старим скриптом; `test1.py` і `test2.py` мають локальні Windows-шляхи та не є pytest-набором. Старі cloud-інструкції, створені для `main` з викликом `app.services.seed_all`, не відповідають `testing`: тут seed перенесено до `app/seeds/`, а вебточка входу — `app.main:app`.

## Як підтримувати цей документ

Після зміни можливості оновлювати її статус і відповідний рядок проблем; після фактичного запуску фіксувати команду та результат окремо від висновків читання коду. Нові побажання залишати планами, поки не з'явиться реалізація. Архітектурні зміни відображати в [ARCHITECTURE.md](ARCHITECTURE.md), постійні правила — в [AGENTS.md](../AGENTS.md).

## Географія та адреси

Додано місце народження до населеного пункту й окремі історичні адреси, спільне автодоповнення з серверним обмеженим пошуком, м’які matched/mismatch/unknown перевірки, ручне введення без довідника, іноземні адреси та індекси-рядки. Повна анкета має вкладку «Загальна інформація», незалежні форми, копіювання реєстрації у фактичну адресу й історію. Географічний довідник заповнюється повним reset; GUI-імпорту через /admin ще немає, контракт майбутнього Excel/CSV і міграція описані в [GEOGRAPHY.md](GEOGRAPHY.md). Автоматичного оновлення робочої БД не виконували.

Перевірки географії: повний Python-прогін — **429 passed**; після додавання перевірки повного місця народження/точних періодів окремий географічний набір — **10 passed**. Node — **31 passed**. Chromium — **5 нових географічних сценаріїв** і **10 наявних сценаріїв ПІБ/адміністрування**, без pageerror. Географічні Python-тести використовують тимчасові SQLite, браузер — SQLite у пам’яті; наявні регресійні Python-тести працюють зі своєю окремою project2_test.db, не основною БД. Міграція перевірена на окремих тимчасових файлах: збереження даних/тригерів, backup, повторний запуск і DDL rollback; робочу БД не мігрували.

## Повний reset тестової БД

Реалізовано [DATABASE_RESET.md](DATABASE_RESET.md): одна команда з preflight та явним RESET, dry-run без створення SQLite, --yes тільки для явного тестового шляху. Повний пакет словників і географії імпортується без GUI; штат — через staff_import із seed_config, люди та географічні дані атомарні. Коренева книга має 4 синтетичні особи й незмінені 10 посад; призначень без окремого assignments немає. Додано три таблиці provenance/city_district без зміни кадрових моделей. Повний імпорт і повторне засівання перевірено на /tmp SQLite; основну БД не скидали. Джерела з невизначеними зв’язками/manual_review не імпортуються.

Перевірки повного reset: **450 Python passed**, **31 Node passed**, **10 Chromium-сценаріїв ПІБ/GUI-імпорту + 5 географічних**, без pageerror; два попередні deprecation-попередження. Нові 20 тестів reset охоплюють маленькі пакети, dry-run/скасування, preflight-відмову, staging rollback, backup/publish, lease/sidecars, idempotency, UUID→код, невизначені вулиці, міжкнижкові дублікати й явно датовані assignments. Повний реальний довідниковий пакет імпортовано двічі лише в /tmp: 36880 ПІБ, 327985 вулиць, решта кількостей збігається з validation; повторне засівання не створило записів. 4 людини, 4 місця народження, 8 matched-адрес, 0 автоматичних призначень. Backup повної тимчасової БД перевірено на schema/integrity/FK. Після оптимізації географія в нову БД ~13 с, повтор ~16 с, словники ~5 с; час залежить від машини. XML positions порівняно з попереднім Git-комітом: незмінний.

## Поштове представлення адрес і поля типів

format_address тепер скорочує українські адміністративні суфікси й стандартні типи без повторів, обробляє особливі/іноземні регіони та пропускає порожні компоненти. Короткий формат приховує громаду за наявності населеного пункту; extended=True показує її. Спільні editable datalist дозволяють стандартні, власні й порожні типи. Автодоповнення пропонує однозначний довідниковий тип і підтверджує заміну непорожнього поля. Власні типи зберігаються в чернетках, історії й при копіюванні адрес. Змін схеми, повторного імпорту й reset немає; SQLite зберігає повні значення. Деталі — [GEOGRAPHY.md](GEOGRAPHY.md#форматування-й-комбіновані-поля-типів).

Перевірки цього етапу: **489 Python passed**, у тому числі 39 нових перевірок форматтера/метаданих типів; після фінального уточнення окремо пройшли 49 географічних перевірок. Chromium geography — **7 сценаріїв**, включно з datalist, власними типами після помилки/копіювання/reload та підтвердженням заміни типу; pageerror немає. Схема, models, reference_data.xlsx, reset.py та імпортери не змінені.

## Очищення географічних форм

Додано доступні кнопки × у всіх видимих полях і «Очистити форму» з підтвердженням. Очищення працює з чернеткою тільки одного блоку, зберігає технічні дані й залежний текст, скасовує debounce та відкидає застарілі підказки. Порожні birthplace/адреси блокуються на фронтенді та сервері; типи/примітка/дати/ID самі по собі недостатні. Поточний запис, revision та історія при відмові незмінні. Схема, довідники та робоча БД не змінювалися, reset не запускався.

Перевірки очищення: **479 Python passed** (усі tests/, крім test_database_reset.py — reset не запускався), окремо 59 географічних/форматувальних перевірок; **10 Chromium-сценаріїв**, без pageerror. Додано 10 Python-перевірок порожніх створень/замін/HTTP/незмінності історії та розширено браузерні перевірки очищення полів/типів/дат, підтвердження, технічних даних, локальності очищення й запізнілих підказок. Два наявні deprecation-попередження залежностей залишилися.

## Контакти й оновлена анкета

Реалізовано PersonContact: кілька phone/email, оригінальні значення, нормалізовані дублікати в межах особи, окремі основні телефон/email, зняття основного, архів без видалення та revision. Контактні inline-форми зберігають чернетку при помилках, копіюють лише за кліком і оновлюють огляд без reload. Безпечна явна міграція, маршрути й обмеження описані в [CONTACTS_PROFILE.md](CONTACTS_PROFILE.md).

Повна анкета має компактну шапку з чесною фото-заглушкою, великим ПІБ та достовірними званням/службою/посадою. General — read-only огляд за замовчуванням; адресні редактори перенесено в addresses, контакти — contacts. Підтримано прямі hash/query переходи й оглядові посилання, історію ПІБ/звань/призначень, мобільні колонки/scroll вкладок; прибрано TESTING/ORM-блок. Дозволи й кадрові правила не змінені. Фото-upload, SMS/email-підтвердження, повна авторизація та незавершені вкладки залишаються майбутніми завданнями. Робоча БД/Excel/довідники не змінювалися.

Перевірки контактів/анкети: **518 Python passed**, **31 Node passed**, **26 Chromium-сценаріїв** (6 contacts, 10 geography, 10 name_cases), без pageerror; два наявні deprecation-попередження. 19 нових Python-перевірок охоплюють primary/архів/дублікати/міжособову ізоляцію/нормалізацію/помилки/rollback/профіль/міграцію. Мобільний viewport 375 px перевірено без горизонтального переповнення; пройшли чинні кадрові та reset-тести на ізольованих даних. Основну БД не мігрували й не скидали.

## Жетон, накази, хронологія, Міражі й текстовий пошук

Реалізовано nullable Person.personal_number без історії/унікальності, необов’язкові точні накази PersonAssignment, вузьке спільне редагування та явне звільнення з посади (assigned_to включно = effective−1). Переведення зберігає два записи, закриття версії не вигадує наказ. Повна анкета має service-history з read-union штатних і незалежних записів; незалежні періоди підтримують неповні дати/revision, не створюють фіктивних штатів. Міраж окремий, не змінює офіційної зайнятості, підтримує reasoned cancel та signed атомарне оформлення. Є незалежний mirage-фільтр та оглядова позначка.

«Містить текст» виконується на сервері з NFC/casefold/параметрами, працює з ручними адресами й існуючими фільтрами/сортуванням/датою. Додано приховану за замовчуванням computed full_address; каталог — 55 інформаційних полів. Приховування/Undo/Redo враховує contains-ключі. Окрема адитивна міграція, актуальні моделі/guards — [SERVICE_CHRONOLOGY.md](SERVICE_CHRONOLOGY.md). Робоча SQLite й довідники не змінювалися; reset не використовувався для її оновлення. Явне зв’язування старого незалежного запису з пізніше завантаженим штатом залишене наступним етапом, без автоматичного name-match.

Перевірки цього завдання: **537 Python passed**, після останнього read-only уточнення виду служби — **38 focused passed**; **32 Node passed**, **102 Chromium-сценарії пройшли**. Етапні результати й повний перелік файлів — [SERVICE_CHRONOLOGY.md](SERVICE_CHRONOLOGY.md). Перевірено backup/idempotency/DDL rollback окремої міграції, незмінність старих тригерів/дат, атомарність переведень і Міражу, signed snapshot/revision, Unicode та сумісність таблиць/історії/копіювання. Робочу SQLite не змінювали; commit/push не виконували.

## Підстави військової служби та довідник ТЦК та СП

Реалізовано окремі `person_service_bases` з видами mobilization/contract, редагованою історією та максимум одним явно поточним записом. Дати мобілізації, підписання/початку контракту та наказу — незалежні точні Date або NULL. На вкладці «Загальна інформація» вид служби береться лише з нової таблиці; старий service_type не переноситься й не визначає його автоматично. Вкладка `#service-bases` зберігає чернетки при помилках. Нові форми не створюють штатних/незалежних призначень або Міражів.

Незалежний `tcc_offices` має текстові область/населений пункт, ієрархію, активність, revision та нормалізовану унікальність; не залежить від geo_units. Назва з документа й optional FK співіснують, matched/mismatch/unknown та ручна перевірка зберігаються окремо. Оновлення довідника не переписує персональних формулювань. `/admin/tcc` використовує чинний admin/CSRF-захист; доступні пошук, ручний редактор/деактивація, порожній шаблон, preview й атомарний повторно виконуваний Excel-імпорт із підтвердженням оновлень. Вигаданих установ і автоматичного засівання немає.

Формат Excel, повна карта файлів, транзакції та команда адитивної міграції з backup — [SERVICE_BASES.md](SERVICE_BASES.md). Шаблон — [templates/tcc_offices_empty.xlsx](templates/tcc_offices_empty.xlsx). Робоча БД не мігрувалася й не скидалася. Для вже наявної попередньої схеми потрібен явний `python -m app.database.migrate_service_bases --database data/database/project2.db` після зупинки сервера; попередні міграції залишаються окремими етапами. Не реалізовано автоматичну конвертацію старого service_type, часову реконструкцію підстав або повну систему користувачів/ролей.

Перевірки етапу: до змін **537 Python passed**; фінально **582 Python passed** (45 нових), **34 Node passed**, повний Chromium-набір **107 PASS-сценаріїв**, без pageerror; після останньої перевірки некоректних ID додатково повторно пройшли всі 5 нових браузерних сценаріїв. Збережено регресії кадрової історії, імпорту штату, Міражів, таблиць/фільтрів/сортування/копіювання/Undo-Redo та повної анкети. Окремо перевірено backup/ідемпотентність/DDL rollback/maintenance lease міграції. Усі дані ізольовані й синтетичні. Два наявні deprecation-попередження залежностей залишилися; compileall, JS syntax і git diff --check пройшли.

## Інфраструктура документів і персональних облікових записів

Реалізовано DocumentType, PersonDocumentState, PersonDocument, DocumentDetails, DrivingCategory, DocumentFile, DocumentAudit та окремі загальносистемні User/UserSession. Фізична наявність PRESENT/NEVER_OBTAINED/UNKNOWN, автоматична заповненість та копії незалежні. Основним типам NEVER_OBTAINED заборонено також у SQLite. Ручний статус admin потребує причини/revision, не змінює реквізитів або файлів; автоматичний видно завжди. Застаріле коригування після зовнішньої canonical-зміни виявляється fingerprint і не застосовується.

Є захищений JSON API, персональні cookie/CSRF/ролі, блокування невдалого входу, типізовані реквізити/дати, незалежні категорії/строки, заміна/архів з історією, кілька приватних файлів та immutable audit з автором/UTC/old/new. Passport і Person.tax_number не дублюються в нових реквізитах. Фільтри/needs-показники не вважають неотримані додаткові документи потребою внесення реквізитів/копій. Доступ після logout/деактивації/прострочення припиняється. Dev-admin не відкриває новий API.

**Документальний редактор уже реалізовано** у повній анкеті; керування користувачами, вбудований preview, поособові ACL, антивірус/повна структурна перевірка файлів, автоматичний crash-recovery/purge та аудит змін через старі кадрові маршрути ще не реалізовані. Новий API РНОКПП лише читає canonical номер; старі неавторизовані маршрути не видаються за персонально аудитовані. Поточний файл передається як захищене attachment; архів/логічне вилучення не знищує його. Повні правила, список модулів, конфігурація й команди — [DOCUMENTS.md](DOCUMENTS.md).

Міграція `python -m app.database.migrate_documents --database data/database/project2.db` — лише явно після зупинки сервера, з backup/lease/перевірками/rollback/idempotency. Вона не змінює Person/Passport чи чинні тригери, не визначає фізичну наявність за реквізитами й не створює користувачів/паролів. Перший персональний admin — окремий явний bootstrap_account через getpass. **Робочу SQLite не мігрували, не скидали та не засівали.**

Перевірки: до змін 582 Python passed, фінально **601 Python passed** (19 нових), **34 Node passed**, повний Chromium-набір **110 PASS-сценаріїв** без pageerror. Після фінальних уточнень повторно пройшли повний Python-набір і всі 3 нові браузерні сценарії. Бази SQLite та файли ізольовані; робочу БД не використовували. Перевірено також compileall і git diff --check. Два попередні deprecation-попередження залежностей залишилися. Commit/push у цьому етапі не виконувалися.

## Спільна навігація та інструменти обох таблиць

Додано компактну навігацію справжніми маршрутами на чинних сторінках, активний розділ і мобільний scroll. Штатка має логічні групи керування, прокручувану область до 78dvh з доступним нижнім горизонтальним скролбаром і sticky headers. Меню в viewport використовують native top layer без зміни DOM-зв’язків/старих обробників. Основні фільтри на мобільному початково згорнуті зі збереженням значень. Довгі меню мають власну обмежену прокрутку.

`/persons` використовує той самий ColumnController, пресети, drag/resize, копіювання/виділення та локальні налаштування. Нова конфігурація для семи наявних полів не змінює SQL/сортування або каталог штатки. Є режими клітинок, цілих рядків і кількох колонок, Ctrl/Shift та очищення. Native Ctrl+A/C і копіювання лише кнопкою залишилися. У штатці анкету офіційно призначеної особи відкриває окрема іконка біля номера рядка з tooltip «Відкрити анкету»; ПІБ і номер залишаються текстом для виділення/копіювання. У вакансій іконки немає. Посилання офіційної особи та окремих Міражів використовують реальні person_id.

Перенесення посилання на іконку перевірено: 64 релевантні Python-тести, 37 Node-тестів і 21 Chromium-сценарій (workspace/copy). Покрито текстовий ПІБ, копіювання Excel/Word без іконки, незмінність виділення/редактора та person_id після фільтрації/сортування. Дані перевірок ізольовані від робочої БД.

**Висота всіх рядків одночасно:** 28/40/64 або власні 24–180 px. Базовий та індивідуальний шрифт колонок, масштаб 75–125% без CSS transform і локальні заливки зберігаються окремо для кожної таблиці. Кольори прив’язані до Person/Position ID і ключа колонки, не порядку після сортування. Оформлення не змінює дані, фільтри чи кадрові статуси; старі layout/preset/history сумісні. Як і ширини, нове оформлення не входить до layout/filter Undo-Redo або пресетів.

Призначення показуються компактно. Редактор відкривається явно, лише один одночасно; згортання зберігає чернетку/помилки й позначає її. Скасування потребує підтвердження та відновлює також hidden person_id/підпис picker і прибирає підготовлений token. Signed preview, перевірки та backend кадрових операцій не змінені. Повні механізми, обмеження та список файлів — [TABLE_UI.md](TABLE_UI.md).

Майбутні персональні «Міражі» зафіксовано як плани з власником User і окремими правами перегляду; поточний PersonPositionMirage не перебудовано. Ідея може поширитися на планування подій, але зараз не реалізована.

До змін: 601 Python passed. Після: **603 Python passed**, **37 Node passed**, **119 Chromium PASS-сценаріїв** без pageerror, включно з 9 новими workspace-сценаріями; останні повторно пройшли після фінальних уточнень. Перевірено 123 синтетичні посади, viewport 390/1700 px, sticky/dropdowns, висоту/шрифти/масштаб/заливки, збереження й скасування чернеток, кадрові операції, фільтри/пресети/Undo/copy та адміністративний захист. Інші браузери й вставлення в desktop Word/Excel окремо не перевірялися. Звичайні чернетки редактора живуть до навігації/reload; оформлення — у localStorage поточного браузера. Два попередні deprecation-попередження залишилися. Робочу SQLite, схему, ORM-моделі й кадрові сервіси не змінювали. Commit/push не виконували.

## ВЛК, поранення, нагородження, ДНК та проблемні питання

Реалізовано чотири незалежні історичні сутності та вкладки анкети: ВЛК, Поранення, Нагородження, ДНК. Окрема вкладка завдань показує ручні/автоматичні питання, непройдені ВЛК і журнал змін. Для нового API/редакторів потрібні чинні персональні сесія/роль і CSRF; доступний локальний GUI входу через наявний /auth/login. Старі сторінки не отримали глобальної авторизації.

ВЛК має NEEDS_EXAM/PLANNED/COMPLETED і необов’язковий зв’язок із пораненням. Поточна придатність читається лише з однозначного активного завершеного запису: ручний вибір має пріоритет та скасовується явно; однакові найновіші або відсутні дати дають попередження. Немає копії придатності в Person. Поранення може існувати без ВЛК/документів та мати позначку «ВЛК не потребує».

Кожне поранення створює одне автоматичне завдання щодо нагородження. Статус нагородження не закриває його: потрібні явне підтвердження, дата й реквізити подання або оформленого рапорту з короткою причиною. Подальші статуси не стирають подання. Ручне рішення щодо завдання має причину й не переписується автоматикою. Нагородження без поранення дозволено. ДНК містить лише номер конверта, точну дату здачі та частину зберігання, без генетичних відомостей.

Категорії документів поранення розділені, допускають кілька документів та копій; ВЛК і нагородження також мають предметні зв’язки. Використано чинні приватне сховище, персональний доступ до файлів та DocumentAudit. Предметні зміни мають окремий append-only PersonnelAudit з точним UTC. У каталозі 76 інформаційних полів, 21 нове типово приховане; стандартні 12 видимих колонок збережено, рядки штатки не множаться.

Робочу БД не змінювали. Потрібна явна `python -m app.database.migrate_medical --database data/database/project2.db` або окрема нова тестова БД; міграція має backup, перевірки схеми/FK, DDL rollback і повторний no-op. Нові факти не засіваються вигаданими даними. Схема, точні дати, API, правила, обмеження й список файлів — [MEDICAL_AND_AWARDS.md](MEDICAL_AND_AWARDS.md).

До змін: 604 Python passed. Після: **634 Python passed** (30 нових), **37 Node passed**, **126 Chromium PASS-сценаріїв** без pageerror. Перевірено також повторну міграцію/backup/rollback на tmp SQLite й декілька захищених копій синтетичних документів. Два попередні deprecation-попередження залежностей залишилися. Основну SQLite не видаляли/не мігрували; commit/push не виконували.

Відкладено обробку орієнтації/повороту/стиснення файлів, PDF.js, телефон/Wi-Fi/QR, рапорти/Word, загальну сторінку завдань усіх людей і глобальні ACL. Поточний перегляд копій — захищене завантаження через наявний файловий API, не вбудований viewer.

## Локальний opt-in без персонального входу

Додано PROJECT2_DEV_AUTH_BYPASS=1 для прямого loopback та явно обраної окремої PROJECT2_DEV_AUTH_DATABASE (test/dev SQLite). Тестового editor створюють окремою ідемпотентною командою `python -m app.services.dev_auth --database PATH`; HTTP не створює користувачів, основна БД не змінюється. /auth/me видає дані реального автора та CSRF без пароля, медичні вкладки одразу працюють із попередженням. LAN/proxy/чужий Origin, неправильна БД й запис без CSRF відхиляються. Права редактора, файли, аудит і бізнес-правила збережені; за відсутнього/нульового перемикача чинна авторизація незмінна. Інструкції PowerShell — [DOCUMENTS.md](DOCUMENTS.md#локальний-тестовий-режим-без-введення-пароля). Робочу БД не скидали/не мігрували, commit/push не виконували.

Перевірки цього етапу: **650 Python passed** (16 нових), **37 Node passed**, **8 Chromium-сценаріїв** (2 локального обходу та 6 чинного медичного режиму з входом). Python — ізольовані tmp SQLite; CLI init/двічі dev_auth перевірено на окремому /tmp файлі, ID автора не дублюється. Покрито CSRF, реального автора, документи/файли, вимкнення режиму, Host/peer IPv4/IPv6, Origin/proxy й неправильну БД. IPv6 policy перевірено ASGI-запитом; реальний IPv6 listener браузером окремо не запускався. Два попередні deprecation-попередження залишилися.

## Авторизацію відкладено: типовий вільний доступ

Історичний етап скасований Security 1.1. Нині вхід і CSRF обов’язкові; AUTH_ENABLED=0/відсутній та dev/admin flags не відкривають доступ. Нові анонімні запити не створюють спільного адміністратора; історичні користувачі й аудит не видалялися. Поточний стан — [SECURITY.md](SECURITY.md).

## ВЛК після поранення: рішення можна внести пізніше

Реєстрація поранення не вимагає рішення ВЛК й не створює MedicalExam. Поряд із injury_award створюється одне OPEN injury_vlk з етапом «Очікує рішення щодо ВЛК». Кнопка «Відкрити ВЛК» підставляє INJURY/реальний injury_id/NEEDS_EXAM; збереження незавершеного ВЛК лишає завдання відкритим. Будь-яке завершене пов’язане ВЛК закриває його; виправлення статусу/зв’язку перераховує обидва поранення, за відсутності завершених завдання знову OPEN.

«ВЛК не потрібна» потребує причини, зберігає Injury.exam_not_needed та завершений task з аудитом. Автоматика цього рішення не скасовує; є окрема дія скасування з причиною. Етапи обчислюються без нових колонок. Завдання типово показуються відкриті; завершені/скасовані лишаються під перемикачем історії. Поранення показує етап і посилання. Універсальний редактор не обходить явні рішення ВЛК. Нагородження, документи, активна довідка та вільний доступ не змінені.

Наявній SQLite потрібен лише унікальний індекс: `python -m app.database.migrate_injury_vlk --database data/database/project2.db` після зупинки сервера. Є backup/rollback/no-op; робочу БД автоматично не змінювали. Старі поранення отримують завдання при наступному збереженні пов’язаних фактів; читання/backfill не виконує записів. Подробиці — [MEDICAL_AND_AWARDS.md](MEDICAL_AND_AWARDS.md#влк-після-поранення-спочатку-рішення).

Перевірки цього уточнення: **663 Python passed** (9 нових сценаріїв), **37 Node passed**, **9 Chromium PASS** (3 нових injury_vlk та 6 чинних медичних). Покрито причину/явне скасування, prefill, відкриті/завершені/повторні ВЛК, зміну зв’язку, збереження ручного рішення, SQL-унікальність, атомарність рішення/аудиту, backup/no-op/DDL rollback індексної міграції та регресію нагороджень/документів. Тестові дані ізольовані, два попередні deprecation-попередження залишилися.

## Уточнений процес і редактор ВЛК

Додано INTERRUPTED тільки після PLANNED. Дати початку (чинний planned_on), завершення (ended_on), довідки (issued_on) і переривання незалежні, календарно точні або NULL. Перерваний запис не відновлюється: наступне проходження — новий запис/направлення без автоматичного копіювання документів. NEEDS_EXAM/PLANNED потребують поранення, документа-підстави або опису; PLANNED — також початку. COMPLETED потребує дати довідки, номера й придатності; INTERRUPTED — початку/дати/причини переривання. Старі неповні COMPLETED читаються й лишаються актуальними за чинним вибором, але редагуються лише із заповненими обов’язковими полями.

Контроль прив’язано до конкретного PersonnelTask.exam_id. Перше проходження за пораненням використовує injury_vlk, наступні/незалежні мають exam_vlk без дублів. Нове незавершене ВЛК не закривається старою завершеною довідкою; INTERRUPTED лишає питання відкритим. Явне «ВЛК не потрібна» не переписується; фактично відкритий медичний запис контролюється окремо. injury_award, документи/файли, дата PersonEvent та вільний доступ не змінені.

У ВЛК умовні поля за станом, `+ Новий запис`, початково згорнуті картки з короткими реквізитами й позначкою актуального; незавершені перед завершеними. Після успіху редактор очищується/згортається й показує Toast, помилка зберігає дані. FIT_SUPPORT відображається «Обмежено придатний», для офіційного тексту є централізований повний підпис. Генерацію рапортів/Word не додавали.

Для наявної БД потрібна явна `python -m app.database.migrate_vlk_workflow --database data/database/project2.db`: backup, перевірки/FK, транзакційне перенесення таблиці через SQLite CHECK, збереження ID/старих дат/revision/зв’язків, nullable нові поля й індекси, rollback/no-op. Робочу БД не змінювали. Деталі й обмеження — [MEDICAL_AND_AWARDS.md](MEDICAL_AND_AWARDS.md#узгоджений-процес-влк-і-контроль-окремих-проходжень).

Перевірки процесу: **678 Python passed** (15 нових), **37 Node passed**, **132 Chromium PASS** у повному наборі без pageerror. Нові 15 Python-тестів повторно пройдено після уточнення перевірок/збереження індексів міграції. Покрито три дозволені створення, обов’язкові поля/альтернативні підстави, переривання/нове направлення, незалежні майбутні дати, старі неповні COMPLETED й активний ручний вибір, індивідуальні контролі, короткий/повний FIT_SUPPORT, сортування, умовні поля/очищення/Toast/помилки та міграцію з посиланнями/backup/no-op/DDL rollback. Усе на ізольованих даних; два попередні deprecation-попередження залишилися. Commit/push не виконувалися.

## Поетапне розширення повної анкети

Завершено спільний lifecycle окремих записів: прихована форма, `+ Новий запис`, явне редагування, збереження чернетки при помилці, очищення ID/revision та згортання після успіху, один Toast унизу. Збереження не змінює активну вкладку й не перезавантажує всю сторінку. Медичне сортування незавершених/завершених ВЛК збережено. ПІБ/звання залишили модальні редактори; контакти, підстави служби та незалежна історія отримали узгоджене оновлення розділу. Поточні адреси/властивості не очищуються як нові історичні записи.

Точні предметні дати анкети вводяться та показуються у ДД.ММ.РРРР через спільний компонент із календарем; API/БД лишають Date/ISO, неповні дати й UTC-позначки збережені.

«Документи» використовує реальні DocumentType та серверні UI-схеми, існуючі операції й приватні копії. Доступні реквізити, незалежна наявність/комплектність/копії, історія, заміна, архівування, admin-коригування з причиною, кілька front/back/page файлів, журнал. Паспорт не дублюється, поточний РНОКПП читається з Person і має посилання на чинну форму облікових даних. Документальної міграції для UI не потрібно.

Реалізовано освіту, сім’ю та особисті розпорядження: три окремі таблиці, revision/належність запису, атомарне редагування й чинний PersonnelAudit. Адреси родичів зберігають оригінальний текст та optional GeoUnit ID, глобальні підказки/aliases, м’які matched/mismatch/unknown без обов’язкової ієрархії. Інтерфейс має компактні картки, спільні форми/дати/Toast та hash конкретного запису. Поля, обмеження й API — [PERSON_ADDITIONAL_RECORDS.md](PERSON_ADDITIONAL_RECORDS.md).

Підготовлено явну `python -m app.database.migrate_profile_records --database data/database/project2.db`: backup, перевірка попередньої схеми/integrity/FK/guards, тільки три нові таблиці, rollback і повторний no-op. На робочій БД не запускали; reset/commit/push не виконували.

Перед змінами: 678 Python passed. Підсумкова повна перевірка: **716 Python passed**, **41 Node passed**, **146 Chromium PASS** без pageerror: 132 сценарії загального набору + 3 точних дат + 3 документального GUI + 4 додаткових записів/hash + 2 локального dev-auth + 2 відкритого доступу. Python має два попередні deprecation-попередження Starlette/httpx та AnyIO. Тести використовують тільки ізольовану SQLite й тимчасове файлове сховище.

Залишено поза етапом: календарний UI подій, керування користувачами, поособові ACL, OCR/сканер/вбудований PDF.js, файли дипломів, автоматичне відновлення редакцій із журналу, генератор Word. Нові розділи не змінюють штатні призначення, історію служби, ВЛК або завдання.

Для браузерних тестів сервер тепер використовує окрему тимчасову файлову SQLite з незалежними підключеннями замість конкурентних Session на одному StaticPool-з’єднанні. Це усуває взаємний rollback паралельних тестових HTTP-запитів; production підключення не змінювалося. Перевірку редактора призначення узгоджено з чинним 200-мс захистом від випадкового кліку після drag/resize. Синтаксичні перевірки JS, CLI `migrate_profile_records --help` у проєктному Python-середовищі та `git diff --check` пройшли.

## Маска точних дат і нижній архів документів

`profile_dates.js` автоматично додає крапки після двох/чотирьох цифр, обмежує дату вісьмома цифрами, підтримує крапки у вводі/вставленні, редагування виділення й Backspace/Delete біля розділювачів. Неповна чернетка не показує помилки некоректної повної дати під час набору, але блокує submit; повна дата проходить календарну перевірку. Прихований ISO синхронізований; календар і незалежні неповні дати збережені.

Документи розділено на основний список і окремий нижній блок «Архівні документи» з розділювачем. Блок видно лише за ввімкненого прапорця й наявних архівних записів; архівування, копії, реквізити, дії й hash працюють через попередній API. Моделі, серверний API та дані через сортування не змінюються.

Перевірено: **43 Node passed**, **24 релевантні Python passed**, **22 Chromium PASS** (profile_dates — 4, document_ui — 4, additional_records — 4, geography — 10), без pageerror. Сценарії включають послідовний набір/крапки/ліміт цифр, Backspace/Delete, заміну фрагмента, реальне вставлення через Clipboard, календар/ISO, помилки дат, порожній архів/прапорець, порядок блоків, явне архівування й збереження копій та реквізитів після reload. Повний Python/браузерний набір цього невеликого етапу не повторювався; два попередні deprecation-попередження залежностей залишилися. Дані ізольовані; робочу БД, міграції/reset, commit/push не виконували. Деталі — [DATE_SYSTEM.md](DATE_SYSTEM.md) і [DOCUMENTS.md](DOCUMENTS.md).

## Документальний редактор, canonical РНОКПП та впорядковані копії

Реалізовано один верхній редактор із заголовками режимів, згортанням карток, Bootstrap-підтвердженням втрати чернетки та блокуванням переходів під час збереження. Поточний РНОКПП редагується без переходу до загальної форми, тільки через Person.tax_number з expected-value/revision/унікальністю/правами й old/new аудитом; оболонка документа лише через зміну номера не створюється, архівні знімки/копії не змінюються.

Черга JPEG/PNG/PDF підтримує кілька файлів, локальні мініатюри, вилучення з чернетки й стрілки. Після створення/редагування копії додаються послідовно зі свіжою revision; часткова помилка залишає ID і файли для повторення. request_id зберігається в наявному DocumentAudit та захищає від дублювання після втрати відповіді. У DocumentFile додано sort_order; чинний side збережено, нові копії використовують other. Перестановка активних копій перевіряє весь набір ID, власника, права й revision та має атомарний аудит.

Галерея використовує lazy-loading оригіналів через приватний file_id endpoint. Є Bootstrap Modal з фотографіями одного документа у збереженому порядку, навігацією, збільшенням і закриттям Escape/×. PDF залишається захищеним посиланням. Зменшені серверні мініатюри не генеруються; OCR/PDF.js/сканер не додані. Авторизація, файли, фізична наявність/комплектність, заміна та нижній архів не перебудовані.

Підготовлено явну адитивну міграцію з backup/maintenance/integrity/FK/rollback/no-op. Команда: `python -m app.database.migrate_document_file_order --database data/database/project2.db`. Вона додає sort_order/індекс і задає початкові номери за ID в межах документа, включно з вилученими копіями; не змінює шляхи, хеші, side, назви або фізичні файли. Startup не мігрує робочу БД.

Перевірки: **722 Python passed** у повному ізольованому tests/; **43 Node passed**; **11 Chromium PASS** (document_ui — 4, document_workflow — 1 наскрізний розширений сценарій, medical — 6), без pageerror. Додані Python-тести вузької зміни РНОКПП/аудиту/CSRF, порядку/власника/revision/rollback, квитанцій повторних завантажень, захищеного inline/вилучених файлів і міграції зі старими копіями/backup/no-op/DDL rollback. Браузер перевіряє три копії, втрату відповіді після запису та повтор без дублювання, modal/zoom/закриття/порядок після reload й захист чернетки. Після останніх уточнень додатково повторені цільові перевірки; два попередні deprecation-попередження залежностей залишилися. Робочу БД не змінювали, reset/її міграцію не виконували. Повні контракти — [DOCUMENTS.md](DOCUMENTS.md).

## Керування штатною структурою в адмініструванні

Новий блок «Штатна структура» на `/admin` веде до `/admin/staff`. Туди перенесено Excel-імпорт із preview/confirm, створення структури, виправлення версії, явне закриття та контрольоване редагування реквізитів посад. Є вибір структури/версії, повідомлення після операції та посилання «Відкрити штатку». Штатка зберігає щоденні призначення й усі механізми таблиці; `/staff/history` — історичні призначення та їхні редактори. Старі POST URL та їхні сервіси/перевірки збережено; адміністративні успішні redirect ведуть до admin/staff, історичні призначення — до історії, щоденні — до штатки. Алгоритми імпорту, ORM/SQLite, StaffService, ролі й авторизація не змінені. Новий GET застосовує наявний адміністративний доступ і поточний персональний вхід.

Перевірено **54 Python passed** на ізольованих SQLite (admin_staff, staff_history, person_positions); перед змінами 32 наявні тести staff_history також проходили. **31 Chromium PASS**: staff — 5, history_forms — 5, filters — 3, presets — 8, workspace — 10, без pageerror. Покрито розділення форм, імпорт/підтвердження/повтор, повернення до адміністративної сторінки, створення/правки/закриття, збереження чернеток, призначення, фільтри, пресети, копіювання, Міражі й вигляд таблиць. Синтаксис JS та git diff --check пройшли. Повний набір тестів цього UI-перенесення не повторювався; залишилися два попередні deprecation-попередження залежностей. Робочу БД/міграції/reset не запускали; commit/push не виконували. Деталі — [STAFF_HISTORY.md](STAFF_HISTORY.md).


## Створення та редагування подій зі штатки (2026-11-02)

Кнопка «Події» біля офіційно призначеної людини у /person-positions відкриває один Modal зі списком, створенням і редагуванням PersonEvent. Поля охоплюють тип/підтип, точні дати й тривалість, наказ, мету, місце, примітку та статус. Тип і підтип беруться з чинних довідників; неактивні значення не пропонуються новим записам, але зберігаються в історії. Несумісний підтип скидається.

NULL date_end/duration позначає відкриту подію «по сьогодні», без запису поточної дати при читанні. Для завершених періодів duration обчислюється включно. Нова подія з пізнішим початком може завершити одну попередню відкриту днем раніше; усі додаткові конфлікти, рівний/раніший початок щодо відкритої та спільний день завершених періодів відхиляються. Перевіряється також запропонований попередній період, тому суперечлива стара історія не приховується. Закриття й INSERT — одна транзакція, PostgreSQL серіалізує записи за Person; DB-відмова відкочує все.

Редагування зберігає event_id, виключає його з конфліктів і перевіряє відбиток початкових полів. Форма й усі значення залишаються при клієнтській помилці, серверному конфлікті чи мережевій відмові; показуються конкретне поле й список конфліктів. Успіх оновлює історію без reload штатки. Події незалежні від штатних посад і зберігаються після переведення. Права доступу залишені на рівні чинного staff workflow; новий ACL, календар подій, редактор довідників, видалення, нові типи та колонки не додавалися. ORM/SQLite/PostgreSQL schema, PersonAssignment, UTC і неповні предметні дати не змінені; міграція/reset не потрібні й на робочих БД не виконувалися.

Карта компонентів, API та обмежень — [PERSON_EVENTS.md](PERSON_EVENTS.md).

Перевірено для редактора подій: до змін **90 passed** релевантних Python-тестів; після — **113 passed**, повний legacy/config Python-набір **754 passed / 38 PostgreSQL skipped**, окремий фактичний PostgreSQL-набір **38 passed** (4 нові тести подій, зокрема паралельні HTTP 200/409 та rollback). **43 Node passed**, **139 Chromium PASS** (7 нових сценаріїв подій) без pageerror. Після усунення зіткнення data-person-label нової кнопки з чинним person picker фінальний цільовий Python-запуск має **43 passed**; data-атрибут кнопки подій тепер окремий. Усі дані синтетичні: SQLite тимчасова, PostgreSQL тільки project2_ci з власною схемою на тест. Робочі project2_dev/production не використовувалися. Два відомі deprecation-попередження Starlette/httpx залишаються.


## Журнал подій і колонка на дату за графічними референсами (2026-11-02)

Додано /events: календарну матрицю за період (день/тиждень/місяць), Unicode-пошук ПІБ, підрозділ/тип події, сортування, праву панель вибраної людини, вкладки подій/наявності, перехід між людьми й CSV-експорт фактичного відфільтрованого представлення. Додавання/редагування використовує той самий PersonEvents Modal та API; після запису дані перечитуються без навігації. Непризначені люди й незалежні події залишаються доступними. Підсумки рахують дні включно, а не кількість записів, тому масштаб не змінює суми.

Штатка отримала одну computed колонку event_on_date на as_of, спільні кольорові значки/легенду та швидкі старі фільтри підрозділу/звання. Відсутній запис, вакансія й суперечлива одночасна історія розрізняються; служба не виводиться з призначення. «Компактний вигляд» явно застосовує вісім колонок із другого референсу через чинний менеджер, без автоматичного скидання власних пресетів. Висота/шрифт рядків, виділення/копіювання, resize/порядок, Undo/Redo, Міражі й призначення збережені. Для короткої таблиці прибрана зайва порожня висота; велика зберігає viewport/sticky header.

Період журналу використовує існуючу DMY-маску зі scoped enhancement, canonical ISO та нативним календарем. Часткові/неправильні дати й період понад 366 днів відхиляються. Схема БД, Alembic, UTC, неповні предметні дати та бізнес-правила PersonEvent/PersonAssignment не змінені. Робочі БД не використовувалися, нова система доступу не додавалася. Реальне видалення історії, фіктивна пагінація й неіснуючі модулі з макетів не додавалися.

Карта модулів, URL, правила агрегації та межі — [EVENT_VIEWS.md](EVENT_VIEWS.md). Загальні production-прогалини контролю доступу залишаються чинними.

Перевірки цього етапу: повний Python-набір `python -m pytest tests/` — **769 passed / 39 PostgreSQL skipped**; окремий фактичний PostgreSQL-набір — **39 passed**. Після винесення спільної класифікації днів повторені цільові **57 Python passed** та **1 PostgreSQL passed**. **45 Node passed**, повний браузерний набір — **146 Chromium PASS**, включно із сімома новими сценаріями журналу; додатково регресія маски/календаря анкети — **4 Chromium PASS**. Перевірено масштаби/денні суми, фільтри, редагування без навігації, CSV, мобільне відображення, колонку на дату, компактний вигляд та чинні копіювання, пресети, Міражі й призначення. Синтаксис Python/JavaScript і `git diff --check` пройшли. Два відомі deprecation-попередження залежностей залишаються. Дані лише синтетичні: тимчасові SQLite й власні тестові схеми PostgreSQL `project2_ci`; робочі БД не змінювалися. Commit/push цього етапу не виконувалися.


## Орієнтовні строки, міражі та контроль проблем подій (2026-11-02)

Наявний журнал і редактор розширені без дублювання PersonEvent/PersonEventService. Додані planned_end та completion_confirmed, точні дати й окрема орієнтовна тривалість. Майбутні події — динамічні міражі; не закривають фактичні. Непідтверджене прострочене завершення не переходить у службу; за відсутності події/невирішеного завершення показується розрахункова служба без INSERT. Повернення підтверджується явно з плановою або іншою фактичною датою. Автозавершення залишене лише для SERVICE/DUTY/DAY_OFF. Нові SERVICE-підтипи не переносять старі DUTY/DAY_OFF.

/events/problems — незалежний контроль діловода: СБЗ за 20 днів, прострочені відпустки, лікування/ВЛК понад 15 календарних днів, інші непідтверджені минулі строки. Розрахунок не створює щоденних рядків і не змінює медичні завдання. Фактичний seed-довідник не містить ВЛК-події; екран повідомляє про необхідне погоджене доповнення саме довідника подій. Адміністративний редактор порогів не реалізований.

Журнал отримав навігацію місяцями/роком зі збереженням GET-фільтрів, resize ПІБ, три додаткові колонки, власне localStorage вигляду, дворядкові тип/підтип, відтінки event_color і штрихування планів. Усі видимі дати редактора/журналу використовують ProfileDates/ДД.ММ.РРРР, ISO збережений всередині. Без пагінації; штатні призначення, PersonPositionMirage, медичні моделі, копіювання, пресети та Undo не змінені.

Потрібен **явний Alembic upgrade до 0002_event_completion**, не reset: два адитивні поля/два CHECK, SERVICE-підтипи. Старі date_start/date_end/duration не переписуються; старі майбутні фактичні завершення не підтверджуються, редактор попереджає про потребу перевірки. Команди backup/upgrade, повні переходи, сумісність і перелік файлів — [EVENT_CONTROL.md](EVENT_CONTROL.md). Робочі БД не мігрувалися й не видалялися; commit/push/merge не виконувалися.

Перевірки: перед змінами **59 цільових Python passed**. Повний legacy/config Python-набір після впровадження — **796 passed** (PostgreSQL-набір пропущений у цьому запуску й виконаний окремо); фактичний повний PostgreSQL-набір — **42 passed** на випадкових схемах тільки project2_ci, включно з міграцією старих закритих/відкритих/майбутніх записів, повторним upgrade, rollback і конкурентними планами. **47 Node passed**, повний набір **151 Chromium PASS** без зареєстрованих JS-помилок. Після завершальних уточнень повторені **65 цільових Python passed** і **5 нових Chromium PASS**; незалежність медичних/подієвих рішень перевірена в обох напрямках. Синтаксис Python/JS та git diff --check пройшли. Два попередні deprecation-попередження залежностей залишилися.


## Сортування, виправлення й анулювання подій (2026-11-03)

Додано серверне однорівневе сортування журналу за ПІБ/підрозділом/номером посади/короткою посадою та станом календарної дати/інтервалу. URL зберігає сортування при зміні періоду/фільтрів; нумерація відповідає показаному списку. Через адаптер чинних ColumnModel/ColumnInteractions реалізовано DnD всіх колонок, крім першої системної №, збереження order, попередніх ширини ПІБ/видимості/скролу. CSV враховує видимий порядок і повні значення. Підсумок називає вибрану людину й точний інтервал над категоріями; формулу днів не змінено.

Наявний редактор зміни типу отримав підтвердження UI та обов’язковий серверний confirm_type_change. ID не змінюється, підтип/конфлікти перевіряються повторно. Новий PersonEventCorrection атомарно зберігає before/after, назви типів, точний UTC та реального автора cookie-сесії або NULL. Анулювання з причиною й expected_state додає тільки метадані/історію, не видаляє подію, не закриває й не підтверджує інші записи. Архів згорнутий унизу панелі/Modal, readonly; анульовані виключені з наявності, підсумків, проблем і конфліктів. Старий фізичний DELETE заборонений сервісом/репозиторієм/БД.

Потрібна окрема адитивна Alembic **0003_event_corrections**, без reset: три nullable-поля PersonEvent, таблиця історії/FK/check та guards. Старі події зберігаються неанульованими; повторний upgrade перевірено. Робочі БД не мігрувалися. Медичні задачі, PersonPositionMirage, кадрові призначення та поточна політика доступу не змінені. Контракти, обмеження, команди міграції й повний список файлів — [EVENT_CORRECTIONS.md](EVENT_CORRECTIONS.md). Відновлення анульованого запису й універсальний аудит усіх полів не додані.

Перевірки: baseline **86 цільових Python passed**. Повний Python legacy/config-набір — **819 passed** (PostgreSQL запускався окремо); повний фактичний PostgreSQL-набір — **45 passed** лише на випадкових схемах project2_ci. **47 Node passed**, фінальний повний **156 Chromium PASS** без зареєстрованих JS-помилок. Після уточнень — **109 цільових Python passed**. Перевірено міграцію старих даних/no-op, прямий POST без наміру, автора/захист від підроблення ID, конфлікти/rollback аудиту, конкурентне виправлення проти анулювання, guards, історію/архів, справжній drag, sticky/resize/збереження/експорт та чинні штатні/медичні сценарії. Загальний браузерний прогін виявив втрату pointer capture при resize після повторного переміщення DOM; виправлено переставлянням тільки за фактичної зміни порядку, потім цільовий і повний набори пройшли. Два попередні deprecation-попередження залишилися. Commit/push/merge/reset не виконувалися.


## Незалежний стан штатки, спільні інструменти й VLK у журналі (2026-11-03)

Нове правило замінює попереднє включення всіх людей до /events: склад береться тільки з офіційних PersonAssignment та чинних StaffVersion на окремий as_of. Без призначення людина не показується. Посада/номер/підрозділ — на as_of, події — на незалежний start/end без обрізання датами версії, призначення або сьогодні. Регресія двох послідовних версій підтверджує відпустку 05–15 жовтня на всіх 11 днях при посаді нової версії з 10 жовтня. Читання не створює й не змінює PersonEvent. Є ручна дата стану, ±1 день, свіжа серверна кадрова дата Europe/Kyiv для «На сьогодні», URL і Browser Back/Forward; період лишається незмінним.

DAY_OFF не пропонується новим подіям і блокується core-валидацією, але історія/виправлення свого старого типу збережені. SERVICE_DAY_OFF залишається. Додано кадровий основний VLK без нових підтипів/медичних FK, з попереднім >15-днів контролем; наявний користувацький VLK не перезаписується. purpose показаний як «Мета/роль», поле/API незмінні.

Верхня панель компактна, без нового дизайну застосунку. Header menus мають чинне ASC/DESC, каскадні точні/multi фільтри, пошук варіантів, URL та поточні індикатори. Спільні value_filter.html/column_filter_menu.js і table_copy.html використовують також штатні таблиці; QueryFilterAdapter, ColumnModel/Interactions, TableSelection, ProfileDates і top-layer table_workspace повторно використані. Додавання data-table-viewport не змінює геометрії інших сторінок. Wrap Text і режим виділення збережені в чинному ключі журналу, повний DOM/API-текст і ширини не змінюються. Типово «Текст» залишає нативні Ctrl+C/контекстне меню; клітинки/діапазони використовують попередній TableSelection, кнопку Excel/Word і opt-in Ctrl+C лише в журналі. Клавіатурні правила інших таблиць/текстових полів збережені. CSV враховує відібраних людей, видимий порядок і повні значення.

Потрібен явний **Alembic 0004_event_catalog**, без нових таблиць/полів: лише деактивація старого DAY_OFF і додавання відсутнього VLK. Робочу БД/production не змінювали, reset/commit/push/merge не виконувалися. Не змінені штатні write-сервіси, медичні моделі, авторизація, підтвердження завершення, міражі/анулювання/аудит. Порядок оновлення, URL/фільтри та перелік файлів — [EVENT_VIEWS.md](EVENT_VIEWS.md).

Перевірки: до змін **88 цільових Python passed**. Повний legacy/config Python-набір — **824 passed**, окремий повний реальний PostgreSQL-набір — **48 passed** тільки на випадкових схемах project2_ci; перевірені upgrade з 0003/no-op/збереження старих подій і користувацького VLK, повторне seed, rollback та read-only історичний snapshot. **49 Node passed**; фінальний повний **162 Chromium PASS** без зареєстрованих JS-помилок, включно з шістьма новими наскрізними сценаріями. Після завершальних уточнень повторені **93 цільові Python passed**, **3 PostgreSQL passed** та **6 Chromium PASS**. Native Ctrl+C реально перевірено з читанням системного clipboard; contextmenu не перехоплюється (натискання OS-пункту Copy не автоматизувалося). Перевірені також Word/Excel, Ctrl+A/C у полі редактора, VLK-запис через GUI, wrap/висота/ширини/reload, пошук/мультивибір/каскад/календарні фільтри, Back/Forward, CSV й мобільна ширина 390 px. Штатні/медичні/документальні браузерні регресії пройшли. Синтаксис Python/JS та git diff --check пройшли. Два попередні deprecation-попередження залежностей залишилися.


## Історія призначень за посадами та повний аудит (2026-11-03)

`/staff/history` перероблено на згорнуті картки всіх посад вибраної версії: поточні, архівні за фактичними датами, окремі майбутні й згорнуті анульовані записи. GET version_id/q відновлює версію/пошук номера та назв без регістру. Один спільний Bootstrap-редактор використовує чинні Person Picker, ProfileDates і обробку помилок без втрати чернетки. Посада попередньо вибрана; редагування зберігає assignment_id та охоплює всі накази/причину/примітку. Вакансії та посади без історії не приховуються. Читання пакетне, без SQL на кожну картку.

Додано логічне анулювання з причиною/підтвердженням/UTC/nullable FK автора та відновлення того самого запису з повторною перевіркою revision, перетинів і меж версії. Інші призначення не змінюються. Анульовані виключено з фактичної зайнятості, кадрової хронології й складу журналу подій на дату. У StaffService додано централізовану серверну межу нового/зміненого початку: сьогодні Europe/Kyiv + 1 день. Це охоплює штатку, історію, переведення, Міражі та прямі виклики сервісів; накази/кінець не обмежено. Старі майбутні дати без зміни зберігаються.

AssignmentAudit атомарно журналює create/edit/orders/complete/transfer/annul/restore, включно з автоматичним завершенням старої посади та закриттям версії. Before/after, точний UTC, причина та реальний автор кожної окремої cookie-сесії зберігаються незалежно; HTTP body автора не визначає. Без перевіреної персональної сесії — NULL/«Автор невідомий», без підміни службовим користувачем. Помилка аудиту відкочує кадрову зміну. UPDATE/DELETE аудиту заборонені тригерами, історія доступна в Modal як таблиця різниць полів. Чинні користувачі, ролі й політика доступу повторно використані; нових прав/автентифікації немає.

Адитивний head **0005_assignment_history** після 0004: nullable-метадані PersonAssignment, нова assignment_audit, FK/check, append-only/restore guards; EXCLUDE і guards враховують тільки неанульовані призначення. Startup readonly-перевірка також перевіряє predicates обох EXCLUDE. Старі ID/дати/накази та раніше внесений майбутній запис збережено; фальшивий історичний аудит/автори не створювалися. Для оновлення потрібен backup і явний `python -m alembic upgrade head` на перевіреній цільовій БД; **reset не потрібний**. Робочі project2_dev/project2_prod не мігрувалися, не скидалися, дані не видалялися. Деталі — [STAFF_HISTORY.md](STAFF_HISTORY.md).

Фактичні перевірки:

- Baseline перед змінами: **73 Python passed** (штатна історія, транзакції та штатка).
- Повний legacy/config Python: **848 passed, 54 PostgreSQL skipped**; PostgreSQL виконаний окремо, не зарахований як SQLite-перевірка.
- Повний реальний PostgreSQL 17: **54 passed**, лише випадкові схеми project2_ci. Перевірено міграцію з 0004/no-op, старі накази/майбутній запис без backfill, часткові EXCLUDE, append-only/no-delete guards, rollback другого аудиту переведення, конкурентне редагування проти анулювання, два реальні автори/невідомий автор, межу майбутнього початку.
- Після уточнення readonly schema checker додатково повторені **40 PostgreSQL passed** (кадровий і базовий PostgreSQL-набори).
- **49 Node passed**. Повний браузерний набір: **170 Chromium PASS**, без зареєстрованих pageerror; потім цільовий розширений прогін **9 Chromium PASS** (додано реальне перемикання двох версій без витоку чужих посад), а також **5 history_forms PASS**. Перевірено DMY/ISO, чернетки/фокус, конфлікти, анулювання/відновлення, окремий наказ переведення, ручне виправлення запропонованого наказу, аудит і ширину 390 px. Старі штатка/журнал/Міражі/фільтри/пресети/копіювання/документи/медицина пройшли регресію.
- Синтаксис Python/JavaScript, `git diff --check`, `python -m alembic heads` пройшли; один head 0005_assignment_history. Два наявні deprecation-попередження залежностей залишилися.

Обмеження: навантажувальний benchmark на десятках тисяч посад та інші браузери не запускалися. Старі записи не мають вигаданого історичного аудиту; від цієї версії журналюються їхні нові операції. Системний час відображається чинним точним форматером UTC; політика зберігання часу не змінена. SQLite-тригери підтримують лише ізольовану legacy-регресію; нова робоча міграція — PostgreSQL/Alembic.

Змінені та створені файли цього етапу:

- `app/database/postgresql.py`
- `app/database/schema_check.py`
- `app/models/__init__.py`
- `app/models/assignment_audit.py`
- `app/models/staff.py`
- `app/repositories/event_repository.py`
- `app/repositories/person_repository.py`
- `app/repositories/staff_repository.py`
- `app/routers/service_chronology.py`
- `app/routers/staff.py`
- `app/security/accounts.py`
- `app/services/assignment_audit.py`
- `app/services/mirage.py`
- `app/services/staff_read.py`
- `app/services/staff_service.py`
- `app/static/css/staff_history.css`
- `app/static/js/staff_history.js`
- `app/static/js/staff_history_forms.js`
- `app/templates/components/assignment_audit.html`
- `app/templates/staff_history.html`
- `docs/ARCHITECTURE.md`
- `docs/CURRENT_STATE.md`
- `docs/DATE_SYSTEM.md`
- `docs/POSTGRESQL_SETUP.md`
- `docs/STAFF_HISTORY.md`
- `docs/TABLE_UI.md`
- `migrations/versions/0005_assignment_history.py`
- `tests/browser/assignment_history.cjs`
- `tests/browser/column_visibility.cjs`
- `tests/browser/history_forms.cjs`
- `tests/browser/serve_column_visibility.py`
- `tests/browser/staff.cjs`
- `tests/postgresql/test_assignment_history.py`
- `tests/test_assignment_history.py`
- `tests/test_journal_snapshot.py`
- `tests/test_service_chronology.py`


## Security 1.1 — загальний персональний захист (2026-11-05)

Робота виконана в feature/security від testing / 00cf012. У main.py всі предметні маршрути отримують глобальну application_access; повторно використані User/UserSession, accounts.authenticate/current_user, CSRF, Origin та перевірка транспорту. Захищено 109 поточних пар method/path, включно зі старими кадровими URL, адміністративними операціями штатів, lookup, експортом, файлами та OpenAPI/Swagger/ReDoc. Базова автентифікація діє також без JS. Анонімний API/файл завжди отримує 401, навіть з Accept: text/html; визначені HTML-сторінки спрямовують до персонального login. Return URL обмежений локальними шляхами.

Відсутній/нульовий AUTH_ENABLED і старі DEV_AUTH_BYPASS/DEV_ADMIN_OPEN більше не відкривають доступ. Спільний admin-token/cookie не авторизують запит, HTTP не створює службового адміністратора. Звичайний viewer читає, editor змінює дозволені предметні дані, admin має наявні адміністративні можливості. Старі /staff/import|structures|versions|positions також вимагають персонального admin. Cookie залишається HttpOnly/SameSite=Strict/Secure на HTTPS; LAN HTTP не дозволений. Явний AUTH_ALLOW_LOCAL_HTTP=1 дозволяє лише прямий loopback без проксі, з паролем та CSRF.

Додано спільну сторінку входу /auth/login, повернення на початкову сторінку, вихід у навігації й повідомлення про завершення сесії. Старі серверні POST-форми отримали CSRF; security_session.js забезпечує його для same-origin fetch та оновлює після повторного входу, включно з native form defaultValue. Технічний csrf виключений з перевірки введеної адреси/копіювання та знімків чернетки таблиці; предметні поля/правила не змінені. Предметні відповіді — no-store/Vary Cookie, приватні файли зберегли private/no-store/nosniff.

Явний bootstrap_account тепер має вузький --allow-legacy-technical-accounts для першого персонального адміністратора, якщо залишилися тільки відомі технічні open/dev облікові записи. Він не змінює старих User/UserSession/аудиту й відмовляє за наявності персонального користувача. HTTP не приймає цю можливість. Команду на робочій БД не виконували.

Схема, моделі, Alembic head, предметні сервіси кадрового обліку та бізнес-правила збережені. Міграції/reset робочої БД не потрібні й не запускалися; project2_dev/project2_prod не змінювалися. Тести регресії використовують реальні тестові облікові записи, cookie та CSRF у явному tests/http_auth.py або власні авторизовані фікстури; runtime обходу для development/production немає. Cookie-сесія й серверний actor використовуються в існуючому аудиті.

Фактичні перевірки:

- Baseline: **848 passed, 54 PostgreSQL skipped**.
- Повний `python -m pytest tests/`: **962 passed, 55 skipped, 0 failed**; пропущені PostgreSQL-тести виконані окремо.
- Повний реальний PostgreSQL 17: **55 passed, 0 skipped, 0 failed**, тільки випадкові схеми project2_ci. Нова перевірка проходить усі зареєстровані HTTP-маршрути без сесії, потім реальні login/ролі/CSRF/кадрове редагування/logout; попередні кадрові/медичні/документальні й конкурентні регресії пройшли.
- **53 Node passed, 0 failed**; same-origin CSRF, відсутність передачі токена назовні, явний неправильний токен, Request і повторний login перевірені автоматично.
- Фінальний повний Chromium-набір: **166 PASS**, без зареєстрованих pageerror. Персональний GUI login/return/logout, expiry, ролі, CSRF, форми без JS, приватні файли, словники/Excel, штатка/історія/події/Міражі, таблиці/копіювання, адреси, документи й медицина пройшли. Під час регресії виправлена взаємодія CSRF з копіюванням адрес; старі сценарії спільного token-admin переведені на персональний вхід, авторство порівнюється з реальним ID тестового користувача.
- Після інтеграції форм додатково повторені **203 цільові Python passed** і **10 Chromium geography PASS**. Python/JS syntax, компіляція Jinja та git diff --check пройшли. Два відомі deprecation-попередження Starlette/httpx та AnyIO залишилися.

Повноцінні ACL/2FA/Passkey, нова GUI керування користувачами й наступні підблоки безпеки не реалізовувалися. Це базова автентифікація, не завершення всього плану безпеки. До 1.2 не переходили. На момент завершення реалізації commit/push/merge не виконувалися; testing залишилася на 00cf012. Повний список файлів, винятки без входу та Windows-інструкція — [SECURITY.md](SECURITY.md).


## Security 1.2 — керування користувачами (2026-11-05)

У feature/security від abaed84 реалізовано розділ «Адміністрування → Користувачі»: список ID/логінів/ролей/точних UTC, окремі стани вимкнення й тимчасового lockout, створення Admin/Editor/Viewer, відображуване ім’я/роль із revision, блокування, скидання чужих паролів, відкликання всіх сесій та читабельний аудит. У навігації кожної ролі — зміна власного пароля з поточним/новим/підтвердженням. Паролі scrypt 12–128, повторення старого відхиляється, всі сесії після успішної зміни відкликаються. Помилки GUI зберігають несекретні чернетки, очищуючи тільки паролі.

Master має всі чинні права Admin, захищений від змін звичайним Admin і від власного пониження/вимкнення; другого Master не допускає partial UNIQUE. Мінімум один активний персональний Admin не включає Master або legacy-технічні записи. Єдиний початковий Admin може стати Master лише явною CLI-процедурою ID+пароль+підтвердження; за нульового числа окремих Admin список користувачів попереджає Master. Створення першого Admin усуває перехідний стан. Немає автоматичного підвищення за логіном admin чи ім’ям master.

AccountAudit атомарний зі зміною User/сесій, містить реального автора HTTP-сесії, дозволені before/after та точний UTC, без паролів/хешів/токенів. Append-only й account guards працюють у PostgreSQL та ізольованій тестовій SQLite. Advisory xact lock + FOR UPDATE/revision не дозволяють конкурентно прибрати всіх Admin; відкликання сесій синхронізоване зі входом. Кадрові моделі/правила не змінені.

Новий поточний head — **0006_account_management**, адитивно після 0005. Робочі БД, реальні користувачі й testing не змінювалися, commit/push/merge/reset не виконувалися. Потрібні backup та ручне alembic upgrade head; потім, за потреби, явна команда promote_master з підтвердженим ID наявного користувача. Деталі — [SECURITY.md](SECURITY.md), [POSTGRESQL_SETUP.md](POSTGRESQL_SETUP.md). Security 1.3, 2FA, ACL, делегування, передавання Master та відновлення його втраченого пароля залишені поза цим етапом.

Фінальні перевірки Security 1.2: `python -m pytest tests/ -q` — **1016 passed / 65 PostgreSQL skipped**; окремий повний PostgreSQL 17 набір тільки project2_ci — **65 passed**; Node — **56 passed**; повний Chromium — **184 успішні сценарії**, зокрема 8 нових керування користувачами. Додатково пройшли цільові HTTP/CLI, права Master у документальних/медичних сервісах, облік прострочених сесій, Python/JS syntax, всі Jinja-шаблони, один Alembic head 0006 та diff check. Два попередні deprecation-попередження залишилися. Точні команди, повний перелік 33 змінених/нових файлів та межі перевірок — [SECURITY.md](SECURITY.md#фактично-виконані-перевірки-security-12).


## Security 1.3 — MFA та захист сесій (2026-11-07)

Реалізовано двоетапний вхід: пароль створює тільки обмежений п’ятихвилинний AuthFlow у БД; повна UserSession — лише після підтвердження TOTP/Passkey або одноразового резервного коду. Усі персональні ролі, включно з чинним Master, проходять MFA без винятків. Старі password-only сесії з NULL mfa_verified_at відхиляються. Початкове налаштування не відкриває предметних даних і не змінює ID/роль/пароль.

Додано TotpFactor/Passkey/RecoveryCode/AuthFlow/MfaKeyState, FK/index/CHECK, зашифрований TOTP зі стабільним зовнішнім Fernet key ring, QR/ручний секрет, перевірку кодом перед активацією, replay guard та lockout. WebAuthn бібліотека перевіряє challenge/origin/RP/signature/presence/обов’язковий UV/лічильник; кілька ключів, перейменування/відкликання. 10 випадкових резервних кодів показуються один раз, зберігаються лише digest, одноразові та замінюються тільки явно. Підтверджена заміна втраченого TOTP можлива після резервного входу без Passkey.

UserSession має точні UTC created_at/last_activity/expires_at/mfa_verified_at та несекретний випадковий ID. Idle — 15 хвилин конкретної сесії, абсолютна межа — 8 годин, fresh MFA — 5 хвилин для критичних дій. Фонові GET/refresh/polling не оновлюють last_activity; погоджений GUI надсилає activity тільки на trusted взаємодію, а локальний таймер лише попереджає. Власні сесії доступні у навігації; можна завершити одну іншу чи всі інші, не отримуючи токенів/хешів.

AccountAudit розширено без дублювання механізму. MFA/коди/сесії та аудит атомарні; примусове відкликання також анулює незавершені входи. Fresh-MFA адміністративне recovery документує перевірку особи, відкликає фактори/коди/flow/сесії та вимагає нового налаштування. Admin не скидає Master; серверне відновлення Master — явна локальна Administrator/root CLI із поточним паролем, причиною й підтвердженням, без emergency endpoint/token.

Новий head **0007_mfa_sessions** після 0006, попередні ревізії не змінені. Робочі БД/користувачі й testing не змінювалися, commit/push/merge/reset не виконувалися. Перед ручним upgrade потрібні backup БД, постійні MFA-ключі та їх окремий backup, точні RP/origins, нові залежності; після upgrade — явне mfa_keys --initialize. Startup перевіряє marker/config, не мігрує й не генерує ключ. Деталі, ротація, локальна перевірка й межі — [SECURITY.md](SECURITY.md), [POSTGRESQL_SETUP.md](POSTGRESQL_SETUP.md).

Фінальні фактичні перевірки 1.3: **1060 Python passed / 71 PostgreSQL skipped**, окремий PostgreSQL 17 тільки project2_ci — **71 passed**, Node — **57 passed**, повний Chromium — **187 успішних сценаріїв**. Після відокремлення HTTP від сервісів власних сесій повторено 34 MFA-тести, включно з межею freshness для flow керування факторами. Реальні WebAuthn підписи/UV підтверджені Python crypto та Chromium CTAP2 virtual authenticator; фізичні Windows Hello/Android/USB-ключі, Windows OS-права, інші браузери й зовнішній deployment не перевірені. Час перевірений керованим clock; два попередні deprecation-попередження залишилися. Повний перелік файлів, команди, ключі й межі — [SECURITY.md](SECURITY.md#результати-перевірок-security-13).
