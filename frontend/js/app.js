const API_BASE = '/api/v1';

let latestEvalData = null;

const DEFAULT_WEIGHT_CONFIG = {
    semantic: 0.35,
    skill: 0.30,
    experience: 0.15,
    projects: 0.10,
    education: 0.10
};

function getWeightConfigFromInputs() {
    return {
        semantic: parseFloat(document.getElementById('weight-semantic')?.value || DEFAULT_WEIGHT_CONFIG.semantic),
        skill: parseFloat(document.getElementById('weight-skill')?.value || DEFAULT_WEIGHT_CONFIG.skill),
        experience: parseFloat(document.getElementById('weight-experience')?.value || DEFAULT_WEIGHT_CONFIG.experience),
        projects: parseFloat(document.getElementById('weight-projects')?.value || DEFAULT_WEIGHT_CONFIG.projects),
        education: parseFloat(document.getElementById('weight-education')?.value || DEFAULT_WEIGHT_CONFIG.education)
    };
}

function resetWeightInputs() {
    const defaults = DEFAULT_WEIGHT_CONFIG;
    Object.entries(defaults).forEach(([key, value]) => {
        const input = document.getElementById(`weight-${key}`);
        if (input) input.value = value.toFixed(2);
    });
    updateWeightSummary();
}

function updateWeightSummary() {
    const total = Object.values(getWeightConfigFromInputs()).reduce((sum, value) => sum + (Number.isFinite(value) ? value : 0), 0);
    const badge = document.getElementById('weight-total-badge');
    if (badge) badge.textContent = `Total: ${total.toFixed(2)}`;
    badge?.classList.toggle('bg-success-subtle', Math.abs(total - 1) < 0.01);
    badge?.classList.toggle('bg-warning-subtle', !(Math.abs(total - 1) < 0.01));
    const errorEl = document.getElementById('weight-config-error');
    if (errorEl) {
        if (!Number.isFinite(total) || Math.abs(total - 1) > 0.01) {
            errorEl.textContent = 'Weights must total 1.00 before screening.';
            errorEl.classList.remove('d-none');
        } else {
            errorEl.textContent = '';
            errorEl.classList.add('d-none');
        }
    }
}

async function validateWeightConfig() {
    const weights = getWeightConfigFromInputs();
    const total = Object.values(weights).reduce((sum, value) => sum + value, 0);
    if (!Number.isFinite(total) || Math.abs(total - 1) > 0.01) {
        updateWeightSummary();
        return null;
    }
    try {
        const res = await fetch(`${API_BASE}/screening/weights/validate`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ scoring_path: 'five_factor', weights })
        });
        const data = await res.json();
        if (!res.ok) {
            throw new Error(data.detail || 'Invalid screening weights');
        }
        updateWeightSummary();
        return data.effective_weights || weights;
    } catch (err) {
        const errorEl = document.getElementById('weight-config-error');
        if (errorEl) {
            errorEl.textContent = err.message;
            errorEl.classList.remove('d-none');
        }
        return null;
    }
}

document.addEventListener('DOMContentLoaded', async () => {
    await fetchDashboardStats();
    await loadJobsDropdown();
    await loadRecruiterJobCards();
    setupScreenerForm();
    setupLiveJobSync();
    setupEmailModal();
    setupUploadPage();
    setupRankJDForm();
    setupHumanDecisionHandler();
    setupBenchmarkModal();
    setupClearScreenings();
    bindWeightControls();
    resetWeightInputs();
});

function bindWeightControls() {
    const inputs = ['weight-semantic', 'weight-skill', 'weight-experience', 'weight-projects', 'weight-education'];
    inputs.forEach(id => {
        const input = document.getElementById(id);
        if (input) input.addEventListener('input', updateWeightSummary);
    });
    const resetBtn = document.getElementById('reset-weight-config-btn');
    if (resetBtn) resetBtn.addEventListener('click', resetWeightInputs);
    const validateBtn = document.getElementById('validate-weight-config-btn');
    if (validateBtn) validateBtn.addEventListener('click', async () => { await validateWeightConfig(); });
}

/* ==========================================================================
   RANK CANDIDATES BY JOB DESCRIPTION
   ========================================================================== */
function setupRankJDForm() {
    const form = document.getElementById('rank-jd-form');
    if (!form) return;

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const btn = document.getElementById('rank-jd-btn');
        const jdText = document.getElementById('rank-jd-text')?.value.trim();
        const skillsText = document.getElementById('rank-jd-skills')?.value.trim();
        const container = document.getElementById('ranked-candidates-container');
        const grid = document.getElementById('ranked-candidates-grid');

        if (!jdText) {
            alert('Please paste a Job Description text.');
            return;
        }

        btn.disabled = true;
        btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-2"></i> Scanning All Resumes in Database...';

        try {
            const formData = new FormData();
            formData.append('job_description', jdText);
            if (skillsText) formData.append('required_skills', skillsText);

            const res = await authFetch(`${API_BASE}/recruiter/rank-candidates`, {
                method: 'POST',
                body: formData
            });

            if (res.ok) {
                const data = await res.json();
                renderRankedCandidates(data.ranked_candidates || []);
                if (container) container.classList.remove('d-none');
            } else {
                alert('Failed to rank candidates from database.');
            }
        } catch (err) {
            alert('Error ranking candidates: ' + err.message);
        } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles me-2"></i> Rank & Match Database Candidates';
        }
    });
}

