"""
Long-form guides that support an internship track page (rendered by build_internship_pages.py).

Each guide targets a "how to get a <field> internship" search and links to its track page, so the site
has more than one solid page on the topic. Body sections are trusted HTML written here by hand; keep
claims about third parties (Amazon, AWS programmes, certifications) general and current, and never
imply SkillMe is affiliated with them.

Published at /guides/<slug>.
"""

GUIDES = [
    dict(
        slug='how-to-get-an-aws-internship',
        track='cloud-aws',  # the internship page this guide supports and links to
        published='2026-11-28',
        updated='2026-11-28',
        title='How to Get an AWS Internship in 2026: Students\' Guide | SkillMe',
        description='How students get an AWS internship in 2026: the skills to learn, 3 projects to build, '
                    'certifications, where to apply and interview questions.',
        h1='How to get an AWS internship in 2026: a students\' guide',
        answer='To get an AWS internship, learn the core AWS services (IAM, S3, Lambda, API Gateway, DynamoDB, '
               'EC2), build two or three small projects that run on AWS and post them publicly, add an entry-level '
               'certification if you can, then apply to Amazon, to companies that run on AWS, and to project-based '
               'remote AWS internships. Most students can be ready in 8 to 12 weeks of steady practice.',
        toc=[('types', 'The three kinds of AWS internship'), ('skills', 'Skills you need'),
             ('plan', 'A step-by-step plan'), ('projects', 'Projects that get you shortlisted'),
             ('certs', 'Do you need an AWS certification?'), ('apply', 'Where to apply'),
             ('interview', 'Interview questions to prepare'), ('mistakes', 'Mistakes to avoid'),
             ('faq', 'Questions and answers')],
        sections=[
            ('types', 'The three kinds of AWS internship', '''
        <p>"AWS internship" means different things to different people. Knowing which one you are after
        tells you what to prepare.</p>
        <ol>
          <li><strong>An internship at Amazon or AWS itself.</strong> Amazon posts student roles such as software
          development engineer (SDE) intern and solutions architect intern on <span class="mono">amazon.jobs</span>.
          They are competitive, usually open to enrolled students, and hire in yearly cycles, so apply early.</li>
          <li><strong>A cloud internship at a company that runs on AWS.</strong> Startups, software companies and
          AWS consulting partners hire cloud, DevOps and backend interns who work in AWS every day. Job titles
          vary: look for "cloud intern", "AWS intern", "DevOps intern" and "cloud support intern".</li>
          <li><strong>A project-based remote AWS internship.</strong> You build real projects on AWS under review,
          remotely, and leave with public proof of work. This is the fastest way to get hands-on experience when
          you have none, and that experience is what the first two kinds ask for.</li>
        </ol>'''),
            ('skills', 'Skills you need for an AWS internship', '''
        <p>You do not need to know all 200+ AWS services. Interviewers look for a solid grip on a small core:</p>
        <ul>
          <li><strong>Identity and security:</strong> IAM users, roles and policies, least-privilege access, MFA.</li>
          <li><strong>Storage and hosting:</strong> S3 buckets, static website hosting, CloudFront.</li>
          <li><strong>Serverless:</strong> Lambda functions behind API Gateway.</li>
          <li><strong>Databases:</strong> DynamoDB, and the basics of RDS.</li>
          <li><strong>Compute and networking:</strong> EC2, security groups, and what a VPC and subnet are.</li>
          <li><strong>Monitoring and cost:</strong> CloudWatch logs and budget alerts.</li>
          <li><strong>Foundations:</strong> Linux command line, Git, basic networking (DNS, HTTP, ports) and one
          language, usually Python or JavaScript.</li>
          <li><strong>A plus:</strong> infrastructure as code with AWS SAM, CloudFormation or Terraform.</li>
        </ul>'''),
            ('plan', 'A step-by-step plan to get an AWS internship', '''
        <ol class="ig-steps">
          <li><strong>Weeks 1–2: learn the basics.</strong> Use free material such as AWS Skill Builder and the
          official AWS documentation. Focus on IAM, S3 and Lambda first.</li>
          <li><strong>Set up a safe AWS account.</strong> Turn on MFA for the root user, create an admin IAM user
          for daily work, and set a budget alert at a small amount. New accounts come with a free tier or free
          credits; the offer changes, so check AWS's current terms before you build.</li>
          <li><strong>Weeks 3–8: build two or three projects.</strong> See the ideas below. Each one should be live,
          on GitHub with a README, and explained with a simple architecture diagram.</li>
          <li><strong>Share your work publicly.</strong> Post each milestone on LinkedIn with a short demo and what
          you learned. Recruiters search LinkedIn for "AWS" and "cloud" skills, and a trail of posts shows steady
          progress.</li>
          <li><strong>Optional: take an entry-level certification.</strong> See the section on certifications.</li>
          <li><strong>Write a one-page resume around your projects.</strong> One line per project: what you built,
          which AWS services, and one measurable result.</li>
          <li><strong>Weeks 8–12: apply widely and prepare for interviews.</strong> Apply to all three kinds of AWS
          internship at once, not one at a time.</li>
        </ol>'''),
            ('projects', 'AWS projects that get you shortlisted', '''
        <p>Three small, finished projects beat one large unfinished one. Good first projects:</p>
        <ul>
          <li><strong>A serverless portfolio site with a contact form:</strong> S3 and CloudFront for hosting,
          Lambda and API Gateway for the form, DynamoDB to store messages, HTTPS and auto-deploy.</li>
          <li><strong>A photo-sharing app on cloud storage:</strong> direct uploads to S3 with presigned URLs,
          S3 event triggers, and the whole stack described in AWS SAM.</li>
          <li><strong>A serverless URL shortener:</strong> Lambda, API Gateway and DynamoDB, with input validation
          and click analytics.</li>
        </ul>
        <p>These are the three projects interns build in SkillMe's <a href="/internships/cloud-aws">remote AWS
        internship</a>, one reviewed milestone a week over four weeks.</p>'''),
            ('certs', 'Do you need an AWS certification for an internship?', '''
        <p>No. Projects you can show and explain matter more than a certificate. A certification still helps a
        resume stand out, especially without work experience:</p>
        <ul>
          <li><strong>AWS Certified Cloud Practitioner</strong> is the entry-level exam and covers cloud concepts,
          core services, security and billing.</li>
          <li><strong>AWS Certified Solutions Architect – Associate</strong> is the one employers recognise most for
          technical roles. Aim for it after you have built a few projects.</li>
        </ul>
        <p>Check the current exam guides and any student discounts on the AWS Certification website before you
        book.</p>'''),
            ('apply', 'Where to find and apply for AWS internships', '''
        <ul>
          <li><strong>amazon.jobs:</strong> filter for student and internship roles; apply as soon as a cycle opens.</li>
          <li><strong>LinkedIn Jobs, Wellfound and Internshala:</strong> search "AWS intern", "cloud intern" and
          "DevOps intern", and set alerts.</li>
          <li><strong>AWS partner and consulting companies:</strong> they work on AWS for clients and often take
          interns. Look up partners in your city or country and check their careers pages.</li>
          <li><strong>Your college:</strong> placement cells and cloud clubs often run AWS programmes or know which
          companies hire cloud interns.</li>
          <li><strong>Project-based remote internships:</strong> such as SkillMe's <a href="/internships/cloud-aws">AWS
          internship</a>, open to students worldwide, to build experience while you apply elsewhere.</li>
        </ul>'''),
            ('interview', 'AWS internship interview questions to prepare', '''
        <p>Expect questions that check you understand why, not only what:</p>
        <ul>
          <li>What is the difference between an IAM user and an IAM role? When would you use each?</li>
          <li>How would you host a static website on AWS, and how would you add HTTPS?</li>
          <li>S3 vs EBS vs EFS: when would you use each one?</li>
          <li>What happens when a Lambda function is invoked? What are cold starts?</li>
          <li>What is a VPC, and what is the difference between a public and a private subnet?</li>
          <li>How would you keep an AWS bill low while learning?</li>
          <li>Walk me through one of your projects. Why did you choose those services?</li>
        </ul>
        <p>For roles at Amazon itself, also prepare stories for Amazon's Leadership Principles: interviews
        there include behavioural questions built around them.</p>'''),
            ('mistakes', 'Mistakes that cost students AWS internships', '''
        <ul>
          <li><strong>Only collecting certificates.</strong> Without a project to discuss, a certificate alone rarely
          gets you through an interview.</li>
          <li><strong>Leaking keys.</strong> Never commit access keys to GitHub, and blur your account ID and keys in
          screenshots.</li>
          <li><strong>Forgetting to clean up.</strong> Delete resources you no longer need, and keep a budget alert on.</li>
          <li><strong>Unfinished projects.</strong> A live link, a README and a diagram turn a project into proof.</li>
          <li><strong>Applying to one place at a time.</strong> Apply to several kinds of AWS internship in parallel.</li>
        </ul>'''),
        ],
        note='SkillMe is independent and is not affiliated with, endorsed by or sponsored by Amazon or Amazon Web '
             'Services. AWS and Amazon are trademarks of Amazon.com, Inc. or its affiliates.',
        cta_title='Build your AWS projects in a remote internship',
        cta_body='SkillMe\'s 4-week remote AWS internship has you build one of these serverless projects on AWS, one '
                 'reviewed milestone a week, open to students worldwide. Top performers earn a stipend of {stipend}.',
        faq=[
            ('Can I get an AWS internship with no experience?',
             'Yes. Most AWS internships are aimed at students. What you need is evidence that you can work in AWS: two '
             'or three small projects that run on AWS, on GitHub with a README, and posted publicly. A project-based '
             'remote AWS internship is a quick way to build that evidence.'),
            ('Do I need an AWS certification to get an AWS internship?',
             'No. Projects matter more. An entry-level certification such as AWS Certified Cloud Practitioner can help '
             'a resume stand out, and Solutions Architect – Associate is the one employers recognise most.'),
            ('How do I get an internship at Amazon AWS?',
             'Apply to student roles such as SDE intern or solutions architect intern on amazon.jobs as soon as a hiring '
             'cycle opens, show AWS projects on your resume, practise coding and AWS fundamentals, and prepare examples '
             'for Amazon\'s Leadership Principles.'),
            ('Are there remote AWS internships?',
             'Yes. Many cloud internships at startups are remote, and project-based programmes such as SkillMe\'s '
             'AWS internship are fully remote and open to students in any country.'),
            ('How long does it take to get ready for an AWS internship?',
             'With a few hours of practice a week, most students can learn the core services and finish two or three '
             'projects in 8 to 12 weeks.'),
            ('Is SkillMe part of Amazon or AWS?',
             'No. SkillMe is an independent internship programme and is not affiliated with Amazon or Amazon Web '
             'Services. Interns build projects on AWS using their own AWS accounts.'),
        ],
    ),
    dict(
        slug='how-to-get-a-data-science-internship',
        track='data-science',
        published='2026-11-28',
        updated='2026-11-28',
        title='How to Get a Data Science Internship (2026 Guide) | SkillMe',
        description='How students get a data science internship in 2026: skills to learn, 3 portfolio projects, '
                    'where to apply, interview questions and mistakes to avoid.',
        h1='How to get a data science internship in 2026: a students\' guide',
        answer='To get a data science internship, learn Python with pandas, SQL and basic statistics, then build two '
               'or three end-to-end projects on real datasets: clean the data, train a simple model, and explain the '
               'result in a notebook or dashboard. Publish them, practise SQL and statistics questions, and apply widely '
               'to data science, data analyst and ML intern roles. Most students can be ready in 8 to 12 weeks.',
        toc=[('roles', 'Data science, data analyst or ML intern?'), ('skills', 'Skills you need'),
             ('plan', 'A step-by-step plan'), ('projects', 'Projects that get you shortlisted'),
             ('certs', 'Do certificates help?'), ('apply', 'Where to apply'),
             ('interview', 'Interview questions to prepare'), ('mistakes', 'Mistakes to avoid'),
             ('faq', 'Questions and answers')],
        sections=[
            ('roles', 'Data science, data analyst or ML intern: which one to aim for', '''
        <p>Companies use these titles loosely, so read the description, not just the title.</p>
        <ul>
          <li><strong>Data analyst intern:</strong> SQL, spreadsheets, dashboards and clear reporting. The most common
          entry point, and the easiest to get first.</li>
          <li><strong>Data science intern:</strong> analysis plus statistics and simple predictive models in Python.</li>
          <li><strong>Machine learning intern:</strong> more modelling and engineering; often asks for stronger maths
          and coding. See the <a href="/internships/machine-learning">machine learning internship</a> if that is
          your goal.</li>
        </ul>
        <p>Apply to all three. The skills overlap, and an analyst internship is a strong step towards data science.</p>'''),
            ('skills', 'Skills you need for a data science internship', '''
        <ul>
          <li><strong>Python for data:</strong> pandas for loading, filtering, grouping and cleaning; NumPy basics;
          Jupyter or Google Colab.</li>
          <li><strong>SQL:</strong> SELECT, WHERE, GROUP BY, JOINs and simple window functions. Almost every data
          interview tests it.</li>
          <li><strong>Statistics:</strong> mean vs median, distributions, correlation vs causation, sampling, and what
          a significance test tells you.</li>
          <li><strong>Visualisation:</strong> clear charts with matplotlib or seaborn, and a dashboard tool such as
          Streamlit, Power BI or Tableau.</li>
          <li><strong>Machine learning basics:</strong> train/test splits, linear and logistic regression, a tree
          model, and metrics such as accuracy, precision, recall and RMSE, with scikit-learn.</li>
          <li><strong>Communication:</strong> explaining a result in two plain sentences. This is what separates
          candidates more than any library.</li>
        </ul>'''),
            ('plan', 'A step-by-step plan to get a data science internship', '''
        <ol class="ig-steps">
          <li><strong>Weeks 1–3: Python, pandas and SQL.</strong> Work through real tables every day, not just
          tutorials. Practise SQL on free sites until JOINs and GROUP BY feel easy.</li>
          <li><strong>Weeks 3–4: statistics you can explain.</strong> Focus on the ideas interviewers ask about,
          listed below.</li>
          <li><strong>Weeks 4–10: build two or three projects.</strong> Each one should start from a messy real
          dataset and end with a clear finding, a model where it makes sense, and a short write-up.</li>
          <li><strong>Publish everything.</strong> Notebooks on GitHub or Kaggle with outputs showing, and a LinkedIn
          post for each project that leads with the result in plain words and one chart.</li>
          <li><strong>Write a one-page resume around your projects.</strong> One line each: the question, the method,
          and the result with a number.</li>
          <li><strong>Weeks 8–12: apply widely and practise interviews.</strong> SQL and statistics questions first,
          then walking through your projects out loud.</li>
        </ol>'''),
            ('projects', 'Data science projects that get you shortlisted', '''
        <p>Skip the datasets everyone has used (Titanic, Iris). Pick data you can ask a real question about:</p>
        <ul>
          <li><strong>An end-to-end prediction project with a dashboard:</strong> explore and clean a real dataset,
          engineer features, train and evaluate a scikit-learn model, then ship a small Streamlit dashboard.</li>
          <li><strong>A time-series forecasting project:</strong> pull real stock or price data, calculate returns and
          rolling averages, and forecast with a time-based train/test split, evaluated with MAE and RMSE.</li>
          <li><strong>A survey or public-data analysis:</strong> clean messy categorical answers, compare groups with
          grouped statistics and simple significance checks, and tell the story in charts.</li>
        </ul>
        <p>These are the three projects interns build in SkillMe's <a href="/internships/data-science">remote data
        science internship</a>, one reviewed milestone a week over four weeks.</p>'''),
            ('certs', 'Do data science certificates help you get an internship?', '''
        <p>A little, but projects matter much more. Interviewers ask you to explain your own work, and a
        certificate cannot answer that for you. If you take an online data course, choose one with graded projects
        you can then extend and publish. Treat any certificate as a supporting line on your resume, never the
        centrepiece.</p>'''),
            ('apply', 'Where to find data science internships', '''
        <ul>
          <li><strong>LinkedIn Jobs, Internshala and Wellfound:</strong> search "data science intern", "data analyst
          intern" and "ML intern", and set alerts.</li>
          <li><strong>Company careers pages:</strong> fintech, e-commerce, health and consumer apps hire data interns
          because they have lots of data.</li>
          <li><strong>Professors and research labs:</strong> research assistant roles are excellent data experience.
          Email with a link to a relevant project.</li>
          <li><strong>Kaggle and open data communities:</strong> public notebooks get noticed and give you something
          concrete to link.</li>
          <li><strong>Project-based remote internships:</strong> such as SkillMe's <a href="/internships/data-science">data
          science internship</a>, open to students worldwide, to build reviewed projects while you apply elsewhere.</li>
        </ul>'''),
            ('interview', 'Data science internship interview questions to prepare', '''
        <ul>
          <li>Write a SQL query to find the top 3 products by revenue in each category.</li>
          <li>What is the difference between mean and median? When would you report the median?</li>
          <li>Explain overfitting and two ways to prevent it.</li>
          <li>Why do you split data into training and test sets? Why use a time-based split for forecasting?</li>
          <li>Precision vs recall: give an example where recall matters more.</li>
          <li>How would you handle missing values in a column?</li>
          <li>Correlation is not causation: give an example from a dataset you worked on.</li>
          <li>Walk me through one of your projects. What would you do differently?</li>
        </ul>'''),
            ('mistakes', 'Mistakes that cost students data science internships', '''
        <ul>
          <li><strong>Tutorial projects only.</strong> If thousands of others have the same notebook, it does not set
          you apart.</li>
          <li><strong>Leaking test data.</strong> Fitting scalers or encoders on the full dataset before splitting
          makes results look better than they are, and interviewers check.</li>
          <li><strong>No write-up.</strong> A notebook without a clear conclusion at the top is rarely read.</li>
          <li><strong>Ignoring SQL.</strong> Many candidates drill machine learning and then fail a basic SQL round.</li>
          <li><strong>Reporting accuracy alone</strong> on imbalanced data, where it can be misleading.</li>
        </ul>'''),
        ],
        cta_title='Build your data science projects in a remote internship',
        cta_body='SkillMe\'s 4-week remote data science internship has you build one of these projects with Pandas, '
                 'scikit-learn and Streamlit, one reviewed milestone a week, open to students worldwide. Top performers '
                 'earn a stipend of {stipend}.',
        faq=[
            ('Can I get a data science internship with no experience?',
             'Yes. Data science internships are aimed at students. You need evidence instead of experience: two or '
             'three end-to-end projects on real data, published with clear write-ups, plus solid SQL and statistics.'),
            ('Do I need a degree in data science to get an internship?',
             'No. Students from computer science, engineering, maths, statistics, economics and other fields get data '
             'internships. What matters is that you can work with data in Python and SQL and explain your results.'),
            ('What is the difference between a data analyst and a data science internship?',
             'A data analyst internship centres on SQL, dashboards and reporting. A data science internship adds '
             'statistics and predictive models in Python. Many students start as analysts.'),
            ('How much Python do I need for a data science internship?',
             'Enough to load, clean, group and plot data with pandas, write functions, and train a model with '
             'scikit-learn. You do not need advanced software engineering.'),
            ('Are there remote data science internships?',
             'Yes. Many data internships are remote, and project-based programmes such as SkillMe\'s data science '
             'internship are fully remote and open to students in any country.'),
        ],
    ),
    dict(
        slug='how-to-get-a-devops-internship',
        track='devops',
        published='2026-11-28',
        updated='2026-11-28',
        title='How to Get a DevOps Internship (2026 Students\' Guide) | SkillMe',
        description='How students get a DevOps internship in 2026: Linux, Git, Docker and CI/CD skills, 3 projects '
                    'to build, where to apply and interview questions.',
        h1='How to get a DevOps internship in 2026: a students\' guide',
        answer='To get a DevOps internship, get comfortable with Linux, Git and basic networking, then learn Docker, '
               'CI/CD with GitHub Actions and one cloud platform. Build two or three projects that containerise an app, '
               'test it automatically and deploy it, publish them with clear READMEs, and apply to DevOps, SRE, cloud '
               'and platform intern roles. Most students can be ready in 8 to 12 weeks.',
        toc=[('roles', 'What a DevOps intern does'), ('skills', 'Skills you need'),
             ('plan', 'A step-by-step plan'), ('projects', 'Projects that get you shortlisted'),
             ('certs', 'Do you need a certification?'), ('apply', 'Where to apply'),
             ('interview', 'Interview questions to prepare'), ('mistakes', 'Mistakes to avoid'),
             ('faq', 'Questions and answers')],
        sections=[
            ('roles', 'What a DevOps intern actually does', '''
        <p>DevOps interns help a team ship software reliably. Typical work: writing or fixing CI/CD pipelines,
        containerising services, automating repetitive tasks with scripts, improving monitoring and alerts, and
        keeping infrastructure described as code.</p>
        <p>Look beyond the exact title. Similar internships are listed as <strong>SRE intern</strong>,
        <strong>platform engineering intern</strong>, <strong>cloud intern</strong> and <strong>infrastructure
        intern</strong>.</p>'''),
            ('skills', 'Skills you need for a DevOps internship', '''
        <ul>
          <li><strong>Linux:</strong> the shell, files and permissions, processes, logs, and package managers.</li>
          <li><strong>Git:</strong> branches, pull requests, merge conflicts and good commit messages.</li>
          <li><strong>Networking basics:</strong> DNS, HTTP and status codes, ports, and what a reverse proxy does.</li>
          <li><strong>A scripting language:</strong> Bash plus Python for automation.</li>
          <li><strong>Docker:</strong> writing Dockerfiles, images vs containers, Docker Compose, multi-stage builds.</li>
          <li><strong>CI/CD:</strong> GitHub Actions or GitLab CI workflows with tests, linting and deploys.</li>
          <li><strong>One cloud platform:</strong> AWS, Azure or Google Cloud basics. Our
          <a href="/guides/how-to-get-an-aws-internship">AWS internship guide</a> covers the AWS side.</li>
          <li><strong>A plus:</strong> infrastructure as code with Terraform, and Kubernetes basics once Docker is
          comfortable.</li>
        </ul>'''),
            ('plan', 'A step-by-step plan to get a DevOps internship', '''
        <ol class="ig-steps">
          <li><strong>Weeks 1–2: Linux and Git every day.</strong> Use the terminal for everything, and put every
          small script in a Git repository.</li>
          <li><strong>Weeks 3–4: Docker.</strong> Containerise a small app, then run it with a database using Docker
          Compose.</li>
          <li><strong>Weeks 5–6: CI/CD.</strong> Add a GitHub Actions workflow that runs tests and a linter on every
          push, then builds the image.</li>
          <li><strong>Weeks 7–8: deploy and monitor.</strong> Deploy automatically to a cloud platform and add health
          checks and simple alerts.</li>
          <li><strong>Publish and explain.</strong> A README with a pipeline diagram for each project, and a LinkedIn
          post per milestone showing the pipeline running.</li>
          <li><strong>Weeks 8–12: apply widely and practise interviews.</strong></li>
        </ol>'''),
            ('projects', 'DevOps projects that get you shortlisted', '''
        <ul>
          <li><strong>A full CI/CD pipeline:</strong> containerise a small web app, run it with a database in Docker
          Compose, test it in GitHub Actions on every push, and deploy it with health checks.</li>
          <li><strong>Microservices behind a gateway:</strong> two small services in containers, an Nginx reverse
          proxy in front, restart policies and health checks, and the setup described in Terraform.</li>
          <li><strong>An uptime monitor with a status page:</strong> a script that checks websites, runs on a schedule
          with GitHub Actions cron, has unit tests, and publishes a public status page with downtime alerts.</li>
        </ul>
        <p>These are the three projects interns build in SkillMe's <a href="/internships/devops">remote DevOps
        internship</a>, one reviewed milestone a week over four weeks.</p>'''),
            ('certs', 'Do you need a certification for a DevOps internship?', '''
        <p>No. A working pipeline you can demo is worth more than any certificate at intern level. If you want one,
        an entry-level cloud certification such as AWS Certified Cloud Practitioner is a reasonable first step.
        Advanced certifications such as Kubernetes administrator exams are better left until after your first
        internship.</p>'''),
            ('apply', 'Where to find DevOps internships', '''
        <ul>
          <li><strong>LinkedIn Jobs, Wellfound and Internshala:</strong> search "DevOps intern", "SRE intern", "cloud
          intern" and "platform engineering intern".</li>
          <li><strong>Startups and SaaS companies:</strong> small teams often need help with pipelines and
          infrastructure and are open to interns who already have projects.</li>
          <li><strong>Cloud and DevOps consultancies:</strong> they set up infrastructure for clients and take
          interns regularly.</li>
          <li><strong>Open source:</strong> fixing CI workflows, Dockerfiles or docs in open-source projects gives you
          public, reviewed contributions.</li>
          <li><strong>Project-based remote internships:</strong> such as SkillMe's <a href="/internships/devops">DevOps
          internship</a>, open to students worldwide.</li>
        </ul>'''),
            ('interview', 'DevOps internship interview questions to prepare', '''
        <ul>
          <li>What is the difference between a container and a virtual machine?</li>
          <li>Walk me through a Dockerfile you wrote. Why are multi-stage builds useful?</li>
          <li>What is the difference between continuous integration and continuous delivery?</li>
          <li>A deploy broke production. How do you roll back, and how do you stop it happening again?</li>
          <li>What does a reverse proxy do? Why put Nginx in front of services?</li>
          <li>Which Linux commands would you use to find what is using a port, or why a process died?</li>
          <li>What happens when you type a URL into a browser? (DNS, TCP, HTTP.)</li>
          <li>Walk me through your CI/CD pipeline. What does each step check?</li>
        </ul>'''),
            ('mistakes', 'Mistakes that cost students DevOps internships', '''
        <ul>
          <li><strong>Jumping to Kubernetes first.</strong> Without solid Linux, Git and Docker, Kubernetes is hard to
          explain in an interview.</li>
          <li><strong>Committing secrets.</strong> Keep passwords and keys out of the repository and use your CI
          platform's secrets.</li>
          <li><strong>Copy-pasted pipelines you cannot explain.</strong> Be ready to explain every line.</li>
          <li><strong>No README or diagram.</strong> Reviewers will not dig through YAML to understand your project.</li>
          <li><strong>Leaving cloud resources running.</strong> Set budget alerts and clean up.</li>
        </ul>'''),
        ],
        cta_title='Build your DevOps pipeline in a remote internship',
        cta_body='SkillMe\'s 4-week remote DevOps internship has you build one of these projects with Docker, GitHub '
                 'Actions and CI/CD, one reviewed milestone a week, open to students worldwide. Top performers earn a '
                 'stipend of {stipend}.',
        faq=[
            ('Can I get a DevOps internship with no experience?',
             'Yes. You need evidence instead of experience: a project that is containerised with Docker, tested and '
             'built in CI, and deployed automatically, with a README that explains the pipeline.'),
            ('Do DevOps interns need to know coding?',
             'Yes, at a practical level. You will write Bash and Python scripts, Dockerfiles and CI workflow files, and '
             'read the application code you deploy. You do not need to be an expert developer.'),
            ('Should I learn Kubernetes for a DevOps internship?',
             'Learn Linux, Git, Docker and CI/CD first. Kubernetes basics are a plus once those are comfortable, but '
             'most intern interviews focus on the fundamentals.'),
            ('What is the difference between DevOps and SRE internships?',
             'They overlap a lot. DevOps internships lean towards pipelines and delivery; SRE internships lean towards '
             'reliability, monitoring and incident response. The same skills get you both.'),
            ('Are there remote DevOps internships?',
             'Yes. DevOps work is well suited to remote teams, and project-based programmes such as SkillMe\'s DevOps '
             'internship are fully remote and open to students in any country.'),
        ],
    ),
]
