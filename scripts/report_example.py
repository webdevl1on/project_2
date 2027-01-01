"""Create a synthetic two-report DOCX for inspection in Word."""

import argparse
from pathlib import Path

from app.services.document_generator.blocks import default_fields
from app.services.document_generator.report_docx import export_report


def example():
    def report(number, author, recipient, source, text):
        return {
            "id": f"report-{number}",
            "author": author,
            "blocks": [
                {
                    "id": f"address-{number}",
                    "type": "address",
                    "role": recipient,
                    "office": {
                        "source": "staff" if number == 1 else "directory",
                        "id": number,
                    },
                    "fields": default_fields("address"),
                },
                {
                    "id": f"body-{number}",
                    "type": "body",
                    "single_person": True,
                    "role": "Автор",
                    "paragraphs": [
                        [
                            {"type": "text", "text": text},
                            {
                                "type": "field",
                                "field": "full_name",
                                "format": "sign",
                                "case": "genitive",
                                "register": "keep",
                            },
                            {"type": "text", "text": "."},
                        ]
                    ],
                },
                {"id": f"approval-{number}", "type": "approval"},
                {
                    "id": f"signature-{number}",
                    "type": "signature",
                    "source": source,
                    "fields": default_fields("signature"),
                },
            ],
        }

    layout = {
        "version": 1,
        "reports": [
            report(
                1,
                "Автор",
                "Адресат",
                {"kind": "author"},
                "Прошу видати довідку на ім’я військовослужбовця ",
            ),
            report(
                2,
                "Адресат",
                "Командир",
                {"kind": "address", "report_id": "report-1", "block_id": "address-1"},
                "Клопочу по суті рапорту військовослужбовця ",
            ),
        ],
    }
    values = {
        "Автор:position:nominative": "старший фахівець навчального відділення першого взводу навчальної роти",
        "Автор:rank:nominative": "сержант",
        "Автор:name:nominative": "Іван",
        "Автор:surname:nominative": "Зразковий",
        "Автор:name:genitive": "Івана",
        "Автор:surname:genitive": "Зразкового",
        "Автор:date": "2026-12-01",
        "Адресат:position:dative": "командиру першого взводу",
        "Адресат:rank:dative": "лейтенанту",
        "Адресат:name:dative": "Олегу",
        "Адресат:surname:dative": "Прикладовому",
        "Адресат:position:nominative": "командир першого взводу",
        "Адресат:rank:nominative": "лейтенант",
        "Адресат:name:nominative": "Олег",
        "Адресат:surname:nominative": "Прикладовий",
        "Адресат:date": "2026-12-01",
        "Командир:position:dative": "командиру навчальної роти",
        "Командир:rank:dative": "капітану",
        "Командир:name:dative": "Петру",
        "Командир:surname:dative": "Тестовому",
    }
    return layout, values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = export_report(*example())
    if result.errors:
        parser.error("\n".join(error["message"] for error in result.errors))
    with args.output.open("xb") as stream:
        stream.write(result.docx)


if __name__ == "__main__":
    main()