function renderRankedCandidates(candidates) {
    const grid = document.getElementById('ranked-candidates-grid');
    if (!grid) return;

    if (!candidates || candidates.length === 0) {
        grid.innerHTML = '<div class="col-12 text-center text-secondary py-4">No candidates found in database to rank. Upload resumes first!</div>';
        return;
    }

    grid.innerHTML = candidates.map((c, index) => `
        <div class="col-md-6 col-lg-4">
            <div class="glass-card p-4 h-100 d-flex flex-column justify-content-between">
                <div>
                    <div class="d-flex justify-content-between align-items-start mb-2">
                        <span class="badge bg-primary fs-6">#${index + 1} &bull; ${c.overall_score}% Match</span>
                        <span class="badge bg-secondary">${c.experience_years} yrs exp</span>
                    </div>

                    <h5 class="fw-bold text-dark mb-1">${escapeHtml(c.candidate_name)}</h5>
                    <small class="text-secondary d-block mb-2">${escapeHtml(c.email)}</small>

                    <!-- Transparent Factor Summary (Gap 5) -->
                    <div class="p-2 border rounded-3 mb-3 bg-light" style="font-size: 0.78rem;">
                        <div class="d-flex justify-content-between"><span>Semantic Sim:</span><strong>${c.semantic_score}%</strong></div>
                        <div class="d-flex justify-content-between"><span>Skill Match:</span><strong>${c.skill_score}%</strong></div>
                        <div class="d-flex justify-content-between"><span>Exp Match:</span><strong>${c.experience_score}%</strong></div>
                    </div>

                    <!-- Skills Overlap & Missing (Gap 3) -->
                    <div class="mb-3">
                        ${(c.matched_skills || []).map(s => `<span class="badge bg-success me-1 mb-1"><i class="fa-solid fa-check me-1"></i>${escapeHtml(s)}</span>`).join('')}
                        ${(c.missing_skills || []).map(s => `<span class="badge bg-danger me-1 mb-1"><i class="fa-solid fa-xmark me-1"></i>${escapeHtml(s)}</span>`).join('')}
                    </div>
                </div>

                <button class="btn-outline-woco btn-sm w-100 draft-ranked-email-btn" data-name="${escapeHtml(c.candidate_name)}" data-email="${escapeHtml(c.email)}" data-score="${c.overall_score}" data-skills="${escapeHtml((c.matched_skills || []).join(','))}">
                    <i class="fa-solid fa-paper-plane me-1"></i> Draft Interview Email
                </button>
            </div>
        </div>
    `).join('');

    document.querySelectorAll('.draft-ranked-email-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            latestEvalData = {
                candidate_name: btn.getAttribute('data-name'),
                email: btn.getAttribute('data-email'),
                job_title: 'Target Position',
                overall_score: parseFloat(btn.getAttribute('data-score')),
                matched_skills: (btn.getAttribute('data-skills') || '').split(',').filter(Boolean)
            };

            const emailModal = new bootstrap.Modal(document.getElementById('emailModal'));
            generateEmail('shortlist', latestEvalData);
            emailModal.show();
        });
    });
}

async function fetchDashboardStats(updateTable = true) {
    try {
        const res = await authFetch(`${API_BASE}/stats`);
        if (res.ok) {
            const data = await res.json();
            document.getElementById('stat-total-resumes') && (document.getElementById('stat-total-resumes').innerText = data.total_resumes || 0);
            document.getElementById('stat-total-jobs') && (document.getElementById('stat-total-jobs').innerText = data.total_jobs || 0);
            document.getElementById('stat-avg-score') && (document.getElementById('stat-avg-score').innerText = `${data.avg_match_score || 0}%`);
            document.getElementById('stat-duplicates') && (document.getElementById('stat-duplicates').innerText = data.duplicates_flagged || 0);

            renderScoreChart(data.score_distribution || [0, 0, 0, 0]);
            if (updateTable && !currentFilteredJobId) {
                renderScreeningTable(data.recent_screenings || []);
            }
        }
    } catch (e) {
        console.error("Dashboard stats error:", e);
    }
}

async function loadJobsDropdown() {
    const dropdown = document.getElementById('rec-job-select');
    if (!dropdown) return;

    try {
        const res = await fetch(`${API_BASE}/jobs`);
        if (res.ok) {
            const jobs = await res.json();
            if (jobs.length === 0) {
                dropdown.innerHTML = '<option value="">No active job postings available.</option>';
                return;
            }
            dropdown.innerHTML = '<option value="">-- Select a Target Job Opening --</option>' +
                jobs.map(j => `<option value="${j.id}">${escapeHtml(j.title)} (${escapeHtml(j.department || 'General')})</option>`).join('');
        }
    } catch (e) {
        dropdown.innerHTML = '<option value="">Error loading job postings</option>';
    }
}

