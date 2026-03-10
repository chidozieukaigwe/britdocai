"""
Generate test PDF invoices for E2E testing
"""
import io
from datetime import datetime, timedelta

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


def generate_sample_invoice_pdf(
    invoice_number: str = "INV-001",
    supplier_name: str = "Test Supplier Ltd",
    customer_name: str = "Test Customer Ltd",
    invoice_date: str = None,
    due_date: str = None,
    vat_number: str = "GB123456789",
    total_amount: float = 120.00,
    vat_amount: float = 20.00,
    net_amount: float = 100.00,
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


def generate_comprehensive_uk_invoice_pdf() -> bytes:
    """
    Generate a comprehensive UK invoice PDF specifically designed to test
    the new consolidated response structure with all UK-specific fields.
    """
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Current date for dynamic dates
    current_date = datetime.now()
    invoice_date = current_date.strftime("%d/%m/%Y")
    tax_point_date = (current_date - timedelta(days=1)).strftime(
        "%d/%m/%Y"
    )  # Tax point 1 day before
    due_date = (current_date + timedelta(days=30)).strftime("%d/%m/%Y")

    # ===== PAGE 1: HEADER & SUPPLIER/CUSTOMER DETAILS =====

    # Document title
    c.setFont("Helvetica-Bold", 20)
    c.drawCentredString(width / 2, height - 50, "UK VAT INVOICE")

    # UK VAT compliance notice
    c.setFont("Helvetica", 9)
    c.drawString(
        50, height - 75, "VAT Notice 700/12 Compliant • Making Tax Digital Ready"
    )

    # ===== SUPPLIER DETAILS (Complete UK Business Entity) =====
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, height - 120, "SUPPLIER DETAILS:")

    c.setFont("Helvetica", 10)
    c.drawString(50, height - 140, "Business Name: TECH SOLUTIONS LIMITED")
    c.drawString(50, height - 155, "Trading Name: Tech Solutions UK")
    c.drawString(50, height - 170, "Company Number: 12345678 (Companies House)")
    c.drawString(50, height - 185, "VAT Registration: GB 123 4567 89")
    c.drawString(50, height - 200, "Entity Type: Private Limited Company (LTD)")

    # Supplier address with proper UK format
    c.drawString(50, height - 220, "Registered Office:")
    c.drawString(50, height - 235, "123 Innovation Street")
    c.drawString(50, height - 250, "Tech Park")
    c.drawString(50, height - 265, "London")
    c.drawString(50, height - 280, "Greater London")
    c.drawString(50, height - 295, "EC1A 1BB")
    c.drawString(50, height - 310, "United Kingdom")

    # Supplier contact information
    c.drawString(50, height - 330, "Contact:")
    c.drawString(50, height - 345, "Tel: +44 (0)20 7123 4567")
    c.drawString(50, height - 360, "Email: invoices@techsolutions.co.uk")
    c.drawString(50, height - 375, "Web: www.techsolutions.co.uk")

    # ===== CUSTOMER DETAILS =====
    c.setFont("Helvetica-Bold", 12)
    c.drawString(300, height - 120, "BILL TO:")

    c.setFont("Helvetica", 10)
    c.drawString(300, height - 140, "Customer Name: DIGITAL MARKETING AGENCY LTD")
    c.drawString(300, height - 155, "Company Number: 87654321")
    c.drawString(300, height - 170, "VAT Number: GB 987 6543 21")
    c.drawString(300, height - 185, "Customer Reference: DMA-2024-001")

    # Customer address
    c.drawString(300, height - 205, "Billing Address:")
    c.drawString(300, height - 220, "456 Creative Avenue")
    c.drawString(300, height - 235, "Studio 5")
    c.drawString(300, height - 250, "Manchester")
    c.drawString(300, height - 265, "M1 1AB")
    c.drawString(300, height - 280, "United Kingdom")

    c.drawString(300, height - 300, "Contact: accounts@digitalmarketing.co.uk")
    c.drawString(300, height - 315, "Tel: +44 (0)161 123 4567")

    # ===== INVOICE METADATA =====
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, height - 400, "INVOICE DETAILS:")

    c.setFont("Helvetica", 10)
    c.drawString(
        50, height - 420, f"Invoice Number: UK-INV-{current_date.strftime('%Y%m')}-001"
    )
    c.drawString(50, height - 435, f"Invoice Date: {invoice_date}")
    c.drawString(50, height - 450, f"Tax Point Date: {tax_point_date}")
    c.drawString(50, height - 465, f"Due Date: {due_date}")
    c.drawString(50, height - 480, "Order Reference: PO-2024-12345")
    c.drawString(50, height - 495, "Delivery Note: DN-78910")

    c.drawString(300, height - 420, "Currency: GBP")
    c.drawString(300, height - 435, "VAT Scheme: Standard")
    c.drawString(300, height - 450, "Payment Terms: 30 days net")
    c.drawString(300, height - 465, "Payment Method: Bank Transfer")

    c.showPage()

    # ===== PAGE 2: LINE ITEMS WITH MULTIPLE VAT RATES =====

    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(width / 2, height - 50, "LINE ITEMS & VAT ANALYSIS")

    # Table header
    y_pos = height - 100
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, y_pos, "Item No.")
    c.drawString(100, y_pos, "Description")
    c.drawString(300, y_pos, "Quantity")
    c.drawString(350, y_pos, "Unit")
    c.drawString(400, y_pos, "Unit Price")
    c.drawString(470, y_pos, "VAT Rate")
    c.drawString(520, y_pos, "Net Amount")

    # Draw header line
    c.line(50, y_pos - 5, 570, y_pos - 5)

    # Line items with different VAT rates (UK VAT rates)
    line_items = [
        # (description, quantity, unit, unit_price, vat_rate, vat_description)
        (
            "Software License - Enterprise Plan",
            1,
            "License",
            999.00,
            20.0,
            "Standard Rate",
        ),
        ("Cloud Hosting - 12 Months", 12, "Month", 49.99, 20.0, "Standard Rate"),
        ("Children's Books - Educational", 5, "Book", 12.50, 0.0, "Zero Rate"),
        ("Energy Saving LED Bulbs", 20, "Unit", 3.99, 5.0, "Reduced Rate"),
        ("Financial Advisory Services", 10, "Hour", 85.00, 20.0, "Standard Rate"),
        (
            "Export to EU - Business Software",
            2,
            "License",
            299.00,
            0.0,
            "Zero Rate (Export)",
        ),
    ]

    y_pos -= 25
    total_net = 0
    total_vat = 0

    for i, (desc, qty, unit, price, vat_rate, vat_desc) in enumerate(line_items, 1):
        c.setFont("Helvetica", 9)

        # Item number
        c.drawString(50, y_pos, str(i))

        # Description (wrapped if needed)
        desc_lines = []
        if len(desc) > 40:
            desc_lines.append(desc[:40])
            desc_lines.append(desc[40:])
        else:
            desc_lines.append(desc)

        for j, line in enumerate(desc_lines):
            c.drawString(100, y_pos - (j * 12), line)

        # Quantity, unit, price
        c.drawString(300, y_pos, f"{qty}")
        c.drawString(350, y_pos, unit)
        c.drawString(400, y_pos, f"£{price:.2f}")

        # VAT rate
        c.drawString(470, y_pos, f"{vat_rate}%")

        # Net amount
        net_amount = qty * price
        total_net += net_amount
        c.drawString(520, y_pos, f"£{net_amount:.2f}")

        # VAT amount (calculated)
        vat_amount = net_amount * (vat_rate / 100)
        total_vat += vat_amount

        y_pos -= max(25, len(desc_lines) * 12 + 10)

        # Add separator every 3 items
        if i % 3 == 0 and i < len(line_items):
            c.setStrokeGray(0.8)
            c.line(50, y_pos - 5, 570, y_pos - 5)
            c.setStrokeGray(0)
            y_pos -= 10

    # Draw bottom line
    c.line(50, y_pos - 5, 570, y_pos - 5)

    # VAT Summary
    y_pos -= 30
    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, y_pos, "VAT SUMMARY:")

    y_pos -= 20
    c.setFont("Helvetica", 10)
    c.drawString(70, y_pos, "Standard Rate (20%):")
    c.drawString(250, y_pos, "£1,534.76")

    y_pos -= 15
    c.drawString(70, y_pos, "Reduced Rate (5%):")
    c.drawString(250, y_pos, "£3.99")

    y_pos -= 15
    c.drawString(70, y_pos, "Zero Rate (0%):")
    c.drawString(250, y_pos, "£312.50")

    y_pos -= 15
    c.setFont("Helvetica-Bold", 10)
    c.drawString(70, y_pos, "Total VAT:")
    c.drawString(250, y_pos, f"£{total_vat:.2f}")

    c.showPage()

    # ===== PAGE 3: TOTALS, PAYMENT & COMPLIANCE =====

    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(width / 2, height - 50, "PAYMENT SUMMARY & COMPLIANCE")

    # Totals section
    y_pos = height - 100
    c.setFont("Helvetica", 12)

    c.drawString(100, y_pos, "Net Amount (excluding VAT):")
    c.drawString(400, y_pos, f"£{total_net:.2f}")

    y_pos -= 25
    c.drawString(100, y_pos, "VAT Amount:")
    c.drawString(400, y_pos, f"£{total_vat:.2f}")

    y_pos -= 25
    c.setFont("Helvetica-Bold", 13)
    c.drawString(100, y_pos, "TOTAL AMOUNT DUE:")
    c.drawString(400, y_pos, f"£{total_net + total_vat:.2f}")

    y_pos -= 40
    c.setFont("Helvetica", 10)
    c.drawString(100, y_pos, "Amount Paid:")
    c.drawString(400, y_pos, "£0.00")

    y_pos -= 25
    c.setFont("Helvetica-Bold", 10)
    c.drawString(100, y_pos, "AMOUNT DUE:")
    c.drawString(400, y_pos, f"£{total_net + total_vat:.2f}")

    # Payment details
    y_pos -= 60
    c.setFont("Helvetica-Bold", 12)
    c.drawString(100, y_pos, "PAYMENT DETAILS:")

    y_pos -= 20
    c.setFont("Helvetica", 10)
    c.drawString(100, y_pos, "Bank: HSBC UK")
    c.drawString(100, y_pos - 15, "Account Name: Tech Solutions Limited")
    c.drawString(100, y_pos - 30, "Sort Code: 40-47-86")
    c.drawString(100, y_pos - 45, "Account Number: 12345678")
    c.drawString(100, y_pos - 60, "IBAN: GB99HSBC40478612345678")
    c.drawString(100, y_pos - 75, "BIC/SWIFT: MIDLGB22")
    c.drawString(100, y_pos - 90, "Reference: Please quote invoice number")

    # HMRC Compliance section
    y_pos -= 130
    c.setFont("Helvetica-Bold", 12)
    c.drawString(100, y_pos, "HMRC COMPLIANCE INFORMATION:")

    y_pos -= 20
    c.setFont("Helvetica", 9)
    compliance_text = [
        "This is a VAT invoice as defined by HMRC VAT Notice 700/12.",
        "Tax Point: The time when VAT becomes due on a supply.",
        "VAT Registration: Supplier is registered for VAT in the United Kingdom.",
        "Reverse Charge: Not applicable - UK domestic supply.",
        "MTD Compatible: This invoice contains all required fields for Making Tax Digital.",
        "Record Keeping: Must be retained for 6 years as per HMRC requirements.",
    ]

    for i, line in enumerate(compliance_text):
        c.drawString(100, y_pos - (i * 15), line)

    # Footer with legal text
    y_pos -= 120
    c.setFont("Helvetica", 8)
    c.drawString(
        50,
        y_pos,
        "IMPORTANT: This is a test invoice generated for E2E testing purposes.",
    )
    c.drawString(
        50,
        y_pos - 12,
        "All amounts, VAT details, and business information are fictional.",
    )
    c.drawString(
        50, y_pos - 24, "Generated for UK Invoice Processing Pipeline E2E Test Suite."
    )

    c.showPage()
    c.save()

    buffer.seek(0)
    return buffer.read()


def generate_minimal_uk_invoice_pdf() -> bytes:
    """
    Generate a minimal but valid UK invoice for testing edge cases.
    Contains only legally required fields.
    """
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Minimal content - just the legally required fields
    y = height - 100

    c.setFont("Helvetica", 12)
    c.drawString(100, y, "VAT INVOICE")
    y -= 30

    c.drawString(100, y, "Supplier: ABC Ltd")
    y -= 20
    c.drawString(100, y, "VAT: GB123456789")
    y -= 20
    c.drawString(100, y, "Invoice: MIN-001")
    y -= 20
    c.drawString(100, y, "Date: 01/01/2024")
    y -= 20
    c.drawString(100, y, "Net: £100.00")
    y -= 20
    c.drawString(100, y, "VAT: £20.00")
    y -= 20
    c.drawString(100, y, "Total: £120.00")

    c.showPage()
    c.save()

    buffer.seek(0)
    return buffer.read()
