# БТ vs реализация

Полный чеклист: [`BT_STATUS.md`](./BT_STATUS.md). Источник БТ: `Казначейство лайт.docx`.

## Покрыто

1. Шапка счетов (остаток / заявки сегодня / после оплат).
2. Список заявок с фильтрами и подсветкой (сегодня / просрочено / оплачено / цвет орг.).
3. Создание вручную и из PDF (OCR + LLM + HITL).
4. Несколько организаций + просмотр «все».
5. Платёжная ведомость PDF (+ склейка вложений).
6. Меню: Заявки · Платежные ведомости · Настройки (орг, счета, контрагенты, статьи).
7. Статусы: draft → needs_review → approved → to_pay → paid / rejected.

## Стек

- Docker: UI `:3011`, API `:3010`, OCR `:3020`, Postgres `:5434`, Ollama `:11434`.
- OCR: pdfplumber + Tesseract `rus+eng` (Paddle отключён — SIGSEGV на Lenovo CPU).
- LLM: Ollama `qwen2.5:3b`.
- PDF: reportlab + pypdf.

## Вне скоупа / partial

- ABBYY / Yandex Vision / Vision-LLM.
- Жёсткий RBAC (роли soft).
- Мобильное приложение.


