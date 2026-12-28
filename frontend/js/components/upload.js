/**
 * ClipperAI — Upload Page Component
 */

import { uploadVideo, fetchVideos, startProcessing, deleteVideo } from '../api.js';
import { formatDuration, formatFileSize, formatSpeed, formatDate } from '../utils/format.js';
import { html, qs, qsa, on, showToast, escapeHtml } from '../utils/dom.js';
import { getState, setState } from '../state.js';
import { navigateTo } from '../app.js';

let cleanupFns = [];

export function mount(container) {
  cleanupFns = [];
  container.innerHTML = '';

  const savedSettings = getState('settings') || {};
  let selectedMode = 'best_overall';
  let targetDuration = savedSettings.default_clip_duration || 40;
  let selectedFramingMode = 'crop';
  let censorProfanity = false;
  let screenShake = true;
  let animatedEmojis = true;
  let uploadedVideo = null;
  let isUploading = false;

  const markup = `
    <div class="upload-container page-container">
      <div class="section-header text-center" style="margin-bottom: 2.5rem;">
        <h1 style="margin-bottom: 0.75rem;">Transform Videos into <span class="accent" style="background: linear-gradient(135deg, #a78bfa 0%, #7c3aed 100%); -webkit-background-clip: text; -webkit-text-fill-color: transparent;">Viral Clips</span></h1>
        <p class="section-subtitle" style="margin: 0 auto;">Drop in your long-form video, choose an AI focus mode, and get perfectly cropped 9:16 vertical shorts with styled subtitles in minutes.</p>
      </div>

      <!-- Drag & Drop Zone -->
      <div class="upload-zone" id="dropZone" tabindex="0" role="button" aria-label="Upload video dropzone">
        <input type="file" id="videoFileInput" accept="video/mp4,video/quicktime,video/x-matroska,video/webm,video/x-msvideo" style="display: none;">
        <div class="upload-icon-wrapper">
          <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
            <polyline points="17 8 12 3 7 8"></polyline>
            <line x1="12" y1="3" x2="12" y2="15"></line>
          </svg>
        </div>
        <h3>Drag & drop your video here</h3>
        <p>or click to browse from your device</p>
        <div class="upload-formats">
          <span class="format-pill">MP4</span>
          <span class="format-pill">MOV</span>
          <span class="format-pill">MKV</span>
          <span class="format-pill">WebM</span>
          <span class="format-pill">Up to 2GB</span>
        </div>
      </div>

      <!-- Upload Progress / File Info Container -->
      <div id="uploadStatusSection" style="display: none; margin-top: 1.5rem;"></div>

      <!-- Mode Selector Section -->
      <div class="settings-card" style="margin-top: 2rem;">
        <div class="flex items-center justify-between" style="margin-bottom: 0.5rem;">
          <div>
            <h3>1. Choose Clipping Mode</h3>
            <p class="text-secondary text-sm">Direct the AI on what kinds of hooks and highlights to extract.</p>
          </div>
        </div>

        <div class="mode-selector" id="modeSelector">
          <div class="mode-card" data-mode="funny">
            <div class="mode-icon">😂</div>
            <div class="mode-title">Funny</div>
            <div class="mode-desc">Humorous highlights, laughter, jokes, and entertaining banter.</div>
          </div>
          <div class="mode-card" data-mode="interesting">
            <div class="mode-icon">🤔</div>
            <div class="mode-title">Interesting</div>
            <div class="mode-desc">Curious trivia, unexpected facts, and captivating discussion points.</div>
          </div>
          <div class="mode-card" data-mode="educational">
            <div class="mode-icon">📚</div>
            <div class="mode-title">Educational</div>
            <div class="mode-desc">How-to lessons, tactical advice, frameworks, and insights.</div>
          </div>
          <div class="mode-card" data-mode="motivational">
            <div class="mode-icon">💪</div>
            <div class="mode-title">Motivational</div>
            <div class="mode-desc">Inspirational personal stories, discipline, mindset, and passion.</div>
          </div>
          <div class="mode-card" data-mode="controversial">
            <div class="mode-icon">🔥</div>
            <div class="mode-title">Controversial</div>
            <div class="mode-desc">Spicy takes, spirited debates, polarized opinions, and high-engagement drama.</div>
          </div>
          <div class="mode-card" data-mode="gameplay">
            <div class="mode-icon">🎮</div>
            <div class="mode-title">GTA VI & Action Gameplay</div>
            <div class="mode-desc">Multi-signal detection for car crashes, police chases, gunfights, stunts & high-speed driving even with zero dialogue.</div>
          </div>
          <div class="mode-card selected" data-mode="best_overall">
            <div class="mode-icon">⭐</div>
            <div class="mode-title">Best Overall</div>
            <div class="mode-desc">AI analyzes pacing, volume, and sentiment to choose the most viral moments.</div>
          </div>
        </div>
      </div>

      <!-- Target Duration Section -->
      <div class="settings-card" style="margin-top: 1.5rem;">
        <div class="flex items-center justify-between flex-wrap gap-4">
          <div>
            <h3>2. Target Clip Duration</h3>
            <p class="text-secondary text-sm">Optimal lengths calibrated for TikTok, YouTube Shorts, and Reels.</p>
          </div>
          <div class="duration-selector" id="durationSelector">
            <button type="button" class="duration-pill ${targetDuration === 15 ? 'active' : ''}" data-duration="15">15s</button>
            <button type="button" class="duration-pill ${targetDuration === 30 ? 'active' : ''}" data-duration="30">30s</button>
            <button type="button" class="duration-pill ${targetDuration === 45 ? 'active' : ''}" data-duration="45">45s</button>
            <button type="button" class="duration-pill ${targetDuration === 60 ? 'active' : ''}" data-duration="60">60s</button>
          </div>
        </div>
      </div>

      <!-- Vertical Framing & Audio Options -->
      <div class="settings-card" style="margin-top: 1.5rem;">
        <div class="flex items-center justify-between flex-wrap gap-4" style="margin-bottom: 1rem;">
          <div>
            <h3>3. Vertical Framing & Audio Options</h3>
            <p class="text-secondary text-sm">Select 9:16 aspect ratio mode and audio censorship preferences.</p>
          </div>
        </div>

        <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 1rem;">
          <!-- Framing Mode Selector -->
          <div style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--radius-card); padding: 1rem;">
            <div class="flex items-center justify-between" style="margin-bottom: 0.5rem;">
              <span class="font-semibold text-sm">📐 9:16 Conversion Style</span>
              <span class="text-xs font-semibold" id="uploadFramingBadge" style="color: var(--accent-primary);">Smart Crop</span>
            </div>
            <div class="flex items-center gap-2" id="uploadFramingSelector">
              <button type="button" class="btn btn-primary btn-sm flex-1 upload-framing-pill" data-mode="crop">✂️ Smart Crop</button>
              <button type="button" class="btn btn-secondary btn-sm flex-1 upload-framing-pill" data-mode="streamer_pip">🎮 Streamer PiP</button>
              <button type="button" class="btn btn-secondary btn-sm flex-1 upload-framing-pill" data-mode="blur_pad">🖼️ Blurred Canvas</button>
            </div>
            <p class="text-xs text-muted" style="margin-top: 0.5rem;">Smart Crop tracks action; Streamer PiP pins webcam in corner; Canvas preserves wide view.</p>
          </div>

          <!-- Profanity Filter Toggle -->
          <div style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--radius-card); padding: 1rem;">
            <label class="flex items-center justify-between cursor-pointer" style="margin: 0; user-select: none;">
              <div>
                <span class="font-semibold text-sm">🤬 Profanity Filtering</span>
                <p class="text-xs text-muted" style="margin: 0.25rem 0 0 0;">Mask curse words with asterisks (e.g. f***) in captions.</p>
              </div>
              <input type="checkbox" id="uploadCensorProfanity" style="width: 20px; height: 20px; accent-color: var(--accent-primary); cursor: pointer;">
            </label>
          </div>

          <!-- Screen Shake & Impact Punch Toggle -->
          <div style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--radius-card); padding: 1rem;">
            <label class="flex items-center justify-between cursor-pointer" style="margin: 0; user-select: none;">
              <div>
                <span class="font-semibold text-sm">💥 Screen Shake & Impact Punch</span>
                <p class="text-xs text-muted" style="margin: 0.25rem 0 0 0;">Dynamic camera shakes on explosions, crashes & gunshots.</p>
              </div>
              <input type="checkbox" id="uploadScreenShake" checked style="width: 20px; height: 20px; accent-color: #f97316; cursor: pointer;">
            </label>
          </div>

          <!-- Auto-Animated Emojis in Subtitles Toggle -->
          <div style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--radius-card); padding: 1rem;">
            <label class="flex items-center justify-between cursor-pointer" style="margin: 0; user-select: none;">
              <div>
                <span class="font-semibold text-sm">✨ Animated Subtitle Emojis</span>
                <p class="text-xs text-muted" style="margin: 0.25rem 0 0 0;">Auto-display pop-animated emojis for spoken viral keywords (cars, cops, cash).</p>
              </div>
              <input type="checkbox" id="uploadAnimatedEmojis" checked style="width: 20px; height: 20px; accent-color: #38bdf8; cursor: pointer;">
            </label>
          </div>
        </div>
      </div>

      <!-- CTA Generate Button -->
      <div style="margin-top: 2rem; text-align: center;">
        <button id="btnGenerate" class="btn btn-primary btn-lg" style="width: 100%; max-width: 400px; margin: 0 auto; padding: 1rem 2rem; font-size: 1.15rem;" disabled>
          <span>Generate Clips ✨</span>
        </button>
        <p class="text-xs text-muted" style="margin-top: 0.75rem;">Requires an uploaded video. Clipping takes around 1-3 minutes.</p>
      </div>

      <!-- Recent Uploads Section -->
      <div id="recentUploadsContainer" style="margin-top: 4rem;">
        <div class="flex items-center justify-between" style="margin-bottom: 1.25rem;">
          <h3 class="flex items-center gap-2">
            <span>Recent Uploads</span>
          </h3>
          <button id="btnRefreshRecent" class="btn btn-ghost btn-sm">↻ Refresh</button>
        </div>
        <div id="recentUploadsList">
          <div class="skeleton" style="height: 120px; width: 100%; border-radius: var(--radius-card);"></div>
        </div>
      </div>
    </div>
  `;

  const page = html(markup);
  container.appendChild(page);

  // References
  const dropZone = qs('#dropZone', page);
  const fileInput = qs('#videoFileInput', page);
  const uploadStatusSection = qs('#uploadStatusSection', page);
  const modeCards = qsa('.mode-card', page);
  const durationPills = qsa('.duration-pill', page);
  const uploadFramingPills = qsa('.upload-framing-pill', page);
  const uploadFramingBadge = qs('#uploadFramingBadge', page);
  const uploadCensorProfanity = qs('#uploadCensorProfanity', page);
  const uploadScreenShake = qs('#uploadScreenShake', page);
  const uploadAnimatedEmojis = qs('#uploadAnimatedEmojis', page);
  const btnGenerate = qs('#btnGenerate', page);
  const recentList = qs('#recentUploadsList', page);
  const btnRefreshRecent = qs('#btnRefreshRecent', page);

  // Framing Selection logic
  uploadFramingPills.forEach(pill => {
    cleanupFns.push(on(pill, 'click', () => {
      uploadFramingPills.forEach(p => {
        p.classList.remove('btn-primary');
        p.classList.add('btn-secondary');
      });
      pill.classList.remove('btn-secondary');
      pill.classList.add('btn-primary');
      selectedFramingMode = pill.dataset.mode;
      if (uploadFramingBadge) {
        uploadFramingBadge.textContent = selectedFramingMode === 'blur_pad' ? 'Blurred Canvas' : (selectedFramingMode === 'streamer_pip' ? 'Streamer PiP' : 'Smart Crop');
      }
    }));
  });

  if (uploadCensorProfanity) {
    cleanupFns.push(on(uploadCensorProfanity, 'change', (e) => {
      censorProfanity = e.target.checked;
    }));
  }

  if (uploadScreenShake) {
    cleanupFns.push(on(uploadScreenShake, 'change', (e) => {
      screenShake = e.target.checked;
    }));
  }

  if (uploadAnimatedEmojis) {
    cleanupFns.push(on(uploadAnimatedEmojis, 'change', (e) => {
      animatedEmojis = e.target.checked;
    }));
  }

  // Mode Selection logic
  modeCards.forEach(card => {
    cleanupFns.push(on(card, 'click', () => {
      modeCards.forEach(c => c.classList.remove('selected'));
      card.classList.add('selected');
      selectedMode = card.dataset.mode;
      updateGenerateButtonState();
    }));
  });

  // Duration Selection logic
  durationPills.forEach(pill => {
    cleanupFns.push(on(pill, 'click', () => {
      durationPills.forEach(p => p.classList.remove('active'));
      pill.classList.add('active');
      targetDuration = parseInt(pill.dataset.duration, 10);
    }));
  });

  function updateGenerateButtonState() {
    if (uploadedVideo && uploadedVideo.id && !isUploading) {
      btnGenerate.disabled = false;
      btnGenerate.classList.add('animate-pulse');
    } else {
      btnGenerate.disabled = true;
      btnGenerate.classList.remove('animate-pulse');
    }
  }

  // File Upload Handling
  function handleFile(file) {
    if (!file) return;

    if (!file.type.startsWith('video/') && !file.name.match(/\.(mp4|mov|mkv|webm|avi)$/i)) {
      showToast('Please select a valid video file (MP4, MOV, MKV, WebM, AVI).', 'error');
      return;
    }

    isUploading = true;
    updateGenerateButtonState();

    // Render uploading progress card
    uploadStatusSection.style.display = 'block';
    uploadStatusSection.innerHTML = `
      <div class="file-info flex-col items-start gap-3">
        <div class="flex items-center justify-between w-full">
          <div class="file-info-main">
            <div class="file-icon">🎬</div>
            <div class="file-details">
              <h4>${escapeHtml(file.name)}</h4>
              <div class="file-meta-pills">
                <span>${formatFileSize(file.size)}</span>
                <span id="uploadSpeed">0 KB/s</span>
              </div>
            </div>
          </div>
          <span class="badge badge-neutral" id="uploadStatusBadge">Uploading...</span>
        </div>
        <div class="progress-container">
          <div class="progress-header">
            <span class="text-xs text-muted" id="uploadBytesText">0 B / ${formatFileSize(file.size)}</span>
            <span class="text-xs font-semibold" id="uploadPercentText">0%</span>
          </div>
          <div class="progress-bar progress-striped">
            <div class="progress-fill" id="uploadProgressBar" style="width: 0%;"></div>
          </div>
        </div>
      </div>
    `;

    const progressBar = qs('#uploadProgressBar', uploadStatusSection);
    const percentText = qs('#uploadPercentText', uploadStatusSection);
    const bytesText = qs('#uploadBytesText', uploadStatusSection);
    const speedText = qs('#uploadSpeed', uploadStatusSection);
    const statusBadge = qs('#uploadStatusBadge', uploadStatusSection);

    uploadVideo(file, (progress) => {
      progressBar.style.width = `${progress.percent}%`;
      percentText.textContent = `${progress.percent}%`;
      bytesText.textContent = `${formatFileSize(progress.loaded)} / ${formatFileSize(progress.total)}`;
      if (progress.speed > 0) {
        speedText.textContent = formatSpeed(progress.speed);
      }
    })
      .then((video) => {
        isUploading = false;
        uploadedVideo = video;
        setState('currentVideo', video);

        showToast('Video uploaded successfully!', 'success');
        statusBadge.className = 'badge badge-motivational';
        statusBadge.textContent = 'Uploaded';

        // Render completed file metadata card
        uploadStatusSection.innerHTML = `
          <div class="file-info animate-fadeIn">
            <div class="file-info-main">
              <div class="file-icon">✅</div>
              <div class="file-details">
                <h4>${escapeHtml(video.original_filename || video.filename || file.name)}</h4>
                <div class="file-meta-pills" style="margin-top: 0.25rem;">
                  <span>📦 ${formatFileSize(video.file_size || file.size)}</span>
                  ${video.duration ? `<span>⏱️ ${formatDuration(video.duration)}</span>` : ''}
                  ${video.width && video.height ? `<span>📐 ${video.width}×${video.height}</span>` : ''}
                  ${video.codec ? `<span>🎞️ ${video.codec.toUpperCase()}</span>` : ''}
                </div>
              </div>
            </div>
            <div class="flex items-center gap-2">
              <span class="badge badge-motivational">Ready to Clip</span>
              <button id="btnRemoveVideo" class="btn btn-ghost btn-sm" title="Upload a different video">✕</button>
            </div>
          </div>
        `;

        const btnRemove = qs('#btnRemoveVideo', uploadStatusSection);
        if (btnRemove) {
          btnRemove.addEventListener('click', () => {
            uploadedVideo = null;
            uploadStatusSection.style.display = 'none';
            uploadStatusSection.innerHTML = '';
            fileInput.value = '';
            updateGenerateButtonState();
          });
        }

        updateGenerateButtonState();
        loadRecentVideos();
      })
      .catch((err) => {
        isUploading = false;
        updateGenerateButtonState();
        uploadStatusSection.innerHTML = `
          <div class="file-info animate-fadeIn" style="border-color: rgba(239, 68, 68, 0.4);">
            <div class="file-info-main">
              <div class="file-icon" style="background: rgba(239, 68, 68, 0.2); color: #f87171;">⚠️</div>
              <div class="file-details">
                <h4>Upload Failed</h4>
                <div class="text-xs text-muted">${escapeHtml(err.message)}</div>
              </div>
            </div>
            <button id="btnRetryUpload" class="btn btn-secondary btn-sm">Try Again</button>
          </div>
        `;
        const btnRetry = qs('#btnRetryUpload', uploadStatusSection);
        if (btnRetry) {
          btnRetry.addEventListener('click', () => {
            fileInput.click();
          });
        }
      });
  }

  // Drag and Drop listeners
  cleanupFns.push(on(dropZone, 'click', () => fileInput.click()));
  cleanupFns.push(on(dropZone, 'dragover', (e) => {
    e.preventDefault();
    dropZone.classList.add('drag-over');
  }));
  cleanupFns.push(on(dropZone, 'dragleave', () => {
    dropZone.classList.remove('drag-over');
  }));
  cleanupFns.push(on(dropZone, 'drop', (e) => {
    e.preventDefault();
    dropZone.classList.remove('drag-over');
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleFile(e.dataTransfer.files[0]);
    }
  }));

  cleanupFns.push(on(fileInput, 'change', (e) => {
    if (e.target.files && e.target.files.length > 0) {
      handleFile(e.target.files[0]);
    }
  }));

  // CTA button click -> start pipeline and navigate to processing
  cleanupFns.push(on(btnGenerate, 'click', async () => {
    if (!uploadedVideo || !uploadedVideo.id) return;

    btnGenerate.disabled = true;
    btnGenerate.innerHTML = `<span class="spinner spinner-sm"></span> <span>Starting Clipper...</span>`;

    try {
      await startProcessing(
        uploadedVideo.id,
        selectedMode,
        targetDuration,
        selectedFramingMode,
        censorProfanity,
        screenShake,
        animatedEmojis
      );
      navigateTo(`#processing/${uploadedVideo.id}`);
    } catch (err) {
      btnGenerate.disabled = false;
      btnGenerate.innerHTML = `<span>Generate Clips ✨</span>`;
    }
  }));

  // Load and render recent uploads
  async function loadRecentVideos() {
    try {
      const videos = await fetchVideos();
      setState('videos', videos);

      if (!videos || videos.length === 0) {
        recentList.innerHTML = `
          <div class="empty-state" style="padding: 2.5rem 1rem;">
            <div class="empty-state-icon">🎥</div>
            <h4>No uploaded videos yet</h4>
            <p>Your uploaded videos and clipping history will appear here.</p>
          </div>
        `;
        return;
      }

      recentList.innerHTML = `
        <div class="flex flex-col gap-3">
          ${videos.map(v => `
            <div class="file-info" style="margin-top: 0;" data-video-id="${v.id}">
              <div class="file-info-main">
                <div class="file-icon">📼</div>
                <div class="file-details">
                  <h4>${escapeHtml(v.original_filename || v.filename)}</h4>
                  <div class="file-meta-pills" style="margin-top: 0.25rem;">
                    <span>📦 ${formatFileSize(v.file_size)}</span>
                    ${v.duration ? `<span>⏱️ ${formatDuration(v.duration)}</span>` : ''}
                    <span>📅 ${formatDate(v.created_at)}</span>
                    <span class="badge ${v.status === 'completed' ? 'badge-motivational' : v.status === 'processing' ? 'badge-educational' : 'badge-neutral'}">${escapeHtml(v.status || 'uploaded')}</span>
                  </div>
                </div>
              </div>
              <div class="flex items-center gap-2">
                ${v.status === 'completed' 
                  ? `<button class="btn btn-primary btn-sm btn-view-clips" data-id="${v.id}">View Clips ✨</button>` 
                  : v.status === 'processing'
                  ? `<button class="btn btn-secondary btn-sm btn-view-processing" data-id="${v.id}">View Progress ⏳</button>`
                  : `<button class="btn btn-secondary btn-sm btn-select-video" data-id="${v.id}">Select Video</button>`
                }
                <button class="btn btn-ghost btn-sm text-muted btn-delete-video" data-id="${v.id}" title="Delete video">🗑️</button>
              </div>
            </div>
          `).join('')}
        </div>
      `;

      // Event handlers on recent items
      qsa('.btn-view-clips', recentList).forEach(btn => {
        btn.addEventListener('click', () => navigateTo(`#clips/${btn.dataset.id}`));
      });

      qsa('.btn-view-processing', recentList).forEach(btn => {
        btn.addEventListener('click', () => navigateTo(`#processing/${btn.dataset.id}`));
      });

      qsa('.btn-select-video', recentList).forEach(btn => {
        btn.addEventListener('click', () => {
          const vid = videos.find(v => v.id === btn.dataset.id);
          if (vid) {
            uploadedVideo = vid;
            setState('currentVideo', vid);
            uploadStatusSection.style.display = 'block';
            uploadStatusSection.innerHTML = `
              <div class="file-info animate-fadeIn">
                <div class="file-info-main">
                  <div class="file-icon">✅</div>
                  <div class="file-details">
                    <h4>${escapeHtml(vid.original_filename || vid.filename)}</h4>
                    <div class="file-meta-pills" style="margin-top: 0.25rem;">
                      <span>📦 ${formatFileSize(vid.file_size)}</span>
                      ${vid.duration ? `<span>⏱️ ${formatDuration(vid.duration)}</span>` : ''}
                    </div>
                  </div>
                </div>
                <div class="flex items-center gap-2">
                  <span class="badge badge-motivational">Selected</span>
                  <button id="btnRemoveVideo" class="btn btn-ghost btn-sm">✕</button>
                </div>
              </div>
            `;
            const btnRemove = qs('#btnRemoveVideo', uploadStatusSection);
            if (btnRemove) {
              btnRemove.addEventListener('click', () => {
                uploadedVideo = null;
                uploadStatusSection.style.display = 'none';
                uploadStatusSection.innerHTML = '';
                updateGenerateButtonState();
              });
            }
            updateGenerateButtonState();
            showToast('Video selected for clipping', 'info');
          }
        });
      });

      qsa('.btn-delete-video', recentList).forEach(btn => {
        btn.addEventListener('click', async (e) => {
          e.stopPropagation();
          if (confirm('Are you sure you want to delete this video and all its clips?')) {
            try {
              await deleteVideo(btn.dataset.id);
              if (uploadedVideo && uploadedVideo.id === btn.dataset.id) {
                uploadedVideo = null;
                uploadStatusSection.style.display = 'none';
                updateGenerateButtonState();
              }
              loadRecentVideos();
            } catch (err) {}
          }
        });
      });

    } catch (err) {
      recentList.innerHTML = `
        <div class="empty-state" style="padding: 2rem 1rem;">
          <p class="text-secondary">Could not load recent videos.</p>
        </div>
      `;
    }
  }

  cleanupFns.push(on(btnRefreshRecent, 'click', loadRecentVideos));
  loadRecentVideos();
}

export function unmount() {
  cleanupFns.forEach(fn => fn());
  cleanupFns = [];
}
