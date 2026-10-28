// WoCo ATS Dark/Light Theme Engine
(function () {
    const savedTheme = localStorage.getItem('woco_theme') || 'light';
    document.documentElement.setAttribute('data-theme', savedTheme);
    document.documentElement.setAttribute('data-bs-theme', savedTheme);
})();

document.addEventListener('DOMContentLoaded', () => {
    const currentTheme = document.documentElement.getAttribute('data-theme') || 'light';
    updateThemeUI(currentTheme);

    document.querySelectorAll('.theme-toggle-btn, #theme-toggle-btn, #sidebar-theme-toggle').forEach(btn => {
        btn.addEventListener('click', () => {
            const activeTheme = document.documentElement.getAttribute('data-theme') || 'light';
            const newTheme = activeTheme === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-theme', newTheme);
            document.documentElement.setAttribute('data-bs-theme', newTheme);
            localStorage.setItem('woco_theme', newTheme);
            updateThemeUI(newTheme);
        });
    });
});

function updateThemeUI(theme) {
    document.querySelectorAll('.theme-toggle-btn, #theme-toggle-btn, #sidebar-theme-toggle').forEach(btn => {
        if (theme === 'dark') {
            btn.innerHTML = '<i class="fa-solid fa-sun text-warning"></i>';
            btn.title = 'Switch to Light Mode';
        } else {
            btn.innerHTML = '<i class="fa-solid fa-moon text-primary-blue"></i>';
            btn.title = 'Switch to Dark Mode';
        }
    });
}
