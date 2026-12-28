/**
 * ClipperAI — Clips Gallery Component
 */

import { fetchClips, fetchVideo, downloadClip, exportClips, getClipThumbnailUrl, reanalyzeVideoHooks, fetchClipSocialKit } from '../api.js';
import { formatDuration, formatTimestamp } from '../utils/format.js';
import { html, qs, qsa, on, showToast, escapeHtml } from '../utils/dom.js';
import { setState } from '../state.js';
import { navigateTo } from '../app.js';

let cleanupFns = [];

export async function mount(container, params = {}) {
  cleanupFns = [];
  container.innerHTML = '';

  const videoId = params.videoId || params.id;
  if (!videoId) {
    showToast('No video specified', 'error');
    navigateTo('#upload');
    return;
  }

  let clips = [];
  let video = null;
  let activeCategory = 'all';
  let activeSort = 'score'; // 'score' | 'duration' | 'timestamp'
  const selectedClipIds = new Set();

  const markup = `
    <div class="page-container">
      <div class="flex items-center justify-between flex-wrap gap-4" style="margin-bottom: 2rem;">
        <div>
          <button id="btnBackToUpload" class="btn btn-ghost btn-sm" style="margin-bottom: 0.5rem; padding-left: 0;">
            ← Back to Upload
          </button>
          <div class="flex items-center gap-3">
            <h1>Generated Clips</h1>
            <span class="badge badge-neutral" id="clipsCountBadge">0 Clips</span>
          </div>
          <p class="text-secondary text-sm" id="videoNameDisplay">Loading clips for video...</p>
        </div>

        <div class="flex items-center gap-2 flex-wrap">
          <button id="btnReanalyzeHooks" class="btn btn-secondary btn-sm" title="Re-analyze hooks with updated sarcasm and seriousness intelligence">
            🎣 Re-analyze Hooks
          </button>
          <button id="btnSelectBest" class="btn btn-secondary btn-sm">
            ⭐ Select Top 5
          </button>
          <button id="btnDownloadSelected" class="btn btn-primary btn-sm" disabled>
            📦 Download Selected (ZIP)
          </button>
        </div>
      </div>

      <!-- Filter & Sort Toolbar -->
      <div class="toolbar">
        <div class="toolbar-group">
          <label class="flex items-center gap-2 cursor-pointer text-sm font-semibold" style="user-select: none;">
            <input type="checkbox" id="selectAllCheckbox" class="clip-select-box">
            <span>Select All</span>
          </label>
          <div class="filter-pills" id="categoryFilterContainer">
            <button class="filter-pill active" data-category="all">All</button>
            <button class="filter-pill" data-category="gameplay">🎮 Gameplay</button>
            <button class="filter-pill" data-category="funny">😂 Funny</button>
            <button class="filter-pill" data-category="educational">📚 Educational</button>
            <button class="filter-pill" data-category="motivational">💪 Motivational</button>
            <button class="filter-pill" data-category="controversial">🔥 Controversial</button>
            <button class="filter-pill" data-category="interesting">🤔 Interesting</button>
            <button class="filter-pill" data-category="best_overall">⭐ Best Overall</button>
          </div>
        </div>

        <div class="toolbar-group">
          <span class="text-xs text-muted font-medium">Sort By:</span>
          <select id="sortSelect" class="select text-sm" style="width: auto; padding: 0.4rem 0.8rem;">
            <option value="score">Viral Score (High → Low)</option>
            <option value="duration">Duration (Short → Long)</option>
            <option value="timestamp">Timeline Order</option>
          </select>
        </div>
      </div>

      <!-- Clips Grid Container -->
      <div id="clipsGridContainer">
        <!-- Loading skeletons -->
        <div class="clip-grid">
          ${[1, 2, 3].map(() => `
            <div class="clip-card">
              <div class="skeleton" style="width: 100%; aspect-ratio: 9/16; max-height: 380px;"></div>
              <div style="padding: 1.25rem;">
                <div class="skeleton" style="height: 20px; width: 60%; margin-bottom: 0.75rem;"></div>
                <div class="skeleton" style="height: 16px; width: 90%; margin-bottom: 0.5rem;"></div>
                <div class="skeleton" style="height: 16px; width: 40%;"></div>
              </div>
            </div>
          `).join('')}
        </div>
      </div>
    </div>
  `;

  const page = html(markup);
  container.appendChild(page);

  // References
  const btnBackToUpload = qs('#btnBackToUpload', page);
  const clipsCountBadge = qs('#clipsCountBadge', page);
  const videoNameDisplay = qs('#videoNameDisplay', page);
  const selectAllCheckbox = qs('#selectAllCheckbox', page);
  const btnSelectBest = qs('#btnSelectBest', page);
  const btnDownloadSelected = qs('#btnDownloadSelected', page);
  const btnReanalyzeHooks = qs('#btnReanalyzeHooks', page);
  const categoryFilterContainer = qs('#categoryFilterContainer', page);
  const sortSelect = qs('#sortSelect', page);
  const clipsGridContainer = qs('#clipsGridContainer', page);

  cleanupFns.push(on(btnBackToUpload, 'click', () => navigateTo('#upload')));

  // Category filter clicks
  qsa('.filter-pill', categoryFilterContainer).forEach(pill => {
    cleanupFns.push(on(pill, 'click', () => {
      qsa('.filter-pill', categoryFilterContainer).forEach(p => p.classList.remove('active'));
      pill.classList.add('active');
      activeCategory = pill.dataset.category;
      renderClips();
    }));
  });

  // Sort change
  cleanupFns.push(on(sortSelect, 'change', (e) => {
    activeSort = e.target.value;
    renderClips();
  }));

  // Select all checkbox
  cleanupFns.push(on(selectAllCheckbox, 'change', (e) => {
    const visibleClips = getFilteredAndSortedClips();
    if (e.target.checked) {
      visibleClips.forEach(c => selectedClipIds.add(c.id));
    } else {
      visibleClips.forEach(c => selectedClipIds.delete(c.id));
    }
    updateSelectionUI();
  }));

  // Select top 5 best
  cleanupFns.push(on(btnSelectBest, 'click', () => {
    const sorted = [...clips].sort((a, b) => (b.score || 0) - (a.score || 0));
    selectedClipIds.clear();
    sorted.slice(0, 5).forEach(c => selectedClipIds.add(c.id));
    updateSelectionUI();
    showToast(`Selected top ${Math.min(5, sorted.length)} clips by score`, 'info');
  }));

  // Re-analyze hooks button
  if (btnReanalyzeHooks) {
    cleanupFns.push(on(btnReanalyzeHooks, 'click', async () => {
      btnReanalyzeHooks.disabled = true;
      btnReanalyzeHooks.innerHTML = '<span class="spinner spinner-sm"></span> Analyzing...';
      try {
        clips = await reanalyzeVideoHooks(videoId);
        renderClips();
      } finally {
        btnReanalyzeHooks.disabled = false;
        btnReanalyzeHooks.innerHTML = '🎣 Re-analyze Hooks';
      }
    }));
  }

  // Download selected as ZIP
  cleanupFns.push(on(btnDownloadSelected, 'click', async () => {
    const ids = Array.from(selectedClipIds);
    if (ids.length === 0) return;
    btnDownloadSelected.disabled = true;
    try {
      await exportClips(ids);
    } finally {
      btnDownloadSelected.disabled = false;
    }
  }));

  function updateSelectionUI() {
    const visibleClips = getFilteredAndSortedClips();
    const count = selectedClipIds.size;

    btnDownloadSelected.disabled = count === 0;
    btnDownloadSelected.textContent = count > 0 
      ? `📦 Download Selected (${count} ${count === 1 ? 'Clip' : 'Clips'})` 
      : '📦 Download Selected (ZIP)';

    if (visibleClips.length > 0 && visibleClips.every(c => selectedClipIds.has(c.id))) {
      selectAllCheckbox.checked = true;
      selectAllCheckbox.indeterminate = false;
    } else if (visibleClips.some(c => selectedClipIds.has(c.id))) {
      selectAllCheckbox.checked = false;
      selectAllCheckbox.indeterminate = true;
    } else {
      selectAllCheckbox.checked = false;
      selectAllCheckbox.indeterminate = false;
    }

    qsa('.clip-card', clipsGridContainer).forEach(card => {
      const id = card.dataset.id;
      const box = qs('.clip-select-box', card);
      const isSelected = selectedClipIds.has(id);
      if (box) box.checked = isSelected;
      if (isSelected) {
        card.classList.add('selected');
      } else {
        card.classList.remove('selected');
      }
    });
  }

  function getFilteredAndSortedClips() {
    let result = [...clips];

    // Filter
    if (activeCategory !== 'all') {
      result = result.filter(c => {
        const cat = (c.category || '').toLowerCase();
        return cat === activeCategory || cat.includes(activeCategory);
      });
    }

    // Sort
    result.sort((a, b) => {
      if (activeSort === 'score') {
        return (b.score || 0) - (a.score || 0);
      }
      if (activeSort === 'duration') {
        return (a.duration || 0) - (b.duration || 0);
      }
      if (activeSort === 'timestamp') {
        return (a.start_time || 0) - (b.start_time || 0);
      }
      return 0;
    });

    return result;
  }

  function getScoreBadgeClass(score) {
    if (score >= 7.5) return 'score-high';
    if (score >= 4.5) return 'score-medium';
    return 'score-low';
  }

  function getHookBadgeClass(type) {
    const t = (type || '').toLowerCase();
    if (t.includes('sarcas') || t.includes('satir') || t.includes('irony')) return 'sarcasm';
    if (t.includes('seriou') || t.includes('truth') || t.includes('crisis')) return 'seriousness';
    if (t.includes('tension') || t.includes('callout') || t.includes('conflict')) return 'tension';
    if (t.includes('curiosity') || t.includes('mystery')) return 'curiosity';
    if (t.includes('contrarian') || t.includes('challenge')) return 'contrarian';
    return '';
  }

  function getHookIcon(type) {
    const t = (type || '').toLowerCase();
    if (t.includes('sarcas') || t.includes('satir') || t.includes('irony')) return '🎭';
    if (t.includes('seriou') || t.includes('truth') || t.includes('crisis')) return '🎯';
    if (t.includes('tension') || t.includes('callout') || t.includes('conflict')) return '⚡';
    if (t.includes('curiosity') || t.includes('mystery')) return '🤔';
    if (t.includes('contrarian') || t.includes('challenge')) return '🔥';
    if (t.includes('humor') || t.includes('banter')) return '😂';
    return '🎣';
  }

  function renderClips() {
    const list = getFilteredAndSortedClips();

    if (list.length === 0) {
      clipsGridContainer.innerHTML = `
        <div class="empty-state">
          <div class="empty-state-icon">🎬</div>
          <h3>No clips found</h3>
          <p>No clips match the selected filter category "${activeCategory}".</p>
          <button id="btnResetFilter" class="btn btn-secondary btn-sm" style="margin-top: 0.5rem;">Reset Filters</button>
        </div>
      `;
      const btnReset = qs('#btnResetFilter', clipsGridContainer);
      if (btnReset) {
        btnReset.addEventListener('click', () => {
          activeCategory = 'all';
          qsa('.filter-pill', categoryFilterContainer).forEach(p => {
            p.classList.toggle('active', p.dataset.category === 'all');
          });
          renderClips();
        });
      }
      return;
    }

    clipsGridContainer.innerHTML = `
      <div class="clip-grid">
        ${list.map(clip => {
          const isSelected = selectedClipIds.has(clip.id);
          const score = typeof clip.score === 'number' ? clip.score.toFixed(1) : '7.5';
          const scoreClass = getScoreBadgeClass(parseFloat(score));
          const cat = (clip.category || 'viral').toLowerCase();
          const thumbUrl = getClipThumbnailUrl(clip.id);

          return `
            <div class="clip-card ${isSelected ? 'selected' : ''}" data-id="${clip.id}">
              <div class="clip-thumb-container" data-action="edit">
                <img src="${thumbUrl}" alt="${escapeHtml(clip.title || 'Clip thumbnail')}" class="clip-thumb" onerror="this.src='data:image/svg+xml,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%22360%22 height=%22640%22 fill=%22%2313131a%22><text x=%2250%25%22 y=%2250%25%22 text-anchor=%22middle%22 fill=%22%2364748b%22 font-size=%2224%22>Clip Preview</text></svg>'">
                <div class="clip-play-overlay">▶</div>
                <div class="clip-thumb-top">
                  <input type="checkbox" class="clip-select-box" data-id="${clip.id}" ${isSelected ? 'checked' : ''} aria-label="Select clip">
                  <span class="clip-duration-tag">${formatDuration(clip.duration || (clip.end_time - clip.start_time))}</span>
                </div>
              </div>

              <div class="clip-content">
                <div class="clip-meta-row">
                  <span class="badge badge-${cat}">${escapeHtml(clip.category || 'Viral')}</span>
                  <div class="flex items-center gap-1">
                    ${clip.screen_shake ? `<span class="badge" style="background:rgba(249,115,22,0.18); color:#fb923c; font-size:0.68rem; padding:1px 5px;" title="Dynamic Screen Shake Active">💥 Shake</span>` : ''}
                    ${clip.animated_emojis ? `<span class="badge" style="background:rgba(56,189,248,0.18); color:#38bdf8; font-size:0.68rem; padding:1px 5px;" title="Auto-Animated Emojis Active">✨ Emojis</span>` : ''}
                    ${clip.framing_mode === 'blur_pad' ? `<span class="badge" style="background:rgba(168,85,247,0.15); color:#c084fc; font-size:0.68rem; padding:1px 5px;" title="Blurred 9:16 Canvas">🖼️ Canvas</span>` : ''}
                    ${clip.framing_mode === 'streamer_pip' ? `<span class="badge" style="background:rgba(16,185,129,0.15); color:#34d399; font-size:0.68rem; padding:1px 5px;" title="Streamer Facecam PiP Active">🎮 PiP</span>` : ''}
                    <span class="score-indicator ${scoreClass}">★ ${score}/10</span>
                  </div>
                </div>

                <div class="flex items-center gap-1 flex-wrap" style="margin: 0.35rem 0 0.15rem 0;">
                  <span class="hook-badge ${getHookBadgeClass(clip.hook_type)}">${getHookIcon(clip.hook_type)} ${escapeHtml(clip.hook_type || 'Engaging Hook')}</span>
                  <span class="hook-score-pill" title="Hook Stopping Power">🎣 ${clip.hook_score ? clip.hook_score.toFixed(1) : score}</span>
                  ${(clip.action_score && clip.action_score >= 5.0) ? `<span class="badge" style="background:rgba(249,115,22,0.15); color:#fb923c; font-size:0.68rem; padding:1px 5px;" title="Action Intensity">💥 Action ${clip.action_score.toFixed(1)}</span>` : ''}
                  ${(clip.sarcasm_score && clip.sarcasm_score >= 4.0) ? `<span class="badge" style="background:rgba(236,72,153,0.15); color:#f472b6; font-size:0.68rem; padding:1px 5px;" title="Sarcasm / Irony Score">🎭 ${clip.sarcasm_score.toFixed(1)}</span>` : ''}
                  ${(clip.seriousness_score && clip.seriousness_score >= 5.0) ? `<span class="badge" style="background:rgba(59,130,246,0.15); color:#60a5fa; font-size:0.68rem; padding:1px 5px;" title="Seriousness / Gravity Score">🎯 ${clip.seriousness_score.toFixed(1)}</span>` : ''}
                  ${(clip.tension_score && clip.tension_score >= 4.5) ? `<span class="badge" style="background:rgba(239,68,68,0.15); color:#f87171; font-size:0.68rem; padding:1px 5px;" title="Conversational Tension">⚡ ${clip.tension_score.toFixed(1)}</span>` : ''}
                </div>

                ${(Array.isArray(clip.sound_events) && clip.sound_events.length > 0) ? `
                  <div class="flex items-center gap-1 flex-wrap" style="margin: 0.25rem 0;">
                    ${clip.sound_events.map(se => `<span class="badge" style="background:rgba(239,68,68,0.16); color:#fca5a5; font-size:0.68rem; padding:1px 6px; border:1px solid rgba(239,68,68,0.25);">${escapeHtml(se)}</span>`).join('')}
                  </div>
                ` : ''}

                <h3 class="clip-title" title="${escapeHtml(clip.title || 'Untitled Clip')}">
                  ${escapeHtml(clip.title || 'Untitled Viral Highlight')}
                </h3>

                ${clip.hook_text ? `
                  <div class="hook-quote-box" style="margin: 0.25rem 0 0.5rem 0; font-size: 0.75rem; padding: 0.35rem 0.6rem;">
                    "${escapeHtml(clip.hook_text)}"
                  </div>
                ` : ''}

                <div class="clip-timestamps">
                  <span>⏱️ ${formatTimestamp(clip.start_time || 0)} — ${formatTimestamp(clip.end_time || 0)}</span>
                </div>

                ${clip.reasoning ? `
                  <div class="clip-reasoning" title="${escapeHtml(clip.reasoning)}">
                    ${escapeHtml(clip.reasoning)}
                  </div>
                ` : ''}

                <div class="clip-actions">
                  <button class="btn btn-secondary btn-sm flex-1 btn-edit-clip" data-id="${clip.id}">
                    ✏️ Edit
                  </button>
                  <button class="btn btn-secondary btn-sm btn-copy-kit" data-id="${clip.id}" title="Copy YouTube Shorts Title & Hashtags">
                    📋 Kit
                  </button>
                  <button class="btn btn-primary btn-sm btn-download-clip" data-id="${clip.id}" title="Download MP4">
                    ⬇️
                  </button>
                </div>
              </div>
            </div>
          `;
        }).join('')}
      </div>
    `;

    // Bind card event handlers
    qsa('.clip-card', clipsGridContainer).forEach(card => {
      const clipId = card.dataset.id;
      const selectBox = qs('.clip-select-box', card);
      const thumbBox = qs('.clip-thumb-container', card);
      const editBtn = qs('.btn-edit-clip', card);
      const copyKitBtn = qs('.btn-copy-kit', card);
      const downloadBtn = qs('.btn-download-clip', card);

      // Copy Upload Kit 1-click
      if (copyKitBtn) {
        copyKitBtn.addEventListener('click', async (e) => {
          e.stopPropagation();
          const origText = copyKitBtn.innerHTML;
          copyKitBtn.innerHTML = '⏳';
          try {
            const kit = await fetchClipSocialKit(clipId, 'youtube');
            const pkgText = kit?.package?.text || `${kit?.primary_title || ''}\n\n${(kit?.hashtags || []).join(' ')}`;
            await navigator.clipboard.writeText(pkgText);
            copyKitBtn.innerHTML = '✓';
            copyKitBtn.style.color = '#34d399';
            showToast('Copied YouTube Shorts Title & Tags! 🚀', 'success');
            setTimeout(() => {
              copyKitBtn.innerHTML = origText;
              copyKitBtn.style.color = '';
            }, 1800);
          } catch (err) {
            copyKitBtn.innerHTML = origText;
            showToast('Failed to copy kit', 'error');
          }
        });
      }

      // Card / thumbnail click -> Navigate to editor
      if (thumbBox) {
        thumbBox.addEventListener('click', (e) => {
          if (e.target === selectBox || selectBox.contains(e.target)) return;
          navigateTo(`#editor/${clipId}`);
        });
      }

      if (editBtn) {
        editBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          navigateTo(`#editor/${clipId}`);
        });
      }

      if (downloadBtn) {
        downloadBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          const targetClip = clips.find(c => c.id === clipId);
          downloadClip(clipId, targetClip ? targetClip.title : undefined);
        });
      }

      if (selectBox) {
        selectBox.addEventListener('click', (e) => {
          e.stopPropagation();
        });
        selectBox.addEventListener('change', (e) => {
          if (e.target.checked) {
            selectedClipIds.add(clipId);
          } else {
            selectedClipIds.delete(clipId);
          }
          updateSelectionUI();
        });
      }
    });

    updateSelectionUI();
  }

  // Fetch video & clips data
  try {
    const [videoData, clipsData] = await Promise.all([
      fetchVideo(videoId).catch(() => null),
      fetchClips(videoId)
    ]);

    video = videoData;
    clips = clipsData || [];
    setState('clips', clips);

    if (video) {
      videoNameDisplay.textContent = `${video.original_filename || video.filename} (${formatDuration(video.duration || 0)})`;
    } else {
      videoNameDisplay.textContent = 'Generated Clips';
    }

    clipsCountBadge.textContent = `${clips.length} ${clips.length === 1 ? 'Clip' : 'Clips'}`;
    renderClips();
  } catch (err) {
    clipsGridContainer.innerHTML = `
      <div class="empty-state">
        <div class="empty-state-icon">⚠️</div>
        <h3>Failed to load clips</h3>
        <p>${escapeHtml(err.message)}</p>
        <button id="btnRetryLoad" class="btn btn-secondary btn-sm">Try Again</button>
      </div>
    `;
    const btnRetry = qs('#btnRetryLoad', clipsGridContainer);
    if (btnRetry) {
      btnRetry.addEventListener('click', () => mount(container, params));
    }
  }
}

export function unmount() {
  cleanupFns.forEach(fn => fn());
  cleanupFns = [];
}
