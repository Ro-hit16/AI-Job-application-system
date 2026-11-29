from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from app.core.logging import get_logger
from app.services.llm_service import get_llm_service

logger = get_logger(__name__)

# ─── Prompts ─────────────────────────────────────────────────────────────────

QUESTION_GENERATION_PROMPT = """You are an expert senior interviewer at a top tech company.
Generate exactly {count} highly specific interview questions for a {job_title} role at {company}.

Candidate Resume Summary:
{resume_text}

Job Description:
{job_description}

Requirements:
- {technical_count} TECHNICAL questions: specific to technologies mentioned in the resume AND job description
- {behavioral_count} BEHAVIORAL/HR questions: use STAR method format, based on candidate's actual projects
- {project_count} PROJECT-BASED questions: deep-dive into projects mentioned in the resume
- Vary difficulty: mix of easy (warm-up), medium (core), hard (senior-level)
- Reference specific technologies, companies, or projects from the candidate's resume
- Avoid generic questions — make them candidate-specific

Respond ONLY with valid JSON (no markdown, no explanation):
{{
  "questions": [
    {{
      "id": 1,
      "type": "technical",
      "category": "system_design",
      "difficulty": "medium",
      "question": "Specific candidate-tailored question here",
      "expected_keywords": ["keyword1", "keyword2"],
      "ideal_answer_points": ["point1", "point2", "point3"],
      "follow_up_pool": ["Deeper follow-up 1?", "Deeper follow-up 2?"]
    }}
  ]
}}"""

ADAPTIVE_EVALUATION_PROMPT = """You are a senior technical interviewer evaluating a candidate's answer.
Be specific, fair, and constructive.

Interview Context:
- Position: {job_title} at {company}
- Question #{question_number} of {total_questions}

Question: {question}
Type: {question_type} | Difficulty: {difficulty}
Expected Keywords: {expected_keywords}
Ideal Answer Points: {ideal_answer_points}

Candidate's Answer: {answer}

Previous Q&A context:
{conversation_history}

Pick the BEST follow-up question from this pool based on what the candidate said:
{follow_up_pool}

Respond ONLY with valid JSON:
{{
  "score": 7.5,
  "max_score": 10,
  "verdict": "Good",
  "communication_score": 8,
  "depth_score": 7,
  "accuracy_score": 7.5,
  "strengths": ["Specific strength 1", "Specific strength 2"],
  "improvements": ["Specific improvement 1"],
  "selected_follow_up": "The best follow-up question from the pool, or empty string",
  "model_answer_hint": "Key points a strong answer would cover...",
  "coaching_tip": "One actionable tip for improvement"
}}"""

FINAL_REPORT_PROMPT = """You are a senior interviewer generating a comprehensive post-interview report.

Candidate: {candidate_name}
Position: {job_title} at {company}
Resume Summary: {resume_text}

Complete Interview Q&A:
{qa_summary}

Scores: Technical={technical_score}/10, HR={hr_score}/10, Overall={overall_score}/10

Generate a detailed, actionable, candidate-specific report as JSON:
{{
  "overall_score": {overall_score},
  "technical_score": {technical_score},
  "hr_score": {hr_score},
  "communication_score": 7.5,
  "verdict": "Strong Candidate",
  "hire_recommendation": "Recommended — specific reason",
  "executive_summary": "2-3 specific sentences about THIS candidate",
  "technical_strengths": ["Specific strength from their answers"],
  "technical_weaknesses": ["Specific gap from their answers"],
  "hr_strengths": ["Specific HR strength"],
  "hr_weaknesses": ["Specific HR gap"],
  "top_skills_demonstrated": ["Skill1", "Skill2"],
  "skills_to_improve": ["Gap1", "Gap2"],
  "study_recommendations": ["Specific recommendation based on gaps"],
  "interview_tips": ["Specific tip based on how they answered"],
  "readiness_level": "junior|mid|senior",
  "next_steps": "Specific actionable next step"
}}"""


# ─── In-memory session store (use Redis in production) ───────────────────────
_sessions: dict[str, dict] = {}


def get_session(session_id: str) -> dict | None:
    return _sessions.get(session_id)


def save_session(session_id: str, data: dict) -> None:
    _sessions[session_id] = data


def delete_session(session_id: str) -> None:
    _sessions.pop(session_id, None)


def list_sessions() -> list[str]:
    return list(_sessions.keys())


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _extract_candidate_name(resume_text: str) -> str:
    lines = resume_text.strip().split("\n")
    for line in lines[:5]:
        line = line.strip()
        if line and len(line.split()) <= 4 and not any(c in line for c in ["@", "http", "linkedin", "\\"]):
            return line
    return "Candidate"


