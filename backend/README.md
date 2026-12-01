# Локальний доступ і схема

Задачі PIS-31 і PIS-32. API обміну для лікування (PIS-34) і запис журналу з ролі застосунку як окремий сервіс (PIS-36) я тут не робив. Таблиця журналу вже є, і `UPDATE`/`DELETE` по ній відхиляє тригер. Роль `pis_app` не має цих прав і не читає `vault.hmac_secrets`.

Стек як у `nfr.md`: FastAPI і PostgreSQL 16. React (Vite) у цей крок не входить.

## Запуск

Потрібен локальний PostgreSQL 16 і роль з `.env.example` (`postgresql://pis:pis@127.0.0.1:5432/pis`). `AUTH_SECRET` для локального токена задається в середовищі. У репозиторій я його не кладу.

```text
pip install -r backend/requirements.txt
set DATABASE_URL=postgresql://pis:pis@127.0.0.1:5432/pis
set AUTH_SECRET=local-dev-only-change-me
pytest backend/tests
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

`GET /health` не чіпає клінічні таблиці. Якщо PostgreSQL недоступна, відповідь 503. `POST /access/check` теж повертає 503 без клінічного тіла.

`POST /auth/login` віддає токен із роллю. `POST /access/check` повторно читає згоду й епізод. Однакова роль у токені дає різний результат, якщо згода інша.

## Що не закриваю

- A-07 віддає в аварійному доступі також спостереження. UC-04 AC2 їх не пускає. Перевірка повертає `unresolved` і не обирає одну з версій. Клінічний Bundle не віддає.
- Код організації в дослідницькому знімку не вирішую. У клінічного пацієнта є `managing_organization_id`, бо так у словнику FHIR.
- 500 мс, 2 с і стеля 3 с лишаються як у `nfr.md`.
- Зсув дат проти місяця і року не обираю: колонки зміщення немає.
- A-17 не дає читати секрет HMAC жодній ролі. Клас K5 віддає його DG. `SELECT` на `vault.hmac_secrets` я нікому не видав.
