/**
 * ClipperAI — Reactive Global State Management
 */

const STORAGE_SETTINGS_KEY = 'clipperai_settings_v1';

const defaultSettings = {
  openai_api_key: '',
  whisper_model: 'base',
  default_subtitle_preset: 'classic_white',
  default_clip_duration: 40
};

function loadStoredSettings() {
  try {
    const raw = localStorage.getItem(STORAGE_SETTINGS_KEY);
    if (raw) {
      return { ...defaultSettings, ...JSON.parse(raw) };
    }
  } catch (err) {
    console.warn('Failed to parse settings from localStorage', err);
  }
  return { ...defaultSettings };
}

const state = {
  currentVideo: null,
  videos: [],
  clips: [],
  currentClip: null,
  processing: null,
  settings: loadStoredSettings()
};

const listeners = new Map();

/**
 * Get state value by key or entire state object
 * @param {string} [key]
 * @returns {any}
 */
export function getState(key) {
  if (key) {
    return state[key];
  }
  return { ...state };
}

/**
 * Update state and notify subscribers
 * @param {string} key
 * @param {any} value
 */
export function setState(key, value) {
  if (state[key] === value) return;

  state[key] = value;

  // Persist settings if updated
  if (key === 'settings') {
    try {
      localStorage.setItem(STORAGE_SETTINGS_KEY, JSON.stringify(value));
    } catch (err) {
      console.error('Failed to save settings to localStorage', err);
    }
  }

  // Notify listeners for this specific key
  if (listeners.has(key)) {
    const callbacks = listeners.get(key);
    callbacks.forEach(cb => {
      try {
        cb(value, state);
      } catch (err) {
        console.error(`Error in state subscriber for ${key}:`, err);
      }
    });
  }

  // Notify wildcard listeners
  if (listeners.has('*')) {
    const callbacks = listeners.get('*');
    callbacks.forEach(cb => {
      try {
        cb(key, value, state);
      } catch (err) {
        console.error('Error in wildcard state subscriber:', err);
      }
    });
  }
}

/**
 * Subscribe to state changes
 * @param {string} key - State property or '*' for all changes
 * @param {Function} callback
 * @returns {Function} Unsubscribe function
 */
export function subscribe(key, callback) {
  if (!listeners.has(key)) {
    listeners.set(key, new Set());
  }
  const set = listeners.get(key);
  set.add(callback);

  return () => {
    set.delete(callback);
    if (set.size === 0) {
      listeners.delete(key);
    }
  };
}