def _generate_fallback_questions(
    job_title: str,
    company: str,
    resume_text: str,
    technical_count: int = 4,
    behavioral_count: int = 2,
    project_count: int = 1,
) -> list[dict]:
    """
    Generates adaptive, resume-aware questions without LLM.
    Extracts real tech stack from resume text for relevance.
    """
    # Extract tech keywords from resume
    tech_patterns = [
        r'\b(React\.?js?|Angular|Vue\.?js?)\b',
        r'\b(Node\.?js?|Express\.?js?|FastAPI|Django|Flask|Spring)\b',
        r'\b(PostgreSQL|MongoDB|MySQL|Redis|SQLite|Cassandra)\b',
        r'\b(Docker|Kubernetes|AWS|Azure|GCP|Terraform)\b',
        r'\b(Python|JavaScript|TypeScript|Java|Go|Rust|C\+\+)\b',
        r'\b(REST|GraphQL|gRPC|WebSocket|Kafka|RabbitMQ)\b',
        r'\b(Machine Learning|TensorFlow|PyTorch|LangChain|LangGraph)\b',
        r'\b(Git|GitHub|GitLab|CI/CD|Jenkins|GitHub Actions)\b',
    ]
    tech_keywords = []
    for pat in tech_patterns:
        found = re.findall(pat, resume_text, re.IGNORECASE)
        tech_keywords.extend(found)
    tech_keywords = list(dict.fromkeys(tech_keywords))[:8]

    # Extract project names
    proj_matches = re.findall(r'\\textbf\{([^}]{5,60})\}|(?:Project|Built|Developed)[:\s]+([A-Z][^\n]{5,50})', resume_text)
    projects = [m[0].strip() or m[1].strip() for m in proj_matches if (m[0] or m[1]).strip()][:3]

    stack_str = ", ".join(tech_keywords) if tech_keywords else "modern web technologies"
    primary_lang = tech_keywords[0] if tech_keywords else "JavaScript"
    primary_db = next((k for k in tech_keywords if k in ["PostgreSQL", "MongoDB", "MySQL", "Redis"]), "PostgreSQL")
    project_name = projects[0] if projects else "your most recent project"

    questions = []
    q_id = 1

    # --- TECHNICAL QUESTIONS ---
    tech_pool = [
        {
            "type": "technical", "category": "system_design", "difficulty": "medium",
            "question": f"Given your experience with {stack_str}, how would you design a scalable real-time notification system for a platform serving 100K concurrent users? Walk me through the architecture and key design decisions.",
            "expected_keywords": ["websocket", "redis", "queue", "pub/sub", "scalability", "load balancer"],
            "ideal_answer_points": ["Event-driven architecture", "Redis Pub/Sub or Kafka for messaging", "WebSocket/SSE for real-time delivery", "Horizontal scaling strategy"],
            "follow_up_pool": [
                "How would you handle message delivery guarantees and prevent duplicate notifications?",
                "What monitoring and alerting would you set up for this system?",
                "How would you handle 10x traffic spikes — what would break first?",
            ],
        },
        {
            "type": "technical", "category": "database", "difficulty": "medium",
            "question": f"In your {job_title} work using {primary_db}, what strategies have you used to identify and fix slow queries? Walk me through a real example.",
            "expected_keywords": ["indexing", "query optimization", "explain analyze", "connection pooling", "caching", "n+1"],
            "ideal_answer_points": ["Profiling with EXPLAIN/EXPLAIN ANALYZE", "Index design strategy (composite, covering)", "N+1 query detection and prevention", "Caching hot queries with Redis"],
            "follow_up_pool": [
                "How do you decide what to cache vs what to always query fresh from the DB?",
                "Have you managed live database migrations with zero downtime?",
                "What's the difference between a composite index and a covering index?",
            ],
        },
        {
            "type": "technical", "category": "security", "difficulty": "medium",
            "question": f"Walk me through how you implement secure authentication and authorization in a {job_title} application. What specific vulnerabilities do you guard against?",
            "expected_keywords": ["jwt", "oauth", "rbac", "xss", "csrf", "sql injection", "rate limiting", "https"],
            "ideal_answer_points": ["Stateless JWT with refresh rotation and revocation", "Role-based access control (RBAC)", "Input validation and parameterized queries", "Rate limiting on auth endpoints"],
            "follow_up_pool": [
                "How do you handle JWT token refresh and revocation at scale?",
                "What is your approach to storing passwords securely?",
                "How do you protect against CSRF attacks in a SPA?",
            ],
        },
        {
            "type": "technical", "category": "architecture", "difficulty": "hard",
            "question": f"Your resume shows experience with {stack_str}. How do you approach the monolith vs microservices decision for a new product? What are the real trade-offs?",
            "expected_keywords": ["complexity", "team size", "domain boundaries", "deployment", "observability", "data consistency"],
            "ideal_answer_points": ["Start monolith, extract services when boundaries are clear", "Conway's Law — org structure mirrors architecture", "Service discovery and communication patterns", "Distributed tracing and observability"],
            "follow_up_pool": [
                "How do you maintain data consistency across microservices without distributed transactions?",
                "What's your strategy when an upstream service is down?",
                "How do you do end-to-end testing across service boundaries?",
            ],
        },
        {
            "type": "technical", "category": "concurrency", "difficulty": "medium",
            "question": f"Explain how async/await and the event loop work in {primary_lang}. Describe a real scenario where you used it to solve a performance bottleneck.",
            "expected_keywords": ["event loop", "non-blocking", "async", "await", "concurrency", "promise"],
            "ideal_answer_points": ["Event loop mechanics and non-blocking I/O", "When to use async vs sync", "Practical concurrency pattern from real project", "Error handling in async code"],
            "follow_up_pool": [
                "How do you handle race conditions in async code?",
                "When would you use worker threads vs async I/O?",
                "How do you test async functions reliably?",
            ],
        },
        {
            "type": "technical", "category": "devops", "difficulty": "easy",
            "question": f"Walk me through how you containerize and deploy a {stack_str} application. What does your CI/CD pipeline look like?",
            "expected_keywords": ["docker", "docker-compose", "ci/cd", "environment variables", "multi-stage build", "github actions"],
            "ideal_answer_points": ["Multi-stage Docker builds to minimize image size", "Docker Compose for local dev parity", "CI pipeline: lint → test → build → deploy", "Zero-downtime deployment strategy"],
            "follow_up_pool": [
                "How do you manage secrets and environment variables across environments?",
                "What goes in your .dockerignore and why?",
                "How do you roll back a bad deployment quickly?",
            ],
        },
    ]

    # --- BEHAVIORAL QUESTIONS ---
    behavioral_pool = [
        {
            "type": "hr", "category": "behavioral", "difficulty": "easy",
            "question": f"Tell me about yourself and your journey as a developer. Specifically, why are you interested in this {job_title} role at {company}?",
            "expected_keywords": ["background", "experience", "projects", "growth", "motivation", "skills"],
            "ideal_answer_points": ["Concise professional journey (2-3 min)", "Key technical achievements with impact", "Genuine motivation for this specific role/company"],
            "follow_up_pool": [
                f"What specifically about {company}'s tech stack or mission excites you?",
                "What's the biggest technical challenge you're looking to tackle in your next role?",
            ],
        },
        {
            "type": "hr", "category": "debugging", "difficulty": "medium",
            "question": "Describe the most complex technical bug or production issue you've investigated and resolved. Walk me through your diagnostic process.",
            "expected_keywords": ["debugging", "root cause", "investigation", "fix", "testing", "monitoring", "logs"],
            "ideal_answer_points": ["Clear problem statement with business impact", "Systematic debugging approach (reproduce → isolate → fix)", "Root cause identification", "Post-mortem and prevention measures"],
            "follow_up_pool": [
                "What tools did you use to diagnose the issue — logs, tracing, profiling?",
                "How did you ensure the same bug wouldn't recur?",
                "How did you communicate the outage/impact to stakeholders in real time?",
            ],
        },
        {
            "type": "hr", "category": "conflict", "difficulty": "medium",
            "question": "Tell me about a time you had a significant technical disagreement with a teammate or manager. How did you navigate it?",
            "expected_keywords": ["disagreement", "communication", "data", "evidence", "team", "resolution", "outcome"],
            "ideal_answer_points": ["Specific situation (not generic)", "Professional, evidence-based argument", "Active listening to other perspective", "Team-first resolution and outcome"],
            "follow_up_pool": [
                "What would you do differently if the same situation arose today?",
                "How do you ensure your concerns are heard without damaging working relationships?",
            ],
        },
        {
            "type": "hr", "category": "time_management", "difficulty": "easy",
            "question": "Tell me about a time you delivered a feature under a tight, non-negotiable deadline. What was your strategy and what trade-offs did you make?",
            "expected_keywords": ["prioritize", "scope", "communication", "mvp", "trade-offs", "technical debt"],
            "ideal_answer_points": ["Clear scope definition upfront", "MVP/iterative approach", "Proactive stakeholder communication", "Delivery outcome + tech debt plan"],
            "follow_up_pool": [
                "What technical debt did you take on and how did you plan to address it afterward?",
                "How did you keep stakeholders informed of progress and risks?",
            ],
        },
    ]

    # --- PROJECT QUESTIONS ---
    project_pool = [
        {
            "type": "project", "category": "deep_dive", "difficulty": "medium",
            "question": f"Let's deep-dive into {project_name}. What was the most complex technical challenge, how did you solve it, and what would you do differently with your current experience?",
            "expected_keywords": ["architecture", "challenge", "solution", "trade-off", "learning", "impact"],
            "ideal_answer_points": ["Clear project context and your role", "Specific technical challenge with constraints", "Solution approach with reasoning", "Retrospective — what you'd improve"],
            "follow_up_pool": [
                "How did you handle scaling this project as usage or data volume grew?",
                "What was your testing strategy — unit, integration, E2E?",
                f"If you rebuilt {project_name} from scratch today, what would your architecture look like?",
            ],
        },
        {
            "type": "project", "category": "impact", "difficulty": "easy",
            "question": f"Which project from your work with {stack_str} are you most proud of, and what measurable impact did it have?",
            "expected_keywords": ["impact", "metrics", "users", "performance", "revenue", "proud", "achievement"],
            "ideal_answer_points": ["Clear project description and your contribution", "Measurable impact (users, performance %, latency ms, revenue)", "What made it technically challenging", "Personal ownership and growth"],
            "follow_up_pool": [
                "How did you measure and track the project's success?",
                "What feedback did you get from users or stakeholders?",
            ],
        },
    ]

    # Select questions in order
    for pool, count in [(tech_pool, technical_count), (behavioral_pool, behavioral_count), (project_pool, project_count)]:
        for q in pool[:count]:
            q = dict(q)
            q["id"] = q_id
            questions.append(q)
            q_id += 1

    return questions


