# LibreOffice headless для DDS

LibreOffice используется только для PDF-предпросмотра Office-документов.
Если его нет, DDS остаётся работоспособным: DOCX/XLSX/XLS обрабатываются
native-путём, а `.doc` без LibreOffice недоступен для PDF-просмотра.

## Переменные

| Переменная | Назначение |
|---|---|
| `DDS_OFFICE_RENDERER` | `auto` (по умолчанию), `libreoffice`, `native` |
| `DDS_LIBREOFFICE_BIN` | полный путь к `soffice.exe`/`soffice` |
| `DDS_LIBREOFFICE_PROFILE_ROOT` | каталог временных профилей |
| `DDS_LIBREOFFICE_VERSION` | необязательная метка версии |
| `DDS_OFFICE_CACHE_DIR` | дисковый кэш PDF |
| `DDS_OFFICE_TMP_DIR` | временные файлы конвертации |
| `DDS_OFFICE_CACHE_MAX_MB` | лимит кэша |
| `DDS_OFFICE_MAX_PAGES` | максимум страниц |
| `DDS_OFFICE_PREVIEW_PAGES` | страниц в предпросмотре (по умолчанию 10) |
| `DDS_OFFICE_CONVERT_TIMEOUT` | таймаут конвертации, секунды |
| `DDS_OFFICE_CONVERT_CONCURRENCY` | параллельные конвертации |
| `DDS_OFFICE_QUEUE_TIMEOUT` | ожидание очереди |

## Ограничения

- конвертация изолирована отдельным процессом с таймаутом;
- кэш ограничен и очищается по бюджету;
- при отсутствии LibreOffice `.doc` не рендерится в PDF;
- Windows-подготовка: `tools/prepare_libreoffice_windows.ps1`.

Проверка готовности: `GET /api/system/office-renderer`.
