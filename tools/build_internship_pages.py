"""
Build one landing page per internship track, plus the /internships hub, from the real curriculum.

    python tools/build_internship_pages.py          # (re)write everything
    python tools/build_internship_pages.py --check  # exit 1 if anything is out of date

Source of truth: backend/services/curriculum.json (the same file the student dashboard reads), so a
page can never describe milestones the programme does not have. Re-run after editing the curriculum,
theme.css, internship.css or the TRACKS table below.

Writes:
    internships/index.html            hub listing every track
    internships/<slug>.html           one page per track  ->  /internships/<slug> (vercel cleanUrls)
and refreshes the generated blocks (between BEGIN/END markers) in:
    index.html      the internship cards in the homepage grid
    sitemap.xml     one <url> per page
    llms.txt        link list for AI answer engines
    llms-full.txt   per-track detail for AI answer engines
"""
import hashlib
import html
import json
import os
import re
import sys
from datetime import date

from internship_guides import GUIDES
import search_report as R

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = 'https://www.skill-me-intern.in'
OUT_DIR = os.path.join(ROOT, 'internships')
GUIDE_DIR = os.path.join(ROOT, 'guides')
CURRICULUM = os.path.join(ROOT, 'backend', 'services', 'curriculum.json')

STIPEND = 'up to $100 a month'
# Appended to every track's meta description: "stipend" searches had ~100 impressions and almost no clicks (GSC, Dec 2026).
STIPEND_META = ' Top performers earn up to $100/mo.'
# Same terms as the offer letter and the stipend emails.
STIPEND_TERMS = ('8–10 interns are picked each month from those who complete the internship and hold an issued '
                 'certificate. It is not paid to every intern.')
REVIEWERS = 'Walmart, Google and LinkedIn'

# quiz key (the ?domain= value the homepage cards use), curriculum key, card label, keyword noun
# used in titles/headings, URL slug, tech stack line.
TRACKS = [
    ('webdev', 'web-dev', 'Full Stack Web Development', 'Full Stack Web Development', 'full-stack-web-development', 'HTML5 · CSS3 · JavaScript'),
    ('python', 'python', 'Python Development', 'Python', 'python', 'Python 3 · OOP · APIs'),
    ('react', 'react', 'React Frontend', 'React Frontend', 'react-frontend', 'React 18 · Next.js · TypeScript'),
    ('node', 'node', 'Node.js Backend', 'Node.js Backend', 'nodejs-backend', 'Node · Express · REST APIs'),
    ('ai-engineer', 'ai-engineer', 'AI Engineer', 'AI Engineer', 'ai-engineer', 'LLM APIs · RAG · Agents'),
    ('genai', 'genai', 'Generative AI', 'Generative AI', 'generative-ai', 'LLM APIs · Prompting · RAG'),
    ('ml', 'ml', 'Machine Learning', 'Machine Learning', 'machine-learning', 'PyTorch · Scikit-Learn · Pandas'),
    ('datascience', 'data-science', 'Data Science', 'Data Science', 'data-science', 'Python · SQL · Data Viz'),
    ('sde', 'sde', 'Software Engineering (SDE)', 'Software Engineering (SDE)', 'software-engineering', 'Data Structures · System Design · Testing'),
    ('java', 'java', 'Java Spring Boot', 'Java Spring Boot', 'java-spring-boot', 'Java 17 · Spring Boot · Maven'),
    ('cpp', 'cpp', 'C++ and DSA', 'C++ and DSA', 'cpp-dsa', 'C++20 · DSA · Problem Solving'),
    ('devops', 'devops', 'DevOps / CI-CD', 'DevOps', 'devops', 'Docker · GitHub Actions · CI/CD'),
    ('cloud', 'cloud', 'AWS Cloud', 'AWS Cloud', 'cloud-aws', 'AWS · Serverless · Storage'),
    ('flutter', 'flutter', 'Flutter App Development', 'Flutter App Development', 'flutter-app-development', 'Dart · Flutter · Cross-Platform'),
    ('cyber', 'cyber', 'Cybersecurity', 'Cybersecurity', 'cybersecurity', 'Web Security · Python · OWASP'),
    ('sql', 'sql', 'SQL / Databases', 'SQL and Databases', 'sql-databases', 'SQL · PostgreSQL · Data Modeling'),
    ('uiux', 'uiux', 'UI/UX Design', 'UI/UX Design', 'ui-ux-design', 'Figma · Research · Prototyping'),
    ('ai-pm', 'ai-pm', 'AI Product Management', 'AI Product Management', 'ai-product-management', 'PRDs · AI Evals · Roadmapping'),
    ('fde', 'fde', 'Forward Deployed Engineer', 'Forward Deployed Engineer', 'forward-deployed-engineer', 'API Integration · Client Tools · Docs'),
    ('qa', 'qa', 'Software Testing / QA', 'Software Testing and QA', 'software-testing-qa', 'Test Automation · Selenium · Bug Reports'),
]

