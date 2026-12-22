const API_BASE = '/api/v1';

document.addEventListener('DOMContentLoaded', () => {
    try { initTabNavigation(); } catch (e) { console.warn('initTabNavigation error:', e); }
    try { initApplicationTracker(); } catch (e) { console.warn('initApplicationTracker error:', e); }
    try { loadJobsDropdown(); } catch (e) { console.warn('loadJobsDropdown error:', e); }
    try { loadCandidateJobsGrid(); } catch (e) { console.warn('loadCandidateJobsGrid error:', e); }
    try { setupOptimizerForm(); } catch (e) { console.warn('setupOptimizerForm error:', e); }
    try { setupLiveJobSync(); } catch (e) { console.warn('setupLiveJobSync error:', e); }
    try { setupSkillRoadmap(); } catch (e) { console.warn('setupSkillRoadmap error:', e); }
    try { setupGlobalDirectActionTriggers(); } catch (e) { console.warn('setupGlobalDirectActionTriggers error:', e); }
});

function initTabNavigation() {
    function switchTab(tabId) {
        const tabBtn = document.getElementById(tabId);
        if (tabBtn) {
            bootstrap.Tab.getOrCreateInstance(tabBtn).show();
            syncDrawerActiveState(tabId);
        }
    }

    function syncDrawerActiveState(tabId) {
        const drawerScreening = document.getElementById('drawer-link-screening');
        const drawerTracker = document.getElementById('drawer-link-tracker');
        if (tabId === 'tab-tracker-btn') {
            if (drawerScreening) drawerScreening.classList.remove('active');
            if (drawerTracker) drawerTracker.classList.add('active');
        } else {
            if (drawerScreening) drawerScreening.classList.add('active');
            if (drawerTracker) drawerTracker.classList.remove('active');
        }
    }

    // Handle initial hash
    if (window.location.hash === '#tracker') {
        switchTab('tab-tracker-btn');
    }

    // Listen to hash changes
    window.addEventListener('hashchange', () => {
        if (window.location.hash === '#tracker') {
            switchTab('tab-tracker-btn');
        } else {
            switchTab('tab-screening-btn');
        }
    });

    // Tab event listeners for Bootstrap tabs
    const trackerTabBtn = document.getElementById('tab-tracker-btn');
    if (trackerTabBtn) {
        trackerTabBtn.addEventListener('shown.bs.tab', () => {
            window.location.hash = '#tracker';
            syncDrawerActiveState('tab-tracker-btn');
        });
    }

    const screeningTabBtn = document.getElementById('tab-screening-btn');
    if (screeningTabBtn) {
        screeningTabBtn.addEventListener('shown.bs.tab', () => {
            if (window.location.hash === '#tracker') {
                history.replaceState(null, null, window.location.pathname);
            }
            syncDrawerActiveState('tab-screening-btn');
        });
    }

    // Drawer links navigation
    const drawerTrackerLink = document.getElementById('drawer-link-tracker');
    if (drawerTrackerLink) {
        drawerTrackerLink.addEventListener('click', (e) => {
            e.preventDefault();
            switchTab('tab-tracker-btn');
            window.location.hash = '#tracker';
            closeDrawer();
        });
    }

    const drawerScreeningLink = document.getElementById('drawer-link-screening');
    if (drawerScreeningLink) {
        drawerScreeningLink.addEventListener('click', (e) => {
            e.preventDefault();
            switchTab('tab-screening-btn');
            window.location.hash = '';
            closeDrawer();
        });
    }
}

function closeDrawer() {
    const offcanvasEl = document.getElementById('rightSidebarMenu');
    if (offcanvasEl) {
        const offcanvas = bootstrap.Offcanvas.getInstance(offcanvasEl);
        if (offcanvas) offcanvas.hide();
    }
}

function setupLiveJobSync() {
    const syncBtn = document.getElementById('sync-live-jobs-btn');
    if (!syncBtn) return;

    // POST /jobs/sync-live is recruiter-only (DEF-039): hide button for non-recruiters
    const activeUser = typeof getAuthUser === 'function' ? getAuthUser() : null;
    if (!activeUser || (activeUser.role || '').toLowerCase() !== 'recruiter') {
        syncBtn.classList.add('d-none');
        return;
    }

    syncBtn.addEventListener('click', async () => {
        syncBtn.disabled = true;
        syncBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-1"></i> Syncing Live Jobs...';

        try {
            const res = await authFetch(`${API_BASE}/jobs/sync-live`, { method: 'POST' });
            if (res.ok) {
                const data = await res.json();
                alert(data.message || 'Live real-world jobs synced successfully!');
                await loadJobsDropdown();
                await loadCandidateJobsGrid();
            } else {
                alert('Failed to sync live jobs.');
            }
        } catch (err) {
            alert('Sync error: ' + err.message);
        } finally {
            syncBtn.disabled = false;
            syncBtn.innerHTML = '<i class="fa-solid fa-earth-americas me-1"></i> Sync Live Real-World Jobs';
        }
    });
}

async function loadJobsDropdown() {
    const dropdown = document.getElementById('cand-job-select');
    if (!dropdown) return;

    try {
        const res = await fetch(`${API_BASE}/jobs`);
        if (res.ok) {
            const jobs = await res.json();
            if (jobs.length === 0) {
                dropdown.innerHTML = '<option value="">No job openings available.</option>';
                return;
            }
            dropdown.innerHTML = '<option value="">-- Select a Target Job Opening --</option>' +
                jobs.map(j => `<option value="${j.id}">${escapeHtml(j.title)} (${escapeHtml(j.department || 'General')})</option>`).join('');
        }
    } catch (err) {
        dropdown.innerHTML = '<option value="">Error loading jobs</option>';
    }
}

async function loadCandidateJobsGrid() {
    const grid = document.getElementById('candidate-jobs-grid');
    if (!grid) return;

    try {
        const res = await fetch(`${API_BASE}/jobs`);
        if (res.ok) {
            const jobs = await res.json();
            if (jobs.length === 0) {
                grid.innerHTML = '<div class="col-12 text-center text-secondary py-3">No active job opportunities found.</div>';
                return;
            }
            grid.innerHTML = jobs.map(j => `
                <div class="col-md-6 col-lg-4">
                    <div class="glass-card p-3 h-100 d-flex flex-column justify-content-between">
                        <div>
                            <span class="badge bg-primary bg-opacity-10 text-primary-blue mb-2">${j.department || 'Opening'}</span>
                            <h6 class="fw-bold text-dark mb-1">${escapeHtml(j.title)}</h6>
                            <p class="small text-secondary mb-2" style="max-height: 50px; overflow: hidden;">${escapeHtml(j.description)}</p>
                            <div class="mb-3">
                                ${(j.required_skills || []).map(s => `<span class="badge bg-light text-primary-blue border me-1 mb-1">${escapeHtml(s)}</span>`).join('')}
                            </div>
                        </div>
                        <div class="d-flex gap-2">
                            <button class="btn-primary-gradient btn-sm flex-grow-1 select-job-btn" data-jobid="${j.id}">
                                <i class="fa-solid fa-wand-magic-sparkles me-1"></i> Check Match Score
                            </button>
                            <button class="btn btn-sm btn-outline-primary rounded-pill px-3 track-job-btn" data-jobtitle="${escapeHtml(j.title)}" data-jobdept="${escapeHtml(j.department || 'Tech Corp')}" title="Track in Personal Job Tracker">
                                <i class="fa-solid fa-briefcase me-1"></i> Track
                            </button>
                        </div>
                    </div>
                </div>
            `).join('');

            document.querySelectorAll('.select-job-btn').forEach(btn => {
                btn.addEventListener('click', () => {
                    const jobId = btn.getAttribute('data-jobid');
                    const selectEl = document.getElementById('cand-job-select');
                    if (selectEl) selectEl.value = jobId;
                    
                    const fileInput = document.getElementById('cand-resume-file');
                    const textInput = document.getElementById('cand-resume-text');
                    const form = document.getElementById('candidate-opt-form');

                    window.scrollTo({ top: 0, behavior: 'smooth' });

                    if ((fileInput && fileInput.files[0]) || (textInput && textInput.value.trim())) {
                        if (form) form.dispatchEvent(new Event('submit'));
                    } else {
                        setTimeout(() => {
                            if (fileInput) fileInput.focus();
                        }, 200);
                    }
                });
            });

            document.querySelectorAll('.track-job-btn').forEach(btn => {
                btn.addEventListener('click', () => {
                    const jobTitle = btn.getAttribute('data-jobtitle');
                    const dept = btn.getAttribute('data-jobdept');

                    // Switch to Tracker tab
                    const trackerTabBtn = document.getElementById('tab-tracker-btn');
                    if (trackerTabBtn) {
                        bootstrap.Tab.getOrCreateInstance(trackerTabBtn).show();
                        window.location.hash = '#tracker';
                    }

                    openApplicationModal({
                        company_name: dept && dept !== 'General' ? dept : 'Tech Corp',
                        job_title: jobTitle,
                        location: 'Remote',
                        status: 'applied',
                        applied_date: new Date().toISOString()
                    });
                });
            });
        }
    } catch (e) {
        grid.innerHTML = '<div class="col-12 text-center text-danger py-3">Error loading jobs</div>';
    }
}

