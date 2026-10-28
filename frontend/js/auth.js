/**
 * Automated Resume Screening ATS - Authentication & Session Guard
 * Handles authentication state, route guarding, login/signup API calls, and navbar profile UI.
 */

const AUTH_STORAGE_KEY = 'ats_auth_user';
const API_AUTH_BASE = '/api/v1/auth';

// 1. Immediately evaluate route guard on script load (before DOM paint to prevent flicker)
(function enforceAuthGuard() {
    const rawPath = window.location.pathname || '';
    const pageName = rawPath.split('/').pop().toLowerCase();
    const currentPage = pageName ? pageName : 'index.html';
    const isLoginPage = currentPage === 'login.html';
    const user = getAuthUser();

    if (!user) {
        // If unauthenticated and not already on login.html, redirect immediately
        if (!isLoginPage) {
            sessionStorage.setItem('ats_redirect_after_login', window.location.href);
            window.location.replace('login.html');
        }
    } else {
        // If authenticated and visiting login.html, redirect to their home portal
        if (isLoginPage) {
            const redirectUrl = sessionStorage.getItem('ats_redirect_after_login');
            sessionStorage.removeItem('ats_redirect_after_login');
            if (redirectUrl && !redirectUrl.includes('login.html')) {
                window.location.replace(redirectUrl);
            } else if (user.role === 'candidate') {
                window.location.replace('candidate.html');
            } else {
                window.location.replace('index.html');
            }
        }
    }
})();

/**
 * Retrieves the currently logged-in user profile from localStorage
 */
function getAuthUser() {
    try {
        const raw = localStorage.getItem(AUTH_STORAGE_KEY);
        if (!raw) return null;
        return JSON.parse(raw);
    } catch (e) {
        localStorage.removeItem(AUTH_STORAGE_KEY);
        return null;
    }
}

/**
 * Persists user session in localStorage
 */
function setAuthUser(user) {
    if (!user) {
        localStorage.removeItem(AUTH_STORAGE_KEY);
    } else {
        localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(user));
    }
}

/**
 * Logs out the current user, clears tokens, and redirects to login.html
 */
function logoutUser() {
    localStorage.removeItem(AUTH_STORAGE_KEY);
    sessionStorage.clear();
    window.location.replace('login.html');
}

/**
 * Authenticates user via API (with offline demo fallback resilience)
 */
async function apiLogin(email, password) {
    const cleanEmail = (email || '').trim().toLowerCase();
    const cleanPass = (password || '').trim();

    if (!cleanEmail || !cleanPass) {
        throw new Error('Please enter both email and password.');
    }

    try {
        const res = await fetch(`${API_AUTH_BASE}/login`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: cleanEmail, password: cleanPass })
        });

        if (res.ok) {
            const data = await res.json();
            const sessionUser = {
                id: data.user.id,
                name: data.user.name,
                email: data.user.email,
                role: data.user.role,
                token: data.token
            };
            setAuthUser(sessionUser);
            return sessionUser;
        } else {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || 'Invalid email or password.');
        }
    } catch (fetchErr) {
        // Fallback demo authentication if backend is offline or starting up
        if (cleanEmail === 'recruiter@ats.ai' && cleanPass === 'recruiter123') {
            const demoRecruiter = {
                id: 1,
                name: 'Sarah Jenkins',
                email: 'recruiter@ats.ai',
                role: 'recruiter',
                token: 'demo_recruiter_token_ats'
            };
            setAuthUser(demoRecruiter);
            return demoRecruiter;
        } else if (cleanEmail === 'candidate@ats.ai' && cleanPass === 'candidate123') {
            const demoCandidate = {
                id: 2,
                name: 'Alex Mercer',
                email: 'candidate@ats.ai',
                role: 'candidate',
                token: 'demo_candidate_token_ats'
            };
            setAuthUser(demoCandidate);
            return demoCandidate;
        }
        throw fetchErr;
    }
}

/**
 * Registers new user via API (with offline fallback)
 */
async function apiSignUp(name, email, password, role) {
    const cleanName = (name || '').trim();
    const cleanEmail = (email || '').trim().toLowerCase();
    const cleanPass = (password || '').trim();
    const cleanRole = (role || 'recruiter').toLowerCase();

    if (!cleanName || !cleanEmail || !cleanPass) {
        throw new Error('Please fill in all required fields.');
    }
    if (cleanPass.length < 6) {
        throw new Error('Password must be at least 6 characters long.');
    }

    try {
        const res = await fetch(`${API_AUTH_BASE}/signup`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name: cleanName,
                email: cleanEmail,
                password: cleanPass,
                role: cleanRole
            })
        });

        if (res.ok) {
            const data = await res.json();
            const sessionUser = {
                id: data.user.id,
                name: data.user.name,
                email: data.user.email,
                role: data.user.role,
                token: data.token
            };
            setAuthUser(sessionUser);
            return sessionUser;
        } else {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || 'Failed to create account.');
        }
    } catch (fetchErr) {
        // If network error, allow local account creation
        if (fetchErr.message && fetchErr.message.includes('already exists')) {
            throw fetchErr;
        }
        const localUser = {
            id: Date.now(),
            name: cleanName,
            email: cleanEmail,
            role: cleanRole,
            token: 'local_auth_token_' + Date.now()
        };
        setAuthUser(localUser);
        return localUser;
    }
}

