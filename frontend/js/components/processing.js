/**
 * ClipperAI — Video Processing Pipeline Component
 */

import { fetchVideo, connectWebSocket, startProcessing } from '../api.js';
import { html, qs, qsa, on, showToast, escapeHtml } from '../utils/dom.js';
import { navigateTo } from '../app.js';

let cleanupFns = [];
let closeWs = null;

const PIPELINE_STAGES = [
  { id: 'extract_audio', number: 1, name: 'Extracting Audio', icon: '🎵', desc: 'Isolating audio track and normalizing frequencies' },
  { id: 'transcribe', number: 2, name: 'Transcribing Speech', icon: '🎤', desc: 'Generating precise word-level timestamps with Whisper AI' },
  { id: 'analyze', number: 3, name: 'Analyzing Content', icon: '🧠', desc: 'GPT detecting high-retention hooks and viral viral moments' },
  { id: 'cut_clips', number: 4, name: 'Cutting Clips', icon: '✂️', desc: 'Trimming lossless video fragments for each detected highlight' },
  { id: 'reframe', number: 5, name: 'Reframing to Vertical', icon: '📱', desc: 'Cropping and centering speaker faces to 9:16 vertical ratio' },
  { id: 'burn_subtitles', number: 6, name: 'Burning Subtitles', icon: '🔥', desc: 'Rendering animated word-by-word viral typography' }
];