function setupOptimizerForm() {
    const form = document.getElementById('candidate-opt-form');
    if (!form) return;

    const fileInput = document.getElementById('cand-resume-file');
    const statusEl = document.getElementById('file-upload-status');

    // Gap 1 & User Request: Automatically analyze resume upon file selection
    if (fileInput) {
        fileInput.addEventListener('change', () => {
            const file = fileInput.files && fileInput.files[0];
            if (!file) return;

            // Auto-select first job if none chosen yet
            const jobSelect = document.getElementById('cand-job-select');
            if (jobSelect && jobSelect.selectedIndex <= 0 && jobSelect.options.length > 1) {
                jobSelect.selectedIndex = 1;
            }

            if (statusEl) {
                statusEl.className = 'alert alert-info py-2 px-3 small mt-2 d-flex align-items-center gap-2';
                statusEl.innerHTML = `<div class="spinner-border spinner-border-sm text-primary" role="status"></div><span>Analyzing <strong>${escapeHtml(file.name)}</strong>... Extracting skills, evaluating ATS presentation quality, and computing fit breakdown.</span>`;
                statusEl.classList.remove('d-none');
            }

            // Automatically submit the form to perform instant diagnostic
            form.dispatchEvent(new Event('submit', { cancelable: true }));
        });
    }

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const file = fileInput && fileInput.files ? fileInput.files[0] : null;
        const resumeText = document.getElementById('cand-resume-text')?.value || '';
        let jobId = document.getElementById('cand-job-select')?.value || '';
        let jobDesc = document.getElementById('cand-job-desc')?.value || '';

        if (!file && !resumeText.trim()) {
            return alert('Please upload a resume file OR paste your resume text.');
        }

        // Auto-select first available job from dropdown if user provided resume but no job
        const jobSelect = document.getElementById('cand-job-select');
        if (!jobId && !jobDesc.trim()) {
            if (jobSelect && jobSelect.options.length > 1) {
                jobSelect.selectedIndex = 1;
                jobId = jobSelect.value;
            }
        }

        const formData = new FormData();
        if (file) formData.append('file', file);
        if (resumeText.trim()) formData.append('resume_text', resumeText);
        if (jobId) formData.append('job_id', jobId);
        if (jobDesc.trim()) formData.append('job_description', jobDesc);

        const btn = document.getElementById('cand-analyze-btn');
        btn.disabled = true;
        btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-2"></i> Analyzing Diagnostic Fit & Quality...';

        try {
            const res = await authFetch(`${API_BASE}/candidate/optimize`, {
                method: 'POST',
                body: formData
            });

            if (res.ok) {
                const report = await res.json();
                if (report.profile_updated && report.updated_profile && typeof window.syncUserProfileCache === 'function') {
                    window.syncUserProfileCache(report.updated_profile);
                    if (typeof window.showProfileToast === 'function') {
                        window.showProfileToast('Your profile was updated from your uploaded resume!', 'success');
                    }
                }
                renderCandidateReport(report);
                if (statusEl) {
                    const syncNote = report.profile_updated ? ' Your profile details were also updated from this resume.' : '';
                    statusEl.className = 'alert alert-success py-2 px-3 small mt-2 d-flex align-items-center gap-2';
                    statusEl.innerHTML = `<i class="fa-solid fa-circle-check text-success"></i><span>Analysis complete for <strong>${escapeHtml(report.candidate_name || 'Resume')}</strong> against <strong>${escapeHtml(report.job_title || currentTargetRole || 'Target Role')}</strong>.${syncNote}</span>`;
                    setTimeout(() => { if (statusEl) statusEl.classList.add('d-none'); }, 4000);
                }
            } else {
                let errMsg = 'Analysis failed. Please check inputs.';
                try {
                    const text = await res.text();
                    try {
                        const err = JSON.parse(text);
                        errMsg = err.detail || errMsg;
                    } catch (_) {
                        errMsg = text || errMsg;
                    }
                } catch (readErr) {
                    errMsg = readErr.message || errMsg;
                }
                if (statusEl) {
                    statusEl.className = 'alert alert-danger py-2 px-3 small mt-2';
                    statusEl.innerText = 'Analysis failed: ' + errMsg;
                }
                alert('Analysis failed: ' + errMsg);
            }
        } catch (err) {
            if (statusEl) {
                statusEl.className = 'alert alert-danger py-2 px-3 small mt-2';
                statusEl.innerText = 'Error during optimization: ' + err.message;
            }
            alert('Error during optimization: ' + err.message);
        } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles me-2"></i> Analyze Fit & Skill Gaps';
        }
    });
}

function renderCandidateReport(data) {
    document.getElementById('cand-results-placeholder')?.classList.add('d-none');
    document.getElementById('cand-results-content')?.classList.remove('d-none');

    // Dual Gauges: Job Match vs Independent Resume Quality (Gap 9)
    const scoreVal = data.overall_score || 0;
    const qualityVal = data.resume_quality_score || 80.0;
    document.getElementById('cand-overall-score') && (document.getElementById('cand-overall-score').innerText = `${scoreVal}%`);
    document.getElementById('cand-quality-score') && (document.getElementById('cand-quality-score').innerText = `${qualityVal}%`);

    // Determine target role
    const selectEl = document.getElementById('cand-job-select');
    if (selectEl && selectEl.selectedIndex > 0) {
        currentTargetRole = selectEl.options[selectEl.selectedIndex].text.split('(')[0].trim();
    } else {
        currentTargetRole = (data.skill_gap_roadmap && data.skill_gap_roadmap.target_role) || 'Target Position';
    }

    // Populate Candidate Profile Card (Directly evaluated from user's uploaded resume)
    const candName = data.candidate_name || (data.parsed_candidate && data.parsed_candidate.candidate_name) || 'Candidate Resume';
    const candEmail = data.email || (data.parsed_candidate && data.parsed_candidate.email) || 'Evaluated Resume';
    const candPhone = data.phone || '';
    const candExp = (data.parsed_candidate && data.parsed_candidate.experience_years != null) ? data.parsed_candidate.experience_years : 3.0;
    const detectedSkills = (data.parsed_candidate && data.parsed_candidate.skills) || data.matched_skills || [];
    const metricsCount = (data.resume_quality_breakdown && data.resume_quality_breakdown.detected_metrics_count) || (data.counts && data.counts.metrics) || 0;

    const nameEl = document.getElementById('cand-profile-name');
    if (nameEl) nameEl.innerText = candName;
    const metaEl = document.getElementById('cand-profile-meta');
    if (metaEl) metaEl.innerText = `${candEmail}${candPhone ? ' • ' + candPhone : ''}`;
    const roleBadge = document.getElementById('cand-profile-target-role');
    if (roleBadge) roleBadge.innerText = currentTargetRole;
    const avatarEl = document.getElementById('cand-profile-avatar');
    if (avatarEl) {
        const initials = candName.split(' ').map(n => n[0]).join('').substring(0, 2).toUpperCase() || 'CV';
        avatarEl.innerText = initials;
    }

    const expSpan = document.getElementById('cand-detected-exp');
    if (expSpan) expSpan.innerHTML = `<i class="fa-solid fa-briefcase me-1 text-primary-blue"></i><strong>${candExp} yrs</strong> Experience`;
    const skillsSpan = document.getElementById('cand-detected-skills-count');
    if (skillsSpan) skillsSpan.innerHTML = `<i class="fa-solid fa-code me-1 text-success"></i><strong>${detectedSkills.length}</strong> Skills Extracted`;
    const metricsSpan = document.getElementById('cand-detected-metrics-count');
    if (metricsSpan) metricsSpan.innerHTML = `<i class="fa-solid fa-chart-line me-1 text-info"></i><strong>${metricsCount}</strong> Metrics Quantified`;

    // Populate Detailed Resume Quality Breakdown (Gap 9)
    const qBreakdown = data.resume_quality_breakdown || {};
    const wordCountEl = document.getElementById('cand-quality-word-count');
    if (wordCountEl) wordCountEl.innerText = `Word Count: ${qBreakdown.word_count || 0}`;
    const compEl = document.getElementById('q-completeness-val');
    if (compEl) compEl.innerText = `${qBreakdown.section_completeness_score != null ? qBreakdown.section_completeness_score : 85}%`;
    const verbsEl = document.getElementById('q-verbs-val');
    if (verbsEl) verbsEl.innerText = `${qBreakdown.action_verb_score != null ? qBreakdown.action_verb_score : 80}%`;
    const impactEl = document.getElementById('q-metrics-val');
    if (impactEl) impactEl.innerText = `${qBreakdown.quantifiable_impact_score != null ? qBreakdown.quantifiable_impact_score : 75}%`;
    const lengthEl = document.getElementById('q-length-val');
    if (lengthEl) lengthEl.innerText = `${qBreakdown.formatting_length_score != null ? qBreakdown.formatting_length_score : 90}%`;

    // Persist real user resume highlight data globally across session & storage
    const inlineHighlightData = data.highlight_data || {
        status: "success",
        evaluation_id: data.evaluation_id,
        resume_id: data.resume_id,
        job_id: data.job_id,
        candidate_name: candName,
        job_title: currentTargetRole || 'Position',
        overall_score: data.overall_score || 0,
        matched_skills: data.matched_skills || [],
        missing_skills: data.missing_skills || [],
        all_candidate_skills: detectedSkills,
        raw_text: data.raw_text || (data.parsed_candidate && data.parsed_candidate.raw_text) || '',
        highlighted_html: data.highlighted_html || '',
        counts: data.counts || { matched: (data.matched_skills || []).length, missing: (data.missing_skills || []).length, metrics: metricsCount, education: 0 }
    };
    window.currentUserResumeHighlightData = inlineHighlightData;
    try {
        localStorage.setItem('ats_user_resume_highlight', JSON.stringify(inlineHighlightData));
        sessionStorage.setItem('latest_eval', JSON.stringify({
            evaluation_id: data.evaluation_id,
            resume_id: data.resume_id,
            job_id: data.job_id
        }));
    } catch (_) {}

    // Wire up Resume Viewer button
    const rvBtn = document.getElementById('cand-open-resume-viewer-btn');
    if (rvBtn) {
        rvBtn.onclick = (e) => {
            e.preventDefault();
            if (window.openResumeHighlightModal) {
                window.openResumeHighlightModal({ inlineData: inlineHighlightData });
            }
        };
    }
    const topRvBtn = document.getElementById('top-open-resume-viewer-btn');
    if (topRvBtn) {
        topRvBtn.onclick = (e) => {
            e.preventDefault();
            if (window.openResumeHighlightModal) {
                window.openResumeHighlightModal({ inlineData: inlineHighlightData });
            }
        };
    }

    // Bars
    setBar('cand-semantic-bar', 'cand-semantic-val', data.semantic_score || 0);
    setBar('cand-skill-bar', 'cand-skill-val', data.skill_score || 0);

    // Missing Skill Gaps (Gap 3)
    const missingEl = document.getElementById('cand-missing-skills');
    if (missingEl) {
        if (data.missing_skills && data.missing_skills.length > 0) {
            missingEl.innerHTML = data.missing_skills.map(s => `<span class="badge bg-danger me-1 mb-1"><i class="fa-solid fa-plus me-1"></i>${escapeHtml(s)}</span>`).join('');
        } else {
            missingEl.innerHTML = '<span class="text-success small fw-bold"><i class="fa-solid fa-check-double me-1"></i> Excellent match! Core skills covered. Advanced leveling roadmap recommended below.</span>';
        }
    }

    // Update Skill-Gap Roadmap state and trigger buttons
    currentMissingSkills = data.missing_skills || [];
    currentSkillRoadmap = data.skill_gap_roadmap || null;
    window.currentCandidateMissingSkills = currentMissingSkills;
    window.currentCandidateRoadmap = currentSkillRoadmap;

    const roadmapTopBtn = document.getElementById('cand-open-roadmap-btn');
    const roadmapTriggerBtn = document.getElementById('btn-trigger-skill-roadmap');
    const roadmapCallout = document.getElementById('cand-roadmap-callout');
    const roadmapCalloutBtn = document.getElementById('btn-open-roadmap-cta');

    const openRoadmapAction = (e) => {
        if (e && e.preventDefault) e.preventDefault();
        if (window.openSkillRoadmapModal) {
            window.openSkillRoadmapModal({
                missingSkills: currentMissingSkills,
                roadmapData: currentSkillRoadmap,
                targetRole: currentTargetRole
            });
        }
    };

    // Keep roadmap buttons visible and actionable
    if (roadmapTopBtn) {
        roadmapTopBtn.classList.remove('d-none');
        roadmapTopBtn.onclick = openRoadmapAction;
    }
    if (roadmapTriggerBtn) {
        roadmapTriggerBtn.classList.remove('d-none');
        roadmapTriggerBtn.onclick = openRoadmapAction;
    }
    if (roadmapCallout) roadmapCallout.classList.remove('d-none');
    if (roadmapCalloutBtn) {
        roadmapCalloutBtn.onclick = openRoadmapAction;
    }

    // Actionable Guidance & Improvement Steps (Gap 10)
    const actionEl = document.getElementById('cand-action-items');
    if (actionEl) {
        const feedback = data.actionable_feedback || [];
        if (feedback.length === 0) {
            actionEl.innerHTML = '<div class="p-2 border rounded bg-white small text-success fw-bold"><i class="fa-solid fa-star me-1"></i> Profile demonstrates solid alignment across all key criteria.</div>';
        } else {
            actionEl.innerHTML = feedback.map(item => `
                <div class="p-2 border rounded bg-white small d-flex align-items-start gap-2">
                    <span class="badge ${item.priority === 'HIGH' ? 'bg-danger' : item.priority === 'MEDIUM' ? 'bg-warning text-dark' : 'bg-info text-dark'}">${item.priority}</span>
                    <span>${escapeHtml(item.message)}</span>
                </div>
            `).join('');
        }
    }
}

