/**
 * In-App Resume Highlight Viewer Client Controller
 * Provides interactive inspection of candidate resumes with evidence-grounded
 * keyword matching, quantified metrics detection, academic credentials, and in-document search.
 */

let currentResumeData = null;
let searchMatches = [];
let currentSearchIndex = -1;
let currentFontSizeRem = 0.95;

document.addEventListener('DOMContentLoaded', () => {
    initResumeViewerListeners();
});

function initResumeViewerListeners() {
    // Auto-wire resume viewer trigger buttons across all pages
    const triggerIds = [
        'cand-open-resume-viewer-btn',
        'placeholder-open-resume-btn',
        'res-open-resume-viewer-btn',
        'rec-open-resume-viewer-btn',
        'top-open-resume-viewer-btn',
        'demo-open-resume-viewer-btn'
    ];
    triggerIds.forEach(id => {
        const b = document.getElementById(id);
        if (b) {
            b.addEventListener('click', (e) => {
                e.preventDefault();
                window.openResumeHighlightModal();
            });
        }
    });

    document.body.addEventListener('click', (e) => {
        const trigger = e.target.closest('.open-resume-highlight-trigger');
        if (trigger) {
            e.preventDefault();
            window.openResumeHighlightModal();
        }
    });

    // 1. Filter Toggles
    const filterButtons = document.querySelectorAll('.resume-filter-pill');
    filterButtons.forEach(btn => {
        btn.addEventListener('click', () => {
            const category = btn.getAttribute('data-filter');
            const sheet = document.getElementById('modal-resume-sheet');
            if (!sheet) return;

            btn.classList.toggle('active');
            const isActive = btn.classList.contains('active');

            if (category === 'matched') sheet.classList.toggle('hide-matched', !isActive);
            else if (category === 'metric') sheet.classList.toggle('hide-metric', !isActive);
            else if (category === 'edu') sheet.classList.toggle('hide-edu', !isActive);
            else if (category === 'other') sheet.classList.toggle('hide-other', !isActive);
        });
    });

    // 2. In-Document Search Input & Navigation
    const searchInput = document.getElementById('resume-viewer-search');
    if (searchInput) {
        searchInput.addEventListener('input', (e) => {
            executeResumeSearch(e.target.value.trim());
        });

        searchInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                navigateSearchMatch(e.shiftKey ? -1 : 1);
            }
        });
    }

    document.getElementById('search-prev-btn')?.addEventListener('click', () => navigateSearchMatch(-1));
    document.getElementById('search-next-btn')?.addEventListener('click', () => navigateSearchMatch(1));

    // 3. Reader vs Monospace ATS Parser Mode Toggle
    document.getElementById('view-mode-reader')?.addEventListener('click', () => {
        const sheet = document.getElementById('modal-resume-sheet');
        if (sheet) sheet.classList.remove('mode-mono');
        document.getElementById('view-mode-reader')?.classList.add('active');
        document.getElementById('view-mode-mono')?.classList.remove('active');
    });

    document.getElementById('view-mode-mono')?.addEventListener('click', () => {
        const sheet = document.getElementById('modal-resume-sheet');
        if (sheet) sheet.classList.add('mode-mono');
        document.getElementById('view-mode-mono')?.classList.add('active');
        document.getElementById('view-mode-reader')?.classList.remove('active');
    });

    // 4. Font Size Adjustments
    document.getElementById('btn-font-smaller')?.addEventListener('click', () => {
        if (currentFontSizeRem > 0.75) {
            currentFontSizeRem -= 0.05;
            applyFontSize();
        }
    });

    document.getElementById('btn-font-larger')?.addEventListener('click', () => {
        if (currentFontSizeRem < 1.35) {
            currentFontSizeRem += 0.05;
            applyFontSize();
        }
    });

    // 5. Copy Raw Text
    document.getElementById('btn-copy-resume-text')?.addEventListener('click', () => {
        if (!currentResumeData || !currentResumeData.raw_text) return;
        navigator.clipboard.writeText(currentResumeData.raw_text).then(() => {
            const btn = document.getElementById('btn-copy-resume-text');
            const orig = btn.innerHTML;
            btn.innerHTML = '<i class="fa-solid fa-check me-1 text-success"></i> Copied!';
            setTimeout(() => { btn.innerHTML = orig; }, 2500);
        });
    });

    // 6. Print / Export
    document.getElementById('btn-print-resume')?.addEventListener('click', () => {
        const sheet = document.getElementById('modal-resume-sheet');
        if (!sheet) return;
        const printWin = window.open('', '_blank', 'width=900,height=800');
        printWin.document.write(`
            <html>
                <head>
                    <title>${escapeHtml(currentResumeData?.candidate_name || 'Resume')} - ATS Highlighted Viewer</title>
                    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
                    <style>
                        body { font-family: -apple-system, sans-serif; padding: 40px; color: #1e293b; }
                        .resume-hl-matched { background: #dcfce7 !important; border-bottom: 2px solid #22c55e; font-weight: 600; padding: 1px 4px; }
                        .resume-hl-metric { background: #e0f2fe !important; border-bottom: 2px solid #0ea5e9; font-weight: 600; padding: 1px 4px; }
                        .resume-hl-edu { background: #f3e8ff !important; border-bottom: 2px solid #a855f7; font-weight: 600; padding: 1px 4px; }
                        .resume-section-heading { font-size: 14px; font-weight: bold; margin-top: 20px; border-bottom: 1px solid #cbd5e1; }
                        .resume-text-line { margin-bottom: 6px; }
                    </style>
                </head>
                <body>
                    <div style="border-bottom: 2px solid #2563eb; padding-bottom: 15px; margin-bottom: 25px;">
                        <h2>${escapeHtml(currentResumeData?.candidate_name || 'Candidate')}</h2>
                        <p class="text-muted mb-0">Role: ${escapeHtml(currentResumeData?.job_title || 'Position')} | Score: ${escapeHtml(currentResumeData?.overall_score ?? 0)}%</p>
                    </div>
                    ${sheet.innerHTML}
                </body>
            </html>
        `);
        printWin.document.close();
        printWin.focus();
        setTimeout(() => { printWin.print(); printWin.close(); }, 500);
    });
}

