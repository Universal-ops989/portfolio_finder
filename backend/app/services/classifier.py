"""Scores how likely a site is a genuine professional portfolio and how well it matches the search.

The score (0-100) is the sum of eight transparent components minus penalties
for signs of templates, companies or job listings. The full breakdown is
stored with each portfolio so results can be explained.
"""
import re
from dataclasses import dataclass, field

from app.services.criteria import SearchCriteria
from app.services.extractor import Extracted
from app.services.geo import region_cities

WEIGHTS = {
    "introduction": 12,
    "professional_title": 12,
    "skills": 12,
    "projects": 14,
    "about": 10,
    "experience": 10,
    "profile_links": 10,
    "relevance": 20,
}
LABELS = ((90, "Excellent match"), (70, "Strong match"), (50, "Moderate match"), (0, "Low relevance"))


def score_label(score: int) -> str:
    return next(label for threshold, label in LABELS if score >= threshold)


@dataclass
class Classification:
    score: int
    label: str
    is_portfolio: bool
    components: dict[str, dict] = field(default_factory=dict)
    penalties: list[dict] = field(default_factory=list)
    missing_required: list[str] = field(default_factory=list)

    def breakdown(self) -> dict:
        return {
            "label": self.label,
            "components": self.components,
            "penalties": self.penalties,
            "missing_required": self.missing_required,
        }


def _contains(text: str, phrase: str) -> bool:
    return bool(re.search(rf"(?<![\w]){re.escape(phrase.lower())}(?![\w])", text))


def _relevance(data: Extracted, criteria: SearchCriteria | None, text: str) -> tuple[float, str]:
    """Fraction (0-1) of the specified criteria the site satisfies, with an explanation."""
    parts: list[tuple[float, float, str]] = []  # (achieved, possible, note)
    if criteria is not None:
        if criteria.titles:
            if data.matched_role in criteria.titles:
                parts.append((10, 10, f"role matches '{data.matched_role}'"))
            else:
                best = 0.0
                for title in criteria.titles:
                    tokens = [t for t in re.split(r"[\s/-]+", title.lower()) if len(t) > 2]
                    if tokens:
                        best = max(best, sum(_contains(text, t) for t in tokens) / len(tokens))
                parts.append((5 * best if best >= 0.5 else 0, 10, "role partially matches" if best >= 0.5 else "role not found"))
        if criteria.skills:
            have = {s.lower() for s in data.skills}
            hits = [s for s in criteria.skills if s.lower() in have or _contains(text, s)]
            parts.append((6 * len(hits) / len(criteria.skills), 6, f"{len(hits)}/{len(criteria.skills)} requested skills"))
        if criteria.countries or criteria.city or criteria.state:
            achieved, note = 0.0, "location not confirmed"
            wanted_countries = {c.lower() for c in criteria.countries}
            if data.country and data.country.lower() in wanted_countries:
                achieved, note = 4.0, f"located in {data.country}"
            elif not data.country and any(_contains(text, c) for c in criteria.countries):
                achieved, note = 2.0, "requested country mentioned"
            elif data.country and wanted_countries:
                note = f"located in {data.country}, outside requested countries"
            local = [p for p in (criteria.city, criteria.state) if p]
            if criteria.state and not criteria.city:
                # A page naming a city of the requested state ("Brooklyn, NY") is in that state.
                local += region_cities(criteria.state)
            if local and any(_contains(f"{(data.location or '').lower()} {text}", p) for p in local):
                achieved = min(4.0, achieved + 2.0)
                note += "; city/state matches"
            parts.append((achieved, 4, note))
        if criteria.keywords:
            hits = [k for k in criteria.keywords if _contains(text, k)]
            parts.append((4 * len(hits) / len(criteria.keywords), 4, f"{len(hits)}/{len(criteria.keywords)} keywords"))
    if not parts:
        # No criteria to compare against (e.g. imported URLs): judge general portfolio character.
        achieved = 0.4 * data.mentions_portfolio + 0.3 * (data.first_person >= 5) + 0.3 * data.name_in_domain
        return achieved, "general portfolio signals"
    return sum(p[0] for p in parts) / sum(p[1] for p in parts), "; ".join(p[2] for p in parts)


