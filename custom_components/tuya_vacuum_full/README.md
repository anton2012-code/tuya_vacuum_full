# Tuya Vacuum (Full)

Кастомная интеграция Home Assistant для роботов-пылесосов Tuya / Tuvio
(протестировано на **Tuvio TR04MLBB**). Основана на открытом проекте
`tuya_vacuum_map_cloud` и расширяет его полным архивом карт, позиционированием
робота в реальном времени, сервисами управления и редактором карты.

## Возможности

| Компонент | Описание |
|---|---|
| `camera.tuya_vacuum_map` | Всегда показывает последнюю карту |
| `binary_sensor.tuya_vacuum_map_ready` | `on`, если карта успешно загружена |
| `sensor.tuya_vacuum_position` | X/Y/курс робота, опрос каждые 10 секунд |
| Архив карт | Все исторические карты (`file_type=collect_recode`) в PNG + JSON метаданные |

### Сервисы

| Сервис | Аргументы | Описание |
|---|---|---|
| `tuya_vacuum_full.start_clean` | `room_ids: [int, ...]` (необяз.) | Запустить уборку (всей квартиры или выбранных комнат) |
| `tuya_vacuum_full.stop_clean` | — | Остановить уборку |
| `tuya_vacuum_full.pause_clean` | — | Пауза |
| `tuya_vacuum_full.resume_clean` | — | Продолжить |
| `tuya_vacuum_full.locate` | — | «Найти робота» (звуковой сигнал) |
| `tuya_vacuum_full.upload_map` | `file_path`, `upload_to_cloud` | Загрузить PNG в облако Tuya или сохранить локально |
| `tuya_vacuum_full.edit_map` | `walls`, `erase`, `rename_room`, `merge_rooms` | Редактор карты; результат перекодируется tolerant-LZ4-кодером |

## Установка

1. **Скопируйте папку** `custom_components/tuya_vacuum_full` в каталог
   конфигурации Home Assistant:

   ```
   <config>/
   ├── configuration.yaml
   └── custom_components/
       └── tuya_vacuum_full/
           ├── __init__.py
           ├── api.py
           └── ...
   ```

2. **Добавьте секреты** в `secrets.yaml` (рядом с `configuration.yaml`):

   ```yaml
   tuya_client_id: "ВАШ_CLIENT_ID"
   tuya_client_secret: "ВАШ_CLIENT_SECRET"
   ```

   Ключи берутся на [iot.tuya.com](https://iot.tuya.com):
   *Cloud Project → Get API Credentials* (client_id / client_secret).
   Там же нужно включить **Service API** и добавить устройство пылесоса
   в проект (Device → Link Device).

3. **Перезапустите Home Assistant** (Settings → System → Restart).

4. **Добавьте интеграцию**: Settings → Devices & Services →
   **Add Integration → Tuya Vacuum (Full)**. Введите client_id, client_secret,
   регион (`cn`, `us`, `us-e`, `eu`, `eu-w`, `in`, `sg`), **virtual ID**
   устройства (виден в приложении Tuya/Smart Life: Device → Edit → Device ID),
   масштаб карты и включите отслеживание позиции.

   > В полях можно использовать подстановки из `secrets.yaml`:
   > `!secret tuya_client_id`, `!secret tuya_client_secret`.

## Дашборд (Lovelace)

Готовый дашборд лежит в `lovelace.yaml` (в корне пакета). Пример подключения
в `configuration.yaml`:

```yaml
lovelace:
  mode: yaml
```

затем скопируйте содержимое `lovelace.yaml` в `ui-lovelace.yaml` (или через
`!include lovelace.yaml`). Дашборд содержит:

* **picture-elements** — карта с маркером текущей позиции робота;
* кнопки **Start / Stop / Pause / Resume / Locate / Edit Map**;
* выпадающий список комнат (из последней карты) для уборки выбранных зон;
* карточку-карусель архива карт.

> Для работы карусели архива установите из HACS дополнение
> [gallery-card](https://github.com/custom-cards/gallery-card) или
> используйте встроенную карточку `entity` с `state_image`.

## Внешний план дома (Neonplan 3D и т. п.)

Положите `floorplan.json` в каталог конфигурации Home Assistant:

```json
{
  "name": "Neonplan 3D",
  "scale": 0.02,
  "offset": {"x": 1.5, "y": -0.8},
  "rotation_deg": 90,
  "image": "floorplan.png"
}
```

* `scale` — метры на пиксель плана;
* `offset` — смещение плана в метрах (переносит координаты карты к плану);
* `image` — необязательный PNG-фон, кладётся рядом с `floorplan.json`.

Преобразование координат выполняет `floorplan_integration.py`
(`FloorPlan.vacuum_to_floorplan`, `position_px`).

## Где хранятся карты

```
<config>/tuya_vacuum_full/<device_id>/
├── 2500197554.png        # последняя карта
├── 2500197554.json       # метаданные (record_id, время, комнаты, origin, зарядка)
├── 2500197553.png        # предыдущие карты...
└── 2500197554_edited.png # результат edit_map
```

## Устранение неполадок

* **Invalid auth** — проверьте ключи и регион (регион должен совпадать с
  дата-центром проекта на iot.tuya.com).
* **No maps in cloud** — сначала запустите уборку из приложения Tuya, чтобы
  карта попала в облако (`file_type=collect_recode`).
* Включите отладку:

  ```yaml
  logger:
    logs:
      custom_components.tuya_vacuum_full: debug
  ```