function applyFontSize() {
    const sheet = document.getElementById('modal-resume-sheet');
    if (sheet) sheet.style.fontSize = `${currentFontSizeRem}rem`;
}

/**
 * Public method to launch the Resume Highlight Modal
 */
window.openResumeHighlightModal = async function (options = {}) {
    const { evaluationId, resumeId, jobId, inlineData } = options || {};
    const modalEl = document.getElementById('resumeHighlightModal');
    if (!modalEl) {
        console.error("resumeHighlightModal not found in DOM");
        return;
    }

    const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
    modal.show();

    const loadingSpinner = document.getElementById('resume-modal-spinner');
    const mainContent = document.getElementById('resume-modal-body-content');
    if (loadingSpinner) loadingSpinner.classList.remove('d-none');
    if (mainContent) mainContent.classList.add('d-none');

    // Reset search
    searchMatches = [];
    currentSearchIndex = -1;
    const searchInput = document.getElementById('resume-viewer-search');
    if (searchInput) searchInput.value = '';
    const counter = document.getElementById('search-match-count');
    if (counter) counter.innerText = '';

    try {
        let data = null;
        if (inlineData) {
            data = inlineData;
        }

        // 1. Prioritize explicit evaluationId / resumeId from caller (prevents showing stale cached resume)
        if (!data && evaluationId) {
            try {
                const res = await authFetch(`/api/v1/screenings/${evaluationId}/resume-highlight`);
                if (res.ok) {
                    data = await res.json();
                    window.currentUserResumeHighlightData = data;
                }
            } catch (err) {
                console.warn("Screening highlight fetch failed:", err);
            }
        }

        if (!data && resumeId) {
            try {
                const url = jobId ? `/api/v1/resumes/${resumeId}/highlight?job_id=${jobId}` : `/api/v1/resumes/${resumeId}/highlight`;
                const res = await authFetch(url);
                if (res.ok) {
                    data = await res.json();
                    window.currentUserResumeHighlightData = data;
                }
            } catch (err) {
                console.warn("Resume highlight fetch failed:", err);
            }
        }

        // 2. Fall back to cached window state / localStorage only when no explicit ID was requested
        if (!data && window.currentUserResumeHighlightData) {
            data = window.currentUserResumeHighlightData;
        }

        if (!data) {
            try {
                const stored = localStorage.getItem('ats_user_resume_highlight');
                if (stored) {
                    const parsed = JSON.parse(stored);
                    if (parsed && (parsed.raw_text || parsed.highlighted_html)) {
                        data = parsed;
                    }
                }
            } catch (_) { }
        }

        // 3. Try evaluationId from sessionStorage
        const fallbackEvalId = (() => {
            try {
                const s = JSON.parse(sessionStorage.getItem('latest_eval') || '{}');
                return s.evaluation_id;
            } catch (_) { return null; }
        })();

        if (!data && fallbackEvalId) {
            try {
                const res = await authFetch(`/api/v1/screenings/${fallbackEvalId}/resume-highlight`);
                if (res.ok) {
                    data = await res.json();
                    window.currentUserResumeHighlightData = data;
                }
            } catch (err) {
                console.warn("Screening highlight fetch failed:", err);
            }
        }

        // 4. Check active textarea on candidate portal
        if (!data) {
            const pastedText = document.getElementById('cand-resume-text')?.value.trim();
            if (pastedText && pastedText.length > 20) {
                const lines = pastedText.split('\n').filter(l => l.trim().length > 0);
                const firstLine = lines.length > 0 ? lines[0].replace(/[^a-zA-Z\s]/g, '').trim() : 'Candidate';
                data = {
                    status: "success",
                    candidate_name: firstLine || "Your Resume",
                    job_title: "Diagnostic Screening",
                    overall_score: 80.0,
                    matched_skills: [],
                    missing_skills: [],
                    all_candidate_skills: [],
                    raw_text: pastedText,
                    highlighted_html: buildClientHighlights(pastedText, [], []),
                    counts: { matched: 0, missing: 0, metrics: 0, education: 0 }
                };
            }
        }

        // If no user resume is provided at all, show friendly empty state (NEVER show dummy Alex Vance)
        if (!data) {
            renderResumeEmptyState();
            if (loadingSpinner) loadingSpinner.classList.add('d-none');
            if (mainContent) mainContent.classList.remove('d-none');
            return;
        }

        if (data && !data.highlighted_html && data.raw_text) {
            data.highlighted_html = buildClientHighlights(data.raw_text, data.matched_skills || [], data.all_candidate_skills || []);
        }

        currentResumeData = data;
        renderResumeModal(data);

        if (loadingSpinner) loadingSpinner.classList.add('d-none');
        if (mainContent) mainContent.classList.remove('d-none');
    } catch (err) {
        console.error("Resume Highlight load error:", err);
        renderResumeEmptyState();
        if (loadingSpinner) loadingSpinner.classList.add('d-none');
        if (mainContent) mainContent.classList.remove('d-none');
    }
};

