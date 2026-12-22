const API_BASE = '/api/v1';

function escapeHtml(str) {
    if (str == null) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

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
    const hasRealEval = Boolean(evalData);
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

    window.latestEvalData = evalData;
    window.currentCandidateMissingSkills = evalData.missing_skills || [];
    renderEvaluationReport(evalData);
    fetchExecutiveSummary(evalData);
    setupEmailModal(evalData);
    setupHumanDecision(evalData);
    setupResumeViewer(evalData);
    setupRoadmapViewer(evalData);
    try { setupWeightSliders(evalData); } catch (e) { console.warn('setupWeightSliders error:', e); }
    if (hasRealEval) {
        try { renderIntegrityPanel(evalData); } catch (e) { console.warn('renderIntegrityPanel error:', e); }
        try { setupDisputePanel(evalData); } catch (e) { console.warn('setupDisputePanel error:', e); }
    }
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
    const scoreVal = data.overall_score ?? 0;
    const qualityVal = data.resume_quality_score ?? 80.0;
    const scoreCircle = document.getElementById('score-circle-element');
    if (scoreCircle) scoreCircle.style.setProperty('--score-val', scoreVal);
    document.getElementById('res-overall-score') && (document.getElementById('res-overall-score').innerText = `${scoreVal}%`);
    document.getElementById('res-quality-score') && (document.getElementById('res-quality-score').innerText = `${qualityVal}%`);

    // 5 Decomposed Factors (Gap 2, 4, 5)
    const factors = data.factor_breakdown || {};
    setProgressBar('bar-semantic', 'bar-semantic-val', factors.semantic_similarity ?? data.semantic_similarity ?? 0);
    setProgressBar('bar-skill', 'bar-skill-val', factors.skill_match_score ?? data.skill_match_score ?? 0);
    setProgressBar('bar-exp', 'bar-exp-val', factors.experience_score ?? data.experience_score ?? 0);
    setProgressBar('bar-proj', 'bar-proj-val', factors.project_relevance_score ?? 0);
    setProgressBar('bar-edu', 'bar-edu-val', factors.education_score ?? 0);

    // Skills Overlap & Missing Skill Gaps (Gap 3)
    const matchedContainer = document.getElementById('res-matched-skills');
    if (matchedContainer) {
        matchedContainer.innerHTML = (data.matched_skills || []).map(s => `<span class="badge bg-success me-1 mb-1"><i class="fa-solid fa-check me-1"></i>${escapeHtml(s)}</span>`).join('') || '<span class="text-secondary">None</span>';
    }

    const missingContainer = document.getElementById('res-missing-skills');
    if (missingContainer) {
        missingContainer.innerHTML = (data.missing_skills || []).map(s => `<span class="badge bg-danger me-1 mb-1"><i class="fa-solid fa-triangle-exclamation me-1"></i>${escapeHtml(s)}</span>`).join('') || '<span class="text-success">No missing required skills!</span>';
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
                    <td><strong>${escapeHtml(c.skill)}</strong></td>
                    <td><span class="badge ${c.status === 'MATCHED' || c.status === 'VERIFIED' ? 'bg-success' : 'bg-danger'}">${escapeHtml(c.status)}</span></td>
                    <td class="small text-secondary">"${escapeHtml(c.citation)}"</td>
                    <td><span class="badge bg-light text-primary border">${((c.confidence ?? 0) * 100).toFixed(0)}%</span></td>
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

            const res = await authFetch(`${API_BASE}/recruiter/record-decision`, { method: 'POST', body: formData });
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

        const res = await authFetch(`${API_BASE}/recruiter/executive-summary`, { method: 'POST', body: formData });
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

        const res = await authFetch(`${API_BASE}/recruiter/generate-email`, { method: 'POST', body: formData });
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


// ============================================================
// Part B — Configurable Weight Sliders
// ============================================================
function setupWeightSliders(data) {
    const factors = ['semantic', 'skill', 'experience', 'projects', 'education'];
    const defaults = { semantic: 35, skill: 30, experience: 15, projects: 10, education: 10 };
    const totalBadge = document.getElementById('weight-total-badge');
    const rescreenBtn = document.getElementById('rescreen-weights-btn');
    const resetBtn = document.getElementById('reset-weights-btn');
    const statusEl = document.getElementById('rescreen-status');

    function readWeights() {
        return factors.reduce((acc, f) => {
            acc[f] = parseInt(document.getElementById(`wslider-${f}`)?.value || defaults[f], 10);
            return acc;
        }, {});
    }

    function updateTotalBadge() {
        const w = readWeights();
        const total = Object.values(w).reduce((a, b) => a + b, 0);
        factors.forEach(f => {
            const lbl = document.getElementById(`wlabel-${f}`);
            if (lbl) lbl.textContent = `${w[f]}%`;
        });
        if (totalBadge) {
            totalBadge.textContent = `Total: ${total}%`;
            totalBadge.className = total === 100
                ? 'badge bg-success'
                : 'badge bg-danger';
        }
        if (rescreenBtn) rescreenBtn.disabled = (total !== 100);
    }

    factors.forEach(f => {
        const slider = document.getElementById(`wslider-${f}`);
        if (slider) slider.addEventListener('input', updateTotalBadge);
    });

    if (resetBtn) {
        resetBtn.addEventListener('click', () => {
            factors.forEach(f => {
                const s = document.getElementById(`wslider-${f}`);
                if (s) s.value = defaults[f];
            });
            updateTotalBadge();
            if (statusEl) statusEl.textContent = '';
        });
    }

    if (rescreenBtn) {
        rescreenBtn.addEventListener('click', async () => {
            const w = readWeights();
            const total = Object.values(w).reduce((a, b) => a + b, 0);
            if (total !== 100) {
                if (statusEl) statusEl.textContent = 'Weights must sum to 100%.';
                return;
            }
            if (statusEl) statusEl.textContent = 'Re-screening…';
            rescreenBtn.disabled = true;

            // Convert integer percentages to fractions
            const weightFractions = {};
            factors.forEach(f => { weightFractions[f] = w[f] / 100; });

            try {
                const formData = new FormData();
                if (data.resume_id) formData.append('resume_id', data.resume_id);
                if (data.job_id) formData.append('job_id', data.job_id);
                formData.append('weight_config', JSON.stringify({ weights: weightFractions, scoring_path: 'five_factor' }));

                const res = await authFetch(`${API_BASE}/screen`, { method: 'POST', body: formData });
                if (!res.ok) {
                    const err = await res.json().catch(() => ({}));
                    throw new Error(err.detail || `HTTP ${res.status}`);
                }
                const result = await res.json();
                Object.assign(data, result);
                try { sessionStorage.setItem('latest_eval', JSON.stringify(data)); } catch (_) {}
                if (statusEl) statusEl.innerHTML = `<span class="text-success fw-semibold"><i class="fa-solid fa-circle-check me-1"></i>Re-screened! New score: <strong>${Number(result.overall_score ?? 0).toFixed(1)}%</strong></span>`;

                // Update displayed scores
                const scoreCircle = document.getElementById('score-circle-element');
                if (scoreCircle) scoreCircle.style.setProperty('--score-val', result.overall_score ?? 0);
                const scoreEl = document.getElementById('res-overall-score');
                if (scoreEl) scoreEl.innerText = `${result.overall_score ?? 0}%`;

                const bd = result.factor_breakdown || {};
                setProgressBar('bar-semantic', 'bar-semantic-val', bd.semantic_similarity ?? 0);
                setProgressBar('bar-skill', 'bar-skill-val', bd.skill_match_score ?? 0);
                setProgressBar('bar-exp', 'bar-exp-val', bd.experience_score ?? 0);
                setProgressBar('bar-proj', 'bar-proj-val', bd.project_relevance_score ?? 0);
                setProgressBar('bar-edu', 'bar-edu-val', bd.education_score ?? 0);
                renderIntegrityPanel(data);
            } catch (e) {
                if (statusEl) {
                    statusEl.textContent = `Error: ${e.message}`;
                    statusEl.className = 'small text-danger ms-2';
                }
            } finally {
                updateTotalBadge();
            }
        });
    }

    updateTotalBadge(); // initialize
}


// ============================================================
// Part A — Integrity Assessment Panel
// ============================================================
function renderIntegrityPanel(data) {
    const panel = document.getElementById('integrity-panel');
    const authScoreEl = document.getElementById('integrity-auth-score');
    const riskScoreEl = document.getElementById('integrity-risk-score');
    const flagCountEl = document.getElementById('integrity-flag-count');
    const flagsListEl = document.getElementById('integrity-flags-list');

    const authScore = data.authenticity_score;
    const riskScore = data.integrity_risk_score;
    const flags = data.integrity_flags || [];
    const assessment = data.integrity_assessment || {};

    // Only show if we have meaningful data
    if (authScore == null && riskScore == null) return;

    if (panel) panel.style.removeProperty('display');

    if (authScoreEl) {
        authScoreEl.textContent = authScore != null ? `${authScore.toFixed(1)}` : '—';
        authScoreEl.className = `fw-bold fs-4 ${authScore >= 85 ? 'text-success' : authScore >= 60 ? 'text-warning' : 'text-danger'}`;
    }
    if (riskScoreEl) {
        riskScoreEl.textContent = riskScore != null ? `${riskScore.toFixed(1)}` : '—';
        riskScoreEl.className = `fw-bold fs-4 ${riskScore < 15 ? 'text-success' : riskScore < 40 ? 'text-warning' : 'text-danger'}`;
    }
    if (flagCountEl) {
        flagCountEl.textContent = flags.length > 0 ? flags.length : '0';
        flagCountEl.className = `fw-bold fs-4 ${flags.length === 0 ? 'text-success' : 'text-warning'}`;
    }

    if (flagsListEl) {
        const findings = assessment.findings || [];
        if (findings.length === 0) {
            flagsListEl.innerHTML = '<div class="alert alert-success py-2 mb-0"><i class="fa-solid fa-circle-check me-1"></i>No integrity flags detected.</div>';
        } else {
            flagsListEl.innerHTML = findings.map(f => {
                const sev = f.severity || 'low';
                const cls = sev === 'high' ? 'danger' : sev === 'medium' ? 'warning' : 'secondary';
                return `<div class="alert alert-${cls} py-2 mb-2">
                    <strong>${escapeHtml(f.flag || f.type || 'Flag')}</strong>
                    <span class="badge bg-${cls} ms-2">${escapeHtml(sev)}</span>
                    <div class="small mt-1">${escapeHtml(f.reason || '')}</div>
                </div>`;
            }).join('');
        }
    }
}


// ============================================================
// Part D — Candidate Dispute / Contestability
// ============================================================
function setupDisputePanel(data) {
    const panel = document.getElementById('dispute-panel');
    const openBtn = document.getElementById('open-dispute-modal-btn');
    const submitBtn = document.getElementById('submit-dispute-btn');
    const statusDiv = document.getElementById('dispute-modal-status');
    const charCount = document.getElementById('dispute-char-count');
    const explanationInput = document.getElementById('dispute-explanation-input');

    if (!panel || !data.evaluation_id) return;
    panel.style.removeProperty('display');

    const disputeModal = new bootstrap.Modal(document.getElementById('disputeModal'));

    if (openBtn) {
        openBtn.addEventListener('click', () => {
            if (statusDiv) { statusDiv.className = 'd-none'; statusDiv.textContent = ''; }
            const emailInput = document.getElementById('dispute-email-input');
            if (emailInput && !emailInput.value) {
                const authUser = typeof getAuthUser === 'function' ? getAuthUser() : null;
                emailInput.value = data.email || authUser?.email || '';
            }
            disputeModal.show();
        });
    }

    if (explanationInput && charCount) {
        explanationInput.addEventListener('input', () => {
            charCount.textContent = explanationInput.value.length;
        });
    }

    if (submitBtn) {
        submitBtn.addEventListener('click', async () => {
            const email = (document.getElementById('dispute-email-input')?.value || '').trim();
            const reason = document.getElementById('dispute-reason-select')?.value || '';
            const explanation = (explanationInput?.value || '').trim();

            if (!email) { showDisputeStatus('error', 'Please enter your email address.'); return; }
            if (!reason) { showDisputeStatus('error', 'Please select a dispute reason.'); return; }
            if (explanation.length < 10) { showDisputeStatus('error', 'Explanation must be at least 10 characters.'); return; }
            if (explanation.length > 2000) { showDisputeStatus('error', 'Explanation must not exceed 2000 characters.'); return; }

            submitBtn.disabled = true;
            showDisputeStatus('info', 'Submitting your dispute…');

            try {
                const formData = new FormData();
                formData.append('evaluation_id', data.evaluation_id);
                formData.append('candidate_email', email);
                formData.append('reason_category', reason);
                formData.append('explanation', explanation);
                const res = await authFetch(`${API_BASE}/disputes`, { method: 'POST', body: formData });
                const result = await res.json().catch(() => ({}));
                if (!res.ok) {
                    throw new Error(result.detail || `HTTP ${res.status}`);
                }
                showDisputeStatus('success', `Dispute submitted successfully (ID: ${result.dispute_id}). A recruiter will review your case.`);
                // Update panel status badge
                const badge = document.getElementById('dispute-status-badge');
                if (badge) { badge.textContent = 'Dispute: submitted'; badge.className = 'badge bg-warning text-dark'; badge.classList.remove('d-none'); }
                if (openBtn) openBtn.disabled = true;
            } catch (e) {
                showDisputeStatus('error', `Error: ${e.message}`);
            } finally {
                submitBtn.disabled = false;
            }
        });
    }

    function showDisputeStatus(type, msg) {
        if (!statusDiv) return;
        const cls = type === 'success' ? 'alert-success' : type === 'error' ? 'alert-danger' : 'alert-info';
        statusDiv.className = `alert ${cls} py-2 mt-2`;
        statusDiv.textContent = msg;
    }
}