function setupScreenerForm() {
    const form = document.getElementById('recruiter-screener-form');
    if (!form) return;

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const btn = document.getElementById('rec-screen-btn');
        const fileInput = document.getElementById('rec-resume-file');
        const textInput = document.getElementById('rec-resume-text');
        const jobSelect = document.getElementById('rec-job-select');
        const jobDescInput = document.getElementById('rec-job-desc');

        if (!fileInput.files[0] && !textInput.value.trim()) {
            alert('Please upload a candidate resume file or paste resume text.');
            return;
        }

        if (!jobSelect.value && !jobDescInput.value.trim()) {
            alert('Please select a target job posting or paste job description text.');
            return;
        }

        btn.disabled = true;
        btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-2"></i> Analyzing Multi-Factor Vector Match...';

        try {
            const effectiveWeights = await validateWeightConfig();
            if (!effectiveWeights) {
                btn.disabled = false;
                btn.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles me-2"></i> Run Multi-Factor Screening & XAI';
                return;
            }

            const formData = new FormData();
            if (fileInput.files[0]) formData.append('file', fileInput.files[0]);
            if (textInput.value.trim()) formData.append('resume_text', textInput.value.trim());
            if (jobSelect.value) formData.append('job_id', jobSelect.value);
            if (jobDescInput.value.trim()) formData.append('job_description', jobDescInput.value.trim());
            formData.append('weight_config', JSON.stringify({ scoring_path: 'five_factor', weights: effectiveWeights }));

            const res = await authFetch(`${API_BASE}/screen-upload`, {
                method: 'POST',
                body: formData
            });

            if (res.ok) {
                const report = await res.json();
                latestEvalData = {
                    evaluation_id: report.evaluation_id,
                    resume_id: report.resume_id,
                    job_id: report.job_id,
                    candidate_name: report.candidate_name || 'Candidate',
                    email: report.email || 'candidate@example.com',
                    job_title: report.job_title || jobSelect.options[jobSelect.selectedIndex]?.text || 'Target Position',
                    overall_score: report.overall_score ?? 0,
                    factor_breakdown: report.factor_breakdown || {},
                    resume_quality_score: report.resume_quality_score ?? 80.0,
                    matched_skills: report.matched_skills || [],
                    missing_skills: report.missing_skills || [],
                    evidence_citations: report.evidence_citations || [],
                    authenticity_score: report.authenticity_score,
                    integrity_risk_score: report.integrity_risk_score,
                    integrity_flags: report.integrity_flags || [],
                    integrity_assessment: report.integrity_assessment || { findings: [] },
                    effective_weights: report.effective_weights || null,
                    skill_gap_roadmap: report.skill_gap_roadmap || null,
                    experience_years: report.parsed_candidate?.experience_years ?? 3.0
                };
                window.latestEvalData = latestEvalData;

                renderExecutiveReport(report);
                await fetchDashboardStats();
                await loadRecruiterJobCards();
            } else {
                let errMsg = 'Evaluation failed.';
                const responseBody = await res.text();
                try {
                    const err = JSON.parse(responseBody);
                    errMsg = err.detail || responseBody || errMsg;
                } catch (_) {
                    errMsg = responseBody || `Server responded with status ${res.status}`;
                }
                alert('Screening error: ' + errMsg);
            }
        } catch (err) {
            alert('Error during screening: ' + err.message);
        } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles me-2"></i> Run Multi-Factor Screening & XAI';
        }
    });
}

async function renderExecutiveReport(report) {
    document.getElementById('rec-results-placeholder')?.classList.add('d-none');
    document.getElementById('rec-results-content')?.classList.remove('d-none');

    // Dual Gauges: Job Match vs Resume Quality (Gap 9)
    const scoreVal = report.overall_score ?? 0;
    const qualityVal = report.resume_quality_score ?? 80.0;
    document.getElementById('rec-overall-score') && (document.getElementById('rec-overall-score').innerText = `${scoreVal}%`);
    document.getElementById('rec-quality-score') && (document.getElementById('rec-quality-score').innerText = `${qualityVal}%`);

    // Wire up Resume Viewer button
    const rvBtn = document.getElementById('rec-open-resume-viewer-btn');
    if (rvBtn) {
        rvBtn.onclick = () => {
            if (window.openResumeHighlightModal) {
                window.openResumeHighlightModal({
                    evaluationId: latestEvalData?.evaluation_id,
                    resumeId: latestEvalData?.resume_id,
                    jobId: latestEvalData?.job_id
                });
            }
        };
    }

    // Wire up Roadmap button
    const rmBtn = document.getElementById('rec-open-roadmap-btn');
    if (rmBtn) {
        rmBtn.onclick = (e) => {
            e.preventDefault();
            if (window.openSkillRoadmapModal) {
                window.openSkillRoadmapModal({
                    targetRole: latestEvalData?.job_title || 'Position',
                    missingSkills: latestEvalData?.missing_skills || [],
                    roadmapData: latestEvalData?.skill_gap_roadmap || null
                });
            }
        };
    }

    // 5-Factor Decomposition Bars (Gap 2, 4, 5)
    const factors = report.factor_breakdown || {};
    setBar('rec-semantic-bar', 'rec-semantic-val', factors.semantic_similarity || 0);
    setBar('rec-skill-bar', 'rec-skill-val', factors.skill_match_score || 0);
    setBar('rec-exp-bar', 'rec-exp-val', factors.experience_score || 0);
    setBar('rec-proj-bar', 'rec-proj-val', factors.project_relevance_score || 0);
    setBar('rec-edu-bar', 'rec-edu-val', factors.education_score || 0);

    // Skill Gaps & Matched Skills (Gap 3)
    const matchedEl = document.getElementById('rec-matched-skills');
    if (matchedEl) {
        matchedEl.innerHTML = (report.matched_skills || []).map(s => `<span class="badge bg-success me-1 mb-1"><i class="fa-solid fa-check me-1"></i>${escapeHtml(s)}</span>`).join('') || '<span class="text-secondary">None</span>';
    }

    const missingEl = document.getElementById('rec-missing-skills');
    if (missingEl) {
        missingEl.innerHTML = (report.missing_skills || []).map(s => `<span class="badge bg-danger me-1 mb-1"><i class="fa-solid fa-triangle-exclamation me-1"></i>${escapeHtml(s)}</span>`).join('') || '<span class="text-success">No Missing Gaps</span>';
    }

    // Executive Narrative (Gap 2)
    try {
        const formData = new FormData();
        formData.append('candidate_name', latestEvalData.candidate_name);
        formData.append('job_title', latestEvalData.job_title);
        formData.append('overall_score', latestEvalData.overall_score);
        formData.append('matched_skills', (latestEvalData.matched_skills || []).join(','));
        formData.append('missing_skills', (latestEvalData.missing_skills || []).join(','));
        formData.append('experience_years', latestEvalData.experience_years);
        formData.append('quality_score', latestEvalData.resume_quality_score);

        const res = await authFetch(`${API_BASE}/recruiter/executive-summary`, { method: 'POST', body: formData });
        if (res.ok) {
            const summary = await res.json();
            const badge = document.getElementById('rec-recommendation-badge');
            if (badge) {
                badge.innerText = summary.recommendation;
                badge.className = `badge fs-6 px-3 py-2 bg-${summary.badge_color || 'primary'}`;
            }
            document.getElementById('rec-exec-summary-text') && (document.getElementById('rec-exec-summary-text').innerText = summary.executive_summary);
            const stepsEl = document.getElementById('rec-next-steps-list');
            if (stepsEl) {
                stepsEl.innerHTML = (summary.next_steps || []).map(s => `<span class="badge bg-secondary p-1 me-1"><i class="fa-solid fa-circle-check me-1 text-info"></i>${s}</span>`).join('');
            }
        }
    } catch (e) {
        console.error("Executive summary fetch error:", e);
    }
}

