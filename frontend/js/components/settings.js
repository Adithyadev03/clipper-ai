/**
 * ClipperAI — Settings Page Component
 */

import { getState, setState } from '../state.js';
import { html, qs, on, showToast } from '../utils/dom.js';

let cleanupFns = [];

export function mount(container) {
  cleanupFns = [];
  container.innerHTML = '';

  const currentSettings = getState('settings') || {};

  const markup = `
    <div class="settings-container page-container">
      <div class="section-header">
        <h1 style="margin-bottom: 0.5rem;">Settings & Preferences</h1>
        <p class="section-subtitle">Configure AI model providers, default clipping parameters, and subtitle styling.</p>
      </div>

      <!-- API Configuration Section -->
      <div class="settings-card">
        <div class="settings-card-header flex items-center justify-between">
          <div>
            <h3>API Configuration</h3>
            <p class="text-secondary text-sm">OpenAI credentials for moment detection and Whisper transcription.</p>
          </div>
          <span class="badge ${currentSettings.openai_api_key ? 'badge-motivational' : 'badge-neutral'}" id="apiKeyStatusBadge">
            ${currentSettings.openai_api_key ? 'Key Configured ✅' : 'Not Set ❌'}
          </span>
        </div>

        <div class="form-group">
          <label class="form-label" for="settingApiKey">
            <span>OpenAI API Key</span>
            <span class="text-xs text-muted">sk-...</span>
          </label>
          <div class="key-input-wrapper">
            <input type="password" id="settingApiKey" class="input" placeholder="sk-..." value="${currentSettings.openai_api_key || ''}" autocomplete="off" style="padding-right: 42px;">
            <button type="button" id="btnToggleKeyVisibility" class="key-toggle-btn" aria-label="Toggle API Key visibility">👁️</button>
          </div>
          <span class="form-hint">Your API key is stored safely in your local browser and used for AI moment reasoning.</span>
        </div>
      </div>

      <!-- Transcription Engine -->
      <div class="settings-card">
        <div class="settings-card-header">
          <h3>Transcription Engine</h3>
          <p class="text-secondary text-sm">Select the Whisper speech-to-text model for word timestamp accuracy.</p>
        </div>

        <div class="form-group">
          <label class="form-label" for="settingWhisperModel">Whisper Model</label>
          <select id="settingWhisperModel" class="select">
            <option value="tiny" ${currentSettings.whisper_model === 'tiny' ? 'selected' : ''}>tiny — Fastest, minimal RAM (~1 GB), lower accuracy</option>
            <option value="base" ${currentSettings.whisper_model === 'base' || !currentSettings.whisper_model ? 'selected' : ''}>base — Balanced speed & accuracy (Recommended)</option>
            <option value="small" ${currentSettings.whisper_model === 'small' ? 'selected' : ''}>small — High accuracy, moderate processing time</option>
            <option value="medium" ${currentSettings.whisper_model === 'medium' ? 'selected' : ''}>medium — Maximum accuracy, requires 5GB+ RAM</option>
          </select>
          <span class="form-hint">Runs locally or via API depending on your backend configuration.</span>
        </div>
      </div>

      <!-- Defaults Section -->
      <div class="settings-card">
        <div class="settings-card-header">
          <h3>Clipping & Style Defaults</h3>
          <p class="text-secondary text-sm">Default values applied when importing new long-form videos.</p>
        </div>

        <div class="form-group">
          <label class="form-label" for="settingDefaultPreset">Default Subtitle Preset</label>
          <select id="settingDefaultPreset" class="select">
            <option value="classic_white" ${currentSettings.default_subtitle_preset === 'classic_white' ? 'selected' : ''}>Classic White — Clean white text with dark drop shadow</option>
            <option value="bold_viral" ${currentSettings.default_subtitle_preset === 'bold_viral' ? 'selected' : ''}>Bold Viral — Yellow impact style with black stroke</option>
            <option value="minimal_clean" ${currentSettings.default_subtitle_preset === 'minimal_clean' ? 'selected' : ''}>Minimal Clean — Subtle modern sans-serif</option>
            <option value="highlighted_words" ${currentSettings.default_subtitle_preset === 'highlighted_words' ? 'selected' : ''}>Word Highlights — Dynamic animated word pop</option>
            <option value="podcast_style" ${currentSettings.default_subtitle_preset === 'podcast_style' ? 'selected' : ''}>Podcast Style — Translucent dark box with cyan accents</option>
          </select>
        </div>

        <div class="form-group">
          <div class="flex items-center justify-between" style="margin-bottom: 0.35rem;">
            <label class="form-label" for="settingDefaultDuration" style="margin-bottom: 0;">Default Target Duration</label>
            <span class="font-bold text-sm text-primary" id="durationValueDisplay">${currentSettings.default_clip_duration || 40}s</span>
          </div>
          <input type="range" id="settingDefaultDuration" min="15" max="90" step="5" value="${currentSettings.default_clip_duration || 40}" style="width: 100%; accent-color: var(--accent-primary); cursor: pointer;">
          <div class="flex justify-between text-xs text-muted" style="margin-top: 0.25rem;">
            <span>15s (Shorts)</span>
            <span>40s (Optimal)</span>
            <span>90s (Longer)</span>
          </div>
        </div>
      </div>

      <!-- Save CTA -->
      <div class="flex items-center justify-end gap-3" style="margin-top: 1rem;">
        <button id="btnResetSettings" class="btn btn-secondary">Reset to Defaults</button>
        <button id="btnSaveSettings" class="btn btn-primary btn-lg" style="min-width: 160px;">
          <span>Save Changes</span>
        </button>
      </div>
    </div>
  `;

  const page = html(markup);
  container.appendChild(page);

  // References
  const settingApiKey = qs('#settingApiKey', page);
  const btnToggleKey = qs('#btnToggleKeyVisibility', page);
  const apiKeyStatusBadge = qs('#apiKeyStatusBadge', page);
  const settingWhisperModel = qs('#settingWhisperModel', page);
  const settingDefaultPreset = qs('#settingDefaultPreset', page);
  const settingDefaultDuration = qs('#settingDefaultDuration', page);
  const durationValueDisplay = qs('#durationValueDisplay', page);
  const btnSaveSettings = qs('#btnSaveSettings', page);
  const btnResetSettings = qs('#btnResetSettings', page);

  // Toggle API key visibility
  let isKeyVisible = false;
  cleanupFns.push(on(btnToggleKey, 'click', () => {
    isKeyVisible = !isKeyVisible;
    settingApiKey.type = isKeyVisible ? 'text' : 'password';
    btnToggleKey.textContent = isKeyVisible ? '🙈' : '👁️';
  }));

  // Update duration slider display
  cleanupFns.push(on(settingDefaultDuration, 'input', (e) => {
    durationValueDisplay.textContent = `${e.target.value}s`;
  }));

  // Save Settings
  cleanupFns.push(on(btnSaveSettings, 'click', () => {
    const updated = {
      openai_api_key: settingApiKey.value.trim(),
      whisper_model: settingWhisperModel.value,
      default_subtitle_preset: settingDefaultPreset.value,
      default_clip_duration: parseInt(settingDefaultDuration.value, 10) || 40
    };

    setState('settings', updated);

    // Update status badge
    if (updated.openai_api_key) {
      apiKeyStatusBadge.className = 'badge badge-motivational';
      apiKeyStatusBadge.textContent = 'Key Configured ✅';
    } else {
      apiKeyStatusBadge.className = 'badge badge-neutral';
      apiKeyStatusBadge.textContent = 'Not Set ❌';
    }

    showToast('Settings saved successfully!', 'success');
  }));

  // Reset Settings
  cleanupFns.push(on(btnResetSettings, 'click', () => {
    if (confirm('Reset all settings to default values?')) {
      const defaults = {
        openai_api_key: '',
        whisper_model: 'base',
        default_subtitle_preset: 'classic_white',
        default_clip_duration: 40
      };
      setState('settings', defaults);
      mount(container);
      showToast('Settings reset to defaults', 'info');
    }
  }));
}

export function unmount() {
  cleanupFns.forEach(fn => fn());
  cleanupFns = [];
}
