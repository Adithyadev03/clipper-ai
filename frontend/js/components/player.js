/**
 * ClipperAI — Reusable Video Player Component
 */

import { formatDuration } from '../utils/format.js';
import { html, qs, on } from '../utils/dom.js';

/**
 * Create a custom-styled video player inside a container
 * @param {HTMLElement} container
 * @param {string} src
 * @param {object} [options={}]
 * @returns {object} Player controller instance
 */
export function createPlayer(container, src, options = {}) {
  // Clear any existing contents
  container.innerHTML = '';

  const playerMarkup = `
    <div class="video-player-container ${options.aspectRatio === '16:9' ? 'landscape' : ''}" tabindex="0">
      <video class="video-player-element" playsinline preload="metadata">
        <source src="${src}" type="video/mp4">
        Your browser does not support the video tag.
      </video>

      <!-- Video Progress Bar Overlay Preview -->
      <div class="video-progress-overlay" style="display: none;">
        <div class="video-progress-track">
          <div class="video-progress-fill"></div>
        </div>
        <div class="video-progress-dots" style="display: none;"></div>
      </div>

      <button class="video-big-play" aria-label="Play video">▶</button>

      <div class="video-controls">
        <div class="video-seek-bar">
          <div class="video-seek-fill">
            <div class="video-seek-handle"></div>
          </div>
        </div>

        <div class="video-controls-row">
          <div class="flex items-center gap-2">
            <button class="video-control-btn btn-play-pause" aria-label="Play/Pause">▶</button>
            <div class="video-time">
              <span class="video-time-current">0:00</span> / <span class="video-time-duration">0:00</span>
            </div>
          </div>

          <div class="flex items-center gap-2">
            <button class="video-control-btn btn-mute" aria-label="Mute/Unmute">🔊</button>
            <input type="range" class="volume-slider" min="0" max="1" step="0.05" value="1" style="width: 60px; accent-color: var(--accent-primary); cursor: pointer;" aria-label="Volume">
            <button class="video-control-btn btn-fullscreen" aria-label="Toggle Fullscreen">⛶</button>
          </div>
        </div>
      </div>
    </div>
  `;

  const playerEl = html(playerMarkup);
  container.appendChild(playerEl);

  const video = qs('video', playerEl);
  const bigPlayBtn = qs('.video-big-play', playerEl);
  const playPauseBtn = qs('.btn-play-pause', playerEl);
  const timeCurrent = qs('.video-time-current', playerEl);
  const timeDuration = qs('.video-time-duration', playerEl);
  const seekBar = qs('.video-seek-bar', playerEl);
  const seekFill = qs('.video-seek-fill', playerEl);
  const muteBtn = qs('.btn-mute', playerEl);
  const volumeSlider = qs('.volume-slider', playerEl);
  const fullscreenBtn = qs('.btn-fullscreen', playerEl);
  const pbarOverlay = qs('.video-progress-overlay', playerEl);
  const pbarTrack = qs('.video-progress-track', playerEl);
  const pbarFill = qs('.video-progress-fill', playerEl);
  const pbarDots = qs('.video-progress-dots', playerEl);

  let currentProgressBar = {
    style: options.progressBarStyle || 'smooth',
    color: options.progressBarColor || '#6366F1',
    height: options.progressBarHeight || 10
  };

  function renderProgressBarUI() {
    if (!pbarOverlay) return;
    if (!currentProgressBar.style || currentProgressBar.style === 'none') {
      pbarOverlay.style.display = 'none';
      return;
    }
    pbarOverlay.style.display = 'block';

    if (currentProgressBar.style === 'dots') {
      pbarTrack.style.display = 'none';
      pbarDots.style.display = 'flex';
      if (pbarDots.children.length !== 10) {
        pbarDots.innerHTML = Array.from({ length: 10 }).map((_, i) =>
          `<div class="pbar-dot" data-index="${i}"></div>`
        ).join('');
      }
      pbarDots.querySelectorAll('.pbar-dot').forEach(d => {
        d.style.height = `${currentProgressBar.height}px`;
      });
    } else {
      pbarDots.style.display = 'none';
      pbarTrack.style.display = 'block';
      pbarTrack.style.height = `${currentProgressBar.height}px`;
      pbarFill.style.backgroundColor = currentProgressBar.color;
      pbarFill.style.boxShadow = `0 0 8px ${currentProgressBar.color}88`;
    }
    updateProgressBarPlayback(video.currentTime, video.duration || 0);
  }

  function updateProgressBarPlayback(cur, dur) {
    if (!pbarOverlay || !currentProgressBar.style || currentProgressBar.style === 'none') return;
    const progress = dur > 0 ? Math.min(1, Math.max(0, cur / dur)) : 0;
    if (currentProgressBar.style === 'dots') {
      const activeCount = Math.floor(progress * 10);
      const dots = pbarDots.querySelectorAll('.pbar-dot');
      dots.forEach((d, i) => {
        if (i <= activeCount && progress > 0) {
          d.classList.add('active');
          d.style.backgroundColor = currentProgressBar.color;
          d.style.boxShadow = `0 0 6px ${currentProgressBar.color}aa`;
        } else {
          d.classList.remove('active');
          d.style.backgroundColor = '';
          d.style.boxShadow = '';
        }
      });
    } else {
      pbarFill.style.width = `${progress * 100}%`;
    }
  }

  renderProgressBarUI();

  const timeUpdateCallbacks = new Set();
  const cleanupFns = [];

  // Update controls state based on playback
  function updatePlayState() {
    if (video.paused || video.ended) {
      bigPlayBtn.style.display = 'flex';
      playPauseBtn.textContent = '▶';
    } else {
      bigPlayBtn.style.display = 'none';
      playPauseBtn.textContent = '⏸';
    }
  }

  function togglePlay() {
    if (video.paused || video.ended) {
      video.play().catch(e => console.warn('Play interrupted:', e));
    } else {
      video.pause();
    }
  }

  // Handle time updates
  function handleTimeUpdate() {
    const cur = video.currentTime;
    const dur = video.duration || 0;
    timeCurrent.textContent = formatDuration(cur);

    if (dur > 0) {
      const pct = Math.min(100, Math.max(0, (cur / dur) * 100));
      seekFill.style.width = `${pct}%`;
    }

    updateProgressBarPlayback(cur, dur);

    timeUpdateCallbacks.forEach(cb => {
      try {
        cb(cur, dur);
      } catch (err) {
        console.error('Time update listener error:', err);
      }
    });
  }

  function handleLoadedMetadata() {
    timeDuration.textContent = formatDuration(video.duration || 0);
  }

  // Seeking
  function handleSeek(e) {
    const rect = seekBar.getBoundingClientRect();
    const pos = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    if (video.duration) {
      video.currentTime = pos * video.duration;
    }
  }

  let isDraggingSeek = false;
  cleanupFns.push(on(seekBar, 'mousedown', (e) => {
    isDraggingSeek = true;
    handleSeek(e);
  }));

  cleanupFns.push(on(window, 'mousemove', (e) => {
    if (isDraggingSeek) {
      handleSeek(e);
    }
  }));

  cleanupFns.push(on(window, 'mouseup', () => {
    isDraggingSeek = false;
  }));

  // Volume
  function handleVolumeChange() {
    video.volume = parseFloat(volumeSlider.value);
    video.muted = video.volume === 0;
    updateVolumeIcon();
  }

  function toggleMute() {
    video.muted = !video.muted;
    if (video.muted) {
      volumeSlider.value = '0';
    } else {
      volumeSlider.value = String(video.volume || 1);
    }
    updateVolumeIcon();
  }

  function updateVolumeIcon() {
    if (video.muted || video.volume === 0) {
      muteBtn.textContent = '🔇';
    } else if (video.volume < 0.5) {
      muteBtn.textContent = '🔉';
    } else {
      muteBtn.textContent = '🔊';
    }
  }

  // Fullscreen
  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      if (playerEl.requestFullscreen) {
        playerEl.requestFullscreen();
      }
    } else {
      if (document.exitFullscreen) {
        document.exitFullscreen();
      }
    }
  }

  // Keyboard controls
  function handleKeyDown(e) {
    // Only handle if player is focused or contains active element, or when not typing in inputs
    const active = document.activeElement;
    if (active && (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA')) {
      return;
    }

    if (e.code === 'Space') {
      e.preventDefault();
      togglePlay();
    } else if (e.code === 'ArrowLeft') {
      e.preventDefault();
      video.currentTime = Math.max(0, video.currentTime - 5);
    } else if (e.code === 'ArrowRight') {
      e.preventDefault();
      video.currentTime = Math.min(video.duration || Infinity, video.currentTime + 5);
    } else if (e.code === 'KeyM') {
      e.preventDefault();
      toggleMute();
    } else if (e.code === 'KeyF') {
      e.preventDefault();
      toggleFullscreen();
    }
  }

  // Attach event listeners
  cleanupFns.push(on(video, 'play', updatePlayState));
  cleanupFns.push(on(video, 'pause', updatePlayState));
  cleanupFns.push(on(video, 'timeupdate', handleTimeUpdate));
  cleanupFns.push(on(video, 'loadedmetadata', handleLoadedMetadata));
  cleanupFns.push(on(video, 'click', togglePlay));

  cleanupFns.push(on(bigPlayBtn, 'click', togglePlay));
  cleanupFns.push(on(playPauseBtn, 'click', togglePlay));
  cleanupFns.push(on(muteBtn, 'click', toggleMute));
  cleanupFns.push(on(volumeSlider, 'input', handleVolumeChange));
  cleanupFns.push(on(fullscreenBtn, 'click', toggleFullscreen));
  cleanupFns.push(on(window, 'keydown', handleKeyDown));

  updatePlayState();

  // Return controller object
  return {
    play: () => video.play(),
    pause: () => video.pause(),
    seek: (time) => {
      if (typeof time === 'number' && !isNaN(time)) {
        video.currentTime = Math.max(0, Math.min(video.duration || Infinity, time));
      }
    },
    getCurrentTime: () => video.currentTime,
    getDuration: () => video.duration || 0,
    onTimeUpdate: (cb) => {
      timeUpdateCallbacks.add(cb);
      return () => timeUpdateCallbacks.delete(cb);
    },
    setSrc: (newSrc) => {
      video.src = newSrc;
      video.load();
    },
    setProgressBarOptions: (opts) => {
      if (opts) {
        Object.assign(currentProgressBar, opts);
        renderProgressBarUI();
      }
    },
    destroy: () => {
      cleanupFns.forEach(fn => fn());
      timeUpdateCallbacks.clear();
      video.pause();
      video.src = '';
      playerEl.remove();
    }
  };
}
