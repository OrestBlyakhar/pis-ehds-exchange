# ПІС — обмін медичними даними

Прототип платформи керованого обміну медичними даними між закладами (за мотивами EHDS).

Первинне використання: лікувальний заклад передає або отримує дані пацієнта для лікування. Вторинне використання: дослідник отримує лише знеособлений знімок, якщо є дозвіл, чинна згода на досліджувані категорії і в групі не менше ніж 5 різних пацієнтів. Згода, перевірка доступу (RBAC/ABAC) і журнал аудиту входять у сам обмін.

Репозиторій: https://github.com/OrestBlyakhar/pis-ehds-exchange

Стек етапу 1 (рішення D8): Python (FastAPI), PostgreSQL, React (Vite).

## Каркас тек

Дерево нижче відображає структуру з [формалізації етапу 1](docs/01-requirements/stage-1-and-requirements.md).

```text
pis-ehds-exchange/
  README.md
  .gitignore
  .env.example
  docs/
    00-organization/
      roles.md
      methodology.md
      meetings/
      retros/
    01-requirements/
      actors-and-use-cases.md
      nfr.md
      data-governance.md
      data-dictionary.md
    02-swot/
    03-architecture/
      uml/
      zachman.md
      adr/
    04-prototype/
    05-testing/
    06-report/
  backend/
  frontend/
  tests/
```

Порожню теку тримає `.gitkeep`. Файл без вмісту задачі має один рядок, що вміст додає окрема задача. Діаграми в Git пишуться Mermaid або PlantUML.

## Документи цього спринту

- [НФВ і стек](docs/01-requirements/nfr.md) — PIS-17
- [Контур компонентів](docs/01-requirements/component-contour.md) — PIS-19

## Демо

На Windows потрібні Python 3.12, Node.js з npm і PostgreSQL 16. Відкрийте PowerShell у корені репозиторію в папці, доступній для запису, і виконайте:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start-demo.ps1
```

Перший запуск встановлює залежності Python і Node.js, ініціалізує окрему PostgreSQL у `.pis-demo/` та завантажує синтетичні дані. Для першого встановлення залежностей потрібен інтернет. Після повідомлення про готовність відкрийте [інтерфейс](http://127.0.0.1:15173). [FastAPI](http://127.0.0.1:18000/docs) працює на порту 18000, PostgreSQL — на 55433. Усі три компоненти слухають тільки `127.0.0.1`. Пароль навчального акаунта показано на екрані входу.

Залиште вікно PowerShell відкритим під час показу. Натисніть Ctrl+C, щоб зупинити компоненти, які запустив скрипт. Стан бази і логи зберігаються в `.pis-demo/`. Якщо PostgreSQL встановлена в іншій папці, передайте скрипту `-PostgresBin` зі шляхом до `bin`. Порти задаються параметрами `-FrontendPort`, `-BackendPort` і `-DatabasePort`. Параметр `-Install` перевстановлює залежності із файлів проєкту.

- [Порядок захисту для трьох учасників](docs/06-report/defense-script-oi31.md)
- [Повторний прогін і звірка з методичними вказівками](docs/05-testing/defense-verification-oi31.md)
- [Опис прогону PIS-45](docs/04-prototype/demo-run.md)

## Фінальні артефакти звіту

- [Звіт ОІ-31 зі скриншотами, Word](docs/06-report/PIS_EHDS_Report_OI31.docx)
- [Презентація ОІ-31 зі скриншотами, PowerPoint](docs/06-report/PIS_EHDS_Presentation_OI31.pptx)

- Повний звіт, Markdown: [docs/06-report/team-report-full.md](docs/06-report/team-report-full.md)
- Повний звіт, Word: [docs/06-report/team-report-full.docx](docs/06-report/team-report-full.docx)
- Сценарій презентації: [docs/06-report/presentation-full.md](docs/06-report/presentation-full.md)
- Презентація, PowerPoint: [docs/06-report/presentation-full.pptx](docs/06-report/presentation-full.pptx)
- Каркас часу на 10–15 хвилин: [docs/06-report/presentation-10-15.md](docs/06-report/presentation-10-15.md)
- Скрипт збірки Word і PowerPoint: [scripts/build-report-artifacts.py](scripts/build-report-artifacts.py)