function renderResumeEmptyState() {
    document.getElementById('rv-candidate-name') && (document.getElementById('rv-candidate-name').innerText = 'No Resume Uploaded');
    document.getElementById('rv-job-title') && (document.getElementById('rv-job-title').innerText = 'Upload or paste your resume in Step 1');
    const scoreBadge = document.getElementById('rv-score-badge');
    if (scoreBadge) {
        scoreBadge.innerText = '-- Fit';
        scoreBadge.className = 'badge fs-6 px-3 py-2 bg-secondary';
    }
    document.getElementById('badge-matched-count') && (document.getElementById('badge-matched-count').innerText = '0');
    document.getElementById('badge-missing-count') && (document.getElementById('badge-missing-count').innerText = '0');
    document.getElementById('badge-metric-count') && (document.getElementById('badge-metric-count').innerText = '0');
    document.getElementById('badge-edu-count') && (document.getElementById('badge-edu-count').innerText = '0');

    const matchedContainer = document.getElementById('rv-sidebar-matched-skills');
    if (matchedContainer) matchedContainer.innerHTML = '<span class="text-muted small">No resume analyzed yet.</span>';
    const missingContainer = document.getElementById('rv-sidebar-missing-skills');
    if (missingContainer) missingContainer.innerHTML = '<span class="text-muted small">No gaps to display.</span>';
    const metricsContainer = document.getElementById('rv-sidebar-metrics-list');
    if (metricsContainer) metricsContainer.innerHTML = '<span class="text-muted small">No metrics extracted yet.</span>';

    const sheet = document.getElementById('modal-resume-sheet');
    if (sheet) {
        sheet.innerHTML = `
            <div class="glass-card p-5 text-center my-4">
                <div class="avatar-circle mx-auto mb-3 bg-primary bg-opacity-10 text-primary-blue" style="width: 64px; height: 64px; font-size: 1.5rem;">
                    <i class="fa-solid fa-file-arrow-up"></i>
                </div>
                <h5 class="fw-bold text-dark">No Resume Uploaded Yet</h5>
                <p class="text-secondary small mb-4">Please upload your resume file (PDF, DOCX) or paste your resume text in Step 1 to inspect genuine highlighted matches, scale metrics, and keyword evidence.</p>
                <button type="button" class="btn btn-sm btn-primary-gradient rounded-pill px-4" data-bs-dismiss="modal" onclick="document.getElementById('cand-resume-file')?.click() || document.getElementById('cand-resume-text')?.focus()">
                    <i class="fa-solid fa-upload me-1"></i> Upload Resume Now
                </button>
            </div>
        `;
    }
}

