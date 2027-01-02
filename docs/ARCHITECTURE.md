# Архітектура project_2

Карта коду гілки `testing` та поточних Security 1.6 / організаційної структури / єдиної дизайн-системи у `feature/security`. Актуальний код має пріоритет; стан реалізації та результати перевірок наведені в [CURRENT_STATE.md](CURRENT_STATE.md).

## Зберігання та міграції

PostgreSQL — цільова БД; `Settings` вимагає явні PROJECT2_ENV/DATABASE_URL і розділяє project2_prod/dev/ci та файлові каталоги. Sync psycopg 3, сесія на запит, помилка → rollback/close, завершення → dispose. Startup лише перевіряє Alembic head і спеціальні об'єкти. `Base.metadata.create_all`, sqlite3/PRAGMA та старі migrate_*.py залишені лише в legacy SQLite-інструментах; SQLite fallback відсутній.

`migrations/versions/0001_postgresql.py` застосовує заморожені SQL-снапшоти: 48 предметних таблиць, partial UNIQUE, три EXCLUDE для включених періодів, 32 guard-тригери, Unicode/address/date функції. Metadata — поточна структура ORM; спеціальні об'єкти додатково перевіряє `database/postgresql.py`. Ревізія 0002_event_completion додала planned_end/completion_confirmed та SERVICE-підтипи; 0003_event_corrections додала анулювання й історію виправлень; 0004_event_catalog оновлює DAY_OFF/VLK без нових таблиць; 0005_assignment_history додає анулювання й аудит призначень; 0006_account_management — Master/Admin та аудит керування користувачами; 0007_mfa_sessions — обов’язкова MFA та сесії 15 хв / 8 год; 0008_organization — датоване дерево, однозначне покриття штаток, зіставлення та квитанції часткового імпорту. Ревізія **0009_access_control** додає nullable unique User–Person, вісім ACL-таблиць, append-only аудит і перехід Editor/Viewer→User без grants. Ревізія **0010_organization_hierarchy** додає явний рівень other, нові види підрозділів і перевірки ієрархії/власників штатки без перекласифікації старих даних. Ревізія **0011_security_operations_audit** додає append-only SubjectAudit та безпечні події входу AccountAudit (NULL target лише для невідомого невдалого входу), без backfill. Ревізії 0012–0013 додають реквізити штатної посади. Ревізія [0014_reports](../migrations/versions/0014_reports.py) додає три таблиці рапортів; поточна [0015_event_end_order](../migrations/versions/0015_event_end_order.py) — наказ про завершення події. Нові PostgreSQL-зміни потребують Alembic, явного upgrade і backup, без startup-міграцій.

`locking.locked_get` використовує FOR UPDATE лише всередині PostgreSQL write unit; Person/документ/версія та медичні записи блокуються локально, з повторним читанням revision. Repository не commit. Усі пов'язані зміни лишаються в одній service-транзакції; SQLSTATE deadlock/serialization/lock timeout дає контрольовану відмову без автоматичного retry. Детальні інваріанти, карта SQLite-залежностей, Windows-конфігурація, обмеження авторизації й backup/restore — [POSTGRESQL_SETUP.md](POSTGRESQL_SETUP.md).

Організаційні рівні/підписи — `models/organization.py`; історична валідація — `services/organization.py`, Excel metadata/preview — `organization_excel.py` / `organization_import.py`. `routers/organization.py` передає той самий реєстр до UI. PostgreSQL CHECK/guards та очікуваний head оновлено адитивно; SQLite test guards власників використовують `ROSTER_KINDS`. Деталі — [ORGANIZATION.md](ORGANIZATION.md). `/admin/staff` використовує scoped `staff_admin.css`/`staff_admin.js`, спільні format_calendar_date/ProfileDates та незмінені кадрові POST-маршрути; пояснення й advisory-перевірка меж — [STAFF_HISTORY.md](STAFF_HISTORY.md).

UI ACL: `access_matrix.js` зберігає чинні handlers/DTO, `access_choices.js` будує пошукові select за вже авторизованими назвами/повними шляхами, `profile_datetimes.js` адаптує лише відображення datetime-local через ProfileDates. `components/access_reauth.html` / `access_reauth.js` представляють чинні account_security/MFA сторінки в Bootstrap modal; `security_session.js` публікує cancelable MFA-required подію зі старим fallback для інших сторінок. У попередньому UI-виправленні 1.4 Python-зміни стосувалися лише embedded-reauth контексту наявних HTML-відповідей routers/mfa.py. Security 1.6 також повторно використовує цей modal для ручних backup/USB-дій; зміни резервування й аудиту описано окремо нижче. Див. [ACCESS_CONTROL.md](ACCESS_CONTROL.md), [SECURITY.md](SECURITY.md), [DATE_SYSTEM.md](DATE_SYSTEM.md).

## Security 1.4 — межі доступу

[ACCESS_CONTROL.md](ACCESS_CONTROL.md) описує модель прав. `security/application` → чинні cookie/MFA/CSRF → `security/access` → Router → Service → Repository → SQLAlchemy. `services/access` об’єднує джерела з пріоритетом DENY; Master без автоматичних предметних прав, Admin має захищений повний доступ, User — явні scoped-правила. `access_management` володіє транзакцією й свіжою MFA; `access_repository` отримує дані, без commit. `access_context` і `access_writes` перевіряють ідентифіковані сервісні операції та зберігають доопераційну область на час атомарного запису. `access_reviews` додає дедупліковане завдання в ту саму транзакцію кадрового факту/політики.

`access_views` формує безпечні проєкції; списки, таблиці/facets/sort, журнал, пошук, прямі ID та файлові запити перевіряють категорію й область. `person_access.html` повторно використовує дозволені компоненти анкети; заборонені значення не передаються браузеру. Документи й копії мають спільне правило, медичний зв’язок додатково потребує medical. `/admin/access`, `access.html`, `access_matrix.js`, `access.css` — матриця з серверним реєстром `access_catalog.py`, джерела, пояснення, завдання й аудит. Вхід і файлове сховище не дублюються.

## Навігація за завданням

Шляхи в таблицях наведено від кореня репозиторію. Для конкретного завдання достатньо відповідного рядка та пов'язаного розділу нижче.

