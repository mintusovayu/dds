/**
 * Модуль управления SSE-подключением (Server-Sent Events).
 *
 * Обеспечивает подключение к эндпоинту ``/api/scan/progress``
 * для получения обновлений прогресса сканирования в реальном
 * времени. Модуль инкапсулирует логику подключения, обработки
 * событий, переподключения при разрыве соединения и корректного
 * завершения.
 *
 * Архитектура модуля:
 *
 * +----------------------------------+----------------------------------+
 * | Компонент                        | Ответственность                  |
 * +==================================+==================================+
 * | ``SSEManager``                   | Управление жизненным циклом      |
 * |                                  | SSE-подключения: подключение,    |
 * |                                  | отключение, переподключение.     |
 * +----------------------------------+----------------------------------+
 * | ``EventDispatcher``              | Диспетчеризация полученных       |
 * |                                  | событий зарегистрированным       |
 * |                                  | обработчикам.                    |
 * +----------------------------------+----------------------------------+
 *
 * Изменения, внесённые в рамках индикации вторичного сканирования:
 *
 * +----------------------------------+----------------------------------+
 * | Изменение                        | Описание                         |
 * +==================================+==================================+
 * | Добавлены методы                 | ``onSecondaryStarted``,           |
 * |                                  | ``onSecondaryProgress``,          |
 * |                                  | ``onSecondaryCompleted`` для      |
 * |                                  | подписки на события вторичного   |
 * |                                  | сканирования.                    |
 * +----------------------------------+----------------------------------+
 * | Расширена обработка ``onmessage``| Теперь различаются события       |
 * |                                  | первичного (``phase="primary"``) |
 * |                                  | и вторичного (``phase=            |
 * |                                  | "secondary"``) сканирования.     |
 * +----------------------------------+----------------------------------+
 * | Уточнена логика завершения       | Поток завершается после          |
 * |                                  | получения завершающего события   |
 * |                                  | любого типа (первичного или      |
 * |                                  | вторичного).                     |
 * +----------------------------------+----------------------------------+
 *
 * Принципы:
 * - Модуль не содержит бизнес-логики — только управление
 *   подключением и диспетчеризация событий.
 * - Данные загружаются через REST API (``/api/scan/progress``),
 *   а не напрямую из БД (инверсия зависимостей).
 * - Модуль не зависит от конкретных компонентов интерфейса.
 * - Обработчики событий регистрируются через публичные методы
 *   и вызываются при получении соответствующих событий.
 * - Модуль инкапсулирован в IIFE для предотвращения загрязнения
 *   глобального пространства имён.
 *
 * Формат событий от сервера:
 *
 * +----------------------------------+----------------------------------+
 * | Тип события                      | Описание                         |
 * +==================================+==================================+
 * | ``{"scan_id": 0, "phase":        | Начальное состояние при          |
 * | "primary", "status": "running",  | подключении.                     |
 * | "processed_files": 10, ...}`     |                                  |
 * +----------------------------------+----------------------------------+
 * | ``{"scan_id": 1, "phase":        | Обновление прогресса             |
 * | "primary", "status": "running",  | первичного сканирования.         |
 * | "processed_files": 42, ...}`     |                                  |
 * +----------------------------------+----------------------------------+
 * | ``{"scan_id": 1, "phase":        | Завершение первичного            |
 * | "primary", "status": "completed",| сканирования. Поток              |
 * | ...}`                            | завершается после этого события. |
 * +----------------------------------+----------------------------------+
 * | ``{"scan_id": 1, "phase":        | Начало вторичного сканирования.  |
 * | "secondary", "status": "running",|                                  |
 * | "stage": "started", ...}`        |                                  |
 * +----------------------------------+----------------------------------+
 * | ``{"scan_id": 1, "phase":        | Обновление прогресса вторичного  |
 * | "secondary", "status": "running",| сканирования.                    |
 * | "stage": "metadata_update" или   |                                  |
 * | "modules", ...}`                 |                                  |
 * +----------------------------------+----------------------------------+
 * | ``{"scan_id": 1, "phase":        | Завершение вторичного            |
 * | "secondary", "status": "completed"| сканирования. Поток              |
 * | или "error", ...}`               | завершается после этого события. |
 * +----------------------------------+----------------------------------+
 * | ``{"heartbeat": true}``          | Событие сердцебиения для         |
 * |                                  | поддержания соединения.          |
 * |                                  | Игнорируется клиентом.           |
 * +----------------------------------+----------------------------------+
 *
 * Обработка событий ``heartbeat`` (скорректированный план):
 * Сервер периодически отправляет событие ``{"heartbeat": true}``
 * для поддержания соединения через прокси и фаерволы. Клиент
 * должен игнорировать такие события и не вызывать обработчики
 * прогресса.
 *
 * Переподключение при разрыве соединения:
 * При возникновении ошибки подключения модуль выполняет
 * автоматическое переподключение с экспоненциальной задержкой.
 * Максимальное количество попыток переподключения ограничено
 * для предотвращения бесконечных циклов.
 *
 * Зависимости:
 * - Нет внешних зависимостей (без фреймворков).
 * - Использует нативный ``EventSource`` для SSE.
 *
 * Подключение в ``main.html``:
 *
 * .. code-block:: html
 *
 *    <script src="/static/js/ui_state_manager.js"></script>
 *    <script src="/static/js/sse.js"></script>
 *    <script src="/static/js/document.js"></script>
 *    <script src="/static/js/filter_coordinator.js"></script>
 *    <script src="/static/js/search.js"></script>
 *    <script src="/static/js/settings.js"></script>
 *    <script src="/static/js/app.js"></script>
 *
 * Пример использования:
 *
 * .. code-block:: javascript
 *
 *    // Регистрация обработчиков первичного сканирования
 *    SSEModule.onProgress(function (data) {
 *        console.log("Прогресс первичного:", data.processed_files);
 *    });
 *
 *    SSEModule.onComplete(function (data) {
 *        console.log("Первичное завершено:", data.status);
 *    });
 *
 *    // Регистрация обработчиков вторичного сканирования
 *    SSEModule.onSecondaryStarted(function (data) {
 *        console.log("Вторичное началось");
 *    });
 *
 *    SSEModule.onSecondaryProgress(function (data) {
 *        console.log("Прогресс вторичного:", data.progress_percent);
 *    });
 *
 *    SSEModule.onSecondaryCompleted(function (data) {
 *        console.log("Вторичное завершено:", data.status);
 *    });
 *
 *    // Подключение к эндпоинту
 *    SSEModule.connect();
 *
 *    // Проверка состояния
 *    if (SSEModule.isConnected()) {
 *        // ...
 *    }
 *
 *    // Отключение при необходимости
 *    SSEModule.disconnect();
 */