def classify(data: Extracted, criteria: SearchCriteria | None = None, min_score: int = 50) -> Classification:
    text = data.text.lower()
    components: dict[str, dict] = {}

    def component(name: str, fraction: float, note: str) -> None:
        maximum = WEIGHTS[name]
        components[name] = {"score": round(maximum * max(0.0, min(1.0, fraction)), 1), "max": maximum, "note": note}

    component(
        "introduction",
        0.5 * bool(data.full_name) + 0.5 * data.has_intro,
        ", ".join(n for n, ok in (("name found", data.full_name), ("first-person introduction", data.has_intro)) if ok)
        or "no personal introduction",
    )
    component("professional_title", 1.0 if data.professional_title else 0.0, data.professional_title or "not stated")
    component("skills", min(len(data.skills), 6) / 6, f"{len(data.skills)} skills found")
    component(
        "projects",
        (6 * data.has_projects_section + 8 * min(len(data.projects), 4) / 4) / 14,
        f"{len(data.projects)} projects found" if data.projects else ("projects section" if data.has_projects_section else "no project showcase"),
    )
    component("about", 1.0 if data.has_about else 0.0, "about section present" if data.has_about else "no about section")
    component(
        "experience",
        (5 * data.has_experience_section + 3 * bool(data.resume_url) + 2 * bool(data.years_experience or data.education)) / 10,
        ", ".join(
            n
            for n, ok in (
                ("experience section", data.has_experience_section),
                ("resume link", data.resume_url),
                ("years or education stated", data.years_experience or data.education),
            )
            if ok
        )
        or "no resume or experience",
    )
    component(
        "profile_links",
        (4 * bool(data.github) + 4 * bool(data.linkedin) + 2 * bool(data.business_email or data.business_phone or data.contact_page)) / 10,
        ", ".join(
            n
            for n, ok in (("GitHub", data.github), ("LinkedIn", data.linkedin), ("contact", data.business_email or data.business_phone or data.contact_page))
            if ok
        )
        or "no professional links",
    )
    fraction, note = _relevance(data, criteria, text)
    component("relevance", fraction, note)

    penalties: list[dict] = []

    def penalty(points: int, reason: str) -> None:
        penalties.append({"points": points, "reason": reason})

    if data.template_markers:
        penalty(40, f"template or placeholder content ({', '.join(data.template_markers[:3])})")
    if data.company_voice >= 3 and data.company_voice > data.first_person:
        penalty(25, "written in a company voice rather than a personal one")
    if data.first_person < 3:
        penalty(15, "not written in the first person")
    if len(data.commercial_markers) >= 2:
        penalty(20, f"commercial or job-listing content ({', '.join(data.commercial_markers[:3])})")
    if len(data.text) < 300:
        penalty(15, "very little readable content")
    if criteria is not None:
        excluded = [k for k in criteria.excluded_keywords if _contains(text, k)]
        if excluded:
            penalty(20, f"contains excluded keywords ({', '.join(excluded[:3])})")
        if criteria.min_years_experience and data.years_experience is not None:
            if data.years_experience < criteria.min_years_experience:
                penalty(10, f"{data.years_experience} years of experience stated, below the requested minimum")

    raw = sum(c["score"] for c in components.values()) - sum(p["points"] for p in penalties)
    score = int(max(0, min(100, round(raw))))

    missing: list[str] = []
    if criteria is not None:
        for name in criteria.required_fields:
            if not getattr(data, name, None):
                missing.append(name)

    is_portfolio = score >= min_score and not data.template_markers and not missing
    return Classification(score, score_label(score), is_portfolio, components, penalties, missing)
