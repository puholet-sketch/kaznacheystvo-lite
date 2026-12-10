# БТ → статус реализации

Источник: [`Казначейство лайт.docx`](../Казначейство%20лайт.docx).  
Решения v1 (уполномочены пользователем): multi-org; статусы `draft → needs_review → approved → to_pay → paid / rejected`; PDF ведомости (reportlab); RU UI; OSS; токен доступа опционален.

| # | Требование БТ | Статус | Где |
|---|---------------|--------|-----|
| 1 | Шапка: счета орг. + остатки + сумма заявок «сегодня» + остаток после платежей | done | UI accounts-strip · `GET /api/v1/dashboard` |
| 2 | Список заявок со всеми полями из таблицы БТ | done | UI таблица · CRUD API |
| 3 | Фильтры по полям | done | поиск, статус, заявитель, контрагент, даты, «на оплату», орг. |
| 4 | Подсветка: сегодня зелёный / просрочено красный / оплачено серый | done | CSS `row-today/overdue/paid` |
| 5 | Цвет организации слева у строки | done | `org_color` + inset border |
| 6 | Создать заявку вручную (все поля) | done | модалка «Создать заявку» |
| 7 | Создать / автозаполнить из PDF | done | multi-upload → job uploaded → async OCR/LLM → HITL |
| 8 | Провалиться в заявку, править, сохранить | done | double-click / № → модалка |
| 9 | Несколько организаций + переключатель + «все» | done | org switcher |
| 10 | Галочка «Передать на оплату» | done | колонка → + поле в форме |
| 11 | Кнопка «Создать платёжную ведомость» | done | из отмеченных заявок |
| 12 | PDF ведомости по форме БТ (группы по счетам, утверждаю/согласовано) | done | reportlab · `POST /api/v1/sheets` |
| 13 | PDF + прикреплённые файлы заявок | done | pypdf merge вложений |
| 14 | Меню: Заявки | done | sidebar |
| 15 | Меню: Платежные ведомости (список + просмотр PDF) | done | page sheets |
| 16 | Настройки: организации | done | CRUD + цвет, директора |
| 17 | Настройки: контрагенты | done | create/list/update |
| 18 | Настройки: статьи затрат | done | seed из БТ + create |
| 19 | Счета организации (остатки, выбор «счёт для оплаты») | done | settings + dropdown |
| 20 | Поля: заявитель, предмет, статья, контрагент, №/дата счёта, оплатить до, сумма, оплачено, дата оплаты, утверждено/шаблон, файл | done | схема + UI |
| 21 | Статусный workflow | done | API transitions + UI |
| 22 | OCR self-host (не ABBYY/Yandex) | done | pdfplumber → Tesseract (+deskew/CLAHE); Ollama; regex fallback |
| 23 | Роли admin/operator | partial | soft: пользователи в БД; UI общий; токен опц. |
| 24 | Auth для публичного деплоя | done | `ACCESS_TOKEN` + UI «Доступ» |

## Пакетная загрузка / HITL (расширение v1, 2026-12-10)

| Возможность | Статус | Где |
|-------------|--------|-----|
| Multi-file select + drag-drop | done | UI dropzone multiple |
| Сразу job uploaded + заявка needs_review + hitl_required | done | POST /api/v1/documents/upload[-batch] |
| Async OCR→LLM без блокировки UI | done | BackgroundTasks + poll 8с |
| Очередь прогресса в списке | done | панель «Очередь распознавания» |
| HITL next/prev + confirm/reject | done | страница review |
| Bulk confirm (только high-confidence) / bulk reject | done | POST /api/v1/jobs/bulk-* |
| ИНН checksum, ключ р/с, regex fallback | done | validators.py + extract.py |
| RapidOCR / EasyOCR | skipped | Paddle/аналоги SIGSEGV на Lenovo; углублён Tesseract |

## Решения по открытым вопросам

- Single-org не ограничиваем: схема и UI multi-org, по умолчанию одна «Основная организация».
- Ведомость — PDF (не DOCX); вложения PDF склеиваются.
- «Сумма заявок сегодня» считается по `pay_by = today` и не-оплаченным.
- Шаблонные заявки скрыты из основного списка.
- LAN без токена; публично — задать `ACCESS_TOKEN`.
- Авто-approved только при полном score + checksum ИНН (+ ключ р/с если есть БИК); иначе needs_review / HITL.
