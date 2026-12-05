"""Извлечение решений Заказчика и АН из TQR."""

from dds_core.application.tqr_resolution_extractor import TqrResolutionExtractor


def test_both_resolutions_are_extracted() -> None:
    text = """
Customer Resolution/ Решение Заказчика
Accepted/ Принято
Name
ФИО
AS Resolution/ Решение АН
1. Предоставить расчёт сварных швов.
2. Согласовано.
Query Classification / Классификация запроса
"""
    result = TqrResolutionExtractor().extract([text])
    assert result["customer_resolution"] == ""
    assert "Предоставить расчёт" in result["as_resolution"]
    assert "Query Classification" not in result["as_resolution"]


def test_customer_resolution_with_text() -> None:
    text = """
Customer Resolution/ Решение Заказчика
Согласовано с комментариями.
Принято с комментариями
AS Resolution/ Решение АН
Согласовано.
"""
    result = TqrResolutionExtractor().extract([text])
    assert result["customer_resolution"] == "Согласовано с комментариями."
    assert result["as_resolution"] == "Согласовано."


def test_missing_as_label_does_not_crash() -> None:
    result = TqrResolutionExtractor().extract(["Customer Resolution\nApproved"])
    assert result["customer_resolution"] == "Approved"
    assert result["as_resolution"] == ""


def test_registry_labels_russian_only() -> None:
    text = "Решение Заказчика\nСогласовано\nРешение АН\n1. Согласовано"
    result = TqrResolutionExtractor().extract([text])
    assert result["customer_resolution"] == "Согласовано"
    assert "Согласовано" in result["as_resolution"]


def test_page_boundary_is_supported() -> None:
    result = TqrResolutionExtractor().extract(
        [
            "Customer Resolution\nСогласовано\nAS Resolution",
            "1. Выполнить проверку\n2. Согласовано",
        ]
    )
    assert result["customer_resolution"] == "Согласовано"
    assert "Выполнить проверку" in result["as_resolution"]


def test_as_signature_is_lower_boundary_for_active_tqr() -> None:
    customer = """
Customer Resolution/ Решение Заказчика
N
Предложение согласовано.
The solution is approved.
V
Oleg.Islamov
22 Март 2026 г. 22:20:53
"""
    as_block = """
AS Resolution/ Решение АН
Для Объекта 4а допускается исключение укрепления канав.
For Object 4a excluding reinforcement is permitted.
Верхотуров Д.О.
Verkhoturov Dmitry
Специалист АН
Author's Supervision
20.03.2026
123112, г. Москва, наб. Пресненская, д. 12
Протокол совещания от 16/03/2026
"""
    result = TqrResolutionExtractor().extract([customer, as_block])
    assert "Предложение согласовано" in result["customer_resolution"]
    assert "Oleg.Islamov" in result["customer_resolution"]
    assert "Для Объекта 4а" in result["as_resolution"]
    assert "20.03.2026" in result["as_resolution"]
    assert "Пресненская" not in result["as_resolution"]
    assert "Протокол совещания" not in result["as_resolution"]


def test_meeting_date_after_signature_does_not_extend_block() -> None:
    text = """
AS Resolution/ Решение АН
Ответ АН.
Ответ АН EN.
Верхотуров Д.О.
Verkhoturov Dmitry
Специалист АН
Author's Supervision
20.03.2026
Meeting date 21.03.2026
"""
    result = TqrResolutionExtractor().extract([text])
    assert "Ответ АН" in result["as_resolution"]
    assert "Meeting date" not in result["as_resolution"]


def test_signature_date_with_prefix_and_time() -> None:
    text = """
AS Resolution/ Решение АН
Ответ АН.
Ответ АН EN.
Oleg Islamov
Date: 2025.07.22 19:27:53 +12'00'
X
X
Drawing title after signature
"""
    result = TqrResolutionExtractor().extract([text])
    assert "Ответ АН" in result["as_resolution"]
    assert "2025.07.22" in result["as_resolution"]
    assert "Drawing title" not in result["as_resolution"]


def test_signature_date_with_spaces() -> None:
    text = """
AS Resolution/ Решение АН
Ответ.
Chuprin M.S.
Author's Supervision
19. 12. 2025
See corrected drawing
"""
    result = TqrResolutionExtractor().extract([text])
    assert "Ответ" in result["as_resolution"]
    assert "19. 12. 2025" in result["as_resolution"]
    assert "See corrected" not in result["as_resolution"]


