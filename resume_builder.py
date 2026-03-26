"""
Resume PDF Builder — Generates tailored resumes as clean PDFs.
Uses reportlab for PDF generation.
"""
import json
import logging
import os
import re
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable

from config import RESUME_DIR

logger = logging.getLogger("jobapp.resume")

os.makedirs(RESUME_DIR, exist_ok=True)

PROFILE_PATH = os.path.join(os.path.dirname(__file__), "profile.json")


def _load_profile() -> dict:
    with open(PROFILE_PATH) as f:
        return json.load(f)


def _safe_filename(text: str) -> str:
    """Convert text to a safe filename."""
    return re.sub(r'[^\w\s-]', '', text).strip().replace(' ', '_')[:50]


def build_resume_pdf(job: dict, tailored: dict) -> str:
    """
    Build a tailored PDF resume.
    Returns the file path to the generated PDF.
    """
    profile = _load_profile()
    company = _safe_filename(job.get("company", "unknown"))
    title = _safe_filename(job.get("title", "role"))
    timestamp = datetime.now().strftime("%Y%m%d_%H%M")
    filename = f"Resume_{company}_{title}_{timestamp}.pdf"
    filepath = os.path.join(RESUME_DIR, filename)

    doc = SimpleDocTemplate(
        filepath,
        pagesize=letter,
        topMargin=0.5 * inch,
        bottomMargin=0.5 * inch,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
    )

    styles = getSampleStyleSheet()

    # Custom styles
    name_style = ParagraphStyle(
        'Name', parent=styles['Title'],
        fontSize=18, spaceAfter=2, textColor=colors.HexColor("#1a1a2e"),
        fontName='Helvetica-Bold',
    )
    contact_style = ParagraphStyle(
        'Contact', parent=styles['Normal'],
        fontSize=9, spaceAfter=6, alignment=1, textColor=colors.HexColor("#555555"),
    )
    section_style = ParagraphStyle(
        'Section', parent=styles['Heading2'],
        fontSize=12, spaceBefore=10, spaceAfter=4,
        textColor=colors.HexColor("#1a1a2e"), fontName='Helvetica-Bold',
        borderWidth=0, borderPadding=0,
    )
    job_title_style = ParagraphStyle(
        'JobTitle', parent=styles['Normal'],
        fontSize=10.5, fontName='Helvetica-Bold',
        textColor=colors.HexColor("#2d2d2d"), spaceAfter=1,
    )
    company_style = ParagraphStyle(
        'Company', parent=styles['Normal'],
        fontSize=9.5, fontName='Helvetica-Oblique',
        textColor=colors.HexColor("#444444"), spaceAfter=3,
    )
    bullet_style = ParagraphStyle(
        'Bullet', parent=styles['Normal'],
        fontSize=9.5, leftIndent=15, spaceAfter=2,
        bulletIndent=5, bulletFontSize=9,
    )
    summary_style = ParagraphStyle(
        'Summary', parent=styles['Normal'],
        fontSize=9.5, spaceAfter=4, leading=13,
        textColor=colors.HexColor("#333333"),
    )
    skill_style = ParagraphStyle(
        'Skill', parent=styles['Normal'],
        fontSize=9, spaceAfter=2, textColor=colors.HexColor("#333333"),
    )
    education_style = ParagraphStyle(
        'Education', parent=styles['Normal'],
        fontSize=9.5, spaceAfter=2,
    )

    elements = []

    # --- Header ---
    elements.append(Paragraph(profile["name"], name_style))
    contact_parts = [profile["location"], profile["email"]]
    if profile.get("phone"):
        contact_parts.insert(1, profile["phone"])
    if profile.get("linkedin"):
        contact_parts.append(profile["linkedin"])
    elements.append(Paragraph(" | ".join(contact_parts), contact_style))
    elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#1a1a2e")))

    # --- Summary ---
    elements.append(Paragraph("PROFESSIONAL SUMMARY", section_style))
    summary_text = tailored.get("tailored_summary", profile["summary"])
    elements.append(Paragraph(summary_text, summary_style))

    # --- Experience ---
    elements.append(Paragraph("PROFESSIONAL EXPERIENCE", section_style))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cccccc")))

    if tailored and tailored.get("experience"):
        for exp in tailored["experience"]:
            elements.append(Paragraph(exp["title"], job_title_style))
            elements.append(Paragraph(f"{exp['company']} | {exp['dates']}", company_style))
            for bullet in exp.get("bullets", []):
                elements.append(Paragraph(f"• {bullet}", bullet_style))
            elements.append(Spacer(1, 4))
    else:
        # Fall back to profile experience
        for exp in profile["experience"]:
            elements.append(Paragraph(exp["title"], job_title_style))
            elements.append(Paragraph(
                f"{exp['company']} | {exp['dates']} | {exp.get('location', '')}",
                company_style
            ))
            for bullet in exp["bullets"]:
                elements.append(Paragraph(f"• {bullet}", bullet_style))
            elements.append(Spacer(1, 4))

    # --- Skills ---
    elements.append(Paragraph("CORE COMPETENCIES", section_style))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cccccc")))

    if tailored and tailored.get("skills_highlight"):
        skills_text = " | ".join(tailored["skills_highlight"])
        elements.append(Paragraph(skills_text, skill_style))
    else:
        for category, skills_list in profile["skills"].items():
            label = category.replace("_", " ").title()
            elements.append(Paragraph(
                f"<b>{label}:</b> {', '.join(skills_list)}", skill_style
            ))

    # --- Certifications ---
    elements.append(Paragraph("CERTIFICATIONS", section_style))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cccccc")))
    for cert in profile["certifications"]:
        elements.append(Paragraph(f"• {cert}", bullet_style))

    # --- Education ---
    elements.append(Paragraph("EDUCATION", section_style))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cccccc")))
    for edu in profile["education"]:
        elements.append(Paragraph(
            f"<b>{edu['degree']}</b> — {edu['school']} ({edu['year']})",
            education_style
        ))

    # Build PDF
    try:
        doc.build(elements)
        logger.info(f"Resume PDF created: {filepath}")
        return filepath
    except Exception as e:
        logger.error(f"Error building PDF: {e}")
        return ""


def build_cover_letter_text(job: dict, tailored: dict) -> str:
    """Build a plain text cover letter from tailored data."""
    profile = _load_profile()
    opening = tailored.get("cover_letter_opening", "") if tailored else ""

    if not opening:
        opening = (
            f"I am writing to express my strong interest in the {job.get('title', 'position')} "
            f"role at {job.get('company', 'your organization')}. With over 7 years of clinical "
            f"research experience and ACRP-CP certification, I am confident in my ability to "
            f"contribute meaningfully to your team."
        )

    letter = f"""{profile['name']}
{profile['location']}
{profile['email']}

Dear Hiring Manager,

{opening}

Throughout my career at Asklepion Pharmaceuticals and Advanced BioScience Laboratories, I have developed deep expertise in clinical trial monitoring, GCP/ICH compliance, and quality assurance across oncology and rare disease programs. At Asklepion, I managed monitoring activities across 18+ clinical sites, resolved over 2,400 data queries, and built custom operational dashboards that provided real-time trial oversight.

My technical background in GMP manufacturing quality systems, combined with my clinical research monitoring experience, gives me a unique perspective on end-to-end clinical development. I am particularly drawn to {job.get('company', 'your organization')}'s work and believe my experience aligns well with the requirements of this role.

I would welcome the opportunity to discuss how my background and skills can benefit your team. Thank you for your consideration.

Sincerely,
{profile['name']}
"""
    return letter