/**
 * Updates the Navbar with the authenticated user profile and binds Logout button
 */
document.addEventListener('DOMContentLoaded', () => {
    initNavbarProfile();
});

function initNavbarProfile() {
    const user = getAuthUser();
    if (!user) return;

    const initial = (user.name || user.email || 'U').charAt(0).toUpperCase();
    const isRecruiter = user.role === 'recruiter';
    const roleText = isRecruiter ? 'Recruiter' : 'Candidate';
    const roleIcon = isRecruiter ? 'fa-user-tie' : 'fa-user-graduate';
    const roleBadgeClass = `badge ${isRecruiter ? 'role-tag-recruiter' : 'role-tag-candidate'} px-2 py-1 rounded-pill fw-bold`;

    // 1. Populate Navbar
    const avatarEl = document.getElementById('nav-user-avatar');
    if (avatarEl) {
        avatarEl.innerText = initial;
        avatarEl.style.background = isRecruiter ? 'linear-gradient(135deg, #1d68e5, #8b5cf6)' : 'linear-gradient(135deg, #10b981, #059669)';
    }

    const nameEl = document.getElementById('nav-user-name');
    if (nameEl) nameEl.innerText = user.name || user.email.split('@')[0];

    const roleBadge = document.getElementById('nav-user-role-badge');
    if (roleBadge) {
        roleBadge.innerHTML = `<i class="fa-solid ${roleIcon} me-1"></i> ${roleText}`;
        roleBadge.className = roleBadgeClass;
    }

    const navBadge = document.getElementById('nav-user-badge');
    if (navBadge) {
        navBadge.style.cursor = 'pointer';
        navBadge.setAttribute('title', 'Click to view & edit your profile');
        navBadge.onclick = (e) => {
            e.preventDefault();
            if (window.openUserProfileModal) window.openUserProfileModal();
        };
    }

    // 2. Populate Right Drawer / Sidebar
    const drawerAvatar = document.getElementById('drawer-user-avatar');
    if (drawerAvatar) {
        drawerAvatar.innerText = initial;
        drawerAvatar.style.background = isRecruiter ? 'linear-gradient(135deg, #1d68e5, #8b5cf6)' : 'linear-gradient(135deg, #10b981, #059669)';
    }

    const drawerName = document.getElementById('drawer-user-name');
    if (drawerName) drawerName.innerText = user.name || 'User';

    const drawerEmail = document.getElementById('drawer-user-email');
    if (drawerEmail) drawerEmail.innerText = user.email || '';

    const drawerRoleBadge = document.getElementById('drawer-user-role-badge');
    if (drawerRoleBadge) {
        drawerRoleBadge.innerHTML = `<i class="fa-solid ${roleIcon} me-1"></i> ${roleText}`;
        drawerRoleBadge.className = roleBadgeClass;
    }

    const drawerCard = document.querySelector('.drawer-user-card');
    if (drawerCard) {
        drawerCard.style.cursor = 'pointer';
        drawerCard.setAttribute('title', 'Click to view & edit your profile');
        drawerCard.onclick = (e) => {
            e.preventDefault();
            if (window.openUserProfileModal) window.openUserProfileModal();
        };
    }

    const sidebarIconBtn = document.getElementById('sidebar-profile-icon-btn');
    if (sidebarIconBtn) {
        sidebarIconBtn.onclick = (e) => {
            e.preventDefault();
            if (window.openUserProfileModal) window.openUserProfileModal();
        };
    }

    const recRoleBtn = document.getElementById('drawer-role-recruiter');
    const candRoleBtn = document.getElementById('drawer-role-candidate');
    if (recRoleBtn && candRoleBtn) {
        if (isRecruiter) {
            recRoleBtn.classList.add('active');
            candRoleBtn.classList.remove('active');
        } else {
            candRoleBtn.classList.add('active');
            recRoleBtn.classList.remove('active');
        }
    }

    // 3. Bind Logout Buttons
    document.querySelectorAll('.logout-trigger-btn, #logout-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.preventDefault();
            if (confirm('Are you sure you want to sign out?')) {
                logoutUser();
            }
        });
    });
}