(function () {
    "use strict";

    /* ==============================================================
       1. Константы
       ============================================================== */

    /**
     * Эндпоинт SSE для получения прогресса сканирования.
     * @type {string}
     */
    var SSE_ENDPOINT = "/api/scan/progress";

    /**
     * Максимальное количество попыток переподключения.
     * После исчерпания попыток модуль прекращает попытки
     * и вызывает обработчик ошибки с соответствующим сообщением.
     * @type {number}
     */
    var MAX_RECONNECT_ATTEMPTS = 5;

    /**
     * Начальная задержка перед переподключением (в миллисекундах).
     * Задержка удваивается при каждой попытке (экспоненциальная
     * задержка).
     * @type {number}
     */
    var INITIAL_RECONNECT_DELAY_MS = 1000;

    /**
     * Максимальная задержка перед переподключением (в миллисекундах).
     * @type {number}
     */
    var MAX_RECONNECT_DELAY_MS = 30000;

    /* ==============================================================
       2. Диспетчер событий
       ============================================================== */

    /**
     * Диспетчер событий.
     *
     * Хранит зарегистрированные обработчики для каждого типа
     * событий и вызывает их при получении соответствующих данных.
     *
     * Операции:
     * +----------------------------------+----------------------------------+
     * | Метод                            | Описание                         |
     * +==================================+==================================+
     * | ``register(type, callback)``     | Регистрация обработчика.         |
     * +----------------------------------+----------------------------------+
     * | ``dispatch(type, data)``         | Вызов обработчиков.              |
     * +----------------------------------+----------------------------------+
     * | ``clear()``                      | Удаление всех обработчиков.      |
     * +----------------------------------+----------------------------------+
     */
    var EventDispatcher = {

        /**
         * Хранилище обработчиков.
         * Ключ — тип события, значение — массив функций.
         * @type {Object.<string, Array.<Function>>}
         */
        _handlers: {},

        /**
         * Регистрирует обработчик для указанного типа событий.
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Если массив обработчиков для типа не существует,    |
         * |   | создать пустой массив.                              |
         * +---+-----------------------------------------------------+
         * | 2 | Добавить обработчик в массив.                       |
         * +---+-----------------------------------------------------+
         *
         * @param {string} type — Тип события.
         * @param {Function} callback — Функция-обработчик.
         */
        register: function (type, callback) {
            if (!this._handlers[type]) {
                this._handlers[type] = [];
            }
            this._handlers[type].push(callback);
        },

        /**
         * Вызывает все зарегистрированные обработчики
         * для указанного типа событий.
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Если обработчиков для типа нет — выход.             |
         * +---+-----------------------------------------------------+
         * | 2 | Для каждого обработчика:                            |
         * |   | a. Попытка вызова ``callback(data)``.               |
         * |   | b. При ошибке — логирование в консоль.              |
         * +---+-----------------------------------------------------+
         *
         * @param {string} type — Тип события.
         * @param {Object} data — Данные события.
         */
        dispatch: function (type, data) {
            var handlers = this._handlers[type];
            if (!handlers || handlers.length === 0) {
                return;
            }
            for (var i = 0; i < handlers.length; i++) {
                try {
                    handlers[i](data);
                } catch (e) {
                    console.error(
                        "Ошибка в обработчике события '" + type + "':",
                        e
                    );
                }
            }
        },

        /**
         * Удаляет все зарегистрированные обработчики.
         */
        clear: function () {
            this._handlers = {};
        }
    };

    /* ==============================================================
       3. Менеджер SSE-подключения
       ============================================================== */

    /**
     * Менеджер SSE-подключения.
     *
     * Управляет жизненным циклом подключения к эндпоинту
     * ``/api/scan/progress``: подключение, обработка событий,
     * переподключение при разрыве, корректное завершение.
     *
     * Операции:
     * +----------------------------------+----------------------------------+
     * | Метод                            | Описание                         |
     * +==================================+==================================+
     * | ``connect()``                    | Подключение к эндпоинту.         |
     * +----------------------------------+----------------------------------+
     * | ``disconnect()``                 | Отключение от эндпоинта.         |
     * +----------------------------------+----------------------------------+
     * | ``reconnect()``                  | Переподключение при разрыве.     |
     * +----------------------------------+----------------------------------+
     * | ``isConnected()``                | Проверка активного подключения.  |
     * +----------------------------------+----------------------------------+
     * | ``onProgress(callback)``         | Регистрация обработчика          |
     * |                                  | прогресса первичного сканирования.|
     * +----------------------------------+----------------------------------+
     * | ``onComplete(callback)``         | Регистрация обработчика          |
     * |                                  | завершения первичного сканирования.|
     * +----------------------------------+----------------------------------+
     * | ``onError(callback)``            | Регистрация обработчика          |
     * |                                  | ошибок.                          |
     * +----------------------------------+----------------------------------+
     * | ``onSecondaryStarted(callback)`` | Регистрация обработчика начала   |
     * |                                  | вторичного сканирования.         |
     * +----------------------------------+----------------------------------+
     * | ``onSecondaryProgress(callback)``| Регистрация обработчика прогресса|
     * |                                  | вторичного сканирования.         |
     * +----------------------------------+----------------------------------+
     * | ``onSecondaryCompleted(callback)``| Регистрация обработчика завершения|
     * |                                  | вторичного сканирования.         |
     * +----------------------------------+----------------------------------+
     */
    var SSEManager = {

        /**
         * Текущий экземпляр ``EventSource``.
         * ``null``, если подключение не активно.
         * @type {EventSource|null}
         */
        _eventSource: null,

        /**
         * Флаг активности подключения.
         * @type {boolean}
         */
        _connected: false,

        /**
         * Текущее количество попыток переподключения.
         * @type {number}
         */
        _reconnectAttempts: 0,

        /**
         * Таймер для отложенного переподключения.
         * @type {number|null}
         */
        _reconnectTimer: null,

        /**
         * Last event id for replay after a manual reconnect.
         * @type {number}
         */
        _lastEventId: 0,

        /**
         * Подключается к эндпоинту SSE.
         *
         * При ручном вызове отменяет запланированный таймер
         * переподключения и сбрасывает счётчик попыток, чтобы
         * избежать дублирующих соединений.
         *
         * Операции:
         * +----+-----------------------------------------------------+
         * | №  | Описание                                            |
         * +====+=====================================================+
         * | 1  | Отмена таймера переподключения (если есть).         |
         * +----+-----------------------------------------------------+
         * | 2  | Сброс ``_reconnectAttempts = 0``.                   |
         * +----+-----------------------------------------------------+
         * | 3  | Если уже подключено — выход.                        |
         * +----+-----------------------------------------------------+
         * | 4  | Создание ``EventSource`` для эндпоинта.             |
         * +----+-----------------------------------------------------+
         * | 5  | Установка обработчиков ``onmessage``, ``onopen``,   |
         * |    | ``onerror``.                                        |
         * +----+-----------------------------------------------------+
         */
        connect: function () {
            // Отменяем ранее запланированный таймер переподключения,
            // чтобы предотвратить создание дублирующего соединения.
            if (this._reconnectTimer !== null) {
                clearTimeout(this._reconnectTimer);
                this._reconnectTimer = null;
            }

            // Счётчик попыток сбрасывается только в onopen.
            // Иначе reconnect() каждую секунду обнуляет backoff
            // и создаёт бесконечный цикл повторных подключений.

            if (this._connected && this._eventSource) {
                return;
            }

            var self = this;

            // Manual reconnect creates a new EventSource, so the browser
            // cannot send Last-Event-ID automatically. Pass it explicitly.
            var url = SSE_ENDPOINT;
            if (this._lastEventId > 0) {
                url += (url.indexOf("?") >= 0 ? "&" : "?") +
                    "lastEventId=" + encodeURIComponent(this._lastEventId);
            }
            this._eventSource = new EventSource(url);

            // Обработчик получения сообщений
            this._eventSource.onmessage = function (event) {
                try {
                    var data = JSON.parse(event.data);

                    // Игнорирование событий сердцебиения
                    if (data.heartbeat) {
                        return;
                    }
                    if (event.lastEventId) {
                        var parsedId = parseInt(event.lastEventId, 10);
                        if (!isNaN(parsedId) && parsedId > 0) {
                            self._lastEventId = parsedId;
                        }
                    }
                    if (data.event_id) {
                        var dataId = parseInt(data.event_id, 10);
                        if (!isNaN(dataId) && dataId > 0) {
                            self._lastEventId = dataId;
                        }
                    }
                    if (data.event === "gap") {
                        EventDispatcher.dispatch("gap", data);
                        EventDispatcher.dispatch("warning", {
                            message: "Потеряно событий: " + (data.dropped || "?"),
                            severity: "warning"
                        });
                        return;
                    }

                    if (data.event === "scan.cancel_requested") {
                        EventDispatcher.dispatch("cancel_requested", data);
                        return;
                    }
                    if (data.event === "scan.cancelled") {
                        EventDispatcher.dispatch("cancelled", data);
                        self.disconnect();
                        return;
                    }

                    if (data.event === "warning") {
                        EventDispatcher.dispatch("warning", data);
                        return;
                    }

                    if (data.event === "scan.snapshot") {
                        if (data.status === "running") {
                            EventDispatcher.dispatch("progress", data);
                        } else {
                            EventDispatcher.dispatch("complete", data);
                            if (data.phase === "secondary") {
                                EventDispatcher.dispatch("secondary_completed", data);
                            }
                            self.disconnect();
                        }
                        return;
                    }

                    // Разделение первичного и вторичного сканирования
                    if (data.phase === "secondary") {
                        // Вторичное сканирование
                        if (data.status === "running" && data.stage === "started") {
                            EventDispatcher.dispatch("secondary_started", data);
                        } else if (data.status === "running") {
                            // Обновление прогресса вторичного сканирования
                            EventDispatcher.dispatch("secondary_progress", data);
                        } else {
                            // Завершение вторичного сканирования
                            EventDispatcher.dispatch("secondary_completed", data);
                            // Поток завершается после финального события
                            self.disconnect();
                        }
                    } else {
                        // Первичное сканирование
                        if (data.status === "running") {
                            EventDispatcher.dispatch("progress", data);
                        } else {
                            EventDispatcher.dispatch("complete", data);
                            // Успешный primary ещё продолжится вторичной
                            // обработкой; поток закроется на secondary_completed.
                            if (data.status !== "completed") {
                                self.disconnect();
                            }
                        }
                    }
                } catch (e) {
                    console.error("Ошибка парсинга SSE-события:", e);
                }
            };

            // Обработчик успешного подключения
            this._eventSource.onopen = function () {
                self._connected = true;
                self._reconnectAttempts = 0;
            };

            // Обработчик ошибки подключения
            this._eventSource.onerror = function () {
                self._connected = false;
                EventDispatcher.dispatch("error", {
                    message: "Ошибка SSE-подключения",
                });
                self.reconnect();
            };
        },

        /**
         * Отключается от эндпоинта SSE.
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Отмена таймера переподключения (если есть).         |
         * +---+-----------------------------------------------------+
         * | 2 | Закрытие ``EventSource`` и сброс ссылки.            |
         * +---+-----------------------------------------------------+
         * | 3 | Сброс ``_connected`` и ``_reconnectAttempts``.      |
         * +---+-----------------------------------------------------+
         */
        disconnect: function () {
            if (this._reconnectTimer !== null) {
                clearTimeout(this._reconnectTimer);
                this._reconnectTimer = null;
            }
            if (this._eventSource) {
                this._eventSource.close();
                this._eventSource = null;
            }
            this._connected = false;
            this._reconnectAttempts = 0;
        },

        /**
         * Выполняет переподключение при разрыве соединения.
         *
         * Перед установкой нового таймера отменяет предыдущий,
         * чтобы избежать накопления отложенных задач.
         *
         * Операции:
         * +----+-----------------------------------------------------+
         * | №  | Описание                                            |
         * +====+=====================================================+
         * | 1  | Если количество попыток достигло максимума — вызов |
         * |    | обработчиков ошибок и выход.                        |
         * +----+-----------------------------------------------------+
         * | 2  | Отмена предыдущего таймера (если есть).             |
         * +----+-----------------------------------------------------+
         * | 3  | Инкремент ``_reconnectAttempts``.                   |
         * +----+-----------------------------------------------------+
         * | 4  | Вычисление задержки с экспоненциальным ростом.      |
         * +----+-----------------------------------------------------+
         * | 5  | Закрытие текущего ``EventSource`` (если есть).      |
         * +----+-----------------------------------------------------+
         * | 6  | Установка таймера для отложенного переподключения.  |
         * +----+-----------------------------------------------------+
         */
        reconnect: function () {
            var self = this;

            if (this._reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
                EventDispatcher.dispatch("error", {
                    message:
                        "Не удалось переподключиться после " +
                        MAX_RECONNECT_ATTEMPTS +
                        " попыток.",
                });
                return;
            }

            // Отменяем предыдущий таймер, если он ещё не сработал.
            if (this._reconnectTimer !== null) {
                clearTimeout(this._reconnectTimer);
                this._reconnectTimer = null;
            }

            this._reconnectAttempts++;

            var delay = INITIAL_RECONNECT_DELAY_MS * Math.pow(
                2,
                this._reconnectAttempts - 1
            );
            if (delay > MAX_RECONNECT_DELAY_MS) {
                delay = MAX_RECONNECT_DELAY_MS;
            }

            if (this._eventSource) {
                this._eventSource.close();
                this._eventSource = null;
            }
            this._connected = false;

            this._reconnectTimer = setTimeout(function () {
                self._reconnectTimer = null;
                self.connect();
            }, delay);
        },

        /**
         * Проверяет, установлено ли активное соединение.
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Возврат значения флага ``_connected``.              |
         * +---+-----------------------------------------------------+
         *
         * @returns {boolean} ``true``, если соединение активно.
         */
        isConnected: function () {
            return this._connected;
        },

        /**
         * Регистрирует обработчик событий прогресса первичного сканирования.
         */
        onProgress: function (callback) {
            EventDispatcher.register("progress", callback);
        },

        /**
         * Регистрирует обработчик событий завершения первичного сканирования.
         */
        onComplete: function (callback) {
            EventDispatcher.register("complete", callback);
        },

        /**
         * Регистрирует обработчик ошибок.
         */
        onError: function (callback) {
            EventDispatcher.register("error", callback);
        },

        /**
         * Регистрирует обработчик запроса отмены сканирования.
         */
        onCancelRequested: function (callback) {
            EventDispatcher.register("cancel_requested", callback);
        },

        /**
         * Регистрирует обработчик подтверждённой отмены сканирования.
         */
        onCancelled: function (callback) {
            EventDispatcher.register("cancelled", callback);
        },

        /**
         * Регистрирует обработчик операционных предупреждений.
         */
        onWarning: function (callback) {
            EventDispatcher.register("warning", callback);
        },

        /**
         * Регистрирует обработчик начала вторичного сканирования.
         */
        onSecondaryStarted: function (callback) {
            EventDispatcher.register("secondary_started", callback);
        },

        /**
         * Регистрирует обработчик прогресса вторичного сканирования.
         */
        onSecondaryProgress: function (callback) {
            EventDispatcher.register("secondary_progress", callback);
        },

        /**
         * Регистрирует обработчик завершения вторичного сканирования.
         */
        onSecondaryCompleted: function (callback) {
            EventDispatcher.register("secondary_completed", callback);
        }
    };

    /* ==============================================================
       4. Экспорт для внешних модулей
       ============================================================== */

    if (typeof window !== "undefined") {
        window.SSEModule = {
            connect: function () {
                SSEManager.connect();
            },
            disconnect: function () {
                SSEManager.disconnect();
            },
            reconnect: function () {
                SSEManager.reconnect();
            },
            isConnected: function () {
                return SSEManager.isConnected();
            },
            onProgress: function (callback) {
                SSEManager.onProgress(callback);
            },
            onComplete: function (callback) {
                SSEManager.onComplete(callback);
            },
            onError: function (callback) {
                SSEManager.onError(callback);
            },
            onCancelRequested: function (callback) {
                SSEManager.onCancelRequested(callback);
            },
            onCancelled: function (callback) {
                SSEManager.onCancelled(callback);
            },
            onWarning: function (callback) {
                SSEManager.onWarning(callback);
            },
            onSecondaryStarted: function (callback) {
                SSEManager.onSecondaryStarted(callback);
            },
            onSecondaryProgress: function (callback) {
                SSEManager.onSecondaryProgress(callback);
            },
            onSecondaryCompleted: function (callback) {
                SSEManager.onSecondaryCompleted(callback);
            }
        };
    }
})();
