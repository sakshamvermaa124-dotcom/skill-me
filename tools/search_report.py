"""
Data for the public report "What students search for when they look for a remote internship (2026 data)".

Every number below comes from one Google Search Console export for skill-me-intern.in:
  - search type: Web; dates: 11 Nov – 8 Dec 2026 (28 days)
  - filter: query does NOT contain "skill" (drops brand searches, so ads and word of mouth don't skew it)
  - totals: 3,054 impressions, 108 clicks, 486 distinct searches, 94 countries
Themes were counted with the regexes in THEME_PATTERNS over the export's query rows. Click rates are
computed at build time from clicks / impressions, never typed in. To refresh the report, export the same
view again, recount, update these tables and `updated`.
"""

SLUG = 'remote-internship-search-trends-2026'
PUBLISHED = '2026-12-10'
UPDATED = '2026-12-10'
PERIOD = ('2026-11-11', '2026-12-08')

TOTALS = {'impressions': 3054, 'clicks': 108, 'searches': 486, 'countries': 94, 'days': 28}

# (word students used, regex used to count it, distinct searches, impressions, clicks)
THEME_PATTERNS = {
    'remote': r'remote',
    'with stipend / paid': r'stipend|\bpaid\b',
    'students / college': r'student|college',
    'worldwide / international / global': r'worldwide|international|global',
    'online': r'online',
    'for freshers': r'fresher',
    'work from home': r'work from home|wfh',
    'virtual': r'virtual',
}
WORDS = [
    ('remote', 100, 955, 70),
    ('with stipend / paid', 44, 248, 4),
    ('worldwide / international / global', 15, 160, 31),
    ('students / college', 17, 90, 1),
    ('online', 14, 88, 0),
    ('for freshers', 7, 23, 2),
    ('work from home', 3, 7, 1),
    ('virtual', 2, 6, 0),
]

# Searches that add "worldwide": (search, impressions, clicks, average position)
WORLDWIDE = [
    ('cybersecurity internship remote worldwide', 68, 14, 4.5),
    ('devops internship remote worldwide', 19, 6, 3.6),
    ('ai engineer internship remote worldwide', 19, 2, 4.9),
    ('machine learning internship remote worldwide', 16, 4, 4.2),
    ('ai internship remote worldwide', 14, 4, 5.1),
]

# Stipend searches where the site already ranked on page 1 (search, impressions, clicks, average position)
STIPEND = [
    ('online internship with stipend', 19, 0, 3.7),
    ('remote internship with stipend', 18, 0, 6.2),
    ('remote internships with stipend', 14, 0, 5.1),
    ('data science internship with stipend', 13, 0, 4.9),
    ('online internships for college students with stipend', 12, 0, 5.3),
]

# "What does this title mean?" searches
MEANING_TOTAL = (26, 404, 0)  # distinct searches, impressions, clicks
MEANING = [
    ('sde intern meaning', 117, 3.0),
    ('sde intern full form', 68, 3.5),
    ('what is sde intern', 51, 2.2),
    ('sde intern means', 21, 2.7),
    ('swe intern meaning', 18, 4.9),
]

# (country, impressions, clicks, average position)
COUNTRIES = [
    ('India', 2010, 50, 6.9),
    ('United States', 167, 0, 15.5),
    ('Nigeria', 73, 10, 4.8),
    ('Pakistan', 70, 10, 6.3),
    ('Nepal', 51, 5, 5.1),
    ('South Africa', 45, 1, 7.1),
    ('United Kingdom', 44, 0, 7.9),
    ('Sri Lanka', 36, 0, 6.0),
    ('Indonesia', 35, 2, 7.4),
    ('Germany', 33, 1, 7.4),
    ('Kenya', 32, 2, 7.1),
    ('Bangladesh', 27, 2, 7.9),
    ('Egypt', 23, 4, 5.9),
]

# Search length in words: (bucket, distinct searches, impressions)
LENGTH = [('1–2 words', 151, 1004), ('3 words', 153, 917), ('4 words', 108, 700), ('5–6 words', 54, 192), ('7 or more', 20, 241)]
LONG_OUTLIER = 143  # one 12-word Spring Boot search alone had 143 of the 241 impressions in "7 or more"

# (device, impressions, clicks)
DEVICES = [('Mobile', 1603, 54), ('Desktop', 1440, 54), ('Tablet', 11, 0)]

# Field named in the search: (field, distinct searches, impressions, clicks)
FIELDS = [
    ('AWS / cloud', 35, 599, 5),
    ('SDE / software engineering', 33, 452, 3),
    ('DevOps', 19, 241, 22),
    ('Java / Spring Boot', 13, 195, 2),
    ('QA / software testing', 24, 189, 8),
    ('AI engineer', 16, 167, 10),
    ('Cybersecurity', 17, 147, 17),
    ('Data science', 27, 136, 2),
    ('Web development / React / Node', 20, 95, 1),
    ('Python', 19, 74, 6),
]
