"""
Transformer for Making Tax Digital (MTD) compatible output.
"""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Any, Optional
import logging

from ocr_engine.uk_invoice_processing.models.models import UKInvoiceData

logger = logging.getLogger(__name__)


class MTDDataTransformer:
    """
    Transforms UK invoice data to MTD-compatible format.
    """

    def transform(self, invoice_data: UKInvoiceData) -> Dict[str, Any]:
        """
        Transform invoice data to MTD VAT return format.

        Reference: HMRC VAT API specification
        """
        # Generate MTD-compatible structure
        mtd_data = {
            "id": str(uuid.uuid4()),
            "periodKey": self._generate_period_key(invoice_data.invoice_date),
            "vatDueSales": self._calculate_box_1(invoice_data),
            "vatDueAcquisitions": self._calculate_box_2(invoice_data),
            "totalVatDue": self._calculate_box_3(invoice_data),
            "vatReclaimedCurrPeriod": self._calculate_box_4(invoice_data),
            "netVatDue": self._calculate_box_5(invoice_data),
            "totalValueSalesExVAT": self._calculate_box_6(invoice_data),
            "totalValuePurchasesExVAT": self._calculate_box_7(invoice_data),
            "totalValueGoodsSuppliedExVAT": self._calculate_box_8(invoice_data),
            "totalAcquisitionsExVAT": self._calculate_box_9(invoice_data),
            "finalised": True,
            "source": "ocr_pipeline",
            "submissionTimestamp": datetime.now().isoformat()
        }

        # Add invoice-level data if available
        if invoice_data.line_items:
            mtd_data["lineItems"] = self._transform_line_items(invoice_data.line_items)

        # Add validation data
        mtd_data["validation"] = {
            "hmrcCompliant": invoice_data.hmrc_compliance.passed if invoice_data.hmrc_compliance else False,
            "vatNumberValid": invoice_data.vat_number_validated,
            "dataCompleteness": invoice_data.data_completeness_score
        }

        return mtd_data

    def _generate_period_key(self, invoice_date: Optional[datetime]) -> str:
        """Generate MTD period key from invoice date."""
        if not invoice_date:
            # Current period if no date
            current = datetime.now()
            return f"{current.year}-{current.month:02d}"

        # Format: YYYY-MM
        return f"{invoice_date.year}-{invoice_date.month:02d}"

    def _calculate_box_1(self, invoice_data: UKInvoiceData) -> float:
        """Box 1: VAT due on sales."""
        # For sales invoices, this is the VAT amount
        if invoice_data.vat_amount:
            return float(invoice_data.vat_amount)
        return 0.0

    def _calculate_box_2(self, invoice_data: UKInvoiceData) -> float:
        """Box 2: VAT due on acquisitions from EU."""
        # Not applicable for most UK invoices
        return 0.0

    def _calculate_box_3(self, invoice_data: UKInvoiceData) -> float:
        """Box 3: Total VAT due."""
        return self._calculate_box_1(invoice_data) + self._calculate_box_2(invoice_data)

    def _calculate_box_4(self, invoice_data: UKInvoiceData) -> float:
        """Box 4: VAT reclaimed on purchases."""
        # For purchase invoices, this would be the VAT amount
        # For sales invoices (default), this is 0
        return 0.0

    def _calculate_box_5(self, invoice_data: UKInvoiceData) -> float:
        """Box 5: Net VAT to pay to HMRC."""
        return self._calculate_box_3(invoice_data) - self._calculate_box_4(invoice_data)

    def _calculate_box_6(self, invoice_data: UKInvoiceData) -> float:
        """Box 6: Total value of sales excluding VAT."""
        if invoice_data.net_amount:
            return float(invoice_data.net_amount)
        return 0.0

    def _calculate_box_7(self, invoice_data: UKInvoiceData) -> float:
        """Box 7: Total value of purchases excluding VAT."""
        # For sales invoices, this is 0
        return 0.0

    def _calculate_box_8(self, invoice_data: UKInvoiceData) -> float:
        """Box 8: Total value of goods supplied to EU."""
        # Not applicable for most UK invoices
        return 0.0

    def _calculate_box_9(self, invoice_data: UKInvoiceData) -> float:
        """Box 9: Total value of acquisitions from EU."""
        # Not applicable for most UK invoices
        return 0.0

    def _transform_line_items(self, line_items: List[Any]) -> List[Dict[str, Any]]:
        """Transform line items to MTD format."""
        mtd_items = []

        for item in line_items:
            mtd_item = {
                "itemNumber": getattr(item, 'line_number', 0),
                "description": getattr(item, 'description', ''),
                "quantity": float(getattr(item, 'quantity', Decimal('0'))),
                "unitPrice": float(getattr(item, 'unit_price', Decimal('0'))),
                "netAmount": float(getattr(item, 'net_amount', Decimal('0'))),
                "vatAmount": float(getattr(item, 'vat_amount', Decimal('0'))),
                "lineTotal": float(getattr(item, 'line_total', Decimal('0')))
            }

            # Add VAT rate if available
            if hasattr(item, 'vat_rate') and item.vat_rate:
                vat_rate = item.vat_rate
                mtd_item["vatRate"] = {
                    "rateType": getattr(vat_rate, 'rate_type', '').value if hasattr(getattr(vat_rate, 'rate_type', ''),
                                                                                    'value') else str(
                        getattr(vat_rate, 'rate_type', '')),
                    "percentage": float(getattr(vat_rate, 'percentage', Decimal('0')))
                }

            mtd_items.append(mtd_item)

        return mtd_items

    def create_submission(self, invoices: List[UKInvoiceData]) -> Dict[str, Any]:
        """
        Create MTD submission for multiple invoices.
        """
        submission_id = str(uuid.uuid4())

        submission = {
            "submissionId": submission_id,
            "submissionDate": datetime.now().isoformat(),
            "periodKey": self._generate_period_key(
                invoices[0].invoice_date if invoices else None
            ),
            "invoices": [self.transform(invoice) for invoice in invoices],
            "totals": self._calculate_submission_totals(invoices),
            "metadata": {
                "invoiceCount": len(invoices),
                "processingMethod": "ocr_pipeline",
                "softwareVersion": "1.0.0"
            }
        }

        return submission

    def _calculate_submission_totals(self, invoices: List[UKInvoiceData]) -> Dict[str, float]:
        """Calculate totals for submission."""
        totals = {
            "totalNetAmount": 0.0,
            "totalVatAmount": 0.0,
            "totalAmount": 0.0,
            "invoiceCount": len(invoices)
        }

        for invoice in invoices:
            if invoice.net_amount:
                totals["totalNetAmount"] += float(invoice.net_amount)
            if invoice.vat_amount:
                totals["totalVatAmount"] += float(invoice.vat_amount)
            if invoice.total_amount:
                totals["totalAmount"] += float(invoice.total_amount)

        return totals