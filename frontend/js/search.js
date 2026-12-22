const API_BASE = '/api/v1';

document.addEventListener('DOMContentLoaded', () => {
    const searchForm = document.getElementById('search-form');
    const queryInput = document.getElementById('search-query-input');

    if (searchForm) {
        searchForm.addEventListener('submit', (e) => {
            e.preventDefault();
            performVectorSearch(queryInput.value);
        });
    }

    document.querySelectorAll('.skill-filter-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const skill = btn.getAttribute('data-skill');
            if (queryInput) {
                queryInput.value = skill;
                performVectorSearch(queryInput.value);
            }
        });
    });
});

async function performVectorSearch(query) {
    const resultsGrid = document.getElementById('search-results-grid');
    if (!resultsGrid) return;

    const skillsFilter = document.getElementById('filter-skills-input')?.value.trim();
    const expFilter = document.getElementById('filter-exp-input')?.value.trim();
    const qualityFilter = document.getElementById('filter-quality-input')?.value.trim();

    resultsGrid.innerHTML = `
        <div class="col-12 text-center py-5">
            <i class="fa-solid fa-spinner fa-spin fa-3x text-primary-blue mb-3"></i>
            <h5 class="fw-bold">Performing Hybrid Vector Retrieval & Metadata Filtering...</h5>
        </div>
    `;

    try {
        const formData = new FormData();
        formData.append('query', query);
        if (skillsFilter) formData.append('must_have_skills', skillsFilter);
        if (expFilter) formData.append('min_experience', expFilter);
        if (qualityFilter) formData.append('min_quality_score', qualityFilter);

        const res = await authFetch(`${API_BASE}/search`, {
            method: 'POST',
            body: formData
        });

        if (res.ok) {
            const data = await res.json();
            renderSearchResults(data.results);
        } else {
            resultsGrid.innerHTML = `<div class="col-12 text-center text-danger py-4">Search failed.</div>`;
        }
    } catch (err) {
        resultsGrid.innerHTML = `<div class="col-12 text-center text-danger py-4">Error: ${err.message}</div>`;
    }
}

function escapeHtml(str) {
    if (!str) return '';
    return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function renderSearchResults(results) {
    const resultsGrid = document.getElementById('search-results-grid');
    if (!results || results.length === 0) {
        resultsGrid.innerHTML = `
            <div class="col-12 text-center text-secondary py-5">
                <i class="fa-solid fa-folder-open fa-3x mb-3 text-secondary"></i>
                <h5 class="fw-bold text-dark">No candidate matches found matching all criteria</h5>
                <p class="small text-muted">Try relaxing minimum experience or skill constraints.</p>
            </div>
        `;
        return;
    }

    resultsGrid.innerHTML = results.map(item => `
        <div class="col-md-6 col-lg-4">
            <div class="glass-card p-4 h-100 d-flex flex-column justify-content-between">
                <div>
                    <div class="d-flex justify-content-between align-items-start mb-2">
                        <div>
                            <h5 class="fw-bold mb-0 text-dark">${escapeHtml(item.candidate_name)}</h5>
                            <small class="text-secondary"><i class="fa-solid fa-briefcase me-1"></i>${escapeHtml(item.experience_years)} years exp</small>
                        </div>
                        <span class="badge bg-primary fs-6">${escapeHtml(item.score)}% Match</span>
                    </div>

                    <!-- Quality Badge (Gap 9) -->
                    <div class="mb-3">
                        <span class="badge bg-success bg-opacity-10 text-success border border-success-subtle">Resume Quality: ${escapeHtml(item.quality_score ?? 80)}%</span>
                    </div>

                    <div class="mb-3">
                        <small class="text-secondary d-block mb-1 fw-semibold">Extracted Skills:</small>
                        <div>
                            ${(item.skills || []).map(s => `<span class="badge bg-light text-primary-blue border me-1 mb-1">${escapeHtml(s)}</span>`).join('')}
                        </div>
                    </div>
                </div>

                <p class="small text-secondary bg-light p-2 rounded border mb-0" style="max-height: 80px; overflow: hidden;">
                    "${escapeHtml(item.snippet)}..."
                </p>
            </div>
        </div>
    `).join('');
}