# Search Console query targeting (Aug–Nov 2026: queries at positions 4–20 with the most impressions).
# Each entry overrides the default title, meta description, H1 and hero lead (the short answer under the H1),
# and adds FAQ entries that use the searcher's exact wording. {hours} is filled in per track; every answer ends with the stipend line.
SEO = {
    'cloud-aws': dict(
        title='AWS Internship for Students, Remote Worldwide | SkillMe',
        description='Remote AWS internship for students, open worldwide. Build a serverless app on S3, Lambda, API Gateway and DynamoDB.',
        h1='AWS internship: remote, hands-on cloud projects',
        answer="SkillMe's AWS internship is a 4-week remote cloud internship, open worldwide. You build a real serverless "
               'project on AWS with S3, Lambda, API Gateway and DynamoDB, one reviewed milestone a week, about {hours} '
               'hours each.',
        faq=[
            ('What do you do in this AWS internship?',
             'You build one serverless project on AWS: CloudFolio (a portfolio site with a contact form), SnapVault (a photo '
             'gallery on cloud storage) or LinkSnip (a URL shortener). Week 1 sets up a safe AWS account and a static site '
             'on S3; later weeks add Lambda, API Gateway, DynamoDB with least-privilege access, and CloudFront or AWS SAM.'),
            ('Is the AWS internship remote?',
             'Yes. The AWS internship is fully remote and open to students in any country. You work in your own AWS '
             'account at about {hours} hours a week.'),
            ('Is this the Amazon AWS internship?',
             'No. SkillMe is an independent internship programme and is not affiliated with Amazon or Amazon Web Services. '
             'This is a remote AWS internship where you build real projects on AWS yourself; Amazon runs its own hiring at '
             'amazon.jobs.'),
            ('Is this AWS internship online and open to students?',
             'Yes. It is fully online and open to students and recent graduates in any country. You need no prior '
             'internship, and you can do it alongside college at about {hours} hours a week.'),
            ('Do I need AWS experience for this AWS cloud internship?',
             'No. Week 1 starts at beginner level with a safe account setup. A 5-minute screening quiz checks you '
             'have the basics.'),
            ('Do I need a credit card for the AWS internship?',
             'Yes. You work in your own AWS account, and AWS asks for a debit or credit card (or UPI AutoPay in India) '
             'when you sign up, even for the free tier. SkillMe does not provide cloud accounts. Week 1 sets up a budget '
             'alert so you are warned before any charge. If you cannot add a card, choose the DevOps internship, which '
             'uses free tools and needs no card.'),
        ],
        # Shown under the Apply button, before anyone applies (support emails: interns enrolled, then hit the card step).
        notice=('<strong>You\'ll need your own AWS account.</strong> AWS asks for a card (or UPI AutoPay) at '
                'sign-up, even on the free tier. No card? The <a href="/internships/devops">DevOps internship</a> '
                'needs none.'),
    ),
    'devops': dict(
        title='DevOps Internship Remote, Open Worldwide (4 Weeks) | SkillMe',
        description='Remote DevOps internship, open worldwide. Docker, GitHub Actions CI/CD and deployment in 4 reviewed weeks.',
        h1='DevOps internship, remote and open worldwide',
        answer="SkillMe's DevOps internship is remote and open worldwide: 4 weeks, one reviewed milestone a week, about "
               '{hours} hours each. You containerise an app with Docker, add automated tests and CI/CD with GitHub '
               'Actions, and deploy it.',
        faq=[
            ('Is the DevOps internship remote?',
             'Yes. It is a fully remote DevOps internship, open to students in any country, at about {hours} hours a week.'),
            ('What does a remote DevOps intern do here?',
             'You take a small app from code to production: write a Dockerfile, run the app and a database with Docker '
             'Compose, add automated tests and CI with GitHub Actions, then deploy it with health checks. Other projects '
             'cover an Nginx gateway with Terraform, or a scheduled uptime monitor with a public status page.'),
        ]),
    'software-engineering': dict(
        title='SDE Internship: Software Engineer Intern, Remote | SkillMe',
        description='Remote SDE (software engineering) internship, open worldwide. Build a tested backend service with a REST API and CI.',
        h1='SDE internship: a remote software engineering internship',
        answer="SkillMe's SDE internship is a 4-week remote software engineering internship, open worldwide. You "
               'build ShelfSpace, a layered backend service with data structures, a REST API, caching, tests and CI, '
               'one reviewed milestone a week, about {hours} hours each.',
        faq=[
            ('Is this SDE internship remote?',
             'Yes. It is a remote SDE internship open to students in any country, at about {hours} hours a week.'),
            ('Is this a software engineering internship?',
             'Yes. Companies call the same student role an SDE intern, a software engineer intern or a SWE intern. '
             'Here you do that work: design a service, write tests, build a REST API and set up CI.'),
            ('Can freshers apply for this software engineer internship?',
             'Yes. Students and freshers in any country can apply. You need programming basics, which the 5-minute '
             'screening quiz checks; no prior internship is needed.'),
            ('What do you build in this SDE internship?',
             'A backend service over four weeks: a domain model and service layer with unit tests, search and a REST '
             'API, persistence with caching and concurrency safety, then CI, logging and deployment readiness.'),
            ('Do I need DSA for this SDE internship?',
             'You need the basics. The project uses data structures in practice, such as a custom sort for search '
             'ranking, an LRU cache and set-based deduplication, so it strengthens your DSA as you build.'),
        ]),
    'software-testing-qa': dict(
        title='QA Internship, Remote Worldwide: Software Testing | SkillMe',
        description='Remote QA internship, open worldwide. Test plans and bug reports, then UI and API test automation in CI.',
        h1='QA internship, remote: software testing and automation',
        answer="SkillMe's QA internship is remote and open worldwide. Over 4 weeks you test a real public web app: a "
               'test plan, real bug reports, an automated UI test suite and an API test suite running in CI, one '
               'reviewed milestone a week.',
        faq=[
            ('Is the QA internship remote?',
             'Yes. It is a fully remote QA internship, open to students in any country, at about {hours} hours a week.'),
            ('What does a remote QA intern do?',
             'Week 1: write a test plan and run manual tests. Week 2: file bug reports and track regressions. Week 3: '
             'build an automated UI test suite. Week 4: add an API test suite, a coverage report and CI.'),
        ]),
    'java-spring-boot': dict(
        title='Java Internship with Spring Boot, Remote Worldwide | SkillMe',
        description='Remote Java internship, open worldwide. Core Java first, then a Spring Boot REST API with tests and docs.',
        h1='Java internship with Spring Boot, remote',
        answer="SkillMe's Java internship is a 4-week remote internship, open worldwide. Weeks 1 and 2 are core Java: "
               'classes, collections and file storage in a console app. Weeks 3 and 4 turn it into a Spring Boot REST '
               'API with H2, validation, tests and API docs, one reviewed milestone a week.',
        faq=[
            ('Is this a Java internship or a Spring Boot internship?',
             'Both. Weeks 1 and 2 are core Java (classes, ArrayList, Scanner input, file storage) in a console app. '
             'Week 3 moves the same app to Spring Boot, so you finish with a Java REST API.'),
            ('What will I build in this Spring Boot internship?',
             'One of three apps (BankPulse, ShopSphere or TaskForge). Weeks 1 and 2 are core Java with file storage; '
             'week 3 turns it into a Spring Boot REST API with H2; week 4 adds validation, tests and API docs.'),
            ('Do I need Spring Boot experience for the Java Spring Boot internship?',
             'No. You need basic Java. Spring Boot is introduced in week 3, once the core Java version works.'),
        ]),
    'ai-engineer': dict(
        title='AI Engineer Internship, Remote Worldwide (4 Weeks) | SkillMe',
        description='Remote AI engineer internship, open worldwide. Build an LLM agent with tool calling, RAG, evals and guardrails.',
        h1='AI engineer internship, remote and open worldwide',
        answer="SkillMe's AI engineer internship is remote and open worldwide: 4 weeks, one reviewed milestone a week. "
               'You build TicketPilot, a support-ticket agent that calls tools, answers from policy documents with RAG, '
               'and is tested with evals and guardrails.',
        faq=[
            ('Is the AI engineer internship remote?',
             'Yes. It is a remote AI engineer internship open to students in any country, at about {hours} hours a week.'),
            ('What does an AI engineer intern build here?',
             'Week 1: your first tool-calling LLM call. Week 2: a multi-tool triage agent. Week 3: RAG for '
             'policy-grounded replies. Week 4: an API with evals and guardrails.'),
        ]),
    'cybersecurity': dict(
        title='Remote Cybersecurity Internship, Open Worldwide | SkillMe',
        description='Remote cybersecurity internship, open worldwide. Build a Python security tool in 4 reviewed weekly milestones.',
        h1='Remote cybersecurity internship, open worldwide',
        answer="SkillMe's cybersecurity internship is remote and open worldwide: 4 weeks, one reviewed milestone a week, "
               'about {hours} hours each. You build a Python security tool: a password breach checker, a brute-force '
               'login detector or a file integrity monitor.',
        faq=[
            ('Is the cybersecurity internship remote and open worldwide?',
             'Yes. It is a fully remote cybersecurity internship and you can apply from any country.'),
            ('Is this a cybersecurity internship with stipend?',
             'Top performers earn a stipend of {stipend}. ' + STIPEND_TERMS),
        ]),
    'ai-product-management': dict(
        title='AI Product Management Internship, Remote Worldwide | SkillMe',
        description='Remote AI product management internship, open worldwide. PRD, eval spec, prototype and launch plan.',
        h1='AI product management internship, remote',
        answer="SkillMe's AI product management internship is a 4-week remote product management internship, open "
               'worldwide. You take an AI feature from problem framing and competitive analysis to a PRD, an eval spec, '
               'a clickable prototype and a launch plan.',
        faq=[
            ('Is this product management internship remote?',
             'Yes. It is fully remote and open to students in any country, at about {hours} hours a week.'),
            ('Is it a general product management internship or only AI?',
             'The project is an AI feature (SmartRecap, AI meeting notes), so you also write an eval spec. The rest, '
             'from problem framing and PRDs to metrics and launch plans, is core product management work.'),
        ]),
    'data-science': dict(
        title='Remote Data Science Internship, Top-Performer Stipend | SkillMe',
        description='Remote data science internship, open worldwide. Pandas, scikit-learn and a Streamlit dashboard on real data.',
        h1='Remote data science internship with a top-performer stipend',
        answer="SkillMe's data science internship is remote and open worldwide: 4 weeks, one reviewed milestone a week. "
               'You explore a real dataset with Pandas, engineer features, train a scikit-learn model and ship a '
               'Streamlit dashboard.',
        faq=[
            ('Is this a data science internship with stipend?',
             'Top performers earn a stipend of {stipend}. ' + STIPEND_TERMS),
            ('Is the data science internship remote?',
             'Yes. It is a remote data science internship open to students in any country, at about {hours} hours a week.'),
        ]),
    'cpp-dsa': dict(
        title='DSA Internship in C++, Remote Worldwide | SkillMe',
        description='Remote DSA internship in C++, open worldwide. Implement data structures, sorting and recursion in a real project.',
        h1='DSA internship in C++, remote',
        answer="SkillMe's DSA internship is a 4-week remote C++ internship, open worldwide. Instead of isolated "
               'puzzles, you build a C++ command-line project and implement the data structures, sorting, recursion and '
               'indexing it needs yourself.',
        faq=[
            ('What is a DSA internship?',
             'A DSA (data structures and algorithms) internship is one where the core work is choosing and implementing '
             'data structures and algorithms. Here you apply them in one C++ project, such as a record toolkit, a '
             'terminal game or a small in-memory database engine.'),
            ('Is the DSA internship in C++ only?',
             'Yes. All work is in modern C++ (C++20) with the STL.'),
        ]),
    'nodejs-backend': dict(
        title='Node.js Internship, Remote Worldwide (Backend) | SkillMe',
        description='Remote Node.js backend internship, open worldwide. Build a REST API with Express, SQLite and JWT login.',
        h1='Node.js internship: remote backend development',
        answer="SkillMe's Node.js internship is a 4-week remote backend internship, open worldwide. You build a REST "
               'API with Express, add validation and middleware, store data in SQLite and secure it with JWT login, one '
               'reviewed milestone a week.',
        faq=[
            ('Is this Node js internship a backend internship?',
             'Yes. It is backend work: Express APIs, middleware, databases and authentication. One project (ChatPulse) '
             'adds real-time messaging with Socket.IO.'),
            ('Is the Node.js internship remote?',
             'Yes. It is fully remote and open to students in any country, at about {hours} hours a week.'),
            ('Which backend internship should I choose?',
             'SkillMe runs three backend tracks. Choose Node.js if you work in JavaScript, the Java internship with '
             'Spring Boot if you work in Java, or the SDE internship if you want a Python backend service with a '
             'strong focus on data structures and testing.'),
        ]),
    'sql-databases': dict(
        title='SQL Internship, Remote Worldwide: Databases | SkillMe',
        description='Remote SQL internship, open worldwide. Design a database, then write JOINs, CTEs, views and indexes on real data.',
        h1='SQL internship, remote: database design and queries',
        answer="SkillMe's SQL internship is remote and open worldwide: 4 weeks, one reviewed milestone a week. You "
               'design a database, load real data, and write JOINs, CTEs, views and indexes to answer real questions.',
        faq=[
            ('Is the SQL internship remote?',
             'Yes. It is a remote SQL internship open to students in any country, at about {hours} hours a week.'),
            ('Is this a database management internship?',
             'Yes. You design tables and relationships, add views and indexes, and query the data you manage, ending '
             'with an analytics report.'),
        ]),
    'forward-deployed-engineer': dict(
        title='Forward Deployed Engineer Internship (Remote) | SkillMe',
        description='Remote forward deployed engineer internship, open worldwide. Turn a real API into a client tool and hand it off.',
        h1='Forward deployed engineer internship, remote',
        answer='A forward deployed engineer builds software directly for a client: integrating APIs, configuring tools '
               "and supporting the handoff. SkillMe's 4-week remote forward deployed engineer internship, open "
               'worldwide, has you do exactly that for a client project.',
        faq=[
            ('What does a forward deployed engineer intern do?',
             'In this internship: week 1 wraps a third-party API, week 2 builds a config-driven dashboard for a client, '
             'week 3 handles edge cases, support scenarios and logging, and week 4 delivers setup docs, a runbook and a '
             'client handoff.'),
            ('Is this a Google forward deployed engineer intern role?',
             'No. SkillMe is an independent internship programme and is not affiliated with Google or any company that '
             'hires forward deployed engineers. It builds the same skills those roles look for.'),
        ]),
    'full-stack-web-development': dict(
        title='Web Development Internship, Full Stack (Remote) | SkillMe',
        description='Remote web development internship, open worldwide. Build and deploy a site with HTML, CSS, JavaScript and an API.',
        h1='Web development internship: remote, full stack',
        answer="SkillMe's web development internship is a 4-week remote full stack internship, open worldwide. You build "
               'a real website with HTML, CSS and JavaScript, connect live data from an API, and put it on the internet, '
               'one reviewed milestone a week, about {hours} hours each.',
        faq=[
            ('Is the full stack web development internship remote?',
             'Yes. It is a fully remote web development internship open to students in any country, at about {hours} '
             'hours a week.'),
            ('What do you build in this web development internship?',
             'One of three projects: a personal portfolio site, a Kanban task board, or a city weather dashboard using '
             'the Open-Meteo API. Each goes from layout in week 1 to a deployed, responsive site in week 4.'),
            ('Is this web development internship for beginners?',
             'Week 1 starts at beginner level with HTML and CSS. You need the basics, which the 5-minute screening '
             'quiz checks; no prior internship is needed.'),
        ]),
    'python': dict(
        title='Python Internship, Remote Worldwide for Students | SkillMe',
        description='Remote Python internship for students and freshers, open worldwide. Build a tool with SQLite, a web app and tests.',
        h1='Python internship, remote for students and freshers',
        answer="SkillMe's Python internship is a 4-week remote internship for students and freshers, open worldwide. "
               'You build a real Python tool step by step: reading data, classes and modules, saving to SQLite, then '
               'a small web app with tests, one reviewed milestone a week.',
        faq=[
            ('Is the Python internship remote?',
             'Yes. It is a fully remote Python internship open to students in any country, at about {hours} hours a week.'),
            ('Is this a Python internship with stipend for freshers?',
             'Freshers can apply, and top performers earn a stipend of {stipend}. ' + STIPEND_TERMS),
            ('What do you build in this Python internship?',
             'One of three projects: PyAnalytics (spending reports from CSV files), PySentinel (a system and website '
             'monitor) or QuizCraft (a flashcard and quiz app that ends as a Flask web app).'),
        ]),
    'react-frontend': dict(
        title='React Internship, Remote Worldwide (Frontend) | SkillMe',
        description='Remote React internship, open worldwide. Build a React app with components, state, routing and live API data.',
        h1='React internship: remote frontend development',
        answer="SkillMe's React internship is a 4-week remote frontend internship, open worldwide. You build a real "
               'React app with components, state, routing, live API data and Context, one reviewed milestone a week, '
               'about {hours} hours each.',
        faq=[
            ('Is the React internship remote?',
             'Yes. It is a fully remote React frontend internship open to students in any country.'),
            ('What do you build in this React internship?',
             'One of three apps: an online store with a cart and checkout, a TV show browser with a watchlist using the '
             'TVMaze API, or a recipe finder and meal planner using TheMealDB.'),
        ]),
    'generative-ai': dict(
        title='Generative AI Internship, Remote Worldwide | SkillMe',
        description='Remote generative AI internship, open worldwide. Build an LLM app with retrieval over your documents and guardrails.',
        h1='Generative AI internship, remote and open worldwide',
        answer="SkillMe's generative AI internship is remote and open worldwide: 4 weeks, one reviewed milestone a week. "
               'You make your first LLM API call, add prompt templates and memory, answer questions from your own '
               'documents, and ship a Streamlit app with evaluation and guardrails.',
        faq=[
            ('Is the gen AI internship remote?',
             'Yes. It is a fully remote generative AI internship open to students in any country, at about {hours} '
             'hours a week.'),
            ('What does a generative AI intern build here?',
             'One of three LLM apps: StudyBuddy (a study chatbot), DocuMind (question answering over your own PDFs) or '
             'ContentForge (a content generator with structured JSON output).'),
        ]),
    'machine-learning': dict(
        title='Machine Learning Internship, Remote Worldwide | SkillMe',
        description='Remote machine learning internship, open worldwide. Train and compare scikit-learn models, then ship an ML web app.',
        h1='Machine learning internship, remote and open worldwide',
        answer="SkillMe's machine learning internship is remote and open worldwide: 4 weeks, one reviewed milestone a "
               'week. You train a first model with scikit-learn, compare models and evaluate them honestly, then ship '
               'a web app and finish with a neural network or transformer capstone.',
        faq=[
            ('Is the machine learning internship remote?',
             'Yes. It is a remote machine learning internship open to students in any country, at about {hours} hours '
             'a week.'),
            ('What do you build in this machine learning internship?',
             'One of three projects: a handwritten digit recogniser, a review sentiment analyzer, or a house price '
             'predictor, each ending as a web app built with Gradio or Streamlit.'),
        ]),
    'flutter-app-development': dict(
        title='Flutter Internship, Remote Worldwide (Mobile Apps) | SkillMe',
        description='Remote Flutter internship, open worldwide. Build a mobile app with widgets, navigation, local storage and Provider.',
        h1='Flutter internship: remote mobile app development',
        answer="SkillMe's Flutter internship is a 4-week remote app development internship, open worldwide. You build "
               'a real mobile app in Dart and Flutter with widgets, forms, navigation, local storage and Provider, and '
               'finish with a release build, one reviewed milestone a week.',
        faq=[
            ('Is the Flutter internship remote?',
             'Yes. It is a fully remote app development internship open to students in any country, at about {hours} '
             'hours a week.'),
            ('What app do you build in this Flutter internship?',
             'One of three apps: FitPulse (a workout tracker), WalletWave (an expense tracker with budgets and charts) or '
             'RecipeRadar (a recipe finder using a free public API).'),
        ]),
    'ui-ux-design': dict(
        title='UI/UX Design Internship, Remote Worldwide | SkillMe',
        description='Remote UI/UX design internship, open worldwide. User research, wireframes, Figma, usability tests and a case study.',
        h1='UI/UX design internship, remote and open worldwide',
        answer="SkillMe's UI/UX design internship is remote and open worldwide: 4 weeks, one reviewed milestone a week. "
               'You run user research, sketch wireframes, design a high-fidelity UI with a mini design system in Figma, '
               'then prototype, test it with users and write a case study.',
        faq=[
            ('Is the UI UX internship remote?',
             'Yes. It is a fully remote UI/UX design internship open to students in any country, at about {hours} hours '
             'a week.'),
            ('Do I get a portfolio case study from this UX design internship?',
             'Yes. Week 4 ends with a prototype, a usability test and a written case study you can put in your portfolio.'),
        ]),
}

# Title-case words that are names, so they keep their capital when a sentence is folded into another.
PROPER = {
    'Python', 'Java', 'Dart', 'Flutter', 'React', 'Node', 'Express', 'Figma', 'Google', 'Amazon', 'Lambda', 'Docker',
    'Kubernetes', 'Terraform', 'Linux', 'Git', 'Spring', 'Maven', 'Gradle', 'Selenium', 'Playwright', 'Cypress', 'Postman',
    'Pandas', 'Matplotlib', 'Seaborn', 'Streamlit', 'Flask', 'Jupyter', 'Kaggle', 'Gemini', 'Groq', 'Excel', 'Tableau',
    'Firebase', 'Android', 'Chrome', 'Burp', 'Wireshark', 'Nmap', 'Jira', 'Notion', 'Miro', 'LinkedIn', 'English',
}

