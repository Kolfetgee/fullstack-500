# REST M5 · Памятка интеграции

[Полный OpenAPI 3.1](openapi.json) и [исходный контракт](../architecture/API_SPECIFICATION.md). 29 операций с префиксом v1 и отдельный GET /health. Для локального адреса см. README.

1. Вызовите POST /api/v1/session/init с пустым объектом. Сохраните возвращённый UUID v4 только в профиле клиента. Передавайте в X-Player-Token. Это ключ локального профиля, а не многопользовательская авторизация с восстановлением учётной записи.
2. Создайте партию через POST /api/v1/games с полем name и при необходимости целым rng_seed. Для повторной отправки используйте тот же Idempotency-Key UUID v4 и тот же запрос. После создания загрузите детализацию GET по полученному id.
3. В изменениях передавайте актуальную expected_version. При закрытии дня и симуляции версия обязательна. Параметр days принимает от 1 до 30. При симуляции версия возрастает за каждый проведённый день. На WON и BANKRUPT пакет останавливается.
4. Деньги передавайте десятичными строками с точкой и максимум двумя знаками после неё. Количество — целое. Актуальные оптовые котировки включают скидку. Средняя стоимость может иметь четыре знака, стоимость всего запаса ведётся отдельно.
5. Нужен свежий снимок при VERSION_CONFLICT. При 503 проверьте состояние и повторите исходную команду с прежним ключом. Не меняйте тело или адрес при повторе. Ошибки возвращаются как application/problem+json с error_code, request_id и безопасными деталями. Для частичных обновлений без ключа отправляйте версию и сверяйте результат через GET.
6. Историю выбирайте по limit и offset. Без store_id финансовые отчёты консолидированы. По operation_id доступны проводки, движения, заказ либо запись кошелька. Сверка содержит шесть проверок. Список операций поддерживает type, store_id, day_from, day_to, product_id, category и q.

| Метод | Путь | X-Player-Token | Idempotency-Key |
| --- | --- | --- | --- |
| GET | `/health` | — | — |
| GET | `/api/v1/health` | — | — |
| POST | `/api/v1/session/init` | — | — |
| GET | `/api/v1/catalog/reference` | — | — |
| GET | `/api/v1/games` | Да | — |
| POST | `/api/v1/games` | Да | Необязателен |
| GET | `/api/v1/games/{game_id}` | Да | — |
| PATCH | `/api/v1/games/{game_id}` | Да | — |
| DELETE | `/api/v1/games/{game_id}` | Да | — |
| GET | `/api/v1/games/{game_id}/stores/{store_id}` | Да | — |
| GET | `/api/v1/games/{game_id}/stores/{store_id}/inventory` | Да | — |
| PATCH | `/api/v1/games/{game_id}/stores/{store_id}/inventory/{product_id}` | Да | — |
| GET | `/api/v1/games/{game_id}/inventory-movements` | Да | — |
| POST | `/api/v1/games/{game_id}/stores/{store_id}/purchases` | Да | Обязателен |
| POST | `/api/v1/games/{game_id}/stores/{store_id}/upgrade` | Да | Обязателен |
| POST | `/api/v1/games/{game_id}/stores` | Да | Обязателен |
| GET | `/api/v1/games/{game_id}/owner-wallet` | Да | — |
| POST | `/api/v1/games/{game_id}/owner-wallet/withdraw` | Да | Обязателен |
| GET | `/api/v1/games/{game_id}/owner-wallet/transactions` | Да | — |
| POST | `/api/v1/games/{game_id}/advance-day` | Да | Обязателен |
| POST | `/api/v1/games/{game_id}/simulate` | Да | Обязателен |
| POST | `/api/v1/games/{game_id}/stores/{store_id}/demand-reset` | Да | Обязателен |
| GET | `/api/v1/games/{game_id}/demand-resets` | Да | — |
| GET | `/api/v1/games/{game_id}/reports/daily/{day}/products` | Да | — |
| GET | `/api/v1/games/{game_id}/operations` | Да | — |
| GET | `/api/v1/games/{game_id}/operations/{operation_id}` | Да | — |
| GET | `/api/v1/games/{game_id}/audit/reconciliation` | Да | — |
| GET | `/api/v1/games/{game_id}/reports/daily` | Да | — |
| GET | `/api/v1/games/{game_id}/ledger` | Да | — |
| GET | `/api/v1/games/{game_id}/events` | Да | — |
