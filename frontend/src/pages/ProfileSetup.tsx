// src/pages/ProfileSetup.tsx
// Multi-step profile onboarding wizard for new users
import { useState } from "react";
import {
  UserIcon, GraduationCapIcon, CodeIcon, BriefcaseIcon, FolderIcon,
  TrophyIcon, ChevronRightIcon, ChevronLeftIcon, CheckCircleIcon,
  PlusIcon, TrashIcon, BrainIcon, SparklesIcon
} from "lucide-react";
import { profileApi } from "../api/client";

const STEPS = [
  { id: 1, title: "Personal Info", icon: UserIcon, desc: "Contact & links" },
  { id: 2, title: "Education", icon: GraduationCapIcon, desc: "Academic background" },
  { id: 3, title: "Skills", icon: CodeIcon, desc: "Technical expertise" },
  { id: 4, title: "Experience", icon: BriefcaseIcon, desc: "Work history" },
  { id: 5, title: "Projects", icon: FolderIcon, desc: "Portfolio work" },
  { id: 6, title: "Achievements", icon: TrophyIcon, desc: "Awards & strengths" },
];

function StepIndicator({ current, total }: { current: number; total: number }) {
  return (
    <div className="flex items-center gap-1 mb-8">
      {STEPS.map((step, i) => {
        const done = current > step.id;
        const active = current === step.id;
        const Icon = step.icon;
        return (
          <div key={step.id} className="flex items-center flex-1">
            <div className="flex flex-col items-center flex-1">
              <div
                className={`w-9 h-9 rounded-full flex items-center justify-center transition-all ${
                  done
                    ? "bg-green-500 text-white"
                    : active
                    ? "bg-blue-600 text-white ring-4 ring-blue-100"
                    : "bg-gray-100 text-gray-400"
                }`}
              >
                {done ? <CheckCircleIcon className="w-5 h-5" /> : <Icon className="w-4 h-4" />}
              </div>
              <span className={`text-[10px] mt-1 font-medium hidden sm:block ${active ? "text-blue-600" : done ? "text-green-600" : "text-gray-400"}`}>
                {step.title}
              </span>
            </div>
            {i < STEPS.length - 1 && (
              <div className={`h-0.5 flex-1 mx-1 transition-all ${done ? "bg-green-400" : "bg-gray-200"}`} />
            )}
          </div>
        );
      })}
    </div>
  );
}

// Suppress unused param warning — `total` is kept for future use
void (0 as unknown as typeof StepIndicator);

function FieldLabel({ children, optional }: { children: React.ReactNode; optional?: boolean }) {
  return (
    <label className="block text-sm font-medium text-gray-700 mb-1">
      {children}
      {optional && <span className="text-gray-400 font-normal ml-1">(optional)</span>}
    </label>
  );
}

function Input({ ...props }: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      {...props}
      className={`w-full border border-gray-200 rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white ${props.className ?? ""}`}
    />
  );
}

function Textarea({ ...props }: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      {...props}
      className={`w-full border border-gray-200 rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 bg-white resize-y ${props.className ?? ""}`}
    />
  );
}

function TagInput({ label, value, onChange, placeholder }: {
  label: string;
  value: string[];
  onChange: (v: string[]) => void;
  placeholder?: string;
}) {
  const [input, setInput] = useState("");

  const add = () => {
    const trimmed = input.trim();
    if (trimmed && !value.includes(trimmed)) {
      onChange([...value, trimmed]);
    }
    setInput("");
  };

  const remove = (item: string) => onChange(value.filter(v => v !== item));

  return (
    <div>
      <FieldLabel optional>{label}</FieldLabel>
      <div className="flex gap-2 mb-2">
        <Input
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); } }}
          placeholder={placeholder ?? `Add ${label.toLowerCase()}...`}
          className="flex-1"
        />
        <button
          type="button"
          onClick={add}
          className="px-3 py-2 bg-blue-600 text-white rounded-lg text-sm hover:bg-blue-700 shrink-0"
        >
          Add
        </button>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {value.map(item => (
          <span
            key={item}
            className="inline-flex items-center gap-1 px-2.5 py-1 bg-blue-50 text-blue-700 text-xs rounded-lg border border-blue-100 font-medium"
          >
            {item}
            <button type="button" onClick={() => remove(item)} className="text-blue-400 hover:text-blue-700 ml-0.5">×</button>
          </span>
        ))}
      </div>
    </div>
  );
}

