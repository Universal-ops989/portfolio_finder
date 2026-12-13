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


# Larger cities and tech hubs per US state / Canadian province, most populous first.
# Used to widen a state-level search city by city once its first queries are used up,
# and to credit a page that names a city in the requested state.
REGION_CITIES: dict[str, tuple[str, ...]] = {
    "Alabama": ("Birmingham", "Huntsville", "Montgomery", "Mobile", "Tuscaloosa", "Auburn"),
    "Alaska": ("Anchorage", "Fairbanks", "Juneau"),
    "Arizona": ("Phoenix", "Tucson", "Mesa", "Scottsdale", "Chandler", "Tempe", "Gilbert", "Flagstaff"),
    "Arkansas": ("Little Rock", "Fayetteville", "Bentonville", "Fort Smith", "Springdale", "Rogers"),
    "California": (
        "Los Angeles", "San Francisco", "San Diego", "San Jose", "Oakland", "Sacramento", "Berkeley",
        "Palo Alto", "Mountain View", "Santa Monica", "Irvine", "Pasadena", "Long Beach", "Fresno",
        "Santa Clara", "Sunnyvale", "Santa Barbara", "Santa Cruz", "Riverside", "Anaheim",
    ),
    "Colorado": ("Denver", "Boulder", "Colorado Springs", "Fort Collins", "Aurora", "Lakewood"),
    "Connecticut": ("Hartford", "New Haven", "Stamford", "Bridgeport", "Norwalk"),
    "Delaware": ("Wilmington", "Dover", "Newark"),
    "Florida": (
        "Miami", "Orlando", "Tampa", "Jacksonville", "Fort Lauderdale", "St. Petersburg", "Tallahassee",
        "Gainesville", "Boca Raton", "West Palm Beach", "Sarasota", "Naples",
    ),
    "Georgia": ("Atlanta", "Savannah", "Athens", "Augusta", "Alpharetta", "Marietta", "Macon"),
    "Hawaii": ("Honolulu", "Hilo", "Kailua"),
    "Idaho": ("Boise", "Meridian", "Nampa", "Idaho Falls", "Coeur d'Alene"),
    "Illinois": ("Chicago", "Evanston", "Naperville", "Champaign", "Urbana", "Springfield", "Peoria"),
    "Indiana": ("Indianapolis", "Bloomington", "Fort Wayne", "West Lafayette", "Carmel", "South Bend"),
    "Iowa": ("Des Moines", "Iowa City", "Cedar Rapids", "Ames", "Davenport"),
    "Kansas": ("Wichita", "Overland Park", "Kansas City", "Lawrence", "Topeka", "Olathe"),
    "Kentucky": ("Louisville", "Lexington", "Bowling Green", "Covington"),
    "Louisiana": ("New Orleans", "Baton Rouge", "Lafayette", "Shreveport"),
    "Maine": ("Portland", "Bangor", "Lewiston"),
    "Maryland": ("Baltimore", "Bethesda", "Silver Spring", "Annapolis", "Columbia", "Rockville", "Frederick"),
    "Massachusetts": ("Boston", "Cambridge", "Somerville", "Worcester", "Springfield", "Lowell", "Newton", "Waltham"),
    "Michigan": ("Detroit", "Ann Arbor", "Grand Rapids", "Lansing", "Kalamazoo", "Troy", "Dearborn"),
    "Minnesota": ("Minneapolis", "St. Paul", "Rochester", "Duluth", "Bloomington"),
    "Mississippi": ("Jackson", "Gulfport", "Hattiesburg", "Oxford"),
    "Missouri": ("St. Louis", "Kansas City", "Springfield", "Columbia"),
    "Montana": ("Missoula", "Bozeman", "Billings", "Helena"),
    "Nebraska": ("Omaha", "Lincoln"),
    "Nevada": ("Las Vegas", "Reno", "Henderson"),
    "New Hampshire": ("Manchester", "Nashua", "Portsmouth", "Concord"),
    "New Jersey": ("Newark", "Jersey City", "Hoboken", "Princeton", "Trenton", "Paterson", "New Brunswick"),
    "New Mexico": ("Albuquerque", "Santa Fe", "Las Cruces"),
    "New York": (
        "New York City", "Brooklyn", "Manhattan", "Queens", "Bronx", "Staten Island", "Buffalo", "Rochester",
        "Albany", "Syracuse", "Ithaca", "Long Island", "Yonkers", "White Plains",
    ),
    "North Carolina": ("Charlotte", "Raleigh", "Durham", "Chapel Hill", "Greensboro", "Asheville", "Wilmington", "Cary"),
    "North Dakota": ("Fargo", "Bismarck", "Grand Forks"),
    "Ohio": ("Columbus", "Cleveland", "Cincinnati", "Dayton", "Toledo", "Akron"),
    "Oklahoma": ("Oklahoma City", "Tulsa", "Norman"),
    "Oregon": ("Portland", "Eugene", "Salem", "Bend", "Beaverton", "Corvallis"),
    "Pennsylvania": ("Philadelphia", "Pittsburgh", "Harrisburg", "Allentown", "State College", "Lancaster"),
    "Rhode Island": ("Providence", "Warwick", "Newport"),
    "South Carolina": ("Charleston", "Columbia", "Greenville", "Myrtle Beach"),
    "South Dakota": ("Sioux Falls", "Rapid City"),
    "Tennessee": ("Nashville", "Memphis", "Knoxville", "Chattanooga", "Franklin"),
    "Texas": (
        "Austin", "Houston", "Dallas", "San Antonio", "Fort Worth", "El Paso", "Plano", "Arlington", "Irving",
        "Frisco", "Round Rock", "College Station",
    ),
    "Utah": ("Salt Lake City", "Provo", "Lehi", "Ogden", "Orem", "Park City", "St. George"),
    "Vermont": ("Burlington", "Montpelier"),
    "Virginia": ("Richmond", "Arlington", "Alexandria", "Virginia Beach", "Norfolk", "Charlottesville", "Reston", "Fairfax"),
    "Washington": ("Seattle", "Bellevue", "Redmond", "Tacoma", "Spokane", "Kirkland", "Olympia"),
    "West Virginia": ("Charleston", "Morgantown", "Huntington"),
    "Wisconsin": ("Milwaukee", "Madison", "Green Bay"),
    "Wyoming": ("Cheyenne", "Casper", "Laramie"),
    "District of Columbia": ("Washington",),
    "Alberta": ("Calgary", "Edmonton"),
    "British Columbia": ("Vancouver", "Victoria", "Burnaby", "Surrey", "Kelowna"),
    "Manitoba": ("Winnipeg",),
    "New Brunswick": ("Fredericton", "Moncton"),
    "Newfoundland and Labrador": ("St. John's",),
    "Nova Scotia": ("Halifax",),
    "Ontario": ("Toronto", "Ottawa", "Waterloo", "Mississauga", "Hamilton", "London", "Kitchener"),
    "Prince Edward Island": ("Charlottetown",),
    "Quebec": ("Montreal", "Quebec City", "Gatineau"),
    "Saskatchewan": ("Saskatoon", "Regina"),
}

_REGIONS = {**US_STATES, **CA_PROVINCES}
_REGION_LOOKUP = {name.lower(): name for name in _REGIONS} | {
    abbr.lower(): name for name, abbr in _REGIONS.items()
}
_REGIONS_BY_COUNTRY = {"United States": tuple(US_STATES), "Canada": tuple(CA_PROVINCES)}


def canonical_region(name: str | None) -> str | None:
    """US state or Canadian province for a name or abbreviation in any case ("UTAH", "ut")."""
    if not name:
        return None
    return _REGION_LOOKUP.get(" ".join(name.split()).lower())


def region_abbreviation(region: str) -> str | None:
    return _REGIONS.get(region)


def region_cities(name: str | None) -> tuple[str, ...]:
    region = canonical_region(name)
    return REGION_CITIES.get(region, ()) if region else ()


def country_regions(country: str) -> tuple[str, ...]:
    """States / provinces of a country, when known."""
    canonical = canonical_country(country)
    return _REGIONS_BY_COUNTRY.get(canonical, ()) if canonical else ()
