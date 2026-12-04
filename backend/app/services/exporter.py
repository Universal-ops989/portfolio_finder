"""Export portfolios to Excel, CSV, JSON and plain text."""
import io
import json
import re
from datetime import datetime

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.models import Portfolio, Site

COLUMNS: list[tuple[str, str]] = [
    ("Full Name", "full_name"),
    ("Professional Title", "professional_title"),
    ("Portfolio URL", "portfolio_url"),
    ("Country", "country"),
    ("Location", "location"),
    ("Skills", "skills"),
    ("Experience", "experience"),
    ("Years of Experience", "years_experience"),
    ("GitHub", "github"),
    ("LinkedIn", "linkedin"),
    ("Contact Page", "contact_page"),
    ("Business Email", "business_email"),
    ("Business Phone", "business_phone"),
    ("Resume URL", "resume_url"),
    ("Education", "education"),
    ("Projects", "projects"),
    ("Website Status", "website_status"),
    ("Match Score", "match_score"),
    ("Match Level", "score_label"),
    ("Valid Portfolio", "is_portfolio"),
    ("Source URL", "source_url"),
    ("Scraped Date", "scraped_at"),
]
URL_COLUMNS = {"Portfolio URL", "GitHub", "LinkedIn", "Contact Page", "Resume URL", "Source URL", "Website"}
FAILED_COLUMNS = ["Website", "Status", "Reason", "HTTP Status", "Attempts", "Last Attempt"]
MEDIA_TYPES = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
    "json": "application/json",
    "txt": "text/plain; charset=utf-8",
}


def _projects_text(projects: list[dict]) -> str:
    parts = []
    for project in projects or []:
        text = project.get("name") or ""
        if project.get("description"):
            text += f": {project['description']}"
        if project.get("url"):
            text += f" ({project['url']})"
        parts.append(text)
    return " | ".join(parts)


def portfolio_record(p: Portfolio) -> dict:
    """Structured record (used for JSON). Unknown values stay None."""
    return {
        "full_name": p.full_name,
        "professional_title": p.professional_title,
        "portfolio_url": p.portfolio_url,
        "country": p.country,
        "location": p.location,
        "skills": p.skills or [],
        "experience": p.experience,
        "years_experience": p.years_experience,
        "github": p.github,
        "linkedin": p.linkedin,
        "contact_page": p.contact_page,
        "business_email": p.business_email,
        "business_phone": p.business_phone,
        "resume_url": p.resume_url,
        "education": p.education or [],
        "projects": p.projects or [],
        "website_status": p.website_status,
        "match_score": p.match_score,
        "score_label": (p.score_breakdown or {}).get("label"),
        "is_portfolio": p.is_portfolio,
        "source_url": p.source_url,
        "scraped_at": p.scraped_at.isoformat() if p.scraped_at else None,
    }


_PLAIN_PHONE = re.compile(r"\+?\d[\d\s().]{6,24}")


def _safe_cell(value):
    """Neutralise spreadsheet formula injection from scraped text."""
    if isinstance(value, str) and _PLAIN_PHONE.fullmatch(value):
        return value  # "+1 512 555 0100" is a phone number, not a formula
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _flat_row(p: Portfolio) -> dict:
    record = portfolio_record(p)
    record["skills"] = ", ".join(record["skills"])
    record["education"] = " | ".join(record["education"])
    record["projects"] = _projects_text(record["projects"])
    record["is_portfolio"] = "Yes" if record["is_portfolio"] else "No"
    record["scraped_at"] = p.scraped_at.strftime("%Y-%m-%d %H:%M") if p.scraped_at else None
    return {label: _safe_cell(record[key]) for label, key in COLUMNS}


def _failed_row(site: Site) -> dict:
    return {
        "Website": site.url,
        "Status": "Skipped (access restricted)" if site.status == "skipped" else "Failed",
        "Reason": _safe_cell(site.error),
        "HTTP Status": site.http_status,
        "Attempts": site.attempts,
        "Last Attempt": site.updated_at.strftime("%Y-%m-%d %H:%M") if site.updated_at else None,
    }


def _style_sheet(sheet) -> None:
    header_fill = PatternFill("solid", fgColor="1D4ED8")
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.row_dimensions[1].height = 24
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    link_font = Font(color="1D4ED8", underline="single")
    for index, column in enumerate(sheet.iter_cols(min_row=1), start=1):
        header = column[0].value
        longest = max((len(str(cell.value)) for cell in column if cell.value is not None), default=10)
        sheet.column_dimensions[get_column_letter(index)].width = max(12, min(longest + 2, 60))
        if header in URL_COLUMNS:
            for cell in column[1:]:
                if isinstance(cell.value, str) and cell.value.startswith(("http://", "https://")):
                    cell.hyperlink = cell.value
                    cell.font = link_font
        elif header == "Business Email":
            for cell in column[1:]:
                if isinstance(cell.value, str) and "@" in cell.value:
                    cell.hyperlink = f"mailto:{cell.value}"
                    cell.font = link_font
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=False)


def to_xlsx(portfolios: list[Portfolio], failed_sites: list[Site]) -> bytes:
    """Workbook with a formatted sheet of results and a second sheet of failed websites."""
    successful = pd.DataFrame([_flat_row(p) for p in portfolios], columns=[label for label, _ in COLUMNS])
    failed = pd.DataFrame([_failed_row(s) for s in failed_sites], columns=FAILED_COLUMNS)
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        successful.to_excel(writer, sheet_name="Portfolios", index=False)
        failed.to_excel(writer, sheet_name="Failed", index=False)
        _style_sheet(writer.sheets["Portfolios"])
        _style_sheet(writer.sheets["Failed"])
    return buffer.getvalue()


def to_csv(portfolios: list[Portfolio]) -> bytes:
    frame = pd.DataFrame([_flat_row(p) for p in portfolios], columns=[label for label, _ in COLUMNS])
    return ("﻿" + frame.to_csv(index=False, lineterminator="\n")).encode("utf-8")


def to_json(portfolios: list[Portfolio]) -> bytes:
    payload = {
        "exported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "count": len(portfolios),
        "portfolios": [portfolio_record(p) for p in portfolios],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


def to_txt(portfolios: list[Portfolio]) -> bytes:
    blocks = []
    for p in portfolios:
        record = portfolio_record(p)
        lines = [f"{record['full_name'] or 'Unknown'} - {record['professional_title'] or 'Unknown'}"]
        for label, key in COLUMNS[2:]:
            value = record[key]
            if key == "skills":
                value = ", ".join(value)
            elif key == "education":
                value = " | ".join(value)
            elif key == "projects":
                value = _projects_text(value)
            elif key == "is_portfolio":
                value = "Yes" if value else "No"
            lines.append(f"{label}: {value if value not in (None, '', []) else 'Unknown'}")
        blocks.append("\n".join(lines))
    return ("\n\n" + "-" * 60 + "\n\n").join(blocks).encode("utf-8")


def export(fmt: str, portfolios: list[Portfolio], failed_sites: list[Site]) -> bytes:
    if fmt == "xlsx":
        return to_xlsx(portfolios, failed_sites)
    if fmt == "csv":
        return to_csv(portfolios)
    if fmt == "json":
        return to_json(portfolios)
    return to_txt(portfolios)
