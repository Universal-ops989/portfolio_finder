"""Vocabulary used by the rule-based extractor: technologies, roles and section names."""
import re

# Canonical skill name -> regex alternatives (matched case-insensitively with token boundaries).
SKILLS: dict[str, str] = {
    # Languages
    "JavaScript": r"javascript|ecmascript|es6",
    "TypeScript": r"typescript",
    "Python": r"python",
    "Java": r"java",
    "C#": r"c#|c sharp|csharp",
    "C++": r"c\+\+|cpp",
    "PHP": r"php",
    "Ruby": r"ruby",
    "Rust": r"rust",
    "Kotlin": r"kotlin",
    "Scala": r"scala",
    "Dart": r"dart",
    "Elixir": r"elixir",
    "Haskell": r"haskell",
    "Perl": r"perl",
    "Lua": r"lua",
    "MATLAB": r"matlab",
    "Objective-C": r"objective-c",
    "Bash": r"bash|shell scripting",
    "SQL": r"sql",
    "HTML": r"html5?",
    "CSS": r"css3?",
    "Solidity": r"solidity",
    # Frontend
    "React": r"react(?:\.?js)?",
    "React Native": r"react[- ]native",
    "Next.js": r"next\.?js",
    "Vue.js": r"vue(?:\.?js)?",
    "Nuxt": r"nuxt(?:\.?js)?",
    "Angular": r"angular(?:js)?",
    "Svelte": r"svelte(?:kit)?",
    "Redux": r"redux",
    "jQuery": r"jquery",
    "Tailwind CSS": r"tailwind(?:[ ]?css)?",
    "Bootstrap": r"bootstrap",
    "Sass": r"sass|scss",
    "Material UI": r"material[- ]?ui|mui",
    "Webpack": r"webpack",
    "Vite": r"vite",
    "Three.js": r"three\.?js",
    "D3.js": r"d3(?:\.js)?",
    "Gatsby": r"gatsby",
    "Astro": r"astro",
    "Remix": r"remix",
    # Backend
    "Node.js": r"node(?:\.?js)?",
    "Express": r"express(?:\.?js)",
    "NestJS": r"nest\.?js",
    "Django": r"django",
    "Flask": r"flask",
    "FastAPI": r"fastapi",
    "Ruby on Rails": r"ruby on rails|rails",
    "Laravel": r"laravel",
    "Spring Boot": r"spring boot|spring framework",
    ".NET": r"(?:asp)?\.net(?: core)?|dotnet",
    "GraphQL": r"graphql",
    "REST APIs": r"rest(?:ful)? apis?",
    "gRPC": r"grpc",
    "Deno": r"deno",
    "Bun": r"bun\.js",
    # Data stores
    "PostgreSQL": r"postgres(?:ql)?",
    "MySQL": r"mysql",
    "SQLite": r"sqlite",
    "MongoDB": r"mongo(?:db)?",
    "Redis": r"redis",
    "Elasticsearch": r"elasticsearch",
    "DynamoDB": r"dynamodb",
    "Firebase": r"firebase",
    "Supabase": r"supabase",
    "Prisma": r"prisma",
    "Cassandra": r"cassandra",
    "Snowflake": r"snowflake",
    "BigQuery": r"bigquery",
    # Cloud and DevOps
    "AWS": r"aws|amazon web services",
    "Azure": r"azure",
    "Google Cloud": r"gcp|google cloud(?: platform)?",
    "Docker": r"docker",
    "Kubernetes": r"kubernetes|k8s",
    "Terraform": r"terraform",
    "Ansible": r"ansible",
    "Jenkins": r"jenkins",
    "GitHub Actions": r"github actions",
    "CI/CD": r"ci/cd|ci-cd",
    "Linux": r"linux",
    "Nginx": r"nginx",
    "Git": r"git",
    "Kafka": r"kafka",
    "RabbitMQ": r"rabbitmq",
    "Vercel": r"vercel",
    "Netlify": r"netlify",
    "Heroku": r"heroku",
    # Data and ML
    "Machine Learning": r"machine learning",
    "Deep Learning": r"deep learning",
    "TensorFlow": r"tensorflow",
    "PyTorch": r"pytorch",
    "scikit-learn": r"scikit-learn|sklearn",
    "Pandas": r"pandas",
    "NumPy": r"numpy",
    "Apache Spark": r"(?:apache )?spark|pyspark",
    "Airflow": r"airflow",
    "dbt": r"dbt",
    "Tableau": r"tableau",
    "Power BI": r"power ?bi",
    "NLP": r"nlp|natural language processing",
    "Computer Vision": r"computer vision",
    "OpenCV": r"opencv",
    "LangChain": r"langchain",
    "Hugging Face": r"hugging ?face",
    "Jupyter": r"jupyter",
    # Mobile and game
    "Swift": r"swiftui|swift (?:ui|programming)",
    "Flutter": r"flutter",
    "Android": r"android",
    "iOS": r"ios",
    "Xamarin": r"xamarin",
    "Unity": r"unity ?3d|unity engine",
    "Unreal Engine": r"unreal engine",
    # Testing
    "Jest": r"jest",
    "Cypress": r"cypress",
    "Playwright": r"playwright",
    "Selenium": r"selenium",
    "Pytest": r"pytest",
    # Design and product
    "Figma": r"figma",
    "Sketch": r"sketch app",
    "Adobe XD": r"adobe xd",
    "Photoshop": r"photoshop",
    "Illustrator": r"adobe illustrator|illustrator",
    "After Effects": r"after effects",
    "Blender": r"blender",
    "UI/UX Design": r"ui/ux|ux/ui|user experience design|ux design|ui design",
    "WordPress": r"wordpress",
    "Shopify": r"shopify",
    "Webflow": r"webflow",
    "Agile": r"agile|scrum",
    "Jira": r"jira",
}