async def _generate_questions_with_llm(
    job_title: str, company: str, resume_text: str, job_description: str,
    technical_count: int, behavioral_count: int, project_count: int,
) -> list[dict] | None:
    """Try LLM-based question generation with timeout."""
    llm = get_llm_service()
    total = technical_count + behavioral_count + project_count

    prompt = QUESTION_GENERATION_PROMPT.format(
        count=total,
        job_title=job_title,
        company=company,
        resume_text=resume_text[:2000],
        job_description=job_description[:1500],
        technical_count=technical_count,
        behavioral_count=behavioral_count,
        project_count=project_count,
    )

    try:
        result = await asyncio.wait_for(
            llm.generate_structured(
                prompt=prompt,
                system_prompt="You are an expert technical interviewer. Respond ONLY with valid JSON.",
                output_schema={"questions": []},
                max_tokens=2000,
            ),
            timeout=25.0,
        )
        questions = result.get("questions", [])
        if len(questions) >= total - 1:
            for i, q in enumerate(questions, 1):
                q.setdefault("id", i)
                q.setdefault("type", "technical")
                q.setdefault("category", "general")
                q.setdefault("difficulty", "medium")
                q.setdefault("expected_keywords", [])
                q.setdefault("ideal_answer_points", [])
                q.setdefault("follow_up_pool", [])
            return questions
    except Exception as e:
        logger.info(f"LLM question generation timed out/failed ({type(e).__name__}), using adaptive fallback")
    return None