function setBar(barId, valId, val) {
    const bar = document.getElementById(barId);
    const text = document.getElementById(valId);
    if (bar) bar.style.width = `${val}%`;
    if (text) text.innerText = `${val}%`;
}

// =========================================================================
// Personalized Skill-Gap Learning Roadmap Controller (Feature Requested)
// =========================================================================

let currentSkillRoadmap = null;
let currentMissingSkills = [];
let currentTargetRole = 'Target Position';

function setupSkillRoadmap() {
    const openRoadmapAction = (e) => {
        if (e && e.preventDefault) e.preventDefault();
        if (window.openSkillRoadmapModal) {
            window.openSkillRoadmapModal({
                missingSkills: currentMissingSkills,
                roadmapData: currentSkillRoadmap,
                targetRole: currentTargetRole
            });
        }
    };

    // 0. Persistent top banner buttons
    const topActionRoadmapBtn = document.getElementById('top-open-roadmap-btn');
    if (topActionRoadmapBtn) {
        topActionRoadmapBtn.addEventListener('click', openRoadmapAction);
    }

    const topActionRvBtn = document.getElementById('top-open-resume-viewer-btn');
    if (topActionRvBtn) {
        topActionRvBtn.addEventListener('click', (e) => {
            e.preventDefault();
            if (window.openResumeHighlightModal) {
                window.openResumeHighlightModal({
                    inlineData: window.currentUserResumeHighlightData || null
                });
            }
        });
    }

    const placeholderRvBtn = document.getElementById('placeholder-open-resume-btn');
    if (placeholderRvBtn) {
        placeholderRvBtn.addEventListener('click', (e) => {
            e.preventDefault();
            if (window.openResumeHighlightModal) {
                window.openResumeHighlightModal({
                    inlineData: window.currentUserResumeHighlightData || null
                });
            }
        });
    }

    // 1. In-panel action bar roadmap button
    const topBtn = document.getElementById('cand-open-roadmap-btn');
    if (topBtn) {
        topBtn.addEventListener('click', openRoadmapAction);
    }

    // 2. Trigger button next to missing skills heading ("Use Roadmap")
    const triggerBtn = document.getElementById('btn-trigger-skill-roadmap');
    if (triggerBtn) {
        triggerBtn.addEventListener('click', openRoadmapAction);
    }

    // 3. CTA callout button below missing skills ("Open Learning Roadmap and Resources")
    const ctaBtn = document.getElementById('btn-open-roadmap-cta');
    if (ctaBtn) {
        ctaBtn.addEventListener('click', openRoadmapAction);
    }

    // 4. "Add to Job Tracker" button inside modal
    const addToTrackerBtn = document.getElementById('btn-add-roadmap-to-tracker');
    if (addToTrackerBtn) {
        addToTrackerBtn.addEventListener('click', () => addRoadmapTasksToTracker());
    }

    // 5. Print Roadmap button
    const printBtn = document.getElementById('btn-print-roadmap');
    if (printBtn) {
        printBtn.addEventListener('click', () => {
            window.print();
        });
    }

    // 6. View Highlighted Resume button (initial wiring)
    const rvBtn = document.getElementById('cand-open-resume-viewer-btn');
    if (rvBtn) {
        rvBtn.addEventListener('click', (e) => {
            e.preventDefault();
            if (window.openResumeHighlightModal) {
                window.openResumeHighlightModal({
                    inlineData: window.currentUserResumeHighlightData || null
                });
            }
        });
    }
}

// Delegate roadmap tasks and copy to roadmap_viewer.js
window.toggleRoadmapTask = function(taskId, isChecked) {
    if (window.toggleRoadmapChecklistItem) {
        window.toggleRoadmapChecklistItem(taskId);
    }
};

window.copyResumeBullet = function(text) {
    if (!text) return;
    navigator.clipboard.writeText(text).then(() => {
        showTrackerToast('Resume bullet point copied to clipboard!', 'success');
    }).catch(() => {
        prompt('Copy this resume bullet:', text);
    });
};

async function addRoadmapTasksToTracker() {
    if (!currentSkillRoadmap) return;

    const email = getActiveCandidateEmail();
    const tasks = currentSkillRoadmap.actionable_checklist || [];
    if (tasks.length === 0) {
        showTrackerToast('No roadmap tasks found to transfer.', 'warning');
        return;
    }

    const firstTask = tasks[0];
    const role = currentSkillRoadmap.target_role || currentTargetRole || 'Target Role';

    try {
        const payload = {
            user_email: email,
            company_name: 'Skill-Gap Roadmap: ' + role,
            job_title: role,
            location: 'Self-Paced Study',
            status: 'applied',
            reminder_task: firstTask.task,
            reminder_date: new Date(Date.now() + 2 * 24 * 60 * 60 * 1000).toISOString(),
            notes: 'Personalized Learning Roadmap for ' + role + '.\nKey missing skills: ' + (currentMissingSkills || []).join(', ') + '.\nMilestone project: ' + (currentSkillRoadmap.all_skills?.[0]?.hands_on_project?.title || '')
        };

        const res = await authFetch(`${API_BASE}/applications`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (res.ok) {
            showTrackerToast('Roadmap milestone added to Job Tracker: "' + firstTask.task + '"', 'success');
            await fetchApplications();
            await fetchApplicationStats();
        } else {
            showTrackerToast('Failed to save roadmap milestone to job tracker.', 'danger');
        }
    } catch (err) {
        showTrackerToast('Error adding tasks to tracker: ' + err.message, 'danger');
    }
}

window.addRoadmapTasksToTracker = addRoadmapTasksToTracker;

// =========================================================================
// Candidate Personal Job Application Tracker (Priority 1) Controller
// =========================================================================

let currentFilterStage = 'all';
let currentSearchTerm = '';
let currentTimelineAppId = null;
let cachedApplications = [];

function getActiveCandidateEmail() {
    try {
        if (typeof getAuthUser === 'function') {
            const authUser = getAuthUser();
            if (authUser && authUser.email) return authUser.email.trim().toLowerCase();
        }
        const authRaw = localStorage.getItem('ats_auth_user');
        if (authRaw) {
            const user = JSON.parse(authRaw);
            if (user && user.email) return user.email.trim().toLowerCase();
        }
        const userJson = localStorage.getItem('currentUser');
        if (userJson) {
            const user = JSON.parse(userJson);
            if (user && user.email) return user.email.trim().toLowerCase();
        }
    } catch (_) {}
    return 'candidate@ats.ai';
}

function initApplicationTracker() {
    setupTrackerEventListeners();
    fetchApplications();
    fetchApplicationStats();
}

function setupTrackerEventListeners() {
    // Stage Filter Buttons
    document.querySelectorAll('.stage-filter-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.stage-filter-btn').forEach(b => {
                b.classList.remove('active', 'btn-primary');
                b.classList.add('btn-outline-secondary');
            });
            btn.classList.add('active', 'btn-primary');
            btn.classList.remove('btn-outline-secondary');

            currentFilterStage = btn.getAttribute('data-stage') || 'all';
            
            // Sync with stats cards active state
            document.querySelectorAll('.tracker-stat-card').forEach(c => {
                c.classList.toggle('active-stat', c.getAttribute('data-stage') === currentFilterStage);
            });

            fetchApplications(currentFilterStage, currentSearchTerm);
        });
    });

    // Stat Cards Click to Filter
    document.querySelectorAll('.tracker-stat-card').forEach(card => {
        card.addEventListener('click', () => {
            const stage = card.getAttribute('data-stage') || 'all';
            const matchingPill = document.querySelector(`.stage-filter-btn[data-stage="${stage}"]`);
            if (matchingPill) matchingPill.click();
        });
    });

    // Search Input with Debounce
    const searchInput = document.getElementById('tracker-search-input');
    if (searchInput) {
        let debounceTimer;
        searchInput.addEventListener('input', (e) => {
            clearTimeout(debounceTimer);
            debounceTimer = setTimeout(() => {
                currentSearchTerm = e.target.value.trim();
                fetchApplications(currentFilterStage, currentSearchTerm);
            }, 250);
        });
    }

    // New Application Buttons
    const openAddBtn = document.getElementById('btn-open-add-app-modal');
    if (openAddBtn) {
        openAddBtn.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); openApplicationModal(); });
    }
    const trackerAddBtn = document.getElementById('btn-tracker-add-app');
    if (trackerAddBtn) {
        trackerAddBtn.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); openApplicationModal(); });
    }
    const emptyAddBtn = document.getElementById('btn-empty-add');
    if (emptyAddBtn) {
        emptyAddBtn.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); openApplicationModal(); });
    }

    // Interview Prep Button
    const prepNotesBtn = document.getElementById('btn-interview-prep');
    if (prepNotesBtn) {
        prepNotesBtn.addEventListener('click', () => openPrepModal());
    }

    // Save Application Form Submit
    const appForm = document.getElementById('application-form');
    if (appForm) {
        appForm.addEventListener('submit', (e) => saveApplication(e));
    }

    // Inline Stage Transition Form in Timeline Modal
    const transitionForm = document.getElementById('inline-stage-transition-form');
    if (transitionForm) {
        transitionForm.addEventListener('submit', (e) => handleInlineStageTransition(e));
    }

    // Popout Detail Modal Notes Listeners
    const toggleNotesBtn = document.getElementById('btn-toggle-edit-notes');
    if (toggleNotesBtn) {
        toggleNotesBtn.addEventListener('click', () => togglePopoutNotesEdit());
    }
    const cancelNotesBtn = document.getElementById('btn-cancel-edit-notes');
    if (cancelNotesBtn) {
        cancelNotesBtn.addEventListener('click', () => togglePopoutNotesEdit(false));
    }
    const saveNotesBtn = document.getElementById('btn-save-inline-notes');
    if (saveNotesBtn) {
        saveNotesBtn.addEventListener('click', () => saveInlineNotes());
    }
}