# Homepage filter category for each track (quiz key -> category id used by the filter chips).
CATEGORY = {
    'webdev': 'fullstack', 'react': 'fullstack', 'node': 'fullstack', 'uiux': 'fullstack',
    'python': 'ai', 'ai-engineer': 'ai', 'genai': 'ai', 'ml': 'ai', 'datascience': 'ai', 'ai-pm': 'ai',
    'cloud': 'mobile', 'flutter': 'mobile',
}
# /internships/ai: compares the AI tracks. slug -> who it suits (shown on the card and in the table).
AI_TRACKS = {
    'ai-engineer': 'You want to build LLM apps that call tools and answer from documents, tested with evals.',
    'generative-ai': 'You are new to LLMs and want to build your first chatbot or document Q&A app.',
    'machine-learning': 'You want to train, compare and evaluate models yourself, then ship them as an app.',
    'data-science': 'You like analysing real data, finding patterns and explaining results with charts.',
    'ai-product-management': 'You want to define and launch AI features without writing production code.',
}
CATEGORY_LABEL = {'fullstack': 'Web & design', 'ai': 'AI, data & Python', 'systems': 'Systems & core', 'mobile': 'Mobile & cloud'}


# ── helpers ──────────────────────────────────────────────────────────────────

def esc(text):
    return html.escape(str(text), quote=True)


def plain(md):
    """Markdown inline -> plain text (for meta tags, JSON-LD and the llms files)."""
    md = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', md)
    md = md.replace('**', '').replace('`', '')
    return re.sub(r'\s+', ' ', md).strip()


def inline(md):
    """Markdown inline -> safe HTML (code, bold; links become their text)."""
    md = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', md)
    out = esc(md)
    out = re.sub(r'`([^`]+)`', r'<code>\1</code>', out)
    out = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', out)
    return out


def section(desc, heading_word):
    """Body of the '### <emoji> <heading>' section of a week description."""
    m = re.search(r'^###[^\n]*' + re.escape(heading_word) + r'[^\n]*\n(.*?)(?=^###|\Z)', desc, re.S | re.M)
    return m.group(1).strip() if m else ''


def week_goal(desc):
    body = section(desc, "This Week's Goal")
    body = body.split('**Level:**')[0]
    body = re.sub(r'This week builds on your Week \d work[^\n.]*\.', '', body)
    return re.sub(r'\s+', ' ', body).strip()


def week_learn(desc):
    return [ln[2:].strip() for ln in section(desc, "What You'll Learn").splitlines() if ln.startswith('- ')]


def week_done(desc):
    """The 'Done When' checklist: what a reviewer checks before approving the milestone."""
    return [ln[6:].strip() for ln in section(desc, 'Done When').splitlines() if ln.startswith('- [ ] ')]


def week_stretch(desc):
    return re.sub(r'\s+', ' ', section(desc, 'Stretch Goal')).strip()


def goal_clause(desc):
    """First sentence of a week goal as a verb phrase that can follow 'you' ('set up...', not 'You will set up...')."""
    text = plain(first_sentence(week_goal(desc)))
    text = re.sub(r"^(You will|You'll|You)\s+", '', text)
    return lower_first(text)


def first_sentence(text):
    return re.split(r'(?<=[.!?])\s', text.strip(), maxsplit=1)[0]


def lower_first(text):
    """Lower-case the first letter unless the first word is an acronym or name (AWS, C++, CloudFolio, Figma's)."""
    word = text.split(' ', 1)[0] if text else ''
    bare = re.sub(r"('s|[^A-Za-z0-9+#.-])+$", '', word)
    if not word or not word[0].isupper() or (len(word) > 1 and not word[1:].islower()) or bare in PROPER:
        return text
    return text[0].lower() + text[1:]


def join_list(items):
    items = list(items)
    return items[0] if len(items) == 1 else ', '.join(items[:-1]) + ' and ' + items[-1]


def highlights(project):
    """Resume-ready lines for a project, one or more per week, without duplicates."""
    seen, out = set(), []
    for n in sorted(project['weeks']):
        for line in project['weeks'][n].get('post_highlights', []):
            if line not in seen:
                seen.add(line)
                out.append(line)
    return out


def asset(name):
    with open(os.path.join(ROOT, name), 'rb') as f:
        return f'/{name}?v={hashlib.sha256(f.read()).hexdigest()[:10]}'


def jsonld(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2).replace('</', '<\\/')


def guide_url(slug):
    return f'{SITE}/guides/{slug}'


def url_for(slug=None):
    return f'{SITE}/internships' + (f'/{slug}' if slug else '')


# ── shared page chrome ───────────────────────────────────────────────────────

THEME_BOOT = """  <script>
    (function () {
      var t;
      try { t = localStorage.getItem('skillme-theme'); } catch (e) {}
      if (t !== 'light' && t !== 'dark') { t = 'light'; }
      document.documentElement.setAttribute('data-theme', t);
      document.documentElement.classList.remove('no-js');
      var tc = document.querySelector('meta[name="theme-color"]');
      if (tc) tc.setAttribute('content', t === 'dark' ? '#09090a' : '#ffffff');
    })();
  </script>"""

ARROW = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14M12 5l7 7-7 7"/></svg>'


def head(title, description, canonical, graph):
    return f"""<!DOCTYPE html>
<!-- Generated by tools/build_internship_pages.py from backend/services/curriculum.json. Do not edit by hand. -->
<html lang="en" data-theme="light" class="no-js">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">

  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <meta name="author" content="SkillMe">
  <meta name="robots" content="index, follow, max-snippet:-1, max-image-preview:large, max-video-preview:-1">
  <meta name="theme-color" content="#ffffff">
  <link rel="canonical" href="{canonical}">

  <meta property="og:type" content="website">
  <meta property="og:site_name" content="SkillMe">
  <meta property="og:url" content="{canonical}">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:image" content="{SITE}/assets/og-image.png">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">

  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:domain" content="skill-me-intern.in">
  <meta name="twitter:title" content="{esc(title)}">
  <meta name="twitter:description" content="{esc(description)}">
  <meta name="twitter:image" content="{SITE}/assets/og-image.png">

  <link rel="icon" href="/favicon.ico" sizes="48x48">
  <link rel="icon" href="/assets/favicon-48.png" type="image/png" sizes="48x48">
  <link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
  <link rel="manifest" href="/site.webmanifest">

{THEME_BOOT}

  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Geist:wght@300..800&family=Geist+Mono:wght@400..600&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="{asset('theme.css')}">
  <link rel="stylesheet" href="{asset('internship.css')}">
  <script src="{asset('theme.js')}" defer></script>
  <script src="{asset('config.js')}" defer></script>
  <script src="{asset('attribution.js')}" defer></script>
  <script defer data-website-id="dfid_iSi0guhrlt5YMqtbnGBQs" data-domain="skill-me-intern.in" src="https://datafa.st/js/script.js"></script>

  <script type="application/ld+json">
{jsonld({'@context': 'https://schema.org', '@graph': graph})}
  </script>
</head>
<body>
  <a class="skip-link" href="#main">Skip to content</a>
  <header class="site-nav" id="site-nav">
    <div class="container">
      <a href="/" class="brand" aria-label="SkillMe home">
        <img src="/assets/logo-96.webp" alt="" width="32" height="32">
        <span>SkillMe</span>
      </a>
      <nav class="nav-links" aria-label="Primary">
        <a href="/#how-it-works">How it works</a>
        <a href="/internships">Internships</a>
        <a href="/#faq">FAQ</a>
        <a href="/verify">Verify</a>
      </nav>
      <div class="nav-actions">
        <button type="button" class="theme-toggle" data-theme-toggle aria-label="Toggle theme">
          <svg class="ti-sun" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>
          <svg class="ti-moon" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>
        </button>
        <a href="/dashboard" class="btn btn-ghost btn-sm nav-hide-sm">Log in</a>
        <a href="/internships" class="btn btn-primary btn-sm nav-hide-sm">Apply now</a>
        <button type="button" class="nav-menu-btn" data-nav-toggle aria-label="Open menu">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h16"/></svg>
        </button>
      </div>
    </div>
  </header>
  <div class="nav-drawer" id="nav-drawer">
    <a href="/#how-it-works">How it works</a>
    <a href="/internships">Internships</a>
    <a href="/#faq">FAQ</a>
    <a href="/verify">Verify a certificate</a>
    <a href="/dashboard">Student login</a>
    <a href="/internships" class="btn btn-primary">Apply now</a>
  </div>
"""


# Footer links worded the way people search, so every page links to every track with its keyword.
FOOTER_LINKS = [
    ('software-engineering', 'SDE internship'), ('ai-engineer', 'AI engineer internship'), ('python', 'Python internship'),
    ('full-stack-web-development', 'Web development internship'), ('ai', 'AI internships'), ('cloud-aws', 'AWS internship'),
    ('data-science', 'Data science internship'), ('react-frontend', 'React internship'),
    ('nodejs-backend', 'Node.js internship'), ('generative-ai', 'Generative AI internship'),
    ('machine-learning', 'Machine learning internship'), ('java-spring-boot', 'Java internship'),
    ('cpp-dsa', 'DSA internship'), ('devops', 'DevOps internship'), ('flutter-app-development', 'Flutter internship'),
    ('cybersecurity', 'Cybersecurity internship'), ('sql-databases', 'SQL internship'),
    ('ui-ux-design', 'UI/UX design internship'), ('ai-product-management', 'AI product management internship'),
    ('forward-deployed-engineer', 'Forward deployed engineer internship'), ('software-testing-qa', 'QA internship'),
]


def footer_popular():
    links = [f'<a href="/internships/{slug}">{esc(label)}</a>' for slug, label in FOOTER_LINKS]
    links += [f'<a href="/guides/{g["slug"]}">{esc(g["h1"].split(":")[0])}</a>' for g in GUIDES]
    return ('      <nav class="footer-popular" aria-label="Popular internships"><h4>Popular internships</h4>'
            f'<div>{"".join(links)}</div></nav>')


FOOTER = """
  <footer class="site-footer">
    <div class="container">
      <div class="footer-grid">
        <div>
          <a href="/" class="brand"><img src="/assets/logo-96.webp" alt="" width="32" height="32"><span>SkillMe</span></a>
          <p class="footer-about">Remote internships with real weekly milestones, human review, verifiable credentials and a stipend of up to $100 a month for top performers.</p>
        </div>
        <div class="footer-col">
          <h4>Program</h4>
          <a href="/#how-it-works">How it works</a>
          <a href="/internships">All internships</a>
          <a href="/internships">Apply now</a>
          <a href="/#faq">FAQ</a>
        </div>
        <div class="footer-col">
          <h4>Students</h4>
          <a href="/dashboard">Student dashboard</a>
          <a href="/verify">Verify a certificate</a>
          <a href="https://www.linkedin.com/company/skill-me-intern/" target="_blank" rel="noopener noreferrer">LinkedIn</a>
          <a href="/contact">Contact us</a>
        </div>
        <div class="footer-col">
          <h4>Legal</h4>
          <a href="/privacy">Privacy policy</a>
          <a href="/terms">Terms of service</a>
          <a href="/refunds">Cancellation &amp; refunds</a>
          <a href="/llms.txt">Agent instructions</a>
        </div>
      </div>
@@POPULAR@@
      <div class="footer-bottom">
        <span>© <span data-year>2026</span> SkillMe · MSME registered · UDYAM-UP-50-0294192</span>
        <span>Remote internships for students worldwide</span>
      </div>
    </div>
  </footer>
</body>
</html>
"""

FOOTER = FOOTER.replace("@@POPULAR@@", footer_popular())

TRUST = """
    <section class="section ip-section" aria-labelledby="trust-title">
      <div class="container">
        <div class="section-head">
          <span class="eyebrow">Is it legit?</span>
          <h2 class="h2" id="trust-title">Check SkillMe yourself before you apply</h2>
        </div>
        <ul class="ip-trust" role="list">
          <li><strong>A registered business.</strong> Registered with the Ministry of MSME, Government of India. Udyam number <span class="mono">UDYAM-UP-50-0294192</span>. <a href="/contact">Business details</a></li>
          <li><strong>Certificates anyone can verify.</strong> Each has a unique ID and QR code that a recruiter can check in seconds. <a href="/verify">Verify a certificate</a></li>
          <li><strong>Interns' work is public.</strong> Every milestone is posted on the intern's own LinkedIn, so you can see real work. <a href="https://www.linkedin.com/company/skill-me-intern/" target="_blank" rel="noopener noreferrer">SkillMe on LinkedIn</a></li>
          <li><strong>Honest about what we promise.</strong> Not everyone is selected. The stipend and job offers, from our hiring partners or at SkillMe, go to top performers only. <a href="/terms">Terms of service</a></li>
          <li><strong>Real people you can reach.</strong> Ask us anything before you apply. <a href="mailto:admin@skill-me-intern.in">admin@skill-me-intern.in</a></li>
        </ul>
      </div>
    </section>
"""