# ─── Core Interview Functions ─────────────────────────────────────────────────

async def start_interview(
    resume_text: str,
    job_title: str,
    company: str,
    job_description: str,
    technical_count: int = 4,
    hr_count: int = 2,
    user_id: str = "",
) -> dict:
    """
    Start a new interview session.
    Tries LLM-based question generation first, falls back to adaptive heuristic.
    """
    session_id = str(uuid.uuid4())
    candidate_name = _extract_candidate_name(resume_text)

    # Distribute question types
    project_count = 1 if (technical_count + hr_count) >= 5 else 0
    behavioral_count = max(1, hr_count)
    actual_technical = technical_count

    # Try LLM first, fall back to adaptive curated questions
    questions = await _generate_questions_with_llm(
        job_title=job_title, company=company, resume_text=resume_text,
        job_description=job_description, technical_count=actual_technical,
        behavioral_count=behavioral_count, project_count=project_count,
    )

    if not questions:
        questions = _generate_fallback_questions(
            job_title=job_title, company=company, resume_text=resume_text,
            technical_count=actual_technical, behavioral_count=behavioral_count,
            project_count=project_count,
        )

    first_q = questions[0]["question"]
    greeting = (
        f"Welcome to your {job_title} mock interview at {company}! 🎯\n\n"
        f"We have {len(questions)} questions covering technical depth, behavioral scenarios, "
        f"and your project experience. Take your time — quality over speed.\n\n"
        f"**Question 1 of {len(questions)} [{questions[0].get('type','technical').upper()} | "
        f"{questions[0].get('difficulty','medium').upper()}]:**\n{first_q}"
    )

    session = {
        "session_id": session_id,
        "user_id": user_id,
        "candidate_name": candidate_name,
        "job_title": job_title,
        "company": company,
        "resume_text": resume_text,
        "job_description": job_description,
        "questions": questions,
        "answers": [],
        "evaluations": [],
        "follow_ups_asked": [],
        "current_index": 0,
        "total_questions": len(questions),
        "conversation_history": [],
        "messages": [{"role": "assistant", "content": greeting}],
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "in_progress",
        "generation_method": "llm" if questions else "fallback",
    }
    save_session(session_id, session)

    return {
        "session_id": session_id,
        "status": "started",
        "total_questions": len(questions),
        "current_question_number": 1,
        "current_question": {
            "id": questions[0].get("id", 1),
            "type": questions[0].get("type", "technical"),
            "category": questions[0].get("category", "general"),
            "difficulty": questions[0].get("difficulty", "medium"),
            "question": first_q,
        },
        "job_title": job_title,
        "company": company,
        "candidate_name": candidate_name,
        "generation_method": session["generation_method"],
        "message": greeting,
    }