export async function mount(container, params = {}) {
  cleanupFns = [];
  container.innerHTML = '';

  const videoId = params.videoId || params.id;
  if (!videoId) {
    showToast('No video ID provided', 'error');
    navigateTo('#upload');
    return;
  }

  let video = null;
  let overallProgress = 0;
  let currentStageNumber = 1;
  let isDone = false;
  let hasError = false;

  const markup = `
    <div class="page-container" style="max-width: 820px; margin: 0 auto;">
      <div class="flex items-center justify-between" style="margin-bottom: 2rem;">
        <div>
          <button id="btnBackToUpload" class="btn btn-ghost btn-sm" style="margin-bottom: 0.5rem; padding-left: 0;">
            ← Back to Upload
          </button>
          <h2 id="videoTitleDisplay">Processing Video...</h2>
          <p class="text-secondary text-sm" id="videoSubtitleDisplay">AI clipping pipeline in progress</p>
        </div>
        <div class="flex items-center gap-2">
          <button id="btnCancelProcess" class="btn btn-secondary btn-sm">Cancel</button>
        </div>
      </div>

      <!-- Overall Progress Card -->
      <div class="settings-card" style="margin-bottom: 2rem;">
        <div class="flex items-center justify-between" style="margin-bottom: 0.75rem;">
          <div class="flex items-center gap-2">
            <span class="spinner spinner-sm" id="pipelineSpinner"></span>
            <span class="font-semibold text-sm" id="overallStatusText">Running AI Pipeline...</span>
          </div>
          <span class="font-bold text-sm" id="overallPercentText">0%</span>
        </div>
        <div class="progress-bar progress-striped">
          <div class="progress-fill" id="overallProgressBar" style="width: 0%;"></div>
        </div>
        <div class="flex items-center justify-between" style="margin-top: 0.75rem; font-size: 0.8125rem;">
          <span class="text-muted" id="stageCounterText">Stage 1 of 6</span>
          <span class="text-secondary font-medium" id="liveActivityMessage">Starting engine...</span>
        </div>
      </div>

      <!-- Completion Banner (hidden by default) -->
      <div id="completionBanner" class="settings-card animate-fadeIn" style="display: none; border-color: rgba(16, 185, 129, 0.4); background: rgba(16, 185, 129, 0.08); margin-bottom: 2rem;">
        <div class="flex items-center justify-between flex-wrap gap-4">
          <div class="flex items-center gap-3">
            <div style="font-size: 2.25rem;">🎉</div>
            <div>
              <h3 style="color: #34d399;">Clips Ready!</h3>
              <p class="text-sm text-secondary" id="completionText">Successfully generated vertical clips with subtitles.</p>
            </div>
          </div>
          <button id="btnViewClips" class="btn btn-primary btn-lg">
            <span>View Generated Clips ✨</span>
          </button>
        </div>
      </div>

      <!-- Error Banner (hidden by default) -->
      <div id="errorBanner" class="settings-card animate-fadeIn" style="display: none; border-color: rgba(239, 68, 68, 0.4); background: rgba(239, 68, 68, 0.08); margin-bottom: 2rem;">
        <div class="flex items-center justify-between flex-wrap gap-4">
          <div class="flex items-center gap-3">
            <div style="font-size: 2rem;">⚠️</div>
            <div>
              <h3 style="color: #f87171;">Processing Failed</h3>
              <p class="text-sm text-secondary" id="errorTextMessage">An unexpected error occurred during processing.</p>
            </div>
          </div>
          <button id="btnRetryProcessing" class="btn btn-secondary">Retry Processing</button>
        </div>
      </div>

      <!-- Pipeline Stages Stepper -->
      <div class="progress-pipeline" id="pipelineStagesList">
        ${PIPELINE_STAGES.map(s => `
          <div class="pipeline-stage stage-waiting" id="stageRow_${s.id}" data-stage-num="${s.number}">
            <div class="stage-icon-box">${s.icon}</div>
            <div class="stage-info">
              <div class="stage-top">
                <span class="stage-name">${s.number}. ${s.name}</span>
                <span class="stage-badge waiting" id="badge_${s.id}">Waiting</span>
              </div>
              <p class="stage-message text-muted" id="msg_${s.id}">${s.desc}</p>
              <div class="progress-container" id="stageProgressWrap_${s.id}" style="display: none; margin-top: 0.65rem;">
                <div class="progress-bar">
                  <div class="progress-fill" id="stageProgressFill_${s.id}" style="width: 0%;"></div>
                </div>
              </div>
            </div>
          </div>
        `).join('')}
      </div>
    </div>
  `;

  const page = html(markup);
  container.appendChild(page);

  // References
  const videoTitleDisplay = qs('#videoTitleDisplay', page);
  const videoSubtitleDisplay = qs('#videoSubtitleDisplay', page);
  const overallProgressBar = qs('#overallProgressBar', page);
  const overallPercentText = qs('#overallPercentText', page);
  const overallStatusText = qs('#overallStatusText', page);
  const stageCounterText = qs('#stageCounterText', page);
  const liveActivityMessage = qs('#liveActivityMessage', page);
  const pipelineSpinner = qs('#pipelineSpinner', page);
  const completionBanner = qs('#completionBanner', page);
  const completionText = qs('#completionText', page);
  const btnViewClips = qs('#btnViewClips', page);
  const errorBanner = qs('#errorBanner', page);
  const errorTextMessage = qs('#errorTextMessage', page);
  const btnRetryProcessing = qs('#btnRetryProcessing', page);
  const btnBackToUpload = qs('#btnBackToUpload', page);
  const btnCancelProcess = qs('#btnCancelProcess', page);

  cleanupFns.push(on(btnBackToUpload, 'click', () => navigateTo('#upload')));
  cleanupFns.push(on(btnCancelProcess, 'click', () => {
    if (confirm('Cancel and return to upload? Processing may continue in background.')) {
      navigateTo('#upload');
    }
  }));

  cleanupFns.push(on(btnViewClips, 'click', () => {
    navigateTo(`#clips/${videoId}`);
  }));

  cleanupFns.push(on(btnRetryProcessing, 'click', async () => {
    errorBanner.style.display = 'none';
    hasError = false;
    try {
      await startProcessing(videoId);
      mount(container, { videoId });
    } catch (err) {
      showToast('Retry failed: ' + err.message, 'error');
    }
  }));

  // Fetch initial video info
  try {
    video = await fetchVideo(videoId);
    if (video) {
      videoTitleDisplay.textContent = video.original_filename || video.filename || 'Processing Video';
      videoSubtitleDisplay.textContent = `Mode: ${video.clip_mode || 'Best Overall'} • Target Duration: ${video.target_duration || 40}s`;

      if (video.status === 'completed') {
        showCompletion(video);
        return;
      }
    }
  } catch (err) {
    console.warn('Could not fetch initial video details:', err);
  }

  // Update UI on WebSocket message
  function handleProgressUpdate(data) {
    if (!data) return;

    if (data.error) {
      handlePipelineError(data.error);
      return;
    }

    const stageNum = data.stage_number || 1;
    const progress = Math.min(100, Math.max(0, Math.round(data.progress || 0)));
    const message = data.message || '';

    // Calculate weighted overall progress across 6 stages
    // If progress is given as 0-100 within current stage:
    const stageBaseProgress = ((stageNum - 1) / 6) * 100;
    const stagePortion = (progress / 100) * (100 / 6);
    overallProgress = Math.min(100, Math.round(stageBaseProgress + stagePortion));

    overallProgressBar.style.width = `${overallProgress}%`;
    overallPercentText.textContent = `${overallProgress}%`;
    stageCounterText.textContent = `Stage ${stageNum} of 6`;
    if (message) {
      liveActivityMessage.textContent = message;
    }

    // Update each stage row state
    PIPELINE_STAGES.forEach((stage) => {
      const stageRow = qs(`#stageRow_${stage.id}`, page);
      const badge = qs(`#badge_${stage.id}`, page);
      const msg = qs(`#msg_${stage.id}`, page);
      const pWrap = qs(`#stageProgressWrap_${stage.id}`, page);
      const pFill = qs(`#stageProgressFill_${stage.id}`, page);

      if (!stageRow) return;

      if (stage.number < stageNum) {
        // Stage completed
        stageRow.className = 'pipeline-stage completed';
        badge.className = 'stage-badge completed';
        badge.textContent = 'Completed ✓';
        if (pWrap) pWrap.style.display = 'none';
      } else if (stage.number === stageNum) {
        // Active stage
        stageRow.className = 'pipeline-stage active';
        badge.className = 'stage-badge active';
        badge.textContent = 'In Progress';
        if (message) msg.textContent = message;

        if (pWrap && pFill) {
          pWrap.style.display = 'block';
          pFill.style.width = `${progress}%`;
        }
      } else {
        // Future stage waiting
        stageRow.className = 'pipeline-stage';
        badge.className = 'stage-badge waiting';
        badge.textContent = 'Waiting';
        if (pWrap) pWrap.style.display = 'none';
      }
    });

    // Check completion condition
    if (data.stage === 'completed' || (stageNum === 6 && progress >= 100)) {
      showCompletion(data);
    }
  }

  function showCompletion(data) {
    if (isDone) return;
    isDone = true;

    overallProgress = 100;
    overallProgressBar.style.width = '100%';
    overallPercentText.textContent = '100%';
    pipelineSpinner.style.display = 'none';
    overallStatusText.textContent = 'All Stages Completed!';
    liveActivityMessage.textContent = 'Clips generated successfully!';

    PIPELINE_STAGES.forEach((stage) => {
      const stageRow = qs(`#stageRow_${stage.id}`, page);
      const badge = qs(`#badge_${stage.id}`, page);
      const pWrap = qs(`#stageProgressWrap_${stage.id}`, page);
      if (stageRow) stageRow.className = 'pipeline-stage completed';
      if (badge) {
        badge.className = 'stage-badge completed';
        badge.textContent = 'Completed ✓';
      }
      if (pWrap) pWrap.style.display = 'none';
    });

    if (data && data.clip_count) {
      completionText.textContent = `Generated ${data.clip_count} viral clips ready for preview, editing, and export!`;
    }

    completionBanner.style.display = 'block';
    showToast('Video processing complete! Clips ready.', 'success');
  }

  function handlePipelineError(errMsg) {
    hasError = true;
    pipelineSpinner.style.display = 'none';
    overallStatusText.textContent = 'Pipeline Interrupted';
    errorTextMessage.textContent = errMsg || 'An error occurred during video processing.';
    errorBanner.style.display = 'block';
    showToast('Processing error: ' + errMsg, 'error');
  }

  // Connect WebSocket
  closeWs = connectWebSocket(
    videoId,
    (msg) => handleProgressUpdate(msg),
    (err) => console.warn('WebSocket connection note:', err),
    () => console.log('WebSocket closed')
  );

  // Set initial active stage 1
  handleProgressUpdate({ stage: 'extract_audio', stage_number: 1, progress: 15, message: 'Extracting audio track from video file...' });
}

export function unmount() {
  if (closeWs) {
    closeWs();
    closeWs = null;
  }
  cleanupFns.forEach(fn => fn());
  cleanupFns = [];
}