ORG = {'@type': 'EducationalOrganization', '@id': f'{SITE}/#organization', 'name': 'SkillMe', 'url': SITE}
OG_IMAGE = f'{SITE}/assets/og-image.png'


def iso_datetime(d):
    """'2026-12-10' -> '2026-12-10T00:00:00+05:30'. Google wants a full datetime with a timezone
    for Article datePublished/dateModified; a bare date is flagged as invalid."""
    return d if 'T' in d else f'{d}T00:00:00+05:30'


def breadcrumbs(*items):
    return {
        '@type': 'BreadcrumbList',
        'itemListElement': [
            {'@type': 'ListItem', 'position': i, 'name': name, 'item': url}
            for i, (name, url) in enumerate(items, 1)
        ],
    }


# ── track page ───────────────────────────────────────────────────────────────

def track_faq(t, projects):
    noun, tech = t['noun'], t['tech']
    first = projects[0]
    hours = first['weeks']['1']['est_hours']
    if len(projects) == 1:
        build = (f"You build {plain(first['project_name'])}. {plain(first['tagline'])} "
                 "It is one project built up over four weekly milestones, so each week adds to the last.")
    else:
        names = ', '.join(plain(p['project_name']) for p in projects[:-1]) + f" or {plain(projects[-1]['project_name'])}"
        build = (f"You are assigned one of {len(projects)} projects: {names}. Each is a single project built up over "
                 "four weekly milestones, so each week adds to the last.")
    weeks = first['weeks']
    skills = ' '.join(
        f"Week {n}: {'; '.join(lower_first(plain(x)) for x in week_learn(weeks[n]['description'])[:2])}."
        for n in sorted(weeks) if week_learn(weeks[n]['description']))
    done1 = week_done(weeks['1']['description'])
    resume = highlights(first)
    faq = [
        (f'What will I build in the {noun} internship?', build),
        (f'What skills will I learn in the {noun} internship?',
         f'The {noun} internship works with {join_list(tech.split(" · "))}. {skills}'),
        (f'Do I need experience to apply for the {noun} internship?',
         f'You need the basics of {join_list(tech.split(" · "))}, not prior internship experience. Week 1 starts at '
         f'{weeks["1"]["difficulty"].lower()} level, where you {goal_clause(weeks["1"]["description"])} '
         f'Week 4 reaches {weeks["4"]["difficulty"].lower()} level. A short screening quiz (8 questions, about 5 minutes) '
         'checks you are ready to start.'),
        (f'How is each {noun} milestone reviewed?',
         'Every week has a checklist, and a milestone is approved only when it meets all of it. For week 1 of '
         f'{plain(first["project_name"])}, that means: {"; ".join(lower_first(plain(x)) for x in done1)}. '
         f'Reviewers include engineers who work at {REVIEWERS}, and work that misses the bar comes back with notes.'),
    ]
    if resume:
        faq.append((f'What can I put on my resume after the {noun} internship?',
                    'Each approved milestone gives you a line you can back up with a public LinkedIn post: '
                    + '; '.join(plain(x) for x in resume) + '.'))
    if len(projects) > 1:
        faq.append((f'What are the other projects in the {noun} internship?',
                    ' '.join(f"{plain(p['project_name'])}: {plain(p['tagline'])}" for p in projects[1:])
                    + ' Every project follows the same four-week shape, with one reviewed milestone a week.'))
    faq += [
        (f'Is the {noun} internship paid? Is there a stipend?',
         f'Top performers earn a stipend of {STIPEND}. It is performance-based: {STIPEND_TERMS}'),
        ('How much time does it take?',
         f'4 weeks, one milestone a week, each planned for about {hours} hours. It is fully remote and open worldwide, '
         'so you work around college or a job.'),
    ]
    seo = SEO.get(t['slug'])
    if seo:
        faq = [(q, fill(a, t, projects)) for q, a in seo['faq']] + faq
    return faq


def fill(text, t, projects):
    return text.format(hours=projects[0]['weeks']['1']['est_hours'].replace('-', '–'), stipend=STIPEND)


def render_track(t, projects, all_tracks):
    noun, label, slug, tech = t['noun'], t['label'], t['slug'], t['tech']
    canonical = url_for(slug)
    first = projects[0]
    apply_url = f"/quiz?domain={t['quiz']}"
    title = f'{noun} Remote Internship, Stipend for Top Performers | SkillMe'
    description = (f"4-week remote {noun} internship, open worldwide. Top performers earn a stipend of {STIPEND}. "
                   f"Work reviewed by engineers who work at {REVIEWERS}.")
    h1 = f'{noun} remote internship with stipend'
    lead = (f'A 4-week remote {esc(noun)} internship with one reviewed milestone a week. Top performers earn a stipend '
            f'of {STIPEND}, and your work is reviewed by engineers who work at {REVIEWERS}.')
    seo = SEO.get(slug)
    if seo:
        title, description, h1 = seo['title'], seo['description'] + STIPEND_META, seo['h1']
        assert len(description) <= 155, f'{slug}: meta description is {len(description)} chars (max 155)'
        lead = esc(fill(seo['answer'], t, projects) + f' Top performers earn a stipend of {STIPEND}.')
    faq = track_faq(t, projects)
    notice = (f'\n        <p class="ip-notice" role="note">{seo["notice"]}</p>'
              if seo and seo.get('notice') else '')

    graph = [
        breadcrumbs(('SkillMe', SITE + '/'), ('Internships', url_for()), (f'{noun} internship', canonical)),
        {
            '@type': 'EducationalOccupationalProgram',
            '@id': canonical + '#program',
            'name': f'SkillMe {noun} Remote Internship',
            'url': canonical,
            'description': description,
            'provider': ORG,
            'timeToComplete': 'P4W',
            'educationalProgramMode': 'online',
            'programType': 'Internship',
            'educationalCredentialAwarded': 'Verified Certificate of Completion and Letter of Recommendation (LOR)',
            'hasCourse': [
                {'@type': 'Course', 'name': f"Week {n}: {plain(first['weeks'][n]['title'])}",
                 'description': plain(week_goal(first['weeks'][n]['description']))[:300],
                 'provider': ORG}
                for n in sorted(first['weeks'])
            ],
        },
        {
            '@type': 'FAQPage',
            '@id': canonical + '#faq',
            'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faq],
        },
    ]

    p = [head(title, description, canonical, graph)]
    chips = ''.join(f'<li>{esc(x)}</li>' for x in tech.split(' · '))
    if len(projects) == 1:
        summary_build = f"you build <strong>{inline(first['project_name'])}</strong>"
    else:
        summary_build = f"you build one of {len(projects)} projects, such as <strong>{inline(first['project_name'])}</strong>"
    wk = first['weeks']
    summary_arc = (f"In week 1 you {inline(goal_clause(wk['1']['description']))} "
                   f"By week 4 you {inline(goal_clause(wk['4']['description']))}")

    p.append(f"""
  <main id="main">
    <section class="ip-hero">
      <div class="container">
        <nav class="ip-crumbs" aria-label="Breadcrumb"><a href="/">SkillMe</a><span aria-hidden="true">/</span><a href="/internships">Internships</a><span aria-hidden="true">/</span><span aria-current="page">{esc(noun)}</span></nav>
        <span class="eyebrow">Remote internship · 4 weeks · open worldwide</span>
        <h1 class="h1 ip-title">{esc(h1)}</h1>
        <p class="lead ip-lead">{lead}</p>
        <ul class="ip-chips" role="list" aria-label="Tech stack">{chips}</ul>
        <div class="ip-actions">
          <a href="{apply_url}" class="btn btn-primary btn-lg">Apply for this internship {ARROW}</a>
          <a href="#weeks" class="btn btn-secondary btn-lg">See the 4 weeks</a>
        </div>{notice}
        <ul class="ip-facts" role="list" aria-label="Internship at a glance">
          <li><span class="ip-fact-value mono">4 weeks</span><span class="ip-fact-label">one milestone a week</span></li>
          <li><span class="ip-fact-value mono">{esc(first['weeks']['1']['est_hours'])} hrs</span><span class="ip-fact-label">per weekly milestone</span></li>
          <li><span class="ip-fact-value mono">Remote</span><span class="ip-fact-label">apply from any country</span></li>
          <li><span class="ip-fact-value mono">Up to $100</span><span class="ip-fact-label">a month, for top performers</span></li>
        </ul>
      </div>
    </section>

    <section class="section section-soft ip-section" aria-labelledby="summary-title">
      <div class="container ip-narrow">
        <h2 class="h2" id="summary-title">The {esc(noun)} internship in short</h2>
        <p class="ip-answer">In the SkillMe {esc(noun)} internship {summary_build}, a project where you {inline(lower_first(first['tagline']))} {summary_arc} Each milestone is posted on LinkedIn and checked against that week's checklist before it counts. Top performers earn a stipend of {STIPEND}.</p>
      </div>
    </section>

    <section class="section ip-section" aria-labelledby="project-title">
      <div class="container">
        <div class="section-head">
          <span class="eyebrow">What you build</span>
          <h2 class="h2" id="project-title">{'One real project, built over four weeks' if len(projects) == 1 else f'One of {len(projects)} real projects, built over four weeks'}</h2>
          <p class="lead">{'Every intern on this track builds the same project, milestone by milestone.' if len(projects) == 1 else 'You are assigned one of these projects when you start, and build it milestone by milestone.'}</p>
        </div>
        <div class="ip-projects">""")
    for proj in projects:
        weeks = ''.join(f"<li><span class=\"mono\">W{n}</span>{inline(proj['weeks'][n]['title'])}</li>" for n in sorted(proj['weeks']))
        p.append(f"""
          <article class="card card-pad ip-project">
            <h3 class="h3">{inline(proj['project_name'])}</h3>
            <p>{inline(proj['tagline'])}</p>
            <ol class="ip-project-weeks" role="list">{weeks}</ol>
          </article>""")
    p.append(f"""
        </div>
      </div>
    </section>

    <section class="section section-soft ip-section" id="weeks" aria-labelledby="weeks-title">
      <div class="container">
        <div class="section-head">
          <span class="eyebrow">Week by week</span>
          <h2 class="h2" id="weeks-title">What each week of the {esc(noun)} internship covers</h2>
          <p class="lead">{'The four milestones of ' if len(projects) == 1 else 'Shown for '}{inline(first['project_name'])}{'.' if len(projects) == 1 else '. The other projects follow the same four-week shape.'}</p>
        </div>
        <ol class="ip-weeks" role="list">""")
    for n in sorted(first['weeks']):
        w = first['weeks'][n]
        learn = ''.join(f'<li>{inline(x)}</li>' for x in week_learn(w['description']))
        deliver = ''.join(f'<li>{inline(x)}</li>' for x in w['deliverables'])
        done = ''.join(f'<li>{inline(x)}</li>' for x in week_done(w['description']))
        stretch = week_stretch(w['description'])
        extra = ''
        if done:
            extra += f'\n            <details class="ip-week-done"><summary>How week {n} is reviewed</summary><ul>{done}</ul></details>'
        if stretch:
            extra += f'\n            <p class="ip-week-stretch"><strong>Stretch goal:</strong> {inline(stretch)}</p>'
        p.append(f"""
          <li class="card ip-week">
            <div class="ip-week-head">
              <span class="ip-week-num mono">Week {n} of 4</span>
              <h3 class="h3">{inline(w['title'])}</h3>
              <div class="ip-week-meta"><span class="badge">{esc(w['difficulty'])}</span><span class="badge">{esc(w['est_hours'])} hours</span></div>
            </div>
            <p class="ip-week-goal">{inline(week_goal(w['description']))}</p>
            <div class="ip-week-cols">
              <div><h4>What you learn</h4><ul>{learn}</ul></div>
              <div><h4>What you submit</h4><ul>{deliver}</ul></div>
            </div>{extra}
          </li>""")
    tech_list = join_list(tech.split(' · '))
    fit = [
        f"<li><strong>You know the basics of {esc(tech_list)}</strong> and want a real project to show for it, not more tutorials.</li>",
        f"<li><strong>You can start at {esc(wk['1']['difficulty'].lower())} level.</strong> Week 1: {inline(first_sentence(week_goal(wk['1']['description'])))}</li>",
        f"<li><strong>You want to reach {esc(wk['4']['difficulty'].lower())} level in four weeks.</strong> Week 4: {inline(first_sentence(week_goal(wk['4']['description'])))}</li>",
        f"<li><strong>You can give it about {esc(wk['1']['est_hours'])} hours a week</strong> around college or a job, from any country.</li>",
    ]
    resume = highlights(first)
    resume_html = ''
    if resume:
        resume_html = f"""
          <div class="card card-pad">
            <h3 class="h3">What you can put on your resume</h3>
            <p class="ip-outcome-sub">{'From ' + inline(first['project_name']) + '. ' if len(projects) > 1 else ''}Each line is backed by a public LinkedIn post and a reviewed submission.</p>
            <ul class="ip-outcome-list">{''.join(f'<li>{inline(x)}</li>' for x in resume)}</ul>
          </div>"""
    p.append(f"""
        </ol>
      </div>
    </section>

    <section class="section ip-section" aria-labelledby="fit-title">
      <div class="container">
        <div class="section-head">
          <span class="eyebrow">Is it for you?</span>
          <h2 class="h2" id="fit-title">Who the {esc(noun)} internship is for, and what you leave with</h2>
        </div>
        <div class="ip-outcomes">
          <div class="card card-pad">
            <h3 class="h3">This internship fits you if</h3>
            <ul class="ip-outcome-list">{''.join(fit)}</ul>
          </div>{resume_html}
        </div>
        <ul class="ip-included" role="list" aria-label="Included with every internship">
          <li><strong>Stipend</strong> of {STIPEND} for top performers</li>
          <li><strong>Offer letter</strong> when you are selected</li>
          <li><strong>QR-verified certificate</strong> and LOR after 3 of 4 approved milestones</li>
          <li><strong>Portfolio page</strong> with every approved milestone</li>
          <li><strong>Referrals</strong> to hiring partners for top performers</li>
        </ul>
        <p class="ip-note">Reviewers include engineers who work at {REVIEWERS}, taking part in a personal capacity. Company names belong to their owners and do not imply a partnership or endorsement.</p>
      </div>
    </section>

    <section class="section section-soft ip-section" aria-labelledby="apply-title">
      <div class="container ip-narrow">
        <h2 class="h2" id="apply-title">How to apply</h2>
        <ol class="ip-steps">
          <li><strong>Take the 5-minute quiz.</strong> Eight questions on the basics of {esc(tech.replace(' · ', ', '))}.</li>
          <li><strong>Tell us why you want in.</strong> A person reads every application. Anyone can apply, but selection is competitive.</li>
          <li><strong>Get shortlisted.</strong> If you are selected you hear back within 48 hours and receive your offer letter.</li>
          <li><strong>Build and submit weekly.</strong> One milestone a week for four weeks, each one reviewed.</li>
        </ol>
        <a href="{apply_url}" class="btn btn-primary btn-lg">Apply for the {esc(noun)} internship {ARROW}</a>
      </div>
    </section>

    <!--TRUST-->
    <section class="section section-soft ip-section" aria-labelledby="faq-title">
      <div class="container ip-narrow">
        <h2 class="h2" id="faq-title">{esc(noun)} internship: questions and answers</h2>
        <div class="accordion ip-faq">""")
    for i, (q, a) in enumerate(faq):
        p.append(f"""
          <details{' open' if i == 0 else ''}>
            <summary>{esc(q)}</summary>
            <div class="acc-body"><p>{esc(a)}</p></div>
          </details>""")
    # Closest tracks first (same homepage category), so the links are relevant rather than the same list on every page.
    cat = CATEGORY.get(t['quiz'], 'systems')
    rest = [o for o in all_tracks if o['slug'] != slug]
    related = ([o for o in rest if CATEGORY.get(o['quiz'], 'systems') == cat] + [o for o in rest if CATEGORY.get(o['quiz'], 'systems') != cat])[:6]
    others = ''.join(f'<li><a href="/internships/{o["slug"]}">{esc(o["noun"])} internship</a></li>' for o in related)
    guide_link = ''.join(
        f'\n        <p class="ip-guide"><span class="eyebrow">Guide</span> <a href="/guides/{g["slug"]}">{esc(g["h1"])}</a></p>'
        for g in GUIDES if g['track'] == slug)
    if slug in AI_TRACKS:
        guide_link += (f'\n        <p class="ip-guide"><span class="eyebrow">Compare</span> '
                       f'<a href="/internships/ai">All {len(AI_TRACKS)} AI internships compared</a></p>')
    p.append(f"""
        </div>
      </div>
    </section>

    <section class="section ip-section" aria-labelledby="more-title">
      <div class="container">
        <h2 class="h2" id="more-title">Related remote internships</h2>{guide_link}
        <ul class="ip-links" role="list">{others}</ul>
        <p class="ip-more"><a href="/internships" class="btn-link">See all {len(all_tracks)} internships &rarr;</a></p>
      </div>
    </section>
  </main>
""")
    p.append(FOOTER)
    return ''.join(p).replace('    <!--TRUST-->\n', TRUST.lstrip('\n'))