async def _evaluate_answer_heuristic(
    question: dict, answer: str, question_number: int, total_questions: int,
) -> dict:
    """
    Rich heuristic evaluation — far better than simple word count.
    Analyzes keyword coverage, answer structure, specificity, and depth.
    """
    words = answer.split()
    word_count = len(words)
    expected_kw = question.get("expected_keywords", [])
    ideal_points = question.get("ideal_answer_points", [])
    q_type = question.get("type", "technical")
    difficulty = question.get("difficulty", "medium")
    answer_lower = answer.lower()

    # Keyword matching
    matched_kw = [k for k in expected_kw if k.lower() in answer_lower]
    kw_ratio = len(matched_kw) / max(len(expected_kw), 1)

    # Quality signals
    has_specific_numbers = bool(re.search(r'\d+%|\d+x|\d+ms|\d+s|\d+k|\d+M|\d+\s*users|\d+\s*requests', answer))
    has_examples = any(w in answer_lower for w in [
        "example", "i built", "i designed", "we used", "in my project", "at my company",
        "i implemented", "i worked on", "in production", "at work", "our team",
    ])
    star_markers = sum(1 for w in ["situation", "task", "action", "result", "outcome", "impact", "learned"] if w in answer_lower)
    uses_technical_terms = sum(1 for kw in expected_kw if kw.lower() in answer_lower)

    # Difficulty multiplier
    diff_mult = {"easy": 0.9, "medium": 1.0, "hard": 1.1}.get(difficulty, 1.0)

    # Base score from word count + depth
    if word_count >= 150:
        base = 8.5
    elif word_count >= 100:
        base = 8.0
    elif word_count >= 60:
        base = 7.5
    elif word_count >= 30:
        base = 6.5
    elif word_count >= 15:
        base = 5.5
    else:
        base = 4.0

    # Bonuses
    bonuses = 0.0
    if kw_ratio >= 0.5: bonuses += 0.5
    if kw_ratio >= 0.75: bonuses += 0.3
    if has_specific_numbers: bonuses += 0.4
    if has_examples: bonuses += 0.3
    if q_type in ("hr", "behavioral") and star_markers >= 2: bonuses += 0.4
    if uses_technical_terms >= 3: bonuses += 0.2

    # Penalties
    penalties = 0.0
    if word_count < 20: penalties += 1.5
    elif word_count < 40 and q_type == "technical": penalties += 0.5

    score = min(10.0, max(1.0, round((base + bonuses - penalties) * diff_mult, 1)))

    # Verdict
    verdict = (
        "Exceptional" if score >= 9.0 else
        "Excellent" if score >= 8.0 else
        "Good" if score >= 7.0 else
        "Satisfactory" if score >= 6.0 else
        "Fair" if score >= 5.0 else
        "Needs Improvement"
    )

    # Strengths
    strengths = []
    if matched_kw:
        strengths.append(f"Correctly referenced key concepts: {', '.join(matched_kw[:3])}")
    if has_specific_numbers:
        strengths.append("Included quantified metrics — demonstrates impact awareness")
    if has_examples:
        strengths.append("Gave concrete real-world example from your experience")
    if q_type in ("hr", "behavioral") and star_markers >= 2:
        strengths.append("Used STAR structure effectively")
    if word_count >= 100:
        strengths.append("Well-elaborated response with good depth")
    if not strengths:
        strengths.append("Addressed the core theme of the question")

    # Improvements
    improvements = []
    missing_kw = [k for k in expected_kw if k.lower() not in answer_lower][:3]
    if missing_kw:
        improvements.append(f"Consider referencing: {', '.join(missing_kw)}")
    if not has_specific_numbers and q_type == "technical":
        improvements.append("Add quantified outcomes (e.g., 'reduced latency by 40%', 'served 50K daily users')")
    if word_count < 60:
        improvements.append("Elaborate further — aim for 100+ words with specific examples")
    if q_type in ("hr", "behavioral") and star_markers < 2:
        improvements.append("Use STAR structure: Situation → Task → Action → Result")
    if not improvements:
        improvements.append("Strong answer — ensure you can replicate this depth in a live interview")

    # Adaptive follow-up
    follow_up_pool = question.get("follow_up_pool", [])
    selected_follow_up = ""
    if follow_up_pool and score < 8.0:
        for fu in follow_up_pool:
            if any(mk.lower() in fu.lower() for mk in missing_kw):
                selected_follow_up = fu
                break
        if not selected_follow_up:
            selected_follow_up = follow_up_pool[0]

    model_hint = f"Key points to cover: {'; '.join(ideal_points)}." if ideal_points else "Strong structured response with specific examples."
    comm_score = 8.0 if word_count >= 80 and has_examples else 7.0 if word_count >= 40 else 6.0

    return {
        "score": score,
        "max_score": 10,
        "verdict": verdict,
        "communication_score": comm_score,
        "depth_score": round(min(10.0, 5.0 + kw_ratio * 3.0 + (1.0 if has_specific_numbers else 0)), 1),
        "accuracy_score": round(score, 1),
        "strengths": strengths,
        "improvements": improvements,
        "follow_up_question": selected_follow_up,
        "model_answer_hint": model_hint,
        "coaching_tip": improvements[0] if improvements else "Keep practicing with real project examples.",
        "keyword_coverage": f"{len(matched_kw)}/{len(expected_kw)} key concepts mentioned",
        "word_count": word_count,
    }


async def _evaluate_with_llm(
    question: dict, answer: str, conversation_history: list[dict],
    question_number: int, total_questions: int, job_title: str, company: str,
) -> dict | None:
    """Try LLM-based evaluation with tight timeout, fall back gracefully."""
    llm = get_llm_service()
    recent = conversation_history[-4:] if conversation_history else []
    history_str = "\n".join(
        f"Q: {h['question']}\nA: {h['answer'][:200]}...\nScore: {h['score']}/10"
        for h in recent
    ) or "First question in session"

    prompt = ADAPTIVE_EVALUATION_PROMPT.format(
        job_title=job_title, company=company,
        question_number=question_number, total_questions=total_questions,
        question=question["question"],
        question_type=question.get("type", "technical"),
        difficulty=question.get("difficulty", "medium"),
        expected_keywords=", ".join(question.get("expected_keywords", [])),
        ideal_answer_points="; ".join(question.get("ideal_answer_points", [])),
        answer=answer,
        conversation_history=history_str,
        follow_up_pool="\n".join(f"- {fu}" for fu in question.get("follow_up_pool", [])),
    )

    try:
        result = await asyncio.wait_for(
            llm.generate_structured(
                prompt=prompt,
                system_prompt="You are an expert technical interviewer. Respond ONLY with valid JSON.",
                output_schema={
                    "score": 7.0, "max_score": 10, "verdict": "Good",
                    "communication_score": 7.0, "depth_score": 7.0, "accuracy_score": 7.0,
                    "strengths": [], "improvements": [], "selected_follow_up": "",
                    "model_answer_hint": "", "coaching_tip": "",
                },
                max_tokens=600,
            ),
            timeout=12.0,
        )
        # Normalize follow_up field name
        if "selected_follow_up" in result:
            result["follow_up_question"] = result.pop("selected_follow_up", "")
        result.setdefault("follow_up_question", "")
        result.setdefault("keyword_coverage", "LLM-evaluated")
        result.setdefault("word_count", len(answer.split()))
        return result
    except Exception as e:
        logger.debug(f"LLM evaluation timeout/error ({type(e).__name__}), using heuristic")
        return None