async function fetchApplications(stage = currentFilterStage, search = currentSearchTerm) {
    const container = document.getElementById('applications-container');
    const emptyState = document.getElementById('applications-empty-state');
    const email = getActiveCandidateEmail();

    if (!container) return;

    try {
        let url = `${API_BASE}/applications?user_email=${encodeURIComponent(email)}`;
        if (stage && stage !== 'all') {
            url += `&status=${encodeURIComponent(stage)}`;
        }
        if (search) {
            url += `&search=${encodeURIComponent(search)}`;
        }

        const res = await authFetch(url);
        if (res.ok) {
            const apps = await res.json();
            cachedApplications = apps;

            if (apps.length === 0) {
                container.innerHTML = '';
                if (emptyState) {
                    emptyState.classList.remove('d-none');
                    const emptyMsg = document.getElementById('empty-state-message');
                    const emptySeedBtn = document.getElementById('btn-empty-seed');
                    if (stage !== 'all' || search) {
                        if (emptyMsg) emptyMsg.innerText = `No job applications found in stage "${stage}"` + (search ? ` matching "${search}".` : '.');
                        if (emptySeedBtn) emptySeedBtn.classList.add('d-none');
                    } else {
                        if (emptyMsg) emptyMsg.innerText = 'You have not recorded any job applications yet or no results match your filter.';
                        if (emptySeedBtn) emptySeedBtn.classList.remove('d-none');
                    }
                }
            } else {
                if (emptyState) emptyState.classList.add('d-none');
                renderApplications(apps);
            }
        }
    } catch (err) {
        console.error('Error fetching applications:', err);
    }
}

async function fetchApplicationStats() {
    const email = getActiveCandidateEmail();
    try {
        const res = await authFetch(`${API_BASE}/applications/stats?user_email=${encodeURIComponent(email)}`);
        if (res.ok) {
            const stats = await res.json();
            renderStats(stats);
        }
    } catch (err) {
        console.error('Error fetching application stats:', err);
    }
}

