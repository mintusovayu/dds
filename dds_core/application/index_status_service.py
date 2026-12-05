"""Кэш и расчёт фактического состояния индексации."""

from __future__ import annotations

import threading
import time

from ..domain import config
from ..domain.documents import ITextIndexer
from ..domain.models import IndexState, IndexStatus
from ..domain.repositories import IScanErrorRepository, IScanStateRepository
from ..domain.scanning import IHasher, IScanner


class IndexStatusService:
    """Единственная ответственность — расчёт/кэш IndexStatus."""

    def __init__(
        self,
        scanner: IScanner,
        hasher: IHasher,
        indexer: ITextIndexer,
        scan_state_repository: IScanStateRepository,
        scan_error_repository: IScanErrorRepository | None = None,
    ) -> None:
        self._scanner = scanner
        self._hasher = hasher
        self._indexer = indexer
        self._scan_state_repository = scan_state_repository
        self._scan_error_repository = scan_error_repository
        self._index_status_cache: IndexStatus | None = None
        self._index_status_at: float = 0.0
        self._index_status_lock = threading.Lock()
        self._index_status_refresh_lock = threading.Lock()
        self._refreshing = False

    def is_refreshing(self) -> bool:
        """Идёт ли тяжёлый пересчёт состояния индекса."""
        return self._refreshing

    def get_cached_index_status(self, rd_directory: str) -> IndexStatus:  # noqa: ARG002
        """
        Возвращает кэшированное состояние индексации.

        Не выполняет тяжёлых операций (сканирование каталога,
        чтение всей таблицы ``documents``, хеширование файлов).
        Возвращает кэш, если он актуален (возраст меньше
        ``INDEX_STATUS_CACHE_TTL_SECONDS``).

        Если кэш пуст или устарел, возвращает заглушку с
        состоянием ``IndexState.UNKNOWN`` и сообщением о
        необходимости обновления.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Захват ``_index_status_lock``.                      |
        +---+-----------------------------------------------------+
        | 2 | Если кэш существует и возраст < TTL:                |
        |   | → возврат кэша.                                     |
        +---+-----------------------------------------------------+
        | 3 | Иначе: возврат заглушки ``IndexStatus`` с           |
        |   | состоянием ``UNKNOWN`` и сообщением о               |
        |   | необходимости обновления.                           |
        +---+-----------------------------------------------------+

        Примечание:
        Метод является синхронным и не выполняет блокирующих
        операций. Может вызываться из асинхронного контекста
        без ``run_in_executor``.

        Args:
            rd_directory: Путь к каталогу рабочей документации.
                Используется для формирования сообщения.

        Returns:
            ``IndexStatus`` с кэшированным состоянием или заглушкой.
        """
        with self._index_status_lock:
            if self._index_status_cache is not None:
                age = time.monotonic() - self._index_status_at
                if age < config.INDEX_STATUS_CACHE_TTL_SECONDS:
                    return self._index_status_cache

            # Кэш пуст или устарел. Не выполняем тяжёлый пересчёт
            # здесь, но не врём про доступность поиска: если в БД
            # уже есть документы, поиск работает.
            has_documents = False
            try:
                has_documents = bool(self._scan_state_repository.has_documents())
            except Exception:
                has_documents = False
            return IndexStatus(
                state=IndexState.UNKNOWN,
                total_files_in_directory=0,
                indexed_files=0,
                duplicate_files_on_disk=0,
                new_files=0,
                modified_files=0,
                unindexed_files=0,
                search_available=has_documents,
                message=(
                    "Состояние индекса ещё не рассчитано. Нажмите «Обновить»."
                    if not has_documents
                    else "Состояние индекса ещё не рассчитано; поиск доступен. Нажмите «Обновить»."
                ),
            )

    def refresh_index_status(
        self,
        rd_directory: str,
        force: bool = False,
    ) -> IndexStatus:
        """
        Выполняет принудительный пересчёт состояния индексации.

        Выполняет тяжёлый расчёт (сканирование каталога, чтение
        таблицы ``documents``, хеширование изменённых файлов) и
        сохраняет результат в кэш.

        Защита от слишком частого пересчёта:
        Если с момента последнего пересчёта прошло меньше
        ``INDEX_STATUS_MIN_REFRESH_INTERVAL_SECONDS`` и ``force``
        не установлен, возвращается кэшированный результат.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Если ``force == False``: проверка минимального      |
        |   | интервала. Если интервал не соблюдён и кэш          |
        |   | существует → возврат кэша.                          |
        +---+-----------------------------------------------------+
        | 2 | Вызов ``_calculate_index_status(rd_directory)``     |
        |   | → тяжёлый расчёт.                                   |
        +---+-----------------------------------------------------+
        | 3 | Захват ``_index_status_lock``.                      |
        +---+-----------------------------------------------------+
        | 4 | Сохранение результата в кэш.                        |
        +---+-----------------------------------------------------+
        | 5 | Обновление ``_index_status_at``.                    |
        +---+-----------------------------------------------------+
        | 6 | Освобождение блокировки → возврат результата.       |
        +---+-----------------------------------------------------+

        Примечание:
        Метод является синхронным и выполняет блокирующие
        операции (сканирование каталога, чтение из БД,
        хеширование файлов). При вызове из асинхронного
        контекста должен вызываться через ``run_in_executor``
        с использованием ``scan_executor``.

        Args:
            rd_directory: Путь к каталогу рабочей документации.
            force: Если ``True``, пересчёт выполняется независимо
                от минимального интервала.

        Returns:
            ``IndexStatus`` с фактическим состоянием индексации.
        """
        request_started = time.monotonic()
        # Single-flight: сотни первых загрузок страниц не должны
        # одновременно сканировать каталог и хешировать файлы.
        with self._index_status_refresh_lock:
            with self._index_status_lock:
                if self._index_status_cache is not None:
                    age = time.monotonic() - self._index_status_at
                    # Другой поток уже обновил кэш, пока мы ждали.
                    if self._index_status_at >= request_started:
                        return self._index_status_cache
                    if not force and age < config.INDEX_STATUS_MIN_REFRESH_INTERVAL_SECONDS:
                        return self._index_status_cache

            self._refreshing = True
            try:
                result = self._calculate_index_status(rd_directory)
            finally:
                self._refreshing = False

            with self._index_status_lock:
                self._index_status_cache = result
                self._index_status_at = time.monotonic()

            return result

    # ------------------------------------------------------------------
    # Фактическое состояние индексации (тяжёлый расчёт)
    # ------------------------------------------------------------------

    def _calculate_index_status(self, rd_directory: str) -> IndexStatus:
        """
        Вычисляет фактическое состояние индексации системы.

        Анализирует данные в БД и файловой системе для определения
        реального состояния индексации. Это источник истины для
        отображения состояния системы.

        Исправление "пропавших 5%" (Дубликаты на диске):
        Если файл на диске отсутствует в БД по пути, метод не
        считает его сразу "новым". Сначала вычисляется его хеш.
        Если хеш совпадает с уже проиндексированным документом,
        файл учитывается как ``duplicate_files_on_disk``.
        Это обеспечивает математический баланс:
        ``Total = Indexed + Duplicates + New + Modified``.

        Примечание (Фаза 4):
        Метод является синхронным и выполняет блокирующие операции
        (сканирование каталога, чтение из БД, хеширование файлов).
        При вызове из асинхронного контекста должен вызываться
        через ``run_in_executor``.

        Примечание (скорректированный план):
        Метод является приватным. Публичный доступ к состоянию
        индексации осуществляется через ``get_cached_index_status``
        и ``refresh_index_status``.

        Ленивое хеширование (Фаза 2 оптимизации):
        При сравнении файлов на диске с данными в БД сначала
        проверяются метаданные файла (размер и дата последнего
        изменения). Если метаданные совпадают с сохранёнными
        значениями ``cached_size`` и ``cached_mtime``, файл
        считается проиндексированным без хеширования. Хеширование
        выполняется только для файлов, метаданные которых
        изменились. Это значительно ускоряет определение состояния
        индексации для больших каталогов РД.

        Логика определения состояния:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Сканировать каталог РД и получить список файлов.    |
        +---+-----------------------------------------------------+
        | 2 | Получить список проиндексированных документов из    |
        |   | БД (включая сохранённые метаданные).                |
        +---+-----------------------------------------------------+
        | 3 | Для каждого файла на диске:                         |
        |   | a. Если пути нет в БД → вычислить хеш.              |
        |   |    - Если хеш есть в БД → ``duplicate_files_on_disk``|
        |   |    - Иначе → ``new_files``.                         |
        |   | b. Если путь есть в БД → сравнить метаданные.       |
        |   |    - Если совпадают → ``indexed_files``.            |
        |   |    - Если нет → вычислить хеш.                      |
        |   |      * Если хеш изменился → ``modified_files``.     |
        |   |      * Если хеш совпал → ``indexed_files``.         |
        +---+-----------------------------------------------------+
        | 4 | Определить состояние и сформировать сообщение.      |
        +---+-----------------------------------------------------+

        Для документов, проиндексированных до применения миграции
        версии 2, поля ``cached_size`` и ``cached_mtime`` содержат
        значения по умолчанию (0 и пустая строка). Это приведёт
        к хешированию файла при первом определении состояния
        после миграции.

        Args:
            rd_directory: Путь к каталогу рабочей документации.

        Returns:
            ``IndexStatus`` с фактическим состоянием индексации.
        """
        # Сканировать каталог РД
        try:
            files = self._scanner.scan_directory(rd_directory)
        except Exception:
            return IndexStatus(
                state=IndexState.EMPTY,
                total_files_in_directory=0,
                indexed_files=0,
                duplicate_files_on_disk=0,
                new_files=0,
                modified_files=0,
                unindexed_files=0,
                search_available=False,
                message="Каталог РД недоступен.",
            )

        total_files_in_directory = len(files)

        indexed_docs = self._scan_state_repository.indexed_hash_rows()
        indexed_by_path: dict[str, tuple[str, int, str]] = {}
        for row in indexed_docs:
            indexed_by_path[str(row[0])] = (
                str(row[1]),
                int(row[2]),
                str(row[3]),
            )

        indexed_files = 0
        duplicate_files_on_disk = 0
        new_files = 0
        modified_files = 0
        excluded_files = 0
        excluded_paths = self._excluded_file_paths()

        for file_path in files:
            relative_path = self._scanner.get_relative_path(
                file_path,
                rd_directory,
            )
            normalized_path = self._normalize_path(relative_path)

            # Файлы, которые скан уже классифицировал как пустые,
            # битые, зашифрованные или слишком большие, не являются
            # «непроиндексированным остатком»: повторный запуск
            # сканирования их не исправит.
            if normalized_path in excluded_paths:
                excluded_files += 1
                continue

            if relative_path not in indexed_by_path:
                # Файла нет в БД по пути. Проверяем, не является ли он дубликатом.
                try:
                    current_hash = self._hasher.compute_hash(file_path)
                    existing_by_hash = self._indexer.get_document_by_hash(current_hash)
                    if existing_by_hash is not None:
                        duplicate_files_on_disk += 1
                    else:
                        new_files += 1
                except Exception:
                    # Если не удалось хешировать (битый файл), считаем новым/ошибочным
                    new_files += 1
                continue

            stored_hash, cached_size, cached_mtime = indexed_by_path[relative_path]
            file_info = self._scanner.get_file_info(file_path)
            current_size = file_info.get("file_size", 0)
            current_mtime = file_info.get("last_modified", "")

            # Проверка ленивого хеширования
            if cached_size == current_size and cached_mtime == current_mtime:
                indexed_files += 1
                continue

            # Метаданные изменились, проверяем хеш
            try:
                current_hash = self._hasher.compute_hash(file_path)
            except Exception:
                modified_files += 1
                continue

            if current_hash != stored_hash:
                modified_files += 1
            else:
                # Метаданные изменились, но хеш совпал (например, пересохранение без изменений)
                indexed_files += 1

        unindexed_files = new_files + modified_files

        # Исправление search_available: базируемся на наличии документов в БД,
        # а не на indexed_files (файлы на диске)
        search_available = self._scan_state_repository.has_documents()

        # Определение состояния и сообщения
        if total_files_in_directory == 0:
            state = IndexState.NO_SOURCE_FILES
            message = "В каталоге РД нет файлов для индексации."
        elif (
            indexed_files == 0
            and duplicate_files_on_disk == 0
            and total_files_in_directory > 0
        ):
            if excluded_files == total_files_in_directory:
                state = IndexState.NO_SOURCE_FILES
                message = (
                    f"Все {total_files_in_directory} файлов РД исключены "
                    "как пустые, битые, зашифрованные или слишком большие. "
                    "Индексировать нечего."
                )
            else:
                state = IndexState.EMPTY
                message = (
                    f"Сканирование не выполнялось. "
                    f"В каталоге РД {total_files_in_directory} файлов. "
                    "Запустите сканирование."
                )
        elif unindexed_files == 0:
            if indexed_files > 0:
                state = IndexState.FULLY_INDEXED
                msg_parts = [
                    f"Индексация завершена. {indexed_files} уникальных файлов проиндексированы."
                ]
                if duplicate_files_on_disk > 0:
                    msg_parts.append(f"Обнаружено {duplicate_files_on_disk} дубликатов на диске.")
                if excluded_files > 0:
                    msg_parts.append(f"{excluded_files} файлов исключены по свойствам источника.")
                msg_parts.append("Поиск доступен.")
                message = " ".join(msg_parts)
            else:
                # Все файлы на диске — дубликаты, оригиналы отсутствуют
                state = IndexState.NEEDS_UPDATE
                message = (
                    f"Все {duplicate_files_on_disk} файлов на диске являются дубликатами "
                    f"ранее проиндексированных документов. "
                    f"Запустите сканирование для переиндексации."
                )
        elif indexed_files > 0 and unindexed_files > 0:
            state = IndexState.PARTIALLY_INDEXED
            message = (
                f"Индексация не завершена. "
                f"{indexed_files} из {total_files_in_directory} файлов "
                f"проиндексировано. "
                f"Запустите сканирование для индексации "
                f"оставшихся {unindexed_files} файлов."
            )
        else:
            state = IndexState.NEEDS_UPDATE
            if indexed_files == 0:
                message = (
                    f"Обнаружено {unindexed_files} новых или изменённых файлов"
                    + (
                        f" и {duplicate_files_on_disk} дубликатов"
                        if duplicate_files_on_disk > 0
                        else ""
                    )
                    + ". Запустите сканирование для создания индекса."
                )
            else:
                message = (
                    "Обнаружены новые или изменённые файлы. "
                    "Запустите сканирование для обновления индекса."
                )

        return IndexStatus(
            state=state,
            total_files_in_directory=total_files_in_directory,
            indexed_files=indexed_files,
            duplicate_files_on_disk=duplicate_files_on_disk,
            new_files=new_files,
            modified_files=modified_files,
            unindexed_files=unindexed_files,
            excluded_files=excluded_files,
            search_available=search_available,
            message=message,
        )

    @staticmethod
    def _normalize_path(value: str) -> str:
        return str(value).replace("\\", "/").strip()

    def _excluded_file_paths(self) -> set[str]:
        """Возвращает пути, исключённые по свойствам исходного файла.

        Использует последний скан и отчёт ``scan_errors``. В отличие
        от настоящих ошибок (I/O, timeout, потеря буфера), пустые,
        битые и слишком большие файлы считаются исключёнными.
        """
        repository = self._scan_error_repository
        if repository is None:
            return set()
        try:
            last_scan = self._scan_state_repository.last_scan_state()
            if not last_scan:
                return set()
            scan_id = int(last_scan[0])
            # После primary всегда идёт secondary; его scan_id не
            # содержит ошибок primary. Берём последний primary.
            if str(last_scan[1]) != "primary":
                get_primary = getattr(
                    self._scan_state_repository,
                    "last_scan_state_for_phase",
                    None,
                )
                if callable(get_primary):
                    primary = get_primary("primary")
                    if primary is not None:
                        scan_id = int(primary[0])
            total = repository.count_by_scan(scan_id)
            errors = []
            offset = 0
            while offset < total:
                chunk = repository.list_by_scan(scan_id, limit=1000, offset=offset)
                if not chunk:
                    break
                errors.extend(chunk)
                offset += len(chunk)
            return {
                self._normalize_path(error.file_path)
                for error in errors
                if error.error_code.is_excluded_file_issue
            }
        except Exception:
            return set()

    # ------------------------------------------------------------------
    # Вспомогательные методы для работы с scan_state
    # ------------------------------------------------------------------
