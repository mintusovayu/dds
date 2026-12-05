/**
 * Human-readable DDS tag type labels.
 *
 * Source audit: docs/ + reports/tag_research/tag_types.json + live
 * tag_entity data.  The repository has no complete per-code dictionary
 * for all 1707 equipment codes, so this module uses:
 *   1. curated labels for common ISA-style instrument/equipment codes;
 *   2. keyword translation of the canonical instrument description;
 *   3. an honest fallback ("Прибор"/"Оборудование").
 *
 * The code is imported into dds-core.bundle.js before tag_card.js and
 * tag_results.js.
 */
(function () {
    "use strict";

    var CODE_LABELS = {
        FIT: "Расходомер",
        FE: "Первичный преобразователь расхода",
        FI: "Индикатор расхода",
        FQI: "Счётчик расхода",
        FIC: "Регулятор расхода",
        FV: "Регулирующий клапан расхода",
        FCV: "Регулятор расхода",
        FFC: "Регулятор соотношения расходов",
        FY: "Позиционер клапана",
        RO: "Диафрагма",
        PIT: "Датчик давления",
        PT: "Датчик давления",
        PG: "Манометр",
        PI: "Индикатор давления",
        PDIT: "Датчик перепада давления",
        PDG: "Манометр перепада давления",
        PSV: "Предохранительный клапан",
        PCV: "Регулятор давления",
        PIC: "Регулятор давления",
        TE: "Датчик температуры",
        TT: "Датчик температуры",
        TI: "Индикатор температуры",
        TC: "Термопара",
        TG: "Термометр",
        TW: "Гильза термометра",
        TCV: "Регулятор температуры",
        LT: "Уровнемер",
        LIT: "Уровнемер",
        LG: "Уровнемер",
        LI: "Индикатор уровня",
        LIC: "Регулятор уровня",
        LCV: "Регулирующий клапан уровня",
        LV: "Регулирующий клапан уровня",
        ZS: "Концевой выключатель",
        ZSO: "Концевой выключатель открытия",
        ZSC: "Концевой выключатель закрытия",
        ZI: "Указатель положения",
        ZIO: "Указатель открытия",
        ZIC: "Указатель закрытия",
        ZSH: "Концевой выключатель",
        ZSL: "Концевой выключатель",
        ZSHH: "Концевой выключатель",
        XY: "Соленоидный клапан",
        XYO: "Соленоидный клапан открытия",
        XYC: "Соленоидный клапан закрытия",
        XV: "Запорный клапан",
        HV: "Запорный клапан",
        XS: "Сигнализатор неисправности",
        XA: "Сигнализатор неисправности",
        HS: "Кнопочный переключатель",
        YA: "Маяк",
        XL: "Лампа состояния",
        YL: "Лампа индикации",
        XSG: "Сигнализатор замыкания на землю",
        AE: "Кондуктометр",
        AIT: "Кондуктометр",
        AI: "Анализатор",
        AIC: "Регулятор анализатора",
        VT: "Датчик вибрации",
        VI: "Индикатор вибрации",
        VE: "Датчик вибрации",
        VAH: "Сигнализатор вибрации",
        SE: "Датчик скорости",
        ST: "Датчик скорости",
        SI: "Индикатор скорости",
        SAL: "Сигнализатор скорости",
        WE: "Датчик веса",
        WT: "Датчик веса",
        WI: "Индикатор веса",
        WIT: "Датчик веса",
        WQ: "Счётчик массы",
        WY: "Расчётный блок массового расхода",
        DI: "Индикатор плотности",
        DIC: "Регулятор плотности",
        DAH: "Сигнализатор плотности",
        DAL: "Сигнализатор плотности",
        DX: "Источник излучения плотномера",
        DY: "Расчётный блок плотности",
        KC: "Таймер",
        KAH: "Таймер",
        KAHH: "Таймер",
        KIC: "Таймер",
        YT: "Видеокамера",
        YS: "Команда пуска",
        ZE: "Датчик положения",
        ZT: "Лазерный датчик положения",
        HA: "Аварийная остановка",
        EE: "Ёмкостный датчик",
        XC: "Статус устройства",
        UA: "Статус по месту",
        RIO: "Модуль ввода-вывода",
        FF: "Регулятор соотношения расходов",
        FDAH: "Сигнализатор перепада расхода",
        PDAH: "Сигнализатор перепада давления",
        PDAL: "Сигнализатор перепада давления",
        PDSH: "Сигнализатор перепада давления",
        PSL: "Сигнализатор низкого давления",
        PSH: "Сигнализатор высокого давления",
        PSHH: "Сигнализатор высокого давления",
        PAH: "Сигнализатор высокого давления",
        PAL: "Сигнализатор низкого давления",
        PAHH: "Сигнализатор высокого давления",
        PALL: "Сигнализатор низкого давления",
        TAH: "Сигнализатор высокой температуры",
        TAL: "Сигнализатор низкой температуры",
        TAHH: "Сигнализатор высокой температуры",
        TSH: "Сигнализатор высокой температуры",
        TSL: "Сигнализатор низкой температуры",
        TSHH: "Сигнализатор высокой температуры",
        LAH: "Сигнализатор высокого уровня",
        LAL: "Сигнализатор низкого уровня",
        LAHH: "Сигнализатор высокого уровня",
        LALL: "Сигнализатор низкого уровня",
        LSH: "Сигнализатор высокого уровня",
        LSL: "Сигнализатор низкого уровня",
        LSHH: "Сигнализатор высокого уровня",
        LSLL: "Сигнализатор низкого уровня",
        FAL: "Сигнализатор низкого расхода",
        FAH: "Сигнализатор высокого расхода",
        FALL: "Сигнализатор низкого расхода",
        FSH: "Сигнализатор высокого расхода",
        FSL: "Сигнализатор низкого расхода",
        FS: "Сигнализатор расхода",
        ZAH: "Сигнализатор положения",
        ZAL: "Сигнализатор положения",
        ZALL: "Сигнализатор положения",
        ZAHH: "Сигнализатор положения",
        ZA: "Сигнализатор положения",
        ZL: "Сигнализатор неисправности",
        // Common equipment codes; keep the map separate from instrument
        // ISA labels because codes such as HTR exist in both kinds.
        PUM: "Насос",
        FAN: "Вентилятор",
        HTR: "Нагреватель",
        AHU: "Вентиляционная установка",
        CON: "Контейнер / ящик",
        MCC: "Центр управления двигателями",
        PDP: "Щит распределительный",
        UPS: "ИБП",
        TNK: "Резервуар",
        CVB: "Конвейер",
        PKG: "Упаковочная машина",
        BLD: "Здание",
        EQP: "Оборудование",
        SWG: "Распределительное устройство",
        XFP: "Пожарный шкаф",
        FCP: "Пожарный контрольный щит"
    };

    // Equipment labels verified against source descriptions/evidence in
    // dds_database.db. This map takes precedence for kind === "equipment".
    var EQUIPMENT_LABELS = {
        DRI: "Горный электробур",
        PUM: "Насос",
        FAN: "Вентилятор",
        CON: "Контейнер / ящик",
        MCC: "Центр управления двигателями",
        AIH: "Воздушная завеса",
        PDP: "Щит распределительный",
        SWG: "Распределительное устройство",
        XFP: "Пожарный шкаф",
        AHU: "Приточно-вытяжная установка",
        EJB: "Электрическая клеммная коробка",
        EQP: "Оборудование",
        PRC: "Распределительная коробка",
        DPR: "Распределительный щит",
        UPS: "Источник бесперебойного питания",
        IJB: "Приборная клеммная коробка",
        ERM: "Кабельный лоток / маршрут",
        CJB: "Кабельная клеммная коробка",
        HFL: "Панель фильтра гармоник",
        FCP: "Пожарный контрольный щит",
        TNK: "Резервуар",
        HTR: "Тепловентилятор",
        PAC: "Шкаф автоматики",
        PP: "Патч-панель",
        PCC: "Шкаф АСУ ТП",
        FSC: "Волоконно-оптический кабель",
        CVR: "Преобразователь",
        PKG: "Упаковочная машина",
        FPP: "Пожарная панель",
        PUP: "Щит ИБП",
        CAM: "Видеокамера",
        HYD: "Гидравлический блок",
        PLC: "ПЛК",
        BIAL: "Блок индикации и управления",
        PRN: "Панель распределения питания",
        PFS: "Панель пожарной сигнализации",
        HRN: "Сирена",
        GEN: "Генератор",
        FUS: "Предохранитель",
        BCH: "Зарядное устройство АБ",
        OHL: "Воздушная линия электропередачи",
        MLB: "Шаровая мельница",
        FLO: "Флотационная камера",
        PLD: "Щит освещения",
        VAL: "Клапан",
        CNO: "Мостовой кран",
        CAB: "Кабель",
        LUS: "Система смазки",
        FVS: "Система пожарной сигнализации",
        PHT: "Шкаф управления",
        SWD: "Распределительный щит",
        EDP: "Электрораспределительный щит",
        ARK: "Шкаф",
        REL: "Реле",
        JB: "Клеммная коробка",
        HML: "Устройство перемещения футеровки мельницы",
        PUC: "Дренажный насос",
        PUB: "Насос",
        FOC: "Волоконно-оптический кабель"
    };

    function byDescription(description) {
        var d = String(description || "").toLowerCase();
        if (!d) return "";
        if (d.indexOf("flow") >= 0) {
            if (d.indexOf("positioner") >= 0) return "Позиционер клапана";
            if (d.indexOf("ratio") >= 0) return "Регулятор соотношения расходов";
            if (d.indexOf("orifice") >= 0) return "Диафрагма";
            if (d.indexOf("element") >= 0) return "Первичный преобразователь расхода";
            if (d.indexOf("totaliz") >= 0) return "Счётчик расхода";
            if (d.indexOf("controller") >= 0) return "Регулятор расхода";
            if (d.indexOf("valve") >= 0) return "Регулирующий клапан расхода";
            if (d.indexOf("switch") >= 0 || d.indexOf("alarm") >= 0) {
                return "Сигнализатор расхода";
            }
            if (d.indexOf("indication") >= 0) return "Индикатор расхода";
            return "Расходомер";
        }
        if (d.indexOf("pressure") >= 0) {
            if (d.indexOf("safety valve") >= 0) return "Предохранительный клапан";
            if (d.indexOf("regulator") >= 0) return "Регулятор давления";
            if (d.indexOf("gauge") >= 0) return "Манометр";
            if (d.indexOf("valve") >= 0) return "Регулирующий клапан давления";
            if (d.indexOf("switch") >= 0 || d.indexOf("alarm") >= 0) {
                return "Сигнализатор давления";
            }
            if (d.indexOf("indication") >= 0) return "Индикатор давления";
            return "Датчик давления";
        }
        if (d.indexOf("temperature") >= 0) {
            if (d.indexOf("thermowell") >= 0) return "Гильза термометра";
            if (d.indexOf("gauge") >= 0) return "Термометр";
            if (d.indexOf("controller") >= 0 || d.indexOf("regulator") >= 0) {
                return "Регулятор температуры";
            }
            if (d.indexOf("switch") >= 0 || d.indexOf("alarm") >= 0) {
                return "Сигнализатор температуры";
            }
            if (d.indexOf("indication") >= 0) return "Индикатор температуры";
            return "Датчик температуры";
        }
        if (d.indexOf("level") >= 0) {
            if (d.indexOf("switch") >= 0 || d.indexOf("alarm") >= 0) {
                return "Сигнализатор уровня";
            }
            if (d.indexOf("valve") >= 0) return "Регулирующий клапан уровня";
            if (d.indexOf("indication") >= 0) return "Индикатор уровня";
            return "Уровнемер";
        }
        if (d.indexOf("position") >= 0) {
            if (d.indexOf("switch") >= 0 || d.indexOf("alarm") >= 0) {
                return "Концевой выключатель";
            }
            if (d.indexOf("indication") >= 0) return "Указатель положения";
            return "Датчик положения";
        }
        if (d.indexOf("knife gate") >= 0) return "Ножевой затвор";
        if (d.indexOf("butterfly") >= 0) return "Дисковый затвор";
        if (d.indexOf("ball") >= 0 && d.indexOf("valve") >= 0) return "Шаровой кран";
        if (d.indexOf("solenoid valve") >= 0) return "Соленоидный клапан";
        if (d.indexOf("valve") >= 0) return "Клапан";
        if (d.indexOf("hand switch") >= 0) return "Кнопочный переключатель";
        if (d.indexOf("analyzer") >= 0) {
            if (d.indexOf("ph") >= 0) return "pH-метр";
            if (d.indexOf("conductivity") >= 0) return "Кондуктометр";
            return "Анализатор";
        }
        if (d.indexOf("vibration") >= 0) {
            return d.indexOf("alarm") >= 0 ? "Сигнализатор вибрации" : "Датчик вибрации";
        }
        if (d.indexOf("speed") >= 0) {
            return d.indexOf("alarm") >= 0 ? "Сигнализатор скорости" : "Датчик скорости";
        }
        if (d.indexOf("density") >= 0) return "Плотномер";
        if (d.indexOf("weight") >= 0 || d.indexOf("weigh") >= 0) return "Датчик веса";
        if (d.indexOf("ground fault") >= 0) return "Сигнализатор замыкания на землю";
        if (d.indexOf("belt rip") >= 0) return "Датчик обрыва ленты";
        if (d.indexOf("pull cord") >= 0) return "Датчик обрыва троса";
        if (d.indexOf("misalignment") >= 0) return "Сигнализатор смещения";
        if (d.indexOf("emergency stop") >= 0) return "Аварийная остановка";
        if (d.indexOf("beacon") >= 0) return "Маяк";
        if (d.indexOf("status light") >= 0) return "Лампа состояния";
        if (d.indexOf("cctv") >= 0) return "Видеокамера";
        if (d.indexOf("timer") >= 0) return "Таймер";
        if (d.indexOf("calculation block") >= 0) return "Расчётный блок";
        if (d.indexOf("start command") >= 0) return "Команда пуска";
        if (d.indexOf("device") >= 0 && d.indexOf("status") >= 0) return "Статус устройства";
        return "";
    }

    function label(code, kind, description) {
        var normalized = String(code || "").toUpperCase();
        // The source description is more specific than a code family
        // (XV can be a knife gate, ball valve, etc.).
        var byDesc = byDescription(description);
        if (byDesc) return byDesc;
        if (kind === "equipment" && EQUIPMENT_LABELS[normalized]) {
            return EQUIPMENT_LABELS[normalized];
        }
        if (CODE_LABELS[normalized]) return CODE_LABELS[normalized];
        if (kind === "equipment") return "Оборудование";
        if (kind === "building") return "Здание / сооружение";
        if (kind === "cable") return "Кабель";
        return "Прибор";
    }

    window.TagTypeLabels = {
        label: label,
        byDescription: byDescription
    };
})();
