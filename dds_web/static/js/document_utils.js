/**
 * Общие утилиты документов DDS.
 *
 * Выделены из document.js: форматирование размера/даты,
 * экранирование HTML и извлечение basename.
 */
(function () {
    "use strict";

    var DocumentUtils = {

        /**
         * Copies the input title to its wrapping checkbox label.
         * A stateful checkbox owns `checked`; the label needs the same
         * accessible/tooltip state and must not be updated ad hoc.
         */
        syncToggleTitle: function (input) {
            var label = input && input.closest
                ? input.closest(".doc-checkbox-label") : null;
            if (label && input.title) label.title = input.title;
        },

        /**
         * Форматирует размер файла в человекочитаемый вид.
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Если ``bytes > 1048576`` → форматирование в МБ      |
         * |   | с одним знаком после запятой.                       |
         * +---+-----------------------------------------------------+
         * | 2 | Если ``bytes > 1024`` → форматирование в КБ         |
         * |   | с одним знаком после запятой.                       |
         * +---+-----------------------------------------------------+
         * | 3 | Иначе → форматирование в байтах.                    |
         * +---+-----------------------------------------------------+
         *
         * @param {number} bytes — Размер файла в байтах.
         * @returns {string} Форматированная строка.
         */
        formatFileSize: function (bytes) {
            if (bytes > 1048576) {
                return (bytes / 1048576).toFixed(1) + " МБ";
            }
            if (bytes > 1024) {
                return (bytes / 1024).toFixed(1) + " КБ";
            }
            return bytes + " Б";
        },

        /**
         * Форматирует дату файла как ``ДД.ММ.ГГГГ`` без времени.
         *
         * ISO-строка вида ``2025-07-15T15:53:10+00:00`` превращается
         * в ``15.07.2025``. Пустое/невалидное значение — ``—``.
         */
        formatDateOnly: function (value) {
            if (!value) return "—";
            var text = String(value).trim();
            var iso = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
            if (iso) {
                return iso[3] + "." + iso[2] + "." + iso[1];
            }
            var parsed = new Date(text);
            if (!isNaN(parsed.getTime())) {
                var day = String(parsed.getDate()).padStart(2, "0");
                var month = String(parsed.getMonth() + 1).padStart(2, "0");
                return day + "." + month + "." + parsed.getFullYear();
            }
            return text;
        },

        /**
         * Экранирует HTML-специальные символы.
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Создание временного ``div``-элемента.               |
         * +---+-----------------------------------------------------+
         * | 2 | Установка ``textContent`` — браузер автоматически   |
         * |   | экранирует специальные символы.                     |
         * +---+-----------------------------------------------------+
         * | 3 | Возврат ``innerHTML`` — экранированная строка.      |
         * +---+-----------------------------------------------------+
         *
         * @param {string} text — Текст для экранирования.
         * @returns {string} Экранированный текст.
         */
        escapeHtml: function (text) {
            return String(text)
                .replace(/&/g, "&amp;")
                .replace(/</g, "&lt;")
                .replace(/>/g, "&gt;")
                .replace(/"/g, "&quot;")
                .replace(/'/g, "&#39;");
        },

        /**
         * Возвращает имя файла из полного пути.
         *
         * Универсальная функция для извлечения basename.
         * Поддерживает разделители ``/`` и ``\``.
         * При ``withExtension = false`` удаляет последнее расширение
         * (текст после последней точки, если точка не является первым
         * символом имени файла).
         *
         * Операции:
         * +---+-----------------------------------------------------+
         * | № | Описание                                            |
         * +===+=====================================================+
         * | 1 | Если ``filePath`` не строка или пустая — возврат    |
         * |   | пустой строки.                                      |
         * +---+-----------------------------------------------------+
         * | 2 | Поиск последнего разделителя (``/`` или ``\``).     |
         * |   | Если найден, обрезать путь до имени файла.          |
         * +---+-----------------------------------------------------+
         * | 3 | Если ``withExtension`` истинно — возврат имени      |
         * |   | файла с расширением.                                |
         * +---+-----------------------------------------------------+
         * | 4 | Если ``withExtension`` ложно:                       |
         * |   | a. Найти последнюю точку в имени файла.            |
         * |   | b. Если точка есть и она не первая в имени —       |
         * |   |    вернуть подстроку до точки.                     |
         * |   | c. Иначе вернуть имя файла без изменений.           |
         * +---+-----------------------------------------------------+
         *
         * @param {string} filePath — Полный путь к файлу.
         * @param {boolean} [withExtension=true] — Флаг, указывающий,
         *     нужно ли включать расширение в результат.
         * @returns {string} Имя файла (с расширением или без).
         */
        getBaseName: function (filePath, withExtension) {
            if (typeof filePath !== "string" || filePath.length === 0) {
                return "";
            }

            // Определяем разделитель: поддерживаем "/" и "\".
            var lastSlash = filePath.lastIndexOf("/");
            var lastBackslash = filePath.lastIndexOf("\\");
            var lastSep = Math.max(lastSlash, lastBackslash);

            var fileName = lastSep === -1
                ? filePath
                : filePath.substring(lastSep + 1);

            if (withExtension === undefined || withExtension === true) {
                return fileName;
            }

            // Удаляем расширение (текст после последней точки).
            var lastDot = fileName.lastIndexOf(".");
            if (lastDot > 0) { // точка не первая и не отсутствует
                return fileName.substring(0, lastDot);
            }
            return fileName;
        }
    };

    window.DocumentUtils = DocumentUtils;
})();