function setupHumanDecisionHandler() {
    const btn = document.getElementById('submit-decision-btn');
    if (!btn) return;

    btn.addEventListener('click', async () => {
        if (!latestEvalData || !latestEvalData.evaluation_id) {
            alert('Please screen a candidate first before recording a decision.');
            return;
        }

        const decision = document.getElementById('recruiter-decision-select')?.value || 'SHORTLIST';
        const notes = document.getElementById('recruiter-notes-input')?.value || '';

        try {
            const formData = new FormData();
            formData.append('evaluation_id', latestEvalData.evaluation_id);
            formData.append('recruiter_name', 'Lead Recruiter');
            formData.append('decision', decision);
            formData.append('recruiter_notes', notes);

            const res = await authFetch(`${API_BASE}/recruiter/record-decision`, { method: 'POST', body: formData });
            if (res.ok) {
                const badge = document.getElementById('decision-status-badge');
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

function setupBenchmarkModal() {
    const modalEl = document.getElementById('benchmarkModal');
    if (!modalEl) return;
    const modal = new bootstrap.Modal(modalEl);

    const openBtns = [
        document.getElementById('open-benchmark-modal-btn'),
        document.getElementById('open-benchmark-btn-top'),
        document.getElementById('sidebar-open-benchmarks')
    ];
    openBtns.forEach(btn => {
        if (!btn) return;
        btn.addEventListener('click', async () => {
            const drawerEl = document.getElementById('rightSidebarMenu');
            if (drawerEl) {
                const drawerInstance = bootstrap.Offcanvas.getInstance(drawerEl);
                if (drawerInstance) drawerInstance.hide();
            }
            modal.show();
            await runBenchmarkSuite();
        });
    });
}

function setupClearScreenings() {
    const clearBtn = document.getElementById('clear-screenings-btn');
    if (!clearBtn) return;

    clearBtn.addEventListener('click', async () => {
        if (!confirm('Are you sure you want to clear all screened candidate evaluations? This action cannot be undone.')) {
            return;
        }

        clearBtn.disabled = true;
        clearBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-1"></i> Clearing Screened Resumes...';

        try {
            const res = await authFetch(`${API_BASE}/screenings/clear`, { method: 'POST' });
            if (res.ok) {
                const data = await res.json();
                alert(data.message || 'All screened resumes have been cleared.');
                await fetchDashboardStats();
                await loadRecruiterJobCards();
                renderScreeningTable([]);
            } else {
                alert('Failed to clear screened resumes.');
            }
        } catch (err) {
            alert('Error clearing screenings: ' + err.message);
        } finally {
            clearBtn.disabled = false;
            clearBtn.innerHTML = '<i class="fa-solid fa-trash-can me-1"></i> Clear Screened Resumes';
        }
    });
}

async function runBenchmarkSuite() {
    const loading = document.getElementById('benchmark-content-loading');
    const results = document.getElementById('benchmark-content-results');
    const tbody = document.getElementById('benchmark-table-body');
    const setupEl = document.getElementById('benchmark-setup-details');

    if (loading) loading.classList.remove('d-none');
    if (results) results.classList.add('d-none');

    try {
        const res = await authFetch(`${API_BASE}/benchmark/comparative`);
        if (res.ok) {
            const data = await res.json();
            if (tbody) {
                tbody.innerHTML = (data.comparative_metrics || []).map(m => `
                    <tr class="${m.method.includes('Proposed') ? 'table-primary fw-semibold' : ''}">
                        <td><strong>${m.method}</strong></td>
                        <td><span class="badge bg-success">${(m.precision_at_2 * 100).toFixed(0)}%</span></td>
                        <td><span class="badge bg-info">${(m.recall_at_2 * 100).toFixed(0)}%</span></td>
                        <td>${m.ndcg_at_3}</td>
                        <td>${m.mean_score}%</td>
                        <td><small class="text-secondary"><strong>Pros:</strong> ${m.advantages}<br><strong>Trade-offs:</strong> ${m.limitations}</small></td>
                    </tr>
                `).join('');
            }
            if (setupEl) {
                const cfg = data.experimental_configuration || {};
                const w = cfg.hybrid_weights || {};
                const wText = w.projects != null
                    ? `Semantic (${Math.round((w.semantic ?? 0) * 100)}%), Skills (${Math.round((w.skill ?? 0) * 100)}%), Exp (${Math.round((w.experience ?? 0) * 100)}%), Projects (${Math.round((w.projects ?? 0) * 100)}%), Edu (${Math.round((w.education ?? 0) * 100)}%).`
                    : `Semantic (${Math.round((w.semantic ?? 0.4) * 100)}%), Skills (${Math.round((w.skill ?? 0.35) * 100)}%), Exp (${Math.round((w.experience ?? 0.25) * 100)}%).`;
                setupEl.innerHTML = `
                    Model: <strong>${escapeHtml(cfg.model_name)}</strong> &bull; Dim: <strong>${escapeHtml(cfg.embedding_dimension)}</strong> &bull; Metric: <strong>${escapeHtml(cfg.similarity_metric)}</strong> &bull; Latency: <strong>${escapeHtml(data.execution_latency_ms)} ms</strong><br>
                    Scoring Weights: ${wText}
                `;
            }
            if (loading) loading.classList.add('d-none');
            if (results) results.classList.remove('d-none');
        }
    } catch (e) {
        console.error("Benchmark error:", e);
    }
}

function setupLiveJobSync() {
    const syncBtn = document.getElementById('sync-live-jobs-dash-btn');
    if (!syncBtn) return;

    syncBtn.addEventListener('click', async () => {
        syncBtn.disabled = true;
        syncBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-1"></i> Syncing Live Jobs...';

        try {
            const res = await authFetch(`${API_BASE}/jobs/sync-live`, { method: 'POST' });
            if (res.ok) {
                const data = await res.json();
                alert(data.message || 'Live real-world jobs synced successfully!');
                await loadJobsDropdown();
                await loadRecruiterJobCards();
                await fetchDashboardStats();
            } else {
                alert('Failed to sync live jobs.');
            }
        } catch (err) {
            alert('Sync error: ' + err.message);
        } finally {
            syncBtn.disabled = false;
            syncBtn.innerHTML = '<i class="fa-solid fa-arrows-rotate me-1 text-primary-blue"></i> Sync Live Jobs';
        }
    });
}

function setupEmailModal() {
    const openBtn = document.getElementById('rec-open-email-modal-btn');
    if (!openBtn) return;

    const emailModal = new bootstrap.Modal(document.getElementById('emailModal'));

    openBtn.addEventListener('click', () => {
        if (!latestEvalData) return;
        generateEmail('shortlist', latestEvalData);
        emailModal.show();
    });

    document.getElementById('email-type-shortlist')?.addEventListener('click', () => {
        if (!latestEvalData) return;
        document.getElementById('email-type-shortlist').className = 'btn btn-sm btn-primary active rounded-pill';
        document.getElementById('email-type-reject').className = 'btn btn-sm btn-outline-secondary rounded-pill';
        generateEmail('shortlist', latestEvalData);
    });

    document.getElementById('email-type-reject')?.addEventListener('click', () => {
        if (!latestEvalData) return;
        document.getElementById('email-type-reject').className = 'btn btn-sm btn-danger active rounded-pill';
        document.getElementById('email-type-shortlist').className = 'btn btn-sm btn-outline-secondary rounded-pill';
        generateEmail('reject', latestEvalData);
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

function setBar(barId, valId, val) {
    const bar = document.getElementById(barId);
    const text = document.getElementById(valId);
    if (bar) bar.style.width = `${val}%`;
    if (text) text.innerText = `${val}%`;
}

function renderScoreChart(dist) {
    const ctx = document.getElementById('scoreChart')?.getContext('2d');
    if (!ctx) return;

    if (window.myScoreChart) window.myScoreChart.destroy();

    window.myScoreChart = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: ['0-40%', '41-60%', '61-80%', '81-100%'],
            datasets: [{
                label: 'Candidates',
                data: dist,
                backgroundColor: ['#ef4444', '#f59e0b', '#1d68e5', '#10b981'],
                borderRadius: 8
            }]
        },
        options: {
            responsive: true,
            plugins: { legend: { display: false } },
            scales: {
                x: { grid: { display: false }, ticks: { font: { family: 'Plus Jakarta Sans', weight: '600' } } },
                y: { grid: { color: 'rgba(0, 0, 0, 0.06)' }, beginAtZero: true, ticks: { precision: 0 } }
            }
        }
    });
}

function renderScreeningTable(items) {
    const tbody = document.getElementById('screening-table-body');
    if (!tbody) return;

    if (!items || items.length === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center text-secondary py-4">No screening records found for this selection.</td></tr>';
        return;
    }

    // Sort by score descending BEFORE deduplicating so the best evaluation per candidate is always kept
    const sortedItems = [...items].sort((a, b) => (b.score ?? b.overall_score ?? 0) - (a.score ?? a.overall_score ?? 0));
    const seen = new Map();
    const unique = [];
    for (const item of sortedItems) {
        const key = `${(item.candidate_name || '').trim().toLowerCase()}::${item.job_id ?? ''}`;
        if (!seen.has(key)) {
            seen.set(key, true);
            unique.push(item);
        }
    }

    function rankBadge(rank) {
        if (rank === 1) return `<span class="badge" style="background:#FFD700;color:#333;font-size:1rem;" title="Rank 1">🥇 #1</span>`;
        if (rank === 2) return `<span class="badge" style="background:#C0C0C0;color:#333;font-size:1rem;" title="Rank 2">🥈 #2</span>`;
        if (rank === 3) return `<span class="badge" style="background:#CD7F32;color:#fff;font-size:1rem;" title="Rank 3">🥉 #3</span>`;
        return `<span class="badge bg-light text-dark border" style="font-size:0.85rem;">#${rank}</span>`;
    }

    tbody.innerHTML = unique.map((item, idx) => {
        const rank = idx + 1;
        const score = item.score ?? item.overall_score ?? 0;
        const scoreColor = score >= 80 ? 'success' : score >= 60 ? 'primary' : score >= 40 ? 'warning' : 'danger';
        return `
        <tr>
            <td class="text-center align-middle">${rankBadge(rank)}</td>
            <td class="fw-bold align-middle">${escapeHtml(item.candidate_name || 'Candidate')}</td>
            <td class="align-middle"><span class="badge bg-secondary">${escapeHtml(item.job_title || 'Position')}</span></td>
            <td class="align-middle"><span class="badge bg-${scoreColor} fs-6">${score}%</span></td>
            <td class="align-middle">
                ${item.is_duplicate
                    ? '<span class="badge bg-danger"><i class="fa-solid fa-triangle-exclamation me-1"></i>Duplicate</span>'
                    : '<span class="badge bg-success"><i class="fa-solid fa-check me-1"></i>Unique</span>'}
            </td>
            <td class="align-middle">
                <button class="btn btn-sm btn-outline-success rounded-pill view-resume-btn me-1" data-index="${idx}" title="Inspect Evidence-Grounded Resume Highlights">
                    <i class="fa-solid fa-file-invoice me-1"></i> Resume
                </button>
                <button class="btn btn-sm btn-outline-primary rounded-pill view-screen-btn" data-index="${idx}">
                    <i class="fa-solid fa-eye me-1"></i> View XAI
                </button>
            </td>
        </tr>`;
    }).join('');

    tbody.querySelectorAll('.view-resume-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const idx = parseInt(btn.getAttribute('data-index'));
            const record = unique[idx];
            if (record && window.openResumeHighlightModal) {
                window.openResumeHighlightModal({
                    evaluationId: record.evaluation_id,
                    resumeId: record.resume_id,
                    jobId: record.job_id
                });
            }
        });
    });

    tbody.querySelectorAll('.view-screen-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const idx = parseInt(btn.getAttribute('data-index'));
            const record = unique[idx];
            if (record) {
                sessionStorage.setItem('latest_eval', JSON.stringify(record));
                window.location.href = 'results.html';
            }
        });
    });
}

