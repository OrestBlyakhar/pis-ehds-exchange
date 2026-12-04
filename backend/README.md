# Локальний доступ і схема

Задачі PIS-31 і PIS-32 лишаються як були: схема і перевірка доступу без клінічного тіла. PIS-34 додає `POST /exchange/treatment`: FHIR Bundle, якість, аварійний доступ і correlation id. PIS-36 пише журнал тією самою транзакцією від ролі `pis_app`. У цієї ролі немає `UPDATE` і `DELETE` журналу. Тригер на таблиці теж відхиляє зміну рядка.

Стек як у `nfr.md`: FastAPI і PostgreSQL 16. React (Vite) у цей крок не входить.

## Запуск

Потрібен локальний PostgreSQL 16 і роль з `.env.example` (`postgresql://pis:pis@127.0.0.1:5432/pis`). `AUTH_SECRET` для локального токена задається в середовищі. У репозиторій я його не кладу.

```text
pip install -r backend/requirements.txt
set DATABASE_URL=postgresql://pis:pis@127.0.0.1:5432/pis
set APP_DATABASE_URL=postgresql://pis_app:pis@127.0.0.1:5432/pis
set AUTH_SECRET=local-dev-only-change-me
pytest backend/tests
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

`GET /health` не чіпає клінічні таблиці. Якщо PostgreSQL недоступна, відповідь 503. `POST /access/check` теж повертає 503 без клінічного тіла.

`POST /auth/login` віддає токен із роллю. `POST /access/check` повторно читає згоду й епізод. Однакова роль у токені дає різний результат, якщо згода інша.

`POST /exchange/treatment` читає EHR після тієї самої перевірки і віддає Bundle типу `collection`, тільки якщо рядок аудиту записано. Код у полі ресурсу має вигляд `система|код`. Дозволені системи: `https://pis.local/allergy`, ICD-10 `http://hl7.org/fhir/sid/icd-10`, ATC `http://www.whocc.no/atc`, LOINC `http://loinc.org`. Невідома система, дата в майбутньому, порожній набір або відсутній ідентифікатор дають `rejected_quality` без Bundle. Запис старший за 365 діб лишається з позначкою `quality=stale`.

## Що не закриваю

- A-07 віддає в аварійному доступі також спостереження. UC-04 AC2 їх не пускає. Перевірка повертає `unresolved` і не обирає одну з версій. Клінічний Bundle не віддає.
- Код організації в дослідницькому знімку не вирішую. У клінічного пацієнта є `managing_organization_id`, бо так у словнику FHIR.
- 500 мс, 2 с і стеля 3 с лишаються як у `nfr.md`.
- Зсув дат проти місяця і року не обираю: колонки зміщення немає.
- A-17 не дає читати секрет HMAC жодній ролі. Клас K5 віддає його DG. `SELECT` на `vault.hmac_secrets` я нікому не видав.
