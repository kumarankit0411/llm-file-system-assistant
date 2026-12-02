#!/usr/bin/env python3
"""Generate sample resumes as PDF, DOCX and TXT.

Run from the project root:

    python scripts/generate_resumes.py

Output goes to sample_data/resumes/.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
)

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "sample_data" / "resumes"


RESUMES = [
    {
        "filename": "resume_john_doe.pdf",
        "name": "John Doe",
        "title": "Senior Python Backend Engineer",
        "contact": "San Francisco, CA | john.doe@example.com | (415) 555-0134 | github.com/johndoe",
        "summary": (
            "Backend engineer with 8+ years of experience designing production Python "
            "services. Specialises in API design, relational databases and cloud "
            "deployments on AWS. Comfortable leading migrations and mentoring engineers."
        ),
        "skills": [
            "Python", "FastAPI", "Django", "PostgreSQL", "Redis", "AWS",
            "Docker", "Kubernetes", "Celery", "REST APIs", "CI/CD",
        ],
        "experience": [
            {
                "role": "Senior Backend Engineer",
                "company": "Acme Cloud",
                "dates": "2021 - Present",
                "bullets": [
                    "Led the migration of a Django monolith to FastAPI services, cutting p95 latency by 42%.",
                    "Designed a multi-tenant billing system handling 2 million events per day.",
                    "Mentored four engineers and introduced API contract testing with pytest.",
                ],
            },
            {
                "role": "Backend Engineer",
                "company": "Nimbus Labs",
                "dates": "2018 - 2021",
                "bullets": [
                    "Built asynchronous job pipelines with Celery and Redis for report generation.",
                    "Tuned PostgreSQL queries and indexes, reducing slow-query volume by 60%.",
                    "Owned on-call rotation and incident reviews for the payments API.",
                ],
            },
            {
                "role": "Junior Python Developer",
                "company": "Bright Apps",
                "dates": "2016 - 2018",
                "bullets": [
                    "Developed REST endpoints and integration tests for a customer portal.",
                    "Automated deployments with GitHub Actions and Docker.",
                ],
            },
        ],
        "education": ["B.S. Computer Science, University of California, Davis, 2016"],
        "certifications": ["AWS Certified Developer - Associate"],
    },
    {
        "filename": "resume_priya_sharma.docx",
        "name": "Priya Sharma",
        "title": "Data Scientist",
        "contact": "New York, NY | priya.sharma@example.com | (212) 555-0188 | linkedin.com/in/priyasharma",
        "summary": (
            "Data scientist with 5 years of experience turning messy product data into "
            "models and decisions. Strong in Python, experimentation and predictive "
            "modelling, with hands-on ownership of data pipelines from ingestion to dashboard."
        ),
        "skills": [
            "Python", "pandas", "NumPy", "scikit-learn", "TensorFlow", "SQL",
            "Airflow", "Tableau", "A/B testing", "Statistics",
        ],
        "experience": [
            {
                "role": "Data Scientist",
                "company": "Finlytics",
                "dates": "2021 - Present",
                "bullets": [
                    "Built a customer churn model with 0.89 AUC, used by the retention team each quarter.",
                    "Designed and analysed A/B tests for pricing changes across 300,000 users.",
                    "Owned Airflow pipelines that refresh features and dashboards daily.",
                ],
            },
            {
                "role": "Data Analyst",
                "company": "RetailPulse",
                "dates": "2019 - 2021",
                "bullets": [
                    "Wrote SQL models for cohort and basket analysis used in weekly planning.",
                    "Built Tableau dashboards that replaced a manual spreadsheet reporting process.",
                ],
            },
        ],
        "education": [
            "M.S. Data Science, New York University, 2019",
            "B.Tech Information Technology, University of Pune, 2017",
        ],
        "certifications": ["TensorFlow Developer Certificate"],
    },
    {
        "filename": "resume_marcus_lee.pdf",
        "name": "Marcus Lee",
        "title": "Senior Platform / DevOps Engineer",
        "contact": "Seattle, WA | marcus.lee@example.com | (206) 555-0142 | github.com/marcuslee",
        "summary": (
            "Platform engineer with 7 years of experience running reliable cloud "
            "infrastructure. Focused on Kubernetes, infrastructure as code and "
            "observability. Enjoys reducing operational toil for product teams."
        ),
        "skills": [
            "AWS", "Kubernetes", "Terraform", "Docker", "Go", "Prometheus",
            "Grafana", "GitHub Actions", "Linux", "Argo CD",
        ],
        "experience": [
            {
                "role": "Senior Platform Engineer",
                "company": "Orbit Systems",
                "dates": "2020 - Present",
                "bullets": [
                    "Migrated 60 services from EC2 to Amazon EKS with zero customer downtime.",
                    "Built reusable Terraform modules adopted by five product teams.",
                    "Introduced Prometheus and Grafana dashboards, reducing mean time to detect by 35%.",
                ],
            },
            {
                "role": "DevOps Engineer",
                "company": "CloudKite",
                "dates": "2017 - 2020",
                "bullets": [
                    "Automated CI/CD pipelines with GitHub Actions and Argo CD.",
                    "Implemented autoscaling policies that reduced monthly compute spend by 18%.",
                    "Participated in a 24/7 on-call rotation and wrote incident runbooks.",
                ],
            },
        ],
        "education": ["B.S. Information Systems, University of Washington, 2017"],
        "certifications": [
            "Certified Kubernetes Administrator (CKA)",
            "AWS Certified Solutions Architect - Associate",
        ],
    },
    {
        "filename": "resume_ana_torres.docx",
        "name": "Ana Torres",
        "title": "Frontend Engineer",
        "contact": "Austin, TX | ana.torres@example.com | (512) 555-0166 | anatorres.dev",
        "summary": (
            "Frontend engineer with 4 years of experience building accessible, "
            "fast user interfaces. Strong in React and TypeScript, with a design "
            "background that helps bridge product and engineering."
        ),
        "skills": [
            "React", "TypeScript", "JavaScript", "Next.js", "Redux",
            "HTML", "CSS", "Jest", "Playwright", "Accessibility",
        ],
        "experience": [
            {
                "role": "Frontend Engineer",
                "company": "Lumen Health",
                "dates": "2022 - Present",
                "bullets": [
                    "Rebuilt the patient portal in React and TypeScript, improving Core Web Vitals.",
                    "Created accessible form components that passed an external WCAG 2.1 audit.",
                    "Added Playwright end-to-end tests for the appointment booking flow.",
                ],
            },
            {
                "role": "Frontend Developer",
                "company": "Studio North",
                "dates": "2020 - 2022",
                "bullets": [
                    "Delivered marketing sites with Next.js and a headless CMS.",
                    "Collaborated with designers to ship a reusable component library.",
                ],
            },
        ],
        "education": ["B.A. Interaction Design, Rhode Island School of Design, 2020"],
        "certifications": [],
    },
    {
        "filename": "resume_david_kim.txt",
        "name": "David Kim",
        "title": "Machine Learning Engineer",
        "contact": "San Jose, CA | david.kim@example.com | (408) 555-0119 | github.com/davidkim",
        "summary": (
            "Machine learning engineer with 6 years of experience shipping models "
            "to production. Recent work focuses on retrieval-augmented generation, "
            "LLM evaluation and low-latency inference."
        ),
        "skills": [
            "Python", "PyTorch", "LLMs", "RAG", "LangChain", "Hugging Face",
            "pgvector", "Pinecone", "FastAPI", "Docker", "AWS",
        ],
        "experience": [
            {
                "role": "Machine Learning Engineer",
                "company": "Quill AI",
                "dates": "2021 - Present",
                "bullets": [
                    "Built a RAG assistant over 200,000 internal documents with citation support.",
                    "Created an evaluation harness that caught regressions before release.",
                    "Reduced inference latency by 30% through batching and caching.",
                ],
            },
            {
                "role": "Machine Learning Engineer",
                "company": "SignalWorks",
                "dates": "2019 - 2021",
                "bullets": [
                    "Trained recommendation models with PyTorch and deployed them behind FastAPI.",
                    "Built feature pipelines that processed 50 million events per week.",
                ],
            },
        ],
        "education": [
            "M.S. Computer Science, Georgia Institute of Technology, 2019",
            "B.S. Computer Science, KAIST, 2017",
        ],
        "certifications": ["AWS Certified Machine Learning - Specialty"],
    },
    {
        "filename": "resume_sofia_ivanova.txt",
        "name": "Sofia Ivanova",
        "title": "Lead Java Backend Engineer",
        "contact": "Chicago, IL | sofia.ivanova@example.com | (312) 555-0170 | linkedin.com/in/sofiaivanova",
        "summary": (
            "Backend engineer with 9 years of experience building high-throughput "
            "financial systems in Java. Leads small teams and enjoys mentoring. "
            "Also writes Python automation scripts for release and data tasks."
        ),
        "skills": [
            "Java", "Spring Boot", "Kafka", "PostgreSQL", "AWS", "Docker",
            "Kubernetes", "Microservices", "JUnit", "Python automation",
        ],
        "experience": [
            {
                "role": "Lead Java Engineer",
                "company": "PayFlow",
                "dates": "2019 - Present",
                "bullets": [
                    "Led a team of six engineers rebuilding the payments ledger on Kafka.",
                    "Designed idempotent consumers that eliminated duplicate settlement events.",
                    "Introduced contract tests and a shared JUnit test harness.",
                ],
            },
            {
                "role": "Senior Java Developer",
                "company": "CoreBank",
                "dates": "2015 - 2019",
                "bullets": [
                    "Built Spring Boot services for account transfers and reconciliation.",
                    "Migrated batch jobs from a legacy scheduler to Kubernetes CronJobs.",
                ],
            },
        ],
        "education": ["M.S. Software Engineering, Sofia University, 2014"],
        "certifications": ["Oracle Certified Professional: Java SE 11 Developer"],
    },
]


def render_txt(resume: dict, path: Path) -> None:
    lines = [
        resume["name"].upper(),
        resume["title"],
        resume["contact"],
        "",
        "PROFESSIONAL SUMMARY",
        resume["summary"],
        "",
        "CORE SKILLS",
        ", ".join(resume["skills"]),
        "",
        "EXPERIENCE",
    ]
    for job in resume["experience"]:
        lines.append(f"{job['role']} | {job['company']} | {job['dates']}")
        lines.extend(f"- {bullet}" for bullet in job["bullets"])
        lines.append("")

    lines.append("EDUCATION")
    lines.extend(f"- {item}" for item in resume["education"])

    if resume["certifications"]:
        lines.extend(["", "CERTIFICATIONS"])
        lines.extend(f"- {item}" for item in resume["certifications"])

    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def render_docx(resume: dict, path: Path) -> None:
    document = Document()

    for section in document.sections:
        section.top_margin = Inches(0.7)
        section.bottom_margin = Inches(0.7)
        section.left_margin = Inches(0.8)
        section.right_margin = Inches(0.8)

    document.add_heading(resume["name"], level=0)

    role = document.add_paragraph()
    role_run = role.add_run(resume["title"])
    role_run.bold = True
    role_run.font.size = Pt(12)

    contact = document.add_paragraph(resume["contact"])
    contact.runs[0].font.size = Pt(9)
    contact.runs[0].font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    document.add_heading("Professional Summary", level=1)
    document.add_paragraph(resume["summary"])

    document.add_heading("Core Skills", level=1)
    document.add_paragraph(" • ".join(resume["skills"]))

    document.add_heading("Experience", level=1)
    for job in resume["experience"]:
        heading = document.add_paragraph()
        bold = heading.add_run(f"{job['role']} — {job['company']}")
        bold.bold = True
        dates = heading.add_run(f"  ({job['dates']})")
        dates.italic = True
        for bullet in job["bullets"]:
            document.add_paragraph(bullet, style="List Bullet")

    document.add_heading("Education", level=1)
    for item in resume["education"]:
        document.add_paragraph(item, style="List Bullet")

    if resume["certifications"]:
        document.add_heading("Certifications", level=1)
        for item in resume["certifications"]:
            document.add_paragraph(item, style="List Bullet")

    document.core_properties.title = f"{resume['name']} - Resume"
    document.core_properties.author = resume["name"]
    document.save(path)


def render_pdf(resume: dict, path: Path) -> None:
    document = SimpleDocTemplate(
        str(path),
        pagesize=LETTER,
        leftMargin=0.7 * inch,
        rightMargin=0.7 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"{resume['name']} - Resume",
        author=resume["name"],
    )

    name_style = ParagraphStyle(
        "Name",
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=24,
        textColor=colors.HexColor("#111827"),
        spaceAfter=2,
    )
    title_style = ParagraphStyle(
        "JobTitle",
        fontName="Helvetica",
        fontSize=11.5,
        leading=14,
        textColor=colors.HexColor("#374151"),
        spaceAfter=2,
    )
    contact_style = ParagraphStyle(
        "Contact",
        fontName="Helvetica",
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#6b7280"),
        spaceAfter=2,
    )
    section_style = ParagraphStyle(
        "Section",
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=13,
        textColor=colors.HexColor("#1d4ed8"),
        spaceBefore=9,
        spaceAfter=3,
    )
    body_style = ParagraphStyle(
        "Body",
        fontName="Helvetica",
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#1f2937"),
        spaceAfter=3,
    )
    job_style = ParagraphStyle(
        "Job",
        parent=body_style,
        fontSize=10,
        spaceBefore=3,
        spaceAfter=2,
    )
    bullet_style = ParagraphStyle(
        "Bullet",
        parent=body_style,
        leftIndent=12,
        bulletIndent=2,
        spaceAfter=2,
    )

    story = [
        Paragraph(escape(resume["name"]), name_style),
        Paragraph(escape(resume["title"]), title_style),
        Paragraph(escape(resume["contact"]), contact_style),
        Spacer(1, 4),
        HRFlowable(width="100%", thickness=0.7, color=colors.HexColor("#d1d5db")),
    ]

    def section(title: str) -> None:
        story.append(Paragraph(title.upper(), section_style))

    section("Professional Summary")
    story.append(Paragraph(escape(resume["summary"]), body_style))

    section("Core Skills")
    story.append(Paragraph(escape(" • ".join(resume["skills"])), body_style))

    section("Experience")
    for job in resume["experience"]:
        header = (
            f"<b>{escape(job['role'])}</b> — {escape(job['company'])} "
            f"<i>({escape(job['dates'])})</i>"
        )
        story.append(Paragraph(header, job_style))
        for bullet in job["bullets"]:
            story.append(Paragraph(escape(bullet), bullet_style, bulletText="•"))
        story.append(Spacer(1, 3))

    section("Education")
    for item in resume["education"]:
        story.append(Paragraph(escape(item), bullet_style, bulletText="•"))

    if resume["certifications"]:
        section("Certifications")
        for item in resume["certifications"]:
            story.append(Paragraph(escape(item), bullet_style, bulletText="•"))

    document.build(story)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    renderers = {
        ".pdf": render_pdf,
        ".docx": render_docx,
        ".txt": render_txt,
    }

    print(f"Generating {len(RESUMES)} resumes in {OUTPUT_DIR}\n")
    for resume in RESUMES:
        path = OUTPUT_DIR / resume["filename"]
        renderers[path.suffix](resume, path)
        print(f"  {path.name:<32} {path.stat().st_size:>7} bytes")

    print(f"\nDone. Generated {len(RESUMES)} files.")


if __name__ == "__main__":
    main()