# ── hub page ─────────────────────────────────────────────────────────────────

CATEGORY_ORDER = ['fullstack', 'ai', 'systems', 'mobile']
CATEGORY_BLURB = {
    'fullstack': 'Build what people see and use: websites, interfaces, APIs and product design.',
    'ai': 'Work with data, models and LLMs, from analysis to agents.',
    'systems': 'The engineering core: languages, algorithms, databases, testing, security and delivery.',
    'mobile': 'Ship apps to phones and services to the cloud.',
}

HUB_SCRIPT = """
  <script>
    // Category filter + search for the internship list. Without JS every internship is simply shown.
    (function () {
      var chips = document.querySelectorAll('.ih-chip');
      var groups = document.querySelectorAll('.ih-group');
      var cards = document.querySelectorAll('.ih-card');
      var search = document.getElementById('ih-search');
      var empty = document.getElementById('ih-empty');
      var count = document.getElementById('ih-count');
      var cat = 'all', q = '';
      function update() {
        var shown = 0;
        groups.forEach(function (g) {
          var inCat = cat === 'all' || g.getAttribute('data-category') === cat;
          var any = false;
          g.querySelectorAll('.ih-card').forEach(function (c) {
            var ok = inCat && (!q || c.getAttribute('data-search').indexOf(q) !== -1);
            c.hidden = !ok;
            if (ok) { any = true; shown++; }
          });
          g.hidden = !any;
        });
        empty.hidden = shown > 0;
        count.textContent = shown + (shown === 1 ? ' internship' : ' internships');
      }
      chips.forEach(function (chip) {
        chip.addEventListener('click', function () {
          chips.forEach(function (c) { c.setAttribute('aria-pressed', 'false'); });
          chip.setAttribute('aria-pressed', 'true');
          cat = chip.getAttribute('data-category');
          update();
        });
      });
      search.addEventListener('input', function () { q = search.value.trim().toLowerCase(); update(); });
      document.getElementById('ih-reset').addEventListener('click', function () {
        search.value = ''; q = ''; chips[0].click(); search.focus();
      });
      document.querySelector('.ih-toolbar').hidden = false;
      update();
    })();
  </script>
"""


def render_hub(tracks, curriculum):
    canonical = url_for()
    title = 'Remote Internships with Stipend for Top Performers | SkillMe'
    description = (f'{len(tracks)} remote internships for students worldwide, from AI to AWS. 4 weeks, one reviewed '
                   f'milestone a week, and a stipend of {STIPEND} for top performers.')
    # Questions in the wording people search with (GSC, Dec 2026: "remote internship with stipend",
    # "online internships for college students with stipend", and clicks from Nigeria, Pakistan, Nepal and beyond).
    faq = [
        ('Are these remote internships with stipend?',
         f'Yes, for top performers: they earn a stipend of {STIPEND}. {STIPEND_TERMS} Every selected intern '
         'gets an offer letter, reviewed weekly milestones and a public portfolio.'),
        ('Are these online internships for college students?',
         'Yes. Every internship is fully online, so you can do it alongside college. It is open to college students, '
         'freshers and recent graduates, and you need no prior internship.'),
        ('Can international students apply, or only students in India?',
         'Students from any country can apply. Everything happens online and in English: you build each milestone, '
         'share it as a LinkedIn post and submit the link, wherever you live.'),
        ('How long are the internships, and how much time do they take?',
         'Each internship lasts 4 weeks, with one project milestone a week. You work at your own pace within those '
         '4 weeks, and each internship page shows its expected hours per week.'),
        ('How do I apply for a SkillMe internship?',
         'Choose an internship above and take its 5-minute screening quiz. A person reads every application, and '
         'shortlisted applicants hear back within 48 hours with an offer letter.'),
        ('Can I do more than one internship?',
         'Yes. Each internship is independent, with its own project, timeline and certificate, so you can do two or '
         'more to build a broader portfolio.'),
    ]
    graph = [
        breadcrumbs(('SkillMe', SITE + '/'), ('Internships', canonical)),
        {
            '@type': 'FAQPage',
            '@id': canonical + '#faq',
            'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}}
                           for q, a in faq],
        },
        {
            '@type': 'ItemList',
            '@id': canonical + '#list',
            'name': 'SkillMe remote internships',
            'numberOfItems': len(tracks),
            'itemListElement': [
                {'@type': 'ListItem', 'position': i, 'name': f"{t['noun']} remote internship", 'url': url_for(t['slug'])}
                for i, t in enumerate(tracks, 1)
            ],
        },
    ]
    HUB_GUIDES = '' if not GUIDES else (
        '\n    <section class="section ip-section" aria-labelledby="guides-title">\n      <div class="container">\n'
        '        <h2 class="h2" id="guides-title">Internship guides</h2>\n        <ul class="ip-links" role="list">'
        + ''.join(f'<li><a href="/guides/{g["slug"]}">{esc(g["h1"])}</a></li>' for g in GUIDES)
        + f'<li><a href="/reports/{R.SLUG}">Search data: {esc(REPORT_H1[0].lower() + REPORT_H1[1:])}</a></li>'
        + '</ul>\n      </div>\n    </section>\n')
    by_cat = {c: [t for t in tracks if CATEGORY.get(t['quiz'], 'systems') == c] for c in CATEGORY_ORDER}
    chips = f'<button type="button" class="chip ih-chip" data-category="all" aria-pressed="true">All <span class="ih-chip-n mono">{len(tracks)}</span></button>'
    chips += ''.join(
        f'<button type="button" class="chip ih-chip" data-category="{c}" aria-pressed="false"><span class="ih-dot" data-cat="{c}" aria-hidden="true"></span>'
        f'{esc(CATEGORY_LABEL[c])} <span class="ih-chip-n mono">{len(by_cat[c])}</span></button>'
        for c in CATEGORY_ORDER)

    p = [head(title, description, canonical, graph)]
    p.append(f"""
  <main id="main">
    <section class="ip-hero ih-hero">
      <div class="container">
        <nav class="ip-crumbs" aria-label="Breadcrumb"><a href="/">SkillMe</a><span aria-hidden="true">/</span><span aria-current="page">Internships</span></nav>
        <span class="eyebrow">{len(tracks)} internships · 4 weeks each · open worldwide</span>
        <h1 class="h1 ip-title">Remote internships with a stipend, open worldwide</h1>
        <p class="lead ip-lead">Remote internships with a stipend of {STIPEND} for top performers. Pick one below, take a 5-minute quiz, and a person reads your application.</p>
        <ol class="ih-steps" role="list">
          <li><span class="ih-step-n mono">1</span><span><strong>Choose an internship</strong>Each one has its own real project</span></li>
          <li><span class="ih-step-n mono">2</span><span><strong>Take the 5-minute quiz</strong>Eight questions on the basics</span></li>
          <li><span class="ih-step-n mono">3</span><span><strong>Hear back in 48 hours</strong>Shortlisted applicants get an offer letter</span></li>
        </ol>
      </div>
    </section>

    <section class="section section-soft ip-section ih-list" aria-labelledby="all-title">
      <div class="container">
        <h2 class="sr-only" id="all-title">All internships</h2>
        <div class="ih-toolbar" hidden>
          <div class="ih-chips" role="group" aria-label="Filter internships by category">{chips}</div>
          <div class="ih-search">
            <label for="ih-search" class="sr-only">Search internships</label>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
            <input type="search" class="input" id="ih-search" placeholder="Search, e.g. React, AWS, AI" autocomplete="off">
          </div>
        </div>
        <p class="sr-only" id="ih-count" aria-live="polite"></p>
        <p class="ih-empty" id="ih-empty" hidden>No internship matches that. <button type="button" class="btn-link" id="ih-reset">Clear filters</button></p>
""")
    for c in CATEGORY_ORDER:
        p.append(f"""
        <section class="ih-group" data-category="{c}" aria-labelledby="ih-{c}">
          <div class="ih-group-head">
            <h3 class="h3" id="ih-{c}"><span class="ih-dot" data-cat="{c}" aria-hidden="true"></span>{esc(CATEGORY_LABEL[c])}</h3>
            <p>{esc(CATEGORY_BLURB[c])}{' <a href="/internships/ai" class="btn-link">Compare the AI internships &rarr;</a>' if c == 'ai' else ''}</p>
          </div>
          <div class="ih-grid">""")
        for t in by_cat[c]:
            projects = curriculum[t['cur']]
            first = projects[0]
            more = f' <span class="ih-more">+{len(projects) - 1} more</span>' if len(projects) > 1 else ''
            tech = ''.join(f'<li>{esc(x)}</li>' for x in t['tech'].split(' · '))
            search = ' '.join([t['label'], t['noun'], t['tech'], CATEGORY_LABEL[c]] + [plain(x['project_name']) for x in projects]).lower()
            p.append(f"""
            <article class="card ih-card" data-search="{esc(search)}">
              <h4 class="ih-card-title"><a href="/internships/{t['slug']}">{esc(t['label'])}</a></h4>
              <p class="ih-build"><span class="ih-label mono">You build</span>{inline(first['project_name'])}{more}</p>
              <p class="ih-tagline">{inline(first_sentence(first['tagline']))}</p>
              <ul class="ih-tech" role="list" aria-label="Tech stack">{tech}</ul>
              <ul class="ih-meta" role="list">
                <li>4 weeks</li><li>{esc(first['weeks']['1']['est_hours'])} hrs/week</li><li>Starts at {esc(first['weeks']['1']['difficulty'].lower())}</li>
              </ul>
              <div class="ih-actions">
                <a href="/quiz?domain={t['quiz']}" class="btn btn-primary" aria-label="Apply for the {esc(t['noun'])} internship">Apply {ARROW}</a>
                <a href="/internships/{t['slug']}" class="btn btn-ghost" aria-label="View details of the {esc(t['noun'])} internship">View details</a>
              </div>
            </article>""")
        p.append("""
          </div>
        </section>""")
    p.append("""
        <p class="ip-note">Reviewers take part in a personal capacity. Company names belong to their owners and do not imply a partnership or endorsement.</p>
      </div>
    </section>
""" + HUB_GUIDES)
    p.append("""
    <section class="section section-soft ip-section" aria-labelledby="faq-title">
      <div class="container ip-narrow">
        <h2 class="h2" id="faq-title">Remote internships: questions and answers</h2>
        <div class="accordion ip-faq">""")
    for i, (q, a) in enumerate(faq):
        p.append(f"""
          <details{' open' if i == 0 else ''}>
            <summary>{esc(q)}</summary>
            <div class="acc-body"><p>{esc(a)}</p></div>
          </details>""")
    p.append("""
        </div>
      </div>
    </section>
""" + TRUST + """  </main>
""" + HUB_SCRIPT)
    p.append(FOOTER)
    return ''.join(p)


