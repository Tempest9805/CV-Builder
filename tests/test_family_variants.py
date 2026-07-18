"""Job-family detection and title/summary variant selection."""

from __future__ import annotations

from cvbuilder.application.analyze_jd import analyze_job
from cvbuilder.application.resume_view import build_targeted_view

_SUPPORT_JD = """Help Desk Technician (Entry-Level, Remote)
You will answer support tickets, resolve Windows 10/11 and Microsoft 365
issues, manage users in Active Directory, and follow SLA-driven ticketing
processes. Strong communication skills, troubleshooting ability, and clear
documentation of resolutions in the knowledge base are required. Networking
basics (DNS, DHCP, VPN) and a customer service mindset. CompTIA A+ a plus."""

_QA_JD = """QA Analyst
Design test cases, execute functional testing cycles, support UAT, and manage
defect tracking in Jira with Xray. ISTQB knowledge preferred. Experience with
Postman for API testing and JMeter for performance testing."""

_GENERIC_JD = """We need a passionate person to join our wonderful team and
make an impact in a dynamic environment with growth opportunities and a
collaborative culture that values initiative."""


def test_support_family_detected_and_variant_applied(master, engine, settings):
    analysis, match = analyze_job(_SUPPORT_JD, master, engine)
    assert analysis.family == "support"
    view = build_targeted_view(master, match, "en", settings.generation,
                               family=analysis.family)
    assert view.title == "IT Support & Software Professional"
    assert "user support" in view.summary.lower()
    # Data-heavy branding must NOT lead a support application.
    assert "Data Engineer &" not in view.title


def test_qa_family_detected_with_spanish_variant(master, engine, settings):
    analysis, match = analyze_job(_QA_JD, master, engine)
    assert analysis.family == "qa"
    view = build_targeted_view(master, match, "es", settings.generation,
                               family=analysis.family)
    assert "Calidad" in view.title
    assert "validación de datos" in view.summary


def test_no_family_falls_back_to_default(master, engine, settings):
    analysis, match = analyze_job(_GENERIC_JD, master, engine)
    assert analysis.family is None
    view = build_targeted_view(master, match, "en", settings.generation,
                               family=analysis.family)
    assert view.title == master.profile.title.get("en")


def test_skill_groups_reorder_by_relevance(master, engine, settings):
    analysis, match = analyze_job(_SUPPORT_JD, master, engine)
    assert "IT support" in match.matched_keywords
    view = build_targeted_view(
        master, match, "en", settings.generation, family=analysis.family,
        relevance_terms=engine.surface_relevance(match.matched_keywords),
    )
    # Practices holds the matched support-related skills -> the group rises to
    # the top and matched skills lead it (order-only; nothing invented).
    top_category, top_skills = view.skill_groups[0]
    assert top_category == "Practices"
    assert "User support" in top_skills


_CALL_CENTER_JD = """Customer Service Representative — Call Center (Remote)
Handle inbound calls and chat support for our BPO clients. Log every case in
the CRM (Salesforce), meet SLA targets, and deliver an excellent customer
experience. Advanced English required; customer service experience preferred."""


def test_call_center_family_and_variant(master, engine, settings):
    analysis, match = analyze_job(_CALL_CENTER_JD, master, engine)
    assert analysis.family == "customer_service"
    for kw in ("Call center", "Customer service", "CRM"):
        assert kw in analysis.all_keywords, kw
    view = build_targeted_view(master, match, "en", settings.generation,
                               family=analysis.family)
    assert view.title == "Customer Support Professional · Technical Background"
    assert "service mindset" in view.summary.lower() or "customer" in view.summary.lower()
    # Dev-branded header must never lead a call-center application.
    assert "Data Engineer" not in view.title


def test_new_domain_families_detected(engine):
    cases = {
        "marketing": """Digital Marketing Specialist. Manage SEO and Google Ads
            campaigns, social media content, email marketing with Mailchimp,
            and report performance in Google Analytics.""",
        "design": """UX/UI Designer. Create wireframes and prototypes in Figma,
            maintain our design system, and deliver user experience flows.""",
        "project_management": """Project Coordinator. Drive project planning,
            budget management, risk assessment and roadmapping across Agile
            teams using Jira.""",
        "security": """SOC Analyst. Monitor SIEM (Splunk), support incident
            response, vulnerability assessment and firewall administration.
            ISO 27001 compliance a plus.""",
        "management": """Operations Coordinator. Team leadership, process
            improvement, office administration and budget control.""",
        "hr": """Talent Acquisition Specialist. Full-cycle recruiting,
            sourcing, payroll support and HRIS administration (recursos
            humanos).""",
    }
    for expected, jd in cases.items():
        analysis = engine.extract(jd)
        analysis.family = engine.detect_family(analysis, jd)
        assert analysis.family == expected, f"{expected} -> {analysis.family}"


def test_unknown_domain_falls_back_honestly(master, engine, settings):
    jd = """Head Chef for our beach resort restaurant. Menu design, kitchen
        brigade coordination, food cost control and supplier negotiation."""
    analysis, match = analyze_job(jd, master, engine)
    # No tech family claimed, low keywords -> default header + honest low match.
    assert analysis.family in (None, "management")  # 'budget/cost control' may hint ops
    assert len(analysis.all_keywords) < 5  # triggers the low-signal warning path


def test_relevant_bullets_lead_each_experience(master, engine, settings):
    analysis, match = analyze_job(_SUPPORT_JD, master, engine)
    view = build_targeted_view(
        master, match, "en", settings.generation, family=analysis.family,
        relevance_terms=engine.surface_relevance(match.matched_keywords),
    )
    blueriver = next(e for e in view.experiences if "BlueRiver" in e.company)
    # The stakeholder/documentation bullets (Communication/Documentation
    # aliases) must outrank the Bootstrap dev bullet on a support application.
    assert "Bootstrap" not in blueriver.bullets[0].text