function renderResumeModal(data) {
    // 1. Header info
    document.getElementById('rv-candidate-name') && (document.getElementById('rv-candidate-name').innerText = data.candidate_name || 'Candidate Resume');
    document.getElementById('rv-job-title') && (document.getElementById('rv-job-title').innerText = data.job_title || 'Position');

    const scoreVal = data.overall_score || 0;
    const scoreBadge = document.getElementById('rv-score-badge');
    if (scoreBadge) {
        scoreBadge.innerText = `${scoreVal}% Fit`;
        scoreBadge.className = `badge fs-6 px-3 py-2 ${scoreVal >= 75 ? 'bg-success' : scoreVal >= 55 ? 'bg-primary' : 'bg-warning text-dark'}`;
    }

    // 2. Toolbar count badges
    const counts = data.counts || {};
    document.getElementById('badge-matched-count') && (document.getElementById('badge-matched-count').innerText = counts.matched || 0);
    document.getElementById('badge-missing-count') && (document.getElementById('badge-missing-count').innerText = counts.missing || 0);
    document.getElementById('badge-metric-count') && (document.getElementById('badge-metric-count').innerText = counts.metrics || 0);
    document.getElementById('badge-edu-count') && (document.getElementById('badge-edu-count').innerText = counts.education || 0);

    // 3. Sidebar: Matched Skills Chips
    const matchedContainer = document.getElementById('rv-sidebar-matched-skills');
    if (matchedContainer) {
        const matched = data.matched_skills || [];
        if (matched.length === 0) {
            matchedContainer.innerHTML = '<span class="text-muted small">No direct required skill matches detected.</span>';
        } else {
            matchedContainer.innerHTML = matched.map(s => `
                <button type="button" class="interactive-chip chip-matched skill-jump-chip" data-skill="${escapeAttr(s.toLowerCase())}" title="Click to find in resume">
                    <i class="fa-solid fa-check"></i> ${escapeHtml(s)}
                </button>
            `).join('');

            matchedContainer.querySelectorAll('.skill-jump-chip').forEach(chip => {
                chip.addEventListener('click', () => {
                    const skill = chip.getAttribute('data-skill');
                    scrollToSkillHighlight(skill);
                });
            });
        }
    }

    // 4. Sidebar: Missing Skills Chips
    const missingContainer = document.getElementById('rv-sidebar-missing-skills');
    if (missingContainer) {
        const missing = data.missing_skills || [];
        if (missing.length === 0) {
            missingContainer.innerHTML = '<span class="badge bg-success bg-opacity-10 text-success border border-success-subtle p-2 w-100 text-center"><i class="fa-solid fa-circle-check me-1"></i> No required skill gaps!</span>';
        } else {
            missingContainer.innerHTML = missing.map(s => `
                <span class="interactive-chip chip-missing" title="Missing from candidate resume">
                    <i class="fa-solid fa-xmark"></i> ${escapeHtml(s)}
                </span>
            `).join('');
        }
    }

    // 5. Sidebar: Candidate Metadata Card
    document.getElementById('rv-sidebar-email') && (document.getElementById('rv-sidebar-email').innerText = data.email || 'Not specified');
    document.getElementById('rv-sidebar-phone') && (document.getElementById('rv-sidebar-phone').innerText = data.phone || 'Not specified');
    document.getElementById('rv-sidebar-exp') && (document.getElementById('rv-sidebar-exp').innerText = `${data.experience_years || 0} Years`);

    // 6. Sidebar: Quantified Metrics List
    const metricsContainer = document.getElementById('rv-sidebar-metrics-list');
    if (metricsContainer) {
        const metrics = data.metrics_detected || [];
        if (metrics.length === 0) {
            metricsContainer.innerHTML = '<span class="text-muted small">No specific metrics extracted.</span>';
        } else {
            metricsContainer.innerHTML = metrics.slice(0, 8).map(m => `
                <div class="small mb-1 text-secondary">
                    <i class="fa-solid fa-arrow-trend-up text-info me-1"></i><strong>${escapeHtml(m)}</strong>
                </div>
            `).join('');
        }
    }

    // 7. Inject Highlighted Document Sheet
    const sheet = document.getElementById('modal-resume-sheet');
    if (sheet) {
        sheet.innerHTML = data.highlighted_html || '<p class="text-muted">No text available.</p>';
        applyFontSize();

        // Attach tooltips or click interaction on inline items
        sheet.querySelectorAll('.resume-hl-item').forEach(item => {
            item.addEventListener('click', () => {
                const title = item.getAttribute('title') || '';
                showMiniViewerFeedback(title);
            });
        });
    }
}