# ── AI internships comparison page (/internships/ai) ─────────────────────────

def render_ai(tracks, curriculum):
    canonical = url_for('ai')
    ai = [t for t in tracks if t['slug'] in AI_TRACKS]
    hours = curriculum[ai[0]['cur']][0]['weeks']['1']['est_hours'].replace('-', '–')
    names = join_list([t['noun'] for t in ai])
    title = 'AI Internships (Remote): Compare 5 Tracks | SkillMe'
    description = (f'{len(ai)} remote AI internships, open worldwide: AI engineer, generative AI, machine learning, '
                   'data science and AI product management. Compare and choose.')
    answer = (f'SkillMe runs {len(ai)} remote AI internships, each 4 weeks with one reviewed milestone a week: '
              f'{names}. Choose by what you want to do: build LLM apps, train models, analyse data, or define AI '
              f'products. Top performers earn a stipend of {STIPEND}.')
    faq = [
        ('Which AI internship is best for beginners?',
         'All five start at beginner level in week 1. If you are new to AI, Generative AI starts with your first LLM '
         'API call, and Data Science starts with exploring a dataset in pandas.'),
        ('Is there an AI internship without coding?',
         'Yes. AI Product Management needs no code: you write a PRD and an eval spec, build a clickable prototype and '
         'plan the launch of an AI feature.'),
        ('Do I need maths for an AI internship?',
         'Machine Learning and Data Science use basic statistics and model evaluation. AI Engineer and Generative AI '
         'focus on building with LLM APIs and need very little maths.'),
        ('What is the difference between the AI Engineer and Generative AI internships?',
         'Generative AI is the gentler start: prompts, conversation memory, answering from your own documents and a '
         'Streamlit app. AI Engineer goes further into engineering: an agent that calls tools, uses RAG, and is '
         'tested with evals and guardrails behind an API.'),
        ('Are these AI internships remote?',
         f'Yes. All of them are fully remote and open to students in any country, at about {hours} hours a week.'),
        ('Is there an AI internship with stipend?',
         f'Top performers in every AI track earn a stipend of {STIPEND}. {STIPEND_TERMS}'),
    ]
    graph = [
        breadcrumbs(('SkillMe', SITE + '/'), ('Internships', url_for()), ('AI internships', canonical)),
        {
            '@type': 'ItemList',
            '@id': canonical + '#list',
            'name': 'SkillMe remote AI internships',
            'numberOfItems': len(ai),
            'itemListElement': [{'@type': 'ListItem', 'position': i, 'name': f"{t['noun']} internship",
                                 'url': url_for(t['slug'])} for i, t in enumerate(ai, 1)],
        },
        {
            '@type': 'FAQPage',
            '@id': canonical + '#faq',
            'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}}
                           for q, a in faq],
        },
    ]
    p = [head(title, description, canonical, graph)]
    p.append(f"""
  <main id="main">
    <section class="ip-hero">
      <div class="container">
        <nav class="ip-crumbs" aria-label="Breadcrumb"><a href="/">SkillMe</a><span aria-hidden="true">/</span><a href="/internships">Internships</a><span aria-hidden="true">/</span><span aria-current="page">AI</span></nav>
        <span class="eyebrow">{len(ai)} AI internships · 4 weeks each · open worldwide</span>
        <h1 class="h1 ip-title">AI internships: remote, and which one to choose</h1>
        <p class="lead ip-lead">{esc(answer)}</p>
      </div>
    </section>

    <section class="section section-soft ip-section" aria-labelledby="compare-title">
      <div class="container">
        <h2 class="h2" id="compare-title">Compare the {len(ai)} AI internships</h2>
        <div class="ih-grid" style="margin-top:24px">""")
    for t in ai:
        projects = curriculum[t['cur']]
        first = projects[0]
        more = f' <span class="ih-more">+{len(projects) - 1} more</span>' if len(projects) > 1 else ''
        tech = ''.join(f'<li>{esc(x)}</li>' for x in t['tech'].split(' · '))
        p.append(f"""
          <article class="card ih-card">
            <h3 class="ih-card-title"><a href="/internships/{t['slug']}">{esc(t['noun'])} internship</a></h3>
            <p class="ih-build"><span class="ih-label mono">You build</span>{inline(first['project_name'])}{more}</p>
            <p class="ih-tagline"><strong>Best if:</strong> {esc(AI_TRACKS[t['slug']])}</p>
            <ul class="ih-tech" role="list" aria-label="Tech stack">{tech}</ul>
            <div class="ih-actions">
              <a href="/quiz?domain={t['quiz']}" class="btn btn-primary" aria-label="Apply for the {esc(t['noun'])} internship">Apply {ARROW}</a>
              <a href="/internships/{t['slug']}" class="btn btn-ghost" aria-label="View details of the {esc(t['noun'])} internship">View details</a>
            </div>
          </article>""")
    p.append(f"""
        </div>
      </div>
    </section>

    <section class="section ip-section" aria-labelledby="choose-title">
      <div class="container ip-narrow ig-prose">
        <h2 class="h2" id="choose-title">How to choose your AI internship</h2>
        <ul>
          <li><strong>You want to build with LLMs:</strong> start with <a href="/internships/generative-ai">Generative AI</a> if they are new to you, or go to <a href="/internships/ai-engineer">AI Engineer</a> for agents, tools, RAG and evals.</li>
          <li><strong>You want to train models:</strong> <a href="/internships/machine-learning">Machine Learning</a> covers training, comparing and evaluating models with scikit-learn, then shipping them as an app.</li>
          <li><strong>You enjoy working with data:</strong> <a href="/internships/data-science">Data Science</a> is about cleaning real data, finding patterns and explaining them. Read <a href="/guides/how-to-get-a-data-science-internship">how to get a data science internship</a> too.</li>
          <li><strong>You prefer product over code:</strong> <a href="/internships/ai-product-management">AI Product Management</a> takes an AI feature from problem to PRD, eval spec, prototype and launch plan.</li>
          <li><strong>You mainly want stronger Python first:</strong> the <a href="/internships/python">Python internship</a> builds the foundations every AI track uses.</li>
        </ul>
      </div>
    </section>

    <section class="section section-soft ip-section" aria-labelledby="faq-title">
      <div class="container ip-narrow">
        <h2 class="h2" id="faq-title">AI internships: questions and answers</h2>
        <div class="accordion ip-faq">""")
    for i, (q, a) in enumerate(faq):
        p.append(f"""
          <details{' open' if i == 0 else ''}>
            <summary>{esc(q)}</summary>
            <div class="acc-body"><p>{esc(a)}</p></div>
          </details>""")
    p.append("""
        </div>
      </div>
    </section>
""" + TRUST + """  </main>
""")
    p.append(FOOTER)
    return ''.join(p)


# ── guide pages ──────────────────────────────────────────────────────────────

def nice_date(iso):
    d = date.fromisoformat(iso)
    return f'{d.day} {d.strftime("%B %Y")}'


def render_guide(g, track):
    canonical = guide_url(g['slug'])
    track_url = url_for(track['slug'])
    graph = [
        breadcrumbs(('SkillMe', SITE + '/'), ('Internships', url_for()),
                    (f"{track['noun']} internship", track_url), (g['h1'], canonical)),
        {
            '@type': 'Article',
            '@id': canonical + '#article',
            'headline': g['h1'],
            'description': g['description'],
            'url': canonical,
            'mainEntityOfPage': canonical,
            'image': OG_IMAGE,
            'datePublished': iso_datetime(g['published']),
            'dateModified': iso_datetime(g['updated']),
            'author': ORG,
            'publisher': ORG,
            'about': {'@id': track_url + '#program'},
        },
        {
            '@type': 'FAQPage',
            '@id': canonical + '#faq',
            'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}}
                           for q, a in g['faq']],
        },
    ]
    toc = ''.join(f'<li><a href="#{i}">{esc(label)}</a></li>' for i, label in g['toc'])
    p = [head(g['title'], g['description'], canonical, graph)]
    p.append(f"""
  <main id="main">
    <section class="ip-hero">
      <div class="container ip-narrow">
        <nav class="ip-crumbs" aria-label="Breadcrumb"><a href="/">SkillMe</a><span aria-hidden="true">/</span><a href="/internships">Internships</a><span aria-hidden="true">/</span><a href="/internships/{track['slug']}">{esc(track['noun'])}</a><span aria-hidden="true">/</span><span aria-current="page">Guide</span></nav>
        <span class="eyebrow">Students' guide · Updated <time datetime="{g['updated']}">{nice_date(g['updated'])}</time></span>
        <h1 class="h1 ip-title ig-title">{esc(g['h1'])}</h1>
        <div class="ig-answer"><strong>Short answer.</strong> {esc(g['answer'])}</div>
        <p class="ip-guide"><span class="eyebrow">Want to start now?</span> <a href="/internships/{track['slug']}">{esc(g['jump'])} &rarr;</a></p>
        <nav class="ig-toc" aria-label="In this guide"><h2 class="ig-toc-title">In this guide</h2><ol>{toc}</ol></nav>
      </div>
    </section>
""")
    for i, (sid, h2, body) in enumerate(g['sections']):
        soft = ' section-soft' if i % 2 == 0 else ''
        p.append(f"""
    <section class="section ip-section{soft}" id="{sid}" aria-labelledby="{sid}-title">
      <div class="container ip-narrow ig-prose">
        <h2 class="h2" id="{sid}-title">{esc(h2)}</h2>{body}
      </div>
    </section>
""")
    p.append(f"""
    <section class="section ip-section ig-cta" aria-labelledby="cta-title">
      <div class="container ip-narrow">
        <h2 class="h2" id="cta-title">{esc(g['cta_title'])}</h2>
        <p class="lead">{esc(g['cta_body'].format(stipend=STIPEND))}</p>
        <div class="ip-actions">
          <a href="/internships/{track['slug']}" class="btn btn-primary btn-lg">See the {esc(track['noun'])} internship {ARROW}</a>
          <a href="/quiz?domain={track['quiz']}" class="btn btn-secondary btn-lg">Take the 5-minute quiz</a>
        </div>
      </div>
    </section>

    <section class="section section-soft ip-section" id="faq" aria-labelledby="faq-title">
      <div class="container ip-narrow">
        <h2 class="h2" id="faq-title">Questions and answers</h2>
        <div class="accordion ip-faq">""")
    for i, (q, a) in enumerate(g['faq']):
        p.append(f"""
          <details{' open' if i == 0 else ''}>
            <summary>{esc(q)}</summary>
            <div class="acc-body"><p>{esc(a)}</p></div>
          </details>""")
    p.append(f"""
        </div>
        <p class="ip-note">{esc(g.get('note', 'SkillMe is an independent internship programme. Company and product names belong to their owners and do not imply a partnership or endorsement.'))}</p>
      </div>
    </section>
  </main>
""")
    p.append(FOOTER)
    return ''.join(p)


# ── search-data report ───────────────────────────────────────────────────────

REPORT_DIR = os.path.join(ROOT, 'reports')
REPORT_TITLE = 'Remote Internship Search Trends 2026: Real Data | SkillMe'
REPORT_H1 = 'What students search for when they look for a remote internship (2026 data)'
REPORT_DESC = ('Real Google search data from 94 countries: the words students use to find remote internships, '
               'what they click, and how it differs by country.')


def report_url():
    return f'{SITE}/reports/{R.SLUG}'


def pct(part, whole, digits=1):
    return f'{100 * part / whole:.{digits}f}%' if whole else '0%'