let currentFilteredJobId = null;
let jobFilterButtonsBound = false;

async function loadRecruiterJobCards() {
    const grid = document.getElementById('recruiter-jobs-grid');
    if (!grid) return;

    if (!jobFilterButtonsBound) {
        jobFilterButtonsBound = true;
        document.getElementById('show-all-jobs-btn')?.addEventListener('click', clearJobFilter);
        document.getElementById('leaderboard-reset-btn')?.addEventListener('click', clearJobFilter);
    }

    try {
        const res = await authFetch(`${API_BASE}/jobs/with-stats`);
        if (res.ok) {
            const jobs = await res.json();
            if (!jobs || jobs.length === 0) {
                grid.innerHTML = '<div class="col-12 text-center text-secondary py-3">No job descriptions provided yet. Click "Add / Screen Role" to create one!</div>';
                return;
            }

            grid.innerHTML = jobs.map(j => `
                <div class="col-md-6 col-lg-4">
                    <div class="job-card-recruiter ${currentFilteredJobId === j.id ? 'active-job' : ''}" id="job-card-${j.id}" data-job-id="${j.id}" data-job-title="${escapeHtml(j.title)}">
                        <div>
                            <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
                                <span class="badge bg-secondary text-light">${escapeHtml(j.department || 'General')}</span>
                                <span class="badge ${j.screened_count > 0 ? 'bg-primary' : 'bg-light text-secondary border'}">
                                    <i class="fa-solid fa-file-invoice me-1"></i>${j.screened_count} Screened
                                </span>
                            </div>
                            <h6 class="job-title">${escapeHtml(j.title)}</h6>
                            <p class="job-desc">${escapeHtml(j.description || 'No job description provided.')}</p>
                            <div class="d-flex flex-wrap gap-1 mb-3">
                                ${(j.required_skills || []).slice(0, 4).map(s => `<span class="badge bg-light text-primary border" style="font-size: 0.72rem;">${escapeHtml(s)}</span>`).join('')}
                                ${(j.required_skills || []).length > 4 ? `<span class="badge bg-light text-secondary" style="font-size: 0.72rem;">+${j.required_skills.length - 4}</span>` : ''}
                            </div>
                        </div>
                        <div class="pt-2 border-top d-flex justify-content-between align-items-center">
                            <small class="text-secondary">
                                <i class="fa-solid fa-clock me-1"></i>${j.min_experience_years}+ Yrs
                                ${j.avg_score > 0 ? ` &bull; <span class="text-success fw-semibold">${j.avg_score}% Avg</span>` : ''}
                            </small>
                            <span class="btn-outline-woco py-1 px-2" style="font-size: 0.78rem;">
                                View Resumes <i class="fa-solid fa-arrow-right ms-1"></i>
                            </span>
                        </div>
                    </div>
                </div>
            `).join('');

            grid.querySelectorAll('.job-card-recruiter').forEach(card => {
                card.addEventListener('click', () => {
                    const jId = parseInt(card.getAttribute('data-job-id'));
                    const jTitle = card.getAttribute('data-job-title');
                    filterScreeningsByJob(jId, jTitle);
                });
            });
        }
    } catch (err) {
        console.error("Error loading recruiter jobs:", err);
        grid.innerHTML = '<div class="col-12 text-center text-danger py-3">Error loading Job Descriptions.</div>';
    }
}