/**
 * Smoothly scrolls the document sheet to the selected skill highlight and pulses it
 */
function scrollToSkillHighlight(skillName) {
    const sheet = document.getElementById('modal-resume-sheet');
    if (!sheet) return;

    // Clear previous focus
    sheet.querySelectorAll('.highlight-focused').forEach(el => el.classList.remove('highlight-focused'));

    const targetEl = Array.from(sheet.querySelectorAll('.resume-hl-matched'))
        .find(el => (el.getAttribute('data-skill') || '').toLowerCase() === (skillName || '').toLowerCase());
    if (targetEl) {
        targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
        targetEl.classList.add('highlight-focused');
        setTimeout(() => targetEl.classList.remove('highlight-focused'), 3500);
        showMiniViewerFeedback(`Focused: ${skillName.toUpperCase()}`);
    } else {
        // Fallback: search for text
        executeResumeSearch(skillName);
    }
}

/**
 * In-Document Interactive Search
 */
function executeResumeSearch(query) {
    const sheet = document.getElementById('modal-resume-sheet');
    if (!sheet || !currentResumeData) return;

    // Remove existing search highlights
    clearSearchHighlights();

    if (!query || query.length < 2) {
        document.getElementById('search-match-count') && (document.getElementById('search-match-count').innerText = '');
        return;
    }

    const textNodes = [];
    const walk = document.createTreeWalker(sheet, NodeFilter.SHOW_TEXT, null, false);
    let n;
    while (n = walk.nextNode()) {
        textNodes.push(n);
    }

    const regex = new RegExp(`(${escapeRegex(query)})`, 'gi');
    searchMatches = [];
    currentSearchIndex = -1;

    textNodes.forEach(node => {
        const text = node.nodeValue || '';
        if (!regex.test(text)) return;
        regex.lastIndex = 0;
        const frag = document.createDocumentFragment();
        let lastIdx = 0;
        let match;
        while ((match = regex.exec(text)) !== null) {
            if (match.index > lastIdx) {
                frag.appendChild(document.createTextNode(text.slice(lastIdx, match.index)));
            }
            const mark = document.createElement('mark');
            mark.className = 'resume-search-highlight';
            mark.textContent = match[0];
            frag.appendChild(mark);
            lastIdx = regex.lastIndex;
            if (match[0].length === 0) break;
        }
        if (lastIdx < text.length) {
            frag.appendChild(document.createTextNode(text.slice(lastIdx)));
        }
        node.parentNode.replaceChild(frag, node);
    });

    searchMatches = Array.from(sheet.querySelectorAll('.resume-search-highlight'));
    const counter = document.getElementById('search-match-count');

    if (searchMatches.length > 0) {
        currentSearchIndex = 0;
        updateSearchCounter();
        highlightCurrentMatch();
    } else if (counter) {
        counter.innerText = '0 found';
    }
}

