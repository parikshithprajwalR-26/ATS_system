/**
 * User Profile Controller for Candidate and Recruiter
 * Provides fully interactive profile viewing, editing, and role switching
 * persisted to PostgreSQL via /api/v1/auth/profile.
 */

(function () {
    let currentProfile = null;
    let isEditing = false;

    /**
     * Helper to show non-blocking feedback toast
     */
    function showProfileToast(message, type = 'success') {
        let container = document.getElementById('profile-toast-container');
        if (!container) {
            container = document.createElement('div');
            container.id = 'profile-toast-container';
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
        }, 3500);
    }

    /**
     * Resolves the active user email strictly from localStorage (no fake fallback account)
     */
    function getActiveEmail() {
        try {
            const raw = localStorage.getItem('ats_auth_user');
            if (raw) {
                const u = JSON.parse(raw);
                if (u && u.email) return u.email.trim().toLowerCase();
            }
        } catch (_) {}
        return '';
    }

    /**
     * Persists the latest server profile into localStorage (preserving auth token)
     * and updates navbar/drawer/open modal immediately.
     */
    function syncUserProfileCache(profile) {
        if (!profile) return;
        try {
            const authRaw = localStorage.getItem('ats_auth_user');
            const authObj = authRaw ? JSON.parse(authRaw) : {};
            const merged = { ...authObj, ...profile };
            if (authObj && authObj.token) merged.token = authObj.token;
            localStorage.setItem('ats_auth_user', JSON.stringify(merged));
        } catch (_) {}
        syncNavbarAndDrawer(profile);
        if (document.getElementById('userProfileModal')) {
            renderProfile(profile);
        }
    }
    window.syncUserProfileCache = syncUserProfileCache;
    window.showProfileToast = showProfileToast;

    /**
     * Ensures the profile modal exists in DOM as a direct child of <body>
     */
    function ensureProfileModalInDOM() {
        let modalEl = document.getElementById('userProfileModal');
        if (modalEl) return modalEl;

        const modalDiv = document.createElement('div');
        modalDiv.className = 'modal fade';
        modalDiv.id = 'userProfileModal';
        modalDiv.tabIndex = -1;
        modalDiv.setAttribute('aria-labelledby', 'userProfileModalLabel');
        modalDiv.setAttribute('aria-hidden', 'true');

        modalDiv.innerHTML = `
            <div class="modal-dialog modal-dialog-centered modal-lg modal-dialog-scrollable">
                <div class="modal-content border-0 shadow-lg">
                    <!-- Modal Header / User Banner -->
                    <div class="modal-header border-bottom px-4 py-3 bg-card position-relative overflow-hidden">
                        <div class="d-flex align-items-center gap-3 w-100 flex-wrap">
                            <div class="avatar-circle fs-4" id="pm-avatar" style="width: 54px; height: 54px;">U</div>
                            <div class="flex-grow-1 overflow-hidden">
                                <div class="d-flex align-items-center gap-2 flex-wrap">
                                    <h4 class="modal-title fw-bold text-dark mb-0 text-truncate" id="pm-name">User Name</h4>
                                    <!-- Role Tag Badge -->
                                    <span class="badge px-3 py-1 rounded-pill fw-bold" id="pm-role-tag">
                                        <i class="fa-solid fa-user me-1"></i> Role
                                    </span>
                                    <span class="badge bg-card text-secondary border small d-none d-sm-inline">
                                        <i class="fa-solid fa-circle-check text-success me-1"></i> Verified
                                    </span>
                                </div>
                                <div class="text-secondary small mt-1 d-flex align-items-center gap-3 flex-wrap">
                                    <span id="pm-email"><i class="fa-solid fa-envelope me-1"></i>email@example.com</span>
                                    <span id="pm-created-at" class="d-none d-md-inline"><i class="fa-solid fa-calendar me-1"></i>Member</span>
                                </div>
                            </div>
                            <div class="d-flex align-items-center gap-2">
                                <button type="button" class="btn btn-sm btn-outline-primary rounded-pill px-3" id="pm-btn-toggle-edit">
                                    <i class="fa-solid fa-pen-to-square me-1"></i> Edit Profile
                                </button>
                                <button type="button" class="btn-close ms-1" data-bs-dismiss="modal" aria-label="Close"></button>
                            </div>
                        </div>
                    </div>

                    <!-- Modal Body: View Mode & Edit Mode -->
                    <div class="modal-body p-4 bg-card">
                        <!-- VIEW MODE -->
                        <div id="pm-view-mode">
                            <!-- Headline & Quick Overview Card -->
                            <div class="p-3 border rounded-3 bg-card-subtle mb-3">
                                <h5 class="fw-bold text-dark mb-2" id="pm-view-headline">Professional Headline</h5>
                                <div class="d-flex align-items-center gap-3 flex-wrap small text-secondary">
                                    <span id="pm-view-company"><i class="fa-solid fa-building me-1 text-primary-blue"></i> Company</span>
                                    <span id="pm-view-location"><i class="fa-solid fa-location-dot me-1 text-danger"></i> Location</span>
                                    <span id="pm-view-phone"><i class="fa-solid fa-phone me-1 text-success"></i> Phone</span>
                                    <span id="pm-view-exp"><i class="fa-solid fa-briefcase me-1 text-warning"></i> Experience</span>
                                </div>
                            </div>

                            <!-- Bio / Summary Card -->
                            <div class="p-3 border rounded-3 bg-card mb-3">
                                <h6 class="fw-bold mb-2 text-dark d-flex align-items-center gap-2">
                                    <i class="fa-solid fa-quote-left text-primary-blue"></i>
                                    <span>About & Professional Summary</span>
                                </h6>
                                <p class="small text-secondary mb-0" id="pm-view-bio" style="white-space: pre-wrap; line-height: 1.6;">
                                    No summary recorded yet.
                                </p>
                            </div>

                            <!-- Skills Tag Cloud Card -->
                            <div class="p-3 border rounded-3 bg-card mb-3">
                                <div class="d-flex justify-content-between align-items-center mb-2">
                                    <h6 class="fw-bold text-dark mb-0 d-flex align-items-center gap-2">
                                        <i class="fa-solid fa-bolt text-warning"></i>
                                        <span id="pm-skills-heading">Core Skills & Specializations</span>
                                    </h6>
                                    <span class="badge bg-secondary rounded-pill" id="pm-skills-count">0 skills</span>
                                </div>
                                <div class="d-flex flex-wrap gap-1" id="pm-view-skills-container">
                                    <!-- Injected dynamically -->
                                </div>
                            </div>

                            <!-- External Links & Portal Actions Card -->
                            <div class="row g-2 mb-2">
                                <div class="col-md-6">
                                    <div class="p-3 border rounded-3 bg-card-subtle h-100 d-flex flex-column justify-content-between">
                                        <div>
                                            <span class="small text-secondary fw-semibold text-uppercase d-block mb-1">
                                                <i class="fa-solid fa-link me-1 text-primary-blue"></i> Professional Profiles
                                            </span>
                                            <div class="d-flex flex-column gap-2 mt-2">
                                                <a href="#" target="_blank" id="pm-link-linkedin" class="btn btn-sm btn-outline-primary rounded-pill text-truncate d-flex align-items-center gap-2">
                                                    <i class="fa-brands fa-linkedin"></i>
                                                    <span class="text-truncate">LinkedIn Profile</span>
                                                </a>
                                                <a href="#" target="_blank" id="pm-link-github" class="btn btn-sm btn-outline-secondary rounded-pill text-truncate d-flex align-items-center gap-2">
                                                    <i class="fa-brands fa-github"></i>
                                                    <span class="text-truncate" id="pm-github-text">GitHub / Portfolio</span>
                                                </a>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                                <div class="col-md-6">
                                    <div class="p-3 border rounded-3 bg-card-subtle h-100 d-flex flex-column justify-content-between">
                                        <div>
                                            <span class="small text-secondary fw-semibold text-uppercase d-block mb-1">
                                                <i class="fa-solid fa-right-left me-1 text-primary-blue"></i> Portal Access
                                            </span>
                                            <p class="small text-secondary mb-2" id="pm-portal-desc">
                                                Switch between Candidate and Recruiter views seamlessly.
                                            </p>
                                        </div>
                                        <a href="#" id="pm-portal-switch-btn" class="btn btn-sm btn-primary-gradient rounded-pill w-100 fw-bold">
                                            <i class="fa-solid fa-right-left me-1"></i> Switch Portal View
                                        </a>
                                    </div>
                                </div>
                            </div>
                        </div>

                        <!-- EDIT MODE FORM -->
                        <form id="pm-edit-form" class="d-none">
                            <div class="row g-3 mb-3">
                                <div class="col-md-6">
                                    <label class="form-label small fw-bold text-secondary">Full Name <span class="text-danger">*</span></label>
                                    <input type="text" id="pm-edit-name" class="form-control" required>
                                </div>
                                <div class="col-md-6">
                                    <label class="form-label small fw-bold text-secondary">Professional Headline / Role Title</label>
                                    <input type="text" id="pm-edit-headline" class="form-control" placeholder="e.g. Senior Machine Learning Engineer">
                                </div>
                            </div>

                            <div class="row g-3 mb-3">
                                <div class="col-md-6">
                                    <label class="form-label small fw-bold text-secondary">Company / Organization</label>
                                    <input type="text" id="pm-edit-company" class="form-control" placeholder="e.g. TechCorp, Open to Work">
                                </div>
                                <div class="col-md-6">
                                    <label class="form-label small fw-bold text-secondary">Location</label>
                                    <input type="text" id="pm-edit-location" class="form-control" placeholder="e.g. San Francisco, CA (Remote)">
                                </div>
                            </div>

                            <div class="row g-3 mb-3">
                                <div class="col-md-6">
                                    <label class="form-label small fw-bold text-secondary">Phone Number</label>
                                    <input type="text" id="pm-edit-phone" class="form-control" placeholder="e.g. +1 (415) 555-0123">
                                </div>
                                <div class="col-md-6">
                                    <label class="form-label small fw-bold text-secondary">Years of Experience</label>
                                    <input type="number" step="0.5" min="0" max="40" id="pm-edit-exp" class="form-control" placeholder="e.g. 6.5">
                                </div>
                            </div>

                            <div class="mb-3">
                                <label class="form-label small fw-bold text-secondary">About / Professional Bio</label>
                                <textarea id="pm-edit-bio" class="form-control" rows="3" placeholder="Briefly describe your background, technical focus, and accomplishments..."></textarea>
                            </div>

                            <div class="mb-3">
                                <label class="form-label small fw-bold text-secondary">Skills & Domains (Comma Separated)</label>
                                <input type="text" id="pm-edit-skills" class="form-control" placeholder="Python, FastAPI, Docker, Kubernetes, AWS, PyTorch">
                                <small class="text-secondary" style="font-size: 0.72rem;">Separate individual skills with commas. These will be parsed into interactive skill badges.</small>
                            </div>

                            <div class="row g-3 mb-3">
                                <div class="col-md-6">
                                    <label class="form-label small fw-bold text-secondary">LinkedIn Profile URL</label>
                                    <input type="url" id="pm-edit-linkedin" class="form-control" placeholder="https://linkedin.com/in/username">
                                </div>
                                <div class="col-md-6">
                                    <label class="form-label small fw-bold text-secondary">GitHub / Portfolio URL</label>
                                    <input type="url" id="pm-edit-github" class="form-control" placeholder="https://github.com/username">
                                </div>
                            </div>

                            <div class="d-flex justify-content-end gap-2 pt-2 border-top">
                                <button type="button" class="btn btn-outline-secondary btn-sm rounded-pill px-3" id="pm-btn-cancel-edit">Cancel</button>
                                <button type="submit" class="btn btn-primary-gradient btn-sm rounded-pill px-4 fw-bold" id="pm-btn-save-edit">
                                    <i class="fa-solid fa-save me-1"></i> Save Changes
                                </button>
                            </div>
                        </form>
                    </div>

                    <!-- Footer -->
                    <div class="modal-footer border-top px-4 py-2 d-flex justify-content-between align-items-center bg-card">
                        <button type="button" class="btn btn-outline-danger btn-sm rounded-pill px-3" id="pm-btn-logout">
                            <i class="fa-solid fa-arrow-right-from-bracket me-1"></i> Sign Out
                        </button>
                        <button type="button" class="btn btn-secondary btn-sm rounded-pill px-4" data-bs-dismiss="modal">Close</button>
                    </div>
                </div>
            </div>
        `;

        document.body.appendChild(modalDiv);

        // Bind Edit Toggle
        const toggleBtn = modalDiv.querySelector('#pm-btn-toggle-edit');
        if (toggleBtn) {
            toggleBtn.onclick = () => toggleEditMode();
        }
        const cancelBtn = modalDiv.querySelector('#pm-btn-cancel-edit');
        if (cancelBtn) {
            cancelBtn.onclick = () => toggleEditMode(false);
        }

        // Bind Save Submit
        const editForm = modalDiv.querySelector('#pm-edit-form');
        if (editForm) {
            editForm.onsubmit = (e) => saveUserProfile(e);
        }

        // Bind Logout
        const logoutBtn = modalDiv.querySelector('#pm-btn-logout');
        if (logoutBtn) {
            logoutBtn.onclick = () => {
                if (typeof window.logoutUser === 'function') {
                    window.logoutUser();
                } else {
                    localStorage.removeItem('ats_auth_user');
                    sessionStorage.clear();
                    window.location.href = 'login.html';
                }
            };
        }

        return modalDiv;
    }

    /**
     * Toggles between view mode and edit mode in the profile modal
     */
    function toggleEditMode(forceEdit = null) {
        isEditing = forceEdit !== null ? forceEdit : !isEditing;
        const viewMode = document.getElementById('pm-view-mode');
        const editForm = document.getElementById('pm-edit-form');
        const toggleBtn = document.getElementById('pm-btn-toggle-edit');

        if (viewMode && editForm) {
            if (isEditing) {
                viewMode.classList.add('d-none');
                editForm.classList.remove('d-none');
                if (toggleBtn) toggleBtn.innerHTML = '<i class="fa-solid fa-eye me-1"></i> View Profile';
                populateEditInputs(currentProfile);
            } else {
                viewMode.classList.remove('d-none');
                editForm.classList.add('d-none');
                if (toggleBtn) toggleBtn.innerHTML = '<i class="fa-solid fa-pen-to-square me-1"></i> Edit Profile';
            }
        }
    }

    /**
     * Populates edit inputs from profile data
     */
    function populateEditInputs(profile) {
        if (!profile) return;
        setVal('pm-edit-name', profile.name || '');
        setVal('pm-edit-headline', profile.headline || '');
        setVal('pm-edit-company', profile.company || '');
        setVal('pm-edit-location', profile.location || '');
        setVal('pm-edit-phone', profile.phone || '');
        setVal('pm-edit-exp', profile.experience_years !== undefined ? profile.experience_years : '');
        setVal('pm-edit-bio', profile.bio || '');
        setVal('pm-edit-skills', (profile.skills || []).join(', '));
        setVal('pm-edit-linkedin', profile.linkedin_url || '');
        setVal('pm-edit-github', profile.github_url || '');
    }

    function setVal(id, val) {
        const el = document.getElementById(id);
        if (el) el.value = val;
    }

    /**
     * Renders user profile data into the modal View Mode
     */
    function renderProfile(profile) {
        if (!profile) return;
        currentProfile = profile;

        const isCandidate = (profile.role || '').toLowerCase() === 'candidate';
        const roleText = isCandidate ? 'Candidate' : 'Recruiter';
        const roleIcon = isCandidate ? 'fa-user-graduate' : 'fa-user-tie';
        const roleClass = isCandidate ? 'role-tag-candidate' : 'role-tag-recruiter';
        const initial = (profile.name || profile.email || 'U').charAt(0).toUpperCase();

        // 1. Header & Role Tag
        const avatarEl = document.getElementById('pm-avatar');
        if (avatarEl) {
            avatarEl.innerText = initial;
            avatarEl.style.background = isCandidate 
                ? 'linear-gradient(135deg, #10b981, #059669)' 
                : 'linear-gradient(135deg, #1d68e5, #8b5cf6)';
        }

        const nameEl = document.getElementById('pm-name');
        if (nameEl) nameEl.innerText = profile.name || 'User';

        const roleTag = document.getElementById('pm-role-tag');
        if (roleTag) {
            roleTag.className = `badge px-3 py-1 rounded-pill fw-bold ${roleClass}`;
            roleTag.innerHTML = `<i class="fa-solid ${roleIcon} me-1"></i> ${roleText}`;
        }

        const emailEl = document.getElementById('pm-email');
        if (emailEl) emailEl.innerHTML = `<i class="fa-solid fa-envelope me-1"></i> ${escapeHtml(profile.email || '')}`;

        const createdAtEl = document.getElementById('pm-created-at');
        if (createdAtEl && profile.created_at) {
            try {
                const dt = new Date(profile.created_at);
                createdAtEl.innerHTML = `<i class="fa-solid fa-calendar me-1"></i> Member since ${dt.toLocaleDateString(undefined, { month: 'short', year: 'numeric' })}`;
            } catch (_) {}
        }

        // 2. Headline & Overview (display real logged-in user data; never fake placeholders)
        const headlineEl = document.getElementById('pm-view-headline');
        if (headlineEl) {
            headlineEl.innerText = profile.headline || 'No headline set';
        }

        const companyEl = document.getElementById('pm-view-company');
        if (companyEl) {
            companyEl.innerHTML = `<i class="fa-solid fa-building me-1 text-primary-blue"></i> ${escapeHtml(profile.company || 'Not set')}`;
        }

        const locEl = document.getElementById('pm-view-location');
        if (locEl) {
            locEl.innerHTML = `<i class="fa-solid fa-location-dot me-1 text-danger"></i> ${escapeHtml(profile.location || 'Not set')}`;
        }

        const phoneEl = document.getElementById('pm-view-phone');
        if (phoneEl) {
            phoneEl.innerHTML = `<i class="fa-solid fa-phone me-1 text-success"></i> ${escapeHtml(profile.phone || 'Not set')}`;
        }

        const expEl = document.getElementById('pm-view-exp');
        if (expEl) {
            const yrs = profile.experience_years != null ? profile.experience_years : 0;
            expEl.innerHTML = `<i class="fa-solid fa-briefcase me-1 text-warning"></i> ${yrs} Years Experience`;
        }

        // 3. Bio / Summary
        const bioEl = document.getElementById('pm-view-bio');
        if (bioEl) {
            bioEl.innerText = profile.bio || 'No summary recorded yet. Click "Edit Profile" or upload a resume matching your name to populate it.';
        }

        // 4. Skills Tag Cloud
        const skillsHeading = document.getElementById('pm-skills-heading');
        if (skillsHeading) {
            skillsHeading.innerText = isCandidate ? 'Core Skills & Technical Competencies' : 'Recruiting Focus & Talent Specializations';
        }

        const skillsContainer = document.getElementById('pm-view-skills-container');
        const skillsCount = document.getElementById('pm-skills-count');
        const skillsList = Array.isArray(profile.skills) ? profile.skills : [];

        if (skillsCount) skillsCount.innerText = `${skillsList.length} skills`;
        if (skillsContainer) {
            skillsContainer.innerHTML = skillsList.length
                ? skillsList.map(skill => `
                    <span class="badge ${isCandidate ? 'bg-success-subtle text-success border border-success-subtle' : 'bg-primary-subtle text-primary border border-primary-subtle'} py-1 px-2 fw-semibold">
                        ${escapeHtml(skill)}
                    </span>
                `).join('')
                : '<span class="small text-secondary">No skills added yet. Upload a matching resume or click Edit Profile.</span>';
        }

        // 5. Links
        const linkLinkedin = document.getElementById('pm-link-linkedin');
        if (linkLinkedin) {
            linkLinkedin.href = profile.linkedin_url || '#';
            if (!profile.linkedin_url) linkLinkedin.onclick = (e) => { e.preventDefault(); toggleEditMode(true); };
            else linkLinkedin.onclick = null;
        }

        const linkGithub = document.getElementById('pm-link-github');
        const githubText = document.getElementById('pm-github-text');
        if (linkGithub) {
            linkGithub.href = profile.github_url || '#';
            if (githubText) githubText.innerText = isCandidate ? 'GitHub Profile' : 'Company Careers Portal';
            if (!profile.github_url) linkGithub.onclick = (e) => { e.preventDefault(); toggleEditMode(true); };
            else linkGithub.onclick = null;
        }

        // 6. Portal Switch Button
        const switchBtn = document.getElementById('pm-portal-switch-btn');
        const portalDesc = document.getElementById('pm-portal-desc');
        if (switchBtn && portalDesc) {
            if (isCandidate) {
                switchBtn.href = 'index.html';
                switchBtn.innerHTML = '<i class="fa-solid fa-briefcase me-1"></i> Open Recruiter Command Center';
                portalDesc.innerText = 'Switch to Recruiter Command Center to evaluate candidates, match jobs, and inspect screening breakdown.';
            } else {
                switchBtn.href = 'candidate.html';
                switchBtn.innerHTML = '<i class="fa-solid fa-graduation-cap me-1"></i> Open Candidate Portal';
                portalDesc.innerText = 'Switch to Candidate Portal to check resume match score, review skill gaps, and track applications.';
            }
        }
    }

    /**
     * Saves updated user profile via API and syncs local storage
     */
    async function saveUserProfile(e) {
        if (e && e.preventDefault) e.preventDefault();
        const email = getActiveEmail();

        const skillsRaw = document.getElementById('pm-edit-skills')?.value || '';
        const skillsList = skillsRaw.split(',').map(s => s.trim()).filter(Boolean);
        const expRaw = (document.getElementById('pm-edit-exp')?.value ?? '').trim();
        const expParsed = expRaw === '' ? null : parseFloat(expRaw);
        const nameVal = (document.getElementById('pm-edit-name')?.value || '').trim();
        if (!nameVal) {
            showProfileToast('Full Name cannot be empty.', 'danger');
            return;
        }

        const payload = {
            name: nameVal,
            headline: (document.getElementById('pm-edit-headline')?.value || '').trim(),
            company: (document.getElementById('pm-edit-company')?.value || '').trim(),
            location: (document.getElementById('pm-edit-location')?.value || '').trim(),
            phone: (document.getElementById('pm-edit-phone')?.value || '').trim(),
            experience_years: Number.isFinite(expParsed) ? expParsed : null,
            bio: (document.getElementById('pm-edit-bio')?.value || '').trim(),
            skills: skillsList,
            linkedin_url: (document.getElementById('pm-edit-linkedin')?.value || '').trim(),
            github_url: (document.getElementById('pm-edit-github')?.value || '').trim()
        };

        const saveBtn = document.getElementById('pm-btn-save-edit');
        if (saveBtn) {
            saveBtn.disabled = true;
            saveBtn.innerHTML = '<div class="spinner-border spinner-border-sm me-1" role="status"></div> Saving...';
        }

        try {
            const res = await authFetch('/api/v1/auth/profile', {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });

            if (res.ok) {
                const data = await res.json();
                const updated = data.profile;

                syncUserProfileCache(updated);
                toggleEditMode(false);
                showProfileToast('Profile updated successfully!', 'success');
            } else {
                const errData = await res.json().catch(() => ({}));
                showProfileToast(errData.detail || 'Failed to save profile changes.', 'danger');
            }
        } catch (err) {
            showProfileToast('Error saving profile: ' + err.message, 'danger');
        } finally {
            if (saveBtn) {
                saveBtn.disabled = false;
                saveBtn.innerHTML = '<i class="fa-solid fa-save me-1"></i> Save Changes';
            }
        }
    }

    /**
     * Updates navbar badge and drawer in real-time
     */
    function syncNavbarAndDrawer(profile) {
        if (!profile) return;
        const initial = (profile.name || profile.email || 'U').charAt(0).toUpperCase();

        const navAvatar = document.getElementById('nav-user-avatar');
        if (navAvatar) navAvatar.innerText = initial;

        const navName = document.getElementById('nav-user-name');
        if (navName) navName.innerText = profile.name || profile.email.split('@')[0];

        const drawerAvatar = document.getElementById('drawer-user-avatar');
        if (drawerAvatar) drawerAvatar.innerText = initial;

        const drawerName = document.getElementById('drawer-user-name');
        if (drawerName) drawerName.innerText = profile.name || 'User';

        const drawerEmail = document.getElementById('drawer-user-email');
        if (drawerEmail) drawerEmail.innerText = profile.email || '';
    }

    /**
     * Opens the User Profile Modal for candidate or recruiter
     */
    window.openUserProfileModal = async function (options = {}) {
        const modalEl = ensureProfileModalInDOM();
        if (!modalEl) return;

        const email = options.email || getActiveEmail();
        isEditing = false;
        toggleEditMode(false);

        // Show modal immediately
        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
        modal.show();

        // 1. Render immediate fallback from local auth session
        try {
            const raw = localStorage.getItem('ats_auth_user');
            if (raw) {
                const u = JSON.parse(raw);
                if (u) renderProfile(u);
            }
        } catch (_) {}

        // 2. Fetch live rich profile from API (always source of truth for logged-in user)
        try {
            const res = await authFetch('/api/v1/auth/profile');
            if (res.ok) {
                const data = await res.json();
                syncUserProfileCache(data.profile);
            } else {
                const errData = await res.json().catch(() => ({}));
                showProfileToast(errData.detail || `Could not load profile (HTTP ${res.status}).`, 'danger');
            }
        } catch (err) {
            console.warn('Could not load live profile from API, using cached:', err);
            showProfileToast('Could not reach server to refresh profile.', 'danger');
        }
    };

    /**
     * Document-level event delegation for all profile triggers
     */
    document.addEventListener('DOMContentLoaded', () => {
        // 1. Style nav-user-badge as interactive pointer
        const navBadge = document.getElementById('nav-user-badge');
        if (navBadge) {
            navBadge.style.cursor = 'pointer';
            navBadge.setAttribute('title', 'Click to view & edit your profile');
            navBadge.onclick = (e) => {
                e.preventDefault();
                e.stopPropagation();
                window.openUserProfileModal();
            };
        }

        // 2. Drawer profile icon
        const sidebarIconBtn = document.getElementById('sidebar-profile-icon-btn');
        if (sidebarIconBtn) {
            sidebarIconBtn.onclick = (e) => {
                e.preventDefault();
                e.stopPropagation();
                window.openUserProfileModal();
            };
        }

        // 3. Drawer user card
        const drawerCard = document.querySelector('.drawer-user-card');
        if (drawerCard) {
            drawerCard.style.cursor = 'pointer';
            drawerCard.setAttribute('title', 'Click to view & edit your profile');
            drawerCard.onclick = (e) => {
                e.preventDefault();
                e.stopPropagation();
                window.openUserProfileModal();
            };
        }

        // 4. Delegated triggers
        document.addEventListener('click', (e) => {
            const trigger = e.target.closest('#nav-user-badge, #sidebar-profile-icon-btn, .drawer-user-card, .open-profile-trigger');
            if (trigger) {
                e.preventDefault();
                window.openUserProfileModal();
            }
        });
    });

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
