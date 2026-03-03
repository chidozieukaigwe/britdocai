import asyncio
import pandas as pd
import json

from uk_invoice_processing.services.uk_invoice_processing_service import UKInvoiceProcessingService


async def run():
    service = UKInvoiceProcessingService()
    page1_data = [
        {'text': 'Page 1 - Invoice Header', 'conf': 95.0},
        {'text': 'INV-MULTI-001', 'conf': 96.0},
        {'text': 'Supplier Details', 'conf': 94.0}
    ]

    page2_data = [
        {'text': 'Page 2 - Line Items', 'conf': 93.0},
        {'text': 'Item 1: £100.00', 'conf': 92.0},
        {'text': 'Item 2: £200.00', 'conf': 91.0}
    ]

    page3_data = [
        {'text': 'Page 3 - Totals', 'conf': 97.0},
        {'text': 'Total: £300.00', 'conf': 98.0},
        {'text': 'VAT: £60.00', 'conf': 96.0}
    ]

    ocr_dataframes = [
        pd.DataFrame(page1_data),
        pd.DataFrame(page2_data),
        pd.DataFrame(page3_data)
    ]

    result = await service.process_uk_invoice(
        ocr_dataframes=ocr_dataframes,
        zone_results=[],
        bio_results=[],
        job_context={'job_id': 'multipage-test'}
    )

    print(json.dumps(result, default=str, indent=2))

if __name__ == '__main__':
    asyncio.run(run())