# Names that are also ordinary words; only trusted inside a skills section, matched case-sensitively.
AMBIGUOUS_SKILLS: dict[str, str] = {
    "Go": r"Go|Golang|golang",
    "R": r"R",
    "C": r"C",
    "Swift": r"Swift",
    "Express": r"Express",
    "Spring": r"Spring",
    "Unity": r"Unity",
    "Sketch": r"Sketch",
    "Elm": r"Elm",
    "Julia": r"Julia",
}

_B = r"(?<![\w+#./-])"
_E = r"(?![\w+#-])"
SKILL_PATTERNS: list[tuple[str, re.Pattern[str]]] = sorted(
    ((name, re.compile(f"{_B}(?:{alts}){_E}", re.I)) for name, alts in SKILLS.items()),
    key=lambda item: -len(item[0]),
)
AMBIGUOUS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (name, re.compile(f"{_B}(?:{alts}){_E}")) for name, alts in AMBIGUOUS_SKILLS.items()
]

_ROLE_MODIFIERS = (
    r"senior|sr\.?|junior|jr\.?|lead|staff|principal|associate|freelance|aspiring|"
    r"full[- ]?stack|front[- ]?end|back[- ]?end|mobile|web|software|ios|android|cloud|devops|data|"
    r"machine learning|deep learning|ml|ai|ui/ux|ux/ui|ux|ui|product|graphic|game|security|cyber ?security|"
    r"embedded|qa|test|automation|site reliability|blockchain|creative|technical|digital|visual|"
    r"interaction|motion|brand|research|solutions|systems|platform|infrastructure|firmware|robotics|"
    r"react|python|java|javascript|typescript|node\.?js|\.net|php|ruby|golang|rust|flutter|wordpress|"
    r"computer science|application|applications|business|marketing|content|growth|engineering|database|bi|3d"
)
_ROLE_NOUNS_STRONG = r"engineer|developer|designer|programmer|architect|scientist"
_ROLE_NOUNS_WEAK = (
    r"analyst|researcher|manager|consultant|student|writer|photographer|illustrator|artist|strategist|"
    r"marketer|specialist|administrator|technologist|founder|animator|copywriter|director"
)
# "Senior Full Stack Developer", "Data Scientist", "Product Manager"; bare weak nouns ("Manager") need a modifier.
ROLE_PATTERN = re.compile(
    rf"(?<![\w-])(?:(?:(?:{_ROLE_MODIFIERS})(?:\s+|\s*[/&]\s*|-)){{1,4}}(?:{_ROLE_NOUNS_STRONG}|{_ROLE_NOUNS_WEAK})"
    rf"|(?:{_ROLE_NOUNS_STRONG}))(?![\w-])",
    re.I,
)

# Section heading vocabulary. Checked in order: the first matching kind wins.
SECTION_KINDS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("education", re.compile(r"\b(education|academic|academics|studies|qualifications|certifications?)\b", re.I)),
    (
        "experience",
        re.compile(
            r"\b(experience|employment|work history|career|where i'?ve worked|professional background|"
            r"work experience)\b",
            re.I,
        ),
    ),
    (
        "skills",
        re.compile(
            r"\b(skills?|technologies|tech stack|stack|tools|toolbox|toolkit|expertise|what i (use|know|do)|"
            r"languages|frameworks)\b",
            re.I,
        ),
    ),
    (
        "projects",
        re.compile(
            r"\b(projects?|portfolio|selected works?|recent works?|my works?|works?|case studies|"
            r"things i'?ve built|what i'?ve built|open source|side projects|creations|showcase)\b",
            re.I,
        ),
    ),
    ("about", re.compile(r"\b(about|who am i|who i am|bio|biography|introduction|hello|my story)\b", re.I)),
    ("contact", re.compile(r"\b(contact|get in touch|say hello|reach (me|out)|let'?s talk|hire me)\b", re.I)),
)

# Words that never belong to a person's name; used to reject title fragments.
NON_NAME_WORDS = frozenset(
    """portfolio home welcome software engineer developer designer about resume cv web full stack fullstack
    frontend backend personal website site blog hello hi hey my the projects project contact senior junior lead
    data scientist freelance freelancer studio design digital creative labs lab inc llc ltd agency solutions
    services tech technologies consulting group company team page official and of for in at by to a an is
    programmer architect analyst manager student coder code coding dev devs works work online world app apps
    product ux ui mobile cloud machine learning ai open source index main untitled document new tab loading
    react python java javascript typescript node angular vue php ruby rust swift kotlin flutter android ios
    photography photographer artist writer author consultant founder ceo cto remote based creator maker
    engineering development docs documentation template theme demo example sample your name here lorem ipsum
    not found error page 404 coming soon under construction github pages vercel netlify experience skills
    education services pricing login sign privacy policy terms""".split()
)
NAME_PARTICLES = frozenset({"de", "del", "della", "der", "den", "van", "von", "da", "di", "dos", "la", "le", "bin", "al", "el", "ibn", "y", "e"})
