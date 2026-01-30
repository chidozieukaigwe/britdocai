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
    Generate a realistic UK invoice PDF for testing
    """
    if invoice_date is None:
        invoice_date = datetime.now().strftime("%d/%m/%Y")
    if due_date is None:
        due_date = (datetime.now() + timedelta(days=30)).strftime("%d/%m/%Y")

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Header
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, height - 50, "TAX INVOICE")

    # Supplier Info (Left)
    c.setFont("Helvetica", 10)
    c.drawString(50, height - 100, supplier_name)
    c.drawString(50, height - 115, "123 Business Street")
    c.drawString(50, height - 130, "London, SW1A 1AA")
    c.drawString(50, height - 145, f"VAT Number: {vat_number}")

    # Invoice Details (Right)
    c.drawString(width - 200, height - 100, f"Invoice Number: {invoice_number}")
    c.drawString(width - 200, height - 115, f"Invoice Date: {invoice_date}")
    c.drawString(width - 200, height - 130, f"Due Date: {due_date}")

    # Customer Info
    c.drawString(50, height - 200, "Bill To:")
    c.drawString(50, height - 215, customer_name)
    c.drawString(50, height - 230, "456 Customer Road")
    c.drawString(50, height - 245, "Manchester, M1 1AB")

    # Line items table
    y_pos = height - 300
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y_pos, "Description")
    c.drawString(300, y_pos, "Quantity")
    c.drawString(350, y_pos, "Unit Price")
    c.drawString(450, y_pos, "Amount")

    c.setFont("Helvetica", 10)
    y_pos -= 20
    c.drawString(50, y_pos, "Professional Services - January 2024")
    c.drawString(300, y_pos, "1")
    c.drawString(350, y_pos, f"£{net_amount:.2f}")
    c.drawString(450, y_pos, f"£{net_amount:.2f}")

    # Totals
    y_pos -= 50
    c.drawString(350, y_pos, "Net Amount:")
    c.drawString(450, y_pos, f"£{net_amount:.2f}")

    y_pos -= 20
    c.drawString(350, y_pos, "VAT @ 20%:")
    c.drawString(450, y_pos, f"£{vat_amount:.2f}")

    y_pos -= 20
    c.setFont("Helvetica-Bold", 11)
    c.drawString(350, y_pos, "Total Amount:")
    c.drawString(450, y_pos, f"£{total_amount:.2f}")

    # Footer
    c.setFont("Helvetica", 8)
    c.drawString(50, 50, "Payment Terms: 30 days net")
    c.drawString(50, 35, "Bank Details: Sort Code 12-34-56, Account 12345678")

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