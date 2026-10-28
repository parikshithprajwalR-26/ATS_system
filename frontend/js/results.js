const API_BASE = '/api/v1';

document.addEventListener('DOMContentLoaded', () => {
    let evalData = null;
    try {
        const rawData = sessionStorage.getItem('latest_eval');
        if (rawData) {
            evalData = JSON.parse(rawData);
        }
    } catch (e) {
        console.warn("Error parsing eval report:", e);
    }

    // Fallback sample data if opened directly without prior screening
    if (!evalData) {
        evalData = {
            candidate_name: "Alex Vance (Sample Evaluation)",
            job_title: "Senior Backend Engineer",
            overall_score: 87.5,
            resume_quality_score: 91.0,
            factor_breakdown: {
                semantic_similarity: 88.0,
                skill_match_score: 84.5,
                experience_score: 92.0,
                project_relevance_score: 85.0,
                education_score: 90.0
            },
            matched_skills: ["Python", "FastAPI", "Docker", "PostgreSQL", "Redis", "REST APIs", "Git"],
            missing_skills: ["Kubernetes", "Apache Kafka", "Distributed Systems Architecture"],
            evidence_citations: [
                { skill: "Python", status: "MATCHED", citation: "Engineered scalable backend microservices in Python and Flask handling 150K active users.", confidence: 0.98 },
                { skill: "FastAPI", status: "MATCHED", citation: "Architected and delivered high-performance REST APIs using FastAPI and PostgreSQL handling 25,000 requests/min.", confidence: 0.96 },
                { skill: "PostgreSQL", status: "MATCHED", citation: "Designed relational database schemas in PostgreSQL with index optimization, improving query throughput by 40%.", confidence: 0.95 },
                { skill: "Kubernetes", status: "MISSING", citation: "No evidence found in candidate resume text for container orchestration with Kubernetes.", confidence: 0.12 }
            ],
            evaluation_id: 1,
            resume_id: 1,
            job_id: 1
        };
    }

    window.currentCandidateMissingSkills = evalData.missing_skills || [];
    renderEvaluationReport(evalData);
    fetchExecutiveSummary(evalData);
    setupEmailModal(evalData);
    setupHumanDecision(evalData);
    setupResumeViewer(evalData);
    setupRoadmapViewer(evalData);
});

function setupResumeViewer(data) {
    const btn = document.getElementById('res-open-resume-viewer-btn');
    if (!btn) return;
    btn.addEventListener('click', (e) => {
        e.preventDefault();
        if (window.openResumeHighlightModal) {
            window.openResumeHighlightModal({
                evaluationId: data.evaluation_id,
                resumeId: data.resume_id,
                jobId: data.job_id
            });
        }
    });
}

function setupRoadmapViewer(data) {
    const triggerButtons = [
        'res-open-roadmap-btn',
        'res-btn-trigger-roadmap',
        'res-open-roadmap-cta'
    ];
    triggerButtons.forEach(id => {
        const btn = document.getElementById(id);
        if (btn) {
            btn.addEventListener('click', (e) => {
                e.preventDefault();
                if (window.openSkillRoadmapModal) {
                    window.openSkillRoadmapModal({
                        targetRole: data.job_title || 'Senior Software Engineer',
                        missingSkills: data.missing_skills || [],
                        roadmapData: data.skill_gap_roadmap || null
                    });
                }
            });
        }
    });
}

function renderEvaluationReport(data) {
    document.getElementById('res-candidate-name') && (document.getElementById('res-candidate-name').innerText = data.candidate_name || 'Candidate Evaluation Report');
    document.getElementById('res-job-title') && (document.getElementById('res-job-title').innerText = data.job_title || 'Position');

    // Dual Gauges: Job Fit Score vs Independent Resume Quality Score (Gap 9)
    const scoreVal = data.overall_score || 0;
    const qualityVal = data.resume_quality_score || 85.0;
    const scoreCircle = document.getElementById('score-circle-element');
    if (scoreCircle) scoreCircle.style.setProperty('--score-val', scoreVal);
    document.getElementById('res-overall-score') && (document.getElementById('res-overall-score').innerText = `${scoreVal}%`);
    document.getElementById('res-quality-score') && (document.getElementById('res-quality-score').innerText = `${qualityVal}%`);

    // 5 Decomposed Factors (Gap 2, 4, 5)
    const factors = data.factor_breakdown || {};
    setProgressBar('bar-semantic', 'bar-semantic-val', factors.semantic_similarity || data.semantic_similarity || 0);
    setProgressBar('bar-skill', 'bar-skill-val', factors.skill_match_score || data.skill_match_score || 0);
    setProgressBar('bar-exp', 'bar-exp-val', factors.experience_score || data.experience_score || 0);
    setProgressBar('bar-proj', 'bar-proj-val', factors.project_relevance_score || 80);
    setProgressBar('bar-edu', 'bar-edu-val', factors.education_score || 90);

    // Skills Overlap & Missing Skill Gaps (Gap 3)
    const matchedContainer = document.getElementById('res-matched-skills');
    if (matchedContainer) {
        matchedContainer.innerHTML = (data.matched_skills || []).map(s => `<span class="badge bg-success me-1 mb-1"><i class="fa-solid fa-check me-1"></i>${s}</span>`).join('') || '<span class="text-secondary">None</span>';
    }

    const missingContainer = document.getElementById('res-missing-skills');
    if (missingContainer) {
        missingContainer.innerHTML = (data.missing_skills || []).map(s => `<span class="badge bg-danger me-1 mb-1"><i class="fa-solid fa-triangle-exclamation me-1"></i>${s}</span>`).join('') || '<span class="text-success">No missing required skills!</span>';
    }

    // Evidence Citations Table (Gap 2)
    const citationsTbody = document.getElementById('res-citations-tbody');
    if (citationsTbody) {
        const citations = data.evidence_citations || [];
        if (citations.length === 0) {
            citationsTbody.innerHTML = '<tr><td colspan="4" class="text-center text-secondary py-3">No specific textual citations recorded.</td></tr>';
        } else {
            citationsTbody.innerHTML = citations.map(c => `
                <tr>
                    <td><strong>${c.skill}</strong></td>
                    <td><span class="badge ${c.status === 'MATCHED' || c.status === 'VERIFIED' ? 'bg-success' : 'bg-danger'}">${c.status}</span></td>
                    <td class="small text-secondary">"${c.citation}"</td>
                    <td><span class="badge bg-light text-primary border">${(c.confidence * 100).toFixed(0)}%</span></td>
                </tr>
            `).join('');
        }
    }
}