function clearSearchHighlights() {
    const sheet = document.getElementById('modal-resume-sheet');
    if (!sheet) return;
    const marks = sheet.querySelectorAll('.resume-search-highlight');
    marks.forEach(m => {
        const parent = m.parentNode;
        parent.replaceChild(document.createTextNode(m.innerText), m);
        parent.normalize();
    });
}

function navigateSearchMatch(dir) {
    if (searchMatches.length === 0) return;
    searchMatches[currentSearchIndex]?.classList.remove('resume-search-current');
    currentSearchIndex = (currentSearchIndex + dir + searchMatches.length) % searchMatches.length;
    updateSearchCounter();
    highlightCurrentMatch();
}

function highlightCurrentMatch() {
    const match = searchMatches[currentSearchIndex];
    if (match) {
        match.classList.add('resume-search-current');
        match.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
}

function updateSearchCounter() {
    const counter = document.getElementById('search-match-count');
    if (counter) {
        counter.innerText = `${currentSearchIndex + 1}/${searchMatches.length}`;
    }
}

function showMiniViewerFeedback(msg) {
    const toastEl = document.getElementById('rv-feedback-toast');
    if (!toastEl) return;
    toastEl.innerText = msg;
    toastEl.classList.remove('d-none');
    clearTimeout(window.rvToastTimeout);
    window.rvToastTimeout = setTimeout(() => toastEl.classList.add('d-none'), 3000);
}

function escapeHtml(str) {
    if (!str) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function escapeAttr(str) {
    if (!str) return '';
    return String(str).replace(/"/g, '&quot;');
}

function escapeRegex(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/**
 * Builds highlighted HTML on the client side using regex matching
 */
function buildClientHighlights(rawText, matchedSkills = [], allSkills = []) {
    if (!rawText) return '<p class="text-muted">No text available.</p>';
    const lines = rawText.split('\n');
    const matchedLower = (matchedSkills || []).map(s => s.trim().toLowerCase()).filter(Boolean);
    const otherLower = (allSkills || []).map(s => s.trim().toLowerCase()).filter(s => !matchedLower.includes(s));

    return lines.map(line => {
        const trimmed = line.trim();
        if (!trimmed) return '<div class="resume-text-line">&nbsp;</div>';

        // Check if heading
        if (trimmed.length < 45 && /^[A-Z0-9\s&,\-_|:]{3,}$/.test(trimmed) && !trimmed.includes('.')) {
            return `<div class="resume-section-heading">${escapeHtml(trimmed)}</div>`;
        }

        let formatted = escapeHtml(trimmed);

        // Highlight matched skills
        matchedLower.forEach(sk => {
            const regex = new RegExp(`\\b(${escapeRegex(sk)})\\b`, 'gi');
            formatted = formatted.replace(regex, `<mark class="resume-hl-matched resume-hl-item" data-skill="${escapeAttr(sk)}" title="Job Match: ${escapeAttr(sk)}">$1</mark>`);
        });

        // Highlight other skills
        otherLower.forEach(sk => {
            const regex = new RegExp(`\\b(${escapeRegex(sk)})\\b`, 'gi');
            formatted = formatted.replace(regex, `<mark class="resume-hl-other resume-hl-item" title="Candidate Skill: ${escapeAttr(sk)}">$1</mark>`);
        });

        // Highlight metrics
        const metricRegex = /(\b\d+(?:\.\d+)?%|\b\$\d+(?:,\d+)*(?:\.\d+)?[kKmMbB]?|\b\d+\s*(?:ms|sec|seconds|req\/s|rps|users|nodes|TB|GB)\b)/g;
        formatted = formatted.replace(metricRegex, '<mark class="resume-hl-metric resume-hl-item" title="Quantified Metric">$1</mark>');

        // Highlight education degrees
        const eduRegex = /\b(bachelor(?:'s)?|master(?:'s)?|phd|b\.s\.|m\.s\.|b\.tech|m\.tech|degree)\b/gi;
        formatted = formatted.replace(eduRegex, '<mark class="resume-hl-edu resume-hl-item" title="Academic Credential">$1</mark>');

        return `<div class="resume-text-line">${formatted}</div>`;
    }).join('\n');
}

/**
 * Deprecated sample preview - disabled to enforce genuine user resume display
 */
function getSampleResumeHighlightData() {
    return null;
}
