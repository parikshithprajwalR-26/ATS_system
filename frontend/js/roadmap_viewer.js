/**
 * Personalized Skill-Gap Learning Roadmap Controller (Universal Client)
 * Works across Candidate Portal (candidate.html), Recruiter Evaluation (results.html),
 * and Command Center (index.html).
 */

(function () {
    let currentSkillRoadmap = null;
    let currentMissingSkills = [];
    let currentTargetRole = 'Senior Software Engineer';
    let isOpeningRoadmap = false;

    /**
     * Helper to show modern non-blocking notification toast
     */
    function showRoadmapToast(message, type = 'info') {
        if (typeof window.showTrackerToast === 'function') {
            window.showTrackerToast(message, type);
            return;
        }
        let toastContainer = document.getElementById('roadmap-toast-container');
        if (!toastContainer) {
            toastContainer = document.createElement('div');
            toastContainer.id = 'roadmap-toast-container';
            toastContainer.style.cssText = 'position: fixed; top: 80px; right: 24px; z-index: 1090; min-width: 320px;';
            document.body.appendChild(toastContainer);
        }
        const toast = document.createElement('div');
        toast.className = `alert alert-${type} shadow-lg py-2 px-3 mb-2 rounded-3 d-flex align-items-center justify-content-between fade show`;
        toast.innerHTML = `
            <div class="d-flex align-items-center gap-2">
                <i class="fa-solid ${type === 'success' ? 'fa-circle-check text-success' : type === 'danger' ? 'fa-triangle-exclamation text-danger' : 'fa-info-circle text-primary'}"></i>
                <span class="small fw-semibold">${escapeHtml(message)}</span>
            </div>
            <button type="button" class="btn-close ms-2" style="font-size: 0.7rem;" aria-label="Close"></button>
        `;
        toast.querySelector('.btn-close').onclick = () => toast.remove();
        toastContainer.appendChild(toast);
        setTimeout(() => {
            toast.classList.remove('show');
            setTimeout(() => toast.remove(), 400);
        }, 4000);
    }
    window.showRoadmapToast = showRoadmapToast;

    /**
     * Ensure the roadmap modal element exists in the DOM.
     * Injects dynamically if not present on the current page.
     */
    function ensureRoadmapModalInDOM() {
        let modalEl = document.getElementById('skillRoadmapModal');
        if (!modalEl) {
            const container = document.createElement('div');
            container.innerHTML = `
                <div class="modal fade" id="skillRoadmapModal" tabindex="-1" aria-labelledby="skillRoadmapModalLabel" aria-hidden="true">
                    <div class="modal-dialog modal-dialog-centered modal-xl modal-dialog-scrollable">
                        <div class="modal-content border-0 shadow-lg">
                            <div class="modal-header border-bottom px-4 py-3 bg-card">
                                <div class="d-flex align-items-center gap-3">
                                    <div class="avatar-circle bg-danger bg-opacity-10 text-danger fs-5">
                                        <i class="fa-solid fa-route"></i>
                                    </div>
                                    <div>
                                        <div class="d-flex align-items-center gap-2 flex-wrap">
                                            <h5 class="modal-title fw-bold text-dark mb-0" id="skillRoadmapModalLabel">Personalized Skill-Gap Learning Roadmap</h5>
                                            <span class="badge bg-danger bg-opacity-15 text-danger fw-bold border border-danger-subtle" id="roadmap-gaps-badge">0 Skill Gaps</span>
                                            <span class="badge bg-success bg-opacity-15 text-success fw-bold border border-success-subtle" id="roadmap-boost-badge">+0% Fit Potential</span>
                                        </div>
                                        <small class="text-secondary">Target Role: <strong id="roadmap-target-role" class="text-dark">Senior Software Engineer</strong> &bull; Estimated Time: <span id="roadmap-est-time" class="fw-semibold text-dark">2-3 Weeks</span></small>
                                    </div>
                                </div>
                                <div class="d-flex align-items-center gap-2">
                                    <button type="button" class="btn btn-sm btn-outline-primary rounded-pill px-3" id="btn-add-roadmap-to-tracker" title="Convert milestone tasks into task reminders in Personal Job Tracker">
                                        <i class="fa-solid fa-briefcase me-1"></i> Add to Job Tracker
                                    </button>
                                    <button type="button" class="btn btn-sm btn-outline-secondary rounded-pill" id="btn-print-roadmap" title="Print or save as PDF">
                                        <i class="fa-solid fa-print me-1"></i> Print
                                    </button>
                                    <button type="button" class="btn-close ms-2" data-bs-dismiss="modal" aria-label="Close"></button>
                                </div>
                            </div>
                            <div class="px-4 pt-3 pb-2 border-bottom bg-card-subtle">
                                <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
                                    <ul class="nav nav-pills roadmap-nav-pills gap-1" id="roadmapTab" role="tablist">
                                        <li class="nav-item" role="presentation">
                                            <button class="nav-link active rounded-pill px-3 py-1 small fw-bold" id="roadmap-tab-phases" data-bs-toggle="pill" data-bs-target="#roadmap-view-phases" type="button" role="tab">
                                                <i class="fa-solid fa-bars-staggered me-1"></i> Learning Phases & Resources
                                            </button>
                                        </li>
                                        <li class="nav-item" role="presentation">
                                            <button class="nav-link rounded-pill px-3 py-1 small fw-bold" id="roadmap-tab-checklist" data-bs-toggle="pill" data-bs-target="#roadmap-view-checklist" type="button" role="tab">
                                                <i class="fa-solid fa-list-check me-1"></i> Interactive Checklist (<span id="roadmap-completed-count">0</span>/<span id="roadmap-total-tasks">0</span>)
                                            </button>
                                        </li>
                                        <li class="nav-item" role="presentation">
                                            <button class="nav-link rounded-pill px-3 py-1 small fw-bold" id="roadmap-tab-bullets" data-bs-toggle="pill" data-bs-target="#roadmap-view-bullets" type="button" role="tab">
                                                <i class="fa-solid fa-file-pen me-1"></i> Resume Proof Bullets
                                            </button>
                                        </li>
                                    </ul>
                                    <div class="d-flex align-items-center gap-2" style="min-width: 220px;">
                                        <div class="flex-grow-1">
                                            <div class="progress" style="height: 6px;">
                                                <div class="progress-bar bg-success" id="roadmap-progress-bar" style="width: 0%;"></div>
                                            </div>
                                        </div>
                                        <small class="fw-bold text-success" id="roadmap-progress-text">0% Done</small>
                                    </div>
                                </div>
                            </div>
                            <div class="modal-body p-4 bg-light">
                                <div class="tab-content" id="roadmapTabContent">
                                    <div class="tab-pane fade show active" id="roadmap-view-phases" role="tabpanel">
                                        <div id="roadmap-phases-container"></div>
                                    </div>
                                    <div class="tab-pane fade" id="roadmap-view-checklist" role="tabpanel">
                                        <div class="glass-card p-4">
                                            <h6 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-list-check text-primary-blue me-2"></i>Actionable Learning & Project Milestones</h6>
                                            <p class="text-secondary small mb-3">Check off items as you study documentation, complete video modules, and build your milestone projects. Progress is saved automatically.</p>
                                            <div id="roadmap-checklist-container" class="d-flex flex-column gap-2"></div>
                                        </div>
                                    </div>
                                    <div class="tab-pane fade" id="roadmap-view-bullets" role="tabpanel">
                                        <div class="glass-card p-4">
                                            <h6 class="fw-bold mb-2 text-dark"><i class="fa-solid fa-file-pen text-success me-2"></i>Tailored Resume Bullet Templates</h6>
                                            <p class="text-secondary small mb-3">Once you complete the hands-on milestone projects, adapt these proven action-verb bullet points with quantifiable metrics for your resume.</p>
                                            <div id="roadmap-bullets-container" class="d-flex flex-column gap-3"></div>
                                        </div>
                                    </div>
                                </div>
                            </div>
                            <div class="modal-footer border-top px-4 py-2 d-flex justify-content-between align-items-center bg-card">
                                <small class="text-secondary"><i class="fa-solid fa-graduation-cap me-1"></i> Personalized AI Guidance tailored to your identified resume skill gaps</small>
                                <button type="button" class="btn btn-outline-secondary btn-sm rounded-pill px-4" data-bs-dismiss="modal">Close Roadmap</button>
                            </div>
                        </div>
                    </div>
                </div>
            `;
            document.body.appendChild(container.firstElementChild);
            modalEl = document.getElementById('skillRoadmapModal');

            // Wire action buttons on dynamic modal
            const addBtn = modalEl.querySelector('#btn-add-roadmap-to-tracker');
            if (addBtn) addBtn.onclick = () => window.addRoadmapTasksToTracker();
            const printBtn = modalEl.querySelector('#btn-print-roadmap');
            if (printBtn) printBtn.onclick = () => window.print();
        }
        return modalEl;
    }

    /**
     * Resolves the current target role, missing skills, and cached roadmap
     * across Candidate Portal, Recruiter Results, and Command Center.
     */
    function resolveCurrentContext(options = {}) {
        let targetRole = options.targetRole || null;
        let missingSkills = (options.missingSkills && Array.isArray(options.missingSkills) && options.missingSkills.length > 0)
            ? options.missingSkills
            : null;
        let roadmapData = options.roadmapData || null;

        // 1. In-memory candidate variables
        if (!roadmapData && window.currentCandidateRoadmap) {
            roadmapData = window.currentCandidateRoadmap;
        }
        if (!targetRole && window.currentCandidateRoadmap?.target_role) {
            targetRole = window.currentCandidateRoadmap.target_role;
        }
        if (!missingSkills && Array.isArray(window.currentCandidateMissingSkills) && window.currentCandidateMissingSkills.length > 0) {
            missingSkills = window.currentCandidateMissingSkills;
        }

        // 2. Recruiter global object (index.html & results.html)
        if (window.latestEvalData) {
            if (!targetRole && window.latestEvalData.job_title) {
                targetRole = window.latestEvalData.job_title;
            }
            if (!missingSkills && Array.isArray(window.latestEvalData.missing_skills) && window.latestEvalData.missing_skills.length > 0) {
                missingSkills = window.latestEvalData.missing_skills;
            }
            if (!roadmapData && window.latestEvalData.skill_gap_roadmap) {
                roadmapData = window.latestEvalData.skill_gap_roadmap;
            }
        }

        // 3. SessionStorage & LocalStorage backups
        if (!roadmapData || !targetRole || !missingSkills) {
            try {
                const rawRoadmap = sessionStorage.getItem('ats_candidate_roadmap') || localStorage.getItem('ats_candidate_roadmap');
                if (rawRoadmap) {
                    const parsedRm = JSON.parse(rawRoadmap);
                    if (!roadmapData) roadmapData = parsedRm;
                    if (!targetRole && parsedRm.target_role) targetRole = parsedRm.target_role;
                }
            } catch (_) { }

            try {
                const rawEval = sessionStorage.getItem('latest_eval') || localStorage.getItem('latest_eval');
                if (rawEval) {
                    const evalObj = JSON.parse(rawEval);
                    if (!targetRole && evalObj.job_title) targetRole = evalObj.job_title;
                    if (!missingSkills && Array.isArray(evalObj.missing_skills) && evalObj.missing_skills.length > 0) {
                        missingSkills = evalObj.missing_skills;
                    }
                    if (!roadmapData && evalObj.skill_gap_roadmap) {
                        roadmapData = evalObj.skill_gap_roadmap;
                    }
                }
            } catch (_) { }
        }

        // 4. DOM Elements across candidate.html, results.html, and index.html
        if (!targetRole) {
            const candSelect = document.getElementById('cand-job-select');
            if (candSelect && candSelect.selectedIndex > 0) {
                targetRole = candSelect.options[candSelect.selectedIndex].text.split('(')[0].trim();
            }
            const idxSelect = document.getElementById('job-select');
            if (!targetRole && idxSelect && idxSelect.selectedIndex > 0) {
                targetRole = idxSelect.options[idxSelect.selectedIndex].text.split('(')[0].trim();
            }
            const resTitle = document.getElementById('res-job-title');
            if (!targetRole && resTitle && resTitle.innerText.trim() && resTitle.innerText.trim() !== '-') {
                targetRole = resTitle.innerText.trim();
            }
            const candRole = document.getElementById('cand-profile-role');
            if (!targetRole && candRole && candRole.innerText.trim()) {
                targetRole = candRole.innerText.trim();
            }
        }

        // 5. DOM Missing Skills Badges
        if (!missingSkills) {
            const badgeSelectors = ['#res-missing-skills', '#cand-missing-skills', '#rec-missing-skills'];
            for (const sel of badgeSelectors) {
                const el = document.querySelector(sel);
                if (el) {
                    const badges = el.querySelectorAll('.badge');
                    if (badges.length > 0) {
                        missingSkills = Array.from(badges).map(b => b.innerText.trim()).filter(Boolean);
                        if (missingSkills.length > 0) break;
                    }
                }
            }
        }

        if (!targetRole || targetRole === 'Target Position' || targetRole === 'Position') {
            targetRole = 'Senior Software Engineer';
        }

        return {
            targetRole,
            missingSkills: missingSkills || [],
            roadmapData
        };
    }

    /**
     * Launch the Skill-Gap Roadmap Modal with dynamic or fallback data
     */
    window.openSkillRoadmapModal = async function (options = {}) {
        if (isOpeningRoadmap) return;
        isOpeningRoadmap = true;

        try {
            const modalEl = ensureRoadmapModalInDOM();
            if (!modalEl) {
                console.warn('Could not initialize skillRoadmapModal in DOM.');
                return;
            }

            const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
            modal.show();

            const ctx = resolveCurrentContext(options);
            currentTargetRole = ctx.targetRole;
            currentMissingSkills = ctx.missingSkills;

            // Update Header Role text immediately
            const roleEl = document.getElementById('roadmap-target-role');
            if (roleEl) roleEl.innerText = currentTargetRole;

            // 1. If precomputed roadmap exists and matches role, render immediately
            if (ctx.roadmapData && (!options.targetRole || ctx.roadmapData.target_role === options.targetRole)) {
                currentSkillRoadmap = ctx.roadmapData;
                window.currentCandidateRoadmap = ctx.roadmapData;
                renderSkillRoadmap(currentSkillRoadmap);
                return;
            }

            // 2. Render interim loading skeleton
            const phasesContainer = document.getElementById('roadmap-phases-container');
            if (phasesContainer) {
                phasesContainer.innerHTML = `
                    <div class="glass-card p-5 text-center my-4">
                        <div class="spinner-border text-danger mb-3" role="status"></div>
                        <h5 class="fw-bold text-dark">Building Your Personalized Learning Roadmap...</h5>
                        <p class="text-secondary small mb-0">Curating official documentation, courses, and hands-on milestone projects for <strong class="text-dark">${escapeHtml(currentTargetRole)}</strong>...</p>
                    </div>
                `;
            }

            // 3. Fetch from backend API
            try {
                const formData = new FormData();
                const skillsToSend = (currentMissingSkills && currentMissingSkills.length > 0)
                    ? currentMissingSkills.join(', ')
                    : '';
                formData.append('missing_skills', skillsToSend);
                formData.append('target_role', currentTargetRole);

                const res = await authFetch('/api/v1/candidate/skill-roadmap', {
                    method: 'POST',
                    body: formData
                });

                if (res.ok) {
                    currentSkillRoadmap = await res.json();
                    window.currentCandidateRoadmap = currentSkillRoadmap;
                    try {
                        sessionStorage.setItem('ats_candidate_roadmap', JSON.stringify(currentSkillRoadmap));
                    } catch (_) { }
                } else {
                    console.warn('Backend returned non-200 for roadmap, using fallback');
                }
            } catch (err) {
                console.warn('Backend roadmap fetch failed, using fallback:', err);
            }

            // 4. Ensure fallback roadmap if needed
            if (!currentSkillRoadmap) {
                currentSkillRoadmap = getClientFallbackRoadmap(currentTargetRole, currentMissingSkills);
            }

            renderSkillRoadmap(currentSkillRoadmap);
        } finally {
            setTimeout(() => { isOpeningRoadmap = false; }, 300);
        }
    };

    /**
     * Fallback roadmap generator with rich curated curriculum
     */
    function getClientFallbackRoadmap(targetRole, missingSkills) {
        const role = targetRole || 'Senior Software Engineer';
        const skills = (missingSkills && missingSkills.length > 0)
            ? missingSkills
            : ['Kubernetes', 'Apache Kafka', 'Redis', 'Distributed Systems'];

        return {
            target_role: role,
            total_gaps: skills.length,
            readiness_score_boost: "+28% Fit Score Potential",
            estimated_weeks: Math.max(2, Math.ceil(skills.length * 1.2)),
            estimated_total_hours: skills.length * 14,
            is_leveling_roadmap: (!missingSkills || missingSkills.length === 0),
            phases: [
                {
                    phase_number: 1,
                    title: "Phase 1: High-Priority Core Mastery",
                    duration: "Week 1-2",
                    badge: "Foundation & Architecture",
                    skills: [
                        {
                            skill: skills[0] || 'Kubernetes',
                            category: "Core Architecture",
                            difficulty: "Intermediate",
                            estimated_hours: 14,
                            priority: "CRITICAL",
                            why_it_matters: `Critical infrastructure skill directly evaluated in technical screenings for ${role}.`,
                            resources: [
                                {
                                    title: "Official Architecture Guides & Concepts",
                                    type: "DOCUMENTATION",
                                    url: "https://kubernetes.io/docs/concepts/",
                                    is_free: true,
                                    badge: "Official Docs",
                                    summary: "Foundational architecture covering Pods, Deployments, Services, and Ingress routing."
                                },
                                {
                                    title: "Kubernetes Tutorial for Beginners",
                                    type: "COURSE",
                                    url: "https://www.youtube.com/watch?v=X48VuDVv0do",
                                    is_free: true,
                                    badge: "Video Lab",
                                    summary: "Complete 4-hour hands-on crash course on container orchestration."
                                }
                            ],
                            hands_on_project: {
                                title: "Zero-Downtime Microservice Deployment",
                                description: "Deploy a multi-tier web application with rolling updates, liveness/readiness probes, and horizontal pod autoscaling (HPA).",
                                deliverable: "Tested manifest configs on Minikube/Kind with Helm charts and load-testing proof."
                            },
                            resume_bullet_sample: "Architected multi-region Kubernetes deployments using Helm and HPA, ensuring 99.99% uptime during high-traffic surges."
                        }
                    ]
                },
                {
                    phase_number: 2,
                    title: "Phase 2: Distributed Systems & Asynchronous Data Pipelines",
                    duration: "Week 2-3",
                    badge: "Scale & Reliability",
                    skills: [
                        {
                            skill: skills[1] || 'Apache Kafka',
                            category: "Event Streaming",
                            difficulty: "Advanced",
                            estimated_hours: 16,
                            priority: "HIGH",
                            why_it_matters: "Key infrastructure for real-time data streaming and asynchronous microservice communication.",
                            resources: [
                                {
                                    title: "Event-Driven Architecture & Streaming Patterns",
                                    type: "DOCUMENTATION",
                                    url: "https://kafka.apache.org/documentation/",
                                    is_free: true,
                                    badge: "Official Docs",
                                    summary: "In-depth guide on topics, partitions, consumer groups, and offset commits."
                                },
                                {
                                    title: "Distributed Caching & In-Memory Architectures",
                                    type: "DOCUMENTATION",
                                    url: "https://redis.io/docs/latest/",
                                    is_free: true,
                                    badge: "Official Docs",
                                    summary: "Redis data structures, Pub/Sub, and distributed locking patterns."
                                }
                            ],
                            hands_on_project: {
                                title: "Real-Time Event Ingestion Pipeline",
                                description: "Build an idempotent consumer pipeline handling burst traffic with dead-letter queue retries.",
                                deliverable: "Working publisher/consumer service handling 10,000 events/sec with Redis caching layer."
                            },
                            resume_bullet_sample: "Engineered high-throughput event streaming pipelines processing 50K events/sec with sub-50ms latency using Kafka and Redis."
                        }
                    ]
                },
                {
                    phase_number: 3,
                    title: "Phase 3: Production Hardening, Observability & Capstone Integration",
                    duration: "Week 3-4",
                    badge: "Production Readiness",
                    skills: [
                        {
                            skill: skills[2] || 'Distributed Systems',
                            category: "Resilience & Observability",
                            difficulty: "Advanced",
                            estimated_hours: 12,
                            priority: "MEDIUM",
                            why_it_matters: "Proves senior-level production capability: metrics, circuit breakers, and distributed tracing.",
                            resources: [
                                {
                                    title: "OpenTelemetry & Distributed Tracing Standards",
                                    type: "DOCUMENTATION",
                                    url: "https://opentelemetry.io/docs/",
                                    is_free: true,
                                    badge: "Standard",
                                    summary: "Instrumentation guides for traces, metrics, and logs in cloud environments."
                                }
                            ],
                            hands_on_project: {
                                title: "End-to-End Observable Resilient Architecture",
                                description: "Integrate distributed tracing with Prometheus metrics and structured logging across services.",
                                deliverable: "Grafana dashboard & trace visualizations verifying SLA compliance under chaos testing."
                            },
                            resume_bullet_sample: "Implemented OpenTelemetry distributed tracing across 12 microservices, reducing MTTR by 42%."
                        }
                    ]
                }
            ],
            actionable_checklist: skills.map((sk, idx) => ({
                id: `task-roadmap-${idx + 1}`,
                skill: sk,
                task: `Study official architecture docs, configure live environment, and build hands-on project for ${sk}`,
                completed: false
            })),
            resume_enhancement_tips: [
                "Incorporate quantifiable business impact metrics (e.g., 'reduced p99 latency by 38%').",
                "Lead bullets with strong action power verbs (e.g., 'Architected', 'Orchestrated', 'Engineered').",
                "Link public GitHub repos showcasing Dockerized containers, unit tests, and CI/CD pipelines."
            ]
        };
    }

    /**
     * Render the full roadmap into #skillRoadmapModal
     */
    window.renderSkillRoadmap = function (roadmap) {
        if (!roadmap) return;

        // 1. Header Badges
        const roleEl = document.getElementById('roadmap-target-role');
        if (roleEl) roleEl.innerText = roadmap.target_role || currentTargetRole || 'Target Role';

        const gapsBadge = document.getElementById('roadmap-gaps-badge');
        if (gapsBadge) {
            if (roadmap.is_leveling_roadmap || roadmap.total_gaps === 0) {
                gapsBadge.innerText = 'Core Skills Met - Advanced Leveling';
                gapsBadge.className = 'badge bg-success bg-opacity-15 text-success fw-bold border border-success-subtle';
            } else {
                gapsBadge.innerText = `${roadmap.total_gaps || 0} Skill Gaps Identified`;
                gapsBadge.className = 'badge bg-danger bg-opacity-15 text-danger fw-bold border border-danger-subtle';
            }
        }

        const boostBadge = document.getElementById('roadmap-boost-badge');
        if (boostBadge) boostBadge.innerText = roadmap.readiness_score_boost || '+28% Fit Score Potential';

        const timeEl = document.getElementById('roadmap-est-time');
        if (timeEl) timeEl.innerText = `${roadmap.estimated_weeks || 3} Weeks (~${roadmap.estimated_total_hours || 40} Total Hours)`;

        // 2. Tab 1: Phases & Curated Resources
        const phasesContainer = document.getElementById('roadmap-phases-container');
        if (phasesContainer) {
            const phases = roadmap.phases || [];
            if (phases.length === 0) {
                phasesContainer.innerHTML = '<div class="alert alert-info">No curriculum phases available for this profile.</div>';
            } else {
                phasesContainer.innerHTML = phases.map(phase => {
                    const skillsHtml = (phase.skills || []).map(sk => {
                        const skillName = sk.canonical_name || sk.original_name || sk.skill || 'Core Technical Standard';
                        const resourcesHtml = (sk.resources || []).map(res => `
                            <div class="roadmap-resource-item mb-2">
                                <div class="d-flex justify-content-between align-items-center mb-1">
                                    <div class="d-flex align-items-center gap-2">
                                        <span class="badge ${res.type === 'COURSE' ? 'bg-danger' : res.type === 'DOCUMENTATION' ? 'bg-primary' : 'bg-info text-dark'} text-white" style="font-size: 0.7rem;">
                                            <i class="fa-solid ${res.type === 'COURSE' ? 'fa-video' : 'fa-book-open'} me-1"></i>${res.type}
                                        </span>
                                        <a href="${/^https?:\/\//i.test(res.url || '') ? escapeHtml(res.url) : '#'}" target="_blank" rel="noopener noreferrer" class="fw-bold text-dark text-decoration-none hover-underline small">
                                            ${escapeHtml(res.title)} <i class="fa-solid fa-arrow-up-right-from-square ms-1 text-primary" style="font-size: 0.7rem;"></i>
                                        </a>
                                    </div>
                                    <span class="badge bg-success bg-opacity-10 text-success border border-success-subtle" style="font-size: 0.68rem;">${escapeHtml(res.badge || 'Curated')}</span>
                                </div>
                                <div class="text-secondary small" style="font-size: 0.78rem;">${escapeHtml(res.summary || '')}</div>
                            </div>
                        `).join('');

                        const project = sk.hands_on_project || {};
                        const bulletSample = sk.resume_bullet_sample || '';

                        return `
                            <div class="roadmap-skill-card mb-3">
                                <div class="d-flex justify-content-between align-items-center mb-2 flex-wrap gap-2">
                                    <div class="d-flex align-items-center gap-2">
                                        <h5 class="fw-bold text-dark mb-0">${escapeHtml(skillName)}</h5>
                                        <span class="badge ${sk.priority === 'CRITICAL' ? 'bg-danger' : sk.priority === 'HIGH' ? 'bg-warning text-dark' : 'bg-info text-dark'}">${escapeHtml(sk.priority || 'RECOMMENDED')}</span>
                                    </div>
                                    <div class="text-secondary small">
                                        <span><i class="fa-solid fa-signal me-1 text-primary-blue"></i>${escapeHtml(sk.difficulty || 'Intermediate')}</span>
                                        <span class="mx-1">&bull;</span>
                                        <span><i class="fa-solid fa-clock me-1 text-warning"></i>~${sk.estimated_hours || 10}h</span>
                                    </div>
                                </div>

                                <div class="small text-dark mb-3">
                                    <strong>Why It Matters for ${escapeHtml(roadmap.target_role || 'Target Role')}:</strong>
                                    <span class="text-secondary">${escapeHtml(sk.why_it_matters || '')}</span>
                                </div>

                                <div class="mb-3">
                                    <div class="small fw-bold text-dark text-uppercase mb-2" style="font-size: 0.75rem;">
                                        <i class="fa-solid fa-book-bookmark text-primary-blue me-1"></i> Recommended Curated Learning Resources:
                                    </div>
                                    <div>
                                        ${resourcesHtml || '<div class="text-muted small">Official documentation and video modules available.</div>'}
                                    </div>
                                </div>

                                ${project.title ? `
                                    <div class="roadmap-project-box mb-3">
                                        <div class="d-flex justify-content-between align-items-center mb-1">
                                            <span class="small fw-bold text-primary-blue text-uppercase" style="font-size: 0.72rem;">
                                                <i class="fa-solid fa-laptop-code me-1"></i> Portfolio Milestone Project:
                                            </span>
                                            <span class="badge bg-primary bg-opacity-10 text-primary-blue" style="font-size: 0.68rem;">Verified Deliverable</span>
                                        </div>
                                        <div class="fw-bold text-dark small mb-1">${escapeHtml(project.title)}</div>
                                        <div class="text-secondary small mb-2">${escapeHtml(project.description || '')}</div>
                                        ${project.deliverable ? `
                                            <div class="small text-dark">
                                                <strong>Proof:</strong> <span class="text-secondary">${escapeHtml(project.deliverable)}</span>
                                            </div>
                                        ` : ''}
                                    </div>
                                ` : ''}

                                ${bulletSample ? `
                                    <div>
                                        <div class="d-flex justify-content-between align-items-center mb-1">
                                            <span class="small fw-bold text-success text-uppercase" style="font-size: 0.72rem;">
                                                <i class="fa-solid fa-feather me-1"></i> Suggested Resume Bullet Template:
                                            </span>
                                            <button type="button" class="btn btn-sm btn-link text-success p-0 text-decoration-none fw-bold" onclick="window.copyResumeBullet('${escapeJsStr(bulletSample)}')">
                                                <i class="fa-solid fa-copy me-1"></i> Copy Bullet
                                            </button>
                                        </div>
                                        <div class="roadmap-bullet-box">
                                            "${escapeHtml(bulletSample)}"
                                        </div>
                                    </div>
                                ` : ''}
                            </div>
                        `;
                    }).join('');

                    return `
                        <div class="roadmap-phase-card mb-4">
                            <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
                                <div>
                                    <span class="badge bg-warning bg-opacity-15 text-dark fw-bold border border-warning-subtle mb-1">${escapeHtml(phase.duration || 'Week')} &bull; ${escapeHtml(phase.badge || 'Focus')}</span>
                                    <h5 class="fw-bold text-dark mb-0">${escapeHtml(phase.title)}</h5>
                                </div>
                            </div>
                            <div>
                                ${skillsHtml}
                            </div>
                        </div>
                    `;
                }).join('');
            }
        }

        // 3. Tab 2: Interactive Checklist
        const checklistContainer = document.getElementById('roadmap-checklist-container');
        if (checklistContainer) {
            const checklist = roadmap.actionable_checklist || [];
            const savedState = getSavedChecklistState();

            if (checklist.length === 0) {
                checklistContainer.innerHTML = '<div class="text-secondary small">No checklist tasks.</div>';
            } else {
                checklistContainer.innerHTML = checklist.map((item, idx) => {
                    const itemId = item.id || `task-roadmap-${idx + 1}`;
                    const isChecked = savedState[itemId] !== undefined ? savedState[itemId] : !!item.completed;

                    return `
                        <div class="form-check roadmap-checklist-item p-3 border rounded-3 bg-white ${isChecked ? 'completed' : ''}" id="container-${itemId}">
                            <input class="form-check-input ms-0 me-3" type="checkbox" id="${itemId}" ${isChecked ? 'checked' : ''} onchange="window.toggleRoadmapChecklistItem('${itemId}')" style="cursor: pointer; transform: scale(1.15);">
                            <label class="form-check-label w-100 text-dark small" for="${itemId}" style="cursor: pointer;">
                                <div class="d-flex justify-content-between align-items-center">
                                    <strong class="text-primary-blue">${escapeHtml(item.skill || 'Skill Mastery')}</strong>
                                    <span class="badge bg-secondary bg-opacity-10 text-secondary" style="font-size: 0.68rem;">Milestone</span>
                                </div>
                                <div class="text-secondary mt-1">${escapeHtml(item.task)}</div>
                            </label>
                        </div>
                    `;
                }).join('');
            }
        }

        // 4. Tab 3: Resume Bullets & Action Tips
        const bulletsContainer = document.getElementById('roadmap-bullets-container');
        if (bulletsContainer) {
            const tips = roadmap.resume_enhancement_tips || [];
            let allBullets = [];

            (roadmap.phases || []).forEach(ph => {
                (ph.skills || []).forEach(sk => {
                    const skillName = sk.canonical_name || sk.original_name || sk.skill || 'Skill';
                    if (sk.resume_bullet_sample) {
                        allBullets.push({ skill: skillName, bullet: sk.resume_bullet_sample });
                    }
                });
            });

            bulletsContainer.innerHTML = `
                <div class="p-3 bg-white border rounded-3 mb-3">
                    <h6 class="fw-bold text-dark mb-2"><i class="fa-solid fa-lightbulb text-warning me-2"></i>ATS Optimization Principles</h6>
                    <ul class="mb-0 small text-secondary ps-3">
                        ${tips.map(t => `<li class="mb-1">${escapeHtml(t)}</li>`).join('')}
                    </ul>
                </div>

                <h6 class="fw-bold text-dark mb-2"><i class="fa-solid fa-wand-magic-sparkles text-success me-2"></i>Targeted Power Bullets to Drop Into Experience Section:</h6>
                ${allBullets.map(b => `
                    <div class="p-3 border rounded-3 bg-white mb-3">
                        <div class="d-flex justify-content-between align-items-center mb-1">
                            <span class="badge bg-primary text-white">${escapeHtml(b.skill)}</span>
                            <button type="button" class="btn btn-sm btn-outline-success rounded-pill px-3 py-1 fw-bold" onclick="window.copyResumeBullet('${escapeJsStr(b.bullet)}')">
                                <i class="fa-solid fa-copy me-1"></i> Copy
                            </button>
                        </div>
                        <div class="roadmap-bullet-box small text-dark font-monospace mt-2 p-2 bg-light rounded border">
                            &bull; ${escapeHtml(b.bullet)}
                        </div>
                    </div>
                `).join('')}
            `;
        }

        updateRoadmapProgress();
    };

    /**
     * Checkbox toggling and real-time progress update
     */
    window.toggleRoadmapChecklistItem = function (itemId) {
        const checkbox = document.getElementById(itemId);
        const container = document.getElementById(`container-${itemId}`);
        if (!checkbox) return;

        if (container) {
            if (checkbox.checked) {
                container.classList.add('completed');
            } else {
                container.classList.remove('completed');
            }
        }

        const state = getSavedChecklistState();
        state[itemId] = checkbox.checked;
        saveChecklistState(state);

        updateRoadmapProgress();
    };

    function updateRoadmapProgress() {
        const checkboxes = document.querySelectorAll('#roadmap-checklist-container input[type="checkbox"]');
        if (checkboxes.length === 0) return;

        let completed = 0;
        checkboxes.forEach(cb => {
            if (cb.checked) completed++;
        });

        const total = checkboxes.length;
        const percent = Math.round((completed / total) * 100);

        const bar = document.getElementById('roadmap-progress-bar');
        if (bar) bar.style.width = `${percent}%`;

        const text = document.getElementById('roadmap-progress-text');
        if (text) text.innerText = `${percent}% Done`;

        const compCount = document.getElementById('roadmap-completed-count');
        if (compCount) compCount.innerText = completed;

        const totalTasks = document.getElementById('roadmap-total-tasks');
        if (totalTasks) totalTasks.innerText = total;
    }

    function getSavedChecklistState() {
        try {
            const raw = localStorage.getItem('ats_roadmap_checklist_state');
            return raw ? JSON.parse(raw) : {};
        } catch (_) {
            return {};
        }
    }

    function saveChecklistState(state) {
        try {
            localStorage.setItem('ats_roadmap_checklist_state', JSON.stringify(state));
        } catch (_) { }
    }

    /**
     * Helper to copy resume bullets with feedback
     */
    window.copyResumeBullet = function (text) {
        if (!text) return;
        const onSuccess = () => showRoadmapToast('Bullet template copied to clipboard! Paste directly into your resume.', 'success');
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).then(onSuccess).catch(() => {
                fallbackCopy(text);
                onSuccess();
            });
        } else {
            fallbackCopy(text);
            onSuccess();
        }
    };

    function fallbackCopy(text) {
        const temp = document.createElement('textarea');
        temp.value = text;
        temp.style.position = 'fixed';
        temp.style.opacity = '0';
        document.body.appendChild(temp);
        temp.select();
        document.execCommand('copy');
        document.body.removeChild(temp);
    }

    /**
     * Add roadmap tasks to Personal Job Tracker
     */
    window.addRoadmapTasksToTracker = async function () {
        if (!currentSkillRoadmap) {
            showRoadmapToast('No active roadmap to export.', 'warning');
            return;
        }

        const checklist = currentSkillRoadmap.actionable_checklist || [];
        if (checklist.length === 0) {
            showRoadmapToast('No checklist milestones found in roadmap.', 'warning');
            return;
        }

        const role = currentSkillRoadmap.target_role || currentTargetRole || 'Target Role';
        const firstTask = checklist[0];

        // Check if candidate tracker API is accessible
        try {
            let email = 'candidate@ats.ai';
            try {
                const authRaw = localStorage.getItem('ats_auth_user');
                if (authRaw) {
                    const u = JSON.parse(authRaw);
                    if (u && u.email) email = u.email;
                }
            } catch (_) { }

            const payload = {
                user_email: email,
                company_name: 'Skill-Gap Roadmap: ' + role,
                job_title: role,
                location: 'Self-Paced Study',
                status: 'applied',
                reminder_task: firstTask.task,
                reminder_date: new Date(Date.now() + 2 * 24 * 60 * 60 * 1000).toISOString(),
                notes: 'Personalized Learning Roadmap for ' + role + '.\nKey missing skills: ' + (currentMissingSkills || []).join(', ')
            };

            const res = await authFetch('/api/v1/applications', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (res.ok) {
                showRoadmapToast(`Added roadmap milestone to Job Tracker: "${firstTask.task}"`, 'success');
                if (typeof window.fetchApplications === 'function') {
                    window.fetchApplications();
                }
                if (typeof window.fetchApplicationStats === 'function') {
                    window.fetchApplicationStats();
                }
                return;
            }
        } catch (_) { }

        // Fallback local storage tracker update
        try {
            const rawApps = localStorage.getItem('ats_job_applications');
            let apps = rawApps ? JSON.parse(rawApps) : [];
            if (apps.length === 0) {
                apps.push({
                    id: Date.now(),
                    company_name: "Skill-Gap Roadmap: " + role,
                    position_title: role,
                    status: "APPLIED",
                    tasks: []
                });
            }
            const targetApp = apps[0];
            if (!targetApp.tasks) targetApp.tasks = [];
            checklist.forEach((item, idx) => {
                targetApp.tasks.push({
                    id: `task-rm-${Date.now()}-${idx}`,
                    description: `[Roadmap] ${item.task}`,
                    completed: false
                });
            });
            localStorage.setItem('ats_job_applications', JSON.stringify(apps));
            showRoadmapToast(`Added ${checklist.length} milestone tasks to Job Tracker.`, 'success');
        } catch (e) {
            showRoadmapToast('Could not save milestone tasks: ' + e.message, 'danger');
        }
    };

    /**
     * Escape HTML string
     */
    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    /**
     * Escape JS string for inline event handler
     */
    function escapeJsStr(str) {
        if (!str) return '';
        return String(str)
            .replace(/\\/g, '\\\\')
            .replace(/\r/g, '')
            .replace(/\n/g, '\\n')
            .replace(/'/g, "\\'")
            .replace(/"/g, '&quot;');
    }

    /**
     * Global auto-wiring on DOMContentLoaded and delegated click listener
     */
    function initRoadmapTriggers() {
        // Universal delegated listener on document for any roadmap trigger across all pages
        document.addEventListener('click', (e) => {
            const trigger = e.target.closest(
                '.open-skill-roadmap-trigger, ' +
                '#cand-open-roadmap-btn, #btn-trigger-skill-roadmap, #btn-open-roadmap-cta, ' +
                '#top-open-roadmap-btn, #placeholder-trigger-roadmap-btn, #placeholder-open-roadmap-btn, ' +
                '#res-open-roadmap-btn, #res-btn-trigger-roadmap, #res-open-roadmap-cta, ' +
                '#rec-open-roadmap-btn, [data-action="open-roadmap"]'
            );
            if (trigger) {
                e.preventDefault();
                e.stopPropagation();
                window.openSkillRoadmapModal();
            }
        });

        // Ensure static modal action buttons are connected if modal is in static HTML
        const addToTrackerBtn = document.getElementById('btn-add-roadmap-to-tracker');
        if (addToTrackerBtn) {
            addToTrackerBtn.addEventListener('click', () => window.addRoadmapTasksToTracker());
        }

        const printBtn = document.getElementById('btn-print-roadmap');
        if (printBtn) {
            printBtn.addEventListener('click', () => window.print());
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initRoadmapTriggers);
    } else {
        initRoadmapTriggers();
    }

})();
