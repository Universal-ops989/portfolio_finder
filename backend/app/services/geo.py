"""Country and region reference data used for search localisation and location extraction."""
import re

COUNTRIES: dict[str, str] = {
    "Argentina": "AR", "Armenia": "AM", "Australia": "AU", "Austria": "AT", "Azerbaijan": "AZ",
    "Bangladesh": "BD", "Belarus": "BY", "Belgium": "BE", "Bolivia": "BO", "Bosnia and Herzegovina": "BA",
    "Brazil": "BR", "Bulgaria": "BG", "Cambodia": "KH", "Cameroon": "CM", "Canada": "CA", "Chile": "CL",
    "China": "CN", "Colombia": "CO", "Costa Rica": "CR", "Croatia": "HR", "Cyprus": "CY",
    "Czech Republic": "CZ", "Denmark": "DK", "Dominican Republic": "DO", "Ecuador": "EC", "Egypt": "EG",
    "Estonia": "EE", "Ethiopia": "ET", "Finland": "FI", "France": "FR", "Georgia": "GE", "Germany": "DE",
    "Ghana": "GH", "Greece": "GR", "Guatemala": "GT", "Hong Kong": "HK", "Hungary": "HU", "Iceland": "IS",
    "India": "IN", "Indonesia": "ID", "Iran": "IR", "Iraq": "IQ", "Ireland": "IE", "Israel": "IL",
    "Italy": "IT", "Jamaica": "JM", "Japan": "JP", "Jordan": "JO", "Kazakhstan": "KZ", "Kenya": "KE",
    "Kuwait": "KW", "Latvia": "LV", "Lebanon": "LB", "Lithuania": "LT", "Luxembourg": "LU",
    "Malaysia": "MY", "Malta": "MT", "Mexico": "MX", "Moldova": "MD", "Morocco": "MA", "Nepal": "NP",
    "Netherlands": "NL", "New Zealand": "NZ", "Nigeria": "NG", "North Macedonia": "MK", "Norway": "NO",
    "Pakistan": "PK", "Panama": "PA", "Paraguay": "PY", "Peru": "PE", "Philippines": "PH", "Poland": "PL",
    "Portugal": "PT", "Qatar": "QA", "Romania": "RO", "Russia": "RU", "Rwanda": "RW",
    "Saudi Arabia": "SA", "Senegal": "SN", "Serbia": "RS", "Singapore": "SG", "Slovakia": "SK",
    "Slovenia": "SI", "South Africa": "ZA", "South Korea": "KR", "Spain": "ES", "Sri Lanka": "LK",
    "Sweden": "SE", "Switzerland": "CH", "Taiwan": "TW", "Tanzania": "TZ", "Thailand": "TH",
    "Tunisia": "TN", "Turkey": "TR", "Uganda": "UG", "Ukraine": "UA", "United Arab Emirates": "AE",
    "United Kingdom": "GB", "United States": "US", "Uruguay": "UY", "Uzbekistan": "UZ", "Venezuela": "VE",
    "Vietnam": "VN", "Zimbabwe": "ZW",
}

# Alternative spellings -> canonical country name. Matched case-sensitively where
# the alias is an abbreviation, to avoid false hits on ordinary words ("us", "uk").
COUNTRY_ALIASES: dict[str, str] = {
    "USA": "United States", "U.S.A.": "United States", "U.S.": "United States",
    "United States of America": "United States", "UK": "United Kingdom", "U.K.": "United Kingdom",
    "England": "United Kingdom", "Scotland": "United Kingdom", "Wales": "United Kingdom",
    "Great Britain": "United Kingdom", "UAE": "United Arab Emirates", "Czechia": "Czech Republic",
    "The Netherlands": "Netherlands", "Holland": "Netherlands", "Türkiye": "Turkey",
    "Korea": "South Korea", "Republic of Korea": "South Korea", "Deutschland": "Germany",
    "España": "Spain", "Brasil": "Brazil", "México": "Mexico", "Viet Nam": "Vietnam",
}

