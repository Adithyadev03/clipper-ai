/**
 * ClipperAI — API Client
 */

import { showToast } from './utils/dom.js';

const API_BASE = '/api';

/**
 * Helper to handle fetch responses and error extraction
 */
async function request(url, options = {}) {
  try {
    const res = await fetch(url, {
      headers: {
        'Accept': 'application/json',
        ...(options.headers || {})
      },
      ...options
    });

    if (!res.ok) {
      let errMsg = `Request failed: ${res.status} ${res.statusText}`;
      try {
        const errorJson = await res.json();
        if (errorJson && (errorJson.detail || errorJson.message || errorJson.error)) {
          errMsg = errorJson.detail || errorJson.message || errorJson.error;
        }
      } catch {
        // Response wasn't JSON
      }
      throw new Error(errMsg);
    }

    // If 204 No Content
    if (res.status === 204) {
      return null;
    }

    return await res.json();
  } catch (err) {
    console.error(`API Error on [${options.method || 'GET'}] ${url}:`, err);
    throw err;
  }
}

/**
 * Upload a video file using XMLHttpRequest to track accurate progress
 * @param {File} file
 * @param {(progress: { loaded: number, total: number, percent: number, speed: number }) => void} [onProgress]
 * @returns {Promise<object>} Video metadata object
 */
export function uploadVideo(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const formData = new FormData();
    formData.append('file', file);

    const startTime = Date.now();
    let lastLoaded = 0;
    let lastTime = startTime;

    if (xhr.upload && onProgress) {
      xhr.upload.addEventListener('progress', (e) => {
        if (e.lengthComputable) {
          const now = Date.now();
          const timeDelta = (now - lastTime) / 1000;
          let speed = 0;

          if (timeDelta > 0.3) {
            speed = (e.loaded - lastLoaded) / timeDelta;
            lastLoaded = e.loaded;
            lastTime = now;
          }

          const percent = Math.min(100, Math.round((e.loaded / e.total) * 100));
          onProgress({
            loaded: e.loaded,
            total: e.total,
            percent,
            speed
          });
        }
      });
    }

    xhr.addEventListener('load', () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          const response = JSON.parse(xhr.responseText);
          resolve(response);
        } catch {
          resolve({ status: 'success' });
        }
      } else {
        let errMsg = `Upload failed with status ${xhr.status}`;
        try {
          const errData = JSON.parse(xhr.responseText);
          errMsg = errData.detail || errData.message || errMsg;
        } catch {}
        showToast(errMsg, 'error');
        reject(new Error(errMsg));
      }
    });

    xhr.addEventListener('error', () => {
      const errMsg = 'Upload failed due to network error.';
      showToast(errMsg, 'error');
      reject(new Error(errMsg));
    });

    xhr.addEventListener('abort', () => {
      reject(new Error('Upload aborted'));
    });

    xhr.open('POST', `${API_BASE}/upload`);
    xhr.send(formData);
  });
}

/**
 * Fetch all uploaded videos
 * @returns {Promise<Array<object>>}
 */