async def submit_answer(session_id: str, answer: str) -> dict:
    """Submit an answer, get evaluation and next question."""
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session {session_id} not found or expired")

    questions = session.get("questions", [])
    curr_idx = session.get("current_index", 0)

    if curr_idx >= len(questions):
        session["status"] = "completed"
        save_session(session_id, session)
        return {
            "session_id": session_id,
            "question_number": curr_idx,
            "evaluation": {"score": 0, "max_score": 10, "verdict": "Completed", "model_answer_hint": "Interview complete!"},
            "is_complete": True,
            "next_question_number": None,
            "next_question": None,
            "remaining": 0,
            "total_questions": len(questions),
            "message": "🎉 Interview complete! Click View Full Report for comprehensive feedback.",
        }

    current_q = questions[curr_idx]
    ans_clean = answer.strip()
    question_number = curr_idx + 1

    # Try LLM evaluation first, fall back to rich heuristic
    evaluation = await _evaluate_with_llm(
        question=current_q, answer=ans_clean,
        conversation_history=session.get("conversation_history", []),
        question_number=question_number, total_questions=len(questions),
        job_title=session.get("job_title", ""), company=session.get("company", ""),
    )
    if evaluation is None:
        evaluation = await _evaluate_answer_heuristic(
            question=current_q, answer=ans_clean,
            question_number=question_number, total_questions=len(questions),
        )

    # Update conversation history for adaptive context
    session.setdefault("conversation_history", []).append({
        "question": current_q["question"][:200],
        "answer": ans_clean[:300],
        "score": evaluation.get("score", 0),
        "type": current_q.get("type"),
    })

    # Store answer and evaluation
    session["answers"].append({"question_id": current_q["id"], "answer": ans_clean})
    session["evaluations"].append(evaluation)
    session["current_index"] = curr_idx + 1

    next_idx = session["current_index"]
    is_last = next_idx >= len(questions)

    score = evaluation.get("score", 0)
    emoji = "🌟" if score >= 8 else "👍" if score >= 6 else "💡"

    if is_last:
        session["status"] = "completed"
        session["completed_at"] = datetime.now(timezone.utc).isoformat()
        next_q = None
        message = (
            f"{emoji} Score: {score}/10 — {evaluation.get('verdict','')}\n\n"
            f"**Strength:** {evaluation['strengths'][0] if evaluation.get('strengths') else 'Good effort'}\n"
            f"**Tip:** {evaluation.get('coaching_tip','Keep practicing!')}\n\n"
            "🎉 All questions answered! Click **View Full Report** for comprehensive feedback."
        )
    else:
        # Adaptive follow-up injection
        follow_up = evaluation.get("follow_up_question", "")
        already_asked = session.get("follow_ups_asked", [])

        if follow_up and score < 7.5 and follow_up not in already_asked:
            follow_up_q = {
                "id": f"{current_q['id']}_followup",
                "type": current_q.get("type", "technical"),
                "category": "follow_up",
                "difficulty": "medium",
                "question": f"**Follow-up:** {follow_up}",
                "expected_keywords": current_q.get("expected_keywords", []),
                "ideal_answer_points": [],
                "follow_up_pool": [],
                "_is_follow_up": True,
            }
            session["questions"].insert(next_idx, follow_up_q)
            session.setdefault("follow_ups_asked", []).append(follow_up)
            session["total_questions"] = len(session["questions"])

        next_q_data = session["questions"][next_idx]
        next_q = {
            "id": next_q_data.get("id", next_idx + 1),
            "type": next_q_data.get("type", "technical"),
            "category": next_q_data.get("category", "general"),
            "difficulty": next_q_data.get("difficulty", "medium"),
            "question": next_q_data["question"],
        }
        remaining = max(0, len(session["questions"]) - next_idx)
        message = (
            f"{emoji} Score: {score}/10 — {evaluation.get('verdict','')}\n\n"
            f"**Strength:** {evaluation['strengths'][0] if evaluation.get('strengths') else 'Good effort'}\n"
            f"**Improvement:** {evaluation['improvements'][0] if evaluation.get('improvements') else 'Well done'}\n\n"
            f"**Question {next_idx + 1} of {len(session['questions'])} "
            f"[{next_q['type'].upper()} | {next_q['difficulty'].upper()}]:**\n{next_q['question']}"
        )

    save_session(session_id, session)

    return {
        "session_id": session_id,
        "question_number": question_number,
        "evaluation": evaluation,
        "is_complete": is_last,
        "next_question_number": None if is_last else next_idx + 1,
        "next_question": next_q,
        "remaining": max(0, len(session.get("questions", [])) - session.get("current_index", 0)),
        "total_questions": len(session.get("questions", [])),
        "message": message,
    }


