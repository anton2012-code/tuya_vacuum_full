# Tuya Vacuum (Full) — HACS custom integration for Home Assistant

Кастомная интеграция Home Assistant для роботов-пылесосов Tuya / Tuvio
(протестировано на **Tuvio TR04MLBB**). Основана на открытом проекте
`tuya_vacuum_map_cloud` и расширяет его:

* полный архив исторических карт из Tuya Cloud (`file_type=collect_recode`) — PNG + метаданные (record_id, время, комнаты, origin, позиция зарядки);
* `camera.tuya_vacuum_map` — всегда последняя карта;
* `binary_sensor.tuya_vacuum_map_ready` — валидная карта доступна;
* `sensor.tuya_vacuum_position` — X/Y/курс робота в реальном времени (опрос `/v1.0/devices/{device_id}/status` каждые 10 с);
* сервисы `start_clean` (с выбором комнат), `stop_clean`, `pause_clean`, `resume_clean`, `locate`, `upload_map`, `edit_map` (редактор стен/комнат с перекодированием LZ4);
* привязка к внешнему плану этажа (`floorplan.json`, напр. Neonplan 3D) через `floorplan_integration.py`;
* готовый Lovelace-дашборд (`lovelace.yaml`) с картой, позицией робота, кнопками сервисов, списком комнат и каруселью архива карт.

Все настройки (client_id, client_secret, регион, device_id, масштаб карты,
отслеживание позиции) вводятся через UI config flow.

## Установка через HACS

1. Добавьте этот репозиторий в HACS: **HACS → Integrations → ⋮ → Custom repositories**
   → URL `https://github.com/anton2012-code/tuya_vacuum_full`, категория **Integration**.
2. Установите **Tuya Vacuum (Full)** и перезапустите Home Assistant.
3. Добавьте `tuya_client_id` и `tuya_client_secret` в `secrets.yaml`.
4. **Settings → Devices & Services → Add Integration → Tuya Vacuum (Full)** —
   введите ключи, регион и Device ID пылесоса.

Подробная инструкция — в [custom_components/tuya_vacuum_full/README.md](custom_components/tuya_vacuum_full/README.md).

## Ручная установка

Скопируйте папку `custom_components/tuya_vacuum_full` в каталог конфигурации
Home Assistant (`<config>/custom_components/tuya_vacuum_full/`), добавьте секреты
в `secrets.yaml`, перезапустите HA и добавьте интеграцию через UI.

## Документация

* [Интеграция: установка, дашборд, floorplan](custom_components/tuya_vacuum_full/README.md)
* [Tuya IoT Cloud](https://iot.tuya.com) — ключи проекта (Access ID / Access Secret)