async function filterScreeningsByJob(jobId, jobTitle) {
    currentFilteredJobId = jobId;
    document.querySelectorAll('.job-card-recruiter').forEach(card => card.classList.remove('active-job'));
    const activeCard = document.getElementById(`job-card-${jobId}`);
    if (activeCard) activeCard.classList.add('active-job');

    const allBtn = document.getElementById('show-all-jobs-btn');
    if (allBtn) allBtn.classList.remove('active');

    const filterBadge = document.getElementById('leaderboard-filter-badge');
    const filterJobName = document.getElementById('filter-job-name');
    const resetBtn = document.getElementById('leaderboard-reset-btn');
    if (filterBadge && filterJobName) {
        filterJobName.innerText = jobTitle;
        filterBadge.classList.remove('d-none');
    }
    if (resetBtn) resetBtn.classList.remove('d-none');

    const tbody = document.getElementById('screening-table-body');
    if (tbody) tbody.innerHTML = `<tr><td colspan="6" class="text-center text-secondary py-4"><i class="fa-solid fa-spinner fa-spin me-2"></i>Loading resumes screened for <strong>${escapeHtml(jobTitle)}</strong>...</td></tr>`;

    try {
        const res = await authFetch(`${API_BASE}/jobs/${jobId}/screenings`);
        if (res.ok) {
            const data = await res.json();
            renderScreeningTable(data.screenings || []);
        } else {
            tbody.innerHTML = '<tr><td colspan="6" class="text-center text-danger py-4">Failed to load resumes for this job.</td></tr>';
        }
    } catch (e) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center text-danger py-4">Network error loading resumes.</td></tr>';
    }

    const lbSection = document.getElementById('leaderboard-section');
    if (lbSection) lbSection.scrollIntoView({ behavior: 'smooth' });
}

