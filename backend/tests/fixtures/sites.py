"""Small fake websites served through httpx.MockTransport in tests."""
import httpx

JANE_HOME = """<!doctype html><html><head>
<title>Jane Doe | Senior Full-Stack Developer</title>
<meta name="description" content="Portfolio of Jane Doe, a full-stack developer based in Austin, TX.">
<script type="application/ld+json">{"@context":"https://schema.org","@type":"Person","name":"Jane Doe"}</script>
</head><body>
<nav><a href="/">Home</a> <a href="/about">About</a> <a href="/projects/">Projects</a>
<a href="/contact">Contact</a> <a href="/blog/how-to-deploy">Blog</a> <a href="/files/jane-doe-resume.pdf">Resume</a></nav>
<header><h1>Hi, I'm Jane Doe</h1>
<p>I'm a Senior Full-Stack Developer based in Austin, TX. I build fast web applications and have
8+ years of experience shipping products. Welcome to my portfolio.</p></header>
<section id="skills"><h2>Skills</h2>
<ul><li>React</li><li>TypeScript</li><li>Python</li><li>Node.js</li><li>PostgreSQL</li><li>Docker</li><li>Go</li></ul></section>
<section><h2>Featured Projects</h2>
<div><h3><a href="https://github.com/janedoe/taskflow">TaskFlow</a></h3><p>A kanban board built with React and FastAPI.</p></div>
<div><h3>PixelPerfect</h3><p>Image optimisation service written in Go.</p><a href="https://pixelperfect.example.org">Live</a></div>
</section>
<section><h2>Experience</h2>
<p>Senior Engineer at Acme Corp, 2020 - present</p><p>Software Engineer at Initech, 2016 - 2020</p></section>
<section><h2>Education</h2><p>B.S. in Computer Science, University of Texas at Austin</p></section>
<footer><a href="https://github.com/janedoe">GitHub</a> <a href="https://www.linkedin.com/in/jane-doe-dev/">LinkedIn</a>
<a href="mailto:hello@janedoe.dev?subject=Hi">Email me</a> <a href="tel:+15125550100">Call</a>
<p>Phone: +1 512 555 0100</p></footer>
</body></html>"""

JANE_ABOUT = """<html><head><title>About - Jane Doe</title></head><body>
<h1>About me</h1><p>I am a developer who loves open source. I studied at the University of Texas.</p>
<p>My toolbox includes React, TypeScript and Kubernetes.</p></body></html>"""

JANE_PROJECTS = """<html><head><title>Projects - Jane Doe</title></head><body><h1>Projects</h1>
<h2>TaskFlow</h2><p>A kanban board.</p><h2>OpenMetrics Exporter</h2><p>Prometheus exporter in Python.</p>
</body></html>"""

JANE_CONTACT = """<html><head><title>Contact - Jane Doe</title></head><body><h1>Contact</h1>
<p>Reach me at hello@janedoe.dev for freelance work.</p></body></html>"""

AGENCY_HOME = """<html><head><title>Acme Digital | Web Development Agency</title></head><body>
<h1>We build websites for growing companies</h1>
<p>We are a team of developers and designers. Our team delivers. Our clients love us. We help brands grow.
We offer web development services. Request a quote today or view our pricing plans. Sign up now.</p>
<h2>Our Services</h2><p>React development, Python consulting.</p>
<a href="/pricing">Pricing</a></body></html>"""

TEMPLATE_HOME = """<html><head><title>John Doe - Portfolio Template</title></head><body>
<h1>Hi, I'm John Doe</h1><p>I'm a Web Developer. Lorem ipsum dolor sit amet, consectetur adipiscing elit.</p>
<h2>About</h2><p>Replace this text with your own bio. Buy this template for $19.</p>
<h2>Projects</h2><h3>Project One</h3><p>Lorem ipsum.</p></body></html>"""

SPA_SHELL = """<html><head><title>Sam Lee</title><script src="/app.js"></script></head>
<body><div id="root"></div></body></html>"""

SPA_RENDERED = """<html><head><title>Sam Lee - Data Scientist</title></head><body><div id="root">
<h1>Sam Lee</h1><p>I'm a Data Scientist based in Toronto, Canada. I work with Python, Pandas and PyTorch.</p>
<h2>Projects</h2><h3>Churn Model</h3><p>Predicting churn.</p></div></body></html>"""

ROBOTS = {
    "janedoe.dev": "User-agent: *\nDisallow: /private/\n",
    "blocked.dev": "User-agent: *\nDisallow: /\n",
}

PAGES: dict[tuple[str, str], tuple[int, str, str]] = {
    ("janedoe.dev", "/"): (200, "text/html", JANE_HOME),
    ("janedoe.dev", "/about"): (200, "text/html", JANE_ABOUT),
    ("janedoe.dev", "/projects"): (200, "text/html", JANE_PROJECTS),
    ("janedoe.dev", "/contact"): (200, "text/html", JANE_CONTACT),
    ("acme.agency", "/"): (200, "text/html", AGENCY_HOME),
    ("template.dev", "/"): (200, "text/html", TEMPLATE_HOME),
    ("samlee.dev", "/"): (200, "text/html", SPA_SHELL),
    ("blocked.dev", "/"): (200, "text/html", JANE_HOME),
    ("walled.dev", "/"): (403, "text/html", "<html><title>Just a moment...</title><body>Verify you are human</body></html>"),
    ("down.dev", "/"): (503, "text/html", "unavailable"),
    ("gone.dev", "/"): (404, "text/html", "not found"),
    ("pdf.dev", "/"): (200, "application/pdf", "%PDF"),
}


class FakeWeb:
    """Records every request so tests can assert on crawl behaviour."""

    def __init__(self):
        self.requests: list[str] = []
        self.flaky_remaining = 0  # number of 503s to serve for flaky.dev before succeeding

    def handler(self, request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        self.requests.append(f"{host}{path}")
        if path == "/robots.txt":
            if host in ROBOTS:
                return httpx.Response(200, text=ROBOTS[host], headers={"content-type": "text/plain"})
            return httpx.Response(404)
        if host == "unreachable.dev":
            raise httpx.ConnectError("connection refused", request=request)
        if host == "redirect.dev":
            return httpx.Response(301, headers={"location": "https://janedoe.dev/"})
        if host == "ssrf.dev":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data"})
        if host == "flaky.dev":
            if self.flaky_remaining > 0:
                self.flaky_remaining -= 1
                return httpx.Response(503)
            return httpx.Response(200, text=JANE_HOME, headers={"content-type": "text/html"})
        key = (host, path.rstrip("/") or "/")
        if key in PAGES:
            status, content_type, body = PAGES[key]
            return httpx.Response(status, text=body, headers={"content-type": content_type})
        return httpx.Response(404, text="not found", headers={"content-type": "text/html"})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
