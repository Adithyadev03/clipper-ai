/**
 * ClipperAI — Clip Editor Component
 */

import { fetchClip, updateClip, regenerateClip, downloadClip, getClipStreamUrl, fetchClips, analyzeClipHook, generateClipMetadata, fetchClipSocialKit } from '../api.js';
import { createPlayer } from './player.js';
import { formatDuration, formatTimestamp } from '../utils/format.js';
import { html, qs, qsa, on, showToast, escapeHtml } from '../utils/dom.js';
import { getState, setState } from '../state.js';
import { navigateTo } from '../app.js';

let cleanupFns = [];
let playerInstance = null;

const SUBTITLE_PRESETS = [
  { id: 'cyber_vice', title: '🌴 Cyber Vice', previewHtml: '<span style="color:#22d3ee; font-family:Impact,sans-serif; text-shadow:-1px -1px 0 #ec4899, 1px -1px 0 #ec4899, -1px 1px 0 #ec4899, 1px 1px 0 #ec4899; font-size:0.95rem; letter-spacing:1px;">VICE CITY</span>' },
  { id: 'classic_white', title: 'Classic White', previewHtml: '<span style="color:#ffffff; text-shadow:0 2px 4px rgba(0,0,0,0.8);">Clean White</span>' },
  { id: 'bold_viral', title: 'Bold Viral', previewHtml: '<span style="color:#facc15; font-family:Impact,sans-serif; text-shadow:-1px -1px 0 #000, 1px -1px 0 #000, -1px 1px 0 #000, 1px 1px 0 #000; font-size:1rem;">VIRAL HOOK</span>' },
  { id: 'minimal_clean', title: 'Minimal Clean', previewHtml: '<span style="color:#cbd5e1; font-size:0.8rem; font-weight:400;">Subtle modern</span>' },
  { id: 'highlighted_words', title: 'Word Highlights', previewHtml: '<span style="color:#ffffff;">Key <span style="background:#facc15; color:#000; padding:1px 4px; border-radius:3px;">Word</span> Pop</span>' },
  { id: 'podcast_style', title: 'Podcast Style', previewHtml: '<span style="background:rgba(0,0,0,0.85); color:#38bdf8; padding:2px 6px; border-radius:4px;">Studio Box</span>' }
];

