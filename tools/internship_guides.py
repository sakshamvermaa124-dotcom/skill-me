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
]