export async function fetchVideos() {
  try {
    return await request(`${API_BASE}/videos`);
  } catch (err) {
    showToast(`Failed to load videos: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Fetch details of a single video
 * @param {string} id
 * @returns {Promise<object>}
 */
export async function fetchVideo(id) {
  try {
    return await request(`${API_BASE}/videos/${id}`);
  } catch (err) {
    showToast(`Failed to fetch video: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Delete a video by ID
 * @param {string} id
 * @returns {Promise<void>}
 */
export async function deleteVideo(id) {
  try {
    const res = await request(`${API_BASE}/videos/${id}`, { method: 'DELETE' });
    showToast('Video deleted successfully', 'success');
    return res;
  } catch (err) {
    showToast(`Failed to delete video: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Start processing pipeline on a video
 * @param {string} videoId
 * @param {string} mode
 * @param {number} targetDuration
 * @returns {Promise<object>}
 */
export async function startProcessing(
  videoId,
  mode = 'best_overall',
  targetDuration = 40,
  framingMode = 'crop',
  censorProfanity = false,
  screenShake = true,
  animatedEmojis = true
) {
  try {
    return await request(`${API_BASE}/videos/${videoId}/process`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        mode,
        target_duration: targetDuration,
        framing_mode: framingMode,
        censor_profanity: censorProfanity,
        screen_shake: screenShake,
        animated_emojis: animatedEmojis
      })
    });
  } catch (err) {
    showToast(`Failed to start processing: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Fetch transcript for a video
 * @param {string} videoId
 * @returns {Promise<object>}
 */
export async function fetchTranscript(videoId) {
  try {
    return await request(`${API_BASE}/videos/${videoId}/transcript`);
  } catch (err) {
    showToast(`Failed to fetch transcript: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Fetch all clips generated for a video
 * @param {string} videoId
 * @returns {Promise<Array<object>>}
 */
export async function fetchClips(videoId) {
  try {
    return await request(`${API_BASE}/videos/${videoId}/clips`);
  } catch (err) {
    showToast(`Failed to fetch clips: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Fetch a single clip by ID
 * @param {string} id
 * @returns {Promise<object>}
 */
export async function fetchClip(id) {
  try {
    return await request(`${API_BASE}/clips/${id}`);
  } catch (err) {
    showToast(`Failed to fetch clip details: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Update clip fields (title, description, start_time, end_time, subtitle_preset, etc.)
 * @param {string} id
 * @param {object} data
 * @returns {Promise<object>}
 */
export async function updateClip(id, data) {
  try {
    return await request(`${API_BASE}/clips/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data)
    });
  } catch (err) {
    showToast(`Failed to update clip: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Trigger regeneration of a clip with current settings
 * @param {string} id
 * @returns {Promise<object>}
 */
export async function regenerateClip(id) {
  try {
    const res = await request(`${API_BASE}/clips/${id}/regenerate`, {
      method: 'POST'
    });
    showToast('Regenerating clip...', 'info');
    return res;
  } catch (err) {
    showToast(`Failed to regenerate clip: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Re-analyze hook ingredients (sarcasm, seriousness, tension, etc.) for a single clip
 * @param {string} id
 * @returns {Promise<object>}
 */
export async function analyzeClipHook(id) {
  try {
    const res = await request(`${API_BASE}/clips/${id}/analyze-hook`, {
      method: 'POST'
    });
    showToast('Hook & tone analysis updated', 'success');
    return res;
  } catch (err) {
    showToast(`Failed to analyze hook: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Re-analyze hook ingredients for all clips of a video
 * @param {string} videoId
 * @returns {Promise<Array<object>>}
 */
export async function reanalyzeVideoHooks(videoId) {
  try {
    const res = await request(`${API_BASE}/videos/${videoId}/reanalyze-hooks`, {
      method: 'POST'
    });
    showToast('All clips re-analyzed with latest hook intelligence', 'success');
    return res;
  } catch (err) {
    showToast(`Failed to re-analyze hooks: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Generate viral titles and platform-optimized hashtags for a clip
 * @param {string} clipId
 * @param {string} [platform='youtube']
 * @returns {Promise<object>}
 */
export async function generateClipMetadata(clipId, platform = 'youtube') {
  try {
    const res = await request(`${API_BASE}/clips/${clipId}/generate-metadata?platform=${platform}`, {
      method: 'POST'
    });
    return res;
  } catch (err) {
    showToast(`Failed to generate titles: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Fetch ready-to-copy social kit packages
 * @param {string} clipId
 * @param {string} [platform='youtube']
 * @returns {Promise<object>}
 */
export async function fetchClipSocialKit(clipId, platform = 'youtube') {
  try {
    return await request(`${API_BASE}/clips/${clipId}/social-kit?platform=${platform}`);
  } catch (err) {
    showToast(`Failed to load social kit: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Get video stream URL for preview
 * @param {string} clipId
 * @returns {string}
 */
export function getClipStreamUrl(clipId) {
  return `${API_BASE}/clips/${clipId}/stream`;
}

/**
 * Get thumbnail image URL
 * @param {string} clipId
 * @returns {string}
 */
export function getClipThumbnailUrl(clipId) {
  return `${API_BASE}/clips/${clipId}/thumbnail`;
}

/**
 * Trigger single clip download in browser
 * @param {string} id
 * @param {string} [filename]
 */
export function downloadClip(id, filename) {
  const downloadUrl = `${API_BASE}/clips/${id}/download`;
  const a = document.createElement('a');
  a.href = downloadUrl;
  if (filename) {
    a.download = filename.endsWith('.mp4') ? filename : `${filename}.mp4`;
  } else {
    a.download = `clip_${id}.mp4`;
  }
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/**
 * Export selected clips as a ZIP archive
 * @param {Array<string>} clipIds
 * @returns {Promise<void>}
 */
export async function exportClips(clipIds) {
  if (!clipIds || clipIds.length === 0) {
    showToast('No clips selected for export', 'info');
    return;
  }

  showToast('Preparing ZIP export...', 'info');

  try {
    const response = await fetch(`${API_BASE}/clips/export`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ clip_ids: clipIds })
    });

    if (!response.ok) {
      throw new Error(`Export failed: ${response.statusText}`);
    }

    const blob = await response.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `clipperai_clips_${Date.now()}.zip`;
    document.body.appendChild(a);
    a.click();
    window.URL.revokeObjectURL(url);
    a.remove();
    showToast('Download started!', 'success');
  } catch (err) {
    showToast(`Export failed: ${err.message}`, 'error');
    throw err;
  }
}

/**
 * Establish WebSocket connection for real-time video processing updates
 * @param {string} videoId
 * @param {(data: { stage: string, stage_number: number, total_stages: number, progress: number, message: string, clip_count: number, current_clip: number, error: string }) => void} onMessage
 * @param {(err: Event) => void} [onError]
 * @param {(event: CloseEvent) => void} [onClose]
 * @returns {() => void} Function to close the connection
 */
export function connectWebSocket(videoId, onMessage, onError, onClose) {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const wsUrl = `${protocol}//${window.location.host}/ws/${videoId}`;
  
  let ws = null;
  let isClosedIntentionally = false;

  try {
    ws = new WebSocket(wsUrl);

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (onMessage) onMessage(data);
      } catch (err) {
        console.error('Failed to parse WebSocket message:', err, event.data);
      }
    };

    ws.onerror = (err) => {
      console.warn('WebSocket error:', err);
      if (onError) onError(err);
    };

    ws.onclose = (event) => {
      if (onClose) onClose(event);
    };
  } catch (err) {
    console.error('Failed to initialize WebSocket:', err);
    if (onError) onError(err);
  }

  return () => {
    isClosedIntentionally = true;
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      ws.close();
    }
  };
}