function renderStats(stats) {
    const total = stats.total_applications || 0;
    const stages = stats.stage_counts || {};

    // Top KPI numbers
    const totalEl = document.getElementById('stat-total-apps');
    if (totalEl) totalEl.innerText = total;

    const appliedEl = document.getElementById('stat-applied-apps');
    if (appliedEl) appliedEl.innerText = stages.applied || 0;

    const assessEl = document.getElementById('stat-assessment-apps');
    if (assessEl) assessEl.innerText = stages.assessment || 0;

    const intEl = document.getElementById('stat-interview-apps');
    if (intEl) intEl.innerText = stages.interview || 0;

    const offerEl = document.getElementById('stat-offer-apps');
    if (offerEl) offerEl.innerText = stages.offer || 0;

    const rejEl = document.getElementById('stat-rejected-apps');
    if (rejEl) rejEl.innerText = stages.rejected || 0;

    // Header Tab badge
    const tabBadge = document.getElementById('tab-tracker-count-badge');
    if (tabBadge) tabBadge.innerText = total;

    // Filter pill count numbers
    const pillAll = document.getElementById('pill-count-all');
    if (pillAll) pillAll.innerText = total;

    const pillApp = document.getElementById('pill-count-applied');
    if (pillApp) pillApp.innerText = stages.applied || 0;

    const pillAss = document.getElementById('pill-count-assessment');
    if (pillAss) pillAss.innerText = stages.assessment || 0;

    const pillInt = document.getElementById('pill-count-interview');
    if (pillInt) pillInt.innerText = stages.interview || 0;

    const pillOff = document.getElementById('pill-count-offer');
    if (pillOff) pillOff.innerText = stages.offer || 0;

    const pillRej = document.getElementById('pill-count-rejected');
    if (pillRej) pillRej.innerText = stages.rejected || 0;

    // Upcoming Interview Alert Card
    const intCol = document.getElementById('interview-alert-col');
    if (stats.upcoming_interviews && stats.upcoming_interviews.length > 0) {
        if (intCol) intCol.classList.remove('d-none');
        const nextInt = stats.upcoming_interviews[0];

        const titleEl = document.getElementById('interview-alert-title');
        if (titleEl) titleEl.innerText = `${nextInt.company_name} - ${nextInt.job_title}`;

        const descEl = document.getElementById('interview-alert-desc');
        if (descEl) descEl.innerText = nextInt.interview_type || 'Interview Round Scheduled';

        const timeEl = document.getElementById('interview-alert-time');
        if (timeEl && nextInt.interview_date) {
            const dt = new Date(nextInt.interview_date);
            timeEl.innerHTML = `<i class="fa-solid fa-calendar-day me-1 text-warning"></i> ${dt.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })} at ${dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
        }

        const countdownBadge = document.getElementById('interview-countdown-badge');
        if (countdownBadge && nextInt.interview_date) {
            countdownBadge.innerText = getRelativeTime(nextInt.interview_date);
        }

        const prepBtn = document.getElementById('btn-interview-prep');
        if (prepBtn) {
            prepBtn.onclick = () => openPrepModal(nextInt);
        }
    } else {
        if (intCol) intCol.classList.add('d-none');
    }

    // Pending Reminders Alert Card
    const remCol = document.getElementById('reminder-alert-col');
    if (stats.pending_reminders && stats.pending_reminders.length > 0) {
        if (remCol) remCol.classList.remove('d-none');
        const nextRem = stats.pending_reminders[0];

        const remTitle = document.getElementById('reminder-alert-title');
        if (remTitle) remTitle.innerText = `${nextRem.company_name} - ${nextRem.job_title}`;

        const remDesc = document.getElementById('reminder-alert-desc');
        if (remDesc) remDesc.innerText = nextRem.reminder_task;

        const remDueText = document.getElementById('reminder-countdown-text');
        if (remDueText && nextRem.reminder_date) {
            remDueText.innerText = `Due ${getRelativeTime(nextRem.reminder_date)}`;
        }

        const doneBtn = document.getElementById('btn-toggle-reminder-done');
        if (doneBtn) {
            doneBtn.onclick = async () => {
                await toggleReminder(nextRem.id);
            };
        }
    } else {
        if (remCol) remCol.classList.add('d-none');
    }
}

function renderApplications(apps) {
    const container = document.getElementById('applications-container');
    if (!container) return;

    container.innerHTML = apps.map(app => {
        const stage = (app.status || 'applied').toLowerCase();
        const stageBadgeClass = `stage-badge-${stage}`;
        const stageIcon = getStageIcon(stage);
        const stageLabel = stage.charAt(0).toUpperCase() + stage.slice(1);
        const avatarLetter = (app.company_name || 'C').charAt(0).toUpperCase();

        const formattedDate = app.applied_date ? formatDate(app.applied_date) : 'Recently';
        const relativeDate = app.applied_date ? getRelativeTime(app.applied_date) : '';

        // Interview scheduled banner
        let interviewHtml = '';
        if (app.interview_date && stage !== 'rejected') {
            const intDt = new Date(app.interview_date);
            const intFormatted = `${intDt.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} at ${intDt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
            interviewHtml = `
                <div class="app-interview-strip d-flex align-items-center justify-content-between flex-wrap gap-2" onclick="event.stopPropagation();">
                    <span class="d-flex align-items-center gap-1 text-warning fw-semibold">
                        <i class="fa-solid fa-calendar-check"></i>
                        <span>${escapeHtml(app.interview_type || 'Interview')}: <strong>${intFormatted}</strong> (${getRelativeTime(app.interview_date)})</span>
                    </span>
                    <button class="btn btn-sm btn-link text-warning p-0 text-decoration-none fw-bold" onclick="event.stopPropagation(); openPrepModalFromCard(${app.id})" style="font-size: 0.78rem;">
                        Prep Notes <i class="fa-solid fa-chevron-right ms-1"></i>
                    </button>
                </div>
            `;
        }

        // Reminder Box
        let reminderHtml = '';
        if (app.reminder_task) {
            const isDone = app.reminder_completed === 1;
            const dueRelative = app.reminder_date ? getRelativeTime(app.reminder_date) : '';
            reminderHtml = `
                <div class="app-reminder-box mt-2 ${isDone ? 'completed' : ''}" id="reminder-box-${app.id}" onclick="event.stopPropagation();">
                    <div class="d-flex align-items-start gap-2">
                        <input class="form-check-input mt-1" type="checkbox" id="chk-rem-${app.id}" ${isDone ? 'checked' : ''} onchange="toggleReminder(${app.id})">
                        <div class="flex-grow-1 overflow-hidden">
                            <label class="form-check-label reminder-task-title fw-semibold d-block text-truncate" for="chk-rem-${app.id}">
                                ${escapeHtml(app.reminder_task)}
                            </label>
                            ${dueRelative ? `<small class="text-secondary" style="font-size: 0.72rem;"><i class="fa-solid fa-clock me-1"></i>Due ${dueRelative}</small>` : ''}
                        </div>
                    </div>
                </div>
            `;
        }

        // Personal notes snippet with inline edit trigger
        let notesHtml = '';
        if (app.notes && app.notes.trim()) {
            notesHtml = `
                <div class="app-notes-box" onclick="event.stopPropagation(); openApplicationDetailModal(${app.id})">
                    <div class="d-flex justify-content-between align-items-center mb-1">
                        <span class="small fw-semibold text-secondary"><i class="fa-solid fa-note-sticky me-1 text-primary-blue"></i> Personal Notes:</span>
                        <button class="btn btn-sm btn-link text-primary-blue p-0 text-decoration-none fw-semibold" onclick="event.stopPropagation(); openQuickNotesEditor(${app.id})" style="font-size: 0.72rem;">
                            <i class="fa-solid fa-pen me-1"></i>Edit
                        </button>
                    </div>
                    <div>${escapeHtml(app.notes)}</div>
                </div>
            `;
        } else {
            notesHtml = `
                <div class="mt-2" onclick="event.stopPropagation();">
                    <button class="btn btn-sm btn-outline-dashed-primary w-100 py-1" onclick="openQuickNotesEditor(${app.id})" style="font-size: 0.74rem;">
                        <i class="fa-solid fa-plus me-1"></i> Add Personal Notes
                    </button>
                </div>
            `;
        }

        return `
            <div class="col-md-6 col-lg-4">
                <div class="application-card" data-stage="${stage}" onclick="openApplicationDetailModal(${app.id})" role="button" title="Click to view full details for ${escapeHtml(app.company_name)}">
                    <div>
                        <!-- Header: Company & Stage -->
                        <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
                            <div class="d-flex align-items-center gap-2 overflow-hidden">
                                <div class="app-company-avatar">${avatarLetter}</div>
                                <div class="overflow-hidden">
                                    <h6 class="fw-bold mb-0 text-truncate" title="${escapeHtml(app.company_name)}">${escapeHtml(app.company_name)}</h6>
                                    <div class="small text-secondary text-truncate" title="${escapeHtml(app.job_title)}">${escapeHtml(app.job_title)}</div>
                                </div>
                            </div>
                            <div class="d-flex flex-column align-items-end gap-1 flex-shrink-0">
                                <span class="stage-badge ${stageBadgeClass}">
                                    ${stageIcon} ${stageLabel}
                                </span>
                                <span class="badge bg-primary bg-opacity-10 text-primary-blue py-0 px-2" style="font-size: 0.68rem;">
                                    <i class="fa-solid fa-arrow-up-right-from-square me-1"></i> Details
                                </span>
                            </div>
                        </div>

                        <!-- Meta: Location, Salary, Applied Date -->
                        <div class="d-flex align-items-center gap-2 flex-wrap text-secondary small mb-2" style="font-size: 0.78rem;">
                            <span><i class="fa-solid fa-location-dot me-1"></i>${escapeHtml(app.location || 'Remote')}</span>
                            ${app.salary ? `<span>&bull;</span> <span class="text-success fw-semibold"><i class="fa-solid fa-dollar-sign me-1"></i>${escapeHtml(app.salary)}</span>` : ''}
                            <span>&bull;</span>
                            <span title="${formattedDate}"><i class="fa-solid fa-paper-plane me-1"></i>Applied ${relativeDate || formattedDate}</span>
                        </div>

                        <!-- Interview Details (if scheduled) -->
                        ${interviewHtml}

                        <!-- Upcoming Task Reminder (if any) -->
                        ${reminderHtml}

                        <!-- Notes Snippet -->
                        ${notesHtml}
                    </div>

                    <!-- Bottom Controls: Stage Advance Dropdown & Actions -->
                    <div class="pt-3 mt-3 border-top d-flex justify-content-between align-items-center flex-wrap gap-2" onclick="event.stopPropagation();">
                        <!-- Quick Stage Selector Dropdown -->
                        <div class="dropdown">
                            <button class="btn btn-sm btn-outline-secondary rounded-pill dropdown-toggle py-1 px-2" type="button" data-bs-toggle="dropdown" aria-expanded="false" style="font-size: 0.75rem;">
                                Move Stage
                            </button>
                            <ul class="dropdown-menu shadow-sm">
                                <li><a class="dropdown-item small" href="javascript:void(0)" onclick="quickChangeStatus(${app.id}, 'applied')"><i class="fa-solid fa-paper-plane text-primary me-2"></i> Move to Applied</a></li>
                                <li><a class="dropdown-item small" href="javascript:void(0)" onclick="quickChangeStatus(${app.id}, 'assessment')"><i class="fa-solid fa-laptop-code text-info me-2"></i> Move to Assessment</a></li>
                                <li><a class="dropdown-item small" href="javascript:void(0)" onclick="quickChangeStatus(${app.id}, 'interview')"><i class="fa-solid fa-calendar-check text-warning me-2"></i> Move to Interview</a></li>
                                <li><a class="dropdown-item small" href="javascript:void(0)" onclick="quickChangeStatus(${app.id}, 'offer')"><i class="fa-solid fa-award text-success me-2"></i> Move to Offer</a></li>
                                <li><hr class="dropdown-divider"></li>
                                <li><a class="dropdown-item small text-danger" href="javascript:void(0)" onclick="quickChangeStatus(${app.id}, 'rejected')"><i class="fa-solid fa-ban me-2"></i> Mark Rejected</a></li>
                            </ul>
                        </div>

                        <!-- Action Buttons -->
                        <div class="d-flex align-items-center gap-1">
                            <button class="btn btn-sm btn-outline-info rounded-pill py-1 px-2" onclick="openTimelineModal(${app.id})" title="View Timeline of Status Changes" style="font-size: 0.75rem;">
                                <i class="fa-solid fa-timeline me-1"></i> Timeline
                            </button>
                            <button class="btn btn-sm btn-outline-secondary rounded-pill py-1 px-2" onclick="editApplication(${app.id})" title="Edit Application" style="font-size: 0.75rem;">
                                <i class="fa-solid fa-pen-to-square"></i>
                            </button>
                            <button class="btn btn-sm btn-outline-danger rounded-pill py-1 px-2" onclick="deleteApplication(${app.id})" title="Delete Application" style="font-size: 0.75rem;">
                                <i class="fa-solid fa-trash"></i>
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        `;
    }).join('');
}