async def get_final_report(session_id: str) -> dict:
    """Generate comprehensive final report after interview completion."""
    session = get_session(session_id)
    if not session:
        raise ValueError(f"Session {session_id} not found")

    if session["status"] not in ("completed",):
        raise ValueError("Interview not completed yet — submit all answers first")

    questions = session["questions"]
    evaluations = session["evaluations"]
    answers = session["answers"]

    # Align lengths in case of mismatch
    n = min(len(questions), len(evaluations), len(answers))
    questions, evaluations, answers = questions[:n], evaluations[:n], answers[:n]

    # Score breakdown
    tech_scores = [e.get("score", 0) for q, e in zip(questions, evaluations) if q.get("type") == "technical"]
    hr_scores = [e.get("score", 0) for q, e in zip(questions, evaluations) if q.get("type") in ("hr", "behavioral")]
    project_scores = [e.get("score", 0) for q, e in zip(questions, evaluations) if q.get("type") == "project"]
    comm_scores = [e.get("communication_score", e.get("score", 0)) for e in evaluations]

    def _avg(lst): return round(sum(lst) / len(lst), 1) if lst else 0.0

    technical_avg = _avg(tech_scores)
    hr_avg = _avg(hr_scores or project_scores)
    overall_avg = _avg([s for s in tech_scores + hr_scores + project_scores if s > 0])
    comm_avg = _avg(comm_scores)

    # Build Q&A summary for LLM report
    qa_summary = ""
    for i, (q, a, e) in enumerate(zip(questions, answers, evaluations)):
        qa_summary += (
            f"\nQ{i+1} [{q.get('type','').upper()}|{q.get('difficulty','').upper()}]: {q['question'][:200]}\n"
            f"A: {a['answer'][:300]}\n"
            f"Score: {e.get('score',0)}/10 | Verdict: {e.get('verdict','')} | Coverage: {e.get('keyword_coverage','')}\n"
        )

    # Try LLM for personalized report
    llm = get_llm_service()
    report = None
    try:
        report_prompt = FINAL_REPORT_PROMPT.format(
            candidate_name=session.get("candidate_name", "Candidate"),
            resume_text=session["resume_text"][:1500],
            job_title=session["job_title"],
            company=session["company"],
            qa_summary=qa_summary[:3500],
            technical_score=technical_avg,
            hr_score=hr_avg,
            overall_score=overall_avg,
        )
        report = await asyncio.wait_for(
            llm.generate_structured(
                prompt=report_prompt,
                system_prompt="You are an expert interviewer generating a final interview report. Respond ONLY with valid JSON.",
                output_schema={
                    "overall_score": overall_avg, "technical_score": technical_avg,
                    "hr_score": hr_avg, "communication_score": comm_avg,
                    "verdict": "Good Candidate", "hire_recommendation": "Recommended",
                    "executive_summary": "", "technical_strengths": [],
                    "technical_weaknesses": [], "hr_strengths": [], "hr_weaknesses": [],
                    "top_skills_demonstrated": [], "skills_to_improve": [],
                    "study_recommendations": [], "interview_tips": [],
                    "readiness_level": "mid", "next_steps": "",
                },
                max_tokens=1200,
            ),
            timeout=20.0,
        )
    except Exception as e:
        logger.info(f"LLM report generation failed ({type(e).__name__}), using rich heuristic")

    if not report:
        # Rich fallback report built from actual evaluations
        all_strengths = [s for e in evaluations for s in e.get("strengths", [])]
        all_improvements = [s for e in evaluations for s in e.get("improvements", [])]
        all_coaching = [e.get("coaching_tip", "") for e in evaluations if e.get("coaching_tip")]

        report = {
            "overall_score": overall_avg,
            "technical_score": technical_avg,
            "hr_score": hr_avg,
            "communication_score": comm_avg,
            "verdict": _get_verdict(overall_avg),
            "hire_recommendation": (
                "Strongly Recommended" if overall_avg >= 8.0
                else "Recommended" if overall_avg >= 6.5
                else "Recommended with Reservations" if overall_avg >= 5.0
                else "Not Recommended at this time"
            ),
            "executive_summary": (
                f"{session.get('candidate_name','Candidate')} demonstrated "
                f"{'strong' if overall_avg >= 7.5 else 'solid' if overall_avg >= 6.0 else 'developing'} "
                f"proficiency across {n} interview questions for the {session['job_title']} role at {session['company']}. "
                f"Technical depth scored {technical_avg}/10 and communication {comm_avg}/10, "
                f"resulting in an overall assessment of {overall_avg}/10."
            ),
            "technical_strengths": list(dict.fromkeys(all_strengths))[:4] or ["Demonstrated foundational technical knowledge"],
            "technical_weaknesses": list(dict.fromkeys(all_improvements))[:3] or ["Continue deepening technical expertise"],
            "hr_strengths": ["Clear and professional communication", "Structured approach to answers"] if hr_avg >= 7 else ["Engaged thoughtfully with behavioral questions"],
            "hr_weaknesses": ["Use STAR method more consistently", "Include more quantified outcomes"] if hr_avg < 7 else ["Strong HR responses overall"],
            "top_skills_demonstrated": ["Technical problem solving", "Communication", "Project experience"],
            "skills_to_improve": list(dict.fromkeys(all_improvements))[:3] or ["System design depth", "Quantified impact metrics"],
            "study_recommendations": list(dict.fromkeys(all_coaching))[:3] or [
                "Practice mock interviews with the STAR method for behavioral questions",
                "Review system design patterns (caching, queuing, sharding)",
                "Quantify your project achievements with real metrics",
            ],
            "interview_tips": [
                "Always quantify your impact: %, ms, users, revenue",
                "Reference actual project examples — avoid hypotheticals",
                "For technical questions: explain trade-offs, not just solutions",
            ],
            "readiness_level": "senior" if overall_avg >= 8.5 else "mid" if overall_avg >= 6.5 else "junior",
            "next_steps": (
                f"Focus on {'deepening system design knowledge' if technical_avg < hr_avg else 'improving behavioral storytelling with STAR method'} "
                "before your next interview."
            ),
        }

    full_report = {
        "session_id": session_id,
        "job_title": session["job_title"],
        "company": session["company"],
        "candidate_name": session.get("candidate_name", "Candidate"),
        "started_at": session["started_at"],
        "completed_at": session.get("completed_at", datetime.now(timezone.utc).isoformat()),
        "total_questions": n,
        "technical_questions": len(tech_scores),
        "hr_questions": len(hr_scores),
        "project_questions": len(project_scores),
        "scores": {
            "overall": overall_avg,
            "technical": technical_avg,
            "hr": hr_avg,
            "communication": comm_avg,
        },
        "question_breakdown": [
            {
                "number": i + 1,
                "type": q.get("type"),
                "category": q.get("category", "general"),
                "difficulty": q.get("difficulty"),
                "question": q["question"],
                "your_answer": a["answer"],
                "score": e.get("score", 0),
                "verdict": e.get("verdict", ""),
                "communication_score": e.get("communication_score", 0),
                "depth_score": e.get("depth_score", 0),
                "strengths": e.get("strengths", []),
                "improvements": e.get("improvements", []),
                "model_answer_hint": e.get("model_answer_hint", ""),
                "coaching_tip": e.get("coaching_tip", ""),
                "keyword_coverage": e.get("keyword_coverage", ""),
            }
            for i, (q, a, e) in enumerate(zip(questions, answers, evaluations))
        ],
        **report,
    }

    # Email notification (best-effort, non-blocking)
    try:
        from app.services.notification_service import get_notification_service
        notif = get_notification_service()
        await notif.send_email(
            subject=f"Mock Interview Report — {session['job_title']} at {session['company']} — Score: {overall_avg}/10",
            body=_build_email_report(full_report),
        )
    except Exception as e:
        logger.debug(f"Email report notification failed: {e}")

    return full_report