async function clearJobFilter() {
    currentFilteredJobId = null;
    document.querySelectorAll('.job-card-recruiter').forEach(card => card.classList.remove('active-job'));

    const allBtn = document.getElementById('show-all-jobs-btn');
    if (allBtn) allBtn.classList.add('active');

    const filterBadge = document.getElementById('leaderboard-filter-badge');
    const resetBtn = document.getElementById('leaderboard-reset-btn');
    if (filterBadge) filterBadge.classList.add('d-none');
    if (resetBtn) resetBtn.classList.add('d-none');

    const tbody = document.getElementById('screening-table-body');
    if (tbody) tbody.innerHTML = `<tr><td colspan="6" class="text-center text-secondary py-4"><i class="fa-solid fa-spinner fa-spin me-2"></i>Loading all screened candidate resumes...</td></tr>`;

    try {
        const res = await authFetch(`${API_BASE}/screenings`);
        if (res.ok) {
            const data = await res.json();
            renderScreeningTable(data.screenings || []);
        } else {
            await fetchDashboardStats(true);
        }
    } catch (e) {
        await fetchDashboardStats(true);
    }

    fetchDashboardStats(false);
    const lbSection = document.getElementById('leaderboard-section');
    if (lbSection) lbSection.scrollIntoView({ behavior: 'smooth' });
}