export async function mount(container, params = {}) {
  cleanupFns = [];
  container.innerHTML = '';

  const clipId = params.clipId || params.id;
  if (!clipId) {
    showToast('No clip ID provided', 'error');
    navigateTo('#upload');
    return;
  }

  let clip = null;
  let allClips = [];
  let isSaving = false;
  let isRegenerating = false;
  let saveDebounceTimer = null;

  const markup = `
    <div class="page-container">
      <!-- Top Bar -->
      <div class="flex items-center justify-between flex-wrap gap-4" style="margin-bottom: 1.5rem;">
        <div class="flex items-center gap-3">
          <button id="btnBackToClips" class="btn btn-ghost btn-sm">
            ← Back to Clips
          </button>
          <span class="text-muted">|</span>
          <h2 id="clipTitleHeading" style="font-size: 1.25rem; font-weight: 600;">Clip Editor</h2>
        </div>

        <div class="flex items-center gap-2">
          <button id="btnPrevClip" class="btn btn-secondary btn-sm" title="Previous Clip" disabled>◀ Prev Clip</button>
          <button id="btnNextClip" class="btn btn-secondary btn-sm" title="Next Clip" disabled>Next Clip ▶</button>
          <button id="btnDownloadCurrent" class="btn btn-secondary btn-sm">⬇️ Download</button>
          <button id="btnRegenerateCurrent" class="btn btn-primary btn-sm">🔄 Regenerate Clip</button>
        </div>
      </div>

      <!-- Main Editor Layout -->
      <div class="editor-layout">
        <!-- Left Panel: Video & Interactive Timeline -->
        <div class="editor-left">
          <div id="videoContainer" style="width: 100%;">
            <!-- Player gets mounted here -->
            <div class="skeleton" style="width: 100%; aspect-ratio: 9/16; max-height: 580px; border-radius: var(--radius-card);"></div>
          </div>

          <!-- Interactive Trim Timeline -->
          <div class="timeline-card">
            <div class="timeline-header">
              <span class="font-semibold text-sm">⏱️ Clip Boundaries</span>
              <span class="text-xs text-muted" id="timelineDurationDisplay">0:00 - 0:00 (0s)</span>
            </div>

            <!-- Simulated audio waveform track -->
            <div class="timeline-track-container" id="timelineTrack">
              <div class="timeline-waveform-sim">
                ${Array.from({ length: 60 }).map(() => {
                  const h = Math.floor(Math.random() * 70) + 20;
                  return `<div class="waveform-bar" style="height: ${h}%;"></div>`;
                }).join('')}
              </div>
              <div class="timeline-clip-range" id="timelineRange" style="left: 0%; width: 100%;">
                <div class="timeline-handle handle-start" id="handleStart" title="Drag to adjust start time"></div>
                <div class="timeline-handle handle-end" id="handleEnd" title="Drag to adjust end time"></div>
              </div>
              <div class="timeline-playhead" id="timelinePlayhead" style="left: 0%;"></div>
            </div>

            <div class="timeline-inputs">
              <div class="timeline-input-group">
                <label class="text-xs text-muted">Start Time (seconds)</label>
                <input type="number" step="0.5" id="inputStartTime" class="input text-sm" min="0">
              </div>
              <div class="timeline-input-group">
                <label class="text-xs text-muted">End Time (seconds)</label>
                <input type="number" step="0.5" id="inputEndTime" class="input text-sm" min="0">
              </div>
            </div>
          </div>
        </div>

        <!-- Right Panel: Form Controls -->
        <div class="editor-right">
          <!-- Metadata Summary Row -->
          <div class="flex items-center justify-between" style="padding-bottom: 0.75rem; border-bottom: 1px solid var(--border-color);">
            <div class="flex items-center gap-2">
              <span class="badge" id="clipCategoryBadge">Viral</span>
              <span class="score-indicator score-high" id="clipScoreIndicator">★ 8.5/10</span>
            </div>
            <span class="text-xs text-muted" id="autoSaveIndicator">✓ Saved</span>
          </div>

          <!-- YouTube & Social Upload Kit Box -->
          <div class="upload-kit-card" style="background: linear-gradient(135deg, rgba(99, 102, 241, 0.08) 0%, rgba(168, 85, 247, 0.05) 100%); border: 1px solid rgba(124, 58, 237, 0.35); border-radius: var(--radius-card); padding: 1.15rem; margin-top: 1rem; margin-bottom: 1.25rem;">
            <div class="flex items-center justify-between flex-wrap gap-2" style="margin-bottom: 0.85rem;">
              <div class="flex items-center gap-2">
                <span style="font-size: 1.2rem;">🚀</span>
                <div>
                  <h4 style="font-size: 0.95rem; font-weight: 700; margin: 0; color: #fff;">YouTube & Social Upload Kit</h4>
                  <p class="text-xs text-muted" style="margin: 0;">Auto-generated titles, tags & ready-to-copy description</p>
                </div>
              </div>
              <div class="flex items-center gap-1">
                <button type="button" id="btnRerollTitles" class="btn btn-secondary btn-sm" style="font-size: 0.75rem; padding: 3px 9px;" title="Generate 4 fresh title variations and hashtags">
                  🔄 Re-roll
                </button>
              </div>
            </div>

            <!-- Platform Selector Tabs -->
            <div class="flex items-center gap-1.5" style="margin-bottom: 0.85rem; border-bottom: 1px solid rgba(255, 255, 255, 0.08); padding-bottom: 0.65rem;">
              <button type="button" class="platform-tab-btn active" data-platform="youtube" style="background: rgba(239, 68, 68, 0.22); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.5); border-radius: 6px; padding: 4px 10px; font-size: 0.75rem; font-weight: 600; cursor: pointer;">
                ▶️ YouTube Shorts
              </button>
              <button type="button" class="platform-tab-btn" data-platform="tiktok" style="background: rgba(255,255,255,0.06); color: var(--text-secondary); border: 1px solid var(--border-color); border-radius: 6px; padding: 4px 10px; font-size: 0.75rem; font-weight: 600; cursor: pointer;">
                🎵 TikTok
              </button>
              <button type="button" class="platform-tab-btn" data-platform="reels" style="background: rgba(255,255,255,0.06); color: var(--text-secondary); border: 1px solid var(--border-color); border-radius: 6px; padding: 4px 10px; font-size: 0.75rem; font-weight: 600; cursor: pointer;">
                📸 Reels
              </button>
            </div>

            <!-- Click-to-Pick Title Options -->
            <div style="margin-bottom: 0.85rem;">
              <div class="flex items-center justify-between" style="margin-bottom: 0.35rem;">
                <span class="text-xs font-semibold text-secondary">Click a Title to Use & Copy:</span>
                <span class="text-xs text-muted" id="selectedTitleBadge">🔥 Action</span>
              </div>
              <div class="title-options-list" id="titleOptionsContainer" style="display: flex; flex-direction: column; gap: 0.4rem;">
                <!-- Generated Title Options Injected Here -->
              </div>
            </div>

            <!-- Platform Ready-to-Copy Output Box -->
            <div style="margin-bottom: 0.85rem;">
              <div class="flex items-center justify-between" style="margin-bottom: 0.35rem;">
                <span class="text-xs font-semibold text-secondary">Pre-formatted Upload Package:</span>
                <span class="text-xs text-muted">Title + Description + Tags</span>
              </div>
              <textarea id="socialPackageText" class="textarea text-xs" rows="4" readonly style="font-family: monospace; font-size: 0.78rem; line-height: 1.4; background: rgba(0,0,0,0.35); resize: vertical; cursor: text;"></textarea>
            </div>

            <!-- 1-Click Copy Buttons Row -->
            <div class="flex items-center gap-2 flex-wrap">
              <button type="button" id="btnCopyAllKit" class="btn btn-primary btn-sm flex-1" style="font-size: 0.82rem; font-weight: 700; padding: 0.55rem 0.85rem; background: linear-gradient(135deg, #7c3aed 0%, #6366f1 100%);">
                ⚡ 1-Click Copy All for YouTube
              </button>
              <button type="button" id="btnCopyTitleOnly" class="btn btn-secondary btn-sm" style="font-size: 0.78rem; padding: 0.55rem 0.75rem;" title="Copy Title Only">
                📋 Copy Title
              </button>
              <button type="button" id="btnCopyTagsOnly" class="btn btn-secondary btn-sm" style="font-size: 0.78rem; padding: 0.55rem 0.75rem;" title="Copy Hashtags Only">
                #️⃣ Copy Tags
              </button>
            </div>
          </div>

          <!-- Title Input -->
          <div class="form-group">
            <label class="form-label" for="editClipTitle">Clip Title</label>
            <input type="text" id="editClipTitle" class="input" placeholder="Enter an attention-grabbing hook title">
          </div>

          <!-- Description Input -->
          <div class="form-group">
            <label class="form-label" for="editClipDesc">Social Description / Caption</label>
            <textarea id="editClipDesc" class="textarea" rows="2" placeholder="Hashtags, context, or social copy for TikTok/Reels"></textarea>
          </div>

          <!-- Hook & Tone Intelligence (Collapsible) -->
          <div style="background: var(--bg-elevated); border: 1px solid var(--border-color); border-radius: var(--radius-btn); padding: 0.85rem 1rem;">
            <div class="flex items-center justify-between cursor-pointer" id="toggleReasoning">
              <div class="flex items-center gap-2">
                <span class="text-xs font-semibold text-secondary flex items-center gap-1">🎣 Hook & Tone Intelligence</span>
                <span class="hook-badge" id="hookTypeBadge">Engaging Hook</span>
              </div>
              <div class="flex items-center gap-2">
                <button type="button" id="btnAnalyzeHookNow" class="btn btn-ghost btn-sm" style="font-size: 0.72rem; padding: 2px 8px;" title="Re-evaluate hook and tone based on current transcript and timing">
                  🔄 Re-analyze
                </button>
                <span class="text-xs text-muted" id="reasoningToggleIcon">▼</span>
              </div>
            </div>

            <div id="hookAnalysisBody" style="margin-top: 0.75rem; display: block;">
              <!-- Opening Hook Line -->
              <div style="font-size: 0.72rem; color: var(--text-muted); font-weight: 500;">Opening Hook (First 3-5s):</div>
              <div class="hook-quote-box" id="hookQuoteBox">
                "..."
              </div>

              <!-- Tone Ingredients Grid -->
              <div class="hook-meters-grid">
                <div class="hook-meter-item">
                  <div class="hook-meter-header">
                    <span class="hook-meter-label">🎭 Sarcasm & Irony</span>
                    <span class="hook-meter-val" id="meterSarcasmVal">0.0</span>
                  </div>
                  <div class="hook-meter-track">
                    <div class="hook-meter-fill sarcasm" id="meterSarcasmFill" style="width: 0%;"></div>
                  </div>
                </div>

                <div class="hook-meter-item">
                  <div class="hook-meter-header">
                    <span class="hook-meter-label">🎯 Seriousness & Gravity</span>
                    <span class="hook-meter-val" id="meterSeriousnessVal">0.0</span>
                  </div>
                  <div class="hook-meter-track">
                    <div class="hook-meter-fill seriousness" id="meterSeriousnessFill" style="width: 0%;"></div>
                  </div>
                </div>

                <div class="hook-meter-item">
                  <div class="hook-meter-header">
                    <span class="hook-meter-label">🤔 Curiosity Gap</span>
                    <span class="hook-meter-val" id="meterCuriosityVal">0.0</span>
                  </div>
                  <div class="hook-meter-track">
                    <div class="hook-meter-fill curiosity" id="meterCuriosityFill" style="width: 0%;"></div>
                  </div>
                </div>

                <div class="hook-meter-item">
                  <div class="hook-meter-header">
                    <span class="hook-meter-label">⚡ Tension & Stakes</span>
                    <span class="hook-meter-val" id="meterTensionVal">0.0</span>
                  </div>
                  <div class="hook-meter-track">
                    <div class="hook-meter-fill tension" id="meterTensionFill" style="width: 0%;"></div>
                  </div>
                </div>
              </div>

              <!-- Detailed Breakdown & Retention Notes -->
              <div class="hook-breakdown-box" id="clipHookBreakdownText">
                Analyzing hook ingredients...
              </div>
            </div>
          </div>

          <!-- Multi-Signal Highlight Scoring -->
          <div style="background: var(--bg-elevated); border: 1px solid var(--border-color); border-radius: var(--radius-btn); padding: 0.85rem 1rem;">
            <div class="flex items-center justify-between" style="margin-bottom: 0.65rem;">
              <span class="text-xs font-semibold text-secondary flex items-center gap-1">🎮 AI Highlight Scoring</span>
              <span class="badge" id="multiSignalOverallBadge" style="background: rgba(99, 102, 241, 0.15); color: #818cf8;">Multi-Signal</span>
            </div>
            <div class="hook-meters-grid" style="margin-bottom: 0.5rem;">
              <div class="hook-meter-item">
                <div class="hook-meter-header">
                  <span class="hook-meter-label">💥 Action Intensity</span>
                  <span class="hook-meter-val" id="meterActionVal">0.0</span>
                </div>
                <div class="hook-meter-track">
                  <div class="hook-meter-fill tension" id="meterActionFill" style="width: 0%; background: linear-gradient(90deg, #ef4444, #f97316);"></div>
                </div>
              </div>
              <div class="hook-meter-item">
                <div class="hook-meter-header">
                  <span class="hook-meter-label">🎉 Entertainment</span>
                  <span class="hook-meter-val" id="meterEntertainmentVal">0.0</span>
                </div>
                <div class="hook-meter-track">
                  <div class="hook-meter-fill curiosity" id="meterEntertainmentFill" style="width: 0%; background: linear-gradient(90deg, #8b5cf6, #ec4899);"></div>
                </div>
              </div>
              <div class="hook-meter-item">
                <div class="hook-meter-header">
                  <span class="hook-meter-label">💬 Dialogue / Theme</span>
                  <span class="hook-meter-val" id="meterDialogueVal">0.0</span>
                </div>
                <div class="hook-meter-track">
                  <div class="hook-meter-fill seriousness" id="meterDialogueFill" style="width: 0%; background: linear-gradient(90deg, #3b82f6, #06b6d4);"></div>
                </div>
              </div>
              <div class="hook-meter-item">
                <div class="hook-meter-header">
                  <span class="hook-meter-label">👁️ Visual Motion</span>
                  <span class="hook-meter-val" id="meterVisualVal">0.0</span>
                </div>
                <div class="hook-meter-track">
                  <div class="hook-meter-fill sarcasm" id="meterVisualFill" style="width: 0%; background: linear-gradient(90deg, #10b981, #84cc16);"></div>
                </div>
              </div>
            </div>
            <div id="soundEventsContainer" class="flex items-center gap-1 flex-wrap" style="margin-top: 0.35rem;">
              <!-- Sound event badges dynamically inserted here -->
            </div>
          </div>

          <!-- Subtitle Presets -->
          <div class="form-group">
            <label class="form-label">
              <span>Subtitle Style Preset</span>
              <span class="text-xs text-muted">Burned typography</span>
            </label>
            <div class="subtitle-presets" id="presetSelectorContainer">
              ${SUBTITLE_PRESETS.map(p => `
                <div class="preset-card" data-preset="${p.id}">
                  <div class="preset-preview preset-${p.id}">${p.previewHtml}</div>
                  <span class="preset-title">${p.title}</span>
                </div>
              `).join('')}
            </div>
          </div>

          <!-- Progress Bar Overlay Controls -->
          <div class="form-group" style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--radius-card); padding: 1rem;">
            <div class="flex items-center justify-between" style="margin-bottom: 0.75rem;">
              <div>
                <label class="form-label" style="margin-bottom: 0.15rem;">
                  <span>⏱️ Progress Bar Overlay</span>
                </label>
                <span class="text-xs text-muted">Animated time remaining bar at the bottom</span>
              </div>
              <span class="text-xs" id="pbarStatusBadge" style="color: var(--accent-primary); font-weight: 600;">Smooth</span>
            </div>

            <!-- Style Selector -->
            <div class="pbar-style-grid" id="pbarStyleSelector" style="margin-bottom: 0.85rem;">
              <div class="pbar-style-chip" data-style="smooth">
                <span style="font-size: 1.1rem;">➖</span>
                <span>Smooth Bar</span>
              </div>
              <div class="pbar-style-chip" data-style="dots">
                <span style="font-size: 1.1rem;">⋯</span>
                <span>Segment Dots</span>
              </div>
              <div class="pbar-style-chip" data-style="none">
                <span style="font-size: 1.1rem;">🚫</span>
                <span>None (Off)</span>
              </div>
            </div>

            <!-- Color Palette & Thickness Options (hidden when style is none) -->
            <div id="pbarCustomizationOptions">
              <div class="flex items-center justify-between" style="margin-bottom: 0.35rem;">
                <span class="text-xs font-semibold text-secondary">Bar Color</span>
                <span class="text-xs text-muted" id="pbarColorLabel">#6366F1</span>
              </div>
              <div class="pbar-color-palette" id="pbarColorPalette">
                <div class="pbar-color-swatch" data-color="#6366F1" style="background: #6366F1;" title="Indigo"></div>
                <div class="pbar-color-swatch" data-color="#06B6D4" style="background: #06B6D4;" title="Cyan"></div>
                <div class="pbar-color-swatch" data-color="#EC4899" style="background: #EC4899;" title="Pink"></div>
                <div class="pbar-color-swatch" data-color="#EF4444" style="background: #EF4444;" title="Red"></div>
                <div class="pbar-color-swatch" data-color="#F59E0B" style="background: #F59E0B;" title="Gold"></div>
                <div class="pbar-color-swatch" data-color="#FFFFFF" style="background: #FFFFFF;" title="White"></div>
              </div>

              <div class="flex items-center justify-between" style="margin-top: 0.85rem; margin-bottom: 0.35rem;">
                <span class="text-xs font-semibold text-secondary">Thickness</span>
                <span class="text-xs text-muted" id="pbarHeightLabel">10px</span>
              </div>
              <div class="flex items-center gap-2" id="pbarHeightSelector">
                <button type="button" class="btn btn-secondary btn-sm flex-1 pbar-height-btn" data-height="6">Thin (6px)</button>
                <button type="button" class="btn btn-secondary btn-sm flex-1 pbar-height-btn" data-height="10">Medium (10px)</button>
                <button type="button" class="btn btn-secondary btn-sm flex-1 pbar-height-btn" data-height="14">Bold (14px)</button>
              </div>
            </div>
          </div>

          <!-- Subtitle Transcript Editor -->
          <div class="form-group">
            <label class="form-label" for="editTranscript">
              <span>Subtitle Transcript</span>
              <span class="text-xs text-muted">Edit spoken words</span>
            </label>
            <textarea id="editTranscript" class="textarea" rows="4" placeholder="Edit the spoken dialogue text..."></textarea>
            <span class="form-hint">Changes to the transcript will be rendered when regenerated.</span>
          </div>

          <!-- 9:16 Vertical Framing & Pad Mode -->
          <div class="form-group" style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--radius-card); padding: 1rem;">
            <div class="flex items-center justify-between" style="margin-bottom: 0.5rem;">
              <label class="form-label" style="margin-bottom: 0;">
                <span>📐 9:16 Vertical Framing</span>
              </label>
              <span class="text-xs font-semibold" id="framingModeStatusBadge" style="color: var(--accent-primary);">Crop</span>
            </div>
            <div class="flex items-center gap-2" id="framingModeSelector">
              <button type="button" class="btn btn-primary btn-sm flex-1 framing-mode-btn" data-mode="crop">✂️ Smart Crop</button>
              <button type="button" class="btn btn-secondary btn-sm flex-1 framing-mode-btn" data-mode="streamer_pip">🎮 Streamer PiP</button>
              <button type="button" class="btn btn-secondary btn-sm flex-1 framing-mode-btn" data-mode="blur_pad">🖼️ Blurred Canvas</button>
            </div>
            <div id="cropSliderContainer" style="margin-top: 0.75rem;">
              <div class="flex items-center justify-between" style="margin-bottom: 0.25rem;">
                <span class="text-xs text-muted">Horizontal Centering</span>
                <span class="text-xs text-muted" id="cropPosLabel">X: 50%</span>
              </div>
              <div class="flex items-center gap-3">
                <span class="text-xs text-muted">Left</span>
                <input type="range" id="cropXSlider" min="0" max="100" value="50" class="flex-1" style="accent-color: var(--accent-primary); cursor: pointer;">
                <span class="text-xs text-muted">Right</span>
              </div>
            </div>
            <span class="form-hint" style="margin-top: 0.5rem;">Blurred canvas keeps the full 16:9 cinematic view centered over blurred ambient background.</span>
          </div>

          <!-- Profanity Filter Toggle -->
          <div class="form-group" style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--radius-card); padding: 0.85rem 1rem;">
            <label class="flex items-center justify-between cursor-pointer" style="margin: 0; user-select: none;">
              <div>
                <span class="font-semibold text-sm">🤬 Profanity Filtering</span>
                <p class="text-xs text-muted" style="margin: 0.15rem 0 0 0;">Mask curse words with asterisks (e.g. f***) in burned captions.</p>
              </div>
              <input type="checkbox" id="checkCensorProfanity" style="width: 18px; height: 18px; accent-color: var(--accent-primary); cursor: pointer;">
            </label>
          </div>

          <!-- Screen Shake Toggle -->
          <div class="form-group" style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--radius-card); padding: 0.85rem 1rem;">
            <label class="flex items-center justify-between cursor-pointer" style="margin: 0; user-select: none;">
              <div>
                <span class="font-semibold text-sm">💥 Screen Shake & Impact Punch</span>
                <p class="text-xs text-muted" style="margin: 0.15rem 0 0 0;">Dynamic camera shakes on explosions, crashes & gunshots.</p>
              </div>
              <input type="checkbox" id="checkScreenShake" checked style="width: 18px; height: 18px; accent-color: #f97316; cursor: pointer;">
            </label>
          </div>

          <!-- Animated Subtitle Emojis Toggle -->
          <div class="form-group" style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: var(--radius-card); padding: 0.85rem 1rem;">
            <label class="flex items-center justify-between cursor-pointer" style="margin: 0; user-select: none;">
              <div>
                <span class="font-semibold text-sm">✨ Animated Subtitle Emojis</span>
                <p class="text-xs text-muted" style="margin: 0.15rem 0 0 0;">Pop-animated emojis on spoken keywords (cars, cops, cash).</p>
              </div>
              <input type="checkbox" id="checkAnimatedEmojis" checked style="width: 18px; height: 18px; accent-color: #38bdf8; cursor: pointer;">
            </label>
          </div>
        </div>
      </div>
    </div>
  `;

  const page = html(markup);
  container.appendChild(page);

  // References
  const btnBackToClips = qs('#btnBackToClips', page);
  const btnPrevClip = qs('#btnPrevClip', page);
  const btnNextClip = qs('#btnNextClip', page);
  const btnDownloadCurrent = qs('#btnDownloadCurrent', page);
  const btnRegenerateCurrent = qs('#btnRegenerateCurrent', page);
  const videoContainer = qs('#videoContainer', page);
  const clipTitleHeading = qs('#clipTitleHeading', page);
  const clipCategoryBadge = qs('#clipCategoryBadge', page);
  const clipScoreIndicator = qs('#clipScoreIndicator', page);
  const autoSaveIndicator = qs('#autoSaveIndicator', page);
  const editClipTitle = qs('#editClipTitle', page);
  const editClipDesc = qs('#editClipDesc', page);
  const toggleReasoning = qs('#toggleReasoning', page);
  const reasoningToggleIcon = qs('#reasoningToggleIcon', page);
  const hookTypeBadge = qs('#hookTypeBadge', page);
  const btnAnalyzeHookNow = qs('#btnAnalyzeHookNow', page);
  const hookAnalysisBody = qs('#hookAnalysisBody', page);
  const hookQuoteBox = qs('#hookQuoteBox', page);
  const meterSarcasmVal = qs('#meterSarcasmVal', page);
  const meterSarcasmFill = qs('#meterSarcasmFill', page);
  const meterSeriousnessVal = qs('#meterSeriousnessVal', page);
  const meterSeriousnessFill = qs('#meterSeriousnessFill', page);
  const meterCuriosityVal = qs('#meterCuriosityVal', page);
  const meterCuriosityFill = qs('#meterCuriosityFill', page);
  const meterTensionVal = qs('#meterTensionVal', page);
  const meterTensionFill = qs('#meterTensionFill', page);
  const clipHookBreakdownText = qs('#clipHookBreakdownText', page);
  const presetSelectorContainer = qs('#presetSelectorContainer', page);
  const editTranscript = qs('#editTranscript', page);
  const cropXSlider = qs('#cropXSlider', page);
  const cropPosLabel = qs('#cropPosLabel', page);
  const timelineTrack = qs('#timelineTrack', page);
  const timelineRange = qs('#timelineRange', page);
  const timelinePlayhead = qs('#timelinePlayhead', page);
  const timelineDurationDisplay = qs('#timelineDurationDisplay', page);
  const inputStartTime = qs('#inputStartTime', page);
  const inputEndTime = qs('#inputEndTime', page);
  const pbarStyleSelector = qs('#pbarStyleSelector', page);
  const pbarCustomizationOptions = qs('#pbarCustomizationOptions', page);
  const pbarStatusBadge = qs('#pbarStatusBadge', page);
  const pbarColorLabel = qs('#pbarColorLabel', page);
  const pbarColorPalette = qs('#pbarColorPalette', page);
  const pbarHeightLabel = qs('#pbarHeightLabel', page);
  const pbarHeightSelector = qs('#pbarHeightSelector', page);
  const meterActionVal = qs('#meterActionVal', page);
  const meterActionFill = qs('#meterActionFill', page);
  const meterEntertainmentVal = qs('#meterEntertainmentVal', page);
  const meterEntertainmentFill = qs('#meterEntertainmentFill', page);
  const meterDialogueVal = qs('#meterDialogueVal', page);
  const meterDialogueFill = qs('#meterDialogueFill', page);
  const meterVisualVal = qs('#meterVisualVal', page);
  const meterVisualFill = qs('#meterVisualFill', page);
  const soundEventsContainer = qs('#soundEventsContainer', page);
  const multiSignalOverallBadge = qs('#multiSignalOverallBadge', page);
  const framingModeStatusBadge = qs('#framingModeStatusBadge', page);
  const framingModeBtns = qsa('.framing-mode-btn', page);
  const cropSliderContainer = qs('#cropSliderContainer', page);
  const checkCensorProfanity = qs('#checkCensorProfanity', page);
  const checkScreenShake = qs('#checkScreenShake', page);
  const checkAnimatedEmojis = qs('#checkAnimatedEmojis', page);
  const btnRerollTitles = qs('#btnRerollTitles', page);
  const platformTabBtns = qsa('.platform-tab-btn', page);
  const titleOptionsContainer = qs('#titleOptionsContainer', page);
  const selectedTitleBadge = qs('#selectedTitleBadge', page);
  const socialPackageText = qs('#socialPackageText', page);
  const btnCopyAllKit = qs('#btnCopyAllKit', page);
  const btnCopyTitleOnly = qs('#btnCopyTitleOnly', page);
  const btnCopyTagsOnly = qs('#btnCopyTagsOnly', page);

  let currentSocialMeta = null;
  let selectedPlatform = 'youtube';

  function updateSocialPackageText() {
    if (!socialPackageText) return;
    const curTitle = editClipTitle.value.trim() || clip?.title || '';
    const cleanTeaser = (clip?.hook_text || clip?.transcript_text || '').slice(0, 140).trim();
    const tags = (currentSocialMeta?.hashtags || clip?.hashtags || []).join(' ');

    if (selectedPlatform === 'tiktok') {
      socialPackageText.value = `${curTitle}\n\n${cleanTeaser}\n\n${tags}`;
    } else if (selectedPlatform === 'reels') {
      socialPackageText.value = `${curTitle} 🎬\n\n"${cleanTeaser}"\n\nShare this with someone who needs to see it! ↗️\nFollow for more viral clips daily! 🔥\n\n.\n.\n${tags}`;
    } else {
      // YouTube Shorts default
      socialPackageText.value = `${curTitle}\n\n${cleanTeaser}\n\n💬 Rate this moment 1-10 in the comments below! 👇\n\n${tags}`;
    }
  }

  function renderSocialKit(meta) {
    if (!meta) return;
    currentSocialMeta = meta;

    const options = meta.title_options || [];
    if (titleOptionsContainer) {
      if (options.length === 0) {
        titleOptionsContainer.innerHTML = `<span class="text-xs text-muted">Click Re-roll to generate viral title options</span>`;
      } else {
        const curTitle = editClipTitle.value.trim();
        titleOptionsContainer.innerHTML = options.map((opt, idx) => {
          const isSelected = curTitle === opt.title || (!curTitle && idx === 0);
          return `
            <div class="title-option-pill ${isSelected ? 'selected' : ''}" data-idx="${idx}" data-title="${escapeHtml(opt.title)}">
              <span class="title-text">${opt.emoji || '🔥'} ${escapeHtml(opt.title)}</span>
              <span class="title-badge">${escapeHtml(opt.label || 'Viral')}</span>
            </div>
          `;
        }).join('');

        qsa('.title-option-pill', titleOptionsContainer).forEach(pill => {
          cleanupFns.push(on(pill, 'click', () => {
            qsa('.title-option-pill', titleOptionsContainer).forEach(p => p.classList.remove('selected'));
            pill.classList.add('selected');
            const newTitle = pill.dataset.title;
            editClipTitle.value = newTitle;
            clip.title = newTitle;
            clipTitleHeading.textContent = newTitle;
            if (selectedTitleBadge) {
              const badgeLabel = qs('.title-badge', pill)?.textContent || 'Selected';
              selectedTitleBadge.textContent = badgeLabel;
            }
            updateSocialPackageText();
            queueSave();

            if (navigator.clipboard) {
              navigator.clipboard.writeText(newTitle).then(() => {
                showToast(`Title selected & copied! 📋`, 'info');
              }).catch(() => {});
            }
          }));
        });
      }
    }

    updateSocialPackageText();
  }

  function renderMultiSignalScores(data) {
    if (!data) return;
    const act = parseFloat(data.action_score || 0);
    const ent = parseFloat(data.entertainment_score || 0);
    const dia = parseFloat(data.dialogue_score || 0);
    const vis = parseFloat(data.visual_score || 0);

    if (meterActionVal && meterActionFill) {
      meterActionVal.textContent = `${act.toFixed(1)}/10`;
      meterActionFill.style.width = `${Math.min(100, (act / 10) * 100)}%`;
    }
    if (meterEntertainmentVal && meterEntertainmentFill) {
      meterEntertainmentVal.textContent = `${ent.toFixed(1)}/10`;
      meterEntertainmentFill.style.width = `${Math.min(100, (ent / 10) * 100)}%`;
    }
    if (meterDialogueVal && meterDialogueFill) {
      meterDialogueVal.textContent = `${dia.toFixed(1)}/10`;
      meterDialogueFill.style.width = `${Math.min(100, (dia / 10) * 100)}%`;
    }
    if (meterVisualVal && meterVisualFill) {
      meterVisualVal.textContent = `${vis.toFixed(1)}/10`;
      meterVisualFill.style.width = `${Math.min(100, (vis / 10) * 100)}%`;
    }

    if (multiSignalOverallBadge) {
      const overall = typeof data.score === 'number' ? data.score.toFixed(1) : '8.0';
      multiSignalOverallBadge.textContent = `★ ${overall}/10`;
    }

    if (soundEventsContainer) {
      const events = Array.isArray(data.sound_events) ? data.sound_events : [];
      if (events.length > 0) {
        soundEventsContainer.innerHTML = events.map(se => 
          `<span class="badge" style="background:rgba(239,68,68,0.18); color:#fca5a5; font-size:0.7rem; padding:2px 8px; border:1px solid rgba(239,68,68,0.3); font-weight:500;">${escapeHtml(se)}</span>`
        ).join('');
      } else {
        soundEventsContainer.innerHTML = `<span class="text-xs text-muted">Standard audio pacing</span>`;
      }
    }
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

  function renderHookAnalysis(data) {
    if (!data) return;
    const hType = data.hook_type || 'Engaging Hook';
    if (hookTypeBadge) {
      hookTypeBadge.textContent = hType;
      hookTypeBadge.className = `hook-badge ${getHookBadgeClass(hType)}`;
    }

    if (hookQuoteBox) {
      hookQuoteBox.textContent = `"${data.hook_text || data.title || 'No speech hook detected'}"`;
    }

    const sarcasm = parseFloat(data.sarcasm_score || 0);
    const seriousness = parseFloat(data.seriousness_score || 0);
    const curiosity = parseFloat(data.curiosity_score || 0);
    const tension = parseFloat(data.tension_score || 0);

    if (meterSarcasmVal && meterSarcasmFill) {
      meterSarcasmVal.textContent = `${sarcasm.toFixed(1)}/10`;
      meterSarcasmFill.style.width = `${Math.min(100, (sarcasm / 10) * 100)}%`;
    }
    if (meterSeriousnessVal && meterSeriousnessFill) {
      meterSeriousnessVal.textContent = `${seriousness.toFixed(1)}/10`;
      meterSeriousnessFill.style.width = `${Math.min(100, (seriousness / 10) * 100)}%`;
    }
    if (meterCuriosityVal && meterCuriosityFill) {
      meterCuriosityVal.textContent = `${curiosity.toFixed(1)}/10`;
      meterCuriosityFill.style.width = `${Math.min(100, (curiosity / 10) * 100)}%`;
    }
    if (meterTensionVal && meterTensionFill) {
      meterTensionVal.textContent = `${tension.toFixed(1)}/10`;
      meterTensionFill.style.width = `${Math.min(100, (tension / 10) * 100)}%`;
    }

    if (clipHookBreakdownText) {
      const breakdown = data.hook_breakdown || data.reasoning || 'No analysis available.';
      const formattedHtml = breakdown
        .split('\n\n')
        .map(p => `<p>${escapeHtml(p).replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')}</p>`)
        .join('');
      clipHookBreakdownText.innerHTML = formattedHtml;
    }
  }

  // Toggle reasoning collapse
  cleanupFns.push(on(toggleReasoning, 'click', (e) => {
    if (e.target.closest('#btnAnalyzeHookNow')) return;
    const isHidden = hookAnalysisBody.style.display === 'none';
    hookAnalysisBody.style.display = isHidden ? 'block' : 'none';
    reasoningToggleIcon.textContent = isHidden ? '▼' : '▶';
  }));

  // Re-analyze hook on demand button
  if (btnAnalyzeHookNow) {
    cleanupFns.push(on(btnAnalyzeHookNow, 'click', async (e) => {
      e.stopPropagation();
      btnAnalyzeHookNow.disabled = true;
      btnAnalyzeHookNow.innerHTML = '<span class="spinner spinner-sm"></span> Evaluating...';
      try {
        await updateClip(clip.id, {
          transcript_text: editTranscript.value.trim(),
          start_time: parseFloat(inputStartTime.value) || 0,
          end_time: parseFloat(inputEndTime.value) || 0,
        });
        const updated = await analyzeClipHook(clip.id);
        Object.assign(clip, updated);
        renderHookAnalysis(clip);
      } finally {
        btnAnalyzeHookNow.disabled = false;
        btnAnalyzeHookNow.innerHTML = '🔄 Re-analyze';
      }
    }));
  }

  // Auto-save logic
  function markSaving() {
    autoSaveIndicator.textContent = 'Saving...';
    autoSaveIndicator.style.color = '#fbbf24';
  }

  function markSaved() {
    autoSaveIndicator.textContent = '✓ Saved';
    autoSaveIndicator.style.color = '#34d399';
  }

  function queueSave() {
    clearTimeout(saveDebounceTimer);
    markSaving();
    saveDebounceTimer = setTimeout(async () => {
      try {
        const updateData = {
          title: editClipTitle.value.trim(),
          description: editClipDesc.value.trim(),
          transcript_text: editTranscript.value.trim(),
          start_time: parseFloat(inputStartTime.value) || 0,
          end_time: parseFloat(inputEndTime.value) || 0,
          crop_x: parseInt(cropXSlider.value, 10),
          subtitle_preset: clip.subtitle_preset || 'classic_white',
          progress_bar_style: clip.progress_bar_style || 'smooth',
          progress_bar_color: clip.progress_bar_color || '#6366F1',
          progress_bar_height: parseInt(clip.progress_bar_height, 10) || 10,
          framing_mode: clip.framing_mode || 'crop',
          censor_profanity: Boolean(clip.censor_profanity),
          screen_shake: clip.screen_shake !== false,
          animated_emojis: clip.animated_emojis !== false,
          title_options: clip.title_options || [],
          hashtags: clip.hashtags || [],
        };
        await updateClip(clip.id, updateData);
        clipTitleHeading.textContent = updateData.title || 'Clip Editor';
        markSaved();
      } catch (err) {
        autoSaveIndicator.textContent = 'Save failed';
        autoSaveIndicator.style.color = '#f87171';
      }
    }, 600);
  }

  // Bind input changes to auto-save and social package preview
  [editClipTitle, editClipDesc].forEach(input => {
    cleanupFns.push(on(input, 'input', () => {
      updateSocialPackageText();
      queueSave();
    }));
  });
  cleanupFns.push(on(editTranscript, 'input', queueSave));

  // Timeline inputs change
  function handleTimelineInputsChange() {
    const s = Math.max(0, parseFloat(inputStartTime.value) || 0);
    const e = Math.max(s + 1, parseFloat(inputEndTime.value) || s + 10);
    updateTimelineUI(s, e);
    queueSave();
  }

  cleanupFns.push(on(inputStartTime, 'change', handleTimelineInputsChange));
  cleanupFns.push(on(inputEndTime, 'change', handleTimelineInputsChange));

  // Preset selector cards
  qsa('.preset-card', presetSelectorContainer).forEach(card => {
    cleanupFns.push(on(card, 'click', () => {
      qsa('.preset-card', presetSelectorContainer).forEach(c => c.classList.remove('selected'));
      card.classList.add('selected');
      clip.subtitle_preset = card.dataset.preset;
      queueSave();
    }));
  });

  // Crop slider
  cleanupFns.push(on(cropXSlider, 'input', (e) => {
    cropPosLabel.textContent = `X: ${e.target.value}%`;
    queueSave();
  }));

  // Framing mode selection
  framingModeBtns.forEach(btn => {
    cleanupFns.push(on(btn, 'click', () => {
      framingModeBtns.forEach(b => {
        b.classList.remove('btn-primary');
        b.classList.add('btn-secondary');
      });
      btn.classList.remove('btn-secondary');
      btn.classList.add('btn-primary');
      const mode = btn.dataset.mode;
      clip.framing_mode = mode;
      if (framingModeStatusBadge) {
        framingModeStatusBadge.textContent = mode === 'blur_pad' ? 'Blurred Canvas' : (mode === 'streamer_pip' ? 'Streamer PiP' : 'Smart Crop');
      }
      if (cropSliderContainer) {
        cropSliderContainer.style.display = (mode === 'blur_pad' || mode === 'streamer_pip') ? 'none' : 'block';
      }
      queueSave();
    }));
  });

  // Profanity filter switch
  if (checkCensorProfanity) {
    cleanupFns.push(on(checkCensorProfanity, 'change', (e) => {
      clip.censor_profanity = e.target.checked;
      queueSave();
    }));
  }

  // Screen shake switch
  if (checkScreenShake) {
    cleanupFns.push(on(checkScreenShake, 'change', (e) => {
      clip.screen_shake = e.target.checked;
      queueSave();
    }));
  }

  // Animated emojis switch
  if (checkAnimatedEmojis) {
    cleanupFns.push(on(checkAnimatedEmojis, 'change', (e) => {
      clip.animated_emojis = e.target.checked;
      queueSave();
    }));
  }

  // Platform tabs selection
  platformTabBtns.forEach(btn => {
    cleanupFns.push(on(btn, 'click', () => {
      platformTabBtns.forEach(b => {
        b.classList.remove('active');
        b.style.background = 'rgba(255,255,255,0.06)';
        b.style.borderColor = 'var(--border-color)';
        b.style.color = 'var(--text-secondary)';
      });
      btn.classList.add('active');
      selectedPlatform = btn.dataset.platform;

      if (btnCopyAllKit) {
        const label = selectedPlatform === 'tiktok' ? 'TikTok' : selectedPlatform === 'reels' ? 'Instagram Reels' : 'YouTube Shorts';
        btnCopyAllKit.textContent = `⚡ 1-Click Copy All for ${label}`;
      }

      updateSocialPackageText();
    }));
  });

  // 1-Click Copy All (Title + Description + Hashtags)
  if (btnCopyAllKit) {
    cleanupFns.push(on(btnCopyAllKit, 'click', async () => {
      const textToCopy = socialPackageText.value;
      if (!textToCopy) return;

      try {
        await navigator.clipboard.writeText(textToCopy);
        const originalText = btnCopyAllKit.textContent;
        btnCopyAllKit.textContent = '✓ Copied to Clipboard! ✨';
        btnCopyAllKit.style.background = 'linear-gradient(135deg, #10b981 0%, #059669 100%)';
        const label = selectedPlatform === 'tiktok' ? 'TikTok' : selectedPlatform === 'reels' ? 'Instagram Reels' : 'YouTube Shorts';
        showToast(`Copied ready-to-post package for ${label}! 🚀`, 'success');

        setTimeout(() => {
          btnCopyAllKit.textContent = originalText;
          btnCopyAllKit.style.background = 'linear-gradient(135deg, #7c3aed 0%, #6366f1 100%)';
        }, 2200);
      } catch (err) {
        showToast('Clipboard access denied. Please select and copy manually.', 'error');
      }
    }));
  }

  // Copy Title Only
  if (btnCopyTitleOnly) {
    cleanupFns.push(on(btnCopyTitleOnly, 'click', async () => {
      const title = editClipTitle.value.trim() || clip?.title || '';
      if (!title) return;
      try {
        await navigator.clipboard.writeText(title);
        showToast('Title copied to clipboard! 📋', 'success');
      } catch (err) {
        showToast('Failed to copy title', 'error');
      }
    }));
  }

  // Copy Tags Only
  if (btnCopyTagsOnly) {
    cleanupFns.push(on(btnCopyTagsOnly, 'click', async () => {
      const tags = (currentSocialMeta?.hashtags || clip?.hashtags || []).join(' ');
      if (!tags) {
        showToast('No hashtags available', 'info');
        return;
      }
      try {
        await navigator.clipboard.writeText(tags);
        showToast('Hashtags copied to clipboard! #️⃣', 'success');
      } catch (err) {
        showToast('Failed to copy hashtags', 'error');
      }
    }));
  }

  // Re-roll Titles & Tags
  if (btnRerollTitles) {
    cleanupFns.push(on(btnRerollTitles, 'click', async () => {
      btnRerollTitles.disabled = true;
      btnRerollTitles.innerHTML = '<span class="spinner spinner-sm"></span>';
      try {
        const res = await generateClipMetadata(clip.id, selectedPlatform);
        if (res && res.metadata) {
          clip.title_options = res.metadata.title_options;
          clip.hashtags = res.metadata.hashtags;
          renderSocialKit(res.metadata);
          showToast('Generated 4 fresh viral titles & tags! 🎲', 'success');
        }
      } catch (err) {
        showToast('Failed to re-roll titles', 'error');
      } finally {
        btnRerollTitles.disabled = false;
        btnRerollTitles.innerHTML = '🔄 Re-roll';
      }
    }));
  }

  // Progress Bar preview helper
  function updateProgressBarPreview() {
    if (!playerInstance) return;
    playerInstance.setProgressBarOptions({
      style: clip.progress_bar_style || 'smooth',
      color: clip.progress_bar_color || '#6366F1',
      height: parseInt(clip.progress_bar_height, 10) || 10
    });
  }

  // Progress Bar Style selection
  qsa('.pbar-style-chip', pbarStyleSelector).forEach(chip => {
    cleanupFns.push(on(chip, 'click', () => {
      const style = chip.dataset.style;
      qsa('.pbar-style-chip', pbarStyleSelector).forEach(c => c.classList.remove('selected'));
      chip.classList.add('selected');
      clip.progress_bar_style = style;

      if (style === 'none') {
        pbarCustomizationOptions.style.display = 'none';
        pbarStatusBadge.textContent = 'Off';
        pbarStatusBadge.style.color = 'var(--text-muted)';
      } else {
        pbarCustomizationOptions.style.display = 'block';
        pbarStatusBadge.textContent = style === 'dots' ? 'Segment Dots' : 'Smooth Bar';
        pbarStatusBadge.style.color = 'var(--accent-primary)';
      }

      updateProgressBarPreview();
      queueSave();
    }));
  });

  // Progress Bar Color selection
  qsa('.pbar-color-swatch', pbarColorPalette).forEach(swatch => {
    cleanupFns.push(on(swatch, 'click', () => {
      const color = swatch.dataset.color;
      qsa('.pbar-color-swatch', pbarColorPalette).forEach(s => s.classList.remove('selected'));
      swatch.classList.add('selected');
      clip.progress_bar_color = color;
      pbarColorLabel.textContent = color;

      updateProgressBarPreview();
      queueSave();
    }));
  });

  // Progress Bar Height selection
  qsa('.pbar-height-btn', pbarHeightSelector).forEach(btn => {
    cleanupFns.push(on(btn, 'click', () => {
      const h = parseInt(btn.dataset.height, 10);
      qsa('.pbar-height-btn', pbarHeightSelector).forEach(b => {
        b.classList.remove('btn-primary');
        b.classList.add('btn-secondary');
      });
      btn.classList.remove('btn-secondary');
      btn.classList.add('btn-primary');
      clip.progress_bar_height = h;
      pbarHeightLabel.textContent = `${h}px`;

      updateProgressBarPreview();
      queueSave();
    }));
  });

  // Download button
  cleanupFns.push(on(btnDownloadCurrent, 'click', () => {
    if (clip) {
      downloadClip(clip.id, clip.title);
    }
  }));

  // Regenerate button
  cleanupFns.push(on(btnRegenerateCurrent, 'click', async () => {
    if (isRegenerating || !clip) return;
    isRegenerating = true;
    btnRegenerateCurrent.disabled = true;
    btnRegenerateCurrent.innerHTML = '<span class="spinner spinner-sm"></span> Processing...';

    try {
      await regenerateClip(clip.id);
      showToast('Clip regenerated with latest styles!', 'success');
      // Reload stream
      if (playerInstance) {
        const streamUrl = `${getClipStreamUrl(clip.id)}?t=${Date.now()}`;
        playerInstance.setSrc(streamUrl);
        playerInstance.play();
      }
    } catch (err) {
      // Error handled by API toast
    } finally {
      isRegenerating = false;
      btnRegenerateCurrent.disabled = false;
      btnRegenerateCurrent.innerHTML = '🔄 Regenerate Clip';
    }
  }));

  function updateTimelineUI(start, end) {
    const dur = Math.max(0, end - start);
    timelineDurationDisplay.textContent = `${formatTimestamp(start)} - ${formatTimestamp(end)} (${formatDuration(dur)})`;

    // Simulated track percentage: assume standard range 0 to (end + 10)
    const totalEst = Math.max(end + 10, 60);
    const leftPct = (start / totalEst) * 100;
    const widthPct = (dur / totalEst) * 100;

    timelineRange.style.left = `${leftPct}%`;
    timelineRange.style.width = `${widthPct}%`;
  }

  // Load Clip & Player
  try {
    clip = await fetchClip(clipId);
    setState('currentClip', clip);

    // Setup Top bar navigation
    cleanupFns.push(on(btnBackToClips, 'click', () => {
      if (clip.video_id) {
        navigateTo(`#clips/${clip.video_id}`);
      } else {
        navigateTo('#upload');
      }
    }));

    // Populate Fields
    clipTitleHeading.textContent = clip.title || 'Clip Editor';
    editClipTitle.value = clip.title || '';
    editClipDesc.value = clip.description || '';
    editTranscript.value = clip.transcript_text || '';
    renderHookAnalysis(clip);
    renderMultiSignalScores(clip);

    // Load and render Social Upload Kit
    try {
      const kitMeta = await fetchClipSocialKit(clip.id, selectedPlatform);
      clip.title_options = kitMeta.title_options;
      clip.hashtags = kitMeta.hashtags;
      renderSocialKit(kitMeta);
    } catch (e) {
      renderSocialKit({
        title_options: clip.title_options || [],
        hashtags: clip.hashtags || [],
        primary_title: clip.title || '',
      });
    }

    // Populate Framing Mode
    const framingMode = clip.framing_mode || 'crop';
    framingModeBtns.forEach(b => {
      const match = b.dataset.mode === framingMode;
      b.classList.toggle('btn-primary', match);
      b.classList.toggle('btn-secondary', !match);
    });
    if (framingModeStatusBadge) {
      framingModeStatusBadge.textContent = framingMode === 'blur_pad' ? 'Blurred Canvas' : (framingMode === 'streamer_pip' ? 'Streamer PiP' : 'Smart Crop');
    }
    if (cropSliderContainer) {
      cropSliderContainer.style.display = (framingMode === 'blur_pad' || framingMode === 'streamer_pip') ? 'none' : 'block';
    }

    // Populate Profanity Censor
    if (checkCensorProfanity) {
      checkCensorProfanity.checked = Boolean(clip.censor_profanity);
    }
    // Populate Screen Shake & Impact Punch
    if (checkScreenShake) {
      checkScreenShake.checked = clip.screen_shake !== false;
    }
    // Populate Animated Emojis
    if (checkAnimatedEmojis) {
      checkAnimatedEmojis.checked = clip.animated_emojis !== false;
    }

    const cat = (clip.category || 'viral').toLowerCase();
    clipCategoryBadge.className = `badge badge-${cat}`;
    clipCategoryBadge.textContent = clip.category || 'Viral';

    const score = typeof clip.score === 'number' ? clip.score.toFixed(1) : '8.0';
    clipScoreIndicator.textContent = `★ ${score}/10`;
    clipScoreIndicator.className = `score-indicator ${parseFloat(score) >= 7.5 ? 'score-high' : 'score-medium'}`;

    inputStartTime.value = clip.start_time || 0;
    inputEndTime.value = clip.end_time || 0;
    updateTimelineUI(clip.start_time || 0, clip.end_time || 0);

    cropXSlider.value = clip.crop_x || 50;
    cropPosLabel.textContent = `X: ${cropXSlider.value}%`;

    // Select preset card
    const activePreset = clip.subtitle_preset || 'classic_white';
    qsa('.preset-card', presetSelectorContainer).forEach(c => {
      c.classList.toggle('selected', c.dataset.preset === activePreset);
    });

    // Populate Progress Bar Settings
    const activePbStyle = clip.progress_bar_style || 'smooth';
    const activePbColor = (clip.progress_bar_color || '#6366F1').toUpperCase();
    const activePbHeight = parseInt(clip.progress_bar_height, 10) || 10;

    clip.progress_bar_style = activePbStyle;
    clip.progress_bar_color = activePbColor;
    clip.progress_bar_height = activePbHeight;

    qsa('.pbar-style-chip', pbarStyleSelector).forEach(c => {
      c.classList.toggle('selected', c.dataset.style === activePbStyle);
    });
    if (activePbStyle === 'none') {
      pbarCustomizationOptions.style.display = 'none';
      pbarStatusBadge.textContent = 'Off';
      pbarStatusBadge.style.color = 'var(--text-muted)';
    } else {
      pbarCustomizationOptions.style.display = 'block';
      pbarStatusBadge.textContent = activePbStyle === 'dots' ? 'Segment Dots' : 'Smooth Bar';
      pbarStatusBadge.style.color = 'var(--accent-primary)';
    }

    qsa('.pbar-color-swatch', pbarColorPalette).forEach(s => {
      s.classList.toggle('selected', s.dataset.color.toUpperCase() === activePbColor);
    });
    pbarColorLabel.textContent = activePbColor;

    qsa('.pbar-height-btn', pbarHeightSelector).forEach(b => {
      const match = parseInt(b.dataset.height, 10) === activePbHeight;
      b.classList.toggle('btn-primary', match);
      b.classList.toggle('btn-secondary', !match);
    });
    pbarHeightLabel.textContent = `${activePbHeight}px`;

    // Initialize Video Player
    const streamUrl = getClipStreamUrl(clip.id);
    playerInstance = createPlayer(videoContainer, streamUrl, {
      aspectRatio: '9:16',
      progressBarStyle: activePbStyle,
      progressBarColor: activePbColor,
      progressBarHeight: activePbHeight
    });

    // Track playhead on timeline
    playerInstance.onTimeUpdate((cur) => {
      const start = parseFloat(inputStartTime.value) || 0;
      const end = parseFloat(inputEndTime.value) || (start + 30);
      const dur = Math.max(1, end - start);
      const pct = Math.min(100, Math.max(0, (cur / dur) * 100));
      timelinePlayhead.style.left = `${pct}%`;
    });

    // Fetch sibling clips for Prev / Next navigation
    if (clip.video_id) {
      try {
        allClips = await fetchClips(clip.video_id);
        const currentIndex = allClips.findIndex(c => c.id === clip.id);

        if (currentIndex > 0) {
          btnPrevClip.disabled = false;
          btnPrevClip.addEventListener('click', () => {
            navigateTo(`#editor/${allClips[currentIndex - 1].id}`);
          });
        }
        if (currentIndex >= 0 && currentIndex < allClips.length - 1) {
          btnNextClip.disabled = false;
          btnNextClip.addEventListener('click', () => {
            navigateTo(`#editor/${allClips[currentIndex + 1].id}`);
          });
        }
      } catch (err) {}
    }

  } catch (err) {
    container.innerHTML = `
      <div class="empty-state">
        <div class="empty-state-icon">⚠️</div>
        <h3>Failed to load clip</h3>
        <p>${escapeHtml(err.message)}</p>
        <button id="btnErrorBack" class="btn btn-secondary">Go to Upload</button>
      </div>
    `;
    const btnErrorBack = qs('#btnErrorBack', container);
    if (btnErrorBack) {
      btnErrorBack.addEventListener('click', () => navigateTo('#upload'));
    }
  }
}

export function unmount() {
  if (playerInstance) {
    playerInstance.destroy();
    playerInstance = null;
  }
  cleanupFns.forEach(fn => fn());
  cleanupFns = [];
}
