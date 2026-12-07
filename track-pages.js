/**
 * Which public track page an intern's domain belongs to, and the search phrase that page ranks for.
 * Used by dashboard.js (share posts, GitHub README section) and portfolio.js (track link), so every
 * place an intern shares their work links the page a student would search for.
 *
 * normalize() is a line-for-line port of TaskService.normalize_domain_slug in
 * backend/services/task_service.py, and SLUG_MAP is copied from its DOMAIN_SLUG_MAP, so the frontend
 * resolves a stored domain ("Web Development", "SDE", "react / next.js") exactly like the backend.
 * TRACKS mirrors TRACK_PAGES in backend/routes/tasks.py. Keep all three in sync.
 */
(function () {
  const SLUG_MAP = {
    "Web Development": "web-dev",
    "Python": "python",
    "Machine Learning": "ml",
    "DevOps / Cloud": "devops",
    "DevOps / CI-CD": "devops",
    "Mobile Development": "flutter",
    "Flutter / Mobile": "flutter",
    "UI/UX Design": "uiux",
    "React / Next.js": "react",
    "Node.js / Express": "node",
    "Java / Spring Boot": "java",
    "Data Science": "datascience",
    "C/C++ / DSA": "cpp",
    "Cybersecurity": "cyber",
    "Cloud / AWS": "cloud",
    "DSA / Competitive": "dsa",
    "DSA / Competitive Programming": "dsa",
    "Blockchain / Web3": "blockchain",
    "Android / Kotlin": "android",
    "SQL / Databases": "sql",
    "Generative AI": "genai",
    "Full Stack Engineer": "web-dev",
    "Frontend Engineer": "react",
    "Backend Engineer": "node",
    "App Developer": "flutter",
    "AI Engineer": "ai-engineer",
    "Forward Deployed Engineer": "fde",
    "SDE": "sde",
    "SWE": "sde",
    "AI Product Management": "ai-pm",
    "Software Quality": "qa",
    "web-dev": "web-dev",
    "web development": "web-dev",
    "web dev": "web-dev",
    "frontend": "web-dev",
    "full stack": "web-dev",
    "python": "python",
    "py": "python",
    "ml": "ml",
    "machine learning": "ml",
    "machine-learning": "ml",
    "ai/ml": "ml",
    "devops": "devops",
    "devops-cloud": "devops",
    "ci-cd": "devops",
    "mobile": "flutter",
    "flutter": "flutter",
    "mobile development": "flutter",
    "ui-ux": "uiux",
    "uiux": "uiux",
    "ui/ux": "uiux",
    "ui/ux design": "uiux",
    "ui ux": "uiux",
    "ui ux design": "uiux",
    "react": "react",
    "react / next.js": "react",
    "react / nextjs": "react",
    "react.js": "react",
    "reactjs": "react",
    "nextjs": "react",
    "node": "node",
    "node.js": "node",
    "nodejs": "node",
    "node.js / express": "node",
    "java": "java",
    "java / spring boot": "java",
    "spring boot": "java",
    "springboot": "java",
    "datascience": "datascience",
    "data-science": "datascience",
    "data science": "datascience",
    "data_science": "datascience",
    "cpp": "cpp",
    "c/c++": "cpp",
    "c++": "cpp",
    "c/c++ / dsa": "cpp",
    "cyber": "cyber",
    "cybersecurity": "cyber",
    "cyber-security": "cyber",
    "cyber security": "cyber",
    "cloud": "cloud",
    "cloud / aws": "cloud",
    "aws": "cloud",
    "dsa": "dsa",
    "dsa / competitive": "dsa",
    "blockchain": "blockchain",
    "blockchain / web3": "blockchain",
    "web3": "blockchain",
    "android": "android",
    "android / kotlin": "android",
    "kotlin": "android",
    "sql": "sql",
    "sql / databases": "sql",
    "databases": "sql",
    "genai": "genai",
    "generative ai": "genai",
    "generative-ai": "genai",
    "gen-ai": "genai",
    "full stack engineer": "web-dev",
    "fullstack": "web-dev",
    "frontend engineer": "react",
    "front end engineer": "react",
    "backend engineer": "node",
    "back end engineer": "node",
    "app developer": "flutter",
    "mobile app developer": "flutter",
    "ai-engineer": "ai-engineer",
    "ai engineer": "ai-engineer",
    "ai engineering": "ai-engineer",
    "llm engineer": "ai-engineer",
    "fde": "fde",
    "forward deployed engineer": "fde",
    "forward deployed": "fde",
    "sde": "sde",
    "swe": "sde",
    "software development engineer": "sde",
    "software engineer": "sde",
    "software engineering": "sde",
    "ai-pm": "ai-pm",
    "ai pm": "ai-pm",
    "ai product management": "ai-pm",
    "ai product manager": "ai-pm",
    "product management": "ai-pm",
    "qa": "qa",
    "software quality": "qa",
    "software testing": "qa",
    "quality assurance": "qa",
    "qa / testing": "qa",
    "sdet": "qa"
  };

  // Backend slug -> [page under /internships/, search phrase]. Retired tracks (blockchain, android) have none.
  const TRACKS = {
    'web-dev': ['full-stack-web-development', 'web development internship'],
    'python': ['python', 'Python internship'],
    'react': ['react-frontend', 'React internship'],
    'node': ['nodejs-backend', 'Node.js internship'],
    'ai-engineer': ['ai-engineer', 'AI engineer internship'],
    'genai': ['generative-ai', 'generative AI internship'],
    'ml': ['machine-learning', 'machine learning internship'],
    'datascience': ['data-science', 'data science internship'],
    'data-science': ['data-science', 'data science internship'],
    'sde': ['software-engineering', 'SDE internship'],
    'java': ['java-spring-boot', 'Spring Boot internship'],
    'cpp': ['cpp-dsa', 'DSA internship'],
    'dsa': ['cpp-dsa', 'DSA internship'],
    'devops': ['devops', 'DevOps internship'],
    'cloud': ['cloud-aws', 'AWS internship'],
    'flutter': ['flutter-app-development', 'Flutter internship'],
    'cyber': ['cybersecurity', 'cybersecurity internship'],
    'sql': ['sql-databases', 'SQL internship'],
    'uiux': ['ui-ux-design', 'UI/UX design internship'],
    'ai-pm': ['ai-product-management', 'AI product management internship'],
    'fde': ['forward-deployed-engineer', 'forward deployed engineer internship'],
    'qa': ['software-testing-qa', 'QA internship']
  };

  function normalize(domain) {
    if (!domain) return 'web-dev';
    const clean = String(domain).trim();
    if (Object.prototype.hasOwnProperty.call(SLUG_MAP, clean)) return SLUG_MAP[clean];
    const lower = clean.toLowerCase();
    if (Object.prototype.hasOwnProperty.call(SLUG_MAP, lower)) return SLUG_MAP[lower];
    const a = lower.replace(/[^a-z0-9]/g, '');
    const has = (s) => a.includes(s);
    const low = (s) => lower.includes(s);
    if (has('datascience') || has('datascien')) return 'datascience';
    if (has('uiux') || low('ui/ux') || low('design')) return 'uiux';
    if (has('genai') || low('generative')) return 'genai';
    if (has('react') || low('next')) return 'react';
    if (has('node') || low('express')) return 'node';
    if (has('spring') || low('java')) return 'java';
    if (has('flutter') || low('mobile')) return 'flutter';
    if (has('devops') || has('cicd')) return 'devops';
    if (has('cyber') || low('security')) return 'cyber';
    if (has('block') || low('web3') || low('crypto')) return 'blockchain';
    if (has('android') || low('kotlin')) return 'android';
    if (has('sql') || low('database')) return 'sql';
    if (has('cpp') || low('c++') || low('c/c++')) return 'cpp';
    if (has('dsa') || low('algorithm')) return 'dsa';
    if (has('aws') || low('cloud')) return 'cloud';
    if (has('ml') || low('machinelearning')) return 'ml';
    if (has('python') || low('django') || low('fastapi')) return 'python';
    if (has('swe') || has('sde') || has('softwaredevelopmentengineer') || has('softwareengineer')) return 'sde';
    if (has('forwarddeployed') || a === 'fde') return 'fde';
    if (has('aiengineer') || has('llmengineer')) return 'ai-engineer';
    if (has('aiproductmanag') || (low('product') && low('manag'))) return 'ai-pm';
    if (has('sdet') || has('qualityassurance') || (has('qa') && low('quality')) || has('softwarequality') || has('softwaretesting')) return 'qa';
    if (low('frontend') || low('front-end')) return 'react';
    if (low('backend') || low('back-end')) return 'node';
    if (has('web') || low('fullstack')) return 'web-dev';
    return lower.replace(/ /g, '-').replace(/\//g, '-').replace(/-+/g, '-').replace(/^-+|-+$/g, '');
  }

  /** { slug, phrase } for a stored domain value, or null when it has no public track page. */
  function forDomain(domain) {
    const t = TRACKS[normalize(domain)];
    return t ? { slug: t[0], phrase: t[1] } : null;
  }

  window.SkillMeTracks = { normalize, forDomain };
})();