function escapeHtml(str) {
    if (!str) return '';
    return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

window.filterScreeningsByJob = filterScreeningsByJob;
window.clearJobFilter = clearJobFilter;

function setupUploadPage() {
    const jobDropdown = document.getElementById('job-select-dropdown');
    const saveJobBtn = document.getElementById('save-job-btn');
    const resumeFileInput = document.getElementById('resume-file-input');
    const runScreenBtn = document.getElementById('run-screen-btn');

    if (!jobDropdown && !runScreenBtn) return;

    async function loadUploadJobs() {
        if (!jobDropdown) return;
        try {
            const res = await fetch(`${API_BASE}/jobs`);
            if (res.ok) {
                const jobs = await res.json();
                if (jobs.length === 0) {
                    jobDropdown.innerHTML = '<option value="">No active job openings available. Create one below!</option>';
                    return;
                }
                jobDropdown.innerHTML = '<option value="">-- Select a Target Job Opening --</option>' +
                    jobs.map(j => `<option value="${j.id}">${escapeHtml(j.title)} (${escapeHtml(j.department || 'General')})</option>`).join('');
            }
        } catch (e) {
            jobDropdown.innerHTML = '<option value="">Error loading job postings</option>';
        }
    }
    loadUploadJobs();

    if (saveJobBtn) {
        saveJobBtn.addEventListener('click', async () => {
            const title = document.getElementById('job-title-input')?.value.trim();
            const skills = document.getElementById('job-skills-input')?.value.trim();
            const exp = parseFloat(document.getElementById('job-exp-input')?.value || 3.0);
            const desc = document.getElementById('job-desc-input')?.value.trim();

            if (!title || !desc) {
                alert('Please provide Job Title and Description.');
                return;
            }

            try {
                const reqSkills = skills ? skills.split(',').map(s => s.trim()).filter(Boolean) : [];
                const res = await authFetch(`${API_BASE}/jobs`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        title: title,
                        department: 'Custom Role',
                        description: desc,
                        required_skills: reqSkills,
                        optional_skills: [],
                        min_experience_years: exp
                    })
                });

                if (res.ok) {
                    alert('Job Description saved successfully!');
                    await loadUploadJobs();
                    const selectTab = document.getElementById('pills-select-tab');
                    if (selectTab) selectTab.click();
                } else {
                    alert('Error saving Job Description.');
                }
            } catch (err) {
                alert('Network error saving job: ' + err.message);
            }
        });
    }

    let selectedFile = null;
    let uploadedResumeId = null;
    const uploadForm = document.getElementById('upload-form');
    const uploadBtn = document.getElementById('upload-btn');
    const fileInfoEl = document.getElementById('file-info');

    if (resumeFileInput) {
        resumeFileInput.addEventListener('change', async (e) => {
            const file = e.target.files[0];
            if (!file) return;
            selectedFile = file;
            uploadedResumeId = null;

            const processedIdInput = document.getElementById('processed-resume-id');
            if (processedIdInput) processedIdInput.value = '';
            if (fileInfoEl) {
                fileInfoEl.textContent = `Selected: ${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
                fileInfoEl.classList.remove('d-none');
            }

            const successBox = document.getElementById('resume-success-box');
            if (successBox) {
                successBox.classList.remove('d-none');
                document.getElementById('parsed-name') && (document.getElementById('parsed-name').innerText = file.name);
            }
            if (runScreenBtn) runScreenBtn.disabled = false;
        });
    }

    if (uploadForm) {
        uploadForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            if (!selectedFile) {
                alert('Please choose a resume file first.');
                return;
            }
            if (uploadBtn) {
                uploadBtn.disabled = true;
                uploadBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-2"></i> Processing Resume...';
            }
            try {
                const formData = new FormData();
                formData.append('file', selectedFile);
                const cNameInput = document.getElementById('candidate-name-input')?.value.trim();
                if (cNameInput) formData.append('candidate_name', cNameInput);

                const res = await authFetch(`${API_BASE}/resumes/upload`, {
                    method: 'POST',
                    body: formData
                });
                if (!res.ok) {
                    const err = await res.json().catch(() => ({}));
                    throw new Error(err.detail || `HTTP ${res.status}`);
                }
                const saved = await res.json();
                if (saved.profile_updated && saved.updated_profile && typeof window.syncUserProfileCache === 'function') {
                    window.syncUserProfileCache(saved.updated_profile);
                    if (typeof window.showProfileToast === 'function') {
                        window.showProfileToast('Your profile was updated from your uploaded resume!', 'success');
                    }
                }
                uploadedResumeId = saved.id;
                const processedIdInput = document.getElementById('processed-resume-id');
                if (processedIdInput) processedIdInput.value = saved.id;

                const successBox = document.getElementById('resume-success-box');
                if (successBox) successBox.classList.remove('d-none');
                document.getElementById('parsed-name') && (document.getElementById('parsed-name').innerText = saved.candidate_name || selectedFile.name);
                document.getElementById('parsed-email') && (document.getElementById('parsed-email').innerText = saved.email || 'Not detected');
                document.getElementById('parsed-exp') && (document.getElementById('parsed-exp').innerText = saved.experience_years ?? 0);
                const skillsContainer = document.getElementById('parsed-skills');
                if (skillsContainer) {
                    const sks = saved.skills || [];
                    skillsContainer.innerHTML = sks.length
                        ? sks.map(s => `<span class="badge bg-primary-subtle text-primary border me-1 mb-1">${escapeHtml(s)}</span>`).join('')
                        : '<span class="text-secondary">No skills detected</span>';
                }
                if (runScreenBtn) runScreenBtn.disabled = false;
            } catch (err) {
                alert('Error uploading resume: ' + err.message);
            } finally {
                if (uploadBtn) {
                    uploadBtn.disabled = false;
                    uploadBtn.innerHTML = '<i class="fa-solid fa-upload me-2"></i> Upload & Process Resume';
                }
            }
        });
    }

    if (runScreenBtn) {
        runScreenBtn.addEventListener('click', async () => {
            const jobId = jobDropdown ? jobDropdown.value : '';
            if (!selectedFile && !uploadedResumeId) {
                alert('Please select a resume file first.');
                return;
            }
            if (!jobId) {
                alert('Please select a Target Job Posting from the dropdown.');
                return;
            }

            runScreenBtn.disabled = true;
            runScreenBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-2"></i> Analyzing Multi-Factor Match...';

            try {
                const formData = new FormData();
                let endpoint = `${API_BASE}/screen-upload`;
                if (uploadedResumeId) {
                    endpoint = `${API_BASE}/screen`;
                    formData.append('resume_id', uploadedResumeId);
                    formData.append('job_id', jobId);
                } else {
                    formData.append('file', selectedFile);
                    formData.append('job_id', jobId);
                    const cNameInput = document.getElementById('candidate-name-input')?.value.trim();
                    if (cNameInput) formData.append('candidate_name', cNameInput);
                }

                const res = await authFetch(endpoint, {
                    method: 'POST',
                    body: formData
                });

                if (res.ok) {
                    const evalData = await res.json();
                    if (evalData.profile_updated && evalData.updated_profile && typeof window.syncUserProfileCache === 'function') {
                        window.syncUserProfileCache(evalData.updated_profile);
                    }
                    sessionStorage.setItem('latest_eval', JSON.stringify(evalData));
                    window.location.href = 'results.html';
                } else {
                    const err = await res.json().catch(() => ({}));
                    alert('Evaluation failed: ' + (err.detail || `HTTP ${res.status}`));
                    runScreenBtn.disabled = false;
                    runScreenBtn.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles me-2"></i> Run AI Match & Generate XAI Report';
                }
            } catch (err) {
                alert('Screening error: ' + err.message);
                runScreenBtn.disabled = false;
                runScreenBtn.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles me-2"></i> Run AI Match & Generate XAI Report';
            }
        });
    }
}