function openApplicationModal(app = null) {
    const modalEl = document.getElementById('applicationModal');
    if (!modalEl) return;

    const modalTitle = document.getElementById('applicationModalLabel');
    const idInput = document.getElementById('app-id');
    const companyInput = document.getElementById('app-company-name');
    const jobTitleInput = document.getElementById('app-job-title');
    const locationInput = document.getElementById('app-location');
    const salaryInput = document.getElementById('app-salary');
    const statusSelect = document.getElementById('app-status');
    const appliedDateInput = document.getElementById('app-applied-date');
    const jobUrlInput = document.getElementById('app-job-url');
    const interviewDateInput = document.getElementById('app-interview-date');
    const interviewTypeInput = document.getElementById('app-interview-type');
    const reminderTaskInput = document.getElementById('app-reminder-task');
    const reminderDateInput = document.getElementById('app-reminder-date');
    const notesInput = document.getElementById('app-notes');
    const statusNoteContainer = document.getElementById('status-note-container');
    const statusNoteInput = document.getElementById('app-status-note');

    const isEditMode = app && !(app instanceof Event) && Boolean(app.id);
    const isPrefill = app && !(app instanceof Event) && !app.id && (app.company_name || app.job_title);

    if (isEditMode) {
        // Edit Mode
        if (modalTitle) modalTitle.innerText = `Edit Application: ${app.company_name}`;
        if (idInput) idInput.value = app.id;
        if (companyInput) companyInput.value = app.company_name || '';
        if (jobTitleInput) jobTitleInput.value = app.job_title || '';
        if (locationInput) locationInput.value = app.location || 'Remote';
        if (salaryInput) salaryInput.value = app.salary || '';
        if (statusSelect) statusSelect.value = app.status || 'applied';
        if (appliedDateInput) appliedDateInput.value = app.applied_date ? app.applied_date.substring(0, 10) : '';
        if (jobUrlInput) jobUrlInput.value = app.job_url || '';
        if (interviewDateInput) interviewDateInput.value = app.interview_date ? app.interview_date.substring(0, 16) : '';
        if (interviewTypeInput) interviewTypeInput.value = app.interview_type || '';
        if (reminderTaskInput) reminderTaskInput.value = app.reminder_task || '';
        if (reminderDateInput) reminderDateInput.value = app.reminder_date ? app.reminder_date.substring(0, 16) : '';
        if (notesInput) notesInput.value = app.notes || '';
        if (statusNoteContainer) statusNoteContainer.classList.remove('d-none');
        if (statusNoteInput) statusNoteInput.value = '';
    } else if (isPrefill) {
        // Prefilled Add Mode (e.g. from job opening "Track" button)
        if (modalTitle) modalTitle.innerText = 'Add Job Application';
        if (idInput) idInput.value = '';
        if (companyInput) companyInput.value = app.company_name || '';
        if (jobTitleInput) jobTitleInput.value = app.job_title || '';
        if (locationInput) locationInput.value = app.location || 'Remote';
        if (salaryInput) salaryInput.value = app.salary || '';
        if (statusSelect) statusSelect.value = app.status || 'applied';
        if (appliedDateInput) appliedDateInput.value = app.applied_date ? app.applied_date.substring(0, 10) : new Date().toISOString().substring(0, 10);
        if (jobUrlInput) jobUrlInput.value = app.job_url || '';
        if (interviewDateInput) interviewDateInput.value = '';
        if (interviewTypeInput) interviewTypeInput.value = '';
        if (reminderTaskInput) reminderTaskInput.value = '';
        if (reminderDateInput) reminderDateInput.value = '';
        if (notesInput) notesInput.value = app.notes || '';
        if (statusNoteContainer) statusNoteContainer.classList.add('d-none');
        if (statusNoteInput) statusNoteInput.value = '';
    } else {
        // Clean Add Mode
        if (modalTitle) modalTitle.innerText = 'Add Job Application';
        if (idInput) idInput.value = '';
        if (companyInput) companyInput.value = '';
        if (jobTitleInput) jobTitleInput.value = '';
        if (locationInput) locationInput.value = 'Remote';
        if (salaryInput) salaryInput.value = '';
        if (statusSelect) statusSelect.value = 'applied';
        if (appliedDateInput) appliedDateInput.value = new Date().toISOString().substring(0, 10);
        if (jobUrlInput) jobUrlInput.value = '';
        if (interviewDateInput) interviewDateInput.value = '';
        if (interviewTypeInput) interviewTypeInput.value = '';
        if (reminderTaskInput) reminderTaskInput.value = '';
        if (reminderDateInput) reminderDateInput.value = '';
        if (notesInput) notesInput.value = '';
        if (statusNoteContainer) statusNoteContainer.classList.add('d-none');
        if (statusNoteInput) statusNoteInput.value = '';
    }

    const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
    modal.show();

    setTimeout(() => {
        if (!companyInput.value) {
            companyInput.focus();
        } else if (!jobTitleInput.value) {
            jobTitleInput.focus();
        } else {
            locationInput.focus();
        }
    }, 200);
}

window.openApplicationModal = openApplicationModal;

function editApplication(appId) {
    const app = cachedApplications.find(a => a.id === appId);
    if (app) {
        openApplicationModal(app);
    } else {
        authFetch(`${API_BASE}/applications/${appId}`)
            .then(res => res.json())
            .then(data => openApplicationModal(data))
            .catch(err => showTrackerToast('Failed to fetch application: ' + err.message, 'danger'));
    }
}

