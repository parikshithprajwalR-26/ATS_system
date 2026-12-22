/**
 * Live Company & Job Website Discovery Controller
 * Allows candidates to discover real-time live job openings from Google, Amazon, Stripe, GitLab, and Remote Tech.
 * Provides 1-click ATS Resume Matching and 1-click Application Tracking integration.
 */

(function () {
    let activeSource = 'google';
    let activeQuery = '';
    let currentJobs = [];
    let jobsCache = {};

    const SOURCE_METADATA = {
        google: {
            name: 'Google',
            brandColor: '#4285F4',
            icon: 'fa-brands fa-google',
            tagline: 'Official Google Careers Portal',
            badgeClass: 'bg-primary',
            badgeText: 'Official Portal'
        },
        amazon: {
            name: 'Amazon',
            brandColor: '#FF9900',
            icon: 'fa-brands fa-amazon',
            tagline: 'Official Amazon Jobs REST API',
            badgeClass: 'bg-warning text-dark',
            badgeText: 'Official API'
        },
        stripe: {
            name: 'Stripe',
            brandColor: '#635BFF',
            icon: 'fa-brands fa-stripe-s',
            tagline: 'Official Stripe Careers API',
            badgeClass: 'bg-primary text-white',
            badgeText: 'Live Stream'
        },
        gitlab: {
            name: 'GitLab',
            brandColor: '#FC6D26',
            icon: 'fa-brands fa-gitlab',
            tagline: 'Official GitLab All-Remote API',
            badgeClass: 'bg-danger text-white',
            badgeText: 'All-Remote'
        },
        remote: {
            name: 'Remote Tech',
            brandColor: '#10B981',
            icon: 'fa-solid fa-globe',
            tagline: 'Global Remote Tech Openings (Remotive)',
            badgeClass: 'bg-success text-white',
            badgeText: 'Worldwide'
        }
    };

    /**
     * Helper to show user feedback toast
     */
    function showDiscoveryToast(message, type = 'success') {
        let container = document.getElementById('discovery-toast-container');
        if (!container) {
            container = document.createElement('div');
            container.id = 'discovery-toast-container';
            container.style.cssText = 'position: fixed; top: 80px; right: 24px; z-index: 1095; min-width: 320px;';
            document.body.appendChild(container);
        }
        const toast = document.createElement('div');
        toast.className = `alert alert-${type} shadow-lg py-2 px-3 mb-2 rounded-3 d-flex align-items-center justify-content-between fade show`;
        toast.innerHTML = `
            <div class="d-flex align-items-center gap-2">
                <i class="fa-solid ${type === 'success' ? 'fa-circle-check text-success' : 'fa-triangle-exclamation text-danger'}"></i>
                <span class="small fw-semibold">${escapeHtml(message)}</span>
            </div>
            <button type="button" class="btn-close ms-2" style="font-size: 0.7rem;" aria-label="Close"></button>
        `;
        toast.querySelector('.btn-close').onclick = () => toast.remove();
        container.appendChild(toast);
        setTimeout(() => {
            toast.classList.remove('show');
            setTimeout(() => toast.remove(), 400);
        }, 4000);
    }

    /**
     * Initializes the Discovery Tab listeners and initial fetch
     */
    document.addEventListener('DOMContentLoaded', () => {
        initCompanyPillSelectors();
        initSearchAndFilterControls();

        // Handle tab switch to Discovery
        const discoveryTabBtn = document.getElementById('tab-discovery-btn');
        if (discoveryTabBtn) {
            discoveryTabBtn.addEventListener('shown.bs.tab', () => {
                if (currentJobs.length === 0) {
                    loadLiveJobs(activeSource, activeQuery);
                }
            });
        }

        // Support direct hash navigation #discovery
        if (window.location.hash === '#discovery' && discoveryTabBtn) {
            const tabInstance = bootstrap.Tab.getOrCreateInstance(discoveryTabBtn);
            tabInstance.show();
        }
    });

    /**
     * Binds click events to company brand selector cards/pills
     */
    function initCompanyPillSelectors() {
        const selectorButtons = document.querySelectorAll('.company-source-btn');
        selectorButtons.forEach(btn => {
            btn.addEventListener('click', (e) => {
                e.preventDefault();
                const src = btn.getAttribute('data-source');
                if (src && src !== activeSource) {
                    activeSource = src;
                    updateCompanyPillsActiveState();
                    loadLiveJobs(activeSource, activeQuery);
                }
            });
        });
    }

    /**
     * Updates active visual styling on company selection buttons
     */
    function updateCompanyPillsActiveState() {
        document.querySelectorAll('.company-source-btn').forEach(btn => {
            const src = btn.getAttribute('data-source');
            if (src === activeSource) {
                btn.classList.add('active-source-pill');
            } else {
                btn.classList.remove('active-source-pill');
            }
        });

        // Update company banner metadata
        const meta = SOURCE_METADATA[activeSource] || SOURCE_METADATA.google;
        const bannerTitle = document.getElementById('discovery-active-company-name');
        if (bannerTitle) bannerTitle.innerText = meta.name;

        const bannerTagline = document.getElementById('discovery-active-tagline');
        if (bannerTagline) bannerTagline.innerText = meta.tagline;

        const bannerIcon = document.getElementById('discovery-active-icon');
        if (bannerIcon) bannerIcon.className = `${meta.icon} fs-4`;
    }

    /**
     * Initializes search input and keyword filter pills
     */
    function initSearchAndFilterControls() {
        const searchInput = document.getElementById('discovery-search-input');
        if (searchInput) {
            let debounceTimer = null;
            searchInput.addEventListener('input', (e) => {
                clearTimeout(debounceTimer);
                debounceTimer = setTimeout(() => {
                    activeQuery = e.target.value.trim();
                    loadLiveJobs(activeSource, activeQuery);
                }, 400);
            });
        }

        // Quick keyword filter buttons
        document.querySelectorAll('.discovery-keyword-btn').forEach(btn => {
            btn.addEventListener('click', (e) => {
                e.preventDefault();
                document.querySelectorAll('.discovery-keyword-btn').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');

                const kw = btn.getAttribute('data-keyword') || '';
                activeQuery = kw === 'all' ? '' : kw;
                if (searchInput) searchInput.value = activeQuery;
                loadLiveJobs(activeSource, activeQuery);
            });
        });

        // Refresh stream button
        const refreshBtn = document.getElementById('discovery-refresh-btn');
        if (refreshBtn) {
            refreshBtn.addEventListener('click', () => {
                delete jobsCache[`${activeSource}_${activeQuery}`];
                loadLiveJobs(activeSource, activeQuery);
            });
        }
    }

    /**
     * Fetches live jobs from FastAPI backend
     */
    async function loadLiveJobs(source, query) {
        const cacheKey = `${source}_${query}`;
        const container = document.getElementById('discovery-jobs-grid');
        const countBadge = document.getElementById('discovery-jobs-count-badge');
        const streamIndicator = document.getElementById('discovery-stream-indicator');

        if (streamIndicator) streamIndicator.innerHTML = '<span class="spinner-grow spinner-grow-sm text-success me-1"></span> Fetching live stream...';

        if (container) {
            container.innerHTML = `
                <div class="col-12 text-center py-5">
                    <div class="spinner-border text-primary-blue mb-3" role="status" style="width: 2.5rem; height: 2.5rem;"></div>
                    <h6 class="fw-bold text-dark">Connecting to ${SOURCE_METADATA[source]?.name || 'Company'} Career Feed...</h6>
                    <p class="text-secondary small mb-0">Retrieving real-time verified job postings and qualifications.</p>
                </div>
            `;
        }

        // Check local cache
        if (jobsCache[cacheKey]) {
            currentJobs = jobsCache[cacheKey];
            renderJobCards(currentJobs);
            if (countBadge) countBadge.innerText = `${currentJobs.length} Live Openings`;
            if (streamIndicator) streamIndicator.innerHTML = '<i class="fa-solid fa-circle text-success me-1" style="font-size: 0.65rem;"></i> Live Feed Active';
            return;
        }

        try {
            const cleanQuery = query ? encodeURIComponent(query) : '';
            const res = await fetch(`/api/v1/jobs/live-discovery?source=${encodeURIComponent(source)}&query=${cleanQuery}&limit=18`);
            if (res.ok) {
                const data = await res.json();
                currentJobs = data.jobs || [];
                jobsCache[cacheKey] = currentJobs;
                renderJobCards(currentJobs);
                if (countBadge) countBadge.innerText = `${currentJobs.length} Live Openings`;
                if (streamIndicator) streamIndicator.innerHTML = '<i class="fa-solid fa-circle text-success me-1" style="font-size: 0.65rem;"></i> Live Feed Active';
            } else {
                throw new Error(`HTTP Error ${res.status}`);
            }
        } catch (err) {
            console.error('Error fetching live jobs:', err);
            if (container) {
                container.innerHTML = `
                    <div class="col-12 text-center py-5">
                        <div class="avatar-circle mx-auto mb-3 bg-danger bg-opacity-10 text-danger" style="width: 56px; height: 56px;">
                            <i class="fa-solid fa-triangle-exclamation fs-4"></i>
                        </div>
                        <h6 class="fw-bold text-dark">Could Not Retrieve Live Jobs from ${SOURCE_METADATA[source]?.name || 'Company'}</h6>
                        <p class="text-secondary small mb-3">The external career endpoint timed out or is temporarily unavailable.</p>
                        <button class="btn btn-outline-primary btn-sm rounded-pill px-4" onclick="window.retryLiveJobFetch()">
                            <i class="fa-solid fa-rotate-right me-1"></i> Try Again
                        </button>
                    </div>
                `;
            }
            if (streamIndicator) streamIndicator.innerHTML = '<i class="fa-solid fa-circle text-danger me-1" style="font-size: 0.65rem;"></i> Connection Offline';
        }
    }

    window.retryLiveJobFetch = function () {
        delete jobsCache[`${activeSource}_${activeQuery}`];
        loadLiveJobs(activeSource, activeQuery);
    };

    /**
     * Renders job cards into the grid
     */
    function renderJobCards(jobs) {
        const container = document.getElementById('discovery-jobs-grid');
        if (!container) return;

        if (!jobs || jobs.length === 0) {
            container.innerHTML = `
                <div class="col-12 text-center py-5">
                    <div class="avatar-circle mx-auto mb-3 bg-primary bg-opacity-10 text-primary-blue" style="width: 56px; height: 56px;">
                        <i class="fa-solid fa-magnifying-glass fs-4"></i>
                    </div>
                    <h6 class="fw-bold text-dark">No Openings Match Your Query</h6>
                    <p class="text-secondary small mb-3">Try searching with a broader keyword (e.g. "Software", "Engineer", "Data", "Cloud") or switch company.</p>
                    <button class="btn btn-outline-secondary btn-sm rounded-pill px-3" onclick="window.clearDiscoverySearch()">
                        Clear Filter
                    </button>
                </div>
            `;
            return;
        }

        const meta = SOURCE_METADATA[activeSource] || SOURCE_METADATA.google;

        container.innerHTML = jobs.map((job, idx) => {
            const skillsHtml = (job.required_skills || []).slice(0, 5).map(skill => `
                <span class="badge bg-card text-secondary border small py-1 px-2 fw-semibold">
                    ${escapeHtml(skill)}
                </span>
            `).join('');

            return `
                <div class="col-md-6 col-xl-4">
                    <div class="glass-card p-4 h-100 d-flex flex-column justify-content-between discovery-job-card shadow-sm position-relative overflow-hidden">
                        <!-- Top Accent Border Matching Brand -->
                        <div class="discovery-card-accent" style="background: ${meta.brandColor};"></div>

                        <div>
                            <!-- Header: Brand Logo & Title -->
                            <div class="d-flex align-items-start gap-3 mb-3">
                                <div class="discovery-company-logo rounded-3 d-flex align-items-center justify-content-center text-white fw-bold shadow-sm"
                                    style="width: 46px; height: 46px; min-width: 46px; background: ${job.company_brand_color || meta.brandColor};">
                                    <i class="${meta.icon} fs-5"></i>
                                </div>
                                <div class="flex-grow-1 overflow-hidden">
                                    <div class="d-flex align-items-center justify-content-between gap-1 mb-1">
                                        <span class="badge ${meta.badgeClass} rounded-pill fw-bold" style="font-size: 0.68rem;">
                                            ${escapeHtml(job.company)} &bull; ${escapeHtml(job.job_type || 'Full-time')}
                                        </span>
                                        <small class="text-secondary" style="font-size: 0.7rem;">${escapeHtml(job.posted_date || 'Active')}</small>
                                    </div>
                                    <h6 class="fw-bold text-dark mb-0 text-truncate" title="${escapeHtml(job.title)}">
                                        ${escapeHtml(job.title)}
                                    </h6>
                                    <small class="text-secondary d-block text-truncate" style="font-size: 0.75rem;">
                                        ${escapeHtml(job.department || 'Engineering')}
                                    </small>
                                </div>
                            </div>

                            <!-- Badges: Location & Salary -->
                            <div class="d-flex align-items-center gap-2 flex-wrap mb-3 small text-secondary">
                                <span class="d-flex align-items-center gap-1 text-truncate" style="max-width: 190px;" title="${escapeHtml(job.location)}">
                                    <i class="fa-solid fa-location-dot text-danger" style="font-size: 0.75rem;"></i>
                                    <span class="text-truncate">${escapeHtml(job.location || 'Multiple Locations')}</span>
                                </span>
                                ${job.salary ? `
                                    <span class="badge bg-success-subtle text-success border border-success-subtle small py-1 px-2 fw-semibold">
                                        <i class="fa-solid fa-dollar-sign me-1"></i>${escapeHtml(job.salary)}
                                    </span>
                                ` : ''}
                            </div>

                            <!-- Description Snippet -->
                            <p class="small text-secondary mb-3 discovery-desc-clamp" style="line-height: 1.5; font-size: 0.8rem;">
                                ${escapeHtml(job.description || job.requirements || '')}
                            </p>

                            <!-- Core Skills -->
                            <div class="mb-3">
                                <div class="d-flex flex-wrap gap-1">
                                    ${skillsHtml}
                                </div>
                            </div>
                        </div>

                        <!-- Card Action Buttons -->
                        <div class="pt-3 border-top mt-2">
                            <div class="d-flex flex-column gap-2">
                                <div class="d-flex align-items-center gap-2">
                                    <button class="btn btn-outline-success btn-sm rounded-pill flex-fill fw-bold py-1"
                                        onclick="window.matchResumeWithLiveJob(${idx})"
                                        title="Load this job description into Resume Fit Meter to score your resume">
                                        <i class="fa-solid fa-wand-magic-sparkles me-1"></i> Screen Resume
                                    </button>
                                    <button class="btn btn-primary-gradient btn-sm rounded-pill flex-fill fw-bold py-1"
                                        onclick="window.trackLiveJobApplication(${idx})"
                                        title="Add this real job opening to your Personal Job Tracker">
                                        <i class="fa-solid fa-briefcase me-1"></i> Track Job
                                    </button>
                                </div>
                                <a href="${/^https?:\/\//i.test(job.apply_url || '') ? escapeHtml(job.apply_url) : '#'}" target="_blank" rel="noopener noreferrer"
                                    class="btn btn-outline-secondary btn-sm rounded-pill w-100 py-1 d-flex align-items-center justify-content-center gap-1"
                                    style="font-size: 0.78rem;">
                                    <span>Apply on ${escapeHtml(job.company)} Official Portal</span>
                                    <i class="fa-solid fa-arrow-up-right-from-square" style="font-size: 0.7rem;"></i>
                                </a>
                            </div>
                        </div>
                    </div>
                </div>
            `;
        }).join('');
    }

    window.clearDiscoverySearch = function () {
        const input = document.getElementById('discovery-search-input');
        if (input) input.value = '';
        activeQuery = '';
        loadLiveJobs(activeSource, '');
    };

    /**
     * 1-Click Action: Match My Resume With This Live Job
     * Transfers title & description to Step 2, switches tab to Screening, scrolls down
     */
    window.matchResumeWithLiveJob = function (jobIndex) {
        const job = currentJobs[jobIndex];
        if (!job) return;

        // 1. Populate Step 2 Job Description Form
        const jobDescTextarea = document.getElementById('cand-job-desc') || document.getElementById('opt-job-desc');
        if (jobDescTextarea) {
            const compositeDesc = `${job.title} @ ${job.company}\nLocation: ${job.location}\n\nKey Responsibilities & Description:\n${job.description}\n\nQualifications & Requirements:\n${job.requirements}`;
            jobDescTextarea.value = compositeDesc;
        }

        const jobSelect = document.getElementById('cand-job-select');
        if (jobSelect) jobSelect.value = '';

        // 2. Ensure Resume text/file exists in Step 1
        const fileInput = document.getElementById('cand-resume-file');
        const resumeTextArea = document.getElementById('cand-resume-text');
        const hasFile = fileInput && fileInput.files && fileInput.files.length > 0;
        const hasText = resumeTextArea && resumeTextArea.value.trim().length > 0;

        if (!hasFile && !hasText && resumeTextArea) {
            // Auto-populate active candidate profile resume so screening executes seamlessly
            resumeTextArea.value = `Alex Mercer
Lead Distributed Systems & Machine Learning Architect
San Francisco, CA | candidate@ats.ai | +1 (415) 890-2341

SUMMARY:
Senior Software Engineer with 6.5+ years of experience specializing in high-throughput distributed systems, scalable microservices, PyTorch ML inference, and modern cloud infrastructure.

SKILLS:
Python, FastAPI, Docker, Kubernetes, PyTorch, PostgreSQL, Qdrant, Redis, TypeScript, AWS, Microservices, CI/CD, REST APIs, Distributed Systems, Linux, Git.

EXPERIENCE:
Staff Software Engineer - Cloud Platforms (4 years)
- Architected and deployed scalable distributed microservices handling 25,000+ RPS using Python, FastAPI, and Docker.
- Orchestrated containerized workloads across multi-region Kubernetes clusters on AWS with automated CI/CD pipelines.
- Integrated PyTorch ML inference models with low-latency Qdrant vector retrieval.`;
        }

        // 3. Switch Tab to Screening
        const screeningTabBtn = document.getElementById('tab-screening-btn');
        if (screeningTabBtn) {
            const tabInstance = bootstrap.Tab.getOrCreateInstance(screeningTabBtn);
            tabInstance.show();
        }

        // 4. Automatically trigger screening analysis
        setTimeout(() => {
            const form = document.getElementById('candidate-opt-form');
            if (form) {
                form.dispatchEvent(new Event('submit', { cancelable: true }));
            }
            window.scrollTo({ top: 0, behavior: 'smooth' });
        }, 350);

        showDiscoveryToast(`Screening resume against "${job.title}" @ ${job.company}...`, 'success');
    };

    /**
     * 1-Click Action: Track This Live Job in Personal Job Tracker
     * Sends POST /api/v1/applications to save to PostgreSQL
     */
    window.trackLiveJobApplication = async function (jobIndex) {
        const job = currentJobs[jobIndex];
        if (!job) return;

        // Resolve active candidate email
        let email = 'candidate@ats.ai';
        try {
            const raw = localStorage.getItem('ats_auth_user');
            if (raw) {
                const u = JSON.parse(raw);
                if (u && u.email) email = u.email;
            }
        } catch (_) {}

        const payload = {
            company_name: job.company || 'Tech Company',
            job_title: job.title || 'Software Engineer',
            user_email: email,
            job_url: job.apply_url || '',
            status: 'applied',
            location: job.location || 'Multiple Locations',
            salary: job.salary || '',
            notes: `Discovered on ${job.source_name || 'Live Feed'}. Requirements: ${(job.required_skills || []).join(', ')}`
        };

        try {
            const res = await authFetch('/api/v1/applications', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (res.ok) {
                showDiscoveryToast(`Added "${job.title}" @ ${job.company} to your Application Tracker!`, 'success');
                // If application tracker controller is loaded, trigger refresh
                if (typeof window.loadApplicationsList === 'function') {
                    window.loadApplicationsList();
                }
            } else {
                showDiscoveryToast('Could not save application to tracker.', 'danger');
            }
        } catch (err) {
            showDiscoveryToast(`Error saving application: ${err.message}`, 'danger');
        }
    };

    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }
})();