def bar_table(caption, head_cols, rows, note=''):
    """A chart that is also a table: one column carries a bar scaled to the largest value, every value is
    printed as text, and the caption says what is measured. rows: [(label, bar_value, bar_text, *extra_cells)]."""
    top = max(r[1] for r in rows) or 1
    body = ''.join(
        f'<tr><th scope="row">{esc(r[0])}</th>'
        f'<td class="rp-barcell"><span class="rp-bar" style="--f:{max(0.015, r[1] / top):.3f}" aria-hidden="true"></span>'
        f'<span class="rp-val mono">{esc(r[2])}</span></td>'
        + ''.join(f'<td class="mono">{esc(c)}</td>' for c in r[3:]) + '</tr>'
        for r in rows)
    ths = ''.join(f'<th scope="col">{esc(h)}</th>' for h in head_cols)
    foot = f'<p class="rp-note">{note}</p>' if note else ''
    return (f'\n        <figure class="rp-chart"><figcaption>{caption}</figcaption>'
            f'<div class="rp-scroll"><table class="rp-table"><thead><tr>{ths}</tr></thead><tbody>{body}</tbody></table></div>{foot}</figure>')


def report_sections():
    # Rates and shares only: the report shows how students search, not how big SkillMe's traffic is.
    T = R.TOTALS
    imp = T['impressions']
    share = lambda i: pct(i, imp)
    all_ctr = pct(T['clicks'], imp)
    remote = next(w for w in R.WORDS if w[0] == 'remote')
    ww = next(w for w in R.WORDS if w[0].startswith('worldwide'))
    stip = next(w for w in R.WORDS if w[0].startswith('with stipend'))
    india = R.COUNTRIES[0]
    rest_i, rest_c = imp - india[1], T['clicks'] - india[2]
    mob, desk = R.DEVICES[0], R.DEVICES[1]
    short_i = sum(i for b, n, i in R.LENGTH[:3])
    sde = sum(i for s, i, _ in R.MEANING if 'sde' in s)

    words = bar_table(
        'Words students added to their search, by share of impressions (how often Google showed SkillMe for them)',
        ('Word in the search', 'Share of impressions', 'Click rate'),
        [(w, i, share(i), pct(c, i)) for w, n, i, c in R.WORDS],
        f'Click rate = clicks ÷ impressions. Across all searches it was {all_ctr}. A search can contain more than one of these words.')
    worldwide = bar_table(
        'Searches that included “worldwide”, by click rate',
        ('Search', 'Click rate', 'Avg. position'),
        [(s, c / i, pct(c, i), f'{p:.1f}') for s, i, c, p in sorted(R.WORLDWIDE, key=lambda r: -r[2] / r[1])])
    stipend = bar_table(
        'Stipend searches where SkillMe already ranked on page 1',
        ('Search', 'Share of impressions', 'Click rate', 'Avg. position'),
        [(s, i, share(i), pct(c, i), f'{p:.1f}') for s, i, c, p in R.STIPEND])
    meaning = bar_table(
        '“What does this title mean?” searches, by share of impressions',
        ('Search', 'Share of impressions', 'Avg. position'),
        [(s, i, share(i), f'{p:.1f}') for s, i, p in R.MEANING])
    countries = bar_table(
        f'The {len(R.COUNTRIES)} countries with the most impressions (of {T["countries"]} in total)',
        ('Country', 'Share of impressions', 'Click rate', 'Avg. position'),
        [(n, i, share(i), pct(c, i), f'{p:.1f}') for n, i, c, p in R.COUNTRIES])
    length = bar_table(
        'How long the searches were, by share of impressions',
        ('Length', 'Share of impressions'),
        [(b, i, share(i)) for b, n, i in R.LENGTH],
        'Most of the “7 or more” share comes from a single 12-word search about Spring Boot internships.')
    devices = bar_table(
        'Device, by share of impressions',
        ('Device', 'Share of impressions', 'Share of clicks', 'Click rate'),
        [(n, i, share(i), pct(c, T['clicks']), pct(c, i)) for n, i, c in R.DEVICES])
    fields = bar_table(
        'Field named in the search, by share of impressions',
        ('Field', 'Share of impressions', 'Click rate'),
        [(f, i, share(i), pct(c, i)) for f, n, i, c in R.FIELDS],
        'These numbers show where Google chose to show SkillMe, which depends on the pages SkillMe has. '
        'They are not a ranking of which fields are most popular overall.')

    return [
        ('words', 'Students search for “remote”, not “online” or “virtual”', f"""
        <p>“Remote” appeared in <strong>{remote[1]} of the {T['searches']} different search phrases</strong> and
        <strong>{share(remote[2])} of all impressions</strong>. “Online” appeared in 14 phrases and
        “virtual” in only 2. If you are looking for an internship you can do from home, search
        <em>remote</em> plus the field, for example “remote python internship”.</p>{words}"""),
        ('worldwide', 'Adding “worldwide” got the most clicks', f"""
        <p>Searches with “worldwide”, “international” or “global” were clicked <strong>{pct(ww[3], ww[2])}</strong> of the
        time, against <strong>{all_ctr}</strong> for all searches, more than five times as often. Many of these students
        are likely outside the big job markets and want to know up front that they are allowed to apply.</p>{worldwide}
        <p>One caution: SkillMe’s page titles say “Remote Worldwide”, so these searches matched them word for word.
        Part of the high click rate comes from that exact match.</p>"""),
        ('stipend', 'Stipend searches were common but rarely clicked', f"""
        <p>{stip[1]} different phrases asked for a stipend or a paid internship, <strong>{share(stip[2])} of all
        impressions</strong>. But only <strong>{pct(stip[3], stip[2])}</strong> were clicked, even where SkillMe ranked
        in the top 5. This data cannot say why. A likely reason is that students have learned to be careful with
        “paid internship” offers and compare several results before clicking one.</p>{stipend}
        <p><strong>Tip for students:</strong> before you apply anywhere, check who actually receives the stipend,
        how much it is and when it is paid. At SkillMe, for example, top performers earn up to $100 a month.
        It is not paid to every intern.</p>"""),
        ('meaning', 'Many students first need to know what a job title means', f"""
        <p>{R.MEANING_TOTAL[0]} phrases asked what a title means, such as “full form” or “what is”. Together they made up
        <strong>{share(R.MEANING_TOTAL[1])} of all impressions</strong> and got no clicks. Google usually answers them on the
        results page. <strong>{pct(sde, R.MEANING_TOTAL[1], 0)}</strong> of them were about one title:
        <strong>SDE intern</strong>.</p>{meaning}
        <p>SDE means <strong>Software Development Engineer</strong>, and SWE means <strong>Software Engineer</strong>.
        An SDE intern and an SWE intern do the same kind of work. Our guide
        <a href="/guides/what-is-an-sde-internship">What is an SDE internship, and how do you get one?</a> explains
        what the job involves.</p>"""),
        ('countries', 'Students outside India clicked more than twice as often', f"""
        <p>Searches came from <strong>{T['countries']} countries</strong>. India gave <strong>{share(india[1])} of
        impressions</strong> but a click rate of <strong>{pct(india[2], india[1])}</strong>. The other
        {T['countries'] - 1} countries together clicked <strong>{pct(rest_c, rest_i)}</strong> of the time. Nigeria
        ({pct(10, 73)}), Pakistan ({pct(10, 70)}) and Egypt ({pct(4, 23)}) were highest. Indian results pages carry many
        large job boards, which likely explains the gap. In the United States, SkillMe’s average position was
        {R.COUNTRIES[1][3]}, which is page 2, so there were no clicks.</p>{countries}"""),
        ('length', 'Most searches are four words or fewer', f"""
        <p>Searches of four words or fewer made up <strong>{pct(short_i, imp, 0)}</strong> of impressions,
        for example “aws internship” or “remote qa internship”. Students add one word for what they need, such as
        remote, stipend or worldwide, and rarely more.</p>{length}"""),
        ('devices', 'Phone and laptop are split almost evenly', f"""
        <p>Phones gave {pct(mob[1], imp, 0)} of impressions and laptops {pct(desk[1], imp, 0)}, and each brought exactly
        half of the clicks. Students search on both, so an internship page has to work well on a small screen.</p>{devices}"""),
        ('fields', 'Which fields showed up', f"""
        <p>AWS and SDE had the largest share of impressions. DevOps and cybersecurity got the most clicks for their size.</p>{fields}"""),
        ('method', 'How we collected this data', f"""
        <ul>
          <li><strong>Source:</strong> Google Search Console for skill-me-intern.in, web search only.</li>
          <li><strong>Period:</strong> {nice_date(R.PERIOD[0])} to {nice_date(R.PERIOD[1])} ({T['days']} days).</li>
          <li><strong>Filter:</strong> we removed every search containing our name, so the numbers show how students
          search, not how they look for SkillMe.</li>
          <li><strong>Coverage:</strong> {T['searches']} different search phrases from {T['countries']} countries.
          We publish shares and rates rather than raw counts.</li>
          <li><strong>An impression</strong> is one time Google showed a SkillMe page in a student’s results.
          <strong>Click rate</strong> is clicks divided by impressions. <strong>Average position</strong> is where the
          page appeared, 1 being the top.</li>
        </ul>
        <p><strong>Limits.</strong> This is one website’s data. A search only appears here if Google showed SkillMe for
        it, so the numbers depend on which pages SkillMe has and how well they rank. They show how students search,
        not how many students search in total. Some rows rest on small numbers, and Google leaves out some rare
        searches to protect privacy.</p>
        <p><strong>Reusing this data.</strong> You may quote these numbers and tables, with a link to this page as
        the source (<a href="https://creativecommons.org/licenses/by/4.0/" rel="license">CC BY 4.0</a>). Cite it as:
        <em>SkillMe, “What students search for when they look for a remote internship (2026 data)”,
        {report_url()}</em>.</p>"""),
    ]


REPORT_FAQ = [
    ('What is the best way to search for a remote internship?',
     'Use three or four words: “remote”, the field and “internship”, for example “remote python internship”. If you '
     'live outside the big job markets, add “worldwide” or “international” to find programmes that accept students from any country.'),
    ('Are remote internships with a stipend real?',
     'Some are. Before you apply, check who receives the stipend, how much it is and when it is paid. Many programmes, '
     'SkillMe included, pay a stipend only to top performers, so read the terms before you count on it.'),
    ('What does SDE intern mean?',
     'SDE stands for Software Development Engineer. An SDE intern is a student who writes, tests and ships code on a '
     'software team for a fixed period. SWE intern (software engineering intern) means the same kind of role.'),
    ('Where does this data come from?',
     f'From Google Search Console for skill-me-intern.in over {R.TOTALS["days"]} days ({nice_date(R.PERIOD[0])} to '
     f'{nice_date(R.PERIOD[1])}), with searches containing our name removed. It covers {R.TOTALS["searches"]} '
     f'different search phrases from {R.TOTALS["countries"]} countries.'),
    ('Can I use these numbers in my article or college newsletter?',
     'Yes. Quote the numbers and tables with a link to this page as the source (CC BY 4.0).'),
]