def _get_verdict(score: float) -> str:
    if score >= 9.0: return "Exceptional Candidate"
    if score >= 8.0: return "Excellent Candidate"
    if score >= 7.0: return "Strong Candidate"
    if score >= 6.0: return "Good Candidate"
    if score >= 5.0: return "Average Candidate"
    if score >= 4.0: return "Below Average"
    return "Needs Significant Improvement"


def _build_email_report(report: dict) -> str:
    score = report["scores"]["overall"]
    color = "#16a34a" if score >= 7 else "#d97706" if score >= 5 else "#dc2626"
    readiness_badge = {
        "senior": "🔵 Senior Ready", "mid": "🟢 Mid-Level Ready", "junior": "🟡 Junior Level",
    }.get(report.get("readiness_level", "mid"), "🟢 Mid-Level Ready")

    breakdown_html = ""
    for q in report.get("question_breakdown", []):
        q_color = "#16a34a" if q["score"] >= 7 else "#d97706" if q["score"] >= 5 else "#dc2626"
        breakdown_html += f"""
        <tr>
          <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;font-weight:600">
            Q{q['number']} <span style="font-weight:400;color:#6b7280;font-size:11px">[{q.get('type','').upper()} | {q.get('difficulty','').upper()}]</span>
          </td>
          <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;font-size:13px">{q['question'][:100]}...</td>
          <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;text-align:center;font-weight:bold;color:{q_color}">{q['score']}/10</td>
          <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb">{q['verdict']}</td>
          <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;font-size:12px;color:#6b7280">{q.get('coaching_tip','')[:60]}</td>
        </tr>"""

    return f"""
    <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;max-width:750px;margin:auto;color:#111827">
      <div style="background:#1e40af;padding:28px 32px;border-radius:12px 12px 0 0">
        <h1 style="color:white;margin:0;font-size:22px">🎯 Mock Interview Report</h1>
        <p style="color:#bfdbfe;margin:6px 0 0">{report.get('candidate_name','')} — {report['job_title']} at {report['company']}</p>
      </div>
      <div style="background:#f0f9ff;padding:24px 32px;border:1px solid #bae6fd">
        <div style="font-size:40px;font-weight:800;color:{color}">{score}/10</div>
        <p style="margin:4px 0"><strong>Verdict:</strong> {report.get('verdict','')}</p>
        <p style="margin:4px 0"><strong>Recommendation:</strong> {report.get('hire_recommendation','')}</p>
        <p style="margin:4px 0">{readiness_badge} &nbsp;|&nbsp; Technical: {report['scores']['technical']}/10 &nbsp;|&nbsp; HR: {report['scores']['hr']}/10 &nbsp;|&nbsp; Communication: {report['scores']['communication']}/10</p>
      </div>
      <div style="padding:24px 32px;border:1px solid #e5e7eb;border-top:0">
        <p style="color:#374151;line-height:1.6">{report.get('executive_summary','')}</p>
        <h3>Question-by-Question Breakdown</h3>
        <table style="width:100%;border-collapse:collapse;font-size:13px">
          <tr style="background:#f3f4f6">
            <th style="padding:10px 12px;text-align:left">#</th>
            <th style="padding:10px 12px;text-align:left">Question</th>
            <th style="padding:10px 12px;text-align:center">Score</th>
            <th style="padding:10px 12px;text-align:left">Verdict</th>
            <th style="padding:10px 12px;text-align:left">Coaching</th>
          </tr>
          {breakdown_html}
        </table>
        <h3>Technical Strengths</h3>
        <ul>{''.join(f'<li>{s}</li>' for s in report.get('technical_strengths',[]))}</ul>
        <h3>Areas to Improve</h3>
        <ul>{''.join(f'<li>{s}</li>' for s in report.get('technical_weaknesses',[]))}</ul>
        <h3>Study Recommendations</h3>
        <ol>{''.join(f'<li>{s}</li>' for s in report.get('study_recommendations',[]))}</ol>
        <h3>Interview Tips</h3>
        <ul>{''.join(f'<li>{s}</li>' for s in report.get('interview_tips',[]))}</ul>
        <div style="background:#fef9c3;border:1px solid #fef08a;border-radius:8px;padding:16px;margin-top:20px">
          <strong>Next Steps:</strong> {report.get('next_steps','')}
        </div>
      </div>
      <p style="color:#9ca3af;font-size:11px;text-align:center;margin-top:16px">
        Generated by Multi-Agent Job Application System &bull; {datetime.now().strftime('%Y-%m-%d %H:%M')}
      </p>
    </div>"""