export default function ProfileSetup({ onComplete }: { onComplete: () => void }) {
  const [step, setStep] = useState(1);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  // Step 1: Personal
  const [phone, setPhone] = useState("");
  const [location, setLocation] = useState("");
  const [linkedin, setLinkedin] = useState("");
  const [github, setGithub] = useState("");
  const [leetcode, setLeetcode] = useState("");
  const [portfolio, setPortfolio] = useState("");
  const [summary, setSummary] = useState("");
  const [targetRoles, setTargetRoles] = useState<string[]>([]);

  // Step 2: Education
  const [education, setEducation] = useState([
    { degree: "", institution: "", year: "", gpa: "" }
  ]);

  // Step 3: Skills
  const [skills, setSkills] = useState({
    languages: [] as string[],
    frontend: [] as string[],
    backend: [] as string[],
    databases: [] as string[],
    tools: [] as string[],
    ai_ml: [] as string[],
    core_cs: [] as string[],
  });

  // Step 4: Experience
  const [experience, setExperience] = useState([
    { role: "", company: "", duration: "", bullets: ["", ""] }
  ]);

  // Step 5: Projects
  const [projects, setProjects] = useState([
    { name: "", stack: "", link: "", year: "", bullets: ["", ""] }
  ]);

  // Step 6: Achievements
  const [achievements, setAchievements] = useState<string[]>([""]);

  const addEdu = () => setEducation([...education, { degree: "", institution: "", year: "", gpa: "" }]);
  const removeEdu = (i: number) => setEducation(education.filter((_, idx) => idx !== i));
  const updateEdu = (i: number, field: string, val: string) => {
    const copy = [...education];
    (copy[i] as Record<string, string>)[field] = val;
    setEducation(copy);
  };

  const addExp = () => setExperience([...experience, { role: "", company: "", duration: "", bullets: ["", ""] }]);
  const removeExp = (i: number) => setExperience(experience.filter((_, idx) => idx !== i));
  const updateExp = (i: number, field: string, val: string) => {
    const copy = [...experience];
    (copy[i] as unknown as Record<string, string>)[field] = val;
    setExperience(copy);
  };
  const updateExpBullet = (i: number, bi: number, val: string) => {
    const copy = [...experience];
    copy[i].bullets[bi] = val;
    setExperience(copy);
  };
  const addExpBullet = (i: number) => {
    const copy = [...experience];
    copy[i].bullets.push("");
    setExperience(copy);
  };

  const addProj = () => setProjects([...projects, { name: "", stack: "", link: "", year: "", bullets: ["", ""] }]);
  const removeProj = (i: number) => setProjects(projects.filter((_, idx) => idx !== i));
  const updateProj = (i: number, field: string, val: string) => {
    const copy = [...projects];
    (copy[i] as unknown as Record<string, string>)[field] = val;
    setProjects(copy);
  };
  const updateProjBullet = (i: number, bi: number, val: string) => {
    const copy = [...projects];
    copy[i].bullets[bi] = val;
    setProjects(copy);
  };
  const addProjBullet = (i: number) => {
    const copy = [...projects];
    copy[i].bullets.push("");
    setProjects(copy);
  };

  const handleSubmit = async () => {
    setLoading(true);
    setError("");
    try {
      await profileApi.setup({
        phone, location, linkedin, github, leetcode, portfolio, summary,
        target_roles: targetRoles,
        education: education.filter(e => e.degree || e.institution),
        skills,
        experience: experience
          .filter(e => e.role || e.company)
          .map(e => ({ ...e, bullets: e.bullets.filter(b => b.trim()) })),
        projects: projects
          .filter(p => p.name)
          .map(p => ({ ...p, bullets: p.bullets.filter(b => b.trim()) })),
        achievements: achievements.filter(a => a.trim()),
      });
      onComplete();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { detail?: string } } };
      setError(axiosErr?.response?.data?.detail ?? "Failed to save profile. Please try again.");
      setLoading(false);
    }
  };

  const canNext = () => {
    if (step === 1) return phone.trim() !== "" || location.trim() !== "";
    if (step === 3) return Object.values(skills).some(arr => arr.length > 0);
    return true;
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 via-white to-indigo-50 py-6 px-4">
      <div className="max-w-2xl mx-auto">
        {/* Header */}
        <div className="text-center mb-8">
          <div className="inline-flex items-center gap-2 bg-blue-600 text-white px-4 py-2 rounded-xl mb-3">
            <SparklesIcon className="w-5 h-5" />
            <span className="font-semibold text-sm">AI Resume Builder & Job Matcher</span>
          </div>
          <h1 className="text-2xl font-bold text-gray-900">Set Up Your Profile</h1>
          <p className="text-sm text-gray-500 mt-1">
            Fill in your details to generate a personalized resume and find matching jobs
          </p>
        </div>

        <StepIndicator current={step} total={STEPS.length} />

        <div className="bg-white rounded-2xl border border-gray-200 shadow-sm p-6 sm:p-8">
          {/* Step 1: Personal Info */}
          {step === 1 && (
            <div className="space-y-5">
              <div className="flex items-center gap-2 pb-3 border-b border-gray-100">
                <UserIcon className="w-5 h-5 text-blue-600" />
                <h2 className="font-bold text-gray-900">Personal Information</h2>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <FieldLabel>Phone Number</FieldLabel>
                  <Input value={phone} onChange={e => setPhone(e.target.value)} placeholder="+91-9876543210" />
                </div>
                <div>
                  <FieldLabel>Location</FieldLabel>
                  <Input value={location} onChange={e => setLocation(e.target.value)} placeholder="City, State, Country" />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <FieldLabel optional>LinkedIn URL or Username</FieldLabel>
                  <Input value={linkedin} onChange={e => setLinkedin(e.target.value)} placeholder="linkedin.com/in/yourname" />
                </div>
                <div>
                  <FieldLabel optional>GitHub URL or Username</FieldLabel>
                  <Input value={github} onChange={e => setGithub(e.target.value)} placeholder="github.com/username" />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <FieldLabel optional>LeetCode Username</FieldLabel>
                  <Input value={leetcode} onChange={e => setLeetcode(e.target.value)} placeholder="yourhandle" />
                </div>
                <div>
                  <FieldLabel optional>Portfolio URL</FieldLabel>
                  <Input value={portfolio} onChange={e => setPortfolio(e.target.value)} placeholder="yourportfolio.com" />
                </div>
              </div>
              <div>
                <FieldLabel optional>Professional Summary</FieldLabel>
                <Textarea
                  rows={3}
                  value={summary}
                  onChange={e => setSummary(e.target.value)}
                  placeholder="Full-Stack Developer with hands-on experience across the MERN stack..."
                />
              </div>
              <TagInput
                label="Target Job Roles (helps job search)"
                value={targetRoles}
                onChange={setTargetRoles}
                placeholder="e.g. Full Stack Developer, React Developer..."
              />
            </div>
          )}

          {/* Step 2: Education */}
          {step === 2 && (
            <div className="space-y-5">
              <div className="flex items-center justify-between pb-3 border-b border-gray-100">
                <div className="flex items-center gap-2">
                  <GraduationCapIcon className="w-5 h-5 text-blue-600" />
                  <h2 className="font-bold text-gray-900">Education</h2>
                </div>
                <button onClick={addEdu} className="flex items-center gap-1 text-xs text-blue-600 hover:text-blue-800 font-medium">
                  <PlusIcon className="w-4 h-4" /> Add More
                </button>
              </div>
              {education.map((edu, i) => (
                <div key={i} className="p-4 bg-gray-50 rounded-xl border border-gray-100 space-y-3">
                  <div className="flex justify-between items-center">
                    <span className="text-xs font-semibold text-gray-500 uppercase tracking-wider">Entry {i + 1}</span>
                    {i > 0 && (
                      <button onClick={() => removeEdu(i)} className="text-red-400 hover:text-red-600">
                        <TrashIcon className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <FieldLabel>Degree / Certificate</FieldLabel>
                      <Input value={edu.degree} onChange={e => updateEdu(i, "degree", e.target.value)} placeholder="B.Tech in Computer Science" />
                    </div>
                    <div>
                      <FieldLabel>Institution</FieldLabel>
                      <Input value={edu.institution} onChange={e => updateEdu(i, "institution", e.target.value)} placeholder="University Name" />
                    </div>
                    <div>
                      <FieldLabel>Year / Duration</FieldLabel>
                      <Input value={edu.year} onChange={e => updateEdu(i, "year", e.target.value)} placeholder="2022 -- 2026" />
                    </div>
                    <div>
                      <FieldLabel optional>GPA / Percentage</FieldLabel>
                      <Input value={edu.gpa} onChange={e => updateEdu(i, "gpa", e.target.value)} placeholder="8.5 / 10 or 85%" />
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Step 3: Skills */}
          {step === 3 && (
            <div className="space-y-5">
              <div className="flex items-center gap-2 pb-3 border-b border-gray-100">
                <CodeIcon className="w-5 h-5 text-blue-600" />
                <h2 className="font-bold text-gray-900">Technical Skills</h2>
                <span className="text-xs text-gray-400 ml-1">Type a skill and press Enter or comma to add</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
                <TagInput label="Languages" value={skills.languages} onChange={v => setSkills(s => ({ ...s, languages: v }))} placeholder="Python, JavaScript, Java..." />
                <TagInput label="Frontend" value={skills.frontend} onChange={v => setSkills(s => ({ ...s, frontend: v }))} placeholder="React.js, HTML5, Tailwind..." />
                <TagInput label="Backend" value={skills.backend} onChange={v => setSkills(s => ({ ...s, backend: v }))} placeholder="Node.js, Express.js, FastAPI..." />
                <TagInput label="Databases" value={skills.databases} onChange={v => setSkills(s => ({ ...s, databases: v }))} placeholder="MongoDB, PostgreSQL, MySQL..." />
                <TagInput label="AI & Automation" value={skills.ai_ml} onChange={v => setSkills(s => ({ ...s, ai_ml: v }))} placeholder="LangGraph, LLM Integration..." />
                <TagInput label="DevOps & Tools" value={skills.tools} onChange={v => setSkills(s => ({ ...s, tools: v }))} placeholder="Git, Docker, AWS, CI/CD..." />
                <TagInput label="Core CS" value={skills.core_cs} onChange={v => setSkills(s => ({ ...s, core_cs: v }))} placeholder="DSA, OOP, System Design..." />
              </div>
            </div>
          )}

          {/* Step 4: Experience */}
          {step === 4 && (
            <div className="space-y-5">
              <div className="flex items-center justify-between pb-3 border-b border-gray-100">
                <div className="flex items-center gap-2">
                  <BriefcaseIcon className="w-5 h-5 text-blue-600" />
                  <h2 className="font-bold text-gray-900">Work Experience</h2>
                </div>
                <button onClick={addExp} className="flex items-center gap-1 text-xs text-blue-600 hover:text-blue-800 font-medium">
                  <PlusIcon className="w-4 h-4" /> Add Job
                </button>
              </div>
              {experience.map((exp, i) => (
                <div key={i} className="p-4 bg-gray-50 rounded-xl border border-gray-100 space-y-3">
                  <div className="flex justify-between items-center">
                    <span className="text-xs font-semibold text-gray-500 uppercase">Position {i + 1}</span>
                    {i > 0 && (
                      <button onClick={() => removeExp(i)} className="text-red-400 hover:text-red-600">
                        <TrashIcon className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <FieldLabel>Job Title</FieldLabel>
                      <Input value={exp.role} onChange={e => updateExp(i, "role", e.target.value)} placeholder="Software Engineer" />
                    </div>
                    <div>
                      <FieldLabel>Company</FieldLabel>
                      <Input value={exp.company} onChange={e => updateExp(i, "company", e.target.value)} placeholder="Company Name" />
                    </div>
                    <div>
                      <FieldLabel>Duration</FieldLabel>
                      <Input value={exp.duration} onChange={e => updateExp(i, "duration", e.target.value)} placeholder="Jan 2024 -- Present" />
                    </div>
                  </div>
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <FieldLabel>Key Responsibilities (bullet points)</FieldLabel>
                      <button onClick={() => addExpBullet(i)} className="text-xs text-blue-600 hover:text-blue-800 font-medium flex items-center gap-1">
                        <PlusIcon className="w-3 h-3" /> Add Bullet
                      </button>
                    </div>
                    {exp.bullets.map((bullet, bi) => (
                      <div key={bi} className="flex gap-2 mb-2">
                        <span className="text-gray-400 mt-2.5 text-sm">•</span>
                        <Input
                          value={bullet}
                          onChange={e => updateExpBullet(i, bi, e.target.value)}
                          placeholder="Designed and deployed high-performance features..."
                        />
                      </div>
                    ))}
                  </div>
                </div>
              ))}
              <p className="text-xs text-gray-400 text-center">
                Skip this step if you're a fresher — projects section is equally important!
              </p>
            </div>
          )}

          {/* Step 5: Projects */}
          {step === 5 && (
            <div className="space-y-5">
              <div className="flex items-center justify-between pb-3 border-b border-gray-100">
                <div className="flex items-center gap-2">
                  <FolderIcon className="w-5 h-5 text-blue-600" />
                  <h2 className="font-bold text-gray-900">Projects</h2>
                </div>
                <button onClick={addProj} className="flex items-center gap-1 text-xs text-blue-600 hover:text-blue-800 font-medium">
                  <PlusIcon className="w-4 h-4" /> Add Project
                </button>
              </div>
              {projects.map((proj, i) => (
                <div key={i} className="p-4 bg-gray-50 rounded-xl border border-gray-100 space-y-3">
                  <div className="flex justify-between items-center">
                    <span className="text-xs font-semibold text-gray-500 uppercase">Project {i + 1}</span>
                    {i > 0 && (
                      <button onClick={() => removeProj(i)} className="text-red-400 hover:text-red-600">
                        <TrashIcon className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <FieldLabel>Project Name</FieldLabel>
                      <Input value={proj.name} onChange={e => updateProj(i, "name", e.target.value)} placeholder="Automatic Timetable Generator" />
                    </div>
                    <div>
                      <FieldLabel optional>Tech Stack</FieldLabel>
                      <Input value={proj.stack} onChange={e => updateProj(i, "stack", e.target.value)} placeholder="MERN, TypeScript, Redis" />
                    </div>
                    <div>
                      <FieldLabel optional>Live Demo / GitHub Link</FieldLabel>
                      <Input value={proj.link} onChange={e => updateProj(i, "link", e.target.value)} placeholder="https://..." />
                    </div>
                    <div>
                      <FieldLabel optional>Year</FieldLabel>
                      <Input value={proj.year} onChange={e => updateProj(i, "year", e.target.value)} placeholder="2024" />
                    </div>
                  </div>
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <FieldLabel>Project Highlights</FieldLabel>
                      <button onClick={() => addProjBullet(i)} className="text-xs text-blue-600 hover:text-blue-800 font-medium flex items-center gap-1">
                        <PlusIcon className="w-3 h-3" /> Add Bullet
                      </button>
                    </div>
                    {proj.bullets.map((bullet, bi) => (
                      <div key={bi} className="flex gap-2 mb-2">
                        <span className="text-gray-400 mt-2.5 text-sm">•</span>
                        <Input
                          value={bullet}
                          onChange={e => updateProjBullet(i, bi, e.target.value)}
                          placeholder="Implemented genetic algorithm to solve scheduling constraints..."
                        />
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Step 6: Achievements */}
          {step === 6 && (
            <div className="space-y-5">
              <div className="flex items-center gap-2 pb-3 border-b border-gray-100">
                <TrophyIcon className="w-5 h-5 text-blue-600" />
                <h2 className="font-bold text-gray-900">Achievements & Key Strengths</h2>
              </div>
              <div className="bg-blue-50 border border-blue-100 rounded-xl p-4 text-sm text-blue-800">
                <BrainIcon className="w-4 h-4 inline mr-1" />
                Add awards, hackathons, certifications, or notable strengths. These make your resume stand out!
              </div>
              <div className="space-y-2">
                {achievements.map((ach, i) => (
                  <div key={i} className="flex gap-2">
                    <span className="text-blue-500 mt-2.5 text-sm font-bold">★</span>
                    <Input
                      value={ach}
                      onChange={e => {
                        const copy = [...achievements];
                        copy[i] = e.target.value;
                        setAchievements(copy);
                      }}
                      placeholder="Smart India Hackathon 2025: Led a 6-member team to national-level waitlist..."
                    />
                    {i > 0 && (
                      <button
                        onClick={() => setAchievements(achievements.filter((_, idx) => idx !== i))}
                        className="text-red-400 hover:text-red-600 shrink-0"
                      >
                        <TrashIcon className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                ))}
                <button
                  onClick={() => setAchievements([...achievements, ""])}
                  className="flex items-center gap-1 text-sm text-blue-600 hover:text-blue-800 font-medium mt-1"
                >
                  <PlusIcon className="w-4 h-4" /> Add Achievement
                </button>
              </div>

              {/* Summary Preview */}
              <div className="mt-6 p-4 bg-gradient-to-r from-green-50 to-emerald-50 border border-green-100 rounded-xl">
                <p className="text-sm font-semibold text-green-800 mb-2 flex items-center gap-1">
                  <CheckCircleIcon className="w-4 h-4" /> Ready to Generate Your Resume!
                </p>
                <p className="text-xs text-green-700">
                  Your profile data will be used to create a personalized full-page LaTeX PDF resume and configure job search matching for your skills.
                </p>
              </div>
            </div>
          )}

          {/* Error */}
          {error && (
            <div className="mt-4 p-3 bg-red-50 border border-red-200 text-red-700 text-sm rounded-lg">
              ⚠ {error}
            </div>
          )}

          {/* Navigation */}
          <div className="flex justify-between items-center mt-8 pt-5 border-t border-gray-100">
            <button
              onClick={() => setStep(s => s - 1)}
              disabled={step === 1}
              className="flex items-center gap-2 px-4 py-2.5 text-sm text-gray-600 bg-gray-100 rounded-xl hover:bg-gray-200 disabled:opacity-30 font-medium transition-colors"
            >
              <ChevronLeftIcon className="w-4 h-4" /> Previous
            </button>

            <span className="text-xs text-gray-400 font-medium">Step {step} of {STEPS.length}</span>

            {step < STEPS.length ? (
              <button
                onClick={() => { if (canNext()) setStep(s => s + 1); }}
                className="flex items-center gap-2 px-5 py-2.5 text-sm bg-blue-600 text-white rounded-xl hover:bg-blue-700 font-semibold transition-colors shadow-sm"
              >
                Next <ChevronRightIcon className="w-4 h-4" />
              </button>
            ) : (
              <button
                onClick={handleSubmit}
                disabled={loading}
                className="flex items-center gap-2 px-6 py-2.5 text-sm bg-green-600 text-white rounded-xl hover:bg-green-700 disabled:opacity-50 font-semibold transition-colors shadow-sm"
              >
                {loading ? (
                  <>
                    <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                    Generating...
                  </>
                ) : (
                  <>
                    <SparklesIcon className="w-4 h-4" /> Generate Resume & Save
                  </>
                )}
              </button>
            )}
          </div>
        </div>

        <p className="text-center text-xs text-gray-400 mt-4">
          You can always update this later in Settings
        </p>
      </div>
    </div>
  );
}