async function saveApplication(e) {
    e.preventDefault();
    const id = document.getElementById('app-id').value;
    const saveBtn = document.getElementById('btn-save-application');

    const company_name = document.getElementById('app-company-name').value.trim();
    const job_title = document.getElementById('app-job-title').value.trim();
    const location = document.getElementById('app-location').value.trim();
    const salary = document.getElementById('app-salary').value.trim();
    const status = document.getElementById('app-status').value;
    const applied_date = document.getElementById('app-applied-date').value || null;
    const job_url = document.getElementById('app-job-url').value.trim() || null;
    const interview_date = document.getElementById('app-interview-date').value || null;
    const interview_type = document.getElementById('app-interview-type').value.trim() || null;
    const reminder_task = document.getElementById('app-reminder-task').value.trim() || null;
    const reminder_date = document.getElementById('app-reminder-date').value || null;
    const notes = document.getElementById('app-notes').value.trim() || null;
    const status_note = document.getElementById('app-status-note')?.value.trim() || null;

    if (!company_name || !job_title) {
        showTrackerToast('Please specify both company name and job title.', 'warning');
        return;
    }

    const payload = {
        company_name,
        job_title,
        location: location || 'Remote',
        salary,
        status: status || 'applied',
        applied_date: applied_date ? `${applied_date}T00:00:00` : null,
        job_url,
        interview_date: interview_date ? (interview_date.length === 16 ? `${interview_date}:00` : interview_date) : null,
        interview_type,
        reminder_task,
        reminder_date: reminder_date ? (reminder_date.length === 16 ? `${reminder_date}:00` : reminder_date) : null,
        notes
    };

    if (id) {
        payload.status_note = status_note;
    } else {
        payload.user_email = getActiveCandidateEmail();
    }

    if (saveBtn) {
        saveBtn.disabled = true;
        saveBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-1"></i> Saving...';
    }

    try {
        const method = id ? 'PUT' : 'POST';
        const url = id ? `${API_BASE}/applications/${id}` : `${API_BASE}/applications`;

        const res = await authFetch(url, {
            method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (res.ok) {
            const modalEl = document.getElementById('applicationModal');
            if (modalEl) {
                const modal = bootstrap.Modal.getInstance(modalEl);
                if (modal) modal.hide();
            }
            // Reset form
            const appForm = document.getElementById('application-form');
            if (appForm) appForm.reset();

            // Switch to Tracker tab if candidate was on screening tab
            const trackerTabBtn = document.getElementById('tab-tracker-btn');
            if (trackerTabBtn) {
                bootstrap.Tab.getOrCreateInstance(trackerTabBtn).show();
                window.location.hash = '#tracker';
            }

            await fetchApplications();
            await fetchApplicationStats();
            showTrackerToast(`Application for "${company_name}" saved successfully!`, 'success');
        } else {
            const err = await res.json();
            showTrackerToast('Failed to save application: ' + (err.detail || JSON.stringify(err)), 'danger');
        }
    } catch (err) {
        showTrackerToast('Save error: ' + err.message, 'danger');
    } finally {
        if (saveBtn) {
            saveBtn.disabled = false;
            saveBtn.innerHTML = '<i class="fa-solid fa-save me-1"></i> Save Application';
        }
    }
}

function showTrackerToast(message, type = 'info') {
    let toastContainer = document.getElementById('tracker-toast-container');
    if (!toastContainer) {
        toastContainer = document.createElement('div');
        toastContainer.id = 'tracker-toast-container';
        toastContainer.style.cssText = 'position: fixed; top: 80px; right: 24px; z-index: 1080; min-width: 320px;';
        document.body.appendChild(toastContainer);
    }
    const toast = document.createElement('div');
    toast.className = `alert alert-${type} shadow-lg py-2 px-3 mb-2 rounded-3 d-flex align-items-center justify-content-between fade show`;
    toast.innerHTML = `
        <div class="d-flex align-items-center gap-2">
            <i class="fa-solid ${type === 'success' ? 'fa-circle-check text-success' : type === 'danger' ? 'fa-triangle-exclamation text-danger' : 'fa-info-circle'}"></i>
            <span class="small fw-semibold">${escapeHtml(message)}</span>
        </div>
        <button type="button" class="btn-close ms-2" style="font-size: 0.7rem;" aria-label="Close"></button>
    `;
    toast.querySelector('.btn-close').onclick = () => toast.remove();
    toastContainer.appendChild(toast);
    setTimeout(() => {
        toast.classList.remove('show');
        setTimeout(() => toast.remove(), 400);
    }, 4500);
}
window.showTrackerToast = showTrackerToast;

// =========================================================================
// Application Detail Pop-Out Modal Controller (e.g. Datadog, Stripe)
// =========================================================================

let currentDetailAppId = null;

async function openApplicationDetailModal(appId) {
    currentDetailAppId = appId;
    let app = cachedApplications.find(a => a.id === appId);
    if (!app) {
        try {
            const res = await authFetch(`${API_BASE}/applications/${appId}`);
            if (res.ok) {
                app = await res.json();
            }
        } catch (_) {}
    }
    if (!app) {
        alert('Application not found.');
        return;
    }

    const modalEl = document.getElementById('applicationDetailModal');
    if (!modalEl) return;

    // Avatar & Titles
    const avatarEl = document.getElementById('popout-avatar');
    if (avatarEl) avatarEl.innerText = (app.company_name || 'C').charAt(0).toUpperCase();

    const compEl = document.getElementById('popout-company-name');
    if (compEl) compEl.innerText = app.company_name || 'Company';

    const stage = (app.status || 'applied').toLowerCase();
    const stageBadge = document.getElementById('popout-stage-badge');
    if (stageBadge) {
        stageBadge.className = `stage-badge stage-badge-${stage}`;
        stageBadge.innerHTML = `${getStageIcon(stage)} ${stage.toUpperCase()}`;
    }

    const jobTitleEl = document.getElementById('popout-job-title');
    if (jobTitleEl) jobTitleEl.innerText = app.job_title || 'Role';

    const locEl = document.getElementById('popout-location');
    if (locEl) locEl.innerHTML = `<i class="fa-solid fa-location-dot me-1"></i>${escapeHtml(app.location || 'Remote')}`;

    const salEl = document.getElementById('popout-salary');
    const salSep = document.getElementById('popout-salary-separator');
    if (app.salary) {
        if (salEl) {
            salEl.classList.remove('d-none');
            salEl.innerHTML = `<i class="fa-solid fa-dollar-sign me-1"></i>${escapeHtml(app.salary)}`;
        }
        if (salSep) salSep.classList.remove('d-none');
    } else {
        if (salEl) salEl.classList.add('d-none');
        if (salSep) salSep.classList.add('d-none');
    }

    // Pipeline steps
    const steps = ['applied', 'assessment', 'interview', 'offer'];
    const stepIdx = steps.indexOf(stage);
    const progressFill = document.getElementById('popout-progress-fill');

    steps.forEach((st, idx) => {
        const stepEl = document.getElementById(`step-${st}`);
        if (!stepEl) return;
        stepEl.classList.remove('active', 'completed');
        if (stage === 'rejected') {
            // Rejected
        } else if (idx < stepIdx) {
            stepEl.classList.add('completed');
        } else if (idx === stepIdx) {
            stepEl.classList.add('active');
        }
    });

    if (progressFill) {
        if (stage === 'rejected') {
            progressFill.style.width = '100%';
            progressFill.style.background = '#ef4444';
        } else {
            const percentages = [15, 45, 75, 100];
            const p = stepIdx >= 0 ? percentages[stepIdx] : 15;
            progressFill.style.width = `${p}%`;
            progressFill.style.background = 'linear-gradient(90deg, #2563eb, #10b981)';
        }
    }

    // Dates
    const appliedDateEl = document.getElementById('popout-applied-date');
    if (appliedDateEl) {
        appliedDateEl.innerText = app.applied_date ? formatDate(app.applied_date) : 'Recently recorded';
    }
    const appliedRelEl = document.getElementById('popout-applied-relative');
    if (appliedRelEl) {
        appliedRelEl.innerText = app.applied_date ? getRelativeTime(app.applied_date) : '';
    }

    // Job URL
    const urlContainer = document.getElementById('popout-url-container');
    const noUrlEl = document.getElementById('popout-no-url');
    const jobUrlA = document.getElementById('popout-job-url');
    if (app.job_url) {
        if (urlContainer) urlContainer.classList.remove('d-none');
        if (noUrlEl) noUrlEl.classList.add('d-none');
        if (jobUrlA) {
            jobUrlA.href = app.job_url;
            jobUrlA.innerText = app.job_url;
        }
    } else {
        if (urlContainer) urlContainer.classList.add('d-none');
        if (noUrlEl) noUrlEl.classList.remove('d-none');
    }

    // Interview Strip
    const intSection = document.getElementById('popout-interview-section');
    if (app.interview_date && stage !== 'rejected') {
        if (intSection) intSection.classList.remove('d-none');
        const intDt = new Date(app.interview_date);
        const intFormatted = `${intDt.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })} at ${intDt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
        const relEl = document.getElementById('popout-interview-relative');
        if (relEl) relEl.innerText = getRelativeTime(app.interview_date);

        const roundEl = document.getElementById('popout-interview-round');
        if (roundEl) roundEl.innerText = app.interview_type || 'Interview Scheduled';

        const dtEl = document.getElementById('popout-interview-datetime');
        if (dtEl) dtEl.innerText = `Scheduled: ${intFormatted}`;
    } else {
        if (intSection) intSection.classList.add('d-none');
    }

    // Reminder
    const remSection = document.getElementById('popout-reminder-section');
    if (app.reminder_task) {
        if (remSection) remSection.classList.remove('d-none');
        const remTask = document.getElementById('popout-reminder-task');
        if (remTask) remTask.innerText = app.reminder_task;

        const remDue = document.getElementById('popout-reminder-due');
        if (remDue && app.reminder_date) {
            remDue.innerText = `Due ${getRelativeTime(app.reminder_date)}`;
        }

        const chk = document.getElementById('popout-reminder-checkbox');
        if (chk) {
            chk.checked = app.reminder_completed === 1;
            chk.onchange = async () => {
                await toggleReminder(app.id);
                openApplicationDetailModal(app.id);
            };
        }
    } else {
        if (remSection) remSection.classList.add('d-none');
    }

    // Personal Notes
    renderPopoutNotes(app.notes);

    // Timeline list
    const timelineList = document.getElementById('popout-timeline-list');
    const historyCount = document.getElementById('popout-history-count');
    const history = app.status_history || [];
    if (historyCount) historyCount.innerText = `${history.length} event${history.length === 1 ? '' : 's'}`;

    if (timelineList) {
        if (history.length === 0) {
            timelineList.innerHTML = '<div class="text-secondary small py-2">No status changes recorded yet.</div>';
        } else {
            timelineList.innerHTML = history.map(item => {
                const st = (item.status || 'applied').toLowerCase();
                const icon = getStageIcon(st);
                return `
                    <div class="timeline-item stage-${st}">
                        <div class="timeline-badge">${icon}</div>
                        <div class="timeline-panel">
                            <div class="d-flex justify-content-between align-items-center mb-1">
                                <span class="badge stage-badge-${st} fw-bold">${st.toUpperCase()}</span>
                                <small class="text-secondary fw-semibold"><i class="fa-regular fa-clock me-1"></i>${item.timestamp || 'Recorded'}</small>
                            </div>
                            <div class="text-dark small">${escapeHtml(item.note || 'Status updated')}</div>
                        </div>
                    </div>
                `;
            }).join('');
        }
    }

    // Stage dropdown bindings in modal footer
    ['applied', 'assessment', 'interview', 'offer', 'rejected'].forEach(st => {
        const link = document.getElementById(`popout-stage-to-${st}`);
        if (link) {
            link.onclick = async () => {
                await quickChangeStatus(app.id, st);
                await openApplicationDetailModal(app.id);
            };
        }
    });

    // Delete Button
    const delBtn = document.getElementById('popout-btn-delete');
    if (delBtn) {
        delBtn.onclick = async () => {
            const modal = bootstrap.Modal.getInstance(modalEl);
            if (modal) modal.hide();
            await deleteApplication(app.id, app.company_name);
        };
    }

    // Edit full button
    const editBtn = document.getElementById('popout-btn-edit-full');
    if (editBtn) {
        editBtn.onclick = () => {
            const modal = bootstrap.Modal.getInstance(modalEl);
            if (modal) modal.hide();
            openApplicationModal(app);
        };
    }

    const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
    modal.show();
}

function renderPopoutNotes(notes) {
    const viewMode = document.getElementById('popout-notes-view-mode');
    const editMode = document.getElementById('popout-notes-edit-mode');
    const displayEl = document.getElementById('popout-notes-display');
    const textareaEl = document.getElementById('popout-notes-textarea');
    const toggleBtn = document.getElementById('btn-toggle-edit-notes');

    if (viewMode) viewMode.classList.remove('d-none');
    if (editMode) editMode.classList.add('d-none');
    if (toggleBtn) {
        toggleBtn.innerHTML = '<i class="fa-solid fa-pen-to-square me-1"></i> Edit Notes';
    }

    if (textareaEl) textareaEl.value = notes || '';

    if (displayEl) {
        if (notes && notes.trim()) {
            displayEl.innerText = notes.trim();
            displayEl.classList.remove('text-secondary', 'fst-italic');
        } else {
            displayEl.innerText = 'No personal notes recorded yet. Click "Edit Notes" to jot down interview prep, contacts, questions...';
            displayEl.classList.add('text-secondary', 'fst-italic');
        }
    }
}

function togglePopoutNotesEdit(forceEdit = null) {
    const viewMode = document.getElementById('popout-notes-view-mode');
    const editMode = document.getElementById('popout-notes-edit-mode');
    const toggleBtn = document.getElementById('btn-toggle-edit-notes');
    const textareaEl = document.getElementById('popout-notes-textarea');

    const shouldEdit = forceEdit !== null ? forceEdit : (editMode && editMode.classList.contains('d-none'));

    if (shouldEdit) {
        if (viewMode) viewMode.classList.add('d-none');
        if (editMode) editMode.classList.remove('d-none');
        if (toggleBtn) toggleBtn.innerHTML = '<i class="fa-solid fa-eye me-1"></i> View Notes';
        if (textareaEl) textareaEl.focus();
    } else {
        if (viewMode) viewMode.classList.remove('d-none');
        if (editMode) editMode.classList.add('d-none');
        if (toggleBtn) toggleBtn.innerHTML = '<i class="fa-solid fa-pen-to-square me-1"></i> Edit Notes';
    }
}

async function saveInlineNotes() {
    if (!currentDetailAppId) return;
    const textareaEl = document.getElementById('popout-notes-textarea');
    const saveBtn = document.getElementById('btn-save-inline-notes');
    const newNotes = textareaEl ? textareaEl.value.trim() : '';

    if (saveBtn) {
        saveBtn.disabled = true;
        saveBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin me-1"></i> Saving...';
    }

    try {
        const res = await authFetch(`${API_BASE}/applications/${currentDetailAppId}/notes`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ notes: newNotes })
        });

        if (res.ok) {
            const updatedApp = await res.json();
            // Update in cached list
            const idx = cachedApplications.findIndex(a => a.id === currentDetailAppId);
            if (idx >= 0) {
                cachedApplications[idx].notes = newNotes;
            }
            // Update modal view
            renderPopoutNotes(newNotes);
            togglePopoutNotesEdit(false);
            // Re-render applications cards on page
            renderApplications(cachedApplications);
            alert('Personal notes updated successfully!');
        } else {
            alert('Failed to save notes.');
        }
    } catch (err) {
        alert('Error saving notes: ' + err.message);
    } finally {
        if (saveBtn) {
            saveBtn.disabled = false;
            saveBtn.innerHTML = '<i class="fa-solid fa-check me-1"></i> Save Notes';
        }
    }
}

function openQuickNotesEditor(appId) {
    openApplicationDetailModal(appId).then(() => {
        togglePopoutNotesEdit(true);
    });
}

async function quickChangeStatus(appId, newStatus, note = '') {
    try {
        const res = await authFetch(`${API_BASE}/applications/${appId}/status`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                status: newStatus,
                note: note || `Stage advanced to ${newStatus.toUpperCase()}`
            })
        });

        if (res.ok) {
            await fetchApplications();
            await fetchApplicationStats();
        } else {
            alert('Failed to update stage.');
        }
    } catch (err) {
        alert('Update error: ' + err.message);
    }
}

async function toggleReminder(appId) {
    try {
        const res = await authFetch(`${API_BASE}/applications/${appId}/toggle-reminder`, {
            method: 'PATCH'
        });
        if (res.ok) {
            await fetchApplications();
            await fetchApplicationStats();
        }
    } catch (err) {
        console.error('Error toggling reminder:', err);
    }
}

async function deleteApplication(appId, companyName = '') {
    const label = companyName || (cachedApplications.find(a => a.id === appId)?.company_name) || 'this application';
    if (!confirm(`Are you sure you want to remove your application to "${label}"? This action cannot be undone.`)) {
        return;
    }

    try {
        const res = await authFetch(`${API_BASE}/applications/${appId}`, { method: 'DELETE' });
        if (res.ok) {
            await fetchApplications();
            await fetchApplicationStats();
        } else {
            alert('Failed to delete application.');
        }
    } catch (err) {
        alert('Delete error: ' + err.message);
    }
}

async function openTimelineModal(appId) {
    currentTimelineAppId = appId;
    const modalEl = document.getElementById('applicationTimelineModal');
    if (!modalEl) return;

    try {
        const res = await authFetch(`${API_BASE}/applications/${appId}`);
        if (!res.ok) throw new Error('Application not found');
        const app = await res.json();

        document.getElementById('timeline-company-title').innerText = app.company_name;
        document.getElementById('timeline-job-title').innerText = `${app.job_title} • Applied: ${formatDate(app.applied_date || app.created_at)}`;
        
        const stageBadge = document.getElementById('timeline-current-stage-badge');
        if (stageBadge) {
            stageBadge.className = `stage-badge stage-badge-${(app.status || 'applied').toLowerCase()}`;
            stageBadge.innerHTML = `${getStageIcon(app.status)} ${(app.status || 'applied').toUpperCase()}`;
        }

        const eventsContainer = document.getElementById('timeline-events-list');
        const history = app.status_history || [];

        if (history.length === 0) {
            eventsContainer.innerHTML = '<div class="text-center text-secondary py-3">No status changes recorded yet.</div>';
        } else {
            eventsContainer.innerHTML = history.map(item => {
                const st = (item.status || 'applied').toLowerCase();
                const icon = getStageIcon(st);
                return `
                    <div class="timeline-item stage-${st}">
                        <div class="timeline-badge">${icon}</div>
                        <div class="timeline-panel">
                            <div class="d-flex justify-content-between align-items-center mb-1">
                                <span class="badge stage-badge-${st} fw-bold">${st.toUpperCase()}</span>
                                <small class="text-secondary fw-semibold"><i class="fa-regular fa-clock me-1"></i>${item.timestamp || 'Recorded'}</small>
                            </div>
                            <div class="text-dark small">${escapeHtml(item.note || 'Status updated')}</div>
                        </div>
                    </div>
                `;
            }).join('');
        }

        const nextStageSelect = document.getElementById('inline-next-stage');
        if (nextStageSelect) nextStageSelect.value = app.status || 'applied';

        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
        modal.show();
    } catch (err) {
        alert('Error loading timeline: ' + err.message);
    }
}

async function handleInlineStageTransition(e) {
    e.preventDefault();
    if (!currentTimelineAppId) return;

    const nextStage = document.getElementById('inline-next-stage').value;
    const note = document.getElementById('inline-stage-note').value.trim();

    await quickChangeStatus(currentTimelineAppId, nextStage, note);
    document.getElementById('inline-stage-note').value = '';
    await openTimelineModal(currentTimelineAppId);
}

function openPrepModal(nextInt = null) {
    const modalEl = document.getElementById('prepNotesModal');
    if (!modalEl) return;

    if (!nextInt || nextInt instanceof Event) {
        const appWithInt = cachedApplications.find(a => a.interview_date && a.status !== 'rejected');
        if (appWithInt) {
            nextInt = {
                company_name: appWithInt.company_name,
                job_title: appWithInt.job_title,
                interview_type: appWithInt.interview_type || 'Technical Round',
                interview_date: appWithInt.interview_date,
                notes: appWithInt.notes || 'Personal interview prep focus: review distributed systems tradeoffs, high-scale latency optimizations, and STAR behavioral answers.'
            };
        } else {
            nextInt = {
                company_name: 'Interview Preparation',
                job_title: 'General Technical Role',
                interview_type: 'No Upcoming Interviews Scheduled',
                interview_date: null,
                notes: 'No upcoming interviews are currently scheduled in your tracker.\n\nGeneral Prep Checklist:\n1. Review core data structures, algorithms, and system design fundamentals.\n2. Prepare STAR-format behavioral stories highlighting measurable impact.\n3. Add an interview date to any tracked application to see targeted prep notes here.'
            };
        }
    }

    const compEl = document.getElementById('prep-modal-company');
    if (compEl) compEl.innerText = `${nextInt.company_name || 'Interview Prep'} - ${nextInt.job_title || 'Software Engineer'}`;

    const roleEl = document.getElementById('prep-modal-role');
    if (roleEl) roleEl.innerText = nextInt.interview_type || 'Technical Round';

    const dateEl = document.getElementById('prep-modal-date');
    if (dateEl) {
        if (nextInt.interview_date) {
            const dt = new Date(nextInt.interview_date);
            dateEl.innerText = `${dt.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })} at ${dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
        } else {
            dateEl.innerText = 'Scheduled Round';
        }
    }

    const typeEl = document.getElementById('prep-modal-type');
    if (typeEl) typeEl.innerText = nextInt.interview_type || 'Virtual Screen';

    const notesContent = document.getElementById('prep-modal-notes-content');
    if (notesContent) {
        notesContent.innerText = nextInt.notes || 'No specific notes recorded. Review system design, core algorithms, and STAR behavioral answers.';
    }

    const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
    modal.show();
}