def render_report():
    canonical = report_url()
    sections = report_sections()
    T = R.TOTALS
    graph = [
        breadcrumbs(('SkillMe', SITE + '/'), ('Internships', url_for()), (REPORT_H1, canonical)),
        {
            '@type': 'Article',
            '@id': canonical + '#article',
            'headline': REPORT_H1,
            'description': REPORT_DESC,
            'url': canonical,
            'mainEntityOfPage': canonical,
            'image': OG_IMAGE,
            'datePublished': iso_datetime(R.PUBLISHED),
            'dateModified': iso_datetime(R.UPDATED),
            'author': ORG,
            'publisher': ORG,
        },
        {
            '@type': 'Dataset',
            '@id': canonical + '#dataset',
            'name': 'Remote internship search data 2026 (SkillMe, Google Search Console)',
            'description': (f'Aggregated Google Search Console data for skill-me-intern.in, {nice_date(R.PERIOD[0])} to '
                            f'{nice_date(R.PERIOD[1])}, brand searches removed: the words students use in remote '
                            f'internship searches, click rates, countries, devices and search length, as shares '
                            f'and rates. {T["searches"]} search phrases from {T["countries"]} countries.'),
            'url': canonical,
            # Google's Dataset rules accept only Person or Organization here; the subtype
            # EducationalOrganization is flagged as "Invalid object type for field creator".
            'creator': {**ORG, '@type': 'Organization'},
            'license': 'https://creativecommons.org/licenses/by/4.0/',
            'isAccessibleForFree': True,
            'temporalCoverage': f'{R.PERIOD[0]}/{R.PERIOD[1]}',
            'variableMeasured': ['impressions', 'clicks', 'click-through rate', 'average position'],
            'keywords': ['remote internship', 'internship search', 'stipend', 'students', 'Google Search Console'],
        },
        {
            '@type': 'FAQPage',
            '@id': canonical + '#faq',
            'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}}
                           for q, a in REPORT_FAQ],
        },
    ]
    stats = [(str(T['countries']), 'countries'), (str(T['searches']), 'search phrases'),
             (pct(next(w for w in R.WORDS if w[0].startswith('worldwide'))[3], next(w for w in R.WORDS if w[0].startswith('worldwide'))[2]), 'click rate with “worldwide”'),
             (f'{T["days"]} days', f'to {nice_date(R.PERIOD[1])}')]
    stat_html = ''.join(f'<div class="rp-stat"><span class="rp-stat-n mono">{esc(n)}</span><span class="rp-stat-l">{esc(l)}</span></div>'
                        for n, l in stats)
    toc = ''.join(f'<li><a href="#{sid}">{esc(h2)}</a></li>' for sid, h2, _ in sections)
    remote = next(w for w in R.WORDS if w[0] == 'remote')
    ww = next(w for w in R.WORDS if w[0].startswith('worldwide'))
    india = R.COUNTRIES[0]
    answer = (f'Students search in short phrases built around “remote” (in {remote[1]} of {T["searches"]} '
              f'search phrases). Searches that added “worldwide” were clicked {pct(ww[3], ww[2])} of the time, against '
              f'{pct(T["clicks"], T["impressions"])} overall. Students outside India clicked more than twice as often as '
              f'students in India ({pct(T["clicks"] - india[2], T["impressions"] - india[1])} vs {pct(india[2], india[1])}).')
    p = [head(REPORT_TITLE, REPORT_DESC, canonical, graph)]
    p.append(f"""
  <main id="main">
    <section class="ip-hero">
      <div class="container ip-narrow">
        <nav class="ip-crumbs" aria-label="Breadcrumb"><a href="/">SkillMe</a><span aria-hidden="true">/</span><a href="/internships">Internships</a><span aria-hidden="true">/</span><span aria-current="page">Search data report</span></nav>
        <span class="eyebrow">Search data report · Updated <time datetime="{R.UPDATED}">{nice_date(R.UPDATED)}</time></span>
        <h1 class="h1 ip-title ig-title">{esc(REPORT_H1)}</h1>
        <div class="rp-stats">{stat_html}</div>
        <div class="ig-answer"><strong>Key findings.</strong> {esc(answer)}</div>
        <nav class="ig-toc" aria-label="In this report"><h2 class="ig-toc-title">In this report</h2><ol>{toc}</ol></nav>
      </div>
    </section>
""")
    for i, (sid, h2, body) in enumerate(sections):
        soft = ' section-soft' if i % 2 == 0 else ''
        p.append(f"""
    <section class="section ip-section{soft}" id="{sid}" aria-labelledby="{sid}-title">
      <div class="container ip-narrow ig-prose">
        <h2 class="h2" id="{sid}-title">{esc(h2)}</h2>{body}
      </div>
    </section>
""")
    p.append(f"""
    <section class="section ip-section ig-cta" aria-labelledby="cta-title">
      <div class="container ip-narrow">
        <h2 class="h2" id="cta-title">Looking for a remote internship yourself?</h2>
        <p class="lead">SkillMe runs 4-week remote internships open to students worldwide, with one project milestone a week. Top performers earn a stipend of {esc(STIPEND)}.</p>
        <div class="ip-actions">
          <a href="/internships" class="btn btn-primary btn-lg">See all internships {ARROW}</a>
          <a href="/quiz" class="btn btn-secondary btn-lg">Take the 5-minute quiz</a>
        </div>
      </div>
    </section>

    <section class="section section-soft ip-section" id="faq" aria-labelledby="faq-title">
      <div class="container ip-narrow">
        <h2 class="h2" id="faq-title">Questions and answers</h2>
        <div class="accordion ip-faq">""")
    for i, (q, a) in enumerate(REPORT_FAQ):
        p.append(f"""
          <details{' open' if i == 0 else ''}>
            <summary>{esc(q)}</summary>
            <div class="acc-body"><p>{esc(a)}</p></div>
          </details>""")
    p.append("""
        </div>
      </div>
    </section>
  </main>
""")
    p.append(FOOTER)
    return ''.join(p)


# ── generated blocks in existing files ───────────────────────────────────────

_BLOCK_EDITS = {}  # path -> text with earlier blocks already replaced, so two blocks in one file don't overwrite each other


def replace_block(path, begin, end, body, anchor, before=True):
    """Replace the text between the begin/end markers, inserting the block at `anchor` the first time."""
    with open(path, encoding='utf-8', newline='') as f:
        content = f.read()
    source = _BLOCK_EDITS.get(path, content)
    nl = '\r\n' if '\r\n' in content else '\n'
    block = (begin + '\n' + body.strip('\n') + '\n' + end).replace('\n', nl)
    if begin in source:
        updated = re.sub(re.escape(begin) + r'.*?' + re.escape(end), lambda _: block, source, flags=re.S)
    else:
        if anchor not in source:
            raise SystemExit(f'{os.path.basename(path)}: anchor not found: {anchor!r}')
        piece = block + nl + anchor if before else anchor + nl + block
        updated = source.replace(anchor, piece, 1)
    _BLOCK_EDITS[path] = updated
    return path, content, updated


def build_blocks(tracks, curriculum, lastmod):
    out = []

    cards = []
    for t in tracks:
        projects = curriculum[t['cur']]
        cat = CATEGORY.get(t['quiz'], 'systems')
        more = f' <span class="domain-build-more">+{len(projects) - 1} more</span>' if len(projects) > 1 else ''
        cards.append(
            f'          <a href="/internships/{t["slug"]}" class="domain-card" id="domain-{t["quiz"]}" data-category="{cat}">'
            f'<span class="domain-cat"><span class="cat-dot" aria-hidden="true"></span>{esc(CATEGORY_LABEL[cat])}</span>'
            f'<h3>{esc(t["label"])}</h3>'
            f'<p class="domain-build"><span class="domain-build-label mono">You build</span>{inline(projects[0]["project_name"])}{more}</p>'
            f'<span class="domain-tech mono">{esc(t["tech"])}</span>'
            f'<span class="domain-foot"><span class="domain-cta">4 weeks · Remote</span>'
            f'<span class="domain-arrow" aria-hidden="true">&rarr;</span></span></a>')
    out.append(replace_block(
        os.path.join(ROOT, 'index.html'),
        '          <!-- BEGIN internship cards (generated by tools/build_internship_pages.py) -->',
        '          <!-- END internship cards -->',
        '\n'.join(cards),
        '          <!-- internship cards -->', before=True))

    def run(hidden):
        attrs = ' aria-hidden="true"' if hidden else ''
        tab = ' tabindex="-1"' if hidden else ''
        items = ''.join(f'<li><a href="/internships/{t["slug"]}"{tab}>{esc(t["label"])}</a></li>' for t in tracks)
        return f'          <ul class="marquee-run" role="list"{attrs}>{items}</ul>'
    out.append(replace_block(
        os.path.join(ROOT, 'index.html'),
        '          <!-- BEGIN internship marquee (generated by tools/build_internship_pages.py) -->',
        '          <!-- END internship marquee -->',
        run(False) + '\n' + run(True),
        '          <!-- internship marquee -->', before=True))

    out.append(replace_block(
        os.path.join(ROOT, 'index.html'),
        '      <!-- BEGIN footer internship links (generated by tools/build_internship_pages.py) -->',
        '      <!-- END footer internship links -->',
        footer_popular(),
        '      <div class="footer-bottom">', before=True))

    urls = [f'  <url>\n    <loc>{url_for()}</loc>\n    <lastmod>{lastmod}</lastmod>\n    <changefreq>weekly</changefreq>\n    <priority>0.90</priority>\n  </url>']
    urls += [f'  <url>\n    <loc>{url_for(t["slug"])}</loc>\n    <lastmod>{lastmod}</lastmod>\n    <changefreq>weekly</changefreq>\n    <priority>0.80</priority>\n  </url>' for t in tracks]
    urls.append(f'  <url>\n    <loc>{url_for("ai")}</loc>\n    <lastmod>{lastmod}</lastmod>\n    <changefreq>weekly</changefreq>\n    <priority>0.85</priority>\n  </url>')
    urls += [f'  <url>\n    <loc>{guide_url(g["slug"])}</loc>\n    <lastmod>{g["updated"]}</lastmod>\n    <changefreq>monthly</changefreq>\n    <priority>0.70</priority>\n  </url>' for g in GUIDES]
    urls.append(f'  <url>\n    <loc>{report_url()}</loc>\n    <lastmod>{R.UPDATED}</lastmod>\n    <changefreq>monthly</changefreq>\n    <priority>0.70</priority>\n  </url>')
    out.append(replace_block(
        os.path.join(ROOT, 'sitemap.xml'),
        '  <!-- BEGIN internship pages (generated by tools/build_internship_pages.py) -->',
        '  <!-- END internship pages -->',
        '\n'.join(urls), '</urlset>', before=True))

    lines = ['## Internship pages', '',
             f'Each track has its own page with the weekly milestones, the project built, and answers to common questions. '
             f'All tracks are 4 weeks, remote, open worldwide, and pay a stipend of {STIPEND} to top performers only.', '',
             f'- [All internships]({url_for()}): Hub page listing every track.',
             f'- [AI internships]({url_for("ai")}): Compares the {len(AI_TRACKS)} AI tracks and who each one suits.']
    for t in tracks:
        first = curriculum[t['cur']][0]
        lines.append(f'- [{t["noun"]} internship]({url_for(t["slug"])}): {t["tech"]}. Project: {plain(first["project_name"])}.')
    if GUIDES:
        lines += ['', '### Guides', '']
        lines += [f'- [{g["h1"]}]({guide_url(g["slug"])}): {g["description"]}' for g in GUIDES]
    lines += ['', '### Reports', '', f'- [{REPORT_H1}]({report_url()}): {REPORT_DESC} Free to reuse with a link (CC BY 4.0).']
    out.append(replace_block(
        os.path.join(ROOT, 'llms.txt'),
        '<!-- BEGIN internship pages (generated by tools/build_internship_pages.py) -->',
        '<!-- END internship pages -->',
        '\n'.join(lines) + '\n', '## Key Differentiators & Value Proposition', before=True))

    full = ['## 3a. Internship Track Details', '',
            f'Every track below is a 4-week remote internship, open to students worldwide, with one reviewed milestone per week. '
            f'Top performers earn a stipend of {STIPEND}; it is not paid to every intern. Submissions are reviewed by the SkillMe '
            f'team, which includes engineers who work at {REVIEWERS} in a personal capacity.', '']
    for t in tracks:
        projects = curriculum[t['cur']]
        full += [f'### {t["noun"]} internship', '',
                 f'- **URL**: {url_for(t["slug"])}',
                 f'- **Apply**: {SITE}/quiz?domain={t["quiz"]}',
                 f'- **Stack**: {t["tech"]}']
        for proj in projects:
            weeks = '; '.join(f'Week {n}: {plain(proj["weeks"][n]["title"])}' for n in sorted(proj['weeks']))
            full.append(f'- **Project — {plain(proj["project_name"])}**: {plain(proj["tagline"])} {weeks}.')
        full.append('')
    out.append(replace_block(
        os.path.join(ROOT, 'llms-full.txt'),
        '<!-- BEGIN internship track details (generated by tools/build_internship_pages.py) -->',
        '<!-- END internship track details -->',
        '\n'.join(full), '## 4. Credential Verification & Authenticity', before=True))
    return out


# ── main ─────────────────────────────────────────────────────────────────────

def existing_lastmod(path):
    """Keep the sitemap date stable unless something actually changed (so --check is deterministic)."""
    try:
        with open(path, encoding='utf-8') as f:
            m = re.search(r'BEGIN internship pages.*?<lastmod>([^<]+)</lastmod>', f.read(), re.S)
        return m.group(1) if m else None
    except OSError:
        return None


def main():
    check = '--check' in sys.argv
    with open(CURRICULUM, encoding='utf-8') as f:
        curriculum = json.load(f)
    tracks = [dict(quiz=q, cur=c, label=l, noun=n, slug=s, tech=tech) for q, c, l, n, s, tech in TRACKS]
    missing = [t['cur'] for t in tracks if not curriculum.get(t['cur'])]
    if missing:
        raise SystemExit(f'No curriculum for: {", ".join(missing)}')
    unlisted = sorted(set(curriculum) - {t['cur'] for t in tracks})
    if unlisted:
        raise SystemExit(f'Curriculum tracks with no page (add them to TRACKS): {", ".join(unlisted)}')

    files = {os.path.join(OUT_DIR, 'index.html'): render_hub(tracks, curriculum)}
    for t in tracks:
        files[os.path.join(OUT_DIR, t['slug'] + '.html')] = render_track(t, curriculum[t['cur']], tracks)
    files[os.path.join(OUT_DIR, 'ai.html')] = render_ai(tracks, curriculum)
    by_slug = {t['slug']: t for t in tracks}
    for g in GUIDES:
        files[os.path.join(GUIDE_DIR, g['slug'] + '.html')] = render_guide(g, by_slug[g['track']])
    files[os.path.join(REPORT_DIR, R.SLUG + '.html')] = render_report()

    stale = []
    for path, content in files.items():
        old = None
        if os.path.isfile(path):
            with open(path, encoding='utf-8', newline='') as f:
                old = f.read()
        if old != content:
            stale.append(os.path.relpath(path, ROOT))
            if not check:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(content)

    sitemap = os.path.join(ROOT, 'sitemap.xml')
    lastmod = existing_lastmod(sitemap)
    if stale or not lastmod:
        lastmod = lastmod if check and lastmod else date.today().isoformat()
    for path, old, new in build_blocks(tracks, curriculum, lastmod):
        if old != new:
            stale.append(os.path.relpath(path, ROOT))
            if not check:
                with open(path, 'w', encoding='utf-8', newline='') as f:
                    f.write(new)

    if check and stale:
        print('Internship pages are out of date (run python tools/build_internship_pages.py): ' + ', '.join(sorted(set(stale))))
        sys.exit(1)
    print(f'{"Checked" if check else "Built"} {len(files)} pages; {len(set(stale))} file(s) {"stale" if check else "written"}.')


if __name__ == '__main__':
    main()