| Завдання | Основні файли |
| --- | --- |
| HTTPS та доступ із LAN, сертифікати пристроїв і CRL | `app/serve.py`, `app/security/network.py`, `app/security/listener_loop.py`, `app/security/device_tls.py`, `app/security/device_ca.py`, `app/security/lan.py`, `app/main.py`, `scripts/lan/`, [Сертифікати пристроїв](PRODUCTION_START.md#сертифікати-пристроїв-mtls) |
| Базовий захист усіх HTTP-маршрутів | `docs/SECURITY.md`, `app/security/application.py`, `accounts.py`, `admin.py`, `app/routers/accounts.py`, `app/main.py`, `app/templates/login.html`, `app/static/js/security_session.js` |
| Керування користувачами / Master | `app/account_policy.py`, `app/models/accounts.py`, `app/repositories/account_repository.py`, `app/services/accounts.py`, `account_management.py`, `promote_master.py`, `app/routers/account_management.py`, `app/templates/admin/user*.html`, `account_audit.html`, `app/templates/account_password.html`, `app/static/js/account_management.js`, `migrations/versions/0006_account_management.py` |
| Імпорт людей з Excel | `app/routers/person_import.py`, `app/services/person_import.py` (шаблон, перевірка, збереження через `register_person(commit=False)`), `app/templates/admin/people_import.html`, `PersonRepository.identity_rows` |
| MFA / Passkey / власні сесії | `app/models/mfa.py`, `app/services/mfa.py`, `mfa_keys.py`, `recover_master_mfa.py`, `app/repositories/mfa_repository.py`, `app/security/mfa_config.py`, `app/routers/mfa.py`, `app/static/js/security_mfa.js`, `security_session.js`, `migrations/versions/0007_mfa_sessions.py` |
| Scoped ACL / матриці / права за посадою | `docs/ACCESS_CONTROL.md`, `access_catalog.py`, `models/access.py`, `services/access*.py`, `repositories/access_repository.py`, `security/access*.py`, `routers/access_control.py`, `templates/admin/access.html`, `0009_access_control.py` |
| Backup / узгоджений snapshot / ізольоване відновлення | `docs/BACKUP_AND_RESTORE.md`, `routers/backups.py`, `services/backups/`, `services/backup.py`, `repositories/backup_repository.py`, `database/backup_maintenance.py`, `templates/admin/backups.html`, `static/js/backups.js`, `scripts/backup/` |
| Аварійні Excel / USB / статистика | `services/backups/{emergency,emergency_catalog,usb,windows_storage,safe_files,statistics,worker}.py`, `docs/BACKUP_AND_RESTORE.md` |
| Зведений аудит / нові аудиторські прогалини | `models/subject_audit.py`, `services/{subject_audit,audit}.py`, `repositories/audit_repository.py`, `routers/audit.py`, `templates/admin/audit.html`, `0011_security_operations_audit.py` |
| Організаційне дерево / незалежні штатки | `docs/ORGANIZATION.md`, `models/organization.py`, `organization_staff.py`, `services/organization.py`, `organization_staff.py`, `organization_excel.py`, `organization_import.py`, `repositories/organization*_repository.py`, `routers/organization*.py`, `templates/admin/organization*.html`, `static/js/organization*.js`, `0008_organization.py` |
| Журнал і стан події на дату | `docs/EVENT_CORRECTIONS.md`, `app/models/event_correction.py`, `app/services/event_corrections.py`, `docs/EVENT_CONTROL.md`, `app/services/event_rules.py`, `app/static/js/journal_controls.js`, `docs/EVENT_VIEWS.md`, `app/event_display.py`, `app/services/event_views.py`, `app/routers/event_journal.py`, `app/templates/event_journal.html`, `app/static/js/event_journal.js`, `app/static/css/event_views.css` |
| Події зі штатки | `docs/PERSON_EVENTS.md`, `app/routers/person_events.py`, `app/services/person_events.py`, `app/services/service_for_person_event.py`, `app/repositories/event_repository.py`, `app/templates/components/person_events.html`, `app/static/js/person_events.js` |
| PostgreSQL, Alembic, конфігурація й засівання | `docs/POSTGRESQL_SETUP.md`, `app/database/settings.py`, `db.py`, `locking.py`, `postgresql.py`, `migrations/`, `app/services/seed_postgresql.py` |
| Перший робочий запуск production (Windows) | `docs/PRODUCTION_START.md`, `scripts/generate_production_secrets.py`, `config/production.env.example` |
| Список, створення, базове редагування людини | `app/routers/persons.py`, `app/services/person_read.py`, `app/services/service_person_create.py`, `app/repositories/person_repository.py`, `app/templates/persons.html`, `app/templates/person_form.html` |
| Стать, відмінки ПІБ, створення особи, /admin та Excel | `docs/NAME_CASES.md`, `app/name_cases.py`, `app/models/name_cases.py`, `app/services/person_registration.py`, `app/services/name_cases.py`, `app/services/name_dictionary_import.py`, `app/repositories/name_case_repository.py`, `app/routers/admin.py`, `app/routers/name_cases.py`, `app/security/admin.py` |
| Предметні дати, фільтри та системний час | `app/date_fields.py`, `app/utils/date_utils.py`, `app/utils/date_query.py`, `app/templates/components/date_*.html`, `app/static/js/date_*.js`, `docs/DATE_SYSTEM.md`, `tests/test_date_system.py` |
| Історія ПІБ | `app/routers/person_name.py`, `app/services/service_person_name.py`, `app/models/person_identity.py`, `app/templates/person/components/names_history.html` |
| Історія звань | `app/routers/person_rank.py`, `app/services/service_person_rank.py`, `app/models/person_military_service.py`, `app/templates/person/components/rank_history.html` |
| Версії штатів, історія, імпорт Excel | `docs/STAFF_HISTORY.md`, `app/models/staff.py`, `app/services/staff_*.py`, `app/repositories/staff_repository.py`, `app/validators/position_validator.py` (`POSITION_FIELDS`), `app/services/person_picker.py`, `app/services/assignment_events.py`, `app/routers/staff.py`, `app/templates/staff_*.html` |
| Підстави служби та незалежний довідник ТЦК | `docs/SERVICE_BASES.md`, `app/models/service_basis.py`, `app/routers/service_bases.py`, `app/routers/admin_tcc.py`, `app/services/service_bases.py`, `app/services/tcc_directory.py`, `app/services/tcc_import.py`, `app/repositories/service_basis_repository.py`, `app/database/migrate_service_bases.py` |
| Освіта, сім’я, особисті розпорядження | `docs/PERSON_ADDITIONAL_RECORDS.md`, `app/profile_records.py`, `app/models/profile_records.py`, `app/services/profile_records.py`, `app/repositories/profile_record_repository.py`, `app/routers/profile_records.py` |
| Зброя та засоби, зовнішність, фото прикмет, інші відомості | `docs/PERSON_ADDITIONAL_RECORDS.md`, `app/models/profile_details.py`, `app/profile_records.py`, `app/services/mark_photos.py`, решта — як у рядку вище |
| Рапорти, макети та адресати | [Моделі](../app/models/reports.py), [маршрути](../app/routers/reports.py), [операції](DOCUMENTS.md#рапорти--макети-та-адресати) |
| Генерація DOCX із шаблонів Word | [document_generator](../app/services/document_generator/), [DOCUMENTS.md](DOCUMENTS.md#document-generator-10), [тести](../tests/test_document_generator.py) |
| Документи, копії, персональні сесії та аудит | `docs/DOCUMENTS.md`, `app/document_schemas.py`, `app/models/documents.py`, `app/models/accounts.py`, `app/services/documents.py`, `app/services/document_files.py`, `app/services/document_storage.py`, `app/services/accounts.py`, `app/security/accounts.py`, `app/routers/documents.py`, `app/routers/accounts.py`, `app/database/migrate_documents.py` |
| Посади, призначення, фільтри | `app/routers/person_positions.py`, `app/services/service_person_positions.py`, `app/repositories/position_table_repository.py`, `app/models/person_positions.py`, `app/templates/person_positions.html`, `tests/test_person_positions.py` |
| Каталог полів, видимість колонок, Checkbox Tree | `app/table_fields.py`, `docs/TABLE_FIELDS.md`, `app/table_columns.py`, `app/templates/components/column_visibility.html`, `app/static/js/column_*.js`, `app/static/js/table_*.js`, `app/static/css/column_visibility.css`, `tests/test_table_columns.py`, `tests/js/`, `tests/browser/` |
| Навігація, оформлення обох таблиць, згортані редактори | `docs/TABLE_UI.md`, `app/templates/components/app_navigation.html`, `app/static/css/app_layout.css`, `app/static/js/table_appearance.js`, `app/static/js/table_workspace.js`, `app/templates/persons.html`, `app/templates/person_positions.html` |
| Події | `app/services/service_for_person_event.py`, `app/services/service_common_event_func.py`, `app/repositories/event_repository.py`, `app/models/person_event.py`, `app/validators/event_validatotor.py` |
| Довідники та початкові дані | `app/models/reference_book.py`, `app/seeds/seed_structure.py`, `app/seeds/seed_reference.py`, `app/config.py`, `reference_data.xlsx` |
| Окреме засівання тестових людей | `app/services/seed_test_people.py`, аркуш `persons` у `reference_data.xlsx`, `tests/test_seed_test_people.py` |
| Підключення застосунку, БД, тестів | `app/main.py`, `app/templating.py`, `app/database/`, `requirements.txt`, `tests/conftest.py` |

## Компоненти та потік запиту

Єдина UI-оболонка — `templates/layouts/base.html` та `auth.html`; 39 повних шаблонів використовують inheritance. `components/ui.html`, `ui_panels.html` і `ui_icons.html` надають спільні презентаційні компоненти. `design_tokens.css`/`themes.css` визначають light/dark/military, `ui_components.css`/`ui_layout.css` узгоджують Bootstrap та адаптивність; сторінкові стилі складних таблиць збережено з semantic colors. `theme_manager.js` застосовує root data-theme до першого paint й зберігає лише код теми. `app_navigation.html`/`navigation.js` використовують Bootstrap Offcanvas без зміни робочої ширини. UI boolean `ui_org_visible` повторно використовує чинний evaluator, не змінює ACL. Докладна карта сторінок, компонентів і наступних тем — [UI_DESIGN_SYSTEM.md](UI_DESIGN_SYSTEM.md).

`profile_layout.js` впорядковує/ховає лише серверно дозволені блоки без збереження значень чи прав. `record_panels.js` представляє оригінальні DOM-записи документів/медицини/інших відомостей як список і деталі, не створює другого CRUD-контролера. Scoped `person_access.html` зберігає всі серверні умови; заборонені категорії не одержують фіктивних locked-блоків. `/docs` та `/redoc` повертають `api_docs.html` зі старими захисними залежностями та офіційними widgets; зміни Python — тільки HTML-підключення та UI-метадані, без моделей/міграцій/предметних сервісів.

Вебзастосунок — FastAPI з серверним рендерингом Jinja2. [app/main.py](../app/main.py) створює `app` і підключає роутери осіб, історії ПІБ/звань, таблиці посад, штату, відмінків, адміністрування, географії, контактів, хронології, підстав служби та TCC-адміністрування. Спільні JavaScript/CSS розташовано в `app/static/`, частина сторінкової логіки залишається в HTML. `StaticFiles` у `app/main.py` обслуговує `/static` з абсолютного шляху `BASE_DIR / "static"`. Bootstrap завантажується з `cdn.jsdelivr.net`. Окремого frontend-збирання у репозиторії немає. PySide6 є в залежностях, але не є точкою входу поточного вебінтерфейсу.

```mermaid
flowchart LR
    Browser[Браузер у LAN] --> TLS[Uvicorn mTLS — Device CA та CRL]
    TLS -->|успішне рукостискання| LAN[LanMiddleware — TCP peer, Host, транспорт, HSTS]
    LAN --> Static[Статичні ресурси]
    LAN --> Policy[application_access: сесія та ACL]
    Policy --> Routers[FastAPI: app/routers]
    Routers --> Services[app/services]
    Services --> Validators[app/validators та app/utils/date_utils]
    Services --> Repositories[app/repositories]
    Repositories --> ORM[SQLAlchemy-моделі та Session]
    ORM --> PostgreSQL[(PostgreSQL)]
    ORM -. legacy tests .-> SQLite[(SQLite)]
    Routers --> Templates[Jinja2: app/templates]
    Templates --> Browser
```

Маршрути обробляють HTTP-параметри, відповіді й вибір шаблону; предметних ORM-запитів в активних роутерах немає. Сервіси виконують валідацію та кадрові операції, репозиторії будують SQLAlchemy-запити й додають/видаляють записи. Сервіси читання повертають записи та словники, без HTML. Спільний `app/templating.py` налаштовує Jinja2 та форматування дат; роутери більше не імпортують один одного заради templates. Окремих базових Repository/Service або DTO для кожного простого CRUD не введено.

## База даних і життєвий цикл сесій

- [app/database/base.py](../app/database/base.py) містить спільний `Base`; [app/models/__init__.py](../app/models/__init__.py) реєструє моделі для `Base.metadata`.
- [app/database/db.py](../app/database/db.py): явний DATABASE_URL із `Settings`, `engine`, `SessionLocal`, залежність FastAPI `get_db()`. Автоматичної адреси SQLite немає. Вона відкриває сесію на запит і закриває її у `finally`, без автоматичного commit.
- `app/database/db_test.py`: окремі `engine_test`, `SessionLocal_test`, `get_test_db()` для випадкового тимчасового SQLite-файлу; імпорт дозволений лише у testing.
- Відносний шлях дозволений лише для явно обраного legacy SQLite URL; PostgreSQL задається URL. Шаблони також шукаються відносно нього: `app/templates`.
- `app/database/init_db.py` та `init_test_db.py` — лише legacy SQLite: імпортують реєстр моделей і викликають `create_all`. PostgreSQL використовує Alembic. CLI `init_db` створює лише новий файл; пересоздання вимагає `--recreate` з явним `--database`. `schema_check.py` перед засіванням/стартом обирає перевірку за діалектом: PostgreSQL — Alembic та guard-об’єкти; SQLite — поточні таблиці/колонки, SQLite-тригери та відсутність застарілої фізичної person_positions. Автоматичних міграцій немає. Для додавання статі й словників існує явна адитивна `app/database/migrate_name_cases.py` з резервною копією та rollback; вона вимагає попередню штатну схему й не відновлює ще старіші схеми. Формат і команда — [NAME_CASES.md](NAME_CASES.md#безпечне-оновлення-існуючої-sqlite).

### Єдині правила транзакцій

Життєвий цикл Session і володіння бізнес-транзакцією — різні відповідальності. Репозиторії не відкривають/закривають сесії й не викликають commit/rollback. `flush()` допускається для отримання ID; у кадрових сервісах він також забезпечує правильну послідовність перевірок тригерів.

| Операція | Власник транзакції |
| --- | --- |
| Створення/редагування людини, ПІБ, звання | `service_transaction(db)` у `app/database/transactions.py`: одна сервісна операція, flush + commit, rollback при помилці валідації/збереження. Сесію закриває її постачальник. |
| Спільна операція осіб/подій | Зовнішній виклик, наприклад `with factory.begin() as db`. Для сервісів особи/ПІБ/звань передати `commit=False`, для подій — `db=db`. Вони можуть flush, але не commit/rollback/close. Після будь-якої помилки зовнішній власник має відкотити всю операцію; помилку не можна приховувати й потім commit частину змін. |
| Штатні записи, перепризначення, закриття та HTTP-імпорт | Чинний `staff_service.write_unit`: відмова за pending-змін виклику, звільнення старої read-only транзакції, SQLite `BEGIN IMMEDIATE` або PostgreSQL schema-scoped advisory lock організації до row locks/EXCLUDE, повторне читання/перевірка revision, один commit або повний rollback. Його не вкладати у сторонню write-транзакцію. |
| Нова форма особи / імпорт словників | person_registration об’єднує створення Person, PersonName, персональні форми та наявний сервіс звання в одному service_transaction, без вкладених commit. Імпорт словників використовує service_transaction(immediate=True): BEGIN IMMEDIATE, перевірка revision/квитанції, один commit або rollback. |
| Окремий виклик сервісу подій | `session_scope` у `app/database/transactions.py`: сумісний виклик без db використовує SessionLocal або явний session_factory, сам завершує транзакцію та закриває сесію. Повернені ORM-поля залишаються завантаженими. Читання не робить commit. |
| Засівання довідників / тестових людей | PostgreSQL: seed_postgresql, одна транзакція, read-only dry-run, без людей і overwrite. Legacy SQLite: commit у seed_all_structure і rollback у CLI. Люди: окрема зовнішня `session_factory.begin()` на рядок. insert_prepared не робить commit, бо використовується й усередині seed-транзакції. |

Стандартні операції осіб відмовляють за незбережених `new/dirty/deleted`, щоб не зберегти сторонні pending-зміни. Це не механізм виявлення всіх уже flush-нутих сторонніх записів: для будь-якої спільної write-транзакції обов’язкові `commit=False`/`db=db`. Самостійний режим не слід змішувати зі сторонніми записами в тій самій Session. Старі positional-аргументи сервісів та session_factory подій збережено; при одночасному db і session_factory повертається ValueError.

### Репозиторії й читання

| Модуль у app/repositories | Відповідальність |
| --- | --- |
| `person_repository.py` | Person, поточні/історичні ПІБ і звання, довідник Rank, список людей, bulk-запит person picker. `history_selection` спільний із таблицею посад. |
| `staff_repository.py` | Структури, версії, посади, призначення, вибірки на дату/період і пошук перетинів. Рішення про допустимість/виправлення/закриття залишаються у StaffService; анульовані записи виключені з фактичної зайнятості та перетинів. |
| `position_table_repository.py` | Join таблиці посад, allowlist ORM-полів, SQL фільтрів/дат/зайнятості та однорівневе сортування. Не виконує кадрових записів. |
| `name_case_repository.py` | Словники за типом/статтю/ключем, персональні форми person_name_id та квитанції імпорту. Без commit/rollback або автоматичного відмінювання. |
| `event_repository.py` | Події, типи/підтипи, вибірки/конфлікти та add/delete. Перевірка людини, підтипу й календаря та обчислення тривалості — у сервісах. Перетини календарних подій включають обидві межі, зокрема одноденні запити. Незакриті події необмежені зверху. |

`person_read.py` готує дані списку/карток; `staff_read.py` — версії та дату перегляду, історію й дані підтвердження. `service_person_positions.py` координує читання та обчислює значення/попередження/варіанти фільтрів; SQL виконує PositionTableRepository. ORM-записи залишаються доступними Jinja2, включно з наявними lazy-колекціями картки людини; повне переведення шаблонів на DTO не виконувалося.

## Моделі та зв'язки

### Резервування, аварійний архів і зведений аудит (Security 1.6)

`/admin/backups` делегує службові запуски `services/backups/commands.py`, де перевіряються персональні Master/Admin і свіжа MFA для критичних дій. Durable signed queue читає одноразовий `python -m app.services.backup run-once`, який запускає Task Scheduler/systemd. Немає фонової задачі в web-процесі або restore HTTP endpoint.

`status_view.py` відбирає метадані для початкового HTML і `GET /admin/backups/data`. Панель отримує активні та п’ять останніх завдань, стан запитаних ID завдань цієї сторінки та відомості про останній повний знімок, Excel і USB. Час відображається за `Europe/Kyiv`. `backups.js` оновлює картки читанням стану, використовує спільний діалог MFA й лишає повторний запуск за користувачем. Порядок дій описано в [інструкції панелі](BACKUP_AND_RESTORE.md#щоденна-робота-в-панелі).

`BackupEngine → BackupRepository` експортує PostgreSQL snapshot, бере короткий snapshot gate, закріплює незмінні файли чинного сховища та копіює фото; `pg_dump --snapshot` продовжується після дозволу звичайних записів. `database/backup_maintenance.py` розширює наявні межі транзакцій та ORM Session DML спільним advisory gate; конфлікт повертає 503/Retry-After. Предметні моделі та правила призначень/документів не змінюються; нові аудити зберігаються в тій самій транзакції.

`crypto/bundle/store` забезпечують AES-GCM архів, незалежну капсулу секретів, перевірку маніфесту/посилань, підписані чергу/каталог/одноразові плани й операційний журнал поза БД. Це дозволяє журналювати помилки та recovery при недоступності source. Предметний/Account/AccessAudit входить до dump без дублювання. `restore.py` приймає лише нову ізольовану БД, перевіряє результат і публікує staged файли; відновлені bearer-сесії/flows відкликаються. `drills.py` дозволяє лише вузько затверджені Master регулярні restore у disposable CI. Поточна схема 0011; докладний runbook і межі — [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md).

`worker.py` серіалізує backup → verify → реальний drill → ротацію `retention.py` (підписана Master-політика 48 год / 7 днів / 26 тижнів; версії Excel — 7 днів, далі одна на тиждень через `apply_excel`; `POST /admin/backups/retention` через `commands.set_retention`), Excel/USB/статистику та один retry зі стійкими слотами. `emergency.py/emergency_catalog.py` формують три книги й ID+SHA маніфест накопичувальних файлів; `windows_storage.py/safe_files.py/usb.py` перевіряють шифрування/NTFS/носій і виконують no-follow/no-replace копіювання в worker. HTTP не запускає privileged discovery/копіювання; читає підписаний результат worker. `statistics.py` зберігає щотижневі вимірювання без очищення.

`routers/audit.py → services/audit.py → repositories/audit_repository.py` читає Account/Access/Document/Personnel/Assignment/EventCorrection/Org/SubjectAudit та підписаний backup journal. Авторизована проєкція передує filters/count/sort/TXT. `services/subject_audit.py` встановлює mapper hooks тільки для прогалин існуючого аудиту; знімки й audit INSERT виконуються тим самим connection/transaction. Перевірений actor — Session.info, інакше NULL. Старі спеціалізовані журнали та SQL guards не дублюються; прямий SQL owner не є ORM-сервісом.


| Файл / клас | Таблиця | Призначення та зв'язки |
| --- | --- | --- |
| `person.py` / `Person` | `persons` | Базова людина: ID, nullable sex із CHECK male/female, nullable унікальний `tax_number`, окремі nullable `birth_day`, `birth_month`, `birth_year`. ORM-колекції `names`, `ranks`, `service_history`, `positions`. |
| `person_identity.py` / `PersonName` | `person_names` | ПІБ та необов'язкові латинські варіанти; FK на `Person`, зворотний ORM-зв'язок `person`. |
| `person_identity.py` / `Passport` | `passports` | Тип, серія, номер, орган, компоненти дат видачі/закінчення та сумісні Date-проєкції; FK на `Person`. ORM-колекції паспортів у `Person` не оголошено. |
| `person_military_service.py` / `PersonRank` | `person_ranks` | FK на `Person` і довідник `Rank`, номер та три nullable компоненти дати наказу; ORM-зв'язки `person`, `rank`. |
| `person_military_service.py` / `PersonServiceHistory` | `person_service_history` | Вид служби, частина, текстова посада, компоненти дат посади/наказу; FK та ORM-зв'язок на `Person`. Це окрема сутність від штатного призначення. |
| `reference_book.py` / `Rank` | `ranks` | Унікальний `code` і сім відмінкових форм звання. |
| `reference_book.py` / `Position` | `positions` | Посада конкретного StaffVersion, унікальна пара staff_version_id/position_number; реквізити, системні UTC-поля, revision. Колекція persons містить історичні PersonAssignment. |
| `staff.py` / `StaffStructure`, `StaffVersion` | `staff_structures`, `staff_versions` | Структура та її непересічні точні періоди; версія має власні Position. |
| `staff.py` / `PersonAssignment` | `person_assignments` | Єдине джерело історичних і поточних призначень; person_id, staff_position_id, assigned_from/to, UTC-поля, revision. |
| `accounts.py` / `User`, `UserSession`, `AccountAudit` | `users`, `user_sessions`, `account_audit` | Персональні Master/Admin/User, nullable unique зв’язок з Person, сесії та append-only журнал змін облікових записів; ID/логін незмінні. |
| `person_positions.py` / `PersonPosition` | Немає окремої таблиці | Deprecated alias PersonAssignment; друге джерело поточного стану не створюється. |
| `name_cases.py` / `NameDictionary` | `name_dictionaries` | Три типи ПІБ, явна стать, нормалізований ключ, оригінальні сім форм, is_verified, UTC та revision. Унікальна трійка kind/sex/normalized_key. |
| `name_cases.py` / `PersonNameCases` | `person_name_cases` | FK конкретного PersonName, частина ПІБ, знімок слова/статі, nullable форми, is_verified, UTC/revision. Видалення саме цього ПІБ каскадно видаляє його форми. |
| `name_cases.py` / `NameDictionaryImport` | `name_dictionary_imports` | Квитанція підтвердження імпорту, стабільний унікальний ID, digest/режим/UTC, захист повторного POST. |
| `event_type.py` / `EventType` | `event_types` | Код і назва типу події, колір, ознаки активності та виключності. |
| `event_subtype.py` / `EventSubtype` | `event_subtypes` | Код, назва, активність; FK на `EventType`. |
| `person_event.py` / `PersonEvent` | `person_events` | FK на `Person`, `EventType`, необов'язковий `EventSubtype`; початок, плановий/фактичний кінець, підтвердження, тривалість, наказ, мета, місце, примітка, статус та метадані анулювання. ORM-колекцію `Person.events` не оголошено. |

Файли моделей у таблиці розташовані в `app/models/`. `HistoryModel` у `person_history_model.py` — абстрактний базовий клас для `PersonName`, `Passport`, `PersonRank`, `PersonServiceHistory`: додає `created_at`, `updated_at`, `is_active`. Він **не** додає `date_from` / `date_to` й не є журналом усіх змін. Нові StaffStructure/StaffVersion/PersonAssignment та Position використовують SystemTimestamps із тією самою точною UTC-політикою, без is_active. Базові Person і PersonEvent від HistoryModel не успадковуються.

Основні зв'язки: `Person → PersonName[]`, `Person → PersonRank[] → Rank`, `Person → PersonServiceHistory[]`, `Person → PersonAssignment[] → Position → StaffVersion → StaffStructure`. Паспорт і подія посилаються на людину через FK; підтип події — на її тип. Поточність призначення визначається його фактичними датами та періодом версії.

## Сервіси та правила даних

| Модуль у `app/services/` | Поточна відповідальність |
| --- | --- |
| `service_person_create.py` / `ServicePersonCreate` | Створює `Person` з явною статтю і початковий активний `PersonName`; базове редагування змінює активний запис ПІБ на місці, без нового запису історії. |
| `service_person_checking.py` / `ServicePersonCheck` | Перевіряє наявність людини й унікальність ІПН, з можливістю виключити поточну людину. |
| `service_person_group_data_validation.py` / `DataGroupValidate` | Нормалізує базові дані та ПІБ через `PersonValidator` і `validate_date_components`. |
| `service_person_name.py` / `ServicePersonNameFunc` | Додавання нового ПІБ деактивує поточний; редагування працює з конкретним записом, зокрема частковими даними. Є перемикання активного запису та видалення неактивного з підтвердженням `DELETE`. |
| `service_person_rank.py` / `ServicePersonRankFunc` | Звання обирається з `Rank`. Перше стає активним, наступне додається неактивним; активність перемикається окремо. Додавання перевіряє повтор того самого звання в історії. Є редагування та видалення неактивного запису з `DELETE`. |
| `service_person_positions.py` / `ServicePersonPositionFunc` | Координація PositionTableRepository, значення/попередження рядків і варіанти фільтрів; кадрові записи делеговано StaffService. |
| `service_common_event_func.py` / `CommonEventFunc` | Пошук подій, типів і підтипів; перевірка належності підтипу до типу. Читання подій за person_id, незалежно від посад. |
| `service_for_person_event.py` / `PersonEventService` | Підготовка, створення, зміна та пошук подій за датами/конфліктами; фізичний DELETE заборонений, анулювання виконує person_events.py. Використовується вебредактором через person_events.py; підтримує backdated створення/редагування точних дат і атомарне завершення однієї попередньої відкритої події; історичні посади читає assignment_events.py. |
| `service_common_person_func.py` / `CommonPersonFunc` | Перевірена фабрика `add_pasport` без запису в БД. Невикористаний зламаний update_person видалено після пошуку викликів. |
| `check_events.py`, `check_person_events.py` | Явні CLI-діагностики через session_scope/EventRepository; імпорт більше не відкриває БД. |

### ПІБ, відмінки та адміністративний доступ

Повний формат, маршрути, безпечна міграція й налаштування — [NAME_CASES.md](NAME_CASES.md). Конфігурація app/name_cases.py спільна для компонентів і Excel: шість аркушів задають категорію/стать, EXCEL_HEADERS/EXCEL_LABELS — два рядки заголовків, записи — з рядка 3. Поля ручного редактора окремо зберігають sex. Отримання форми: актуальний персональний знімок конкретного PersonName → перевірений словник тієї самої статі → NULL із попередженням. Стать не визначається з ПІБ. Зміна слова/статі робить знімок stale; словниковий імпорт ніколи не перезаписує персональні форми.

Нова person_create.html використовує компоненти name_case_fields.html, date_input.html і name_cases.js. Після створення — person_created.html з двома переходами; person_form.html збережено для базового редагування. Особисті відмінки редагує person_name_cases.html через посилання конкретного запису історії.

Усі кадрові маршрути потребують чинної UserSession; /admin та структурні операції — персональної ролі admin. Спільний admin-token та dev bypass не надають доступу. Словниковий lookup теж захищений. Деталі — [SECURITY.md](SECURITY.md). app/service_basis.py лишається незалежним довідником формулювань служби.

### Валідація й дати

`PersonValidator` перевіряє ПІБ спільним word-валідатором: NFC/strip без зміни регістру, 1–100 символів, літери Unicode, внутрішні апострофи/дефіси/пробіли; перевіряє десятизначний ІПН, повні дати `DD.MM.YYYY` і окремі паспортні поля. Наявність паспортних валідаторів не означає готовий паспортний інтерфейс.

`app/date_fields.py` містить явні `DateField`-політики: неповнота дозволена для народження, дат паспорта, наказу про звання та історії служби. Рік народження не більший за поточний; для решти цих дат допустимий календар Python 1–9999. Подія має обов'язковий точний початок; кінець/наказ можуть бути відсутніми, але задані значення повні. `HistoryModel.created_at/updated_at` лишаються точними системними DateTime з чинною UTC-політикою. Поточна схема й команди створення/пересоздання — у [DATE_SYSTEM.md](DATE_SYSTEM.md).

`PartialDateMixin` (`app/models/partial_date_mixin.py`) додає спільну ORM-перевірку для `Passport`, `PersonRank`, `PersonServiceHistory`. У них 15 нових nullable Integer; компоненти — джерело значення. П'ять SQL Date збережено як сумісні проєкції: точне значення лише для повної дати, інакше NULL. Hybrid-властивості старих назв підтримують повний date/None ввід; на insert/update проєкції синхронізуються з перевіреними компонентами. `date_components(prefix)` та `date_binding(prefix)` підключають кожне поле до спільного форматування, possible match і сортування; raw SQL/bulk-записи обходять ці ORM-події.

`app/utils/date_utils.py` розширює наявні `DateComponents` та календарний валідатор; `validate_field_date` застосовує політику, `parse_exact_date` повторно використовується наявними валідаторами. `format_partial_date` завжди повертає три складові з `_`, наприклад `15._.1995`, `_._._`. Jinja-функції підключаються через `register_date_globals`; компоненти введення `date_input.html` / `date_input.js` інтегровані у форму людини та модальні форми звання. Унікальний `id_prefix` запобігає конфліктам ID кількох форм. `date_values_from_input` читає компоненти/старий точний ввід, зберігає пропущені частини при сервісному редагуванні й відхиляє змішані формати. Уточнення дати оновлює поточний `Person` або `PersonRank`, без додавання історії лише через уточнення.

`app/utils/date_query.py`: `DateFilter` перевіряє параметри пошуку, `possible_match` перевіряє існування повної календарно допустимої дати без доповнення даних у БД. `DateBinding` отримує **явно дозволені ORM-вирази** для трьох компонентів; `exact` адаптує чинний SQL `Date`. Метадані HTML не використовуються для довільного SQL. Для SQLite binding реєструє детерміновану функцію `project2_date_match` на поточному підключенні; це не зміна схеми. Для PostgreSQL початкова Alembic-міграція встановлює PL/pgSQL project2_date_match із тією самою календарною семантикою; SQLite зберігає Python UDF. Великі діапазони неповних дат можуть потребувати подальшої оптимізації.

Сортування використовує SQL-вирази: точні дати → неповні → повністю невідомі; всередині — три компоненти в обраному пріоритеті з NULL після відомих значень при обох напрямках. Текстове відображення не бере участі в порівнянні. Точні системні DateTime зберігають автоматичну UTC-логіку `HistoryModel`; SQLite повертає naive datetime, форматування явно показує UTC з часом і мікросекундами. Audit Log не реалізовано.

У списку `/persons` чинний URL-ключ `sort_by=birth_year` залишено для сумісності; він також використовує спільне сортування повної дати за роком/місяцем/днем. Інші ключі сортування не змінені. Перестановка компонентів однієї дати не є багаторівневим сортуванням різних колонок.

`components/date_filter.html`, `date_filter.js` і `date_fields.css` — спільне Bootstrap-меню за `column.date`: пошук років із checkbox, незалежні множинні компоненти, відкриті/закриті діапазони, тільки неповні дати та керування пріоритетом. Пошук дозволяє вибрати рік, якого немає серед відомих компонентів записів, щоб не виключати потенційний збіг невідомого року. Системна політика не створює меню предметної дати.

У посад підключено шість дат: `birth_date`, `rank_order_date`, `passport_issued_date`, `passport_expire_date`, `service_position_date`, `service_order_date`; видимою типово є лише народження. Фільтри — окремі JSON-параметри цих назв у чинних `FILTER_KEYS` і `filter_order`; `DATE_FILTER_COLUMNS` має явні bindings, а `DATE_FILTER_RECORDS` відрізняє невідому дату наявної людини/звання/паспорта/служби від відсутності самого запису. Каскадні варіанти враховують решту фільтрів. Пріоритети `<column-key>_priority` передаються й зберігаються незалежно за колонками як `project2:date-priority:<table-id>:<column-key>` (`version: 1`). Вони не входять до пресетів чи історії фільтрів. Наявні `QueryFilterAdapter` / `TableTimeline` очищають фільтр прихованої колонки й відновлюють його через undo/redo.

### Посади та фільтри

Базова вибірка починається з Position конкретної StaffVersion, додає PersonAssignment на вибрану as_of дату й людину та через агреговані підзапити обирає ПІБ, звання, паспорт і службу. Погоджене правило: єдиний запис загалом → він, інакше єдиний активний → він; кілька записів без єдиного активного → порожні поля й попередження. Кожен підзапит повертає максимум один ID на людину; outerjoin не множить посади та зберігає вакансії. Звання з довідника й реквізити наказу належать одному вибраному PersonRank. Список людей для призначення використовує той самий вибір ПІБ/звання та обчислений статус на дату.

`app/table_fields.py` явно прив’язує 55 полів до довірених ORM-джерел, їхніх типів, форматування й SQL-виразів; `app/table_columns.py` вибирає поля поточної таблиці. PositionTableRepository формує allowlist: 41 скалярний фільтр, шість DateBinding та сортування всіх 55 полів. Вісім точних системних DateTime доступні лише для сортування. ПІБ має узгоджене SQL-вираження; числа й дати не сортуються як відформатований текст. Повний перелік моделей, джерел, nullable, історичності й обмежень — у [TABLE_FIELDS.md](TABLE_FIELDS.md).

Варіанти фільтра колонки враховують решту фільтрів та зайнятість, виключаючи власний фільтр. Для неактивних колонок вони виводяться з уже отриманих рядків, для кожного активного фільтра потрібен один додатковий SQL-запит. Кількість запитів незалежна від кількості людей/колонок: 1 + число активних колонкових фільтрів для результату/варіантів та один запит для людей. Значення готуються в `row["values"]`; предметного словника чи логіки вибору запису в HTML немає.

`filter_order` зберігає порядок увімкнення фільтрів для URL та номерів у заголовках; це не пріоритет багаторівневого сортування. Є один вибраний ключ сортування та додаткові ключі стабілізації порядку. Перепризначення закриває попередній період без видалення; зайнята ціль дає конфлікт. Звільнення завершує період.

### Колонки, пресети та історія

[app/table_fields.py](../app/table_fields.py) — спільний каталог TableField з українськими назвами, групами, джерелами та типами. [app/table_columns.py](../app/table_columns.py) містить `table_configuration`: впорядкований вибір полів за групами та незалежні перевизначення назви/видимості/розмірів. `PERSON_POSITIONS_COLUMNS` має ID `person-positions`, 55 інформаційних та дві службові колонки; типово видимі попередні 12. Групи: штатна посада, звання, особисті дані, служба, документи, системні дані. Нові поля й усі системні дані типово приховані. Ключі попередніх колонок збережені для пресетів.

Метадані `system`, `draggable`, `resizable`, `min_width`, `width` визначають поведінку UI; `date` підключає чинне меню предметної дати, `data_type/filterable/sortable/source/nullable/historical/optional_record/selection_source` описують поле. `system_data` позначає системні дані моделі, але **не** блокує їх приховування: `system=True` залишається тільки у нерухомої `row_number`. Форма призначення — окрема неінформаційна колонка.

Роутер читає параметри лише для allowlist поточної таблиці; назви ORM-моделей/атрибутів ніколи не беруться із запиту. SQL-джерела існують лише на сервері, клієнт отримує серіалізовані метадані. `table_column_filters` містить лише фільтровані поля; сортування системних DateTime дозволяється окремим SORT_KEYS. Усі колонки рендеряться циклом конфігурації без ручного дописування предметних комірок.

Макрос `column_visibility(config, filters=none)` у [components/column_visibility.html](../app/templates/components/column_visibility.html) формує спільну flex-панель: «Колонки», «Зберегти пресет», «Назад / Вперед» і необмежений список кнопок пресетів зі шестернею. Кнопки переносяться на наступний рядок, назви — всередині кнопок. Макрос `column_tree(config, prefix)` використовується і в початковому dropdown, і в редакторі пресету; окремого дерева для посад немає. Всі модальні вікна Bootstrap мають ID з префіксом таблиці.

| JavaScript у `app/static/js/` | Відповідальність |
| --- | --- |
| `table_state.js` | `ColumnModel`: нормалізація видимості/порядку, системні колонки, ширина; `LocalTableStorage`: JSON-зберігання; async-інтерфейс `PresetStorage`, його локальна реалізація та `PresetManager` з перевіркою назв, ID і форматів. |
| `column_tree.js` | Спільний `CheckboxTree`: групові/окремі checkbox, нативний `indeterminate`, згортання; у редакторі приховує вже вибрані дочірні рядки. |
| `column_presets.js` | `PresetPanel`: кнопки й модальні вікна створення, конфлікту назви, редактора та підтвердження видалення. Сховище можна передати через конструктор. |
| `column_interactions.js` | Drag & Drop заголовків, індикатор вставлення, захист інтерактивних елементів; resize правої межі й відновлення ширин через `colgroup`. |
| `table_filters.js` | `QueryFilterAdapter`: читання/нормалізація дозволених параметрів, вилучення фільтрів прихованих колонок, побудова URL зі збереженням інших параметрів. |
| `table_history.js` | Чистий `TableHistory` для п'яти знімків; `TableTimeline` узгоджує історію, UI, URL, поточні налаштування та браузерні переходи. |
| `table_selection.js` | `TableSelection`: виділення комірок, TSV/HTML, Clipboard API та fallback; працює з DOM і чинним контролером, формат зберігається окремо за ID таблиці. |
| `table_appearance.js` | AppearanceModel/TableAppearance: висота всіх рядків, базовий/колонковий шрифт, геометричний масштаб і локальні заливки стабільних записів. |
| `table_workspace.js` | Межі viewport, top-layer dropdown-меню та один розгорнутий редактор призначення зі збереженням/явним скасуванням чернетки. Кадрових запитів не виконує. |
| `column_visibility.js` | `ColumnController`: з'єднує компоненти для кожного `[data-column-picker]`, застосовує стан до DOM і зберігає наявну поведінку меню. |

Скрипти без збирача працюють у спільному namespace `TableColumns`. Порядок підключення: Bootstrap → `table_state.js` → `column_tree.js` → `column_presets.js` → `column_interactions.js` → `table_filters.js` → `table_history.js` → `table_selection.js` → `table_appearance.js` → `column_visibility.js`; `table_workspace.js` — після сторінкових кадрових обробників. CSS — `app/static/css/column_visibility.css` і `app_layout.css`. Чисті модулі стану, фільтрів, оформлення та історії також експортуються для Node-тестів; frontend-фреймворків не додано. Поточні деталі обох таблиць, геометрії/збереження та чернеток — [TABLE_UI.md](TABLE_UI.md).

#### Застосування вигляду

Стабільні `data-column-key` визначають відповідність заголовка й комірок. Для зміни порядку контролер **переміщує наявні DOM-вузли**, зберігаючи форми та їхні обробники; рядки не сортуються. Приховування змінює `hidden`, а `colspan` порожнього результату перераховується. Поточний layout має `visible` (видимі ключі за порядком) та `order` (порядок усіх відомих колонок, включно з прихованими).

Меню «Колонки» лишається деревом без стрілок: зміни checkbox — чернетка до «Застосувати»; закриття меню її скасовує. «Скинути» повертає типову видимість, зберігаючи поточний порядок і ширини. Не можна застосувати стан без жодної інформаційної колонки. Drag & Drop і resize не запускають сортування; кнопки фільтрів та поля форм не є точками початку перетягування.

Ширина зберігається окремо від пресетів та історії; для інформаційних колонок мінімум — 100 px, значення обмежено додатним скінченним діапазоном. Таблиця має горизонтальну прокрутку. `data-column-value` містить повний текст у DOM, а `title` — підказку; CSS лише візуально обрізає його через ellipsis, зберігаючи можливість виділити й скопіювати повне значення.

#### Виділення, копіювання та приховування з заголовка

`TableSelection` підключається до `ColumnController`, використовує його конфігурацію, DOM і LocalTableStorage. Макрос панелі містить кнопку копіювання, radio Excel/Word і live-повідомлення. Формат (`version: 1`, `format: excel|word`) зберігається як `project2:table-copy:<table-id>`; початковий — Excel. Виділення — тимчасовий Set посилань на td, не новий стан колонок і не крок Undo/Redo.

Через пункт «Виділити колонку» в меню заголовка вибираються всі її видимі завантажені комірки, без сортування чи зміни layout. Копіювання запускає виключно кнопка «Копіювати». Вибираються завантажені видимі комірки tbody в поточному DOM-порядку: клік, pointer-drag прямокутника, Shift від опорної комірки, Ctrl/Meta для додавання комірок/прямокутників. Escape очищає; Ctrl/Meta+A та Ctrl/Meta+C компонент не обробляє, вони зберігають стандартну поведінку браузера; інтерактивні поля/кнопки/посилання не перехоплюються. Нумерація копіюється; заголовки з їхніми меню та колонка форми призначення не входять до вибірки. Зміна layout (приховування, пресет, переставляння, undo/redo) очищає виділення, resize зберігає. CSS використовує --table-selection-bg/border/text з Bootstrap-змінними. Нативне виділення тексту блокується лише під час перетягування комірок, на початку жесту видаляється попередній текстовий діапазон; поза жестом браузерне Ctrl+A/C не обмежується.

Для непов’язаних діапазонів експортується їхній спільний прямокутник; невибрані проміжні комірки порожні. Приховані колонки пропускаються повністю. Значення беруться з тексту data-column-value, включно з візуально обрізаним повним текстом; для простих майбутніх комірок є очищений текстовий fallback без елементів форм/кнопок/іконок. Excel отримує text/plain TSV: комірки з табуляціями/перенесеннями/лапками беруться в подвійні лапки, внутрішні лапки подвоюються. Word отримує екрановану HTML-таблицю з простими рамками та одночасний TSV fallback; перенесення у HTML — br.

ClipboardItem/write використовується для HTML, writeText — для TSV. При недоступності/відмові API є fallback через copy-event/execCommand. Якщо вдалося скопіювати лише TSV замість Word, показується явне повідомлення; повна відмова не повідомляється як успіх. Доступ залежить від браузера, secure context і дозволів. Справжню вставку в настільні Excel/Word автоматизація не перевіряє.

Пункт data-column-hide у звичайних і спеціальних меню дат делегується ColumnController: вилучає ключ з поточного layout.visible і викликає наявний commitLayout. Саме TableTimeline узгоджує Checkbox Tree, фільтри URL, збереження та Undo/Redo. Додаткового списку прихованих полів немає. Нерухома системна нумерація захищена, останню інформаційну колонку приховати не можна. Системні DateTime мають меню сортування/приховування без предметного фільтра.

#### Пресети

Обидві кнопки збереження відкривають одне модальне вікно таблиці та зберігають **застосований** вигляд, а не чернетку дерева. Назва після нормалізації пробілів має бути непорожньою й не довшою за 30 символів. Збіг назв без урахування регістру потребує явного підтвердження перезапису; при перейменуванні зайнята назва відхиляється. Назва не є ідентифікатором: створюється UUID, який зберігається при редагуванні/оновленні. Є fallback генерації UUID для HTTP-сторінок локальної мережі.

Збережений об'єкт містить лише `version`, `id`, `table_id`, `name`, `columns` (масив видимих ключів у заданому порядку). У ньому немає сортування, фільтрів і ширин. Натискання назви негайно застосовує пресет; ручні зміни поточного вигляду не змінюють його. Шестерня відкриває редактор без застосування: верхній список переміщується окремими стрілками, нижній — спільне дерево невибраних колонок. Збереження редагує тільки пресет; видалення підтверджується окремим Bootstrap Modal.

Застарілі ключі показуються користувачу як недоступні; застосовуються доступні колонки без автоматичного перезапису оригіналу. Якщо інформаційних полів не залишилося або версія не підтримується, застосування відхиляється. Явне збереження зміненого пресету може оновити його набір доступних ключів.

#### URL-фільтри та історія

**Прихована колонка не має активного фільтра.** Перед застосуванням вигляду адаптер вилучає з URL лише фільтри колонок, які стають прихованими, і перебудовує `filter_order`. Решта колонкових фільтрів, зайнятість, поточне однорівневе сортування та сторонні URL-параметри зберігаються. Якщо фільтри змінилися, виконується звичайний GET для фактичного оновлення SQL-вибірки. При прямому відкритті URL з фільтром уже прихованої колонки виконується одноразовий `location.replace`; порівняння нормалізованих фільтрів запобігає циклам. Без переданого опису фільтрів компонент не змінює URL.

Історія містить максимум **п'ять знімків разом із поточним**, кожен із layout і фільтрами (`values`, каскадний `order`, додаткова зайнятість). Послідовні однакові стани не дублюються; після переходу назад нова зміна відкидає майбутню гілку. Сортування й resize не створюють кроків. Перед застосуванням пресету зберігається попередній стан, тому undo відновлює також вилучений фільтр і відповідну серверну вибірку, залишаючи поточне сортування та ширини.

`TableTimeline` зберігає курсор між reload, а для звичайних браузерних Back/Forward записує знімок у `history.state.tableColumns[table_id]`, не стираючи сторонні поля. Відновлення враховує `back_forward`, `pageshow`/BFCache і `popstate`. Кнопки компонента працюють з обмеженою історією таблиці; браузерна історія навігації залишається окремою.

| Ключ `localStorage` | Формат |
| --- | --- |
| `project2:table-columns:<table-id>` | `version: 2`, `layout`, `widths`; підтримується читання початкового `version: 1` з `visibility`. |
| `project2:table-presets:<table-id>` | `version: 1`, масив `presets` з окремими ID та `table_id`. |
| `project2:table-history:<table-id>` | `version: 1`, `entries`, `cursor`. |

Сховище ізольоване за ID таблиці. Некоректні поточні налаштування/історія повертаються до безпечного стану; системна колонка примусово відновлюється. Помилка запису показується користувачу. `PresetStorage` має async-методи `list`, `put`, `remove`; заміна його реалізації на API не потребує зміни правил пресетів чи дерева. Наразі жодних API, користувачів або SQLAlchemy-таблиць налаштувань немає.

Для іншої таблиці потрібні власна конфігурація з унікальним ID, виклик макросу, таблиця з таким самим `id` і `data-column-table`, відповідні `data-column-key`, повні текстові значення в `data-column-value` та спільні CSS/JS. Опис URL-фільтрів необов'язковий і задається адаптером конкретної сторінки. На робочих сторінках підключено лише `/person-positions`; повторне використання перевіряється на двох інших тестових таблицях.

## Активні HTTP-маршрути

Підключення визначає `app/main.py`, а не сам факт наявності файла роутера.

| Роутер | Метод і шлях | Виклик / результат |
| --- | --- | --- |
| `persons.py` | `GET /persons` | ORM-вибірка активних ПІБ/звань, одноколонкове сортування → `persons.html`. |
| `persons.py` | `GET /persons/new`, `POST /persons/new`, `GET /persons/{id}/created` | Поетапна форма → person_registration; атомарні Person/ПІБ/відмінки/звання, збереження чернетки при 400/409, екран успіху з двома переходами. |
| `name_cases.py` | `GET /name-dictionaries/lookup` | Read-only підбір перевірених форм за типом, словом і явною статтю; без запису. |
| `name_cases.py` | `GET/POST /person_name/{name_id}/cases` | Читання й виправлення персональних форм саме цього історичного ПІБ. |
| `admin.py` | `/admin`, `/admin/login`, `/admin/logout`, `/admin/dictionaries` | Мінімальний адміністративний доступ, список/редактор словників; захищені POST із CSRF. |
| `admin.py` | `GET /admin/dictionaries/template.xlsx`, `POST /admin/dictionaries/import/preview`, `/confirm` | Порожній шаблон, перевірка та окреме атомарне підтвердження Excel. |
| `persons.py` | `GET /persons/{person_id}/edit`, `POST /persons/{person_id}/edit` | Спільна форма → `ServicePersonCreate.update_person`; успіх і «Скасувати» → `/person_full_info/{id}`. |
| `persons.py` | `GET /person_detail/{person_id}` | Перенаправлення на `/person_full_info/{id}`; шаблон короткої картки збережено без маршруту. |
| `persons.py` | `GET /person_full_info/{person_id}` | full_profile: однозначні чинні ПІБ/звання/призначення, контакти й огляд → `person_full_info.html`. |
| `person_name.py` | `POST /person_name/add_new/{person_id}` | `ServicePersonNameFunc.add_new_name`. |
| `person_name.py` | `POST /person_name/{person_name_id}/update`, `/make_active`, `/delete` | Операції з конкретним записом ПІБ; перенаправлення до повної картки. |
| `person_rank.py` | `POST /person_ranks/add_rank/{person_id}` | `ServicePersonRankFunc.add_rank`. |
| `person_rank.py` | `POST /person_ranks/{person_rank_id}/update`, `/make_active`, `/delete` | Операції з конкретним записом звання; перенаправлення до повної картки. |
| `person_positions.py` | `GET /person-positions` | Сервіс посад + список людей → `person_positions.html`. |
| `staff.py` | `POST /person-positions/assign` | Призначення / звільнення; `return_query` відновлює фільтри й сортування після `303`. |

`app/routers/person_service.py` містить лише імпорти, без `router`; app/main.py його більше не імпортує. Роутерів для подій, паспортів, `/search` чи видалення цілої людини немає.

## Шаблони та взаємодія

| Шаблон у `app/templates/` | Призначення |
| --- | --- |
| `persons.html` | Список людей зі старим серверним сортуванням; PERSONS_COLUMNS і спільні менеджер колонок/пресети/виділення/копіювання/оформлення. |
| `person_form.html` | Базове редагування, внесення статі; три поля дати народження, підказки та клієнтські перевірки. |
| `person_create.html`, `person_created.html`, `person_name_cases.html` | Поетапне створення, повідомлення успіху та редагування форм конкретного історичного ПІБ; спільний макрос name_case_fields.html. |
| `admin/*.html` | Вхід, централізований розділ, словники, редактор, preview/підтвердження Excel. Словникові мутації потребують admin-сесії та CSRF, крім явно ввімкненого локального режиму розробки. |
| `person_detail.html` | Не використовується (маршрут перенаправляє на повну анкету). Коротка картка й історія ПІБ; системні часи створення/оновлення показуються точно в UTC, стан — через `is_active`. |
| `person_full_info.html` | Шапка/огляд, історія ПІБ і звань, поточна/історична посада, адреси та контакти. Документи/сім’я/події — незавершені. |
| `person/components/full_info_top_navigation.html` | Посилання на коротку картку та список. |
| `person/components/modal_windows.html` | Форми додавання ПІБ і звання. |
| `person/components/names_history.html`, `rank_history.html` | Цикли по ORM-колекціях `person.names` / `person.ranks`, форми редагування, активації та видалення. |
| `person_positions.html` | Штатна таблиця, меню фільтрів, пошук значень, вибір людини, призначення; підключає спільний Checkbox Tree. Заголовки й порядок комірок визначає `table_columns`; фільтри прихованих колонок синхронізуються з URL через спільний адаптер. |
| `components/column_visibility.html` | Спільні макроси панелі, дерева й модальних вікон пресетів; назви та групування отримують лише з конфігурації. |
| `search_person.html` | Застарілий непідключений пошук зі старими полями `Person`. |
| `person/person_view.html` | Порожній файл, маршрутами не використовується. |

Форми осіб працюють через HTTP; lookup словника — асинхронний read-only JSON. Форми /staff/history використовують наявний fetch-контракт зі збереженням чернеток. Спільного базового шаблону через `extends` немає.

## Довідники, утиліти та тести

`app/seeds/seed_structure.py::seed_all_structure(db, excel_path=EXCEL_PATH)` послідовно додає типи й підтипи подій, звання та посади й виконує `commit`. CLI `python -m app.seeds.seed_structure --database PATH` працює з уже підготовленою схемою, підтримує `--excel` та rollback при помилці; тестових людей не додає. Звання беруться з `app/models/reference_data/ranks.py::ReferenceRanks.RANKS`; порожній `ReferencePositions.POSITIONS` не є джерелом штатних посад.

Посади завантажуються з кореневого `reference_data.xlsx`: `app/config.py::EXCEL_PATH`, аркуш `positions`, заголовок першого рядка, пропуск другого рядка, читання значень як тексту. staff_import.py зберігає чинне зіставлення колонок і нормалізацію. seed_reference.py повторно використовує його, вимагає явних періодів і не перезаписує вже збережені версії. Без параметрів версії seed_structure засіває лише довідники. `app/utils/json_loader.py` — загальна утиліта; для наявних JSON-файлів у `app/seeds/` підключеного імпортера в проаналізованому коді немає.

`app/services/seed_test_people.py` — незалежний від `seed_all_structure` імпортер аркуша `persons`. `seed_test_people(session_factory, excel_path)` перевіряє заголовки до відкриття сесій, читає через openpyxl всі заповнені рядки починаючи з третього (рядок 2 — підписи) й повертає `SeedReport` з лічильниками та `RowIssue` з номерами помилкових рядків. Назви обов'язкових колонок визначені в `REQUIRED_COLUMNS`; географічні колонки визначені в GEO_COLUMNS, інші зайві ігноруються. Команда й обмеження даних описані в [CURRENT_STATE.md](CURRENT_STATE.md#засівання-тестових-військовослужбовців).

Імпортер вимагає явне sex в persons, використовує `PersonValidator`, `DataGroupValidate` та PersonRepository для запису вже перевірених даних. Повні та неповні дати проходять чинний `validate_date_components` і зберігаються в трьох полях `Person`; окремого запису персональних даних немає. Звання зіставляється тільки з існуючим `Rank.code` або `Rank.nominative` без урахування регістру й зайвих пробілів. Для нового РНОКПП створюються `Person`, активний `PersonName` та активний `PersonRank` в **одній транзакції рядка**. Самостійний commit сервісів `create_person` / `add_rank` тут не використовується; інші рядки можуть успішно зберегтися після відкату некоректного. Повторний РНОКПП пропускається без оновлення даних. Команда спершу перевіряє поточну схему й не створює схеми, звань, паспортів, призначень або історії служби. Аркуш persons не має дати наказу; усі її компоненти в новому `PersonRank` залишаються NULL. Повторний імпорт не очищає внесені компоненти існуючих записів.

`reset.py` виконує керований preflight → підтвердження → staging → перевірку → backup → атомарну заміну (див. [DATABASE_RESET.md](DATABASE_RESET.md)); `reset_test_db.py` залишається старим руйнівним скриптом тестової БД та не отримав цих гарантій. Кореневий `test_seed_positions.py` оновлює **робочу** БД при виконанні/імпорті. `test1.py` і `test2.py` — окремі утиліти звіряння Excel з папками/документами з жорстко заданими Windows-шляхами.

Автоматизовані тести розташовано в `tests/`: створення людини й історії ПІБ, неповні дати, валідатори, вибірка/фільтри/сортування та перенесення/звільнення посад. Фікстура `db` у `tests/conftest.py` викликає `drop_all` / `create_all` для тестової БД перед кожним тестом, що її використовує. Команди та межі перевірки — у [CURRENT_STATE.md](CURRENT_STATE.md).

`tests/test_seed_test_people.py` створює власні Excel-файли зі штучними даними та SQLite-бази в `tmp_path`, вмикає перевірку зовнішніх ключів і не використовує руйнівну фікстуру `db`. Перевіряє також CLI через subprocess і відкат після примусового збою запису звання.

`tests/test_table_columns.py` перевіряє конфігурацію, системну колонку, відповідність заголовків/комірок і опис URL-фільтрів. `tests/js/*.test.cjs` перевіряють чисті модулі стану, пресетів, фільтрів та історії. `tests/browser/column_visibility.cjs` запускає Chromium через Playwright і тестовий сервер `tests/browser/serve_column_visibility.py`: реальні маршрути з dependency override на SQLite в пам'яті й згенерованими даними. Окремий тестовий маршрут із двома іншими таблицями перевіряє повторне використання макросу; у production він не реєструється.

`tests/test_partial_date_models.py` перевіряє SQLite round-trip усіх комбінацій невідомих частин п'яти нових дат, ORM-валідацію, проєкції, сортування та HTTP-форми. `tests/test_database_commands.py` перевіряє захист існуючих файлів, відмову старій схемі, rollback довідників і повторне окреме засівання людей. `tests/browser/domain_dates.cjs` перевіряє модальні форми звання та дві незалежні колонки дат.

`tests/test_table_field_catalog.py` перевіряє повноту каталогу за ORM-атрибутами, ізоляцію конфігурацій, одиничні неактивні та неоднозначні історичні записи, відповідність звання/наказу, типізовані фільтри/сортування, лічильник SQL, HTTP і попередження. `tests/browser/catalog.cjs` перевіряє 56 keyed-колонок, нові джерела/дати, undo фільтра та старий пресет. Події/підподії в цьому етапі не змінювалися.

`tests/js/table_selection.test.cjs` перевіряє TSV і екранування HTML. `tests/browser/copy.cjs` перевіряє виділення, клавіші, формати, fallback/відмову доступу, фактичні MIME у буфері Chromium, приховування з очищенням фільтра/історією та незалежність двох таблиць.

Повна схема, транзакції, маршрути /staff, компонент вибору, захист імпорту, точність PersonEvent та команди БД — у [STAFF_HISTORY.md](STAFF_HISTORY.md). Старий POST /person-positions/assign із довільним person_id замінено prepare → підписане підтвердження; це навмисна зміна серверного контракту.

На /staff/history POST-форми обробляє `app/static/js/staff_history_forms.js`: клієнтські перевірки + fetch/FormData, JSON-помилка `detail/fields` із `form_failure` у роутері staff або FastAPI 422. Помилка лишає вихідний DOM/введені значення та details відкритими, показує alert, підсвічує поле й фокусує його. Успіх переходить на серверний redirect із новими даними/повідомленням. Моделі та StaffService не змінені. Регресії — `tests/browser/history_forms.cjs`, JSON-контракт — `tests/test_staff_history.py`. Деталі — [STAFF_HISTORY.md](STAFF_HISTORY.md#помилки-форм-історії).

## Географія та адреси

[GEOGRAPHY.md](GEOGRAPHY.md) описує чотири нові таблиці, м’яку перевірку, точкове оновлення форм і безпечну міграцію. app/geography.py — метадані полів; routers/geography.py → services/geography.py → repositories/geography_repository.py. PersonBirthplace обмежено населеним пунктом; PersonAddress зберігає текстові знімки, необов’язкові GeoUnit ID та незалежну історію registration/actual/correspondence. GeoAlias підтримує альтернативні назви. Вкладка «Адреси» включає спільний geography.html і geography.js; «Загальна інформація» тепер лише читає адреси; старі кадрові правила та каталоги колонок не змінені.

## Повне тестове засівання

reset.py — CLI, services/seed_bootstrap.py — порядок/preflight/перевірка, services/database_reset.py — staging/backup/publish, database/maintenance.py — shared lease сервера та exclusive reset. services/seed_packages.py перевіряє файли без SQLite. seed_dictionaries.py повторно використовує read_workbook/dictionary_values; seed_geography.py адаптує зовнішні ключі, repositories/seed_repository.py виконує контрольовані пакетні вставлення/оновлення без commit. geography_import.py додає geo_sources, geo_import_links та окремі geo_city_districts; GeoUnit/адресні моделі не перебудовуються. seed_test_people використовує geography.save(commit=False) у транзакції особи; звичайний GUI зберігає власну атомарну транзакцію. seed_assignments.py — опційні явно датовані призначення через StaffService.

Форматування географії: services/geography.py зберігає публічний format_address, реалізація — чистий utils/address_format.py (короткий та extended формат). app/geography.py містить централізовані типи/скорочення; components/geography_type.html — спільний editable datalist для settlement_type/street_type. Repository читає метадані типів вибраних GeoUnit обмеженим пакетним запитом; geography.js підтверджує заміну введеного типу. Збережені повні компоненти/ORM і кадрові правила не змінюються.

Очищення географічної чернетки: один JS-обробник для полів і блоків, інвалідація debounce/поколінь відповідей, без очищення службових record_id/revision. Спільні метадані змістовних компонентів в app/geography.py визначають однакову фронтенд/серверну заборону порожніх записів; geography.prepare перевіряє її до архівування чи іншої зміни ORM.

## Контакти та огляд анкети

[CONTACTS_PROFILE.md](CONTACTS_PROFILE.md) — модель, нормалізація, маршрути, міграція й UI. PersonContact з active partial unique індексами розташовано окремо від Person. routers/contacts.py → services/contacts.py → repositories/contact_repository.py. person_read.full_profile + ProfileRepository формують однозначну чинну шапку/огляд; summary-полів у БД немає. profile_photo/header/overview.html та contacts.html — повторно використовувані компоненти. person_profile.js керує hash/query вкладками й читанням огляду, contacts.js — inline-формами, копіюванням і підтвердженим архівуванням; person_profile.css — компактна адаптивна верстка. Географічні форми переміщено в addresses без зміни endpoint-ів. Міграція migrate_contacts створює лише нову таблицю з backup/rollback, без create_all; reset створює її через актуальний registry й рахує порожні контакти у звіті.

## Єдина історія служби та попередні закріплення

[SERVICE_CHRONOLOGY.md](SERVICE_CHRONOLOGY.md) — нові поля, вузькі StaffService-операції, DTO двох джерел, Міражі, маршрути, Unicode-пошук і міграція. service_history_repository.py читає незалежні записи/Міражі; service_chronology.py формує read-union та редагує тільки незалежне джерело. mirage.py обгортає спільний _assign_locked у write_unit для атомарного converted, не створює другу поточну таблицю. PersonAssignment — одне джерело для всіх сторінок. Копії в PersonServiceHistory відсутні. service_schema.py містить адитивний контракт для міграцій та додаткові точні guard наказів. Текстові фільтри <key>__contains передаються як параметри у SQLite unicode_contains; metadata column_keys зв’язує їх із видимістю/історією. full_address — computed registration без нових даних БД.

## Підстави служби та ТЦК

[SERVICE_BASES.md](SERVICE_BASES.md) — окремі PersonServiceBasis, TccOffice і TccImport, точні nullable Date, історія з одним явним is_current, м’яке зіставлення й захищений Excel-імпорт. routers/service_bases.py та admin_tcc.py делегують service_bases/tcc_directory/tcc_import; service_basis_repository.py виконує SQL без commit. Атомарна зміна поточності й підтвердження імпорту — service_transaction(immediate=True), revision та один commit/rollback. Офіційна історія, незалежна хронологія та Міраж не отримують записів від нових форм. person_read.full_profile тепер читає вид служби виключно з поточного PersonServiceBasis. Текст документа зберігається незалежно від довідника/geo_units; масове оновлення установ не змінює персональні записи. Новий компонент service_bases.html/JS використовує чинний personnel_forms.js. Міграція migrate_service_bases лише додає таблиці/guards з backup і збереженням чинної схеми; автоматичного запуску немає.

## Генерація DOCX

**Заголовок рапорту.** [with_titles](../app/services/document_generator/blocks.py) додає відсутній блок `title` до представлення старого макета для редактора, перегляду й DOCX. Читання не змінює збережений JSON. Заголовок містить власний `id` і звичайний текст `text`. Ядро відхиляє дублікати в межах одного рапорту. Оформлення задає стиль `ReportTitle` у [Word](../app/services/document_generator/report_docx.py) та [перегляді](../app/static/css/report_screen.css).

**Рапорти, етап 5.** [report_body.js](../app/static/js/report_body.js) перетворює абзаци версії 1 у послідовність для редагування. Позначка поля й межа абзаців займають по одній позиції. [report_editor.js](../app/static/js/report_editor.js) обробляє виділення, клавіатуру, буфер обміну та IME. У чернетці окремо живуть історія редагування блока, вибрані люди й виправлення. До API потрапляють рядки та структуровані поля. [validate_body_roles](../app/services/report_storage.py) перевіряє посилання на ролі після перевірки структури макета. [prepare](../app/services/report_screen.py) формує для перегляду словник `originals` за ключем `Choice.correction_key` з тих самих дозволених даних, що й для Word. [Інструкція](DOCUMENTS.md#редагування-тіла-рапорту).

**Рапорти, етап 4.** [Маршрути](../app/routers/reports.py) `/admin/reports/{id}/create` і `/admin/reports/{id}/edit` використовують [спільний шаблон](../app/templates/admin/report_screen.html). [report_state.js](../app/static/js/report_state.js) відокремлює структуру макета від вибраних людей, разових Т.в.о. й ручних значень. Поки відкрита чернетка, нові блоки отримують унікальні ідентифікатори, а нові адресати — окремі ролі. Це зберігає прив’язки під час скасування вилучення. [report_screen.js](../app/static/js/report_screen.js) керує блоками та перевіряє послідовність відповідей. [report_preview.js](../app/static/js/report_preview.js) відображає серверні абзаци й змінює масштаб.

[report_screen.py](../app/services/report_screen.py) обслуговує пошук, перегляд і Word. Для кожного запиту він перевіряє макет, визначає поля ролей через `report_choices`, читає дозволені значення через `staff_data`, `person_fields` і `Addresses.for_report`. Підпис за адресатом використовує ту саму роль. `preview_report` та `export_report` отримують однакові джерела й виправлення. [Записи](DOCUMENTS.md#рапорти--екран-створення-й-редактор-макета) виконують лише окремі команди етапу 3.

**Рапорти, етап 3.** [reports.py](../app/routers/reports.py) обслуговує [список макетів](../app/templates/admin/reports.html) і [довідник](../app/templates/admin/report_officials.html) під `/admin/reports`. Доступ має лише Admin після MFA. [reports.js](../app/static/js/reports.js) використовує спільний захист CSRF. [report_storage.py](../app/services/report_storage.py) перевіряє макет і редакцію, зберігає `ReportLayout` та `ReportOfficial`. У `SubjectAudit` потрапляють дія та ідентифікатори. Усі три таблиці включено до [аварійного каталогу](../app/services/backups/emergency_catalog.py).

[report_addresses.py](../app/services/report_addresses.py) добирає посаду й особу через `StaffRoster` з перевірками ACL або довідник частини. [Репозиторій](../app/repositories/report_repository.py) блокує цільову посаду на час заміни. Сервіс закриває попередній `ReportActing` та відкриває новий в одній транзакції. Два часткові унікальні індекси обмежують кількість відкритих записів до одного на посаду. Версія особи захищає від перенесення обов’язків на нового працівника довідникової посади.

**Рапорти, етап 2.** [blocks.py](../app/services/document_generator/blocks.py) перевіряє [макет версії 1](DOCUMENTS.md#рапорти--макет-версії-1), зв’язує підписантів з учасниками та формує рядки для перегляду й DOCX. [report_docx.py](../app/services/document_generator/report_docx.py) задає стилі, створює шаблон з inline SDT `dg1` і передає його в `Designer.export`. Обидва шляхи форматують поля через `render_field`. Авторизація та добір значень через `person_fields` залишаються за викликачем. Ядро не звертається до БД чи HTTP.

**Рапорти, етап 1.** [person_fields](../app/services/document_staff.py) групує запитані коди за категоріями ACL і перевіряє їх через `scoped` для конкретної особи. [document_fields.py](../app/repositories/document_fields.py) читає потрібні колонки одним SELECT на дозволену категорію з даними. [picker_rows](../app/repositories/person_repository.py) підтримує обмежений набір колонок особи для пошуку в конструкторі. [render_field](../app/services/document_generator/definition.py) об’єднує обробку разових виправлень для перегляду й експорту. [Контракт](DOCUMENTS.md#рапорти--поля-анкети).

**Конструктор 1.3.** Адміністративний POST `/admin/document-designer/staff` через [document_staff.py](../app/services/document_staff.py) читає чинні призначення, організаційне підпорядкування та форми ПІБ. Ядро DOCX не залежить від БД. Опис 1.2 розширено необов’язковими `offices` (цільова посада та вибрані посади кандидатів) і `sections` (частини рапорту). Окремий підписант має префікс `!` у ключах значень тільки на час заповнення.

**Конструктор 1.2.** [definition.py](../app/services/document_generator/definition.py) перевіряє учасників і параметри та зберігає їхній опис у властивості DOCX. `Designer.describe()` повертає опис і входження. `Designer.export()` перевіряє кожну прив’язку, форматує значення і змінює копію. POST `/admin/document-designer/inputs` будує перелік унікальних джерел для форми перевірки за тими самими правилами, що й перегляд поля. [Контракт 1.2](DOCUMENTS.md#document-generator-12).

**Конструктор 1.1.** [Маршрути](../app/routers/document_designer.py) під `/admin/document-designer` використовують чинну персональну сесію Admin, MFA та CSRF. [Сторінка](../app/templates/admin/document_designer.html) і [редактор](../app/static/js/document_designer.js) отримують дозволені формати з [каталогу](../app/services/document_generator/catalog.py). `Choice` перевіряє параметри й однаково форматує приклад і результат. [Designer](../app/services/document_generator/designer.py) читає всі SDT з властивостями, відновлює налаштування з тегів, записує нові теги або заповнює окремий тестовий DOCX через `ooxml.replace_text`. Запити не створюють записів або постійних файлів. [Порядок роботи](DOCUMENTS.md#document-generator-11).

[document_generator](../app/services/document_generator/__init__.py) приймає байти шаблону й повертає `GenerationResult`. [fields.py](../app/services/document_generator/fields.py) визначає реєстр полів і протокол `ReportHandler`. [ooxml.py](../app/services/document_generator/ooxml.py) читає ZIP у пам’яті, знаходить теговані SDT та серіалізує лише змінені частини Word через `lxml`. Перевірка всіх входжень передує заміні. Ядро не імпортує HTTP, ORM, БД чи `DocumentStorage`. Вибір дозволених даних і збереження результату належать виклику. [Контракт шаблону](DOCUMENTS.md#document-generator-10).

## Документи та персональна авторизація: інфраструктура

[DOCUMENTS.md](DOCUMENTS.md) — сім документальних моделей, незалежні presence/completeness/copies, ручний статус із fingerprint/reason, приватні файли та append-only аудит. Router documents → services/documents/document_files → DocumentRepository; document_transaction з BEGIN IMMEDIATE зберігає зміну разом з аудитом. DocumentStorage відокремлений від SQL, компенсаційно прибирає файли після звичайних помилок; crash-recovery та GUI ще не реалізовані. Passport залишається canonical через унікальний FK у PersonDocument; Person.tax_number — єдине джерело поточного номера, журнал містить лише необхідні історичні знімки. Наявні таблиці/поля паспортів, PersonEvent, HistoryModel і кадрові правила не змінено.

models/accounts.py, services/accounts.py, AccountRepository і security/accounts.py — окрема загальносистемна інфраструктура User/UserSession з персональною cookie, scrypt, ролями, CSRF, строком сесії та logout. Новий /auth і документальний API не використовують dev-admin bypass. Security 1.1 застосовує цю саму перевірку до всіх старих сторінок/API та персонального /admin. Явна migrate_documents з backup додає тільки нові таблиці/guards і оболонки існуючих документів; startup не оновлює БД. Загальна вкладка документів і GUI входу у медичних розділах реалізовані; авторизоване редагування canonical РНОКПП з глобальним аудитом — наступний етап.

## ВЛК, поранення, нагородження, ДНК та завдання

[MEDICAL_AND_AWARDS.md](MEDICAL_AND_AWARDS.md) — вісім нових таблиць, поля, зв’язки, коди процесів і явна migrate_medical. Чотири незалежні факти належать Person; MedicalExam/Award необов’язково посилаються на Injury. PersonnelTask придатний і для ручних кадрових питань, а PersonnelAudit зберігає предметні old/new з реальним User і UTC. Ручний вибір MedicalSelection містить лише FK, без дублювання придатності.

`routers/medical.py` → `services/medical.py` → `MedicalRepository`: права/CSRF чинного current_user, service_transaction(immediate=True) через наявну транзакційну обгортку, revision, атомарні факт/завдання/аудит. `medical_catalog.py` централізує коди/українські назви/метадані форм. Спільна SQL-проєкція active_exam_selection і сервіс active_exam визначають той самий активний завершений запис для анкети та штатки; неоднозначність не розв’язується довільно.

MedicalDocumentLink пов’язує конкретний факт із чинним PersonDocument та категорією; DocumentFile/DocumentStorage/DocumentAudit й захищений файловий API повторно використані. Вкладки анкети рендерить `person/components/medical.html`, JS `medical.js` працює асинхронно через персональний вхід, зберігає форму після помилок. Загальний редактор документів повторно використовує ті самі lifecycle/API/storage.

Каталог має 76 інформаційних полів: 21 нове типово приховане. `medical_table.py` надає дозволені скалярні агрегати без множення рядків. Точні нові дати використовують DateBinding.exact й чинне форматування; попередні ключі, каскад, пресети, сортування/копіювання/Undo збережені. ORM PersonAssignment, StaffService, PersonServiceHistory, PersonEvent та HistoryModel не перебудовувалися. Старі міграції виключають нові таблиці зі своїх історичних контрактів, а schema_check повідомляє про явну migrate_medical.

Історичні dev-auth/open-access механізми більше не підключені до HTTP-автентифікації; конфігурація БД не перемикається ними.

## Тимчасовий загальний вільний доступ

Цей попередній режим скасовано Security 1.1. `open_access()` завжди False; відсутній/нульовий AUTH_ENABLED та старі dev/admin flags не відкривають даних і не створюють спільного автора. User/UserSession та історичні записи збережені. Поточна архітектура — [SECURITY.md](SECURITY.md).

## Рішення ВЛК після поранення

PersonnelTask розширено kind=injury_vlk та partial unique index one_injury_vlk_task без нових колонок. medical.save атомарно створює/синхронізує injury_award і injury_vlk; на створенні поранення MedicalExam не створюється. _sync_vlk і vlk_stage обчислюють етап із Injury.exam_not_needed та пов’язаних MedicalExam. vlk_decision — окрема операція з reason/revision, атомарним оновленням поранення/завдання та двома аудитами. Generic save не змінює рішення ВЛК. Роутер лише передає параметри; чинний UI відкриває редактор ВЛК із попередніми значеннями, дозволяє явне скасування рішення й перегляд історії завдань. Авторизація, активне ВЛК й процес нагороджень не перебудовані. Окрема migrate_injury_vlk додає тільки індекс з backup/rollback; schema_check повідомляє про потребу явного запуску. Деталі — [MEDICAL_AND_AWARDS.md](MEDICAL_AND_AWARDS.md#влк-після-поранення-спочатку-рішення).

## Узгоджене проходження ВЛК

[MEDICAL_AND_AWARDS.md](MEDICAL_AND_AWARDS.md#узгоджений-процес-влк-і-контроль-окремих-проходжень) уточнює попередню логіку. MedicalExam має INTERRUPTED і незалежні ended_on/interrupted_on/interruption_reason; planned_on збережений як дата початку, issued_on — видача. PersonnelTask.exam_id та partial unique one_exam_control_task забезпечують контроль конкретного проходження: перше може використовувати injury_vlk, наступні/незалежні — exam_vlk. medical.validate_exam перевіряє обов’язкові реквізити/переходи/послідовність без «сьогодні», _sync_vlk атомарно перераховує й передає контроль з аудитом. injury_award, активний вибір та авторизація не змінені.

MedicalDocumentLink повторно використано для документа-підстави й категорії referral; сховище не дублюється. FIT_SUPPORT має централізовані компактний/офіційний підписи. medical.js керує умовними полями, details-картками, очищенням редактора й Toast; чинні інші предметні редактори збережені. migrate_vlk_workflow безпечно переносить CHECK-обмежену таблицю зі збереженням ID/даних/залежностей, додає nullable поля/зв’язок/індекс і guards; schema_check вказує окрему команду. Startup не мігрує робочу БД.

## Розширення повної анкети: спільні редактори й додаткові записи

`profile_ui.js` — спільне очищення ID/revision/форм, open/close редактора й один трисекундний Toast; `profile_records.css` — компактні details-картки зі стрілкою праворуч. Медичні записи, контакти, підстави служби й історичні записи використовують явний `+ Новий запис`; помилка зберігає чернетку, успіх оновлює відповідний розділ без навігації сторінки. ПІБ/звання зберегли існуючі модальні форми, але їхній lifecycle/reset/асинхронне оновлення узгоджені зі спільним механізмом. Одиночні властивості, зокрема поточна адреса й особистий номер, залишають збережені значення.

`profile_dates.js` / `format_calendar_date` формують ДД.ММ.РРРР незалежно від локалі, залишаючи ISO API/Date в SQLite. Динамічні неповні дати й `date_input.js` повторно використовують чинні політики; UTC системні поля не перетворюються на предметні дати. Деталі — [DATE_SYSTEM.md](DATE_SYSTEM.md).

Вкладка «Документи»: `documents.html` + `document_ui.js` отримують реальні типи й довірені UI-схеми через `/documents/catalog`. Створення/редагування/заміна/архів/presence/override/files виконуються існуючими сервісами; моделі документів та захищене сховище не дублюються. [DOCUMENTS.md](DOCUMENTS.md) описує редактор та canonical Passport/РНОКПП.

Нові `PersonEducation`, `PersonFamilyMember`, `PersonDirective` — три незалежні Person FK, власні revision/UTC, nullable точні предметні дати. `routers/profile_records.py → services/profile_records.py → ProfileRecordRepository` розділяє HTTP, валідацію/атомарність і SQL. Сервіс повторно використовує document_transaction, current_user, authorize, PersonnelAudit та географічний prepare; не створює нової авторизації/аудиту/адресного довідника. Дані й API — [PERSON_ADDITIONAL_RECORDS.md](PERSON_ADDITIONAL_RECORDS.md).

`additional_records.html` + `profile_records.js` — один керований серверними метаданими редактор трьох розділів. `person_profile.js` підтримує hash вкладки й конкретного запису, очікуючи асинхронне створення картки. Явна `migrate_profile_records` з backup/rollback додає тільки три таблиці/індекси; startup вимагає її запуску вручну. Попередні міграції пропускають майбутні таблиці. Робочу БД автоматично не змінює жоден новий компонент.

Маска точних дат реалізована лише в `profile_dates.js`: видимий ДД.ММ.РРРР та курсор синхронізуються з чинним ISO-полем, неповні компоненти не зачіпаються. У `documents.html` загальний список розділено на актуальні картки й нижній архів; `document_ui.js` розподіляє вже отримані записи за is_current, без нового API або зміни даних. Деталі — [DATE_SYSTEM.md](DATE_SYSTEM.md) та [DOCUMENTS.md](DOCUMENTS.md).

## Документальний редактор: номер РНОКПП, порядок і перегляд

Повторно використано `document_ui.js`, DocumentRepository, DocumentStorage, DocumentAudit і чинний current_user. `documents.update_tax_number` — вузька транзакційна операція над Person.tax_number з expected-value та revision оболонки; загальний сервіс оновлення людини не викликається. `document_files.attach` додає sort_order і квитанцію request_id в наявний аудит, `reorder` атомарно перевіряє повний набір ID/revision та змінює порядок. Медичне читання копій також упорядковане за sort_order/id. Нових систем авторизації, файлового сховища чи таблиць квитанцій немає.

Єдиний верхній редактор керує чергою, частковим результатом і повторенням; галерея/Bootstrap Modal читають оригінали через захищений file_id endpoint з optional inline, не через static. Явна `migrate_document_file_order` додає лише колонку/індекс з backup/rollback і детермінованим початковим порядком. Контракти та межі — [DOCUMENTS.md](DOCUMENTS.md).

## Розділення адміністрування штатів і призначень

GET `/admin/staff` у `routers/admin.py` повторно використовує чинний require_admin/render і `staff_read.history_context` з необов’язковим відбором за структурою. `admin/staff.html` містить перенесені адміністративні форми й спільний `components/staff_import.html`. Чинний router staff залишається єдиним власником POST-адаптерів до StaffService/staff_import; змінено тільки адреси успішних redirect адміністративних операцій.

`staff_history.html` містить лише перегляд/редагування історичних призначень, `staff_controls.html` — перехід до історії й підтвердження перепризначення. `staff_assignments.js` зберіг кадрові обробники; наявні import date controls перенесено до `staff_import.js`. Доступ/ролі, моделі, імпорт і бізнес-транзакції не перебудовані. Актуальне розміщення форм та URL — [STAFF_HISTORY.md](STAFF_HISTORY.md).


## Події зі штатної таблиці

`routers/person_events.py → services/person_events.py → PersonEventService → EventRepository` обслуговує один Bootstrap Modal зі списком, створенням і редагуванням за справжнім person_id офіційної людини. Події не належать посаді/версії, не множать рядки штатки й не переносяться під час перепризначення. Каталог колонок, URL-фільтри, копіювання та Undo/Redo не змінені.

Нова подія може атомарно завершити лише одну ранішу відкриту, днем перед своїм початком; duration перераховується. Усі інші включні перетини, неоднозначна відкрита історія, неправильний підтип і неповні дати відхиляються. Редагування зберігає event_id і не завершує інші події. Транзакція блокує Person у PostgreSQL до перевірки, далі за потреби сам PersonEvent; без глобального DB-lock. UI перевіряє відбиток початкових полів, зберігає форму при відмові та показує всі конфлікти. Схема/міграції не змінені. Контракти, межі доступу та тести — [PERSON_EVENTS.md](PERSON_EVENTS.md).


## Журнал подій і проєкція на дату

`event_journal.py → event_views.py → EventRepository/PersonRepository` читає матрицю за період без зміни подій. Один selector визначає розрахункову службу, подію, непідтверджене завершення або конфлікт; підсумки рахуються за днями незалежно від масштабу. Тип/підрозділ/ПІБ відбирають людей, події лишаються прив'язаними до Person. Додавання/редагування відкриває той самий PersonEvents Modal і чинний write API.

Штатка має один computed ключ `event_on_date`, заповнений bulk-вибіркою на as_of після головного запиту. Це не SQL-колонка: спеціального SQL-фільтра/сортування немає, а видимість/порядок/ширина/пресети/копіювання використовують чинний менеджер. Поточні rows/призначення не множаться. Палітра й SVG спільні з журналом, нових моделей/міграцій немає. Детальна карта та правила — [EVENT_VIEWS.md](EVENT_VIEWS.md).

## Планування й проблеми подій

PersonEvent має незалежні плановий строк і підтвердження фактичного завершення. event_rules містить правила майбутніх планів/автозавершення та чистий розрахунок проблем; event_views — спільну проєкцію на дату, агрегацію календаря й підготовку `/events/problems`. EventRepository читає власні події без запитів до медичних завдань. Ручні кадрові зміни зберігаються в PersonEvent в одній попередній service-транзакції з Person FOR UPDATE та expected_state. Медичні моделі/PersonnelTask і штатний PersonPositionMirage не змінено. Деталі, обмеження, поля та міграція — [EVENT_CONTROL.md](EVENT_CONTROL.md).

## Виправлення й анулювання подій

PersonEventCorrection — окремий append-only журнал операцій зміни типу/анулювання з before/after, точним UTC та необов’язковим реальним User. PersonEvent має метадані анулювання, не видаляється фізично. Один service write unit з Person → Event locks та expected_state охоплює подію й аудит. Активні проєкції/перетини не враховують анульованих, архів читається окремо без підміни звичайних завершених подій. Head 0003_event_corrections встановлює nullable-поля/нову таблицю/guards; frozen 0001/0002 не змінено. Журнал повторно використовує ColumnModel/ColumnInteractions для DnD і серверне однорівневе сортування. Повні контракти — [EVENT_CORRECTIONS.md](EVENT_CORRECTIONS.md).

## Офіційний склад журналу на незалежну дату

`event_views.journal` отримує тільки official_only-рядки PersonRepository на as_of, із перевіркою періоду PersonAssignment і StaffVersion. Події читаються окремо за start/end для цих ID, без прив'язки до дат штату. `event_journal_filters` рахує каскадні UI-facets за дозволеними колонками, без SQL із клієнтських метаданих. Сортування/проєкція залишилися попередні. Нові спільні value_filter.html/column_filter_menu.js і table_copy.html використовують штатка й журнал; QueryFilterAdapter, TableSelection, ColumnModel/Interactions, ProfileDates і table_workspace повторно використані. Text selection/keyboard copy — opt-in конфігурація журналу; старі таблиці зберігають поведінку. Код кадрових записів/медичних моделей/авторизації не змінено. Контракти, параметри та міграція 0004 — [EVENT_VIEWS.md](EVENT_VIEWS.md).

## Аудит і логічне анулювання штатних призначень

Етап історії призначень додав ревізію **0005_assignment_history**. `PersonAssignment` отримав nullable `annulled_at/annulment_reason/annulled_by`; `AssignmentAudit` у `models/assignment_audit.py` має FK на призначення/реального User, точний UTC та before/after. Це журнал операцій, не друга таблиця поточного стану. Адитивна міграція змінює predicates двох assignment EXCLUDE/guards, додає незмінюваність аудиту та захист анульованих реквізитів; старі дані не переписуються.

`StaffService` повторно використано для create/edit/orders/complete/transfer/annul/restore та закриття версії; аудит записується в тому самому write_unit (`services/assignment_audit.py`). `security.accounts.personal_actor` отримує тільки реальну cookie-сесію або NULL, без підміни службовим автором відкритого режиму. `mirage.convert` передає того самого автора; HTTP body його не визначає. Перевірка нового/зміненого офіційного початку централізована: сьогодні Europe/Kyiv + 1, без зміни старого майбутнього початку.

`StaffRepository` читає всі посади/історію пакетно; `staff_read.history_context` групує поточні, архівні, майбутні та анульовані записи, фільтрує номер/назви casefold. Спільний `active` та читання кадрових періодів виключають анульовані записи, зокрема для штатки/анкети/журналу подій. `staff_read.assignment_audit_context` готує різницю полів із пакетним join User. `/staff/history`, `staff_history.js/css` використовують один редактор, Person Picker, ProfileDates і чинний `staff_history_forms.js`; помилки не замінюють DOM форми. Деталі — [STAFF_HISTORY.md](STAFF_HISTORY.md#історія-за-посадами-анулювання-та-аудит-2026-11-03).


## Security 1.1: базовий захист усього застосунку

`main.py` реєструє `application_access` як глобальну FastAPI-залежність усіх предметних роутерів. `security/application.py` визначає закриту за замовчуванням політику, вузький перелік public login, admin URL і безпечне повернення. `security/accounts.current_user` повторно використовує User/UserSession/accounts.authenticate, транспорт, CSRF і Origin; стан кешується тільки на request. `security/admin.py` вимагає персонального admin, прив’язує preview до реальної сесії. Нових моделей, ролей або міграцій немає.

`login.html/login.js` — персональний вхід, `security_session.js` — same-origin CSRF для старих fetch, оновлення токена після повторного входу, повідомлення про закінчення сесії та logout. `templating.security_context` і приховані поля забезпечують також звичайні HTML POST без JS. Усі повні шаблони підключають спільний security component; імпортовані form-макроси отримують контекст. OpenAPI/Swagger/ReDoc захищені, предметні відповіді — no-store/Vary Cookie. Усі винятки, ролі та межі 1.1 — [SECURITY.md](SECURITY.md).


## Security 1.2: керування обліковими записами

`routers/account_management.py → services/accounts.py / account_management.py → AccountRepository → User/UserSession/AccountAudit`. Маршрути `/admin/users` охоплюють список/створення/картку/зміну/блокування/скидання/сесії/аудит; `/account/password` та `/auth/password` — власний пароль для всіх ролей. Jinja `admin/users`, `user_new`, `user_detail`, `account_audit`, `account_password` і `account_management.js` повторно використовують навігацію й security_session, без нової системи авторизації. DTO/знімки аудиту мають явний білий перелік полів.

`account_policy.py` централізує Master/Admin/User, коди операцій та ознаку персонального акаунта. Предметні document/medical/profile сервіси перевіряють ACL 1.4; Master не успадковує предметних повноважень Admin. Admin керує звичайними User; системні акаунти захищені. Єдиний Master — partial UNIQUE; мінімум один окремий активний персональний Admin перевіряють сервіс і guards, з явним перехідним винятком початкового підвищення. CLI `services/promote_master.py` вимагає ID, пароль та підтвердження, не змінює користувачів під час startup.

`accounts.account_write` повторно використовує service_transaction: одна атомарна зміна User/сесій/аудиту; PostgreSQL advisory xact lock поточної схеми та блокування цільового рядка, SQLite BEGIN IMMEDIATE. Та сама синхронізація захищає login/logout від гонки з відкликанням сесій. AccountAudit append-only, FK на реального автора або NULL для bootstrap, дозволені before/after, точний UTC. Міграція **0006_account_management** після 0005 адитивна, без автоматичного Master, фальшивого аудиту чи зміни кадрових таблиць. Startup перевіряє нову схему; робочі БД автоматично не оновлюються. Контракти, CLI та ручна перевірка — [SECURITY.md](SECURITY.md#security-12--masteradmin-та-керування-користувачами).

## Security 1.3: MFA та межі сесій

Повторно використано User/UserSession/AccountAudit, account_write, централізований доступ 1.1 та Master/Admin 1.2. `routers/mfa.py → services/mfa.py → repositories/mfa_repository.py / account_repository.py` реалізує persistent AuthFlow, TOTP, Passkey, recovery codes, reauth та власні сесії. `security/mfa_config.py` відокремлює Fernet key ring/marker від БД та фіксовані RP/origins від Host. PyOTP/cryptography/webauthn/qrcode використані для стандартних протоколів; власної WebAuthn-криптографії немає.

AuthFlow — обмежений п’ятихвилинний контур після пароля, не UserSession. `application_access` пропускає тільки вузькі flow-маршрути через окремий pending-cookie/CSRF/Origin guard; предметні API потребують повної MFA-сесії. UserSession має nullable системні created_at/last_activity/mfa_verified_at/public_id для безпечного переходу старих рядків; відсутність MFA відхиляється, idle 15 хв, absolute 8 год. Fresh MFA 5 хв перевіряється централізовано перед критичними HTTP-діями. Polling не подовжує idle, activity — окрема захищена операція конкретної сесії.

`mfa.html`, `account_security.html`, `account_sessions.html`, `security_mfa.js` та спільний security_session додають другий етап, фактори/коди/сесії без нового frontend framework. Ключі й локальне відновлення Master — тільки явні CLI mfa_keys/recover_master_mfa, без startup записів чи HTTP emergency endpoint. Міграція MFA — **0007_mfa_sessions** після 0006, старі ревізії не змінені. Докладні контракти/перехід/backup/rotation/межі — [SECURITY.md](SECURITY.md#security-13--обовязкова-mfa-та-сесії-15-хв--8-год).

## Організаційна структура та незалежні штатки

Повна схема, маршрути, формат Excel, джерела чинності та правила переходу — [ORGANIZATION.md](ORGANIZATION.md). Вісім нових таблиць: `org_units`, `org_unit_states`, `org_operational_subordinations`, `org_audit`, `org_staff_coverage`, `org_staff_imports`, `org_staff_import_rows`, `org_reassignments`. `StaffStructure.org_unit_id` — явний власник рівня роти або вище; `Position.org_unit_id` — незмінний зв’язок історичної посади, `managed_unit_id` — окремий керівний зв’язок із контрольованим виправленням. Legacy NULL не заповнюються здогадками.

`OrganizationService` керує датованим деревом; staffing-сервіс — покриттям/зіставленням/чергою; import-сервіс — preview, частковими підтвердженнями, виправленням/заміною та відкликанням. Джерелом чинності кожного підрозділу є точна пара OrgCoverage(unit, version, period), без автоматичного fallback до батьків. Зміна взводу створює вакантний ротний знімок, батальйонна версія не переписується. Перед початком нової версії старі призначення явно завершуються; автоматичних перенесень немає. `PersonAssignment` залишається єдиним кадровим джерелом.

Спільний `effective_position` у `organization_staff_repository.py` підключений до PositionTableRepository, StaffRepository і official picker PersonRepository. Типова штатка на дату об’єднує джерела, явний version_id збережений. Анульовані посади/версії не є чинними. Історія призначень читає попередні фізичні записи; PersonEvent незалежний. Чинний каталог, фільтри й UI таблиць не замінені.

Нове адміністрування: `/admin/organization` (дерево) та `/admin/organization/staff` (явне зіставлення, імпорт, квитанції, завершення джерела, перепризначення). Чинна MFA/CSRF/Origin та scoped ACL 1.4; Master без явних предметних правил не отримує організаційних даних. `organization_write` повторно використовує staff write unit й атомарний аудит. Спільний advisory lock і DB guards серіалізують зміну дерева/джерела з кадровими записами. Старий імпортер працює лише до запровадження організаційного покриття, щоб не створювати нових непов’язаних посад.
