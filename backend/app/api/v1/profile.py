"""
api/v1/profile.py — User Profile Setup & Management
Allows users to submit their personal details to build a personalized
LaTeX resume template and configure job search preferences.
"""
import json
from pathlib import Path
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.security import get_current_user_id
from app.database import get_db
from app.models.user import User

router = APIRouter(prefix="/profile", tags=["profile"])
settings = get_settings()


class EducationItem(BaseModel):
    degree: str = ""
    institution: str = ""
    year: str = ""
    gpa: Optional[str] = None


class ExperienceItem(BaseModel):
    role: str = ""
    company: str = ""
    duration: str = ""
    bullets: List[str] = []


class ProjectItem(BaseModel):
    name: str = ""
    stack: str = ""
    link: str = ""
    year: str = ""
    bullets: List[str] = []


class SkillsData(BaseModel):
    languages: List[str] = []
    frontend: List[str] = []
    backend: List[str] = []
    databases: List[str] = []
    tools: List[str] = []
    ai_ml: List[str] = []
    core_cs: List[str] = []


class UserProfileSetup(BaseModel):
    phone: str = ""
    location: str = ""
    linkedin: str = ""
    github: str = ""
    leetcode: str = ""
    portfolio: str = ""
    summary: str = ""
    education: List[EducationItem] = []
    skills: SkillsData = Field(default_factory=SkillsData)
    experience: List[ExperienceItem] = []
    projects: List[ProjectItem] = []
    achievements: List[str] = []
    target_roles: List[str] = []


def _get_profile_path(user_id: UUID) -> Path:
    return Path(settings.UPLOAD_DIR) / str(user_id) / "profile.json"


def _load_profile(user_id: UUID) -> Optional[dict]:
    path = _get_profile_path(user_id)
    if path.is_file():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


@router.get("/", response_model=dict)
async def get_profile(user_id: UUID = Depends(get_current_user_id)):
    from app.services.latex_resume import get_user_template_path
    profile = _load_profile(user_id)
    has_template = get_user_template_path(user_id).is_file()
    return {
        "has_profile": profile is not None,
        "has_template": has_template,
        "profile": profile or {},
    }


@router.post("/setup", response_model=dict)
async def setup_profile(
    data: UserProfileSetup,
    user_id: UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    user_res = await db.execute(select(User).where(User.id == user_id))
    user = user_res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    # Persist profile JSON
    profile_path = _get_profile_path(user_id)
    profile_path.parent.mkdir(parents=True, exist_ok=True)
    profile_dict = data.model_dump()
    profile_dict["email"] = user.email
    profile_dict["full_name"] = user.full_name
    profile_path.write_text(json.dumps(profile_dict, indent=2), encoding="utf-8")

    # Build skills dict
    s = data.skills
    skills_dict: dict = {}
    if s.languages:
        skills_dict["languages"] = s.languages
    if s.frontend:
        skills_dict["frameworks"] = s.frontend
    if s.backend:
        skills_dict["backend"] = s.backend
    if s.databases:
        skills_dict["databases"] = s.databases
    tools = list(s.ai_ml) + list(s.tools)
    if tools:
        skills_dict["tools"] = tools
    if s.core_cs:
        skills_dict["core_cs"] = s.core_cs

    experience = [
        {"role": e.role, "company": e.company, "duration": e.duration, "bullets": e.bullets}
        for e in data.experience if e.role or e.company
    ]
    education = [
        {"degree": e.degree, "institution": e.institution, "year": e.year, "gpa": e.gpa}
        for e in data.education if e.degree or e.institution
    ]
    projects = [
        {"name": p.name, "stack": p.stack, "link": p.link, "year": p.year, "bullets": p.bullets}
        for p in data.projects if p.name
    ]

    from app.services.latex_generator import build_latex_from_candidate_data
    from app.services.latex_resume import save_user_resume_template

    tex = build_latex_from_candidate_data(
        candidate_name=user.full_name,
        email=user.email,
        phone=data.phone,
        location=data.location,
        linkedin=data.linkedin,
        github=data.github,
        leetcode=data.leetcode,
        portfolio=data.portfolio,
        summary=data.summary,
        skills=skills_dict or None,
        experience=experience or None,
        education=education or None,
        projects=projects or None,
        achievements=data.achievements or None,
    )
    save_user_resume_template(user_id, tex)

    return {
        "message": "Profile saved and resume template generated successfully",
        "has_profile": True,
        "target_roles": data.target_roles,
    }