US_STATES: dict[str, str] = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA",
    "Colorado": "CO", "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
    "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA",
    "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
    "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM",
    "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
    "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC",
    "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT",
    "Virginia": "VA", "Washington": "WA", "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
    "District of Columbia": "DC",
}

CA_PROVINCES: dict[str, str] = {
    "Alberta": "AB", "British Columbia": "BC", "Manitoba": "MB", "New Brunswick": "NB",
    "Newfoundland and Labrador": "NL", "Nova Scotia": "NS", "Ontario": "ON",
    "Prince Edward Island": "PE", "Quebec": "QC", "Saskatchewan": "SK",
}

_STATE_ABBR = {abbr: name for name, abbr in US_STATES.items()}
_PROVINCE_ABBR = {abbr: name for name, abbr in CA_PROVINCES.items()}

_COUNTRY_RE = re.compile(
    r"(?<![\w.])(" + "|".join(re.escape(n) for n in sorted(COUNTRIES, key=len, reverse=True)) + r")(?![\w])",
    re.I,
)
_ALIAS_RE = re.compile(
    r"(?<![\w.])(" + "|".join(re.escape(n) for n in sorted(COUNTRY_ALIASES, key=len, reverse=True)) + r")(?![\w])"
)
_CANONICAL = {name.lower(): name for name in COUNTRIES}


def country_code(name: str | None) -> str | None:
    if not name:
        return None
    canonical = canonical_country(name)
    return COUNTRIES.get(canonical) if canonical else None


def canonical_country(name: str) -> str | None:
    name = name.strip()
    return _CANONICAL.get(name.lower()) or COUNTRY_ALIASES.get(name)


def country_in_text(text: str) -> str | None:
    """Country explicitly named in a short location phrase, or implied by a US state / Canadian province.

    Only intended for phrases already identified as a location ("Austin, TX"),
    never for arbitrary page text.
    """
    if not text:
        return None
    match = _COUNTRY_RE.search(text)
    # "Georgia" is ambiguous (country / US state); defer to the state logic below.
    if match and match.group(1).lower() != "georgia":
        return _CANONICAL[match.group(1).lower()]
    alias = _ALIAS_RE.search(text)
    if alias:
        return COUNTRY_ALIASES[alias.group(1)]
    abbr = re.search(r",\s*([A-Z]{2})\b(?:\s+\d{5})?\s*$", text.strip())
    if abbr:
        if abbr.group(1) in _STATE_ABBR:
            return "United States"
        if abbr.group(1) in _PROVINCE_ABBR:
            return "Canada"
    for state in US_STATES:
        if re.search(rf"(?<!\w){re.escape(state)}(?!\w)", text):
            # "New York" / "Washington" style names double as cities in the same country.
            return "United States"
    for province in CA_PROVINCES:
        if re.search(rf"(?<!\w){re.escape(province)}(?!\w)", text):
            return "Canada"
    return None


def trim_location(text: str) -> str:
    """Cut a captured location phrase right after its country / state, dropping trailing words."""
    text = " ".join(text.split()).strip(" ,.;:-")
    ends = [m.end() for m in (_COUNTRY_RE.search(text), _ALIAS_RE.search(text)) if m]
    abbr = re.search(r",\s*([A-Z]{2})\b", text)
    if abbr and (abbr.group(1) in _STATE_ABBR or abbr.group(1) in _PROVINCE_ABBR):
        ends.append(abbr.end())
    for region in (*US_STATES, *CA_PROVINCES):
        match = re.search(rf"(?<!\w){re.escape(region)}(?!\w)", text)
        if match:
            ends.append(match.end())
    if ends:
        return text[: max(ends)].strip(" ,")
    # No recognisable region: keep the first comma-separated group, at most three words.
    return " ".join(text.split(",")[0].split()[:3])
