"""
Generate test PDF invoices for E2E testing
"""
import io
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from datetime import datetime, timedelta

def generate_sample_invoice_pdf(
        invoice_number: str = "INV-001",
        supplier_name: str = "Test Supplier Ltd",
        customer_name: str = "Test Customer Ltd",
        invoice_date: str = None,
        due_date: str = None,
        vat_number: str = "GB123456789",
        total_amount: float = 120.00,
        vat_amount: float = 20.00,
        net_amount: float = 100.00
) -> bytes:
    """
    Generate a realistic UK invoice PDF for testing with OCR-friendly formatting.
    """
    if invoice_date is None:
        invoice_date = datetime.now().strftime("%d/%m/%Y")
    if due_date is None:
        due_date = (datetime.now() + timedelta(days=30)).strftime("%d/%m/%Y")

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # ===== OCR-FRIENDLY FORMATTING =====
    # Use simple, clear fonts
    c.setFont("Helvetica-Bold", 18)  # Larger for headings
    c.drawString(50, height - 50, "TAX INVOICE")

    # Supplier Info - clear spacing
    c.setFont("Helvetica", 12)  # Larger font for better OCR
    c.drawString(50, height - 100, f"Supplier: {supplier_name}")
    c.drawString(50, height - 120, "Address: 123 Business Street, London, SW1A 1AA")
    c.drawString(50, height - 140, f"VAT Number: {vat_number}")

    # Invoice Details - clear labels
    c.drawString(width - 300, height - 100, f"Invoice Number: {invoice_number}")
    c.drawString(width - 300, height - 120, f"Invoice Date: {invoice_date}")
    c.drawString(width - 300, height - 140, f"Due Date: {due_date}")

    # Customer Info
    c.drawString(50, height - 200, "Customer Information:")
    c.drawString(50, height - 220, f"Name: {customer_name}")
    c.drawString(50, height - 240, "Address: 456 Customer Road, Manchester, M1 1AB")

    # Line items table with clear borders
    y_pos = height - 320

    # Table header
    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, y_pos, "Description")
    c.drawString(300, y_pos, "Quantity")
    c.drawString(350, y_pos, "Unit Price")
    c.drawString(450, y_pos, "Amount")

    # Draw horizontal line
    c.line(50, y_pos - 5, 550, y_pos - 5)

    # Table row
    c.setFont("Helvetica", 11)
    y_pos -= 25
    c.drawString(50, y_pos, "Professional Services - January 2024")
    c.drawString(300, y_pos, "1")
    c.drawString(350, y_pos, f"£{net_amount:.2f}")
    c.drawString(450, y_pos, f"£{net_amount:.2f}")

    # Totals section with clear separation
    y_pos -= 50
    c.setFont("Helvetica", 11)
    c.drawString(350, y_pos, "Net Amount:")
    c.drawString(450, y_pos, f"£{net_amount:.2f}")

    y_pos -= 20
    c.drawString(350, y_pos, "VAT @ 20%:")
    c.drawString(450, y_pos, f"£{vat_amount:.2f}")

    y_pos -= 20
    c.setFont("Helvetica-Bold", 12)
    c.drawString(350, y_pos, "Total Amount:")
    c.drawString(450, y_pos, f"£{total_amount:.2f}")

    # Draw separator line
    c.line(350, y_pos - 10, 550, y_pos - 10)

    # Footer with OCR-friendly text
    c.setFont("Helvetica", 9)
    c.drawString(50, 50, "Payment Terms: 30 days net")
    c.drawString(50, 35, "Bank: Sort Code 12-34-56, Account 12345678")

    c.showPage()
    c.save()

    buffer.seek(0)
    return buffer.read()


# Add to invoice_generator.py - Simple OCR-friendly PDF
def generate_ocr_friendly_pdf() -> bytes:
    """
    Generate a very simple, OCR-friendly PDF for testing.
    Uses plain text with no complex formatting.
    """
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # VERY simple layout - just text
    y = height - 100

    c.setFont("Helvetica", 14)
    c.drawString(100, y, "INVOICE")
    y -= 30

    c.setFont("Helvetica", 12)
    c.drawString(100, y, "Invoice Number: INV-TEST-001")
    y -= 25
    c.drawString(100, y, "Date: 01/01/2024")
    y -= 25
    c.drawString(100, y, "Supplier: Test Supplier Ltd")
    y -= 25
    c.drawString(100, y, "VAT Number: GB123456789")
    y -= 25
    c.drawString(100, y, "Total Amount: £120.00")
    y -= 25
    c.drawString(100, y, "VAT Amount: £20.00")
    y -= 25
    c.drawString(100, y, "Net Amount: £100.00")

    c.showPage()
    c.save()

    buffer.seek(0)
    return buffer.read()


def generate_uk_invoice_pdf(**kwargs) -> bytes:
    """Alias for generate_sample_invoice_pdf with UK-specific defaults"""
    return generate_sample_invoice_pdf(**kwargs)


def generate_complex_invoice_pdf() -> bytes:
    """Generate a more complex invoice with multiple pages and varied formatting"""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Page 1 - Header and summary
    c.setFont("Helvetica-Bold", 18)
    c.drawString(100, height - 100, "COMMERCIAL INVOICE")

    # Add various text in different positions/sizes
    c.setFont("Helvetica", 12)
    c.drawString(100, height - 150, "Supplier: Complex Supplier Ltd")
    c.drawString(100, height - 170, "VAT: GB987654321")

    # Add a table with borders
    c.rect(100, height - 300, 400, 100)
    c.line(200, height - 300, 200, height - 200)  # Vertical line
    c.line(300, height - 300, 300, height - 200)  # Vertical line
    c.line(100, height - 250, 500, height - 250)  # Horizontal line

    c.showPage()

    # Page 2 - Line items
    c.setFont("Helvetica-Bold", 14)
    c.drawString(100, height - 100, "DETAILED LINE ITEMS")

    items = [
        ("Consulting Services", 10, 75.00),
        ("Software License", 2, 299.99),
        ("Support & Maintenance", 1, 150.00),
    ]

    y = height - 150
    for desc, qty, price in items:
        c.setFont("Helvetica", 10)
        c.drawString(100, y, desc)
        c.drawString(300, y, str(qty))
        c.drawString(400, y, f"£{price:.2f}")
        c.drawString(500, y, f"£{qty * price:.2f}")
        y -= 20

    c.showPage()
    c.save()

    buffer.seek(0)
    return buffer.read()