def test_signature_position_handles_damaged_date_encoding() -> None:
    text = """
AS Resolution/ Решение АН
Ответ АН.
Chuprin M.S.
Author's Supervision
19͘ 12͘ ϮϬϮϱ
Meeting minutes
"""
    result = TqrResolutionExtractor().extract([text])
    assert "Ответ АН" in result["as_resolution"]
    assert "19͘ 12͘ ϮϬϮϱ" in result["as_resolution"]
    assert "Meeting minutes" not in result["as_resolution"]


def test_control_and_service_artifacts_are_removed() -> None:
    text = """
Customer Resolution/ Решение Заказчика
Полезный ответ.\u200b\x03
X
X
□□□□
AS Resolution/ Решение АН
Ответ АН.
"""
    result = TqrResolutionExtractor().extract([text])
    assert "Полезный ответ." in result["customer_resolution"]
    assert "X" not in result["customer_resolution"]
    assert "\x03" not in result["customer_resolution"]
    assert "\u200b" not in result["customer_resolution"]
    assert "□□□□" not in result["customer_resolution"]


def test_layout_assigns_text_to_customer_box() -> None:
    words = [
        (10.0, 100.0, 200.0, 110.0, "Customer Resolution/ Решение Заказчика"),
        (210.0, 200.0, 500.0, 210.0, "Rejected. The design documentation"),
        (210.0, 215.0, 500.0, 225.0, "has a deviation."),
        (10.0, 300.0, 200.0, 310.0, "AS Resolution/ Решение АН"),
        (210.0, 320.0, 500.0, 330.0, "Name"),
        (210.0, 340.0, 500.0, 350.0, "Signature"),
    ]
    result = TqrResolutionExtractor().extract_layout([words])
    assert "Rejected" in result["customer_resolution"]
    assert result["as_resolution"] == ""


def test_coptic_mojibake_lines_are_removed() -> None:
    text = """
Customer Resolution/ Решение Заказчика
Полезный ответ.
ˇʰʽ ˋ̛̱̪̬̦ ʺ͘ ˁ͘ /
We are sending the adjusted drawings.
AS Resolution/ Решение АН
Ответ.
"""
    result = TqrResolutionExtractor().extract([text])
    assert "Полезный ответ." in result["customer_resolution"]
    assert "We are sending" in result["customer_resolution"]
    assert "ˇʰʽ" not in result["customer_resolution"]


def test_form_glyph_prefix_is_removed() -> None:
    result = TqrResolutionExtractor().extract(
        [
            "Customer Resolution/ Решение Заказчика\nපAccepted with\nAS Resolution/ Решение АН\nОтвет."
        ]
    )
    assert "Accepted" not in result["customer_resolution"]


def test_layout_reads_right_customer_column_and_excludes_checkboxes() -> None:
    words = [
        (40.0, 100.0, 250.0, 110.0, "Customer Resolution/ Решение Заказчика"),
        (52.0, 120.0, 130.0, 130.0, "Accepted/ Принято"),
        (52.0, 140.0, 140.0, 150.0, "Name /"),
        (180.0, 120.0, 500.0, 130.0, "Согласовано без изменений."),
        (40.0, 300.0, 120.0, 310.0, "AS Resolution/ Решение АН"),
        (40.0, 320.0, 500.0, 330.0, "Ответ АН."),
    ]
    result = TqrResolutionExtractor().extract_layout([words])
    assert "Согласовано без изменений" in result["customer_resolution"]
    assert "Accepted" not in result["customer_resolution"]
    assert "Name" not in result["customer_resolution"]
    assert "Ответ АН" in result["as_resolution"]


def test_layout_as_does_not_capture_next_page_appendix() -> None:
    first = [
        (40.0, 100.0, 250.0, 110.0, "AS Resolution/ Решение АН"),
        (40.0, 120.0, 500.0, 130.0, "Name /"),
    ]
    second = [
        (40.0, 50.0, 500.0, 60.0, "Приложение 1 / Appendix 1"),
        (40.0, 70.0, 500.0, 80.0, "H=484,20"),
    ]
    result = TqrResolutionExtractor().extract_layout([first, second])
    assert result["as_resolution"] == ""


def test_form_only_detection() -> None:
    assert TqrResolutionExtractor.looks_like_form_only("Name /\nSignature /\nJob Title /\nDate /")
    assert not TqrResolutionExtractor.looks_like_form_only("Согласовано без изменения стоимости.")