function setupHumanDecision(data) {
    const btn = document.getElementById('results-submit-decision-btn');
    if (!btn) return;

    btn.addEventListener('click', async () => {
        const decision = document.getElementById('results-decision-select')?.value || 'SHORTLIST';
        const notes = document.getElementById('results-notes-input')?.value || '';

        try {
            const formData = new FormData();
            formData.append('evaluation_id', data.evaluation_id || 1);
            formData.append('recruiter_name', 'Lead Recruiter');
            formData.append('decision', decision);
            formData.append('recruiter_notes', notes);

            const res = await fetch(`${API_BASE}/recruiter/record-decision`, { method: 'POST', body: formData });
            if (res.ok) {
                const badge = document.getElementById('results-decision-badge');
                if (badge) {
                    badge.classList.remove('d-none');
                    setTimeout(() => badge.classList.add('d-none'), 4000);
                }
            }
        } catch (err) {
            alert('Error recording decision: ' + err.message);
        }
    });
}

async function fetchExecutiveSummary(data) {
    try {
        const formData = new FormData();
        formData.append('candidate_name', data.candidate_name || 'Candidate');
        formData.append('job_title', data.job_title || 'Target Position');
        formData.append('overall_score', data.overall_score || 0);
        formData.append('matched_skills', (data.matched_skills || []).join(','));
        formData.append('missing_skills', (data.missing_skills || []).join(','));
        formData.append('experience_years', data.experience_years || 3.0);
        formData.append('quality_score', data.resume_quality_score || 85.0);

        const res = await fetch(`${API_BASE}/recruiter/executive-summary`, { method: 'POST', body: formData });
        if (res.ok) {
            const summary = await res.json();
            const badge = document.getElementById('recruiter-rec-badge');
            if (badge) {
                badge.innerText = summary.recommendation;
                badge.className = `badge bg-${summary.badge_color || 'primary'} mb-2 fs-6`;
            }
            document.getElementById('recruiter-exec-text') && (document.getElementById('recruiter-exec-text').innerText = summary.executive_summary);
            const stepsEl = document.getElementById('recruiter-next-steps');
            if (stepsEl) {
                stepsEl.innerHTML = (summary.next_steps || []).map(s => `<span class="badge bg-secondary p-2"><i class="fa-solid fa-circle-check me-1 text-info"></i>${s}</span>`).join('');
            }
        }
    } catch (e) {
        console.error("Exec summary error:", e);
    }
}

function setupEmailModal(data) {
    const openBtn = document.getElementById('open-email-modal-btn');
    if (!openBtn) return;

    const emailModal = new bootstrap.Modal(document.getElementById('emailModal'));

    openBtn.addEventListener('click', () => {
        generateEmail('shortlist', data);
        emailModal.show();
    });

    document.getElementById('email-type-shortlist')?.addEventListener('click', () => {
        document.getElementById('email-type-shortlist').className = 'btn btn-sm btn-primary active rounded-pill';
        document.getElementById('email-type-reject').className = 'btn btn-sm btn-outline-secondary rounded-pill';
        generateEmail('shortlist', data);
    });

    document.getElementById('email-type-reject')?.addEventListener('click', () => {
        document.getElementById('email-type-reject').className = 'btn btn-sm btn-danger active rounded-pill';
        document.getElementById('email-type-shortlist').className = 'btn btn-sm btn-outline-secondary rounded-pill';
        generateEmail('reject', data);
    });

    document.getElementById('copy-email-btn')?.addEventListener('click', () => {
        const bodyText = document.getElementById('modal-email-body').value;
        navigator.clipboard.writeText(bodyText);
        alert('Email template copied to clipboard!');
    });
}

async function generateEmail(type, data) {
    try {
        const formData = new FormData();
        formData.append('candidate_name', data.candidate_name || 'Candidate');
        formData.append('candidate_email', data.email || 'candidate@example.com');
        formData.append('job_title', data.job_title || 'Position');
        formData.append('overall_score', data.overall_score || 0);
        formData.append('matched_skills', (data.matched_skills || []).join(','));
        formData.append('email_type', type);

        const res = await fetch(`${API_BASE}/recruiter/generate-email`, { method: 'POST', body: formData });
        if (res.ok) {
            const emailData = await res.json();
            document.getElementById('modal-to-email') && (document.getElementById('modal-to-email').value = emailData.to_email);
            document.getElementById('modal-email-subject') && (document.getElementById('modal-email-subject').value = emailData.subject);
            document.getElementById('modal-email-body') && (document.getElementById('modal-email-body').value = emailData.body);
        }
    } catch (e) {
        console.error("Email generation error:", e);
    }
}

function setProgressBar(barId, valId, score) {
    const bar = document.getElementById(barId);
    const valText = document.getElementById(valId);
    if (bar) bar.style.width = `${score}%`;
    if (valText) valText.innerText = `${score}%`;
}