async function openPrepModalFromCard(appId) {
    let app = cachedApplications.find(a => a.id === appId);
    if (!app) {
        try {
            const res = await authFetch(`${API_BASE}/applications/${appId}`);
            if (res.ok) app = await res.json();
        } catch (_) {}
    }
    if (app) {
        openPrepModal({
            company_name: app.company_name,
            job_title: app.job_title,
            interview_date: app.interview_date,
            interview_type: app.interview_type,
            notes: app.notes
        });
    } else {
        openPrepModal();
    }
}

window.openPrepModal = openPrepModal;
window.openPrepModalFromCard = openPrepModalFromCard;
window.fetchApplications = fetchApplications;
window.fetchApplicationStats = fetchApplicationStats;
window.loadApplicationsList = () => Promise.all([fetchApplications(), fetchApplicationStats()]);

function setupGlobalDirectActionTriggers() {
    document.addEventListener('click', (e) => {
        // 1. Skill-Gap Roadmap triggers
        const roadmapBtn = e.target.closest('#top-open-roadmap-btn, #cand-open-roadmap-btn, #placeholder-trigger-roadmap-btn, #placeholder-open-roadmap-btn, #btn-trigger-skill-roadmap, #btn-open-roadmap-cta, .open-skill-roadmap-trigger');
        if (roadmapBtn) {
            e.preventDefault();
            e.stopPropagation();
            if (window.openSkillRoadmapModal) window.openSkillRoadmapModal();
            return;
        }

        // 2. View Highlighted Resume triggers
        const resumeBtn = e.target.closest('#top-open-resume-viewer-btn, #placeholder-open-resume-btn, #cand-open-resume-viewer-btn, .open-resume-highlight-trigger');
        if (resumeBtn) {
            e.preventDefault();
            e.stopPropagation();
            if (window.openResumeHighlightModal) window.openResumeHighlightModal();
            return;
        }

        // 3. Add Application triggers
        const addAppBtn = e.target.closest('#btn-open-add-app-modal, #btn-tracker-add-app, #btn-empty-add, .open-add-app-trigger');
        if (addAppBtn) {
            e.preventDefault();
            e.stopPropagation();
            if (window.openApplicationModal) window.openApplicationModal();
            return;
        }

        // 4. View Prep Notes triggers
        const prepBtn = e.target.closest('#btn-interview-prep, .open-prep-notes-trigger');
        if (prepBtn) {
            e.preventDefault();
            e.stopPropagation();
            if (window.openPrepModal) window.openPrepModal();
            return;
        }
    });
}

async function seedDemoScenario(showAlert = true) {
    const email = getActiveCandidateEmail();
    try {
        const res = await authFetch(`${API_BASE}/applications/seed-demo?user_email=${encodeURIComponent(email)}`, {
            method: 'POST'
        });
        if (res.status === 403) {
            if (showAlert) alert('Demo seeding is disabled in this environment.');
            return;
        }
        if (res.ok) {
            const data = await res.json();
            if (showAlert) {
                alert('Demo Scenario Loaded! You have 3 applications in progress (Stripe, Datadog, Shopify), 1 technical interview scheduled (Google), and 1 pending recruiter follow-up.');
            }
            await fetchApplications();
            await fetchApplicationStats();
        }
    } catch (err) {
        if (showAlert) alert('Seed error: ' + err.message);
    }
}

window.seedDemoScenario = seedDemoScenario;

// Helpers
function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}

function formatDate(dateStr) {
    if (!dateStr) return '';
    try {
        const d = new Date(dateStr);
        return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
    } catch (_) {
        return dateStr;
    }
}

function getRelativeTime(dateStr) {
    if (!dateStr) return '';
    try {
        const target = new Date(dateStr);
        const now = new Date();
        const diffMs = target - now;
        const diffDays = Math.round(diffMs / (1000 * 60 * 60 * 24));

        if (diffDays === 0) return 'Today';
        if (diffDays === 1) return 'Tomorrow';
        if (diffDays === -1) return 'Yesterday';
        if (diffDays > 1) return `in ${diffDays} days`;
        if (diffDays < -1) return `${Math.abs(diffDays)} days ago`;
        return '';
    } catch (_) {
        return '';
    }
}

function getStageIcon(stage) {
    switch ((stage || '').toLowerCase()) {
        case 'applied': return '<i class="fa-solid fa-paper-plane"></i>';
        case 'assessment': return '<i class="fa-solid fa-laptop-code"></i>';
        case 'interview': return '<i class="fa-solid fa-calendar-check"></i>';
        case 'offer': return '<i class="fa-solid fa-award"></i>';
        case 'rejected': return '<i class="fa-solid fa-ban"></i>';
        default: return '<i class="fa-solid fa-circle"></i>';
    }
}

